"""Alertes : uniquement les bugs possibles (règle contredite, constat d'anomalie, échec dû à l'application), tranchés par
la QA (bug, normal, à revoir). Une règle seulement à valider n'est pas une alerte."""
import pytest


@pytest.fixture
def sources(projet, monkeypatch):
    from atelier.execution import echecs
    from atelier.generation import maintenance
    from atelier.intelligence import qaflow

    regles = [{"id": "R-1", "texte": "Le récapitulatif affiche le nombre de personnes demandé.", "ecarts": ["3 personnes affichées pour 4 demandées"],
               "ecran": "Récapitulatif", "module": "Hôtel", "verifications": [{"ecart": "3 au lieu de 4", "preuve": "session 20:06"}]},
              {"id": "R-2", "texte": "Le total inclut la TVA.", "ecarts": [], "ecran": "Panier", "module": "", "verifications": []}]
    monkeypatch.setattr(qaflow, "regles_connaissance", lambda *a, **k: {"regles": regles})
    evts = [{"id": "run2::t1", "test_id": "t1", "nom": "Réserver", "message": "Le total attendu n'apparaît pas", "date": "2026-12-01T22:00",
             "run": "run2", "categorie_confirmee": "", "categorie_probable": "Application Defect"},
            {"id": "run2::t2", "test_id": "t2", "nom": "Connexion", "message": "did not match any element", "date": "2026-12-01T22:00",
             "run": "run2", "categorie_confirmee": "", "categorie_probable": "Locator Issue"},
            {"id": "run1::t3", "test_id": "t3", "nom": "eSIM", "message": "Le prix est faux", "date": "2026-12-01T21:00",
             "run": "run1", "categorie_confirmee": "Application Defect", "categorie_probable": "Application Defect"}]
    monkeypatch.setattr(echecs, "collecter", lambda *a, **k: evts)
    monkeypatch.setattr(maintenance, "vue", lambda: {"suites": [{"tests": [{"id": "t1", "dernier": {"statut": "FAIL"}},
                                                                            {"id": "t2", "dernier": {"statut": "FAIL"}},
                                                                            {"id": "t3", "dernier": {"statut": "PASS"}}]}]})


def test_seuls_les_bugs_possibles_sont_des_alertes(sources):
    from atelier.intelligence import alertes

    r = alertes.lister()
    assert {a["id"] for a in r["alertes"]} == {"ecart:R-1", "echec:t1"}            # ni R-2 (sans écart), ni locator, ni test reparti
    assert r["a_traiter"] == 2 and alertes.compteur() == 2
    c = alertes.signaler("La distance au centre affiche 7,42 m", "7,4 km dans la liste", "Fiche hôtel", "R-9", "session 20:06")
    assert c["id"] in {a["id"] for a in alertes.lister()["alertes"]} and alertes.compteur() == 3


def test_la_qa_tranche_chaque_alerte(sources):
    from atelier.intelligence import alertes

    alertes.decider("ecart:R-1", "bug", "à corriger avant la release")
    alertes.decider("echec:t1", "normal", "le total ne s'affiche qu'après le choix du compte")
    r = alertes.lister()
    assert [a["id"] for a in r["alertes"]] == ["ecart:R-1"] and r["bugs"] == 1 and r["a_traiter"] == 0   # le normal sort
    assert "echec:t1" in {a["id"] for a in alertes.lister(avec_normales=True)["alertes"]}
    alertes.rouvrir("echec:t1")
    assert alertes.compteur() == 1
    with pytest.raises(ValueError, match="Décision"):
        alertes.decider("ecart:R-1", "ignorer")
    with pytest.raises(ValueError, match="Constat vide"):
        alertes.signaler("  ")
