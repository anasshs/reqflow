"""QAFlow › Exécuter : quoi lancer (sélection, Test Plan, parcours), jeux de données confirmés avant le run, changés pour
ce run seulement (listener) ou gardés dans le code. Dépôt fictif ; aucun run Appium, aucun appel Xray réel."""
import subprocess
import sys
from pathlib import Path

import pytest

DONNEES = """*** Variables ***
&{COMPTE_DEMO}
...    code=NOMINAL
...    libelle=Compte courant
...    identifiant=${IDENTIFIANT_DEMO}
...    mot_de_passe=fictif-123
&{AUTRE_JEU}    montant=150    devise=EUR
"""

SUITE = """*** Settings ***
Resource    ../../resources/variables/demo_data.robot

*** Test Cases ***
Consulter Le Compte
    [Tags]    DEMO-101    smoke
    Ouvrir Le Compte    ${COMPTE_DEMO}

Sans Donnee
    [Tags]    DEMO-102
    Log    rien

*** Keywords ***
Ouvrir Le Compte
    [Arguments]    ${jdd}
    Verifier Le Montant

Verifier Le Montant
    Log    ${AUTRE_JEU.montant}
"""


@pytest.fixture
def depot(projet):
    (projet / "resources" / "variables").mkdir(parents=True)
    (projet / "resources" / "variables" / "demo_data.robot").write_text(DONNEES, "utf-8")
    (projet / "tests" / "demo").mkdir(parents=True)
    (projet / "tests" / "demo" / "demo.robot").write_text(SUITE, "utf-8")
    return projet


def test_selection_donne_les_jeux_des_tests_et_de_leurs_keywords(depot):
    from atelier.execution import lancement

    p = lancement.perimetre("selection", tests=["tests/demo/demo.robot::Consulter Le Compte", "DEMO-102", "DEMO-999"])
    assert [t["nom"] for t in p["tests"]] == ["Consulter Le Compte", "Sans Donnee"]   # id Robot et clé Xray acceptés
    assert p["absents"] == ["DEMO-999"]                                                 # clé sans test Robot : listée
    jeux = {j["jeu"]: j for j in p["jeux"]}
    assert set(jeux) == {"COMPTE_DEMO", "AUTRE_JEU"}            # AUTRE_JEU : cité par un keyword appelé transitivement
    assert jeux["COMPTE_DEMO"]["tests"] == ["tests/demo/demo.robot::Consulter Le Compte"]
    champs = {c["champ"]: c for c in jeux["COMPTE_DEMO"]["champs"]}
    assert champs["libelle"]["modifiable"] and not champs["mot_de_passe"]["modifiable"] and not champs["identifiant"]["modifiable"]
    assert "fictif-123" not in str(p)                            # une valeur sensible n'est jamais rendue


def test_plan_et_parcours(depot, monkeypatch):
    from atelier.execution import lancement
    from atelier.generation import perimetre
    from atelier.intelligence import qaflow

    monkeypatch.setattr(perimetre, "_cles_plan", lambda ref, xray=None: [{"cle": "DEMO-101"}, {"cle": "DEMO-500"}])
    p = lancement.perimetre("plan", "demo-77")
    assert [t["cles"] for t in p["tests"]] == [["DEMO-101"]] and p["absents"] == ["DEMO-500"]
    monkeypatch.setattr(qaflow, "parcours_detail", lambda pid: {"scenarios": [
        {"cle": "BDD-1", "tests": [{"id": "tests/demo/demo.robot::Sans Donnee"}]}, {"cle": "BDD-2", "tests": []}]})
    p = lancement.perimetre("parcours", "PU-demo")
    assert [t["nom"] for t in p["tests"]] == ["Sans Donnee"] and p["absents"] == ["BDD-2"] and p["jeux"] == []
    with pytest.raises(ValueError):
        lancement.perimetre("plan", "pas une clé")
    with pytest.raises(ValueError):
        lancement.perimetre("autre", "x")


