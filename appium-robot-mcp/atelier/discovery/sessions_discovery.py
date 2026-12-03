"""Application Discovery : sessions de découverte (cahier « Application Discovery — Discovery Studio »).

Une session encadre une période d'observation de l'application (guidée, assistée, autonome ou par les tests) :
configuration figée (application, build, plateforme, environnement, device, langue, mode, limites, actions
interdites), timeline des événements observés (écrans, transitions, actions, exploration, annotations, étapes
sensibles) et résultats calculés par différence entre la carte au démarrage et à l'arrêt : une session n'enrichit
que ce qu'elle découvre, sans dupliquer ce qui était déjà connu.

La carte de l'application (atelier/discovery/carte) reste la mémoire des écrans et transitions ; le Knowledge Graph
la lit : aucun second graphe. Stockage : <projet>/discovery/sessions/<id>.json et <id>.jsonl (timeline).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime

from atelier.domain import evenements, projet

MODES = {"guidee": "Guided Discovery", "assistee": "AI Assisted Discovery", "autonome": "Autonomous Discovery",
         "tests": "Test-Based Discovery"}
STATUTS = ("Préparée", "En cours", "En pause", "Terminée")
TYPES_SUIVIS = {"carte_change", "navigation", "exploration", "session", "outil", "run_lance", "run_bilan"}
_verrou = threading.Lock()


def _d():
    return projet.PROJECT_DIR / "discovery" / "sessions"


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _auteur() -> str:
    return os.environ.get("USERNAME") or os.environ.get("USER") or "automaticien"


def _lire(sid: str) -> dict:
    f = _d() / f"{sid}.json"
    if not f.exists() or "/" in sid or ".." in sid:
        raise KeyError(f"Session inconnue : {sid}")
    return json.loads(f.read_text("utf-8"))


def _ecrire(s: dict):
    """Écriture atomique. L'interface et le serveur MCP de l'agent écrivent la même session : un fichier temporaire par
    processus, et sous Windows un remplacement refusé pendant que l'autre processus lit le fichier (« Accès refusé »)
    est réessayé un court instant au lieu d'échouer (vu le 2026-11-28 pendant un déroulé IA)."""
    import time

    _d().mkdir(parents=True, exist_ok=True)
    f = _d() / f"{s['id']}.json"
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), "utf-8")
    for essai in range(20):
        try:
            os.replace(tmp, f)
            return
        except PermissionError:
            if essai == 19:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


class _Verrou:
    """Verrou inter-processus sur un fichier (le MCP et l'interface web écrivent la même timeline)."""

    def __init__(self, chemin):
        self.chemin = chemin

    def __enter__(self):
        self.fh = open(self.chemin, "a+b")
        fin = time.time() + 5
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    self.fh.seek(0)
                    msvcrt.locking(self.fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.tenu = True
                return self
            except OSError:
                if time.time() > fin:  # verrou indisponible : on écrit quand même, jamais d'événement perdu
                    self.tenu = False
                    return self
                time.sleep(0.02)

    def __exit__(self, *exc):
        try:
            if self.tenu and os.name == "nt":
                import msvcrt

                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            elif self.tenu:
                import fcntl

                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.fh.close()


def _cle_ev(e: dict) -> str:
    return json.dumps({k: v for k, v in e.items() if k != "date"}, ensure_ascii=False, sort_keys=True, default=str)


def _epoch(iso) -> float:
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _evenement(sid: str, ev: dict):
    """Ajoute un événement à la timeline : une ligne complète par écriture, sous verrou ; un événement identique déjà
    écrit dans les 3 dernières secondes (même action rapportée par le MCP et par l'interface) n'est pas réécrit."""
    _d().mkdir(parents=True, exist_ok=True)
    f = _d() / f"{sid}.jsonl"
    e = {"date": _maintenant(), **ev}
    ligne = (json.dumps(e, ensure_ascii=False, default=str) + "\n").encode("utf-8")
    with _Verrou(_d() / f".{sid}.verrou"):
        if f.exists():
            with open(f, "rb") as fh:
                fh.seek(max(0, f.stat().st_size - 8192))
                derniers = fh.read().decode("utf-8", errors="ignore").splitlines()[-20:]
            cle, maintenant = _cle_ev(e), _epoch(e["date"])
            for l in derniers:
                try:
                    x = json.loads(l)
                except ValueError:
                    continue
                if _cle_ev(x) == cle and abs(maintenant - _epoch(x.get("date"))) <= 3:
                    return
        fd = os.open(f, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0))
        try:
            os.write(fd, ligne)  # une seule écriture : la ligne n'est jamais coupée
        finally:
            os.close(fd)


# =========================================================================== photo de la carte
def photo() -> dict:
    """État de la carte de l'application active : écrans (empreinte, éléments, états), transitions."""
    from atelier.discovery import carte

    if not carte.app_courante():
        return {"app": None, "ecrans": {}, "transitions": []}
    ecr = {}
    for e in carte.ecrans():
        ecr[e["id"]] = {"nom": e.get("nom") or e.get("titre") or e["id"], "elements": len(e.get("elements") or {}),
                        "etats": len(e.get("etats") or []), "changements": len(e.get("changements") or []),
                        "plateformes": sorted((e.get("plateformes") or {}).keys())}
    return {"app": carte.app_courante(), "ecrans": ecr, "transitions": sorted(t["id"] for t in carte.transitions())}


# =========================================================================== cycle de vie
def _profil_donnees(nom: str) -> str:
    """Profil du référentiel de données Discovery choisi pour la session (facultatif)."""
    from atelier.discovery import donnees

    nom = str(nom or "").strip()
    if nom and nom not in donnees.profils_dict():
        raise ValueError(f"Profil de données inconnu : {nom} (Discovery › Données).")
    return nom


