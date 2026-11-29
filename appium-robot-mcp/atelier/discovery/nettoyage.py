"""Remettre au propre : supprimer un test proposé, remettre un parcours à zéro, supprimer un parcours.

Rien n'est détruit : ce qui sort du projet est DÉPLACÉ dans la corbeille du projet (`corbeille/<date>-<quoi>/`), d'où
on peut le reprendre à la main. Gardes : jamais pendant une session du parcours ; un test déjà publié dans Xray n'est
supprimé que sur demande explicite (le test Xray, lui, n'est jamais touché) ; les écrans de la carte ne sont supprimés
que si on le demande, et seulement ceux qu'aucun autre parcours ni aucun test n'utilise. Chaque nettoyage est journalisé.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from atelier.domain import projet


def _corbeille(quoi: str) -> Path:
    d = Path(projet.PROJECT_DIR) / "corbeille" / f"{time.strftime('%Y%m%d-%H%M%S')}-{quoi}"[:120]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _deplacer(f: Path, corbeille: Path, sous: str = "") -> bool:
    f = Path(f)
    if not f.exists():
        return False
    cible = corbeille / sous
    cible.mkdir(parents=True, exist_ok=True)
    shutil.move(str(f), str(cible / f.name))
    return True


def _journal(action: str, **detail) -> None:
    d = Path(projet.PROJECT_DIR) / "corbeille"
    d.mkdir(parents=True, exist_ok=True)
    try:
        from atelier.domain import roles

        qui = roles.utilisateur()
    except Exception:  # noqa: BLE001
        qui = ""
    with (d / "journal.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": action, "par": qui, **detail}, ensure_ascii=False, default=str) + "\n")


def _vider_memo(memo) -> None:
    """Les listes lues « une fois pendant le calcul d'un écran » ne doivent pas survivre à une suppression."""
    for nom in ("vider", "oublier", "reinitialiser", "effacer"):
        f = getattr(memo, nom, None)
        if callable(f):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass
            return


# --------------------------------------------------------------------------- tests proposés (scénarios BDD)
def _scenarios_du_parcours(pid: str) -> list[dict]:
    from atelier.generation import bdd, conception

    out = []
    try:  # les scénarios générés par le MBT portent le modèle du parcours, pas le parcours lui-même
        from atelier.discovery import parcours_utilisateur as pu
        from atelier.domain import comportement as cm

        modele = cm.identifiant("parcours", pu._lire(pid).get("noeud") or "")
    except Exception:  # noqa: BLE001
        modele = ""
    for b in bdd.lister():
        m = bdd.charger(b["cle"]) or {}
        if m.get("parcours") != pid and not (modele and (m.get("mbt") or {}).get("model_id") == modele):
            continue
        try:
            xray = conception.cle_xray_du_scenario(b["cle"]) or ""
        except Exception:  # noqa: BLE001
            xray = ""
        out.append({"cle": b["cle"], "titre": m.get("titre") or b.get("titre") or b["cle"], "statut": m.get("statut") or "", "xray": xray})
    return out


def supprimer_test(cle: str, forcer: bool = False) -> dict:
    """Supprime un test proposé (scénario BDD et son .feature) : déplacé dans la corbeille. Un test déjà publié dans Xray
    demande forcer=True ; le test Xray lui-même n'est jamais supprimé par l'atelier."""
    from atelier.domain import memo, roles
    from atelier.generation import bdd, conception

    roles.exiger("construire")
    if not (bdd.charger(cle) or {}):
        raise KeyError(f"Test inconnu : {cle}")
    try:
        xray = conception.cle_xray_du_scenario(cle) or ""
    except Exception:  # noqa: BLE001
        xray = ""
    if xray and not forcer:
        raise PermissionError(f"Ce test est publié dans Xray ({xray}) : le supprimer ici ne le retire pas de Xray. Confirmer pour le supprimer quand même.")
    c = _corbeille(f"test-{bdd._slug(cle)}")
    faits = [f.name for f in bdd._fichiers(cle) if _deplacer(f, c, "bdd")]
    _vider_memo(memo)
    _journal("test supprimé", cle=cle, xray=xray, corbeille=str(c), fichiers=faits)
    return {"cle": cle, "xray": xray, "fichiers": faits, "corbeille": str(c)}


# --------------------------------------------------------------------------- parcours
def _sessions_du_parcours(pid: str) -> list[dict]:
    from atelier.discovery import sessions_discovery

    return [s for s in sessions_discovery.lister() if (s.get("config") or {}).get("parcours") == pid]


def _ecrans_propres(q: dict) -> list[str]:
    """Écrans que seul ce parcours utilise : dans aucun autre parcours, traversés par aucun test, non importés du dépôt."""
    from atelier.discovery import carte, parcours_utilisateur as pu

    ailleurs = {e for p in pu.lister(archives=True) if p["id"] != q["id"] for e in (pu._lire(p["id"]).get("ecrans") or [])}
    out = []
    for eid in dict.fromkeys(q.get("ecrans") or []):
        try:
            e = carte.ecran(eid)
        except KeyError:
            continue
        if e["id"] not in ailleurs and not e.get("utilise_par") and not e.get("importe_de"):
            out.append(e["id"])
    return out


