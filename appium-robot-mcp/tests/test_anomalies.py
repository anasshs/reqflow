"""Anomalies de l'application (QAFlow › Plans de test › Anomalies) : indicateurs par squad, délai de résolution, et
qualification d'un bug par une étiquette Jira — sans polluer les étiquettes de synonymes. Jira est simulé."""
import pytest


@pytest.fixture
def copie(projet, monkeypatch):
    from atelier.intelligence import patrimoine_xray

    data = {"executions": [{"cle": "E-1", "cree": "2026-11-10T10:00:00", "applications": [], "runs": {}, "bugs": [
        {"id": "1", "cle": "SQA-1", "resume": "Connexion refusée", "statut": "Ouvert", "ferme": False, "priorite": "Haute", "assigne": "",
         "cree": "2026-11-01T09:00:00.000+0000", "resolu": ""},
        {"id": "2", "cle": "SQA-2", "resume": "Solde faux", "statut": "Terminé", "ferme": True, "priorite": "Moyenne", "assigne": "Salma",
         "cree": "2026-11-01T09:00:00.000+0000", "resolu": "2026-11-05T09:00:00.000+0000"},
        {"id": "3", "cle": "SQB-7", "resume": "Virement tronqué", "statut": "Terminé", "ferme": True, "priorite": "Haute", "assigne": "Karim",
         "cree": "2026-11-02T09:00:00.000+0000", "resolu": "2026-11-04T09:00:00.000+0000"}]}]}
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: data)
    monkeypatch.setattr(patrimoine_xray, "enregistrer", lambda d, source="": data.update(d))
    monkeypatch.setattr(patrimoine_xray, "proteger_depot_outil", lambda: None)
    return data


class FauxJira:
    enabled = True

    def __init__(self, etiquettes=None):
        self.etiquettes = etiquettes or {}
        self.ecritures = []

    def get(self, chemin):
        cle = chemin.split("/issue/")[1].split("?")[0]
        return {"fields": {"labels": list(self.etiquettes.get(cle, []))}}

    def maj_etiquettes(self, cle, ajouter=None, retirer=None):
        self.ecritures.append((cle, list(ajouter or []), list(retirer or [])))
        self.etiquettes[cle] = [e for e in self.etiquettes.get(cle, []) if e not in (retirer or [])] + list(ajouter or [])

    def rechercher(self, jql, champs, limite):
        assert "labels" in champs
        return [{"id": "1", "key": "SQA-1", "fields": {"summary": "Connexion refusée", "status": {"name": "En cours", "statusCategory": {"key": "indeterminate"}},
                                                         "assignee": {"displayName": "Omar"}, "created": "2026-11-01T09:00:00.000+0000",
                                                         "labels": ["mobile", "qualif-env"]}}]


def test_indicateurs_par_squad_et_delai_de_resolution(copie):
    from atelier.intelligence import anomalies, testabilite_us

    testabilite_us.enregistrer_espace({"projet_jira": "SQA", "nom": "Squad Comptes", "projet_xray": "TAM"})
    v = anomalies.vue()
    assert v["kpi"]["anomalies"] == 3 and v["kpi"]["ouvertes"] == 1 and v["kpi"]["fermees"] == 2 and v["kpi"]["non_assignees"] == 1
    assert v["kpi"]["delai_moyen_j"] == 3.0 and v["kpi"]["resolues_mesurees"] == 2                     # (4 j + 2 j) / 2
    par = {g["squad"]: g for g in v["par_squad"]}
    assert par["Squad Comptes"]["anomalies"] == 2 and par["Squad Comptes"]["delai_moyen_j"] == 4.0 and par["Squad Comptes"]["ouvertes"] == 1   # nom de la squad
    assert par["SQB"]["delai_moyen_j"] == 2.0 and par["SQB"]["age_moyen_j"] is None                    # projet sans squad réglée : sa clé
    assert v["par_squad"][0]["squad"] == "Squad Comptes" and v["anomalies"][0]["cle"] == "SQA-1"        # ce qui est ouvert d'abord
    assert v["par_qualification"] == [{**v["par_qualification"][0], "valeur": "", "libelle": "Non qualifiée"}]
    # relecture dans Jira : statut, assignation et étiquettes à jour ; la qualification se lit dans l'étiquette
    assert anomalies.actualiser(FauxJira())["relues"] == 1
    v = anomalies.vue()
    b = v["anomalies"][0]
    assert (b["cle"], b["statut"], b["assigne"], b["qualification"], b["qualification_libelle"]) == ("SQA-1", "En cours", "Omar", "env", "Environnement")
    assert v["kpi"]["qualifiees"] == 1 and v["kpi"]["non_assignees"] == 0 and v["lu"]


def test_synonymes_ramenes_a_la_qualification_existante(copie):
    from atelier.intelligence import anomalies

    r = lambda t: (anomalies.resoudre(t)["etiquette"], anomalies.resoudre(t)["nouvelle"])  # noqa: E731
    assert r("Env") == r("environnement") == r("Environment") == r("Recette KO depuis hier") == ("qualif-env", False)
    assert r("JDD") == r("données de test manquantes") == ("qualif-jdd", False)
    assert r("Clarté de l'US") == r("US pas claire") == ("qualif-clarte-us", False)
    assert r("ambiguïté fonctionnelle") == r("Ambigu") == ("qualif-ambiguite-fonctionnelle", False)
    assert r("Régression perf") == ("qualif-regression-perf", True)                                     # rien de proche : une nouvelle valeur
    with pytest.raises(ValueError):
        anomalies.resoudre("  ")
    # une qualification ajoutée par le projet, avec ses synonymes, est reconnue ensuite sous toutes ses formes
    anomalies.ajouter_qualification("Régression perf", ["lenteur", "temps de réponse"])
    assert r("regression  PERF") == r("Lenteur") == r("temps de réponse dégradé") == ("qualif-regression-perf", False)
    assert "regression-perf" in anomalies.qualifications() and anomalies.qualifications()["regression-perf"]["origine"] == "projet"


def test_qualifier_pose_une_etiquette_sans_toucher_aux_autres(copie):
    from atelier.intelligence import anomalies

    jira = FauxJira({"SQA-1": ["mobile", "qualif-jdd"]})
    r = anomalies.qualifier("sqa-1", "Environment", jira)                                               # synonyme : l'étiquette existante, pas une nouvelle
    assert (r["etiquette"], r["nouvelle"], r["retirees"]) == ("qualif-env", False, ["qualif-jdd"])
    assert jira.ecritures == [("SQA-1", ["qualif-env"], ["qualif-jdd"])] and jira.etiquettes["SQA-1"] == ["mobile", "qualif-env"]   # « mobile » intacte
    assert anomalies.vue()["anomalies"][0]["qualification"] == "env"
    anomalies.qualifier("SQA-1", "env", jira)
    assert len(jira.ecritures) == 1                                                                     # déjà posée : rien n'est réécrit
    r = anomalies.qualifier("SQA-1", "Régression perf", jira)                                           # nouvelle : gardée pour le projet
    assert r["nouvelle"] and jira.etiquettes["SQA-1"] == ["mobile", "qualif-regression-perf"] and "regression-perf" in anomalies.qualifications()
    r = anomalies.qualifier("SQA-1", "", jira)                                                          # retirer la qualification
    assert r["qualification"] == "" and jira.etiquettes["SQA-1"] == ["mobile"]
    with pytest.raises(KeyError):
        anomalies.qualifier("AUTRE-9", "env", jira)                                                     # jamais un ticket inconnu de l'application