def creer(config: dict) -> dict:
    from atelier.discovery import carte

    app = config.get("app") or carte.app_courante()
    if not app:
        raise ValueError("Aucune application : la déclarer d'abord (Paramètres › Applications).")
    cfg_app = carte.config_app(app)
    cadre = {}
    if config.get("parcours"):  # session qui déroule un parcours utilisateur préparé : le cadrage complète la configuration
        from atelier.discovery import parcours_utilisateur

        cadre = parcours_utilisateur.cadre_session(str(config["parcours"]), app)
    plateforme = config.get("plateforme") or cadre.get("plateforme") or (cfg_app.get("plateformes") or ["web"])[0]
    # périmètre d'exploration : désigné explicitement (inconnu = refus), ou reconnu dans le texte libre « périmètre »
    from atelier.discovery import reste

    borne = reste.perimetre(config.get("perimetre_noeud", ""))
    if not borne and config.get("perimetre") and not cadre:
        try:
            borne = reste.perimetre(config["perimetre"])
        except KeyError:
            borne = None  # texte libre qui ne désigne ni module ni parcours : simple libellé, exploration non bornée
    if plateforme not in (cfg_app.get("plateformes") or []):
        raise ValueError(f"Plateforme {plateforme} non déclarée pour {cfg_app.get('nom')}.")
    mode = config.get("mode") or "guidee"
    if cadre.get("mode"):  # le parcours dit qui navigue : son mode s'impose (l'agent ne s'affranchit pas de la confirmation)
        mode = cadre["mode"]
    if mode not in MODES:
        raise ValueError(f"Mode : {', '.join(MODES)}.")
    entier = lambda k, d: max(1, int(config.get(k) or d))  # noqa: E731
    sid = f"DS-{datetime.now():%Y%m%d-%H%M%S}"
    while (_d() / f"{sid}.json").exists():
        sid += "b"
    s = {"id": sid, "statut": "Préparée", "cree": _maintenant(), "auteur": _auteur(),
         "config": {"app": app, "app_nom": cfg_app.get("nom", app), "build": config.get("build") or cfg_app.get("build", ""),
                    "plateforme": plateforme, "environnement": config.get("environnement") or cadre.get("environnement", ""),
                    "device": config.get("device", "") or _appareil_pilote(config), "langue": config.get("langue") or cfg_app.get("langue", "fr"),
                    "mode": mode, "point_depart": config.get("point_depart") or cadre.get("point_depart", ""),
                    "profondeur": entier("profondeur", 3),
                    "max_ecrans": entier("max_ecrans", 30),
                    "perimetre": (borne["libelle"] if borne else config.get("perimetre")) or cadre.get("perimetre", ""),
                    "perimetre_noeud": borne["noeud"] if borne else "",
                    "profil_donnees": _profil_donnees(config.get("profil_donnees") or cadre.get("profil_donnees", "")),
                    "parcours": cadre.get("parcours", ""), "parcours_nom": cadre.get("parcours_nom", ""),
                    "pilote": cadre.get("pilote", ""), "resultat_attendu": cadre.get("resultat_attendu", ""),
                    "actions_interdites": [a.strip() for a in config.get("actions_interdites") or [] if str(a).strip()]},
         "periodes": [], "annotations": 0, "sensibles": 0}
    _ecrire(s)
    _evenement(sid, {"type": "session_creee", "detail": MODES[mode] + (f" · parcours « {cadre['parcours_nom']} »" if cadre else "")})
    if cadre:
        parcours_utilisateur.rattacher_session(cadre["parcours"], sid)
    return s


# --------------------------------------------------------------------------- confirmation humaine (« L'IA navigue, je confirme »)
# L'agent (processus MCP) et QAFlow (processus de l'atelier) se parlent par un fichier à côté de la session : l'action
# proposée y attend la décision de l'automaticien. Une seule action en attente à la fois ; sans réponse, rien n'est fait.
DELAI_CONFIRMATION_S = 180


def _f_attente(sid: str):
    if "/" in sid or "\\" in sid or ".." in sid:
        raise KeyError(f"Session inconnue : {sid}")
    return _d() / f"{sid}.attente"  # pas « .json » : la liste des sessions lit DS-*.json


def action_en_attente(sid: str) -> dict | None:
    f = _f_attente(sid)
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else None
    except (OSError, ValueError):
        return None


def confirmations_en_attente() -> list[dict]:
    """Actions de l'agent qui attendent la décision de l'automaticien, toutes sessions du projet confondues :
    [{sid, parcours, id, quoi, locator, …}]. Sert à le dire ailleurs que sur l'écran de la session (écran de l'agent,
    toast) et à ne pas compter cette attente dans le délai de l'agent."""
    out = []
    try:
        fichiers = sorted(_d().glob("DS-*.attente"))
    except OSError:
        return out
    for f in fichiers:
        sid = f.name[: -len(".attente")]
        a = action_en_attente(sid)
        if not a or a.get("statut") != "en attente":
            continue
        try:  # l'agent qui attendait a pu être arrêté : passé son délai, l'attente ne bloque plus rien, elle s'efface
            age = time.time() - datetime.fromisoformat(a.get("demande") or "").timestamp()
        except (TypeError, ValueError):
            age = 0.0
        if age > DELAI_CONFIRMATION_S + 30:
            f.unlink(missing_ok=True)
            continue
        try:
            parcours = (_lire(sid).get("config") or {}).get("parcours", "")
        except Exception:  # noqa: BLE001 — session illisible : l'attente reste signalée
            parcours = ""
        out.append({**a, "sid": sid, "parcours": parcours})
    return out


def demander_confirmation(s: dict, action: str, element: dict, locator: str, affiche: str = "",
                          delai_s: float | None = None) -> None:
    """Bloque l'action de l'agent jusqu'à la décision de l'automaticien. Acceptée : rend la main ; refusée, sans réponse ou
    session arrêtée : PermissionError (l'action n'est pas faite)."""
    sid = s["id"]
    import re

    from atelier.execution.jdd import CHAMP_SENSIBLE

    lib = (element.get("libelle") or element.get("key") or locator)[:120]
    if affiche and not re.fullmatch(r"\s*\{\{\s*var\s*:[^}]+\}\}\s*", affiche) and CHAMP_SENSIBLE.search(f"{lib} {locator}"):
        affiche = "••••"  # valeur littérale dans un champ sensible : jamais affichée ni écrite
    aid = f"A-{time.time_ns()}"
    quoi = f"Toucher « {lib} »" if action == "tap" else f"Saisir {affiche or '…'} dans « {lib} »"
    _f_attente(sid).write_text(json.dumps({"id": aid, "action": action, "quoi": quoi, "element": lib, "locator": locator,
                                           "texte": affiche, "demande": _maintenant(), "statut": "en attente"}, ensure_ascii=False), "utf-8")
    _evenement(sid, {"type": "a_confirmer", "detail": f"agent propose : {quoi}"[:300]})
    fin = time.time() + (DELAI_CONFIRMATION_S if delai_s is None else delai_s)
    while True:
        x = action_en_attente(sid)
        if not x or x.get("id") != aid:
            raise PermissionError("Demande de confirmation retirée : action non faite.")
        if x["statut"] == "acceptée":
            _f_attente(sid).unlink(missing_ok=True)
            return
        if x["statut"] == "refusée":
            _f_attente(sid).unlink(missing_ok=True)
            raise PermissionError(f"Refusée par l'automaticien{' : ' + x['motif'] if x.get('motif') else ''}. Propose autre chose.")
        if time.time() >= fin or _lire(sid)["statut"] != "En cours":
            _f_attente(sid).unlink(missing_ok=True)
            _evenement(sid, {"type": "refus", "detail": f"sans réponse : {quoi}"[:300]})
            raise PermissionError("Sans réponse de l'automaticien (ou session arrêtée) : action non faite. Attends ou propose autre chose.")
        time.sleep(0.4)


