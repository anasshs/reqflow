"""Un échec dit ce que l'écran affichait (textes de l'arbre journalisé) : l'agent qui ne voit pas la capture lit un popup
d'erreur au lieu de supposer une attente trop courte. Application fictive, aucun appareil."""
import subprocess
import sys

ARBRE = ('<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0"><node text="" content-desc="Fermer la feuille"/>'
         '<node text="Service momentanément indisponible"/><node text="OK"/><node text="OK"/></hierarchy>')
AUTRE = '<hierarchy rotation="0"><node text="Accueil"/></hierarchy>'


def test_les_textes_de_l_ecran_au_moment_de_l_echec(tmp_path):
    from robot.api import ExecutionResult

    from atelier.execution import robot

    (tmp_path / "a.xml").write_text(ARBRE, "utf-8")
    (tmp_path / "b.xml").write_text(AUTRE, "utf-8")
    (tmp_path / "t.robot").write_text(f"""*** Settings ***
Library    OperatingSystem

*** Test Cases ***
Avec Fin
    ${{b}}=    Get File    {(tmp_path / 'b.xml').as_posix()}
    Log    ${{b}}
    Fail    Réserver absent
    [Teardown]    Journaliser    {(tmp_path / 'a.xml').as_posix()}

Sans Fin
    ${{b}}=    Get File    {(tmp_path / 'b.xml').as_posix()}
    Log    ${{b}}
    Fail    autre

Sans Arbre
    Fail    rien

*** Keywords ***
Journaliser
    [Arguments]    ${{f}}
    ${{x}}=    Get File    ${{f}}
    Log    ${{x}}
""", "utf-8")
    subprocess.run([sys.executable, "-m", "robot", "--report", "NONE", "--log", "NONE", "--output", "o.xml", "t.robot"],
                   cwd=tmp_path, capture_output=True)
    tests = {t.name: t for t in ExecutionResult(str(tmp_path / "o.xml")).suite.all_tests}
    assert robot.textes_ecran_echec(tests["Avec Fin"]) == ["Fermer la feuille", "Service momentanément indisponible", "OK"]
    assert robot.textes_ecran_echec(tests["Sans Fin"]) == ["Accueil"]          # le dernier arbre avant l'échec
    assert robot.textes_ecran_echec(tests["Sans Arbre"]) == []
