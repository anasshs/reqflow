"""QA Agent Assistant : les demandes fréquentes sont servies tout de suite (sans modèle), les actions sont proposées puis
confirmées, le reste part à l'agent. Aucun agent réel, aucun Jira / Xray réel."""
import pytest


@pytest.fixture
def chat(projet, monkeypatch):
    from atelier.execution import centre
    from atelier.generation import maintenance
    from atelier.integrations import boite_cursor
    from atelier.intelligence import alertes

    tests = [{"id": "tests/hotel.robot::Réserver un hôtel jusqu'au code", "nom": "Réserver un hôtel jusqu'au code", "cles": [],
              "bdd": ["mbt_reservation_hotel_4f7cffbc3d"], "verifie": True, "dernier": {"statut": "PASS", "fin": "2026-12-01T22:10:00"}},
             {"id": "tests/hotel.robot::Ajouter un enfant", "nom": "Ajouter un enfant", "cles": ["SQ-7"], "bdd": [], "verifie": False,
              "dernier": {"statut": "FAIL", "fin": "2026-12-01T22:12:00"}}]
    monkeypatch.setattr(maintenance, "vue", lambda: {"suites": [{"fichier": "tests/hotel.robot", "tests": tests}]})
    monkeypatch.setattr(centre, "suivi_plan", lambda cle: {"plan": {"cle": cle, "connu": True, "resume": "TNR hôtel"},
                                                          "bugs": [{"cle": "SQ-99", "resume": "Total faux", "ferme": False}],
                                                          "tests": [{"cle": "SQ-7", "classe": "echec", "statut": "FAILED"}]})
    monkeypatch.setattr(alertes, "lister", lambda *a, **k: {"alertes": [{"source_libelle": "Règle contredite", "titre": "3 personnes pour 4",
                                                                        "decision": None}], "a_traiter": 1, "bugs": 0})
    deposes = []
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, *a, **k: deposes.append(texte) or {"id": "DC-1", "mode": "boite"})
    return deposes


def test_voie_rapide_bugs_alertes_statut(chat):
    from atelier.intelligence import assistant_qa as a

    r = a.message("Affiche moi les bugs rattachés au plan SQ-12")
    assert r["voie"] == "rapide" and "SQ-99" in r["reponse"] and "SQ-7" in r["reponse"]
    assert "3 personnes pour 4" in a.message("quelles sont les alertes ?")["reponse"]
    r = a.message("statut du test Ajouter un enfant")
    assert r["voie"] == "rapide" and "Ajouter un enfant" in r["reponse"] and "FAIL" in r["reponse"]
    assert not chat                                                        # rien n'est parti à l'agent


def test_actions_proposees_jamais_executees_sans_confirmation(chat):
    from atelier.intelligence import assistant_qa as a

    r = a.message("exécute le test Réserver un hôtel")
    assert r["action"]["type"] == "executer" and r["action"]["tests"] == ["tests/hotel.robot::Réserver un hôtel jusqu'au code"]
    r = a.message("automatise le test mbt_reservation_hotel_4f7cffbc3d")
    assert r["action"] == {"type": "automatiser", "tests": ["mbt_reservation_hotel_4f7cffbc3d"], "libelle": "Automatiser mbt_reservation_hotel_4f7cffbc3d"}
    assert a.message("couvre l'US SQ-40 par des tests")["action"]["us"] == "SQ-40"
    assert a.message("exécute la suite hotel")["action"]["tests"] == ["tests/hotel.robot"]          # toute la suite
    assert "pas trouvé" in a.message("exécute le test inexistant zzzz")["reponse"]
    assert not chat                                                        # rien n'est lancé avant confirmation
    with pytest.raises(ValueError):
        a.agir({"type": "supprimer"})


def test_le_reste_part_a_l_agent_et_revient_dans_le_chat(chat, monkeypatch):
    from atelier.integrations import boite_cursor
    from atelier.intelligence import assistant_qa as a

    r = a.message("Compare la couverture des deux derniers sprints et dis-moi quoi prioriser")
    assert r["voie"] == "agent" and r["demande"] == "DC-1" and "Compare la couverture" in chat[0]
    assert "ne la fais PAS" in chat[0]                                     # l'agent propose, n'agit pas
    monkeypatch.setattr(boite_cursor, "_lire", lambda: [{"id": "DC-1", "statut": "terminée", "resultat": "Prioriser le sprint 12."}])
    assert a.suite_demande("DC-1") == {"demande": "DC-1", "statut": "terminée", "fini": True, "reponse": "Prioriser le sprint 12."}
    assert [h["role"] for h in a.historique()][:2] == ["utilisateur", "assistant"]
    with pytest.raises(ValueError):
        a.message("a")


def test_valider_des_regles_depuis_le_chat_les_valide_dans_la_connaissance(chat, monkeypatch):
    from atelier.discovery import profil
    from atelier.intelligence import assistant_qa as a, qaflow

    regles = [{"id": "R-1", "texte": "Avec « Se souvenir de moi » cochée, la déconnexion ramène au mot de passe seul", "statut_affiche": "supposé", "ecarts": []},
              {"id": "R-2", "texte": "L'achat d'eSIM se fait en MAD", "statut_affiche": "observé", "ecarts": []},
              {"id": "R-3", "texte": "La déconnexion passe par le Menu", "statut_affiche": "validé", "ecarts": []},
              {"id": "R-4", "texte": "Après la déconnexion, le compte reste mémorisé", "statut_affiche": "supposé", "ecarts": ["contredite"]}]
    monkeypatch.setattr(qaflow, "regles_connaissance", lambda *x, **k: {"regles": regles})
    valides = []
    monkeypatch.setattr(profil, "valider_regles", lambda l, v=True, par="": valides.append((l, par)) or {"regles": [x["id"] for x in l]})
    r = a.message("valide les règles sur la déconnexion")
    assert r["action"] == {"type": "valider_regles", "ids": ["R-1"], "libelle": "Valider 1 règle(s)"} and not valides   # proposée
    assert "contredites" in r["reponse"]                                     # R-4 en écart : à trancher dans Alertes
    a._journal("assistant", "Trois règles sur la déconnexion attendent ta validation. Je les valide ?")
    a._journal("utilisateur", "quelles règles sur la déconnexion ?")
    assert a.message("oui")["action"]["ids"] == ["R-1"]                       # « oui » reprend le sujet précédent
    r = a.agir({"type": "valider_regles", "ids": ["R-1"], "par": "QA"})
    assert valides == [([{"id": "R-1", "texte": regles[0]["texte"]}], "QA")] and "validée" in r["reponse"]