def test_surcharges_refusent_le_sensible_et_gardent_dans_le_code(depot):
    from atelier.execution import lancement

    with pytest.raises(PermissionError):
        lancement.valider_surcharges({"COMPTE_DEMO": {"mot_de_passe": "x"}})
    with pytest.raises(PermissionError):
        lancement.valider_surcharges({"COMPTE_DEMO": {"identifiant": "x"}})
    with pytest.raises(KeyError):
        lancement.valider_surcharges({"INCONNU": {"a": "b"}})
    with pytest.raises(ValueError):
        lancement.valider_surcharges({"AUTRE_JEU": {"montant": "1  2"}})
    # une valeur inchangée n'est pas un changement
    assert lancement.valider_surcharges({"AUTRE_JEU": {"montant": "150", "devise": "MAD"}}) == {"AUTRE_JEU": {"devise": "MAD"}}

    p = lancement.preparer(["tests/demo/demo.robot::Consulter Le Compte"], {"AUTRE_JEU": {"devise": "MAD"}}, garder=False)
    assert p["surcharges_run"] == {"AUTRE_JEU": {"devise": "MAD"}} and p["fichiers_modifies"] == []
    assert "devise=EUR" in (depot / "resources/variables/demo_data.robot").read_text("utf-8")   # pour ce run : code intact

    p = lancement.preparer(["tests/demo/demo.robot::Consulter Le Compte"],
                           {"AUTRE_JEU": {"montant": "300"}, "COMPTE_DEMO": {"libelle": "Compte épargne"}}, garder=True)
    texte = (depot / "resources/variables/demo_data.robot").read_text("utf-8")
    assert p["surcharges_run"] == {} and p["fichiers_modifies"] == ["resources/variables/demo_data.robot"]
    assert "&{AUTRE_JEU}    montant=300    devise=EUR" in texte and "...    libelle=Compte épargne" in texte
    assert "mot_de_passe=fictif-123" in texte and "code=NOMINAL" in texte          # le reste du fichier est intact


