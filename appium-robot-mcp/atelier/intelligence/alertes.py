"""Alertes : uniquement les bugs possibles de l'application, en une liste courte de travail (menu Alertes de QA Intelligent).

Trois sources, rien d'autre (une règle seulement « à valider » ou « à vérifier » n'est pas une alerte) :
  1. écart : une règle de la connaissance contredite par l'observation (en rouge dans Connaissance › Règles) ;
  2. constat : une anomalie signalée par la QA depuis une règle (affichage incohérent, valeur fausse, accessibilité
     trompeuse) ; l'agent, lui, dépose son constat comme vérification avec « ecart » (mbt_deposer_propositions) : sa
     règle passe en écart, donc en source 1 ;
  3. échec : le dernier run réel d'un test échoue sur une cause « défaut de l'application » (Failure Analysis : confirmée
     par la QA ou la plus probable), pas un locator, l'environnement ou une donnée.
La QA tranche chaque alerte : « bug » (gardée, marquée bug confirmé), « normal » (comportement voulu : l'alerte sort de la
liste), « à revoir » (gardée, marquée). Décisions et constats signalés : connaissance/alertes.json du projet.
"""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime

from atelier.domain import projet

DECISIONS = {"bug": "Bug confirmé", "normal": "Comportement normal", "a_revoir": "À revoir"}
SOURCES = {"ecart": "Règle contredite", "constat": "Constat d'anomalie", "echec": "Échec de test (défaut de l'application)"}
_verrou = threading.RLock()


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _f():
    return projet.PROJECT_DIR / "connaissance" / "alertes.json"


def _lire() -> dict:
    try:
        d = json.loads(_f().read_text("utf-8"))
        return {"decisions": dict(d.get("decisions") or {}), "constats": list(d.get("constats") or [])}
    except (OSError, ValueError):
        return {"decisions": {}, "constats": []}


def _ecrire(d: dict):
    _f().parent.mkdir(parents=True, exist_ok=True)
    _f().write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")


def _ecarts() -> list[dict]:
    from atelier.intelligence import qaflow

    out = []
    for r in qaflow.regles_connaissance().get("regles") or []:
        if not r.get("ecarts"):
            continue
        preuves = [v.get("preuve") for v in r.get("verifications") or [] if v.get("ecart") and v.get("preuve")]
        out.append({"id": f"ecart:{r['id']}", "source": "ecart", "titre": r.get("texte", ""), "detail": " · ".join(r["ecarts"]),
                    "ecran": r.get("ecran", ""), "module": r.get("module", ""), "preuves": preuves[:3], "date": r.get("maj", ""),
                    "lien": "#connaissance", "regle": r["id"]})
    return out


def _echecs() -> list[dict]:
    from atelier.execution import echecs
    from atelier.generation import maintenance

    try:
        evts = echecs.collecter()
        derniers = {t["id"]: (t.get("dernier") or {}).get("statut") for s in maintenance.vue()["suites"] for t in s["tests"]}
    except Exception:  # noqa: BLE001 — pas de run lisible : aucune alerte d'échec
        return []
    out, vus = [], set()
    for e in evts:  # du plus récent au plus ancien : le dernier échec de chaque test
        if e["test_id"] in vus:
            continue
        vus.add(e["test_id"])
        cat = e.get("categorie_confirmee") or e.get("categorie_probable")
        if cat != "Application Defect" or derniers.get(e["test_id"], "FAIL") != "FAIL":
            continue
        out.append({"id": f"echec:{e['test_id']}", "source": "echec", "titre": e["nom"], "detail": e["message"][:400],
                    "ecran": "", "module": "", "preuves": [f"run {e['run']}"], "date": e["date"],
                    "lien": f"#echecs/{e['id']}", "confirmee_par_qa": bool(e.get("categorie_confirmee"))})
    return out


def signaler(titre: str, detail: str = "", ecran: str = "", regle: str = "", preuve: str = "", par: str = "") -> dict:
    """Constat d'anomalie signalé (par la QA depuis une règle, ou par l'agent) : il devient une alerte à trancher."""
    titre = " ".join(str(titre or "").split())[:300]
    if not titre:
        raise ValueError("Constat vide : dire ce qui paraît anormal.")
    cid = "constat:" + hashlib.sha1(f"{regle}|{titre}".encode()).hexdigest()[:10]
    c = {"id": cid, "source": "constat", "titre": titre, "detail": " ".join(str(detail or "").split())[:800], "ecran": str(ecran or "")[:120],
         "module": "", "preuves": [str(preuve)[:300]] if preuve else [], "date": _maintenant(), "lien": "#connaissance",
         "regle": str(regle or ""), "par": par or "automaticien"}
    with _verrou:
        d = _lire()
        d["constats"] = [x for x in d["constats"] if x["id"] != cid] + [c]
        _ecrire(d)
    return c


def decider(aid: str, decision: str, commentaire: str = "", par: str = "") -> dict:
    if decision not in DECISIONS:
        raise ValueError(f"Décision : {', '.join(DECISIONS)}.")
    with _verrou:
        d = _lire()
        d["decisions"][aid] = {"decision": decision, "commentaire": str(commentaire or "")[:800], "par": par or "automaticien",
                               "date": _maintenant()}
        _ecrire(d)
    return {"id": aid, **d["decisions"][aid]}


def rouvrir(aid: str) -> dict:
    with _verrou:
        d = _lire()
        d["decisions"].pop(aid, None)
        _ecrire(d)
    return {"id": aid, "rouverte": True}


def lister(avec_normales: bool = False) -> dict:
    """Alertes à traiter (bugs possibles), les plus graves d'abord : bug confirmé, à revoir, puis nouvelles. Une alerte
    jugée « comportement normal » sort de la liste (avec_normales=True pour la revoir)."""
    d = _lire()
    toutes = _ecarts() + list(d["constats"]) + _echecs()
    out = []
    for a in toutes:
        dec = d["decisions"].get(a["id"])
        if dec and dec["decision"] == "normal" and not avec_normales:
            continue
        out.append({**a, "source_libelle": SOURCES.get(a["source"], a["source"]), "decision": dec})
    rang = {"bug": 0, "a_revoir": 1, None: 2, "normal": 3}
    out.sort(key=lambda a: str(a.get("date") or ""), reverse=True)                  # les plus récentes d'abord…
    out.sort(key=lambda a: rang.get((a["decision"] or {}).get("decision"), 2))      # … dans chaque groupe (tri stable)
    a_traiter = sum(1 for a in out if not a["decision"])
    return {"alertes": out, "a_traiter": a_traiter, "bugs": sum(1 for a in out if (a["decision"] or {}).get("decision") == "bug"),
            "decisions": DECISIONS, "sources": SOURCES}


def compteur() -> int:
    """Alertes sans décision (le badge du menu)."""
    try:
        return lister()["a_traiter"]
    except Exception:  # noqa: BLE001
        return 0
