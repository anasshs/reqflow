"""Kit de lancement hors atelier d'une application MOBILE : dépendances Appium, lancer_tests.py (vérifie le poste, détecte
l'appareil, lance robot), tâches Visual Studio Code, CI GitLab sur runner « appium ». Application fictive, aucun appareil :
adb et Appium sont simulés."""
import importlib.util
import json

import pytest

MOBILE = {"mobile": True, "web": False, "ios": False, "android": True, "paquet": "com.exemple.banque.test", "nom": "Démo"}


def _lanceur(tmp_path):
    from atelier.generation import projet_robot

    f = tmp_path / "lancer_tests.py"
    f.write_text(projet_robot.contenu(MOBILE)["lancer_tests.py"], "utf-8")
    spec = importlib.util.spec_from_file_location("lanceur_essai", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_contenu_mobile_et_web():
    from atelier.generation import projet_robot

    m = projet_robot.contenu(MOBILE)
    assert set(m) == {"requirements.txt", ".gitlab-ci.yml", "LANCER_LES_TESTS.md", "lancer_tests.py", ".vscode/tasks.json",
                      ".vscode/extensions.json"}
    assert "robotframework-appiumlibrary==3.2.1" in m["requirements.txt"] and "browser" not in m["requirements.txt"]
    assert "- appium" in m[".gitlab-ci.yml"] and "rfbrowser" not in m[".gitlab-ci.yml"]
    assert "com.exemple.banque.test" in m["LANCER_LES_TESTS.md"] and "xcuitest" not in m["LANCER_LES_TESTS.md"]
    taches = json.loads(m[".vscode/tasks.json"].split("\n", 1)[1])                 # JSON valide après la marque
    assert [t["label"] for t in taches["tasks"]][0] == "Tests : vérifier le poste"
    assert "d-biehl.robotcode" in m[".vscode/extensions.json"]
    w = projet_robot.contenu({**MOBILE, "mobile": False, "web": True})
    assert set(w) == {"requirements.txt", ".gitlab-ci.yml", "LANCER_LES_TESTS.md"} and "rfbrowser init" in w[".gitlab-ci.yml"]


def test_verifier_le_poste_detecte_l_appareil_et_dit_ce_qui_manque(tmp_path, monkeypatch):
    m = _lanceur(tmp_path)
    (tmp_path / ".env.exemple").write_text("JDD_ENV=recette\nDEVICE=\nPASSWORD=\n", "utf-8")
    monkeypatch.delenv("DEVICE", raising=False)
    monkeypatch.delenv("PASSWORD", raising=False)
    sorties = {"devices": "List of devices attached\nAAA\tdevice\n", "pm": "package:com.exemple.banque.test\n",
               "driver": '{"uiautomator2": {"version": "4"}}'}
    monkeypatch.setattr(m, "adb", lambda: "adb")
    monkeypatch.setattr(m.shutil, "which", lambda x: x)
    monkeypatch.setattr(m, "lancer", lambda cmd, delai=60: (0, sorties["devices"] if cmd[-1] == "devices" else
                                                             sorties["pm"] if "pm" in cmd else sorties["driver"]))
    monkeypatch.setattr(m, "appium_repond", lambda url: True)
    args = type("A", (), {"device": "", "demarrer_appium": False})
    udid, pb = m.verifier(args)
    assert udid == "AAA" and pb == ["Fichier .env absent : copie .env.exemple en .env et mets-y les secrets (voir LANCER_LES_TESTS.md)."]
    monkeypatch.setenv("PASSWORD", "x")
    assert m.verifier(args) == ("AAA", [])                                          # poste prêt
    sorties["devices"] = "List of devices attached\nAAA\tdevice\nBBB\tunauthorized\nCCC\tdevice\n"
    udid, pb = m.verifier(args)
    assert not udid and any("BBB non autorisé" in x for x in pb) and any("Plusieurs appareils" in x for x in pb)
    args.device = "CCC"
    assert m.verifier(args)[0] == "CCC"
    sorties["pm"] = ""
    assert any("n'est pas installée sur CCC" in x for x in m.verifier(args)[1])
    sorties["driver"] = "{}"
    monkeypatch.setattr(m, "appium_repond", lambda url: False)
    pb = m.verifier(args)[1]
    assert any("Appium ne répond pas" in x for x in pb) and any("appium driver install uiautomator2" in x for x in pb)


def test_assurer_livre_le_kit_mobile_sans_ecraser_une_modification(projet, monkeypatch):
    from atelier.generation import jeux_robot, projet_robot

    monkeypatch.setattr(projet_robot, "_cible", lambda: MOBILE)
    r = projet_robot.assurer()
    assert r["lancer_tests.py"] == "écrit" and r[".vscode/tasks.json"] == "écrit"
    from atelier.domain import projet as p

    racine = p.racine_code()
    assert ".venv" in (racine / ".gitignore").read_text("utf-8")
    assert projet_robot.assurer()["lancer_tests.py"] == "à jour"
    (racine / ".vscode" / "tasks.json").write_text("{}", "utf-8")
    assert projet_robot.assurer()[".vscode/tasks.json"] == "gardé à la main"
    (racine / "data" / "jdd").mkdir(parents=True, exist_ok=True)
    (racine / "data" / "jdd" / "android_test.yaml").write_text("{}\n", "utf-8")
    jeux_robot.assurer_env_exemple({})
    exemple = (racine / ".env.exemple").read_text("utf-8")
    assert "JDD_ENV=android_test" in exemple and "DEVICE=" in exemple       # pas « recette » sans fichier recette


@pytest.mark.parametrize("nom", ["lancer_tests.py"])
def test_le_lanceur_genere_se_compile(nom):
    from atelier.generation import projet_robot

    compile(projet_robot.contenu(MOBILE)[nom], nom, "exec")