def decider(sid: str, aid: str, accepter: bool, motif: str = "") -> dict:
    """L'automaticien répond depuis QAFlow à l'action proposée par l'agent."""
    with _verrou:
        x = action_en_attente(sid)
        if not x or x.get("id") != aid or x.get("statut") != "en attente":
            raise KeyError("Cette action n'attend plus de réponse.")
        x.update(statut="acceptée" if accepter else "refusée", motif=str(motif or "").strip()[:300], decide=_maintenant())
        _f_attente(sid).write_text(json.dumps(x, ensure_ascii=False), "utf-8")
    _evenement(sid, {"type": "confirmation" if accepter else "refus", "detail": f"{'confirmé' if accepter else 'refusé'} : {x['quoi']}"
                     + (f" ({x['motif']})" if x.get("motif") else "")})
    return x


def perimetre_actif() -> dict | None:
    """Périmètre de la session en cours : ses écrans, et ceux qui étaient déjà connus au démarrage. Un écran découvert
    pendant la session n'est jamais « hors périmètre » : c'est le delta recherché."""
    from atelier.discovery import reste

    s = active()
    noeud = ((s or {}).get("config") or {}).get("perimetre_noeud") or ""
    if not noeud:
        return None
    try:
        p = reste.perimetre(noeud)
    except KeyError:
        return None  # module ou parcours disparu depuis : la session n'est plus bornée, plutôt que bloquée
    return {"noeud": p["noeud"], "libelle": p["libelle"], "ecrans": set(p["ecrans"]),
            "connus_au_debut": set(((s.get("photo_debut") or {}).get("ecrans") or {}).keys())}


def hors_perimetre(eid: str, p: dict | None) -> bool:
    return bool(p and eid and eid in p["connus_au_debut"] and eid not in p["ecrans"])


def _appareil_pilote(config: dict) -> str:
    """Appareil de la session quand l'appelant ne le dit pas (l'agent par le MCP) : celui que ce processus pilote."""
    if (config.get("plateforme") or "") == "web":
        return "navigateur"
    try:
        from atelier.discovery import session

        return session.etat.get("udid") or ""
    except Exception:  # noqa: BLE001
        return ""


def actives() -> list[dict]:
    """Sessions en cours ou en pause, la plus récente d'abord (une par appareil : l'automaticien sur l'un, l'IA sur l'autre)."""
    d = _d()
    out = []
    for f in sorted(d.glob("DS-*.json"), reverse=True) if d.exists() else []:
        s = json.loads(f.read_text("utf-8"))
        if s["statut"] in ("En cours", "En pause"):
            out.append(s)
    return out


def active() -> dict | None:
    """LA session de ce processus : celle de l'appareil qu'il pilote quand plusieurs tournent en parallèle (l'interface
    pilote l'appareil de l'automaticien, le serveur MCP celui de l'agent), sinon la plus récente."""
    ss = actives()
    if len(ss) <= 1:
        return ss[0] if ss else None
    try:
        from atelier.discovery import session

        udid = session.etat.get("udid") or ""
    except Exception:  # noqa: BLE001
        udid = ""
    return next((s for s in ss if udid and (s.get("config") or {}).get("device") == udid), ss[0])


def _meme_appareil(a: dict, b: dict) -> bool:
    """Deux sessions se gênent si elles visent le même appareil (ou si l'une n'en précise pas)."""
    da, db = (a.get("config") or {}).get("device") or "", (b.get("config") or {}).get("device") or ""
    return not da or not db or da == db


def demarrer(sid: str) -> dict:
    with _verrou:
        s = _lire(sid)
        a = next((x for x in actives() if x["id"] != sid and _meme_appareil(x, s)), None)
        if a:
            raise PermissionError(f"Session {a['id']} déjà en cours sur {(a.get('config') or {}).get('device') or 'cet appareil'} : "
                                  "la terminer d'abord, ou utiliser un autre appareil.")
        if s["statut"] == "Terminée":
            raise ValueError("Session terminée : en créer une nouvelle (les sessions s'enrichissent les unes les autres).")
        if s["statut"] == "Préparée":
            s["photo_debut"] = photo()
            s["debut"] = _maintenant()
        s["statut"] = "En cours"
        s["periodes"].append({"debut": _maintenant(), "t0": time.time()})
        _ecrire(s)
    _evenement(sid, {"type": "demarrage" if len(s["periodes"]) == 1 else "reprise"})
    return s


def pause(sid: str) -> dict:
    s = _lire(sid)
    if s["statut"] != "En cours":
        raise ValueError("Seule une session en cours peut être mise en pause.")
    s["statut"] = "En pause"
    s["periodes"][-1].update(fin=_maintenant(), t1=time.time())
    _ecrire(s)
    _evenement(sid, {"type": "pause"})
    return s


def arreter(sid: str) -> dict:
    s = _lire(sid)
    if s["statut"] == "Terminée":
        return s
    if s["periodes"] and "fin" not in s["periodes"][-1]:
        s["periodes"][-1].update(fin=_maintenant(), t1=time.time())
    s["statut"] = "Terminée"
    s["fin"] = _maintenant()
    s["photo_fin"] = photo()
    s["reseau"] = _reseau_session(s)
    s["resultats"] = _resultats(s)
    _ecrire(s)
    _evenement(sid, {"type": "arret", "detail": f"{s['resultats']['nouveaux_ecrans']} nouvel(aux) écran(s)"})
    if s["config"].get("parcours"):  # les écrans traversés sont proposés au parcours ; jamais d'échec de l'arrêt pour autant
        rattachement = None
        try:
            from atelier.discovery import parcours_utilisateur

            try:  # écran arrivé sans transition alors que le fil montre le geste qui y a mené : la transition est rattrapée
                from atelier.discovery import ecoute_web

                ecoute_web.reparer_transitions()
            except Exception:  # noqa: BLE001 — invariant : la réparation n'empêche jamais de terminer une session
                pass
            rattachement = parcours_utilisateur.session_terminee(s)
        except Exception as e:  # noqa: BLE001
            _evenement(sid, {"type": "parcours", "detail": f"écrans non rattachés au parcours : {e}"[:300]})
        # fin de Discovery : graphe, MBT du parcours, BDD de la session, automatisation prête (sans autre clic)
        from atelier.discovery import fin_discovery

        if os.environ.get("PYTEST_CURRENT_TEST"):  # tests : synchrone (aucun fil qui survive au projet temporaire)
            fin_discovery._sans_echec(s, rattachement)
        else:
            fin_discovery.en_arriere_plan(s, rattachement)
    try:  # la découverte a enrichi la carte : le recalibrage la confronte aux scripts, à part, sans rien bloquer
        from atelier.discovery import recalibrage

        recalibrage.lancer_en_fond()
    except Exception:  # noqa: BLE001 — invariant : le recalibrage n'empêche jamais de terminer une session
        pass
    return s


