"""Écoute du navigateur pendant une session web où l'automaticien navigue lui-même.

Le miroir de QAFlow n'est pas le seul moyen de tester : dans la fenêtre du navigateur piloté, l'automaticien clique et
saisit directement. La page note ces gestes (script d'écoute, integrations/playwright) ; cette boucle les relève chaque
seconde et les verse dans la session en cours comme s'ils venaient du miroir : action dans le fil « Capturé en direct »,
écran observé, transition si l'écran a changé, saisie devenue donnée du parcours.

Règles : rien n'est rejoué (le geste a déjà eu lieu) ; toutes les saisies sont relevées, mot de passe et carte compris
(ce sont des données de test ; un champ de type mot de passe suit la règle existante des secrets) ; l'écoute ne fait
jamais échouer la session ; elle se tait quand c'est l'IA qui navigue, et pour les gestes que l'atelier a lui-même
pilotés (miroir).
"""
from __future__ import annotations

import os
import threading
import time

PERIODE_S = 1.0
CLIC_VALABLE_S = 20.0
ARRIVEE_S = 3.0          # fil de session : un geste journalisé si tôt après l'arrivée sur un écran est celui qui y a mené
ATTENTE_GESTE_S = 12.0   # fil de session : au-delà, l'écran suivant ne s'explique plus par ce geste  # un clic explique le changement d'écran qui le suit, même relevé un tour plus tard (page lente)
PASSAGE_S = 6.0        # un écran quitté sans clic aussi vite après un clic n'était qu'une page en cours de chargement
_etat: dict = {"fil": None, "dernier": "", "url": "", "stop": False, "clic": None, "transition": None}
_verrou = threading.Lock()


def _session_a_ecouter() -> dict | None:
    from atelier.discovery import session, sessions_discovery

    if not session.is_web() or not session.webb().active:
        return None
    try:
        s = sessions_discovery.active()
    except Exception:  # noqa: BLE001
        return None
    if not s or s.get("statut") != "En cours" or (s.get("config") or {}).get("pilote") not in ("moi", "", None):
        return None
    return s


def traiter(evenements_page: list[dict], url: str = "") -> dict:
    """Verse dans la session en cours les gestes relevés dans la page. Rend {actions, saisies, transition, ecran}."""
    from atelier.discovery import carte, session, sessions_discovery
    from atelier.domain import evenements
    from atelier.discovery import observation
    from atelier.discovery.observation import observer

    bilan = {"actions": 0, "saisies": 0, "transition": None, "ecran": ""}
    change = bool(url) and url != _etat["url"]
    if not evenements_page and not change and _etat["dernier"]:
        return bilan
    avant = _etat["dernier"]
    try:
        # la page est lue une fois STABLE : observée pendant son chargement, elle donnerait un écran de passage, puis un
        # second changement d'écran que personne n'a provoqué
        apres = observer(observation.attendre_stable()) or {}
    except Exception:  # noqa: BLE001 — page en cours de chargement : on réessaie au tour suivant
        return bilan
    bilan["ecran"] = apres.get("id", "")
    # le clic relevé au tour précédent, si l'écran n'avait pas encore changé : c'est lui qui explique le changement
    attente = _etat.get("clic")
    dernier_tap = attente[0] if attente and time.time() - attente[1] <= CLIC_VALABLE_S and attente[2] == avant else None
    for ev in evenements_page:
        locator = next(iter(ev.get("locators") or []), "")
        if not locator:
            continue
        if ev.get("type") == "tap":
            session.action_faite("tap", {"locator": locator})
            dernier_tap = locator
            bilan["actions"] += 1
        elif ev.get("type") == "verification":  # Alt + clic : l'élément est affiché (avec son texte s'il en a un)
            try:
                texte = (ev.get("texte") or "").strip()
                sessions_discovery.verifier(locator, "texte" if texte else "visible",
                                            {"key": "", "libelle": texte or ev.get("libelle") or "", "locators": ev.get("locators") or [locator]})
                bilan["verifications"] = bilan.get("verifications", 0) + 1
            except Exception:  # noqa: BLE001 — une vérification refusée n'arrête pas l'écoute
                pass
        elif ev.get("type") == "type_text":
            try:
                sessions_discovery.noter_saisie_navigateur(locator, ev.get("valeur") or "", ev.get("libelle") or "", bool(ev.get("sensible")),
                                                           ev.get("type_html") or "", avant or apres.get("id", ""))
                bilan["saisies"] += 1
            except Exception:  # noqa: BLE001 — une saisie refusée ou illisible n'arrête pas l'écoute
                pass
    change_ecran = bool(avant and apres.get("id") and apres["id"] != avant)
    if change_ecran and apres.get("transition_attente") == [avant, apres["id"]]:
        # le geste piloté par l'atelier (miroir) qui a mené là vient d'être rattaché par l'observation : rien à doubler
        change_ecran, dernier_tap = False, None
    # un clic sans changement d'écran pour l'instant est gardé : la page peut mettre plus d'une seconde à changer
    _etat["clic"] = None if change_ecran or not dernier_tap else (dernier_tap, attente[1] if attente and attente[0] == dernier_tap else time.time(), avant)
    precedente = _etat.get("transition")
    if change_ecran and not dernier_tap and precedente and precedente["vers"] == avant and time.time() - precedente["t"] <= PASSAGE_S:
        # A --clic--> B puis B --> C sans clic, quelques secondes après : B n'était que la page en train de se charger.
        # Le clic mène en réalité de A à C ; la transition vers la page de passage est retirée si elle vient d'être créée.
        dernier_tap, origine = precedente["locator"], precedente["de"]
        for t in carte.transitions():
            if t["de"] == origine and t["vers"] == avant and (t.get("action") or {}).get("locator") == dernier_tap and (t.get("essais") or 0) <= 1:
                carte.maj_transition(t["id"], supprimer=True)
        avant = origine
        bilan["passage"] = precedente["vers"]
        change_ecran = apres["id"] != avant
    if change_ecran:
        action = {"type": "tap", "locator": dernier_tap} if dernier_tap else {"type": "navigation"}
        if dernier_tap:
            try:
                action["cle"] = carte.cle_pour_locator(avant, dernier_tap, "web")
            except Exception:  # noqa: BLE001
                pass
        carte.enregistrer_transition(avant, apres["id"], "web", action)
        evenements.publier({"type": "carte_change", "transition": [avant, apres["id"]]})
        bilan["transition"] = [avant, apres["id"]]
        _etat["transition"] = {"de": avant, "vers": apres["id"], "locator": dernier_tap, "t": time.time()} if dernier_tap else None
    _etat["dernier"], _etat["url"] = apres.get("id", "") or avant, url or _etat["url"]
    return bilan


