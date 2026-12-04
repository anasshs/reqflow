"""Mise au point sans tout relancer : suite temporaire qui reprend un test à l'étape en échec."""
from __future__ import annotations

import pytest

SUITE = """*** Settings ***
Resource    ../resources/socle/mobile.resource
Test Setup    Initialiser Le Test    &{JDD}

*** Variables ***
${X}    1

*** Test Cases ***
Consulter Mon RIB
    [Documentation]    Le RIB s'affiche.
    ...    Deux lignes.
    [Tags]    consulter
    Se Connecter
    Ouvrir Le Menu
    FOR    ${i}    IN RANGE    2
        Log    ${i}
    END
    Choisir Le Compte    Compte courant
    Le RIB Est Affiché

Autre Test
    Log    autre

*** Keywords ***
Se Connecter
    Log    connexion
"""


@pytest.fixture
def suite(projet):
    (projet / "tests").mkdir()
    (projet / "tests" / "rib.robot").write_text(SUITE, "utf-8")
    return projet


def test_reprise_a_l_etape_en_echec(suite):
    from atelier.execution import reprise

    chemin, nom, n = reprise.suite_de_reprise("tests/rib.robot::Consulter Mon RIB", "choisir le compte")
    texte = chemin.read_text("utf-8")
    assert chemin.name == "_reprise_rib.robot" and n == 4 and nom == "Consulter Mon RIB (reprise à l'étape 4)"
    assert "Test Setup    Initialiser Le Test" in texte and "*** Keywords ***" in texte and "${X}    1" in texte
    assert "[Tags]    consulter" in texte and "Documentation]    Le RIB" not in texte and "Deux lignes" not in texte
    corps = texte.split("*** Test Cases ***")[1].split("*** Keywords ***")[0]
    assert "Se Connecter" not in corps and "Ouvrir Le Menu" not in corps and "Autre Test" not in corps
    assert "Choisir Le Compte    Compte courant" in corps and "Le RIB Est Affiché" in corps


def test_reprise_dans_une_boucle_reprend_le_bloc(suite):
    from atelier.execution import reprise

    chemin, _, n = reprise.suite_de_reprise("tests/rib.robot::Consulter Mon RIB", "Log    ${i}")
    corps = chemin.read_text("utf-8").split("*** Test Cases ***")[1]
    assert n == 3 and "FOR    ${i}" in corps and "END" in corps and "Ouvrir Le Menu" not in corps


def test_reprise_par_numero_et_erreurs(suite):
    from atelier.execution import reprise

    assert reprise.suite_de_reprise("tests/rib.robot::Consulter Mon RIB", "5")[2] == 5
    with pytest.raises(ValueError):
        reprise.suite_de_reprise("tests/rib.robot::Consulter Mon RIB", "9")
    with pytest.raises(KeyError):
        reprise.suite_de_reprise("tests/rib.robot::Consulter Mon RIB", "inexistante")
    with pytest.raises(ValueError):
        reprise.suite_de_reprise("tests/rib.robot", "1")