def annoter(sid: str, texte: str, sensible: bool = False, ecran: str = "", cle: str = "") -> dict:
    """Annotation de l'étape courante ; « sensible » : étape à ne jamais rejouer ni explorer automatiquement
    (avec la clé d'un élément : l'élément est classé « sensitive » pour l'application)."""
    if not texte.strip():
        raise ValueError("Texte de l'annotation obligatoire.")
    s = _lire(sid)
    if sensible and cle.strip():
        from atelier.discovery import classement

        classement.marquer(cle.strip(), "sensitive", s["config"]["app"])
    s["sensibles" if sensible else "annotations"] = s.get("sensibles" if sensible else "annotations", 0) + 1
    _ecrire(s)
    _evenement(sid, {"type": "sensible" if sensible else "annotation", "detail": texte.strip()[:500], "ecran": ecran})
    return s


def timeline(sid: str, limite: int = 500) -> list[dict]:
    _lire(sid)
    f = _d() / f"{sid}.jsonl"
    if not f.exists():
        return []
    out = []
    for x in f.read_text("utf-8", errors="replace").splitlines():
        if x.strip():
            try:
                out.append(json.loads(x))
            except ValueError:  # ligne illisible (écriture interrompue) : ignorée, la session reste lisible
                continue
    return out[-limite:]


def lister() -> list[dict]:
    d = _d()
    out = []
    for f in sorted(d.glob("DS-*.json"), reverse=True) if d.exists() else []:
        s = json.loads(f.read_text("utf-8"))
        out.append({k: s.get(k) for k in ("id", "statut", "cree", "debut", "fin", "auteur", "config", "resultats", "annotations", "sensibles")})
    return out


# =========================================================================== observation (bus d'événements)
def observer_evenement(ev: dict):
    """Ajoute à la timeline de la session en cours les événements d'observation (sans effet hors session)."""
    if ev.get("type") not in TYPES_SUIVIS:
        return
    try:
        s = active()
    except Exception:  # noqa: BLE001 - jamais d'erreur côté observation
        return
    if not s or s["statut"] != "En cours":
        return
    t = ev.get("type")
    ecran = ev.get("ecran") or {}
    entree = {"type": t}
    if t == "carte_change" and isinstance(ecran, dict) and ecran:
        entree.update({"type": "ecran", "ecran": ecran.get("id"), "detail": ("nouvel écran : " if ecran.get("nouveau") else "écran reconnu : ")
                       + (ecran.get("nom") or ecran.get("titre") or ecran.get("id", "")), "nouveau": bool(ecran.get("nouveau"))})
    elif t == "carte_change" and ev.get("transition"):
        de, vers = ev["transition"][:2]
        entree.update({"type": "transition", "de": de, "vers": vers, "detail": f"{de} → {vers}"})
    elif t == "navigation":
        entree.update({"type": "transition", "de": ev.get("de"), "vers": ev.get("vers"), "detail": f"{ev.get('de')} → {ev.get('vers')}"})
    elif t == "exploration":
        entree["detail"] = ev.get("message") or ("fin de l'exploration" if ev.get("fin") else "")
    elif t == "outil":
        entree.update({"type": "action", "detail": f"{ev.get('nom')} {json.dumps(ev.get('args') or {}, ensure_ascii=False)[:200]}"})
    elif t == "session":
        entree["detail"] = f"device {ev.get('etat')} {ev.get('platform') or ''}".strip()
    elif t in ("run_lance", "run_bilan"):
        entree.update({"type": "test", "detail": "exécution de tests " + ("lancée" if t == "run_lance" else "terminée")})
    else:
        entree["detail"] = t
    _evenement(s["id"], entree)


evenements.abonner(observer_evenement, TYPES_SUIVIS)


# =========================================================================== résultats et vues
def _resultats(s: dict) -> dict:
    a, b = s.get("photo_debut") or {"ecrans": {}, "transitions": []}, s.get("photo_fin") or photo()
    nouveaux = sorted(set(b["ecrans"]) - set(a["ecrans"]))
    modifies = sorted(k for k in set(a["ecrans"]) & set(b["ecrans"])
                      if (b["ecrans"][k]["elements"], b["ecrans"][k]["etats"], b["ecrans"][k]["changements"])
                      != (a["ecrans"][k]["elements"], a["ecrans"][k]["etats"], a["ecrans"][k]["changements"]))
    tl = timeline(s["id"])
    reseau = s.get("reseau") or {}
    return {"comportements": sum(e["type"] == "comportement" for e in tl), "refus": sum(e["type"] == "refus" for e in tl),
            "endpoints": reseau.get("endpoints", []), "endpoints_proposes": reseau.get("proposes", []),
            "nouveaux_ecrans": len(nouveaux), "ecrans_modifies": len(modifies), "ecrans_visites": len({e.get("ecran") for e in tl if e.get("ecran")}),
            "nouvelles_transitions": len(set(b["transitions"]) - set(a["transitions"])), "actions": sum(e["type"] == "action" for e in tl),
            "composants_ajoutes": sum(b["ecrans"][k]["elements"] - a["ecrans"].get(k, {"elements": 0})["elements"] for k in b["ecrans"]),
            "nouveaux": [{"id": k, "nom": b["ecrans"][k]["nom"]} for k in nouveaux], "modifies": [{"id": k, "nom": b["ecrans"][k]["nom"]} for k in modifies],
            "annotations": s.get("annotations", 0), "sensibles": s.get("sensibles", 0)}


def resultats(sid: str) -> dict:
    s = _lire(sid)
    return {**s, "resultats": s.get("resultats") or (_resultats({**s, "photo_fin": photo()}) if s.get("photo_debut") else None),
            "timeline": timeline(sid, 300)}


def comparer(a: str, b: str) -> dict:
    """Deux sessions : écrans et transitions connus à la fin de chacune, différences."""
    sa, sb = _lire(a), _lire(b)
    pa, pb = sa.get("photo_fin") or sa.get("photo_debut") or {"ecrans": {}, "transitions": []}, sb.get("photo_fin") or photo()
    return {"a": a, "b": b, "ecrans_a": len(pa["ecrans"]), "ecrans_b": len(pb["ecrans"]),
            "ajoutes": [pb["ecrans"][k]["nom"] for k in sorted(set(pb["ecrans"]) - set(pa["ecrans"]))],
            "retires": [pa["ecrans"][k]["nom"] for k in sorted(set(pa["ecrans"]) - set(pb["ecrans"]))],
            "transitions_ajoutees": len(set(pb["transitions"]) - set(pa["transitions"]))}