def test_listener_applique_les_valeurs_pour_ce_run(tmp_path):
    """Run Robot réel (sans device) : le test voit la valeur changée, le fichier de données n'est pas modifié."""
    (tmp_path / "data.resource").write_text("*** Variables ***\n&{JEU}    numero=111    libelle=Courant\n", "utf-8")
    (tmp_path / "t.robot").write_text("""*** Settings ***
Resource    data.resource

*** Test Cases ***
Un
    Verifier    &{JEU}
    Should Be Equal    ${JEU.numero}    999
    Should Be Equal    ${JEU}[libelle]    Courant

*** Keywords ***
Verifier
    [Arguments]    &{jdd}
    Should Be Equal    ${jdd}[numero]    999
""", "utf-8")
    (tmp_path / "s.json").write_text('{"JEU": {"numero": "999"}}', "utf-8")
    from atelier.execution import robot

    listener = robot.option_listener(robot.LISTENERS / "jdd_surcharge_listener.py", tmp_path / "s.json")
    r = subprocess.run([sys.executable, "-m", "robot", "--output", "NONE", "--report", "NONE", "--log", "NONE",
                        "--listener", listener, "t.robot"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "numero=111" in (tmp_path / "data.resource").read_text("utf-8")


def test_route_lancer_met_en_file_avec_les_surcharges(depot, monkeypatch):
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web, module_web

    vus = {}
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    monkeypatch.setattr(module_web(), "_mettre_en_file", lambda params, *a: vus.update(params=params, a=a) or {"ok": True, "run_id": "RUN-1"})
    c.get("/qaflow")                                                  # cookie de session
    r = c.post("/api/qaflow/executer/lancer", json={"tests": ["tests/demo/demo.robot::Consulter Le Compte"],
                                                     "surcharges": {"AUTRE_JEU": {"devise": "MAD"}}, "libelle": "Sélection"})
    assert r.status_code == 200, r.text
    assert r.json()["changements"] == 1 and vus["params"]["jdd_surcharges"] == {"AUTRE_JEU": {"devise": "MAD"}}
    assert vus["params"]["xray_mode"] == "aucun" and not vus["params"]["xray_ticket"]
    r = c.post("/api/qaflow/executer/lancer", json={"tests": ["tests/demo/demo.robot::Consulter Le Compte"],
                                                     "surcharges": {"COMPTE_DEMO": {"mot_de_passe": "x"}}})
    assert r.status_code in (400, 403)
    assert Path(depot / "resources/variables/demo_data.robot").read_text("utf-8").count("fictif-123") == 1


def test_cartographie_par_defaut_et_choix_au_lancement(depot, monkeypatch):
    """Mise à jour du graphe pendant un run : oui par défaut pour une application mobile, non si sa fiche le dit ; le choix
    fait au lancement (Exécuter) est transmis au run."""
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web, module_web

    from atelier.discovery import carte
    from atelier.execution import robot

    assert robot.cartographie_par_defaut() is False                                 # aucune application
    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    assert robot.cartographie_par_defaut() is True
    carte.maj_app(None, automatisation={"cartographie_runs": "non"})
    assert robot.cartographie_par_defaut() is False
    vus = {}
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    monkeypatch.setattr(module_web(), "_mettre_en_file", lambda params, *a: vus.update(params=params) or {"ok": True, "run_id": "RUN-1"})
    c.get("/qaflow")
    c.post("/api/qaflow/executer/lancer", json={"tests": ["tests/demo/demo.robot::Sans Donnee"], "cartographie": True})
    assert vus["params"]["cartographie"] is True
    c.post("/api/qaflow/executer/lancer", json={"tests": ["tests/demo/demo.robot::Sans Donnee"]})
    assert "cartographie" not in vus["params"]                                      # non précisé : réglage de l'application


def test_campagne_montre_ce_qui_part_avant_le_lancement(depot):
    """Release / TNR : la campagne figée est rendue test par test (catégorie, manuels laissés à Xray, exclusions, cible)."""
    from atelier.execution import centre, lancement

    l = centre.enregistrer_campagne({"nom": "Release 1 · build 2", "plateformes": ["android"], "environnement": "recette",
                                     "tests": ["DEMO-101", "DEMO-102", "DEMO-404"], "exclus": ["DEMO-102"],
                                     "mode_execution": "reutiliser", "execution_xray": "DEMO-900"})
    cid = l[-1]["id"]
    lignes = [{"test": "DEMO-101", "categorie": "retest", "automatise": True},
              {"test": "DEMO-404", "categorie": "ciblee", "automatise": True},
              {"test": "DEMO-300", "categorie": "qualification", "automatise": False, "resume": "Test manuel"}]
    p = lancement.preparer_campagne(cid, lignes, {"retest": "Retest", "ciblee": "Ciblée", "qualification": "Qualification"})
    assert [t["nom"] for t in p["tests"]] == ["Consulter Le Compte"]      # DEMO-102 exclu, DEMO-404 sans test Robot
    assert p["tests"][0]["categorie"] == "retest" and p["absents"] == ["DEMO-404"]
    assert [m["cle"] for m in p["manuels"]] == ["DEMO-300"]
    assert p["campagne"]["execution_xray"] == "DEMO-900" and p["campagne"]["plateformes"] == ["android"]
    assert p["categories"]["retest"]["tests"] == 1 and {j["jeu"] for j in p["jeux"]} == {"COMPTE_DEMO", "AUTRE_JEU"}
    assert "fictif-123" not in str(p)
    assert lancement.surcharges_lancement({"AUTRE_JEU": {"montant": "200"}}, False) == ({"AUTRE_JEU": {"montant": "200"}}, [])
    with pytest.raises(PermissionError):
        lancement.surcharges_lancement({"COMPTE_DEMO": {"mot_de_passe": "x"}}, False)


def test_route_campagne_passe_les_choix_de_la_confirmation(depot, monkeypatch):
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web, module_web

    from atelier.execution import centre

    cid = centre.enregistrer_campagne({"nom": "TNR", "plateformes": ["android"], "tests": ["DEMO-101"]})[-1]["id"]
    vus = []
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    monkeypatch.setattr(module_web(), "_mettre_en_file", lambda params, *a, **k: vus.append(params) or {"run_id": "RUN-X"})
    c.get("/qaflow")
    r = c.post(f"/api/centre/campagnes/{cid}/executer",
                                    json={"surcharges": {"AUTRE_JEU": {"devise": "MAD"}}, "garder": False, "cartographie": False})
    assert r.status_code == 200, r.text
    assert vus[0]["jdd_surcharges"] == {"AUTRE_JEU": {"devise": "MAD"}} and vus[0]["cartographie"] is False
    assert vus[0]["include_tags"] == ["DEMO-101"]


def test_campagne_fenetre_fidele_a_ce_que_robot_lance(depot):
    """Cible de la campagne, tags sans casse, identifiant Robot (qui n'est pas un tag) : la fenêtre ne promet que ce qui part."""
    from atelier.execution import centre, lancement

    (depot / "tests" / "autre").mkdir()
    (depot / "tests" / "autre" / "autre.robot").write_text(
        chr(10).join(["*** Test Cases ***", "Ailleurs", "    [Tags]    DEMO-101    Smoke", "    Log    x", ""]), "utf-8")
    cid = centre.enregistrer_campagne({"nom": "Ciblée", "plateformes": ["android"], "cible": "tests/demo", "tests": ["DEMO-101"], "tags": ["SMOKE"]})[-1]["id"]
    p = lancement.preparer_campagne(cid)
    assert [t["suite"] for t in p["tests"]] == ["tests/demo/demo.robot"]                 # « smoke » trouvé malgré la casse
    assert [x["suite"] for x in p["hors_cible"]] == ["tests/autre/autre.robot"] and p["cible"] == "tests/demo"
    assert centre.params_campagne(centre.campagne(cid), "android")["timeout_s"] == 3600
    gros = centre.enregistrer_campagne({"nom": "Grosse", "plateformes": ["android"], "tests": [f"DEMO-{i}" for i in range(60)]})[-1]
    assert centre.params_campagne(gros, "android")["timeout_s"] == 60 * 180            # une heure ne suffit pas à 60 tests
