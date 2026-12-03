"""Une demande à l'agent ajoute au dépôt sans modifier l'existant ; seuls les tests dont l'exécution a changé sont à
rejouer, et un test sensible (code faux, donnée créée) n'est jamais rejoué par l'agent."""
from __future__ import annotations

import pytest

PAGE = """*** Settings ***
Documentation    Page de connexion.

*** Keywords ***
Ouvrir La Connexion
    Log    ouvrir

Saisir Un Code Faux
    Log    code faux
"""

SUITE = """*** Settings ***
Resource    ../resources/pages/connexion.resource

*** Test Cases ***
Se connecter
    [Tags]    BDD_AUTH
    Ouvrir La Connexion

Virement refusé avec un code OBA invalide
    [Tags]    BDD_OBA
    Ouvrir La Connexion
    Saisir Un Code Faux
"""


@pytest.fixture
def depot(projet):
    (projet / "resources" / "pages").mkdir(parents=True)
    (projet / "tests").mkdir()
    (projet / "resources" / "pages" / "connexion.resource").write_text(PAGE, "utf-8")
    (projet / "tests" / "auth.robot").write_text(SUITE, "utf-8")
    return projet


def _demande(texte="Automatise BDD_NOUVEAU."):
    from atelier.integrations import boite_cursor

    d = boite_cursor.deposer("Automatiser", texte, [], mode="boite")
    boite_cursor._modifier(d["id"], statut="prise")
    return d


def test_un_ajout_ne_rend_aucun_test_a_rejouer(depot):
    from atelier.generation import garde_existant

    d = _demande()
    page = depot / "resources" / "pages" / "connexion.resource"
    page.write_text(PAGE.replace("Documentation    Page de connexion.", "Documentation    Page de connexion (mise à jour).")
                    + "\nOuvrir La Liste Des Utilisateurs\n    Log    liste\n", "utf-8")
    suite = depot / "tests" / "auth.robot"
    suite.write_text(SUITE + "\nNouveau test\n    [Tags]    BDD_NOUVEAU\n    Ouvrir La Liste Des Utilisateurs\n", "utf-8")
    e = garde_existant.ecart(d["id"])
    assert e["photo"] and e["existant_modifie"] == []
    assert e["a_rejouer_par_agent"] == [] and e["a_rejouer_par_vous"] == []


def test_keyword_existant_modifie_signale_et_impact_reel(depot):
    from atelier.integrations import boite_cursor

    d = _demande()
    page = depot / "resources" / "pages" / "connexion.resource"
    page.write_text(PAGE.replace("Log    ouvrir", "Log    ouvrir autrement"), "utf-8")
    r = boite_cursor.terminer(d["id"], "Fait.")
    assert [x["type"] for x in r["existant_modifie"]] == ["keyword existant modifié"]
    fini = next(x for x in boite_cursor._lire() if x["id"] == d["id"])
    assert "⛔ Existant modifié" in fini["resultat"] and "Ouvrir La Connexion" in fini["resultat"]
    # les deux tests exécutent le keyword modifié : « Se connecter » est rejoué par l'agent, l'OBA invalide par vous
    from atelier.generation import garde_existant

    e = garde_existant.ecart(d["id"])
    assert [x["nom"] for x in e["a_rejouer_par_agent"]] == ["Se connecter"]
    assert [x["nom"] for x in e["a_rejouer_par_vous"]] == ["Virement refusé avec un code OBA invalide"]


def test_keyword_en_double_signale(depot):
    from atelier.generation import garde_existant

    d = _demande()
    (depot / "resources" / "pages" / "autre.resource").write_text("*** Keywords ***\nOuvrir la connexion\n    Log    double\n", "utf-8")
    e = garde_existant.ecart(d["id"])
    assert [x["type"] for x in e["existant_modifie"]] == ["keyword en double (même nom qu'un keyword existant)"]