def vue_ensemble(avec_graphe: bool = True) -> dict:
    """Indicateurs de découverte calculés sur la carte et le Knowledge Graph (aucune valeur estimée).
    avec_graphe=False : carte et sessions seulement (immédiat) ; le graphe se calcule à part (graphe_ensemble)."""
    from atelier.discovery import carte

    k = {"ecrans": 0, "transitions": 0, "actions": 0, "composants": 0, "locators": 0, "sans_locator_stable": 0,
         "ecrans_avec_variantes": 0, "ecrans_modifies": 0, "a_nommer": 0}
    if carte.app_courante():
        ecr, tr = carte.ecrans(), carte.transitions()
        k["ecrans"], k["transitions"] = len(ecr), len(tr)
        k["actions"] = len({(t["de"], json.dumps(t.get("action") or {}, sort_keys=True)) for t in tr})
        for e in ecr:
            els = (e.get("elements") or {}).values()
            k["composants"] += len(els)
            for el in els:
                locs = [l for ls in (el.get("locators") or {}).values() for l in ls]
                k["locators"] += len(locs)
                if el.get("type") in carte.INTERACTIFS and not any(carte.robustesse(l) == "robuste" for l in locs):
                    k["sans_locator_stable"] += 1
            k["ecrans_avec_variantes"] += bool(e.get("etats"))
            k["ecrans_modifies"] += bool(e.get("a_revoir"))
            k["a_nommer"] += not e.get("nom")
    out = {"kpi": k, "sessions": len(lister()), "active": active(), "app": carte.app_courante()}
    return {**out, **graphe_ensemble()} if avec_graphe else out


def graphe_ensemble() -> dict:
    """Indicateurs du Knowledge Graph (une seule construction), avec la durée de chaque étape pour le diagnostic."""
    from atelier.discovery import connaissance
    from atelier.execution import depot_robot

    durees = {}
    t = time.time()
    inv = depot_robot.lire_depot()
    durees["depot_robot"] = round(time.time() - t, 2)
    t = time.time()
    g = connaissance.construire(inventaire=inv)
    durees["graphe"] = round(time.time() - t, 2)
    par_type = {}
    for n in g.noeuds.values():
        par_type[n.type] = par_type.get(n.type, 0) + 1
    a_valider = sum(n.statut == "à valider" for n in g.noeuds.values()) + sum(r.statut == "à valider" for r in g.relations.values())
    return {"fonctionnel": {"fonctionnalites": par_type.get("fonctionnalite", 0), "parcours": par_type.get("parcours", 0),
                            "regles": par_type.get("regle", 0), "endpoints": par_type.get("endpoint", 0)},
            "qualite": {"a_valider": a_valider, "valides": sum(n.statut == "validé" for n in g.noeuds.values())},
            "durees": durees, "volume": {"noeuds": len(g.noeuds), "relations": len(g.relations), "fichiers_robot": len(inv.get("fichiers") or {})}}


def navigation() -> dict:
    """Transitions, impasses (aucune sortie), écrans isolés (aucune entrée hors départ), transitions instables."""
    from atelier.discovery import carte

    if not carte.app_courante():
        return {"transitions": [], "impasses": [], "isoles": [], "instables": []}
    g = carte.graphe()
    noms = {n["id"]: n["nom"] or n["titre"] or n["id"] for n in g["nodes"]}
    sorties = {e["de"] for e in g["edges"] if e["type"] != "press_back"}
    entrees = {e["vers"] for e in g["edges"] if e["type"] != "press_back"}
    return {"depart": g["depart"], "noms": noms,
            "transitions": [{**e, "de_nom": noms.get(e["de"], e["de"]), "vers_nom": noms.get(e["vers"], e["vers"])} for e in g["edges"]],
            "impasses": [{"id": i, "nom": noms[i]} for i in noms if i not in sorties],
            "isoles": [{"id": i, "nom": noms[i]} for i in noms if i not in entrees and i != g["depart"]],
            "instables": [e["id"] for e in g["edges"] if e["essais"] and e["fiabilite"] < 0.8]}


def chemin(vers: str, depuis: str = "", plateforme: str = "", sans_retours: bool = False) -> dict:
    """Chemin le plus fiable vers un écran (carte.chemin : transitions réussies privilégiées)."""
    from atelier.discovery import carte

    g = carte.graphe()
    depuis = depuis or g["depart"]
    plateforme = plateforme or ((carte.config_app().get("plateformes") or ["web"])[0])
    c = carte.chemin(depuis, vers, plateforme, sans_retours=sans_retours)
    return {"depuis": depuis, "vers": vers, "plateforme": plateforme, "etapes": c or [], "trouve": c is not None}


# =========================================================================== actions depuis le Studio
def _reseau_session(s: dict) -> dict:
    """Appels réseau (web) observés pendant les périodes actives de la session, rapprochés du Knowledge Graph ;
    les endpoints non documentés sont proposés (à valider)."""
    from atelier.discovery import comportements

    if s["config"]["plateforme"] != "web":
        return {"endpoints": [], "proposes": [], "note": "mobile : observation réseau par proxy de test, non branchée"}
    journal = [x for x in comportements.journal_reseau(min((p.get("t0", 0) for p in s["periodes"]), default=0))
               if any(p.get("t0", 0) <= x["t"] <= p.get("t1", time.time()) for p in s["periodes"])]
    eps = comportements.rapprocher(comportements.endpoints(journal))
    try:
        proposes = comportements.proposer_endpoints([e for e in eps if not e["connu"]])
    except Exception:  # noqa: BLE001 - la proposition au graphe ne bloque pas l'arrêt de la session
        proposes = []
    return {"endpoints": eps, "proposes": proposes}


def _interdite_session(s: dict, element: dict) -> str:
    txt = f"{element.get('key') or ''} {element.get('libelle') or ''}".lower()
    return next((a for a in s["config"].get("actions_interdites") or [] if a.lower() in txt), "")