def ecrans_sans_parcours() -> list[dict]:
    """Écrans de la carte que plus aucun parcours n'utilise, qu'aucun test ne traverse et qui ne viennent pas du dépôt :
    ce qui reste d'un parcours remis à zéro sans ses écrans. La carte appartient à l'application, pas au parcours : ces
    écrans et leurs transitions restent visibles dans le Knowledge Graph tant qu'on ne les retire pas."""
    from atelier.discovery import carte, parcours_utilisateur as pu

    pris = set()
    for p in pu.lister(archives=True):
        q = pu._lire(p["id"])
        for e in list(q.get("ecrans") or []) + [q.get("point_depart_ecran") or ""]:
            try:
                pris.add(carte.ecran(e)["id"]) if e else None
            except KeyError:
                continue
    ts = carte.transitions()
    return [{"id": e["id"], "libelle": e.get("nom") or e.get("titre") or e["id"],
             "transitions": sum(1 for t in ts if e["id"] in (t["de"], t["vers"]))}
            for e in carte.ecrans() if e["id"] not in pris and not e.get("utilise_par") and not e.get("importe_de")]


def nettoyer_la_carte() -> dict:
    """Retire de la carte les écrans sans parcours (voir ecrans_sans_parcours) et leurs transitions : corbeille d'abord."""
    from atelier.discovery import carte, connaissance
    from atelier.domain import roles

    roles.exiger("construire")
    orphelins = ecrans_sans_parcours()
    if not orphelins:
        return {"ecrans": 0, "transitions": 0}
    c = _corbeille("carte")
    (c / "ecrans").mkdir(parents=True, exist_ok=True)
    avant = len(carte.transitions())
    shutil.copy2(carte._dir(None) / "transitions.yaml", c / "transitions.yaml") if (carte._dir(None) / "transitions.yaml").exists() else None
    for o in orphelins:
        f = carte._dir(None) / "ecrans" / f"{o['id']}.yaml"
        if f.exists():
            shutil.copy2(f, c / "ecrans" / f.name)
        carte.supprimer_ecran(o["id"])
    try:
        connaissance.vider_cache()
        from atelier.intelligence import mbt

        mbt.vider_cache()
    except Exception:  # noqa: BLE001
        pass
    bilan = {"ecrans": len(orphelins), "transitions": avant - len(carte.transitions()), "libelles": [o["libelle"] for o in orphelins]}
    _journal("carte nettoyée", corbeille=str(c), **bilan)
    return {**bilan, "corbeille": str(c)}