def reparer_transitions() -> dict:
    """Transitions enregistrées « navigation » (changement d'écran dont le clic n'avait pas été rattaché) : le fil des
    sessions dit quel clic les a précédées. Chaque transition retrouve son action (toucher tel élément) ; celles dont
    aucun clic n'est connu restent « navigation » (adresse tapée, redirection). Sans risque : seule l'action change."""
    import json

    from atelier.discovery import carte, sessions_discovery

    clics: dict = {}
    for f in sorted(sessions_discovery._d().glob("DS-*.jsonl")):
        dernier = None
        for ligne in f.read_text("utf-8", errors="replace").splitlines():
            try:
                e = json.loads(ligne)
            except ValueError:
                continue
            if e.get("type") == "action" and str(e.get("detail", "")).startswith("tap "):
                try:
                    dernier = json.loads(e["detail"][4:]).get("locator") or None
                except ValueError:
                    dernier = None
            elif e.get("type") == "transition" and e.get("de") and e.get("vers"):
                if dernier:
                    clics[(e["de"], e["vers"])] = dernier
                dernier = None
    ajoutees = _transitions_manquantes(sessions_discovery._d().glob("DS-*.jsonl"))
    ts = carte.transitions()
    faits = []
    for t in ts:  # élément touché non reconnu à l'époque (« … >> nth=0 ») : sans clé, le modèle ne dirait que « je touche l'écran »
        a = t.get("action") or {}
        if a.get("type") == "tap" and a.get("locator") and not a.get("cle"):
            try:
                cle = carte.cle_pour_locator(t["de"], a["locator"], t.get("plateforme") or "web")
            except Exception:  # noqa: BLE001
                cle = ""
            if cle:
                a["cle"] = cle
                faits.append({"de": t["de"], "vers": t["vers"], "locator": a["locator"], "cle": cle})
    for t in ts:
        a = t.get("action") or {}
        loc = clics.get((t["de"], t["vers"]))
        if a.get("type") == "navigation" and loc:
            t["action"] = {"type": "tap", "locator": loc, "libelle": a.get("libelle", ""), "cle": carte.cle_pour_locator(t["de"], loc, t.get("plateforme") or "web")}
            faits.append({"de": t["de"], "vers": t["vers"], "locator": loc})
    # une « navigation » entre deux écrans déjà reliés par un clic connu ne dit rien de plus : elle sort
    cliquees = {(t["de"], t["vers"]) for t in ts if (t.get("action") or {}).get("type") == "tap" and (t.get("action") or {}).get("locator")}
    doublons = [t for t in ts if (t.get("action") or {}).get("type") == "navigation" and (t["de"], t["vers"]) in cliquees]
    if doublons:
        ts = [t for t in ts if t not in doublons]
    if faits or doublons:
        carte._save_transitions(ts)
    return {"reparees": faits, "ajoutees": ajoutees, "doublons_retires": len(doublons),
            "restent": sum(1 for t in ts if (t.get("action") or {}).get("type") == "navigation")}


