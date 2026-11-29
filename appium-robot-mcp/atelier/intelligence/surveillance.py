"""Ce qu'il faut surveiller (QAFlow › Rapports › À surveiller, et le gadget « À traiter » de l'accueil).

Quatre vigies, toutes calculées sur ce que l'atelier a déjà lu (aucun appel réseau, rien d'écrit) :
- tests INSTABLES : ceux qui alternent réussi / échec d'une exécution à l'autre ;
- ce qui STAGNE : exécutions restées « à faire », en pause ou Stopped trop longtemps, campagnes sans exécution récente ;
- FRAÎCHEUR des données : date de chaque lecture de Xray / Jira, et ce qui reste à lire ;
- US PRÊTES À TESTER sans test : au statut de test dans Jira, dans un sprint en cours, sans aucun test lié.

Les seuils sont des constantes lisibles ; un indicateur sans donnée est dit absent, jamais estimé."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from atelier.intelligence.performance_campagnes import SEUILS_STAGNE  # noqa: E402 — une seule définition des seuils de stagnation

SEUILS = {"bascules": 2, "fenetre": 10, **SEUILS_STAGNE,
          "fraicheur_j": {"definitions": 7, "executions": 2, "plans": 2, "anomalies": 1, "historique": 1, "us": 2}}
PRETE_A_TESTER = re.compile(r"ready for (qa|functional|test)|functional test|qa testing|qa in progress|technical qa|[àa] tester|en (cours de )?test|recette|qualif", re.I)
_ANNULEE = re.compile(r"annul|cancel|abandon", re.I)


def _dt(texte: str) -> datetime | None:
    from atelier.intelligence import performance_campagnes

    return performance_campagnes._dt(texte)


def _copie() -> tuple[dict, str]:
    from atelier.discovery import carte
    from atelier.intelligence import patrimoine_xray

    return patrimoine_xray.charger() or {}, (carte.app_courante() if carte.app_courante() else "")


def _executions(pat: dict, slug: str) -> list[dict]:
    return sorted((e for e in pat.get("executions") or [] if not slug or not (e.get("applications") or []) or slug in e["applications"]),
                  key=lambda e: e.get("cree") or "")


# ----------------------------------------------------------------------------------------------- tests instables
def tests_instables(pat: dict | None = None, slug: str = "") -> list[dict]:
    """Tests dont le résultat a basculé (réussi ↔ échec) au moins SEUILS['bascules'] fois sur leurs SEUILS['fenetre']
    derniers résultats, toutes exécutions de l'application confondues. Un test toujours en échec n'est pas instable."""
    from atelier.execution import centre

    if pat is None:
        pat, slug = _copie()
    suites: dict = {}
    for e in _executions(pat, slug):
        for t, r in (e.get("runs") or {}).items():
            c = centre._classe_xray(r.get("statut"))
            if c in ("reussi", "echec"):
                suites.setdefault(t, []).append((c, e["cle"], (r.get("fin") or e.get("cree") or "")[:10]))
    resumes = {t["cle"]: t.get("resume", "") for t in pat.get("tests") or []}
    out = []
    for t, l in suites.items():
        l = l[-SEUILS["fenetre"]:]
        bascules = sum(1 for k in range(1, len(l)) if l[k][0] != l[k - 1][0])
        if bascules >= SEUILS["bascules"]:
            out.append({"cle": t, "resume": resumes.get(t, ""), "bascules": bascules, "resultats": len(l), "sequence": [x[0] for x in l],
                        "dernier": l[-1][0], "derniere_execution": l[-1][1], "date": l[-1][2],
                        "echecs": sum(1 for x in l if x[0] == "echec")})
    return sorted(out, key=lambda x: (-x["bascules"], -x["echecs"], x["cle"]))


# ----------------------------------------------------------------------------------------------- ce qui stagne
def stagnants(pat: dict | None = None, slug: str = "", maintenant: datetime | None = None) -> list[dict]:
    """Ce qui n'avance pas : exécution « à faire » depuis plus de 14 jours, « en cours » depuis plus de 7, en pause ou
    Stopped depuis plus de 2, campagne en cours sans exécution depuis 30 jours. L'ancienneté se compte depuis la dernière
    transition connue ; sans historique de statut, depuis la création du ticket (c'est dit)."""
    from atelier.execution import centre
    from atelier.intelligence import performance_campagnes as pc

    if pat is None:
        pat, slug = _copie()
    maintenant = maintenant or datetime.now(timezone.utc)
    seuil = {"a_faire": SEUILS["a_faire_j"], "en_cours": SEUILS["en_cours_j"], "pause": SEUILS["pause_j"], "stopped": SEUILS["stopped_j"]}
    libelle = {"a_faire": "à faire", "en_cours": "en cours d'exécution", "pause": "en pause", "stopped": "Stopped"}
    out = []
    for e in _executions(pat, slug):
        c = pc.classe(pc.EXECUTION, e.get("statut", ""))
        if c not in seuil:
            continue
        t = pc.temps(pc.EXECUTION, e["cle"], maintenant)
        if t and t["periodes"]:
            depuis, connu = _dt(t["periodes"][-1]["debut"]), t["historique"]
            c = t["periodes"][-1]["classe"] if t["historique"] else c
        else:
            depuis, connu = _dt(e.get("cree")), False
        if c not in seuil or not depuis:
            continue
        jours = (maintenant - depuis).total_seconds() / 86400
        if jours >= seuil[c]:
            out.append({"type": "execution", "cle": e["cle"], "resume": e.get("resume", ""), "statut": e.get("statut", ""), "classe": c, "jours": round(jours, 1),
                        "seuil_j": seuil[c], "depuis": depuis.isoformat()[:10], "historique": connu, "responsable": e.get("assigne") or "",
                        "motif": f"{libelle[c]} depuis {int(jours)} j" + ("" if connu else " (depuis sa création : historique des statuts non lu)")})
    for p in centre.plans_suivis():  # campagnes en cours sans exécution récente
        s = centre.suivi_plan(p["cle"])
        if pc.classe(pc.PLAN, s["plan"]["statut"] or p.get("statut", "")) != "en_cours":
            continue
        derniere = _dt((s["kpi"]["derniere"] or "") + "T00:00:00+00:00") if s["kpi"]["derniere"] else None
        jours = (maintenant - derniere).total_seconds() / 86400 if derniere else None
        if jours is None or jours >= SEUILS["campagne_sans_execution_j"]:
            out.append({"type": "plan", "cle": p["cle"], "resume": s["plan"]["resume"] or p.get("resume", ""), "statut": s["plan"]["statut"], "classe": "en_cours",
                        "jours": round(jours, 1) if jours is not None else None, "seuil_j": SEUILS["campagne_sans_execution_j"], "depuis": s["kpi"]["derniere"],
                        "historique": True, "responsable": "",
                        "motif": f"campagne en cours sans exécution depuis {int(jours)} j" if jours is not None else "campagne en cours sans aucune exécution connue"})
    ordre = {"stopped": 0, "pause": 1, "en_cours": 2, "a_faire": 3}
    return sorted(out, key=lambda x: (x["type"] == "plan", ordre.get(x["classe"], 9), -(x["jours"] or 0)))


# ----------------------------------------------------------------------------------------------- fraîcheur
def fraicheur(pat: dict | None = None, slug: str = "", maintenant: datetime | None = None) -> list[dict]:
    """Chaque lecture de Xray / Jira : sa date, son âge, et si elle est périmée au regard de son seuil. Ce qui n'a jamais
    été lu est dit « jamais », avec où le relire."""
    from atelier.intelligence import performance_campagnes as pc, testabilite_us

    if pat is None:
        pat, slug = _copie()
    maintenant = maintenant or datetime.now(timezone.utc)
    s = SEUILS["fraicheur_j"]

    def ligne(source, libelle, date, seuil, ou, detail=""):
        d = _dt(date) if date else None
        age = (maintenant - d).total_seconds() / 86400 if d else None
        return {"source": source, "libelle": libelle, "date": d.isoformat() if d else "", "age_j": round(age, 1) if age is not None else None, "seuil_j": seuil,
                "etat": "jamais" if age is None else "perime" if age > seuil else "ok", "ou": ou, "detail": detail}

    plans_app = (pat.get("plans_xray") or {}).get("application") == slug
    suivis = [p for p in (pat.get("plans_suivis") or {}).values() if not slug or p.get("application") in ("", slug)]
    out = [
        ligne("definitions", "Définitions des tests Xray", (pat.get("definitions_xray") or {}).get("date") or pat.get("date"), s["definitions"], "#tests/manuels",
              f"{len(pat.get('tests') or [])} test(s) en copie"),
        ligne("executions", "Test Executions Xray", (pat.get("executions_xray") or {}).get("date"), s["executions"], "#execution",
              f"{len(_executions(pat, slug))} exécution(s) en copie"),
        ligne("plans", "Plans de test suivis", min((p["date"] for p in suivis if p.get("date")), default="") if suivis else ((pat.get("plans_xray") or {}).get("date") if plans_app else ""),
              s["plans"], "#plans", f"{len(suivis)} plan(s) relu(s) ; date du plus ancien" if suivis else "aucun plan relu pour cette application"),
        ligne("anomalies", "Anomalies (Jira)", (pat.get("bugs_suivis") or {}).get("date"), s["anomalies"], "#plans/bugs"),
    ]
    try:
        v = pc.vue()["historique"]
        reste = len([x for x in pc._a_importer(120) if x[1] not in {e for e in _historises()}])
        out.append(ligne("historique", "Historique des statuts (durées)", v["dernier_import"], s["historique"], "#rapports/performance",
                         f"{v['entites']} ticket(s) historisé(s)" + (f", {reste} jamais lu(s)" if reste else "")))
        out[-1]["reste"] = reste
        if reste and out[-1]["etat"] == "ok":
            out[-1]["etat"] = "incomplet"
    except Exception:  # noqa: BLE001 — sans historique : la ligne dit « jamais »
        out.append(ligne("historique", "Historique des statuts (durées)", "", s["historique"], "#rapports/performance"))
    try:
        lus = [j["date"] for j in testabilite_us.journal("", 2000) if str(j.get("op", "")).startswith(("detect", "us_relue", "us_suivie"))]
        out.append(ligne("us", "User Stories des squads (Jira)", max(lus) if lus else "", s["us"], "#us", f"{len(testabilite_us.file())} US suivie(s)"))
    except Exception:  # noqa: BLE001
        out.append(ligne("us", "User Stories des squads (Jira)", "", s["us"], "#us"))
    return out


def _historises() -> set:
    from contextlib import closing

    from atelier.intelligence import performance_campagnes as pc

    with closing(pc._base()) as c:
        return {r["entity_id"] for r in c.execute("SELECT entity_id FROM entites WHERE historique = 1")}


# ----------------------------------------------------------------------------------------------- US prêtes sans test
def us_pretes_sans_test() -> list[dict]:
    """US dont le statut Jira dit qu'elles sont à tester (ou en test), sans aucun test lié, hors US annulées. Celles d'un
    sprint en cours d'abord."""
    from atelier.intelligence import testabilite_us

    noms = {e["projet_jira"]: e.get("nom") or e["projet_jira"] for e in testabilite_us.espaces()}
    out = []
    for u in testabilite_us._us().values():
        statut = u.get("statut_jira") or ""
        if u.get("espace") not in noms or u.get("tests_lies") or _ANNULEE.search(statut) or not PRETE_A_TESTER.search(statut):
            continue
        sprints = list((u.get("sprints") or {}).values())
        out.append({"cle": u["cle"], "resume": u.get("resume", ""), "squad": noms[u["espace"]], "statut_jira": statut, "assigne": u.get("assigne") or "",
                    "sprints": [s.get("nom", "") for s in sprints], "sprint_en_cours": any(s.get("etat") == "active" for s in sprints),
                    "conception": u.get("statut") or "", "cas": sum(c.get("statut") != "Regroupé" for c in u.get("cas") or [])})
    return sorted(out, key=lambda x: (not x["sprint_en_cours"], x["cas"] > 0, x["cle"]))


def vue(maintenant: datetime | None = None) -> dict:
    """Les quatre vigies d'un coup, avec leurs compteurs (pour l'accueil) et les seuils appliqués."""
    pat, slug = _copie()
    inst, stag, frais, us = tests_instables(pat, slug), stagnants(pat, slug, maintenant), fraicheur(pat, slug, maintenant), us_pretes_sans_test()
    return {"instables": inst, "stagnants": stag, "fraicheur": frais, "us_pretes": us, "seuils": SEUILS,
            "compte": {"instables": len(inst), "stagnants": len(stag), "us_pretes": len(us), "donnees_perimees": sum(1 for f in frais if f["etat"] != "ok")}}
