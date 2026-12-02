"""Fin de Discovery : quand l'automaticien clique « Arrêter » sur une session rattachée à un parcours, l'atelier enchaîne
sans autre clic ce qu'il faut pour que l'automatisation puisse démarrer :

1. graphe  : écrans et transitions de la session déjà dans la carte ; écrans traversés rattachés au parcours ;
2. mbt     : modèle comportemental du parcours reconstruit, chemins non couverts proposés (à qualifier, rien d'imposé) ;
3. bdd     : scénario BDD brouillon tiré du déroulé réel de la session (actions, saisies en données, vérifications
             faites à l'écran = assertions), rattaché au parcours. Un déroulé déjà couvert par un test existant n'est
             pas recopié : le test existant est cité ;
4. automatiser : prêt — la technologie par défaut de l'application est proposée ; le lancement reste un clic humain.

Chaque étape est journalisée dans studio/fin_discovery/<sid>.json (statut, détail, erreur). Une étape qui échoue
n'empêche jamais les suivantes ni l'arrêt de la session."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from atelier.domain import projet

ETAPES = {"graphe": "Graphe mis à jour", "mbt": "Modèle MBT du parcours", "bdd": "Scénario BDD", "automatiser": "Automatisation"}
_verrou = threading.Lock()


def _d() -> Path:
    return projet.PROJECT_DIR / "studio" / "fin_discovery"


def _f(sid: str) -> Path:
    if not sid.startswith("DS-") or "/" in sid or "\\" in sid:
        raise ValueError("Session de Discovery attendue (DS-…).")
    return _d() / f"{sid}.json"


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ecrire(b: dict):
    d = _d()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{b['session']}.tmp"
    tmp.write_text(json.dumps(b, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(_f(b["session"]))


def bilan(sid: str) -> dict | None:
    """État de la fin de Discovery d'une session (None : session sans parcours, ou pas encore arrêtée)."""
    f = _f(sid)
    if not f.exists():
        return None
    b = json.loads(f.read_text("utf-8"))
    if not b.get("fin") and _age_s(b.get("debut", "")) > DELAI_INTERROMPU_S:
        # l'atelier s'est arrêté pendant l'enchaînement : dit, au lieu d'un « en cours » sans fin
        for e in b["etapes"].values():
            if e["statut"] == "en attente":
                e.update(statut="erreur", detail="Interrompu (atelier arrêté pendant le traitement) : relancer la fin de Discovery.")
        b["interrompu"] = True
    b["termine"] = all(e["statut"] in ("ok", "erreur", "ignore") for k, e in b["etapes"].items() if k != "automatiser")
    return b


DELAI_INTERROMPU_S = 300


