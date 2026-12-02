"""Performance des campagnes (dashboard QAFlow) : durées calculées sur l'historique des statuts. Jira est simulé."""
from datetime import datetime, timezone

import pytest

J = "2026-11-10T"


def _t(heure, de, vers, par="QE"):
    return {"de": de, "vers": vers, "date": f"{J}{heure}:00.000+0000", "par": par}


def test_exemple_du_cahier_des_charges_execution():
    """09:00 À faire · 09:30 En cours · 10:15 Pause · 10:45 En cours · 12:00 Stopped · 13:00 En cours · 14:00 Terminé."""
    from atelier.intelligence import performance_campagnes as pc

    ts = [_t("09:30", "À faire", "En cours d'exécution"), _t("10:15", "En cours d'exécution", "Pause"), _t("10:45", "Pause", "En cours d'exécution"),
          _t("12:00", "En cours d'exécution", "Stopped"), _t("13:00", "Stopped", "En cours d'exécution"), _t("14:00", "En cours d'exécution", "Terminé")]
    m = pc.mesures_execution(pc._dt(f"{J}09:00:00.000+0000"), "Terminé", ts, datetime(2026, 11, 12, tzinfo=timezone.utc))
    assert (m["attente_s"], m["actif_s"], m["pause_s"], m["stopped_s"], m["totale_s"], m["reprises"]) == (1800, 3 * 3600, 1800, 3600, 5 * 3600, 2)
    assert m["classe"] == "termine"
    # Stopped est une interruption DISTINCTE de la pause : chacune a son temps, aucune période n'est comptée deux fois
    assert m["attente_s"] + m["actif_s"] + m["pause_s"] + m["stopped_s"] == m["totale_s"]


def test_periode_ouverte_exclue_et_absence_d_historique_non_inventee():
    from atelier.intelligence import performance_campagnes as pc

    cree, maintenant = pc._dt(f"{J}09:00:00.000+0000"), datetime(2026, 11, 10, 18, 0, tzinfo=timezone.utc)
    m = pc.mesures_execution(cree, "Pause", [_t("09:30", "À faire", "En exécution"), _t("10:30", "En exécution", "En pause")], maintenant)
    assert (m["actif_s"], m["pause_s"], m["totale_s"], m["classe"]) == (3600, None, None, "pause")        # la pause en cours n'a pas de durée arrêtée
    sans = pc.mesures_execution(cree, "Terminé", [], maintenant)
    assert sans["historique"] is False and {sans[k] for k in ("attente_s", "actif_s", "pause_s", "stopped_s", "totale_s", "reprises")} == {None}   # N/A, jamais estimé
    assert pc.classe(pc.EXECUTION, "Stoppée - build") == "stopped" and pc.classe(pc.EXECUTION, "En exécution") == "en_cours"
    assert pc.classe(pc.PLAN, "Campagne en cours") == "en_cours" and pc.classe(pc.PLAN, "À cadrer") == "a_cadrer" and pc.classe(pc.PLAN, "Clôturé") == "cloture"


def test_durees_d_un_plan_cadrage_campagne_cycle():
    from atelier.intelligence import performance_campagnes as pc

    cree = pc._dt("2026-11-01T09:00:00.000+0000")
    ts = [{"de": "À cadrer", "vers": "Campagne en cours", "date": "2026-11-03T09:00:00.000+0000"},
          {"de": "Campagne en cours", "vers": "Clôturé", "date": "2026-11-10T09:00:00.000+0000"}]
    m = pc.mesures_plan(cree, "Clôturé", ts)
    assert (m["cadrage_s"], m["campagne_s"], m["cycle_s"], m["classe"]) == (2 * 86400, 7 * 86400, 9 * 86400, "cloture")
    en_cours = pc.mesures_plan(cree, "Campagne en cours", ts[:1])
    assert en_cours["cadrage_s"] == 2 * 86400 and en_cours["campagne_s"] is None and en_cours["cycle_s"] is None     # pas clôturé : rien d'arrêté
    rouvert = pc.mesures_plan(cree, "Campagne en cours", ts + [{"de": "Clôturé", "vers": "Campagne en cours", "date": "2026-11-12T09:00:00.000+0000"}])
    assert rouvert["classe"] == "en_cours" and rouvert["campagne_s"] is None


