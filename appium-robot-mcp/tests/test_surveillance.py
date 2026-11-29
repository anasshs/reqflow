"""Ce qu'il faut surveiller (QAFlow › Rapports › À surveiller) et débit de la Testing Factory. Aucun appel réseau."""
from datetime import datetime, timezone

import pytest

M = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def copie(projet, monkeypatch):
    from atelier.intelligence import patrimoine_xray

    def run(statuts):  # une exécution par jour, dans l'ordre
        return [{"cle": f"E-{k}", "cree": f"2026-11-{10 + k:02d}T09:00:00.000+0000", "statut": "Terminé", "applications": [],
                 "runs": {t: {"statut": s} for t, s in st.items()}} for k, st in enumerate(statuts)]

    data = {"date": "2026-11-01T09:00:00+00:00", "definitions_xray": {"date": "2026-11-01T09:00:00+00:00"},
            "executions_xray": {"date": "2026-11-27T09:00:00+00:00"}, "bugs_suivis": {"date": "2026-11-27T11:00:00+00:00"},
            "tests": [{"cle": "T-1", "resume": "Instable"}, {"cle": "T-2", "resume": "Toujours KO"}, {"cle": "T-3", "resume": "Stable"}],
            "executions": run([{"T-1": "PASSED", "T-2": "FAILED", "T-3": "PASSED"}, {"T-1": "FAILED", "T-2": "FAILED", "T-3": "PASSED"},
                               {"T-1": "PASSED", "T-2": "FAILED", "T-3": "PASSED"}, {"T-1": "FAILED", "T-2": "FAILED", "T-3": "TODO"}])
            + [{"cle": "E-90", "cree": "2026-11-01T09:00:00.000+0000", "statut": "À faire", "resume": "oubliée", "assigne": "", "applications": [], "runs": {}},
               {"cle": "E-91", "cree": "2026-11-26T09:00:00.000+0000", "statut": "À faire", "resume": "récente", "applications": [], "runs": {}},
               {"cle": "E-92", "cree": "2026-11-20T09:00:00.000+0000", "statut": "Stoppée - build", "resume": "bloquée", "assigne": "Salma", "applications": [], "runs": {}}]}
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: data)
    return data


def test_tests_instables_seulement_ceux_qui_basculent(copie):
    from atelier.intelligence import surveillance

    l = surveillance.tests_instables()
    assert [(x["cle"], x["bascules"], x["sequence"], x["dernier"]) for x in l] == [("T-1", 3, ["reussi", "echec", "reussi", "echec"], "echec")]
    assert l[0]["derniere_execution"] == "E-3" and l[0]["echecs"] == 2          # T-2, toujours en échec, et T-3, stable, n'y sont pas


def test_ce_qui_stagne_selon_les_seuils_et_l_historique(copie):
    from atelier.intelligence import performance_campagnes as pc, surveillance

    # E-92 a un historique : son arrêt date du 24, pas de sa création
    pc.enregistrer(pc.EXECUTION, "E-92", {"cree": "2026-11-20T09:00:00.000+0000", "statut": "Stoppée - build"},
                   [{"de": "À faire", "vers": "En exécution", "date": "2026-11-21T09:00:00.000+0000"}, {"de": "En exécution", "vers": "Stoppée - build", "date": "2026-11-24T12:00:00.000+0000"}])
    l = {x["cle"]: x for x in surveillance.stagnants(maintenant=M)}
    assert set(l) == {"E-90", "E-92"}                                           # E-91 (1 jour) est sous le seuil ; les terminées ne stagnent pas
    assert l["E-92"]["classe"] == "stopped" and l["E-92"]["jours"] == 3.0 and l["E-92"]["historique"] and l["E-92"]["motif"] == "Stopped depuis 3 j"
    assert l["E-90"]["classe"] == "a_faire" and l["E-90"]["historique"] is False and "historique des statuts non lu" in l["E-90"]["motif"]
    assert [x["cle"] for x in surveillance.stagnants(maintenant=M)][0] == "E-92"       # les interruptions d'abord


def test_fraicheur_des_lectures(copie):
    from atelier.intelligence import surveillance

    f = {x["source"]: x for x in surveillance.fraicheur(maintenant=M)}
    assert f["definitions"]["etat"] == "perime" and f["definitions"]["age_j"] > 26 and f["definitions"]["ou"] == "#tests/manuels"
    assert f["executions"]["etat"] == "ok" and f["anomalies"]["etat"] == "ok" and f["plans"]["etat"] == "jamais"
    assert f["historique"]["etat"] in ("jamais", "incomplet", "perime") and f["us"]["etat"] == "jamais"