def _transitions_manquantes(fichiers) -> list[dict]:
    """Écran arrivé sans transition alors que le fil de la session montre d'où l'on venait et le geste fait juste avant
    (page qui a changé après sa relecture : paiement d'un site marchand, écran mobile lent) : la transition est créée
    avec ce geste. Seulement si le geste suit l'écran de départ, sans autre écran entre les deux. Valable web et mobile."""
    import json

    from atelier.discovery import carte

    try:
        connus = {e["id"]: next(iter(e.get("plateformes") or []), "") for e in carte.ecrans()}
    except Exception:  # noqa: BLE001
        return []
    existantes = {(t["de"], t["vers"]) for t in carte.transitions()}
    faites = []
    from datetime import datetime

    def quand(e: dict):
        try:
            return datetime.fromisoformat(str(e.get("date") or "")).timestamp()
        except ValueError:
            return None

    for f in sorted(fichiers):
        courant, geste, t_arrivee, t_geste = "", None, None, None
        for ligne in f.read_text("utf-8", errors="replace").splitlines():
            try:
                e = json.loads(ligne)
            except ValueError:
                continue
            typ, t = e.get("type"), quand(e)
            if typ == "transition" and e.get("vers"):
                courant, geste, t_arrivee = e["vers"], None, t
            elif typ == "action" and courant and t is not None and t_arrivee is not None and t - t_arrivee <= ARRIVEE_S:
                continue  # l'agent journalise son geste APRÈS l'écran qu'il a ouvert : c'est le geste d'arrivée, pas le suivant
            elif typ == "action" and courant:
                d = str(e.get("detail") or "")
                nom = d.split(" ", 1)[0]
                if nom in ("tap", "press_back", "open_url"):
                    try:
                        args = json.loads(d[len(nom) + 1:]) if " " in d else {}
                    except ValueError:
                        args = {}
                    geste = {"type": nom, **{k: v for k, v in args.items() if k in ("locator", "url")}}
                    t_geste = t
            elif typ == "ecran" and e.get("ecran"):
                vers = e["ecran"]
                recent = t is None or t_geste is None or t - t_geste <= ATTENTE_GESTE_S  # un retour par navigation bien plus tard : pas ce geste
                if courant and geste and recent and vers != courant and (courant, vers) not in existantes and vers in connus and courant in connus:
                    plat = connus.get(courant) or connus.get(vers) or ("web" if carte.config_app().get("type") == "web" else "android")
                    try:
                        geste["cle"] = carte.cle_pour_locator(courant, geste.get("locator", ""), plat)
                        carte.enregistrer_transition(courant, vers, plat, geste, source="reparation")
                        existantes.add((courant, vers))
                        faites.append({"de": courant, "vers": vers, "geste": geste.get("locator") or geste["type"]})
                    except Exception:  # noqa: BLE001
                        pass
                courant, geste, t_arrivee = vers, None, t
    return faites


def un_tour() -> dict:
    """Un relevé : gestes notés par la page depuis le dernier tour, puis leur prise en compte."""
    from atelier.discovery import session

    s = _session_a_ecouter()
    if not s:
        if session.is_web() and session.webb().active:
            try:
                session.webb().ecoute()  # hors session, en pause ou IA au volant : les gestes notés sont jetés, pas rejoués plus tard
            except Exception:  # noqa: BLE001
                pass
        _etat["dernier"], _etat["url"], _etat["clic"], _etat["transition"] = "", "", None, None
        return {}
    w = session.webb()
    with _verrou:
        return traiter(w.ecoute(), w.url())


def _boucle():
    while not _etat["stop"]:
        try:
            un_tour()
        except Exception:  # noqa: BLE001 — invariant : l'écoute ne gêne jamais la session
            pass
        time.sleep(PERIODE_S)


def demarrer() -> None:
    """Lance l'écoute (une seule fois par processus). Sans effet pendant les tests : ils appellent traiter() ou un_tour()."""
    if os.environ.get("PYTEST_CURRENT_TEST") or (_etat["fil"] and _etat["fil"].is_alive()):
        return
    _etat["stop"] = False
    _etat["fil"] = threading.Thread(target=_boucle, name="ecoute-web", daemon=True)
    _etat["fil"].start()