def agir(action: str, locator: str = "", element: dict | None = None, confirme: bool = False) -> dict:
    """Action déclenchée depuis le Studio sur le device / navigateur : classée puis autorisée (ou refusée) selon
    l'environnement de la session ; la transition est enregistrée dans la carte, les comportements observés
    (messages, éléments apparus / disparus) vont dans la timeline et deviennent des règles proposées."""
    from atelier.discovery import actions, classement, comportements, session
    from atelier.discovery.observation import observer

    s = active()
    if not s or s["statut"] != "En cours":
        raise PermissionError("Démarrer (ou reprendre) une session Discovery avant d'agir depuis le Studio.")
    if action not in ("tap", "press_back"):
        raise ValueError("Actions du Studio : tap, press_back (la saisie se fait à la main sur le device).")
    if not session.plateforme():
        raise RuntimeError("Aucun device ni navigateur connecté : « Connecter » dans le Studio.")
    avant = comportements.etat_ecran()
    ecran_avant = (observer([e for e in avant if e.get("key")]) or {}).get("id")
    el = dict(element or {})
    if action == "tap":
        if not locator:
            raise ValueError("Locator obligatoire.")
        el = next((e for e in avant if locator in (e.get("locators") or [])), None) or el
        interdite = _interdite_session(s, el)
        verdict = {"classe": "forbidden", "raison": f"action interdite pour la session (« {interdite} »)", "autorise": False,
                   "motif": "Action interdite par la configuration de la session."} if interdite else \
            classement.autorise(el, "guidee", s["config"].get("environnement", ""), confirme, s["config"]["app"],
                                autorisees=_autorisees_du_parcours(s))
    else:
        verdict = {"classe": "safe", "raison": "retour", "autorise": True, "motif": ""}
    libelle = el.get("libelle") or el.get("key") or locator or "retour"
    if not verdict["autorise"]:
        if not verdict.get("confirmation"):
            _evenement(s["id"], {"type": "refus", "detail": f"{libelle} : {verdict['motif']}"})
        return {**verdict, "execute": False}
    actions.tap(locator) if action == "tap" else actions.press_back()
    apres = comportements.etat_ecran()
    obs = observer([e for e in apres if e.get("key")])
    comps = comportements.comparer(avant, apres, libelle)
    if (obs or {}).get("id") != ecran_avant:  # changement d'écran : c'est une transition, seuls les messages comptent
        comps = [c for c in comps if c["type"] == "message"]
    for c in comps[:20]:
        _evenement(s["id"], {"type": "comportement", "detail": f"{c['type'].replace('_', ' ')} : {c['detail']}",
                             "ecran": (obs or {}).get("id")})
    regles = comportements.proposer_regles(comps, (obs or {}).get("nom") or (obs or {}).get("id", ""))
    return {**verdict, "execute": True, "ecran": obs, "comportements": comps, "regles_proposees": regles}


# =========================================================================== saisir et vérifier depuis le miroir
MODES_VERIFICATION = {"texte": "le texte affiché", "visible": "l'élément est affiché"}


def _session_et_element(locator: str, element: dict | None):
    from atelier.discovery import comportements, session
    from atelier.discovery.observation import observer

    s = active()
    if not s or s["statut"] != "En cours":
        raise PermissionError("Démarrer (ou reprendre) la session avant de saisir ou de vérifier.")
    if not session.plateforme():
        raise RuntimeError("Aucun device ni navigateur connecté.")
    if not locator:
        raise ValueError("Locator obligatoire.")
    etat = comportements.etat_ecran()
    el = next((e for e in etat if locator in (e.get("locators") or [])), None) or dict(element or {})
    ecran = (observer([e for e in etat if e.get("key")]) or {}).get("id", "")
    return s, el, ecran


def _autorisees_du_parcours(s: dict) -> list[str]:
    try:
        from atelier.discovery import parcours_utilisateur

        return parcours_utilisateur.actions_autorisees_session(s)
    except Exception:  # noqa: BLE001
        return []


def _consigner(s: dict, liste: str, entree: dict):
    """Saisie ou vérification gardée dans la session : relue, corrigée ou retirée ensuite (jeux de données du parcours)."""
    with _verrou:
        s = _lire(s["id"])
        s.setdefault(liste, []).append(entree)
        _ecrire(s)


def saisir(locator: str, valeur=None, element: dict | None = None, cle: str = "", nom: str = "", depuis: dict | None = None) -> dict:
    """L'automaticien renseigne un champ depuis le miroir de l'écran, de trois façons :
    - une valeur tapée : elle devient une donnée du parcours (variable du catalogue, profil du parcours ; secret au coffre) ;
    - une donnée existante du catalogue (depuis={"variable": CLE}) : elle rejoint le parcours, sa valeur ne change pas ;
    - un champ d'un jeu de données des tests (depuis={"jdd": JEU, "champ": c}) : sa valeur est reprise dans le parcours.
    Dans tous les cas la saisie se fait par la référence {{var:CLE}}, le jeu de données des tests du parcours est tenu à
    jour, et le scénario BDD généré dira « je renseigne … avec la donnée … », jamais la valeur."""
    from atelier.discovery import actions, donnees

    s, el, ecran = _session_et_element(locator, element)
    interdite = _interdite_session(s, el)
    if interdite:
        _evenement(s["id"], {"type": "refus", "detail": f"saisie refusée : action interdite pour la session (« {interdite} »)"})
        raise PermissionError(f"Saisie interdite par la configuration de la session (« {interdite} »).")
    libelle = (nom or el.get("libelle") or el.get("key") or "champ").strip()
    parcours = s["config"].get("parcours", "")
    depuis = depuis or {}
    if depuis.get("variable"):
        cle = str(depuis["variable"]).strip().upper()
        v = donnees.variable(cle)
        profil = donnees.ajouter_au_parcours(parcours, cle) if parcours else ""
        d = {"cle": cle, "nom": v["nom"], "profil": profil, "secret": v["sensibilite"] == "secrète", "reference": "{{var:" + cle + "}}",
             "valeur": "donnée du catalogue", "jdd": None}
        source = "catalogue"
    elif depuis.get("jdd"):
        from atelier.execution import jdd

        jeu, champ = str(depuis["jdd"]).strip(), str(depuis.get("champ") or "").strip()
        try:
            brut = ((jdd.lire(donnees._env_du_parcours(parcours) if parcours else "recette", jeu) or {}).get("donnees") or {})
        except (FileNotFoundError, KeyError):
            brut = {}
        nature = donnees.nature_champ(libelle, el.get("input_type") or "")
        if champ in brut:
            if isinstance(brut[champ], str) and "{{" in brut[champ]:
                raise ValueError(f"{jeu}.{champ} est calculé au run ({brut[champ]}) : choisir une donnée du catalogue, ou taper la valeur.")
            valeur_jeu, secret = brut[champ], nature["secret"] or bool(donnees.SECRET.search(champ.upper()))  # au coffre
        else:  # jeu écrit en Robot dans le dépôt (&{JEU}) : un champ sensible ou renvoyé ailleurs devient {{env:…}}
            valeur_jeu, reference = jdd.valeur_robot(jeu, champ)
            secret = nature["secret"] and not reference
        d = donnees.enregistrer_saisie((cle or champ).upper(), valeur_jeu, nom=libelle, type_=nature["type"], secret=secret,
                                       parcours=parcours, role="saisie")
        source = f"jdd {jeu}.{champ}"
    else:
        nature = donnees.nature_champ(libelle, el.get("input_type") or el.get("type_html") or "")
        d = donnees.enregistrer_saisie((cle or donnees.cle_de_libelle(libelle)).upper(), valeur, nom=libelle, type_=nature["type"],
                                       secret=nature["secret"], parcours=parcours, role="saisie")
        source = "saisie"
    reference = d["reference"]
    actions.type_text(locator, donnees.resoudre_saisie(reference, locator), affiche=reference)  # la valeur n'est jamais journalisée
    jeu_test = d.get("jdd") or (donnees.jdd_du_parcours(parcours) if parcours else None)
    _consigner(s, "saisies", {"date": _maintenant(), "ecran": ecran, "locator": locator, "champ": libelle, "variable": d["cle"],
                              "source": source})
    return {"execute": True, "variable": d["cle"], "nom": d["nom"], "valeur": d["valeur"], "secret": d["secret"], "profil": d["profil"],
            "source": source, "jdd": jeu_test}


