"""Technologies d'automatisation (phase B, docs/AUTOMATISATION_MULTI_CIBLES.md) : registre, plan neutre, et génération
Robot passée par une technologie SANS changement de sortie."""
from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES

GHERKIN = """# language: fr
Fonctionnalité: Virement entre comptes
  Scénario: Virement nominal
    Étant donné Se Connecter
    Quand Saisir Le Montant
    Et Valider Le Virement
    Alors le récapitulatif s'affiche
"""


@pytest.fixture
def depot(projet):
    shutil.copytree(FIXTURES / "projet_robot", projet, dirs_exist_ok=True)
    return projet


def _sans_meta(g: dict) -> dict:
    return {k: v for k, v in g.items() if k not in ("technologie", "type_app")}


def test_technologie_par_defaut_genere_le_meme_robot(depot):
    """La technologie déduite de l'application produit exactement la sortie historique de generer_robot."""
    from atelier.generation import bdd, technologies

    m = bdd.creer("DEMO-6", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    m["scenarios"][0]["etapes"][3]["locator"] = "id=com.demo:id/recap"
    historique = bdd.generer_robot(m)
    t = technologies.obtenir(technologies.par_defaut())
    g = t.generer(m)
    assert g["technologie"] == t.nom
    assert _sans_meta(g) == historique                                  # suite, pages, locators, imports : identiques


def test_la_technologie_impose_la_bibliotheque(depot):
    from atelier.generation import bdd, technologies

    m = bdd.creer("DEMO-7", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    m["scenarios"][0]["etapes"][3]["locator"] = "id=com.demo:id/recap"
    pages = lambda nom: "\n".join(p["contenu"] for p in technologies.obtenir(nom).generer(m)["pages"])  # noqa: E731
    assert "Wait Until Element Is Visible" in pages("robot-appium")     # AppiumLibrary
    assert "Wait For Elements State" in pages("robot-web")               # Browser
    assert "Wait Until Element Is Visible" in pages("robot-selenium") and "Wait For Elements State" not in pages("robot-selenium")
    g = technologies.obtenir("robot-appium").generer(m)
    assert g["type_app"] == "mobile" and g["contenu"] == bdd.generer_robot(m)["contenu"]  # la suite ne dépend pas de la bibliothèque


def test_registre_et_technologie_par_defaut():
    from atelier.generation import technologies

    noms = [t["nom"] for t in technologies.lister()]
    assert noms == ["robot-appium", "robot-web", "robot-selenium", "robot-api", "uiautomator", "espresso", "xcuitest"]
    assert {t["nom"]: t["disponible"] for t in technologies.lister()} == {
        "robot-appium": True, "robot-web": True, "robot-selenium": True, "robot-api": True, "uiautomator": True, "espresso": True,
        "xcuitest": True}
    with pytest.raises(KeyError):
        technologies.obtenir("cobol")
    assert technologies.par_defaut({"type": "mobile", "plateformes": ["android"]}) == "robot-appium"
    assert technologies.par_defaut({"type": "web"}) == "robot-web"
    assert technologies.par_defaut({"type": "mobile", "automatisation": {"technologie_defaut": "uiautomator"}}) == "uiautomator"


def test_plan_d_automatisation_neutre(projet):
    from atelier.generation import bdd, plan_automatisation

    m = bdd.parser("""# language: fr
Fonctionnalité: Virement
  Scénario: Virement vers un bénéficiaire
    Étant donné je suis connecté sur le tableau de bord
    Quand je touche le bouton virement
    Et je saisis le montant
    Et je renseigne mon mot de passe
    Et je saisis le code OTP reçu par SMS
    Et je reviens en arrière
    Alors le récapitulatif affiche le montant
""")
    m["cle"] = "DEMO-20"
    et = m["scenarios"][0]["etapes"]
    et[1]["locator"] = 'android=new UiSelector().resourceId("com.app:id/btnVirement")'
    et[2].update(jdd="montant", locator="id=${APP_ID}:id/editTextInput")
    et[3].update(jdd="mot_de_passe", locator="accessibility_id=Mot de passe")
    p = plan_automatisation.construire(m)
    e = p["scenarios"][0]["etapes"]
    assert [x["intention"] for x in e] == ["ouvrir", "toucher", "saisir", "saisir", "otp", "revenir", "verifier"]
    assert e[1]["element"] == {"resource_id": "btnVirement", "accessibility_id": "", "texte": ""}
    assert e[2]["element"]["resource_id"] == "editTextInput" and not e[2]["secret"]
    assert e[3]["secret"] and e[3]["element"]["accessibility_id"] == "Mot de passe"
    assert p["bilan"]["etapes"] == 7 and p["bilan"]["saisir"] == 2 and p["bilan"]["sans_element"] == 0
    assert "Click Element" not in str(p) and "Fill Text" not in str(p)   # aucune syntaxe de bibliothèque dans le plan


def test_outils_mcp(depot):
    from atelier.adapters import facade
    from atelier.generation import bdd

    bdd.creer("DEMO-8", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    assert any(t["defaut"] for t in facade.technologies_disponibles())
    assert facade.studio_plan_automatisation("DEMO-8")["scenarios"][0]["etapes"][0]["intention"] == "ouvrir"
    g = facade.studio_generer_depuis_bdd("DEMO-8", technologie="robot-appium")
    assert g["technologie"] == "robot-appium" and "[Tags]    DEMO-8" in g["contenu"]
    assert "technologie" not in facade.studio_generer_depuis_bdd("DEMO-8")   # sans technologie : sortie historique


GHERKIN_METIER = """# language: fr
Fonctionnalité: Virement entre comptes
  Scénario: Virement nominal
    Étant donné Se Connecter
    Quand Saisir Le Montant
    Et je valide mon virement vers le bénéficiaire
    Alors le récapitulatif s'affiche
"""


def test_reutiliser_sans_reecrire_garde_le_texte_xray(depot):
    """« Réutiliser sans réécrire » : l'étape garde son texte (le Gherkin de Xray ne change pas), le test Robot appelle le
    keyword existant, et l'écriture n'est plus bloquée par le doublon possible."""
    from atelier.generation import bdd, plan_automatisation

    m = bdd.creer("DEMO-30", depuis_xray={"gherkin": GHERKIN_METIER}, jdd="VIREMENT_STANDARD")
    eid = m["scenarios"][0]["etapes"][2]["id"]
    # formulation métier trop éloignée pour le rapprochement par mots : « à créer » alors que « Valider Le Virement » existe
    assert bdd.reutilisation(m)[eid]["statut"] == "à créer"
    assert "je valide mon virement vers le bénéficiaire" in bdd.generer_robot(m)["keywords_a_creer"]
    with pytest.raises(ValueError):
        bdd.modifier_etape("DEMO-30", eid, keyword_lie="Keyword Qui N Existe Pas")
    m = bdd.modifier_etape("DEMO-30", eid, keyword_lie="valider le virement")   # nom normalisé : retrouvé
    assert m["scenarios"][0]["etapes"][2]["texte"] == "je valide mon virement vers le bénéficiaire"
    assert "je valide mon virement vers le bénéficiaire" in (depot / "bdd" / "DEMO-30.feature").read_text("utf-8")
    r = bdd.reutilisation(m)[eid]
    assert r["statut"] == "existant" and r["lie"] and r["keyword"] == "Valider Le Virement"
    bdd.refuser_doublons(m)                                                     # plus de doublon à trancher
    g = bdd.generer_robot(m)
    assert "    # Xray : je valide mon virement vers le bénéficiaire\n    And Valider Le Virement\n" in g["contenu"]
    assert "Valider Le Virement" in g["keywords_reutilises"]
    assert "je valide mon virement vers le bénéficiaire" not in g["keywords_a_creer"]
    assert plan_automatisation.construire(m)["scenarios"][0]["etapes"][2]["reutilise"] == "Valider Le Virement"


def test_lien_retire_si_le_texte_change_et_lien_casse_signale(depot):
    from atelier.generation import bdd

    m = bdd.creer("DEMO-31", depuis_xray={"gherkin": GHERKIN_METIER}, jdd="VIREMENT_STANDARD")
    eid = m["scenarios"][0]["etapes"][2]["id"]
    m = bdd.modifier_etape("DEMO-31", eid, keyword_lie="Valider Le Virement", arguments_lies=["${JDD}[montant]"])
    g = bdd.generer_robot(m)
    assert "    And Valider Le Virement    ${JDD}[montant]\n" in g["contenu"]
    m["scenarios"][0]["etapes"][2]["keyword_lie"]["keyword"] = "Ancien Nom Supprimé"   # keyword renommé depuis
    assert any(c["code"] == "keyword_lie_absent" for c in bdd.controles(m))
    m = bdd.modifier_etape("DEMO-31", eid, texte="je valide autre chose")              # nouveau texte : lien retiré
    assert "keyword_lie" not in m["scenarios"][0]["etapes"][2]
    m = bdd.modifier_etape("DEMO-31", eid, keyword_lie="Valider Le Virement")
    m = bdd.modifier_etape("DEMO-31", eid, keyword_nouveau=True)                       # décisions exclusives
    assert "keyword_lie" not in m["scenarios"][0]["etapes"][2]


class _FauxXray:
    """Test Plan Xray simulé : 3 tests, dont un manuel sans BDD."""
    def gql(self, q, v=None):
        tests = [{"jira": {"key": "DEMO-40", "summary": "Virement"}, "testType": {"name": "Cucumber"}},
                 {"jira": {"key": "DEMO-41", "summary": "Consulter le solde"}, "testType": {"name": "Manual"}},
                 {"jira": {"key": "DEMO-42", "summary": "Paiement facture"}, "testType": {"name": "Cucumber"}}]
        return {"getTestPlans": {"results": [{"tests": {"total": 3, "results": tests}}] if "DEMO-500" in v["j"] else []}}


def test_points_d_entree_parcours_et_plan(depot):
    """Un parcours ou un Test Plan Xray se résout en tests : scénario BDD, implémentations existantes (Robot par tag,
    Kotlin par @Xray ou méthode tam_<n>_), « à concevoir » ; la demande est déposée dans la boîte pour le MCP."""
    from atelier.generation import bdd, perimetre
    from atelier.integrations import boite_cursor

    m = bdd.creer("DEMO-40", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    m["parcours"] = "PU-virement"
    bdd.sauver(m)
    kt = depot / "uiautomator" / "app" / "src" / "androidTest" / "java" / "VirementTest.kt"
    kt.parent.mkdir(parents=True)
    kt.write_text('class VirementTest {\n    @Test\n    fun demo_40_virement_nominal() {}\n}\n', "utf-8")
    p = perimetre.resoudre("parcours", "PU-virement")
    assert [t["cle"] for t in p["tests"]] == ["DEMO-40"] and p["tests"][0]["bdd"] == "DEMO-40"
    assert "uiautomator" in p["tests"][0]["implementations"] and p["bilan"]["kotlin"] == 1
    pl = perimetre.resoudre("plan", "demo-500", xray=_FauxXray())
    t = {x["cle"]: x for x in pl["tests"]}
    assert t["DEMO-40"]["bdd"] == "DEMO-40" and t["DEMO-41"]["a_concevoir"] and not t["DEMO-42"]["a_concevoir"]  # Gherkin dans Xray
    assert pl["bilan"] == {"tests": 3, "avec_bdd": 1, "a_concevoir": 1, "robot": 0, "kotlin": 1}
    with pytest.raises(KeyError):
        perimetre.resoudre("plan", "DEMO-999", xray=_FauxXray())
    with pytest.raises(ValueError):
        perimetre.resoudre("sprint", "S1")
    r = perimetre.automatiser("plan", "DEMO-500", "robot-appium", ["DEMO-40", "DEMO-41"], xray=_FauxXray(), mode="boite")
    assert r["tests"] == ["DEMO-40", "DEMO-41"] and r["a_concevoir"] == ["DEMO-41"] and r["mode"] == "boite"
    d = next(x for x in boite_cursor._lire() if x["id"] == r["demande"])
    assert 'technologie="robot-appium"' in d["texte"]
    assert "DEMO-40, DEMO-41" in d["texte"] and "ne publie rien dans Xray" in d["texte"]
    with pytest.raises(KeyError):
        perimetre.automatiser("plan", "DEMO-500", "cobol", xray=_FauxXray(), mode="boite")


def technologies_non_dispo():
    from atelier.generation import technologies

    return technologies.NonDisponible


def test_meme_etape_autre_forme_appelle_le_keyword_du_depot(depot):
    """Une étape « existante » par sa forme (« je clique sur le lien Inscription » = keyword « Je Touche Inscription ») :
    le test Robot appelle le keyword du dépôt, pas le texte de l'étape (sinon « No keyword with name … » au dry-run)."""
    from atelier.generation import bdd

    socle = depot / "resources" / "socle" / "commun.resource"
    socle.write_text(socle.read_text("utf-8") + "\nJe Touche Inscription\n    Cliquer Sur    id=inscription\n", "utf-8")
    g = """# language: fr
Fonctionnalité: Inscription
  Scénario: Ouvrir l'inscription
    Étant donné Se Connecter
    Quand je clique sur le lien Inscription
"""
    m = bdd.creer("DEMO-31", depuis_xray={"gherkin": g}, jdd="VIREMENT_STANDARD")
    eid = m["scenarios"][0]["etapes"][1]["id"]
    r = bdd.reutilisation(m)[eid]
    assert r["statut"] == "existant" and r["correspondance"] == "même étape (forme)"
    contenu = bdd.generer_robot(m)["contenu"]
    assert "    # Xray : je clique sur le lien Inscription\n    When Je Touche Inscription\n" in contenu


def test_suite_avec_jeu_importe_son_loader_hors_atelier(depot):
    """Une suite qui lit un jeu de données importe le loader du projet (Visual Studio, GitLab) et renouvelle les valeurs
    {{gen:…}} avant chaque test ; le loader est écrit dans le projet à côté d'elle."""
    from atelier.generation import bdd, jeux_robot

    m = bdd.creer("DEMO-40", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    c = bdd.generer_robot(m)["contenu"]
    assert "Library    " in c and "Variables    " in c and "jeux_de_donnees.py" in c
    assert "    &{JDD_VIREMENT_STANDARD}=    Valeurs Fraiches    &{JDD_VIREMENT_STANDARD}\n    Initialiser Le Test" in c
    assert jeux_robot.assurer() in ("écrit", "à jour")
    assert (depot / jeux_robot.CHEMIN).read_text("utf-8") == jeux_robot.SOURCE
    assert jeux_robot.assurer() == "à jour"
    (depot / jeux_robot.CHEMIN).write_text("# modifié à la main\n", "utf-8")
    assert jeux_robot.assurer() == "gardé à la main"                             # jamais écrasé


def test_loader_lit_le_jeu_secrets_et_valeurs_neuves(tmp_path, monkeypatch):
    """Le loader : valeurs du fichier de l'environnement, secret lu dans l'environnement, surcharge par JDD_<JEU>__<CHAMP>,
    {{gen}} laissé pour Valeurs Fraiches, qui en donne une neuve à chaque appel."""
    import importlib.util
    import re

    from atelier.generation import jeux_robot

    f = tmp_path / "resources" / "variables" / "jeux_de_donnees.py"
    f.parent.mkdir(parents=True)
    f.write_text(jeux_robot.SOURCE, "utf-8")
    (tmp_path / "data" / "jdd").mkdir(parents=True)
    (tmp_path / "data" / "jdd" / "recette.yaml").write_text(
        "INSCRIPTION:\n  donnees:\n    first_name: Jean\n    new_username: '{{gen:NEW_USERNAME}}'\n"
        "    password: '{{env:DEMO_SECRET}}'\n    ville: '{{date:+0:%Y}}'\n", "utf-8")
    monkeypatch.setenv("DEMO_SECRET", "valeur-de-test")
    monkeypatch.setenv("JDD_INSCRIPTION__FIRST_NAME", "Marie")
    monkeypatch.delenv("JDD_ENV", raising=False)
    spec = importlib.util.spec_from_file_location("jeux_de_donnees_test", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    v = mod.get_variables()["JDD_INSCRIPTION"]
    assert v["first_name"] == "Marie" and v["password"] == "valeur-de-test" and v["ville"] == str(__import__("datetime").date.today().year)
    assert v["new_username"] == "{{gen:NEW_USERNAME}}"
    neuf1 = mod.valeurs_fraiches(**v)["new_username"]
    neuf2 = mod.valeurs_fraiches(**v)["new_username"]
    assert re.fullmatch(r"qa_[0-9a-f]{8}", neuf1) and neuf1 != neuf2
    assert mod.valeurs_fraiches(**{"x": "deja-la"}) == {"x": "deja-la"}           # venue de l'atelier : inchangée
    monkeypatch.delenv("DEMO_SECRET")
    assert mod.get_variables()["JDD_INSCRIPTION"]["password"] == ""              # secret absent : vide + avertissement


def test_projet_robot_livre_requirements_et_ci(depot):
    """Une suite écrite livre aussi requirements.txt et .gitlab-ci.yml (versions épinglées), sans écraser un fichier
    modifié à la main."""
    from atelier.generation import bdd, projet_robot

    m = bdd.creer("DEMO-41", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    bdd.ecrire_generation(m, bdd.generer_robot(m))
    assert "robotframework==7.5.1" in (depot / "requirements.txt").read_text("utf-8")
    assert "PyYAML==6.0.3" in (depot / "requirements.txt").read_text("utf-8")
    assert "JDD_ENV: recette" in (depot / ".gitlab-ci.yml").read_text("utf-8")
    assert projet_robot.assurer() == {"requirements.txt": "à jour", ".gitlab-ci.yml": "à jour", "LANCER_LES_TESTS.md": "à jour",
                                      ".gitignore": "à jour"}
    (depot / "requirements.txt").write_text("robotframework\n", "utf-8")
    assert projet_robot.assurer()["requirements.txt"] == "gardé à la main"


def test_loader_signale_requete_ou_api_hors_atelier(tmp_path, monkeypatch, capsys):
    """Une valeur {{requete:…}} ou {{api:…}} n'est pas lue hors atelier : vide + avertissement qui dit où la lancer."""
    import importlib.util

    from atelier.generation import jeux_robot

    f = tmp_path / "resources" / "variables" / "jeux_de_donnees.py"
    f.parent.mkdir(parents=True)
    f.write_text(jeux_robot.SOURCE, "utf-8")
    (tmp_path / "data" / "jdd").mkdir(parents=True)
    (tmp_path / "data" / "jdd" / "recette.yaml").write_text(
        "CLIENT:\n  donnees:\n    solde: '{{requete:SOLDE.montant}}'\n", "utf-8")
    monkeypatch.delenv("JDD_ENV", raising=False)
    spec = importlib.util.spec_from_file_location("jeux_de_donnees_req", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.get_variables()["JDD_CLIENT"]["solde"] == ""
    assert "à lancer depuis l'atelier" in capsys.readouterr().err


def test_secret_manquant_dit_ce_qu_il_faut_regler(tmp_path, monkeypatch, capsys):
    """data/secrets.yaml déclare, par environnement, le rôle de chaque secret (jamais sa valeur) : un secret absent est
    signalé avec ce rôle, pour que l'automaticien sache quoi régler et où."""
    import importlib.util

    from atelier.generation import jeux_robot

    f = tmp_path / "resources" / "variables" / "jeux_de_donnees.py"
    f.parent.mkdir(parents=True)
    f.write_text(jeux_robot.SOURCE, "utf-8")
    (tmp_path / "data" / "jdd").mkdir(parents=True)
    (tmp_path / "data" / "jdd" / "recette.yaml").write_text("CONNEXION:\n  donnees:\n    password: '{{env:PASSWORD}}'\n", "utf-8")
    (tmp_path / "data" / "secrets.yaml").write_text("recette:\n  PASSWORD: Mot de passe du compte de test\n", "utf-8")
    monkeypatch.delenv("PASSWORD", raising=False)
    monkeypatch.delenv("JDD_ENV", raising=False)
    spec = importlib.util.spec_from_file_location("jeux_de_donnees_secret", f)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.get_variables()
    err = capsys.readouterr().err
    assert "PASSWORD (jeu CONNEXION, champ PASSWORD) — Mot de passe du compte de test" in err


def test_import_du_loader_resout_le_fichier_du_projet(depot):
    """L'import Library/Variables de la suite pointe vers le loader réellement écrit dans le projet (sinon toute la suite
    tombe au chargement, « Resource file does not exist »)."""
    import os
    from pathlib import Path

    from atelier.domain import projet
    from atelier.generation import bdd, jeux_robot

    m = bdd.creer("DEMO-42", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    c = bdd.generer_robot(m, cible="tests/cas/profond/niveau/DEMO-42.robot")["contenu"]
    jeux_robot.assurer()
    rel = next(l.split("Variables")[1].strip() for l in c.splitlines() if l.startswith("Variables"))
    racine = projet.racine_code()
    assert (Path(os.path.normpath(racine / "tests" / "cas" / "profond" / "niveau" / rel))).resolve() == (racine / jeux_robot.CHEMIN).resolve()


def test_bdd_corrige_propose_par_l_agent_applique_par_l_automaticien(depot):
    """L'agent ne modifie jamais un scénario validé : il dépose sa version corrigée dans un fichier de la demande ;
    l'atelier la montre et l'automaticien l'applique d'un clic (les étapes sont remplacées, la clé et le jeu gardés)."""
    from atelier.generation import bdd, perimetre

    bdd.creer("DEMO-50", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    d = depot / "studio" / "demandes_cursor"
    d.mkdir(parents=True, exist_ok=True)
    (d / "DC-abc12345_bdd_propose_DEMO-50.feature").write_text(
        "# language: fr\n# Test : DEMO-50\n# corrections : étape de validation ajoutée\nFonctionnalité: Virement\n"
        "  Scénario: Virement nominal\n    Étant donné Se Connecter\n    Quand Saisir Le Montant\n    Et Valider Le Virement\n"
        "    Alors le récapitulatif s'affiche\n    Et le solde est mis à jour\n", "utf-8")
    (d / "DC-abc12345_bdd_propose_INCONNU.feature").write_text("# Test : INCONNU-1\nFonctionnalité: x\n", "utf-8")
    p = perimetre.bdd_proposes("DC-abc12345")
    assert [(x["cle"], x["etapes"], x["applicable"], x["applique"]) for x in p] == [("DEMO-50", 5, True, False)]
    assert perimetre.bdd_proposes("../../etc") == []                               # identifiant de demande contrôlé
    r = perimetre.appliquer_bdd_propose("DC-abc12345", "DEMO-50")
    m = bdd.charger("DEMO-50")
    assert r["etapes"] == 5 and m["scenarios"][0]["etapes"][-1]["texte"] == "le solde est mis à jour" and m["jdd"] == "VIREMENT_STANDARD"
    assert perimetre.bdd_proposes("DC-abc12345")[0]["applique"] is True
    with pytest.raises(KeyError):
        perimetre.appliquer_bdd_propose("DC-abc12345", "DEMO-99")



def test_guide_env_exemple_et_gitignore_pour_lancer_hors_atelier(depot):
    """Une suite écrite livre le guide LANCER_LES_TESTS.md, le modèle .env.exemple (nom des secrets, jamais de valeur) et
    met .env dans .gitignore sans toucher au reste du fichier."""
    from atelier.generation import bdd, jeux_robot, projet_robot

    (depot / ".gitignore").write_text("node_modules/\n", "utf-8")
    (depot / "data" / "jdd").mkdir(parents=True, exist_ok=True)
    (depot / "data" / "jdd" / "recette.yaml").write_text("CONNEXION:\n  donnees:\n    password: '{{env:PASSWORD}}'\n", "utf-8")
    m = bdd.creer("DEMO-43", depuis_xray={"gherkin": GHERKIN}, jdd="VIREMENT_STANDARD")
    bdd.ecrire_generation(m, bdd.generer_robot(m))
    guide = (depot / "LANCER_LES_TESTS.md").read_text("utf-8")
    assert ".env.exemple" in guide and "Ne commite jamais" in guide and "RobotCode" in guide
    exemple = (depot / ".env.exemple").read_text("utf-8")
    assert "PASSWORD=\n" in exemple and "JDD_ENV=recette" in exemple
    ignore = (depot / ".gitignore").read_text("utf-8")
    assert ignore.splitlines()[0] == "node_modules/" and ".env" in ignore.splitlines()
    assert projet_robot.assurer()[".gitignore"] == "à jour"
    (depot / ".env.exemple").write_text("PASSWORD=\n", "utf-8")
    assert jeux_robot.assurer_env_exemple() == "gardé à la main"                  # modifié à la main : jamais écrasé


def test_loader_lit_le_fichier_env_local(tmp_path, monkeypatch):
    """Hors atelier : .env à la racine du projet fournit les secrets ; une variable déjà définie sur le poste prime."""
    import importlib.util
    import os

    from atelier.generation import jeux_robot

    f = tmp_path / "resources" / "variables" / "jeux_de_donnees.py"
    f.parent.mkdir(parents=True)
    f.write_text(jeux_robot.SOURCE, "utf-8")
    (tmp_path / "data" / "jdd").mkdir(parents=True)
    (tmp_path / "data" / "jdd" / "recette.yaml").write_text(
        "CONNEXION:\n  donnees:\n    password: '{{env:SECRET_ENV_LOCAL}}'\n    login: '{{env:LOGIN_ENV_LOCAL}}'\n", "utf-8")
    (tmp_path / ".env").write_text("# commentaire\nSECRET_ENV_LOCAL=\"valeur du .env\"\nLOGIN_ENV_LOCAL=depuis-le-fichier\n", "utf-8")
    monkeypatch.delenv("SECRET_ENV_LOCAL", raising=False)
    monkeypatch.setenv("LOGIN_ENV_LOCAL", "depuis-le-poste")
    monkeypatch.delenv("JDD_ENV", raising=False)
    spec = importlib.util.spec_from_file_location("jeux_de_donnees_env", f)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
        v = mod.get_variables()["JDD_CONNEXION"]
        assert v["password"] == "valeur du .env" and v["login"] == "depuis-le-poste"
    finally:
        os.environ.pop("SECRET_ENV_LOCAL", None)                                   # posé par le loader : ne pas fuir