class FauxJira:
    enabled = True

    def __init__(self, tickets):
        self.tickets, self.lus = tickets, []

    def get(self, chemin):
        if chemin.endswith("/field"):
            return [{"id": "customfield_1", "name": "Type de campagne"}]
        cle = chemin.split("/issue/")[1].split("?")[0]
        self.lus.append(cle)
        return self.tickets[cle]


def _ticket(type_, statut, cree, histoires, projet="TAM", campagne="TNR", version="4.4"):
    return {"fields": {"issuetype": {"name": type_}, "status": {"name": statut}, "created": cree, "project": {"key": projet}, "summary": f"{type_} {statut}",
                       "assignee": {"displayName": "Salma"}, "fixVersions": [{"name": version}], "customfield_1": {"value": campagne}},
            "changelog": {"histories": [{"created": d, "author": {"displayName": par}, "items": [{"field": "status", "fromString": de, "toString": vers}]}
                                        for d, de, vers, par in histoires]}}


@pytest.fixture
def dashboard(projet, monkeypatch):
    from atelier.intelligence import performance_campagnes as pc

    tickets = {
        "TAM-1": _ticket("Test Plan", "Clôturé", "2026-11-01T09:00:00.000+0000", [("2026-11-03T09:00:00.000+0000", "À cadrer", "Campagne en cours", "Lead"),
                                                                                  ("2026-11-10T09:00:00.000+0000", "Campagne en cours", "Clôturé", "Lead")]),
        "TAM-2": _ticket("Test Plan", "À cadrer", "2026-11-20T09:00:00.000+0000", [], campagne="Qualification"),
        "TAM-10": _ticket("Test Execution", "Terminé", f"{J}09:00:00.000+0000", [(f"{J}09:30:00.000+0000", "À faire", "En exécution", "QE"),
                                                                                (f"{J}10:15:00.000+0000", "En exécution", "En pause", "QE"),
                                                                                (f"{J}10:45:00.000+0000", "En pause", "En exécution", "QE"),
                                                                                (f"{J}14:00:00.000+0000", "En exécution", "Terminé", "atelier")]),
        "TAM-11": _ticket("Test Execution", "En exécution", "2026-11-12T09:00:00.000+0000", [("2026-11-12T10:00:00.000+0000", "À faire", "En exécution", "QE")]),
        "TAM-12": _ticket("Test Execution", "Terminé", "2026-11-13T09:00:00.000+0000", [])}   # terminée sans historique : comptée, jamais mesurée
    cibles = [(pc.PLAN, "TAM-1", {"application": "demo"}), (pc.PLAN, "TAM-2", {"application": "demo"}),
              (pc.EXECUTION, "TAM-10", {"application": "demo", "mode": "automatique"}), (pc.EXECUTION, "TAM-11", {"application": "demo", "mode": "manuel"}),
              (pc.EXECUTION, "TAM-12", {"application": "demo", "mode": "manuel"})]
    monkeypatch.setattr(pc, "_a_importer", lambda jours: list(cibles))
    return pc, FauxJira(tickets), tickets