def noter_saisie_navigateur(locator: str, valeur: str = "", libelle: str = "", sensible: bool = False, type_html: str = "", ecran: str = "") -> dict:
    """Saisie faite par l'automaticien directement dans le navigateur piloté (pas par le miroir) : même résultat que
    « saisir », sans rejouer le geste. La valeur devient une donnée du parcours (jeu de données de test) et le scénario
    dira « je renseigne … avec la donnée … ». Aucun champ n'est écarté : mot de passe, carte ou code sont des données de
    test comme les autres ; un champ de type mot de passe suit la règle existante des secrets (rangé au coffre)."""
    from atelier.discovery import donnees, session

    s = active()
    if not s or s["statut"] != "En cours":
        return {}
    libelle = (libelle or "champ").strip()
    cle = donnees.cle_de_libelle(libelle).upper()
    if valeur in (None, ""):  # champ vidé : la saisie est consignée, sans donnée
        session.action_faite("type_text", {"locator": locator, "text": ""})
        _consigner(s, "saisies", {"date": _maintenant(), "ecran": ecran, "locator": locator, "champ": libelle, "variable": cle, "source": "navigateur (champ vidé)"})
        return {"variable": cle, "gardee": False}
    nature = donnees.nature_champ(libelle, type_html)
    d = donnees.enregistrer_saisie(cle, valeur, nom=libelle, type_=nature["type"], secret=nature["secret"],
                                   parcours=s["config"].get("parcours", ""), role="saisie")
    session.action_faite("type_text", {"locator": locator, "text": d["reference"]})  # la référence, jamais la valeur, au fil de la session
    _consigner(s, "saisies", {"date": _maintenant(), "ecran": ecran, "locator": locator, "champ": libelle, "variable": d["cle"], "source": "navigateur"})
    return {"variable": d["cle"], "gardee": True}


def noter_saisie_agent(locator: str, texte: str) -> dict:
    """L'agent a saisi par le MCP (type_text) une donnée du référentiel ({{var:CLE}}) : la saisie est consignée dans la
    session comme celles du miroir et du navigateur, sur l'écran courant. Sans elle, le BDD généré oublierait l'étape
    « je renseigne … avec la donnée … » (le Checkout ne passe pas sans l'e-mail). Valable web et mobile."""
    from atelier.discovery import carte, donnees, session
    from atelier.discovery.observation import observer

    cles = donnees.REF_SAISIE.findall(texte or "")
    s = active()
    if not cles or not s or s["statut"] != "En cours":
        return {}
    ecran = ""
    try:
        ecran = (observer() or {}).get("id", "")
    except Exception:  # noqa: BLE001 — écran illisible : la saisie reste consignée, sans écran
        pass
    libelle = ""
    try:
        k = carte.cle_pour_locator(ecran, locator, session.etat.get("platform") or "") if ecran else ""
        libelle = ((carte.ecran(ecran).get("elements") or {}).get(k) or {}).get("libelle", "") if k else ""
    except Exception:  # noqa: BLE001
        pass
    for cle in dict.fromkeys(cles):
        nom = libelle
        if not nom:
            try:
                nom = donnees.variable(cle).get("nom") or ""
            except Exception:  # noqa: BLE001 — variable inconnue : son nom technique
                nom = ""
        _consigner(s, "saisies", {"date": _maintenant(), "ecran": ecran, "locator": locator, "champ": nom or cle.lower(),
                                  "variable": cle, "source": "agent"})
    return {"ecran": ecran, "variables": list(dict.fromkeys(cles))}


def verifier(locator: str, mode: str = "texte", element: dict | None = None, attendu=None, cle: str = "", nom: str = "") -> dict:
    """L'automaticien désigne une vérification sur le miroir : l'élément est affiché, ou il affiche un texte. La valeur
    attendue (le texte constaté, ou celui qu'il donne) devient une donnée du jeu de données (ATTENDU_…), modifiable
    ensuite ; le scénario BDD généré porte l'assertion à cet endroit du déroulé."""
    from atelier.discovery import donnees

    if mode not in MODES_VERIFICATION:
        raise ValueError(f"Vérification : {', '.join(MODES_VERIFICATION)}.")
    s, el, ecran = _session_et_element(locator, element)
    libelle = (nom or el.get("libelle") or el.get("key") or "élément").strip()
    constate = str(el.get("libelle") or "").strip()
    if mode == "texte" and not constate:
        # élément absent de la liste des composants de l'écran (un paragraphe de texte) : son texte est lu sur l'écran
        try:
            from atelier.discovery import session

            constate = " ".join(str(session.check_locator(locator).get("texte") or "").split())
        except Exception:  # noqa: BLE001 — illisible : le texte attendu donné fait foi, la conformité reste « non »
            constate = ""
    entree = {"date": _maintenant(), "ecran": ecran, "locator": locator, "element": libelle, "mode": mode, "present": bool(el.get("locators"))}
    if mode == "texte":
        attendu = constate if attendu in (None, "") else str(attendu)
        if not attendu:
            raise ValueError("Aucun texte affiché par cet élément : vérifier plutôt qu'il est affiché, ou donner le texte attendu.")
        d = donnees.enregistrer_saisie((cle or donnees.cle_de_libelle(libelle, "ATTENDU")).upper(), attendu, nom=f"{libelle} (attendu)",
                                       parcours=s["config"].get("parcours", ""), role="assertion")
        entree.update(variable=d["cle"], conforme=" ".join(attendu.split()) == " ".join(constate.split()))
    _consigner(s, "assertions", entree)
    # même date que la consigne : relie l'événement à sa version corrigée (ou retirée) lors de la génération du BDD
    _evenement(s["id"], {"date": entree["date"], "type": "assertion", "ecran": ecran, "locator": locator, "mode": mode,
                         "variable": entree.get("variable", ""), "element": libelle, "detail": f"{libelle} : " + (f"affiche la donnée {entree['variable']}" if mode == "texte" else "est affiché")})
    return {"execute": True, **{k: entree.get(k) for k in ("mode", "element", "variable", "conforme")}}


