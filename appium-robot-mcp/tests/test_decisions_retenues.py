"""Décisions retenues : une réponse à l'agent gardée pour les demandes suivantes (application ou tous les projets),
jointe à chaque nouvelle demande ; rattrapage des réponses déjà données ; aucun secret retenu."""
import pytest


@pytest.fixture
def repondue(projet, monkeypatch, tmp_path):
    from atelier.integrations import boite_cursor, questions_agent

    monkeypatch.setenv("ATELIER_DOSSIER", str(tmp_path / "poste"))  # décisions « tous les projets » : jamais celles d'un autre test

    monkeypatch.setattr(boite_cursor, "_derniere_ecoute", lambda: {"active": True})
    monkeypatch.setattr(boite_cursor, "reprendre", lambda *a, **k: False)
    boite_cursor.deposer("Automatiser · hôtel", "Automatise la réservation.", mode="boite")
    boite_cursor.suivante(0)
    q = questions_agent.poser("L'écran OTP de l'hôtel est-il le même que celui de l'eSIM ?", "choix",
                              ["Oui, le même", "Non, un autre"])
    questions_agent.repondre(q["id"], "réutilise sa page", "Oui, le même")
    return q["id"]


def test_retenir_une_reponse_pour_l_application_et_la_joindre_aux_demandes(repondue):
    from atelier.integrations import boite_cursor, decisions_retenues as dr

    assert [x["id"] for x in dr.a_retenir()] == [repondue]                       # rattrapage : à retenir
    d = dr.retenir(repondue, "application")
    assert d["texte"] == "L'écran OTP de l'hôtel est-il le même que celui de l'eSIM ? → Oui, le même réutilise sa page"
    assert dr.a_retenir() == [] and dr.lister()["application"][0]["id"] == d["id"]
    texte = boite_cursor.deposer("Automatiser · vol", "Automatise le vol.", mode="boite")["texte"]
    assert "DÉCISIONS DÉJÀ PRISES PAR L'AUTOMATICIEN" in texte and "Oui, le même" in texte
    dr.retenir(repondue, "application", "Écran OTP commun à tous les achats : une seule page.")   # reformulée : remplace
    assert [x["texte"] for x in dr.lister()["application"]] == ["Écran OTP commun à tous les achats : une seule page."]
    dr.retirer(dr.lister()["application"][0]["id"])
    assert "DÉCISIONS DÉJÀ PRISES" not in boite_cursor.deposer("Automatiser · train", "Automatise le train.", mode="boite")["texte"]


def test_decision_pour_tous_les_projets_et_garde_fous(repondue):
    from atelier.integrations import decisions_retenues as dr

    t = dr.ajouter("Ne jamais comparer une date ou un prix à une valeur fixe du jeu.", "tous")
    assert dr.lister()["tous"][0]["id"] == t["id"] and "[tous les projets]" in dr.consigne()
    with pytest.raises(ValueError, match="Portée"):
        dr.retenir(repondue, "partout")
    with pytest.raises(PermissionError, match="secret"):
        dr.ajouter("mot de passe: Azerty123", "tous")
    with pytest.raises(KeyError):
        dr.retirer("DR-inconnue")


def test_ne_pas_retenir_une_reponse_la_sort_du_rattrapage(repondue):
    from atelier.integrations import decisions_retenues as dr

    assert dr.ecarter(repondue) == {"ecartee": repondue}
    dr.ecarter(repondue)                                                       # sans doublon
    assert dr.a_retenir() == [] and dr.lister()["application"] == []           # ni proposée, ni retenue
    with pytest.raises(KeyError):
        dr.ecarter("Q-inconnue")