def test_us_pretes_a_tester_sans_test(copie):
    from atelier.intelligence import surveillance, testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    base = {"espace": "SQ1", "resume": "x", "statut": "Détectée", "assigne": "", "cas": []}
    t._sauver_us({
        "SQ1-1": {**base, "cle": "SQ1-1", "statut_jira": "Ready for QA Testing", "tests_lies": [], "sprints": {"7": {"nom": "S7", "etat": "active"}}},
        "SQ1-2": {**base, "cle": "SQ1-2", "statut_jira": "Functional Test In progress", "tests_lies": ["TAM-1"], "sprints": {"7": {"nom": "S7", "etat": "active"}}},
        "SQ1-3": {**base, "cle": "SQ1-3", "statut_jira": "Dev In progress", "tests_lies": [], "sprints": {"7": {"nom": "S7", "etat": "active"}}},
        "SQ1-4": {**base, "cle": "SQ1-4", "statut_jira": "Functional Test In progress", "tests_lies": [], "sprints": {"6": {"nom": "S6", "etat": "closed"}}},
        "SQ1-5": {**base, "cle": "SQ1-5", "statut_jira": "Annulé", "tests_lies": [], "sprints": {}}})
    l = surveillance.us_pretes_sans_test()
    assert [(u["cle"], u["sprint_en_cours"]) for u in l] == [("SQ1-1", True), ("SQ1-4", False)]      # en test sans test ; le sprint en cours d'abord
    v = surveillance.vue(M)
    assert v["compte"]["us_pretes"] == 2 and v["compte"]["instables"] == 1 and v["compte"]["stagnants"] >= 2 and v["compte"]["donnees_perimees"] >= 3


def test_debit_par_semaine_et_charge_par_responsable(projet):
    from atelier.intelligence import performance_campagnes as pc

    def ex(cle, cree, statut, assigne, ts):
        pc.enregistrer(pc.EXECUTION, cle, {"cree": cree, "statut": statut, "assigne": assigne, "application": "demo", "mode": "manuel"}, ts)

    ex("E-1", "2026-11-09T09:00:00.000+0000", "Terminé", "Salma", [{"de": "À faire", "vers": "En exécution", "date": "2026-11-10T09:00:00.000+0000"},
                                                                   {"de": "En exécution", "vers": "Terminé", "date": "2026-11-12T09:00:00.000+0000"}])
    ex("E-2", "2026-11-17T09:00:00.000+0000", "Terminé", "Salma", [{"de": "À faire", "vers": "En exécution", "date": "2026-11-17T10:00:00.000+0000"},
                                                                   {"de": "En exécution", "vers": "Terminé", "date": "2026-11-24T10:00:00.000+0000"}])
    ex("E-3", "2026-11-18T09:00:00.000+0000", "En pause", "Karim", [{"de": "À faire", "vers": "En exécution", "date": "2026-11-18T10:00:00.000+0000"},
                                                                    {"de": "En exécution", "vers": "En pause", "date": "2026-11-19T10:00:00.000+0000"}])
    ex("E-4", "2026-11-25T09:00:00.000+0000", "À faire", "", [])
    d = pc.debit(semaines=4, maintenant=M)
    par = {s["semaine"]: (s["creees"], s["demarrees"], s["terminees"]) for s in d["semaines"]}
    assert par == {"2026-11-02": (0, 0, 0), "2026-11-09": (1, 1, 1), "2026-11-16": (2, 2, 0), "2026-11-23": (1, 0, 1)}     # semaines du lundi au dimanche
    k = d["kpi"]
    assert k["terminees_par_semaine"] == round(1 / 3, 1) and k["creees_par_semaine"] == 1.0 and k["terminees_semaine_en_cours"] == 1   # la semaine en cours hors moyenne
    assert (k["en_cours"], k["interrompues"], k["en_attente"], k["solde"]) == (0, 1, 1, 2)
    qui = {r["nom"]: r for r in d["personnes"]}
    assert qui["Karim"]["interrompues"] == 1 and qui["Salma"]["terminees"] == 2 and qui["Salma"]["actif_s"] == (2 * 86400 + 7 * 86400) // 2
    assert qui["Non assignée"]["a_faire"] == 1 and d["personnes"][0]["nom"] == "Karim"                                   # ce qui est engagé d'abord
    assert pc.debit({"responsable": "Salma"}, semaines=4, maintenant=M)["kpi"]["en_attente"] == 0                          # les filtres s'appliquent