# =========================================================================== étapes prédéfinies (adb)
ETAPES_PREDEFINIES = {
    "preparer_sms": {"libelle": "Préparer la réception d'un SMS", "champ": False,
                     "aide": "Avant l'action qui envoie le SMS : seul un SMS reçu ensuite sera lu."},
    "otp": {"libelle": "Saisir l'OTP reçu par SMS", "champ": True,
            "aide": "Clique ensuite sur le champ du code : le code du SMS y est saisi (jamais affiché ni enregistré)."},
    "lien": {"libelle": "Ouvrir le lien reçu par SMS", "champ": False,
             "aide": "Le lien du SMS est ouvert sur l'appareil (application ou navigateur)."},
    "lien_recuperer": {"libelle": "Récupérer le lien reçu par SMS", "champ": False,
                       "aide": "Le lien est gardé dans la donnée de session LIEN_SMS, sans être ouvert."},
}  # textes des étapes BDD correspondantes et leur automatisation : generation/etapes_sms.py
FENETRE_SMS_MS = 120_000  # sans repère : un SMS des 2 dernières minutes


def etapes_predefinies(plateforme: str = "") -> list[dict]:
    """Étapes prédéfinies proposées pendant une session (Android : lecture des SMS par adb)."""
    dispo = plateforme in ("", "android")
    return [{"id": k, **{c: v[c] for c in ("libelle", "champ", "aide")}, "disponible": dispo,
             "raison": "" if dispo else "Lecture des SMS par adb : Android seulement."} for k, v in ETAPES_PREDEFINIES.items()]


def etape_predefinie(nom: str, locator: str = "", element: dict | None = None, delai_s: int = 90, expediteur: str = "",
                     lanceur=None, dormir=None) -> dict:
    """Étape prédéfinie jouée sur l'appareil de la session, puis consignée (le BDD généré la reprend, le test automatisé
    la rejoue avec les mêmes keywords) :
    - preparer_sms : repère (heure de l'appareil) ; seuls les SMS reçus ensuite sont lus ;
    - otp : attend le SMS, saisit son code dans le champ désigné ; le code n'est ni renvoyé, ni journalisé, ni écrit ;
    - lien / lien_recuperer : attend le SMS, garde le lien (donnée de session LIEN_SMS) et l'ouvre sur l'appareil (lien)."""
    from atelier.discovery import actions, donnees, session, sms

    if nom not in ETAPES_PREDEFINIES:
        raise ValueError(f"Étape prédéfinie : {', '.join(ETAPES_PREDEFINIES)}.")
    s = active()
    if not s or s["statut"] != "En cours":
        raise PermissionError("Démarrer (ou reprendre) la session avant une étape prédéfinie.")
    if (session.plateforme() or s["config"].get("plateforme")) != "android":
        raise ValueError("Étapes SMS : appareil Android de la session seulement (lecture par adb).")
    serial = s["config"].get("device", "")
    if serial == "navigateur":
        serial = ""
    ecran, entree = "", {"date": _maintenant(), "etape": nom}
    if nom == "otp":
        if not locator:
            raise ValueError("Désigner le champ du code OTP sur l'écran.")
        s, el, ecran = _session_et_element(locator, element)
        entree.update(locator=locator, champ=(el.get("libelle") or el.get("key") or "code OTP"))
    with _verrou:
        s = _lire(s["id"])
        repere = s.get("repere_sms")
    if nom == "preparer_sms":
        repere = sms.heure_appareil(serial, lanceur)
        resultat = {"repere": repere}
    else:
        if not repere:  # pas de repère : un SMS récent seulement (jamais une vieille opération)
            repere = sms.heure_appareil(serial, lanceur) - FENETRE_SMS_MS
        r = sms.attendre("code" if nom == "otp" else "lien", serial, repere, delai_s, expediteur=expediteur, lanceur=lanceur,
                         **({"dormir": dormir} if dormir else {}))
        repere = r["date"] + 1  # ce SMS est consommé : le suivant devra être plus récent
        entree["date"] = _maintenant()  # l'étape se place après l'attente, dans l'ordre réel du déroulé
        if nom == "otp":
            actions.type_text(locator, r["valeur"], affiche="{{otp}}")  # seule la référence est journalisée
            resultat = {"saisi": True}
        else:
            try:
                donnees.definir_contexte("LIEN_SMS", r["valeur"], "Lien reçu par SMS")
            except Exception:  # noqa: BLE001 — contexte indisponible : le lien est rendu quand même
                pass
            if nom == "lien":
                sms.ouvrir_lien(r["valeur"], serial, lanceur)
            resultat = {"lien": r["valeur"], "ouvert": nom == "lien"}
        entree["expediteur"] = r["expediteur"]
    with _verrou:
        s = _lire(s["id"])
        s["repere_sms"] = repere
        s.setdefault("predefinies", []).append(entree)
        _ecrire(s)
    _evenement(s["id"], {"date": entree["date"], "type": "predefinie", "etape": nom, "ecran": ecran, "locator": locator,
                         "detail": ETAPES_PREDEFINIES[nom]["libelle"]})
    return {"execute": True, "etape": nom, "libelle": ETAPES_PREDEFINIES[nom]["libelle"], **resultat}


def corriger_consigne(sid: str, liste: str, index: int, retirer: bool = False, **champs) -> dict:
    """Corriger (élément, mode) ou retirer une saisie ou une vérification consignée ; la valeur, elle, se modifie dans
    le jeu de données (la variable)."""
    if liste not in ("saisies", "assertions"):
        raise ValueError("Liste : saisies ou assertions.")
    with _verrou:
        s = _lire(sid)
        l = s.get(liste) or []
        if not 0 <= index < len(l):
            raise KeyError(f"{liste} : entrée {index} inconnue.")
        if retirer:
            l.pop(index)
        else:
            for k in ("element", "champ", "mode"):
                if k in champs and champs[k] not in (None, ""):
                    if k == "mode" and champs[k] not in MODES_VERIFICATION:
                        raise ValueError(f"Vérification : {', '.join(MODES_VERIFICATION)}.")
                    l[index][k] = str(champs[k])[:200]
            l[index]["corrige"] = _maintenant()
        s[liste] = l
        _ecrire(s)
    return {"saisies": s.get("saisies", []), "assertions": s.get("assertions", [])}