def test_import_de_l_historique_et_indicateurs_du_dashboard(dashboard):
    pc, jira, tickets = dashboard
    pc.noter_qaflow(pc.EXECUTION, "TAM-10", "Terminé", quand=f"{J}14:00:20.000+0000")   # l'atelier a terminé cette exécution : historisé à l'instant
    r = pc.importer(jira)
    assert r["entites"] == 5 and r["restantes"] == 0 and not r["erreurs"]
    h = pc.historique("TAM-10")
    assert [(x["new_status"], x["source"]) for x in h] == [("En exécution", "XRAY"), ("En pause", "XRAY"), ("En exécution", "XRAY"), ("Terminé", "QAFlow")]   # pas doublée
    assert h[-1]["transition_date"].startswith("2026-11-10T14:00:00") and all(x["changed_by"] for x in h)     # sa date réelle vient de Jira
    v = pc.vue(maintenant=datetime(2026, 11, 27, tzinfo=timezone.utc))
    p, e = v["plans"], v["executions"]
    assert p["compte"] == {"a_cadrer": 1, "en_cours": 0, "cloture": 1, "autre": 0}
    assert p["kpi"] == {"cadrage_s": 2 * 86400, "cadrage_n": 1, "campagne_s": 7 * 86400, "campagne_n": 1, "cycle_s": 9 * 86400, "cycle_n": 1}
    assert p["clotures_par_mois"] == [{"mois": "2026-11", "n": 1, "campagne_s": 7 * 86400, "cycle_s": 9 * 86400}]
    assert e["compte"] == {"a_faire": 0, "en_cours": 1, "pause": 0, "stopped": 0, "termine": 2, "autre": 0}
    assert (e["kpi"]["attente_s"], e["kpi"]["attente_n"]) == ((1800 + 3600) // 2, 2) and e["kpi"]["pause_s"] == 1800 and e["kpi"]["stopped_s"] is None
    assert e["kpi"]["totale_s"] == 5 * 3600 and e["kpi"]["totale_n"] == 1 and e["kpi"]["actif_s"] == 4 * 3600      # TAM-11 : période ouverte, exclue
    assert v["historique"]["sans_historique"] == ["TAM-2", "TAM-12"] or set(v["historique"]["sans_historique"]) == {"TAM-2", "TAM-12"}   # signalées
    assert {m["nom"]: m["n"] for m in e["par_mode"]} == {"automatique": 1, "manuel": 2}
    # filtres : ils s'appliquent aux cartes et aux séries à la fois
    f = pc.vue({"mode": "manuel"})
    assert f["executions"]["compte"]["termine"] == 1 and f["executions"]["kpi"]["totale_s"] is None and f["plans"]["compte"]["cloture"] == 1
    assert pc.vue({"type_campagne": "Qualification"})["plans"]["compte"] == {"a_cadrer": 1, "en_cours": 0, "cloture": 0, "autre": 0}
    assert pc.vue({"depuis": "2026-11-12"})["executions"]["compte"]["termine"] == 1 and pc.vue({"projet": "AUTRE"})["plans"]["lignes"] == []
    assert v["possibles"]["types_campagne"] == ["Qualification", "TNR"] and v["possibles"]["versions"] == ["4.4"]
    # un changement de statut dans Xray : relu, la clôture reste exploitable et l'entité close n'est plus relue
    tickets["TAM-11"]["fields"]["status"]["name"] = "Terminé"
    tickets["TAM-11"]["changelog"]["histories"].append({"created": "2026-11-12T12:00:00.000+0000", "author": {"displayName": "QE"},
                                                        "items": [{"field": "status", "fromString": "En exécution", "toString": "Terminé"}]})
    jira.lus.clear()
    pc.importer(jira)
    assert "TAM-11" in jira.lus and "TAM-1" not in jira.lus and "TAM-10" not in jira.lus
    assert pc.vue()["executions"]["compte"]["termine"] == 3
    x = next(l for l in pc.vue()["executions"]["lignes"] if l["cle"] == "TAM-11")
    assert (x["actif_s"], x["totale_s"]) == (2 * 3600, 3 * 3600)


def test_temps_passe_dans_chaque_statut_d_un_ticket(dashboard):
    """Plans de test : le temps du plan et de chaque exécution dans leurs statuts (frise, total par statut, mesures)."""
    pc, jira, _ = dashboard
    assert pc.temps(pc.PLAN, "TAM-1") is None                                   # jamais historisé : rien n'est estimé
    pc.importer(jira)
    maintenant = datetime(2026, 11, 27, tzinfo=timezone.utc)
    t = pc.temps(pc.PLAN, "TAM-1", maintenant)
    assert [(p["statut"], p["duree_s"], p["ouverte"]) for p in t["periodes"]] == [("À cadrer", 2 * 86400, False), ("Campagne en cours", 7 * 86400, False),
                                                                                 ("Clôturé", int((maintenant - pc._dt("2026-11-10T09:00:00.000+0000")).total_seconds()), True)]
    assert t["mesures"] == {"cadrage_s": 2 * 86400, "campagne_s": 7 * 86400, "cycle_s": 9 * 86400} and t["historique"]
    e = pc.temps(pc.EXECUTION, "TAM-10", maintenant)
    par = {x["statut"]: (x["duree_s"], x["passages"]) for x in e["par_statut"]}
    assert par["En exécution"] == (45 * 60 + 195 * 60, 2) and par["En pause"] == (30 * 60, 1) and par["À faire"] == (30 * 60, 1)
    assert e["mesures"]["actif_s"] == 4 * 3600 and e["mesures"]["totale_s"] == 5 * 3600 and e["mesures"]["reprises"] == 1
    sans = pc.temps(pc.EXECUTION, "TAM-12", maintenant)
    assert sans["historique"] is False and sans["mesures"]["totale_s"] is None and len(sans["periodes"]) == 1    # resté dans son statut : aucune durée arrêtée
    # une relecture sans préciser le type d'exécution garde celui déjà connu
    pc.lire_tickets([(pc.EXECUTION, "TAM-11", {"application": "demo"})], jira)
    assert next(x for x in pc.vue()["executions"]["lignes"] if x["cle"] == "TAM-11")["mode"] == "manuel"


def test_chronologie_des_plans_et_de_leurs_executions(dashboard, monkeypatch):
    """Digital Center QA — Pilotage : chaque plan et ses exécutions en périodes de statut, dans la fenêtre demandée."""
    from atelier.execution import centre
    from atelier.intelligence import patrimoine_xray

    pc, jira, _ = dashboard
    pc.importer(jira)
    monkeypatch.setattr(centre, "plans_suivis", lambda: [{"cle": "TAM-1", "roles": ["TNR"], "resume": "Plan TNR", "statut": "Clôturé"}])
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: {"plans_suivis": {"TAM-1": {"cle": "TAM-1", "resume": "Plan TNR", "executions": ["TAM-10", "TAM-12"]}}, "executions": [
        {"cle": "TAM-10", "cree": f"{J}09:00:00.000+0000", "statut": "Terminé", "resume": "run auto", "assigne": "Salma", "runs": {"T-1": {"statut": "PASSED"}, "T-2": {"statut": "FAILED"}}},
        {"cle": "TAM-12", "cree": "2026-11-13T09:00:00.000+0000", "statut": "Terminé", "resume": "sans historique", "runs": {}}]})
    c = pc.chronologie(0, datetime(2026, 11, 27, tzinfo=timezone.utc))
    plan = c["plans"][0]
    assert (plan["cle"], plan["roles"], plan["final"], [p["classe"] for p in plan["periodes"]]) == ("TAM-1", ["TNR"], True, ["a_cadrer", "en_cours", "cloture"])
    assert plan["fin"].startswith("2026-11-10T09:00") and c["debut"].startswith("2026-11-01")                 # un plan clos s'arrête à sa clôture
    e = {x["cle"]: x for x in plan["executions"]}
    assert [p["classe"] for p in e["TAM-10"]["periodes"]] == ["a_faire", "en_cours", "pause", "en_cours", "termine"] and e["TAM-10"]["historique"]
    assert (e["TAM-10"]["reussi"], e["TAM-10"]["echec"], e["TAM-10"]["tests"], e["TAM-10"]["responsable"]) == (1, 1, 2, "Salma")
    assert e["TAM-12"]["historique"] is False and len(e["TAM-12"]["periodes"]) == 1 and c["sans_historique"] == 1    # signalée, jamais découpée au hasard
    assert plan["compte"]["termine"] == 2
    # ce que la frise raconte : mesures de la fiche, alertes de stagnation, anomalies ouvertes
    assert e["TAM-10"]["mesures"]["actif_s"] > 0 and e["TAM-10"]["mesures"]["reprises"] == 1 and e["TAM-10"]["anomalies"] == []
    assert not e["TAM-10"]["stagne"] and not e["TAM-12"]["stagne"] and not plan["stagne"]                       # ce qui est terminé ne stagne pas
    assert set(c["seuils"]) >= {"a_faire_j", "en_cours_j", "stopped_j", "campagne_sans_execution_j"}
    assert pc.chronologie(7, datetime(2026, 11, 27, tzinfo=timezone.utc))["plans"] == []                         # hors de la fenêtre : rien