def _age_s(iso: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds()
    except (ValueError, TypeError):
        return 0.0


def relancer(sid: str) -> dict | None:
    """Rejoue l'enchaînement d'une session terminée (bilan interrompu ou en erreur)."""
    from atelier.discovery import sessions_discovery

    return enchainer(sessions_discovery._lire(sid))


def _etape(b: dict, nom: str, statut: str, detail: str = "", **donnees):
    b["etapes"][nom] = {"libelle": ETAPES[nom], "statut": statut, "detail": detail[:500], "date": _maintenant(), **donnees}
    _ecrire(b)


def enchainer(s: dict, rattachement: dict | None = None) -> dict | None:
    """À l'arrêt d'une session rattachée à un parcours : graphe, MBT, BDD, puis automatisation proposée."""
    pid = (s.get("config") or {}).get("parcours")
    if not pid:
        return None
    from atelier.discovery import parcours_utilisateur as pu

    b = {"session": s["id"], "parcours": pid, "parcours_nom": pid, "debut": _maintenant(),
         "etapes": {k: {"libelle": v, "statut": "en attente", "detail": ""} for k, v in ETAPES.items()}}
    with _verrou:
        _ecrire(b)  # le bilan existe avant toute lecture : une erreur ensuite y est écrite, pas avalée
        try:
            p = pu._lire(pid)
        except Exception as e:  # noqa: BLE001 — parcours supprimé ou illisible entre-temps
            for k in ETAPES:
                _etape(b, k, "erreur", f"Parcours {pid} introuvable ou illisible : {e}")
            b["fin"] = _maintenant()
            _ecrire(b)
            return bilan(s["id"])
        b["parcours_nom"] = p.get("nom") or pid
        _ecrire(b)
        for cle, etape in (("graphe", lambda: _graphe(b, s, rattachement)), ("mbt", lambda: _mbt(b, pid)),
                           ("bdd", lambda: _bdd(b, s, p)), ("automatiser", lambda: _automatiser(b))):
            try:
                etape()
            except Exception as e:  # noqa: BLE001 — une étape en erreur n'empêche jamais les suivantes
                _etape(b, cle, "erreur", f"{type(e).__name__} : {e}")
        b["fin"] = _maintenant()
        _ecrire(b)
    return bilan(s["id"])


def en_arriere_plan(s: dict, rattachement: dict | None = None) -> threading.Thread | None:
    """Lancé par l'arrêt de la session : l'arrêt rend la main tout de suite, le bilan se remplit ensuite."""
    if not (s.get("config") or {}).get("parcours"):
        return None
    t = threading.Thread(target=_sans_echec, args=(s, rattachement), daemon=True, name=f"fin-discovery-{s['id']}")
    t.start()
    return t


def _sans_echec(s: dict, rattachement: dict | None):
    try:
        enchainer(s, rattachement)
    except Exception:  # noqa: BLE001 — la fin de Discovery ne fait jamais échouer l'arrêt
        pass


def _graphe(b: dict, s: dict, rattachement: dict | None):
    try:
        from atelier.discovery import connaissance

        r = s.get("resultats") or {}
        connaissance.vider_cache()
        ecrans = (rattachement or {}).get("ecrans")
        _etape(b, "graphe", "ok", f"{r.get('nouveaux_ecrans', 0)} nouvel(aux) écran(s), {r.get('ecrans_modifies', 0)} enrichi(s), "
               f"{r.get('nouvelles_transitions', 0)} nouvelle(s) transition(s), {r.get('actions', 0)} action(s)"
               + (f" ; le parcours compte {ecrans} écran(s)" if ecrans is not None else ""),
               nouveaux_ecrans=r.get("nouveaux_ecrans", 0), ecrans_modifies=r.get("ecrans_modifies", 0),
               nouvelles_transitions=r.get("nouvelles_transitions", 0), ecrans_visites=r.get("ecrans_visites", 0),
               ecrans_parcours=ecrans, nouveaux=(r.get("nouveaux") or [])[:30],
               assertions=len(s.get("assertions") or []), saisies=len(s.get("saisies") or []))
    except Exception as e:  # noqa: BLE001
        _etape(b, "graphe", "erreur", str(e))


def _mbt(b: dict, pid: str):
    try:
        from atelier.generation import kanban
        from atelier.intelligence import mbt

        r = kanban.enrichir_mbt(pid)
        c = mbt.carte(r["modele"])
        n = c.get("compteurs") or {}
        _etape(b, "mbt", "ok", f"{n.get('etats', 0)} état(s), {n.get('transitions', 0)} transition(s) dont {n.get('transitions_sans_test', 0)} "
               f"sans test ; {len(r['propositions'])} chemin(s) à qualifier, {r['reutilises']} déjà couvert(s)",
               modele=r["modele"], propositions=r["propositions"][:20], reutilises=r["reutilises"],
               etats=n.get("etats", 0), transitions=n.get("transitions", 0), sans_test=n.get("transitions_sans_test", 0),
               hypotheses=n.get("hypotheses", 0), manques_modele=(c.get("manques_modele") or [])[:8])
    except Exception as e:  # noqa: BLE001
        _etape(b, "mbt", "erreur", str(e))


def _bdd(b: dict, s: dict, p: dict):
    from atelier.generation import parcours_bdd

    try:
        r = parcours_bdd.brouillon(session=s["id"], titre=p.get("nom") or "")
    except parcours_bdd.DejaCouvert as e:
        x = e.existant
        _etape(b, "bdd", "ok", f"Déroulé déjà couvert par {x['cle']} ({x.get('titre', '')}) : rien de recopié.",
               cle=x["cle"], titre=x.get("titre", ""), existant=True)
        return
    except Exception as e:  # noqa: BLE001
        _etape(b, "bdd", "erreur", str(e))
        return
    try:
        from atelier.generation import bdd

        m = bdd.charger(r["cle"])
        if m is not None and not m.get("parcours"):
            m["parcours"] = p["id"]
            bdd.sauver(m, auteur="atelier")
    except Exception:  # noqa: BLE001 — rattachement au parcours : confort, jamais bloquant
        pass
    gh = r.get("gherkin") or ""
    verifs = sum(1 for x in gh.splitlines() if x.strip().lower().startswith(("alors", "then")) or
                 (x.strip().lower().startswith(("et ", "and ")) and " affich" in x.lower()))
    _etape(b, "bdd", "ok", f"Brouillon {r['cle']} : {r.get('etapes', 0)} étape(s), {verifs} vérification(s) ; à relire (statut brouillon)",
           cle=r["cle"], gherkin=r.get("gherkin", "")[:4000], avertissements=(r.get("avertissements") or [])[:10],
           donnees=sorted(set(r.get("donnees") or []))[:30], existant=False)


def _automatiser(b: dict):
    try:
        from atelier.generation import technologies

        techno = technologies.par_defaut()
        cles = [b["etapes"]["bdd"].get("cle")] if b["etapes"]["bdd"].get("cle") else []
        if not cles:
            _etape(b, "automatiser", "ignore", "Pas de scénario BDD à automatiser.", technologie=techno)
            return
        libelle = technologies.obtenir(techno).libelle
        choix = [{"nom": x["nom"], "libelle": x["libelle"]} for x in technologies.lister() if x["disponible"]]
        _etape(b, "automatiser", "pret", f"Prêt : {', '.join(cles)} en {libelle}", technologie=techno,
               technologie_libelle=libelle, tests=cles, choix=choix)
    except Exception as e:  # noqa: BLE001
        _etape(b, "automatiser", "erreur", str(e))


def lancer_automatisation(sid: str, technologie: str = "", tests: list[str] | None = None) -> dict:
    """Clic « Automatiser » du bilan : la demande part à l'agent (boîte de l'atelier), technologie choisie ou par défaut."""
    from atelier.generation import perimetre

    b = bilan(sid)
    if not b:
        raise KeyError(f"Pas de fin de Discovery pour {sid}.")
    a = b["etapes"]["automatiser"]
    cles = [c for c in (tests or a.get("tests") or []) if c]
    if not cles:
        raise ValueError("Aucun scénario BDD à automatiser pour cette session.")
    r = perimetre.automatiser("tests", ",".join(cles), technologie or a.get("technologie") or "",
                              ecran=f"#fin-discovery/{sid}")
    b["etapes"]["automatiser"].update(statut="lance", demande=r.get("demande") or r.get("id") or "", date=_maintenant())
    _ecrire(b)
    return {**r, "bilan": bilan(sid)}


def attendre(sid: str, delai_s: float = 30) -> dict | None:
    """Pour les tests et l'API : attend la fin de l'enchaînement (sans IA, quelques secondes)."""
    fin = time.time() + delai_s
    while time.time() < fin:
        b = bilan(sid)
        if b and b.get("termine"):
            return b
        time.sleep(0.2)
    return bilan(sid)
