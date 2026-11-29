"""Suivi d'un Test Plan (QAFlow › Plans de test) : derniers statuts de ses tests et évolution exécution après exécution."""


def test_dernier_statut_et_evolution_d_un_plan(projet, monkeypatch):
    from atelier.execution import centre
    from atelier.intelligence import patrimoine_xray

    copie = {"tests": [{"cle": "T-1", "resume": "Connexion"}, {"cle": "T-2", "resume": "Virement"}, {"cle": "T-3", "resume": "Solde"}],
             "plans_suivis": {"P-1": {"cle": "P-1", "resume": "TNR", "statut": "Ouvert", "tests": ["T-1", "T-2", "T-3"], "executions": ["E-1", "E-2"],
                                      "date": "2026-11-27T10:00:00+01:00", "application": ""}},
             "executions": [
                 {"cle": "E-2", "cree": "2026-11-20T10:00:00", "resume": "run 2", "plans": [{"cle": "P-1"}],
                  "runs": {"T-1": {"statut": "PASSED", "fin": "2026-11-20T10:05:00"}, "T-2": {"statut": "PASSED", "fin": "2026-11-20T10:06:00"}}},
                 {"cle": "E-1", "cree": "2026-11-10T10:00:00", "resume": "run 1", "plans": [{"cle": "P-1"}],
                  "runs": {"T-1": {"statut": "PASSED"}, "T-2": {"statut": "FAILED"}, "T-3": {"statut": "TODO"}}},
                 {"cle": "E-9", "cree": "2026-11-21T10:00:00", "plans": [{"cle": "AUTRE"}], "runs": {"T-1": {"statut": "FAILED"}}}]}
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: copie)
    s = centre.suivi_plan("p-1")
    assert [x["cle"] for x in s["serie"]] == ["E-1", "E-2"]                                    # de la plus ancienne à la plus récente, celles du plan seulement
    assert [(x["reussi"], x["echec"], x["non_execute"]) for x in s["serie"]] == [(1, 1, 1), (2, 0, 1)]   # état du plan APRÈS chaque exécution
    assert s["kpi"] == {"tests": 3, "reussi": 2, "echec": 0, "autre": 0, "non_execute": 1, "executions": 2, "derniere": "2026-11-20",
                        "taux_reussite": 100.0, "avancement": 66.7}
    par = {t["cle"]: t for t in s["tests"]}
    assert (par["T-2"]["statut"], par["T-2"]["execution"], par["T-2"]["historique"]) == ("PASSED", "E-2", ["echec", "reussi"])   # corrigé depuis
    assert par["T-3"]["classe"] == "non_execute" and par["T-3"]["historique"] == ["non_execute", ""]                          # jamais joué ; absent de E-2
    assert s["tests"][0]["cle"] == "T-3" and s["plan"]["connu"] is True                        # ce qui demande une action en tête
    # un plan jamais lu dans Xray : ses tests se déduisent des exécutions qui le nomment
    copie["plans_suivis"] = {}
    s = centre.suivi_plan("P-1")
    assert s["plan"]["connu"] is False and s["kpi"]["tests"] == 3 and s["kpi"]["executions"] == 2
    assert [p["cle"] for p in centre.plans_suivis() if p["executions"]] == []                  # exécutions d'aucune application connue ici


def test_anomalies_du_plan_relues_dans_jira_sans_rien_creer(projet, monkeypatch):
    """Les anomalies déclarées par les QE dans Jira : sur un résultat de test, ou liées au plan / à un test. Lecture seule."""
    from atelier.execution import centre
    from atelier.intelligence import patrimoine_xray

    copie = {"tests": [{"cle": "T-1", "resume": "Connexion"}, {"cle": "T-2", "resume": "Virement"}],
             "plans_suivis": {"P-1": {"cle": "P-1", "tests": ["T-1", "T-2"], "executions": ["E-1"], "date": "2026-11-27T10:00:00+01:00", "application": ""}},
             "executions": [{"cle": "E-1", "cree": "2026-11-10T10:00:00", "plans": [{"cle": "P-1"}],
                             "bugs": [{"id": "900", "cle": "B-1", "resume": "ancien libellé", "statut": "Ouvert", "ferme": False}],
                             "runs": {"T-1": {"statut": "FAILED", "defauts": ["900"]}, "T-2": {"statut": "PASSED"}}}]}
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: copie)
    monkeypatch.setattr(patrimoine_xray, "enregistrer", lambda data, source="": copie.update(data))
    monkeypatch.setattr(patrimoine_xray, "proteger_depot_outil", lambda: None)
    s = centre.suivi_plan("P-1")                                   # avant toute lecture de Jira : les défauts déjà en copie
    assert [(b["cle"], b["tests"]) for b in s["bugs"]] == [("B-1", ["T-1"])] and not s["bugs_lus"]
    assert {t["cle"]: t["anomalies"] for t in s["tests"]} == {"T-1": ["B-1"], "T-2": []}

    def ticket(i, cle, resume, statut, fait, assigne, liens=()):
        return {"id": i, "key": cle, "fields": {"summary": resume, "status": {"name": statut, "statusCategory": {"key": "done" if fait else "indeterminate"}},
                                                "assignee": {"displayName": assigne} if assigne else None, "priority": {"name": "Haute"},
                                                "created": "2026-11-11T09:00:00.000+0000", "issuetype": {"name": "Bug"},
                                                "issuelinks": [{"outwardIssue": {"key": k}} for k in liens]}}

    class FauxJira:
        enabled = True
        ecritures = 0

        def __init__(self):
            self.jql = []

        def rechercher(self, jql, champs, limite):
            self.jql.append(jql)
            if jql.startswith("id in"):
                return [ticket("900", "B-1", "Connexion refusée", "En cours", False, "Salma")]
            return [ticket("901", "B-2", "Virement : montant tronqué", "Terminé", True, "", liens=["T-2"]),
                    ticket("902", "B-3", "Plan : jeu de données périmé", "Ouvert", False, "Karim", liens=["P-1"])]

    jira = FauxJira()
    r = patrimoine_xray.lire_bugs_plan("p-1", jira)
    assert r == {"plan": "P-1", "anomalies": 3, "ouvertes": 2} and not [m for m in dir(jira) if m in ("creer_ticket", "commenter", "transition")]
    assert 'issue in linkedIssues("P-1")' in jira.jql[1] and 'issue in linkedIssues("T-2")' in jira.jql[1] and 'issuetype = "Bug"' in jira.jql[1]
    s = centre.suivi_plan("P-1")
    par = {b["cle"]: b for b in s["bugs"]}
    assert (par["B-1"]["statut"], par["B-1"]["assigne"], par["B-1"]["resume"], par["B-1"]["executions"]) == ("En cours", "Salma", "Connexion refusée", ["E-1"])  # à jour
    assert par["B-2"]["ferme"] and par["B-2"]["tests"] == ["T-2"] and par["B-2"]["origines"] == ["lien Jira"] and par["B-2"]["assigne"] == ""
    assert par["B-3"]["tests"] == [] and par["B-3"]["assigne"] == "Karim" and s["bugs_lus"]             # liée au plan lui-même
    assert {t["cle"]: t["anomalies"] for t in s["tests"]} == {"T-1": ["B-1"], "T-2": []}              # B-2 est fermée : plus sur le test