def apercu(pid: str) -> dict:
    """Ce qu'un nettoyage du parcours toucherait (lecture seule)."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.domain import comportement as cm

    q = pu._lire(pid)
    mid = cm.identifiant("parcours", q.get("noeud") or "")
    sessions = _sessions_du_parcours(pid)
    tests = _scenarios_du_parcours(pid)
    propres = _ecrans_propres(q)
    nom = lambda i: (lambda e: e.get("nom") or e.get("titre") or e["id"])(carte.ecran(i))  # noqa: E731
    return {"id": pid, "nom": q.get("nom"), "ecrans": len(q.get("ecrans") or []), "sessions": len(sessions),
            "session_en_cours": any(s.get("statut") in ("En cours", "En pause") for s in sessions),
            "tests": tests, "tests_publies": [t["cle"] for t in tests if t["xray"]],
            "modele_mbt": bool(cm.charger(mid)), "ecrans_propres": [{"id": i, "libelle": nom(i)} for i in propres],
            "sans_parcours": ecrans_sans_parcours()}


def _vider(pid: str, corbeille: Path, ecrans: bool, tests_publies: bool) -> dict:
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.domain import comportement as cm, declarations, memo

    q = pu._lire(pid)
    a = apercu(pid)
    if a["session_en_cours"]:
        raise ValueError("Une session de ce parcours est en cours : la terminer avant de nettoyer.")
    bilan = {"liens": 0, "sessions": 0, "tests": 0, "tests_gardes": [], "modele_mbt": False, "ecrans_supprimes": 0}
    propres = [x["id"] for x in a["ecrans_propres"]] if ecrans else []
    # liens parcours → écran du Knowledge Graph
    relations = declarations.charger()["relations"]
    for rid, r in list(relations.items()):
        if rid.startswith(f"{q.get('noeud')}|contient|ecran:"):
            try:
                declarations.supprimer_relation(rid, r.get("statut", "validé"))
                bilan["liens"] += 1
            except Exception:  # noqa: BLE001 — lien déjà parti
                pass
    # sessions Discovery du parcours et leurs données de contexte
    from atelier.discovery import sessions_discovery

    for s in _sessions_du_parcours(pid):
        for f in sessions_discovery._d().glob(f"*{s['id']}*"):
            _deplacer(f, corbeille, "sessions")
        ctx = Path(projet.PROJECT_DIR) / "discovery" / "donnees" / "contextes" / f"{s['id'].lower().replace('-', '_')}.json"
        _deplacer(ctx, corbeille, "contextes")
        bilan["sessions"] += 1
    # tests proposés (scénarios BDD rattachés au parcours)
    from atelier.generation import bdd

    for t in a["tests"]:
        if t["xray"] and not tests_publies:
            bilan["tests_gardes"].append(t["cle"])
            continue
        for f in bdd._fichiers(t["cle"]):
            _deplacer(f, corbeille, "bdd")
        bilan["tests"] += 1
    # modèle MBT du parcours et ses versions
    mid = cm.identifiant("parcours", q.get("noeud") or "")
    bilan["modele_mbt"] = _deplacer(cm._fichier(mid), corbeille, "comportement")
    _deplacer(cm.dossier() / "versions" / mid, corbeille, "comportement/versions")
    # écrans que seul ce parcours utilisait (sur demande)
    for eid in propres:
        try:
            e = carte.ecran(eid)
            (corbeille / "ecrans").mkdir(parents=True, exist_ok=True)
            shutil.copy2(carte._dir(None) / "ecrans" / f"{e['id']}.yaml", corbeille / "ecrans" / f"{e['id']}.yaml")
            carte.supprimer_ecran(e["id"])
            bilan["ecrans_supprimes"] += 1
        except Exception:  # noqa: BLE001 — écran déjà parti
            pass
    _vider_memo(memo)
    try:
        connaissance.vider_cache()
    except Exception:  # noqa: BLE001
        pass
    try:
        from atelier.intelligence import mbt

        mbt.vider_cache()
    except Exception:  # noqa: BLE001
        pass
    return bilan


def remettre_a_zero(pid: str, ecrans: bool = False, tests_publies: bool = False) -> dict:
    """Le parcours repart de son cadrage : ses écrans, ses sessions, son modèle MBT et ses tests proposés sortent (corbeille).
    Le cadrage (nom, objectif, point de départ en texte, résultat attendu) est gardé. ecrans=True : supprime aussi de la
    carte les écrans que seul ce parcours utilisait. tests_publies=True : supprime aussi les tests déjà publiés dans Xray."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.domain import roles

    roles.exiger("construire")
    c = _corbeille(f"parcours-zero-{pid}")
    with pu._verrou:
        shutil.copy2(pu._d() / f"{pid}.json", c / f"{pid}.json")  # le parcours tel qu'il était
        bilan = _vider(pid, c, ecrans, tests_publies)
        q = pu._lire(pid)
        for k in ("ecrans", "ecrans_retires", "sessions", "deroules"):
            if isinstance(q.get(k), list):
                q[k] = []
        for k in ("ecrans_hors_perimetre", "valide", "point_arrivee_ecran"):  # la validation portait sur les écrans partis
            q.pop(k, None)
        q["point_depart_ecran"] = ""
        pu._journal(q, "remis à zéro", detail=f"{bilan['liens']} lien(s), {bilan['sessions']} session(s), {bilan['tests']} test(s) proposés ; corbeille {c.name}")
        q["modifie"] = pu._maintenant()
        pu._ecrire(q)
    _journal("parcours remis à zéro", parcours=pid, corbeille=str(c), **bilan)
    return {"id": pid, "corbeille": str(c), **bilan}


def supprimer_parcours(pid: str, ecrans: bool = False, tests_publies: bool = False) -> dict:
    """Supprime le parcours et tout ce qui en dépend (voir remettre_a_zero) : le tout part à la corbeille."""
    from atelier.discovery import connaissance, parcours_utilisateur as pu
    from atelier.domain import roles

    roles.exiger("construire")
    pu._lire(pid)  # parcours inconnu : erreur avant de créer une corbeille
    c = _corbeille(f"parcours-{pid}")
    with pu._verrou:
        q = pu._lire(pid)
        lies = apercu(pid)["tests_publies"]
        if lies and not tests_publies:  # avant tout déplacement : rien n'est fait à moitié
            raise PermissionError(f"Tests liés à Xray rattachés à ce parcours ({', '.join(lies)}) : confirmer leur suppression, "
                                  "ou garder le parcours et le remettre à zéro.")
        bilan = _vider(pid, c, ecrans, tests_publies)
        _deplacer(pu._d() / f"{pid}.json", c)
        pu._index.update(cle=None, valeur={})
    try:
        connaissance.vider_cache()
    except Exception:  # noqa: BLE001
        pass
    _journal("parcours supprimé", parcours=pid, nom=q.get("nom"), corbeille=str(c), **bilan)
    return {"id": pid, "supprime": True, "corbeille": str(c), **bilan}