def test_agent_ne_rejoue_pas_un_test_sensible_non_demande(depot):
    from atelier.generation import garde_existant

    _demande("Automatise BDD_NOUVEAU.")
    with pytest.raises(PermissionError, match="code OBA invalide"):
        garde_existant.refuser_si_sensible(["tests/auth.robot"])  # toute la suite : l'OBA invalide en fait partie
    garde_existant.refuser_si_sensible(["tests/auth.robot::Se connecter"])  # test non sensible : autorisé
    _demande("Rejoue BDD_OBA.")  # l'automaticien l'a demandé : autorisé
    garde_existant.refuser_si_sensible(["tests/auth.robot::Virement refusé avec un code OBA invalide"])


def test_sans_demande_en_cours_l_automaticien_pilote_lui_meme(depot):
    from atelier.generation import garde_existant

    garde_existant.refuser_si_sensible(["tests/auth.robot"])  # aucune demande de l'atelier : pas de garde


def test_suite_appium_importe_le_socle_mobile_pas_le_socle_web(projet):
    """Deux socles définissent « Initialiser Le Test » (web lu en premier) : la génération Appium prend le socle mobile."""
    from atelier.execution.depot_robot import lire_depot
    from atelier.generation import bdd

    s = projet / "resources" / "socle"
    s.mkdir(parents=True)
    (s / "connexion.resource").write_text("*** Settings ***\nLibrary    Browser\n\n*** Keywords ***\nInitialiser Le Test\n    Log    web\n", "utf-8")
    (s / "mobile.resource").write_text("*** Settings ***\nLibrary    AppiumLibrary\n\n*** Keywords ***\nInitialiser Le Test\n    Log    mobile\n", "utf-8")
    kws = lire_depot()["keywords"]
    assert kws["initialiserletest"]["fichier"] == "resources/socle/connexion.resource"  # premier lu
    assert bdd._socle_du_type(kws, "mobile")["initialiserletest"]["fichier"] == "resources/socle/mobile.resource"
    assert bdd._socle_du_type(kws, "web")["initialiserletest"]["fichier"] == "resources/socle/connexion.resource"


def test_liste_des_parcours_relayee_au_poste():
    """Les chiffres de la liste des parcours viennent du dépôt Robot du poste : en hébergé, la liste lui est relayée."""
    from atelier.domain import postes_heberges

    assert postes_heberges.relaye("/api/qaflow/parcours")
    assert postes_heberges.relaye("/api/qaflow/parcours/PU-virement")
    assert not postes_heberges.relaye("/api/qaflow/parcoursX")


def test_brouillon_depuis_des_ecrans_rattache_au_parcours(monkeypatch):
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import parcours_bdd

    data = {"PU-a": {"ecrans": ["e1", "e2", "e3"], "profil_donnees": "P"},
            "PU-b": {"ecrans": ["e1", "e2", "e3", "e4", "e5", "e9"], "profil_donnees": "P"}}
    monkeypatch.setattr(pu, "lister", lambda: [{"id": k, "nom": {"PU-a": "Authentification", "PU-b": "Virement"}[k]} for k in data])
    monkeypatch.setattr(pu, "_lire", lambda pid: data[pid])
    assert parcours_bdd.parcours_des_ecrans(["e1", "e4", "e5"]) == "PU-b"
    assert parcours_bdd.parcours_des_ecrans(["e1", "e2"]) == "PU-a"  # dans les deux : le plus précis
    assert parcours_bdd.parcours_des_ecrans(["x1", "x2"]) == ""
    assert parcours_bdd.parcours_du_jdd("P") == ""  # profil partagé par deux parcours : on ne devine pas
    assert parcours_bdd.parcours_du_titre("Virement refusé quand le montant est trop bas") == "PU-b"


def test_operations_bdd_relayees_au_poste():
    from atelier.domain import postes_heberges

    assert postes_heberges.relaye("/api/bdd/parcours_virement/operation")
    assert not postes_heberges.relaye("/api/bdd/parcours_virement")  # lecture : servie par le miroir
