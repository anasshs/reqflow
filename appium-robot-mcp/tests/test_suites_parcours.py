"""Une suite Robot par parcours métier : les tests d'un même parcours vont dans la même suite. Le premier crée la suite du
parcours, les suivants y sont ajoutés en fin de suite, sans rien réécrire. Application et données fictives."""
import pytest

SUITE = """*** Settings ***
Documentation    Parcours Faire un virement
Resource    ../../resources/socle/commun.resource

*** Test Cases ***
Virement simple
    [Tags]    DEMO-11    smoke
    Given Se Connecter
    Then Le Solde Est Affiché

*** Keywords ***
Le Solde Est Affiché
    Log    solde
"""
GENERE = """*** Settings ***
Documentation    Virement au plafond — généré
Resource    ../../resources/socle/commun.resource
Resource    ../../resources/socle/virement.resource

*** Test Cases ***
Virement au plafond
    [Tags]    DEMO-13
    Given Se Connecter
    When Saisir Le Plafond

*** Keywords ***
Saisir Le Plafond
    [Documentation]    À implémenter : aucun keyword du dépôt ne correspond.
    Fail    Keyword à implémenter : Saisir Le Plafond
"""
GHERKIN = "Étant donné Se Connecter\nQuand Saisir Le Montant\nAlors Valider Le Virement\n"


def test_ajouter_ne_reecrit_rien():
    from atelier.generation import suites_parcours as sp

    a = sp.ajouter(SUITE, GENERE)
    c = a["contenu"]
    assert a["tests"] == ["Virement au plafond"] and a["keywords"] == ["Saisir Le Plafond"]
    assert a["imports"] == ["Resource    ../../resources/socle/virement.resource"]                # l'import déjà présent n'est pas répété
    assert c.count("Resource    ../../resources/socle/commun.resource") == 1
    assert c.index("Virement simple") < c.index("Virement au plafond") < c.index("*** Keywords ***")   # ajouté en fin de section de tests
    assert c.index("Le Solde Est Affiché\n    Log") < c.index("Saisir Le Plafond\n    [Documentation]")
    lignes = iter(c.splitlines())
    assert all(any(x == y for y in lignes) for x in SUITE.splitlines() if x.strip())                # chaque ligne d'origine, dans l'ordre
    assert c.count("*** Test Cases ***") == 1 and c.count("*** Keywords ***") == 1 and c.endswith("\n")


def test_ajouter_refuse_un_test_deja_present():
    from atelier.generation import suites_parcours as sp

    with pytest.raises(FileExistsError, match="déjà dans la suite"):
        sp.ajouter(SUITE, GENERE.replace("Virement au plafond\n", "Virement simple\n"))          # même nom
    with pytest.raises(FileExistsError, match="DEMO-11"):
        sp.ajouter(SUITE, GENERE.replace("DEMO-13", "DEMO-11"))                                    # même clé Xray
    with pytest.raises(ValueError, match="Test Cases"):
        sp.ajouter("*** Keywords ***\nUn Keyword\n    Log    x\n", GENERE)
    sans = sp.ajouter("*** Test Cases ***\nPremier\n    Log    x\n", GENERE)["contenu"]             # suite minimale : sections créées
    assert sans.startswith("*** Settings ***\nResource") and sans.rstrip().endswith("Fail    Keyword à implémenter : Saisir Le Plafond")


@pytest.fixture
def banque(projet):
    """Un parcours « Faire un virement » qui porte l'US DEMO-2 ; trois tests Xray, dont deux couvrent DEMO-2."""
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.intelligence import patrimoine_xray

    carte.creer_app("Banque Web", ["web"], web={"url": "https://recette.exemple.fr"}, type_="web")
    patrimoine_xray.enregistrer({"projet": "DEMO", "exigences": [{"cle": "DEMO-2", "type": "user_story", "resume": "Saisir un virement"},
                                                                   {"cle": "DEMO-4", "type": "user_story", "resume": "Consulter les comptes"}],
                                 "tests": [{"cle": "DEMO-11", "resume": "Virement simple", "exigences": ["DEMO-2"]},
                                           {"cle": "DEMO-13", "resume": "Virement au plafond", "exigences": ["DEMO-2"]},
                                           {"cle": "DEMO-15", "resume": "Liste des comptes", "exigences": ["DEMO-4"]}]}, "test")
    connaissance.vider_cache()
    return pu.enregistrer("", {"nom": "Faire un virement", "plateforme": "web", "exigences": ["DEMO-2"]})


def test_les_tests_d_un_parcours_vont_dans_la_meme_suite(banque):
    from atelier.adapters import facade
    from atelier.domain import projet as pj
    from atelier.generation import bdd, studio, suites_parcours as sp

    assert sp.parcours_du_test("DEMO-11")["nom"] == "Faire un virement" and sp.parcours_du_test("DEMO-15") is None
    for cle, titre in (("DEMO-11", "Virement simple"), ("DEMO-13", "Virement au plafond"), ("DEMO-15", "Liste des comptes")):
        bdd.creer(cle, titre, depuis_xray={"gherkin": GHERKIN, "resume": titre})

    # premier test du parcours : nouvelle suite, au nom du parcours
    g = facade.studio_generer_depuis_bdd("DEMO-11")
    assert (g["chemin"], g["parcours"], g["ajout"]) == ("tests/banque_web/sans_module/faire_un_virement.robot", "Faire un virement", False)
    assert "première suite du parcours" in g["raison_suite"]
    facade.studio_generer_depuis_bdd("DEMO-11", ecrire=True)
    premiere = pj.lire_fichier(g["chemin"])

    # deuxième test du même parcours : ajouté à la suite, sans rien réécrire
    g = facade.studio_generer_depuis_bdd("DEMO-13")
    assert g["ajout"] and g["chemin"] == "tests/banque_web/sans_module/faire_un_virement.robot" and g["tests_ajoutes"] == ["Virement au plafond"]
    assert "Virement au plafond" in g["ajoute"] and "Virement simple" not in g["ajoute"]
    facade.studio_generer_depuis_bdd("DEMO-13", ecrire=True)
    suite = pj.lire_fichier(g["chemin"])
    assert suite.startswith(premiere.rstrip()[:200]) and "[Tags]    DEMO-11" in suite and "[Tags]    DEMO-13" in suite
    assert suite.count("*** Test Cases ***") == 1
    assert studio.revues_scripts()[g["chemin"]]["statut"] == "Generated"                            # la suite complétée repasse en revue

    # le même test une seconde fois : refusé, rien n'est écrit
    assert "déjà dans la suite" in facade.studio_generer_depuis_bdd("DEMO-13")["ajout_refuse"]
    with pytest.raises(FileExistsError):
        facade.studio_generer_depuis_bdd("DEMO-13", ecrire=True)
    assert pj.lire_fichier(g["chemin"]) == suite

    # un test sans parcours métier garde sa propre suite ; un chemin imposé n'est jamais un ajout
    g = facade.studio_generer_depuis_bdd("DEMO-15")
    assert (g["chemin"], g["parcours"], g["ajout"]) == ("tests/banque_web/sans_module/liste_des_comptes.robot", "", False)
    g = facade.studio_generer_depuis_bdd("DEMO-15", chemin="tests/banque_web/sans_module/faire_un_virement.robot")
    assert g["ajout"] is False
    with pytest.raises(FileExistsError):
        facade.studio_generer_depuis_bdd("DEMO-15", ecrire=True, chemin="tests/banque_web/sans_module/faire_un_virement.robot")


def test_la_suite_existante_du_parcours_est_retrouvee_par_ses_tests(banque):
    """Dépôt existant : la suite du parcours n'a pas le nom du parcours, elle est reconnue aux clés Xray qu'elle porte."""
    from atelier.domain import projet as pj
    from atelier.generation import bdd

    f = pj.PROJECT_DIR / "tests" / "virements" / "parcours_virement.robot"
    f.parent.mkdir(parents=True)
    f.write_text(SUITE.replace("Resource    ../../resources/socle/commun.resource\n", ""), "utf-8")
    m = bdd.creer("DEMO-13", "Virement au plafond", depuis_xray={"gherkin": GHERKIN, "resume": "Virement au plafond"})
    g = bdd.generer_robot(m)
    assert g["ajout"] and g["chemin"] == "tests/virements/parcours_virement.robot" and "porte déjà des tests du parcours" in g["raison_suite"]
    assert "Virement simple" in g["contenu"] and "Virement au plafond" in g["contenu"]


def test_sans_relation_test_exigence_on_rattache_a_la_main(banque):
    """Aucun lien entre le test et une US : le test garde sa suite, sauf si l'automaticien choisit son parcours métier
    ou une suite existante du dépôt. Le choix passe avant la déduction par les US."""
    from fastapi.testclient import TestClient

    from atelier.adapters import facade
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.domain import projet as pj
    from atelier.generation import bdd, suites_parcours as sp
    from web_app_loader import charger_app_web

    for cle, titre in (("LIBRE-1", "Ajouter un bénéficiaire"), ("LIBRE-2", "Supprimer un bénéficiaire"), ("LIBRE-3", "Exporter un relevé")):
        bdd.creer(cle, titre, depuis_xray={"gherkin": GHERKIN, "resume": titre})          # tests inconnus de la copie Xray : aucune US
    g = facade.studio_generer_depuis_bdd("LIBRE-1")
    assert (g["parcours"], g["ajout"]) == ("", False) and "choisir son parcours métier ou une suite existante" in g["raison_suite"]

    # parcours choisi à la main : il n'a même pas besoin d'exigences rattachées
    p = pu.enregistrer("", {"nom": "Gérer ses bénéficiaires", "plateforme": "web"})
    o = sp.options("LIBRE-1")
    assert o["deduit"] == "" and {"Faire un virement", "Gérer ses bénéficiaires"} <= {x["nom"] for x in o["parcours"]} and o["suites"] == []
    assert sp.rattacher("LIBRE-1", parcours="Gérer ses bénéficiaires")["parcours"] == p["id"]
    g = facade.studio_generer_depuis_bdd("LIBRE-1", ecrire=True)
    assert g["chemin"] == "tests/banque_web/sans_module/gerer_ses_beneficiaires.robot" and "choisi à la main" in g["raison_suite"]
    sp.rattacher("LIBRE-2", parcours=p["id"])
    g = facade.studio_generer_depuis_bdd("LIBRE-2", ecrire=True)
    assert g["ajout"] and g["chemin"] == "tests/banque_web/sans_module/gerer_ses_beneficiaires.robot"
    suite = pj.lire_fichier(g["chemin"])
    assert "[Tags]    LIBRE-1" in suite and "[Tags]    LIBRE-2" in suite

    # suite existante choisie directement, sans parcours
    sp.rattacher("LIBRE-3", suite=g["chemin"])
    g3 = facade.studio_generer_depuis_bdd("LIBRE-3")
    assert g3["ajout"] and g3["chemin"] == g["chemin"] and "Suite choisie à la main" in g3["raison_suite"] and g3["parcours"] == ""
    assert sp.options("LIBRE-3")["choix"] == {"parcours": "", "suite": g["chemin"]}
    assert [x["fichier"] for x in sp.options("LIBRE-3")["suites"]] == [g["chemin"]]

    # contrôles, et retour à la déduction quand le choix est effacé
    with pytest.raises(ValueError, match="pas les deux"):
        sp.rattacher("LIBRE-3", parcours=p["id"], suite=g["chemin"])
    with pytest.raises(KeyError, match="Parcours inconnu"):
        sp.rattacher("LIBRE-3", parcours="Inconnu")
    with pytest.raises(KeyError, match="Suite inconnue"):
        sp.rattacher("LIBRE-3", suite="tests/absente.robot")
    sp.rattacher("LIBRE-3")
    assert facade.studio_generer_depuis_bdd("LIBRE-3")["ajout"] is False and "parcours" not in bdd.charger("LIBRE-3")

    # le choix passe avant la déduction : DEMO-11 couvre l'US du parcours « Faire un virement »
    bdd.creer("DEMO-11", "Virement simple", depuis_xray={"gherkin": GHERKIN, "resume": "Virement simple"})
    assert sp.options("DEMO-11")["deduit"] == "Faire un virement"
    sp.rattacher("DEMO-11", parcours=p["id"])
    assert facade.studio_generer_depuis_bdd("DEMO-11")["parcours"] == "Gérer ses bénéficiaires"

    # routes de l'atelier
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    assert c.get("/api/bdd/LIBRE-3/rangement").json()["choix"] == {"parcours": "", "suite": ""}
    assert c.post("/api/bdd/LIBRE-3/operation", json={"op": "rangement", "suite": g["chemin"]}).status_code == 200
    assert c.post("/api/bdd/LIBRE-3/generer", json={"ecrire": False}).json()["chemin"] == g["chemin"]
    assert c.post("/api/bdd/LIBRE-3/operation", json={"op": "rangement", "suite": "tests/absente.robot"}).status_code == 400


class _XrayQuiCree:
    """Faux client Xray : crée un test Cucumber et rend sa clé ; aucun test préexistant."""
    def __init__(self):
        self.crees = []

    def lire_gherkin(self, cle):
        return None

    def creer_test_cucumber(self, projet_xray, resume, gherkin):
        self.crees.append(resume)
        return {"cle": f"{projet_xray}-{500 + len(self.crees)}", "issueId": str(9000 + len(self.crees))}

    def ranger_test(self, *a):
        pass


def test_la_cle_du_test_xray_arrive_dans_le_code_robot(banque):
    """Le scénario est publié en BDD dans Xray, et la clé du test créé devient le tag du test Robot : à la génération si
    le scénario est déjà publié, par remplacement du tag si le script était déjà écrit."""
    from atelier.adapters import facade
    from atelier.domain import projet as pj
    from atelier.generation import bdd, conception, studio

    # 1. script écrit AVANT la publication : il porte la clé locale du scénario
    bdd.creer("parcours_releve", "Exporter un relevé", depuis_xray={"gherkin": GHERKIN, "resume": "Exporter un relevé"})
    g = facade.studio_generer_depuis_bdd("parcours_releve", ecrire=True)
    assert (g["cle_xray"], g["tag"]) == ("", "parcours_releve") and "[Tags]    parcours_releve" in pj.lire_fichier(g["chemin"])
    avant = pj.lire_fichier(g["chemin"])
    r = conception.publier_bdd("parcours_releve", "DEMO", xray=_XrayQuiCree())
    assert r["cle_xray"] == "DEMO-501" and r["scripts_mis_a_jour"] == [g["chemin"]] and "clé DEMO-501 reportée" in r["resultat"]
    apres = pj.lire_fichier(g["chemin"])
    assert "[Tags]    DEMO-501" in apres and "parcours_releve" not in [x for l in apres.splitlines() if "[Tags]" in l for x in l.split()]
    assert apres == avant.replace("[Tags]    parcours_releve", "[Tags]    DEMO-501")              # seul le tag change
    assert studio.revues_scripts()[g["chemin"]]["statut"] == "Generated"                           # tag seul : revue inchangée
    assert conception.cle_xray_du_scenario("parcours_releve") == "DEMO-501"
    assert conception.reporter_cle_xray("parcours_releve", "DEMO-501") == []                       # rien à refaire

    # 2. scénario publié AVANT la génération : le tag est d'emblée la clé Xray
    bdd.creer("parcours_plafond", "Changer son plafond", depuis_xray={"gherkin": GHERKIN, "resume": "Changer son plafond"})
    assert conception.publier_bdd("parcours_plafond", "DEMO", xray=_XrayQuiCree())["scripts_mis_a_jour"] == []
    g = facade.studio_generer_depuis_bdd("parcours_plafond")
    assert (g["cle_xray"], g["tag"]) == ("DEMO-501", "DEMO-501") and "[Tags]    DEMO-501" in g["contenu"]

    # 3. scénario créé depuis un test Xray : sa clé est déjà celle du test
    bdd.creer("DEMO-15", "Liste des comptes", depuis_xray={"gherkin": GHERKIN, "resume": "Liste des comptes"})
    assert facade.studio_generer_depuis_bdd("DEMO-15")["cle_xray"] == "DEMO-15"


def test_le_nom_du_type_gherkin_dans_xray_est_reglable(banque):
    """« Cucumber » est le nom par défaut du type de test Gherkin dans Xray Cloud ; un projet peut le nommer « Gherkin ».
    Le nom réglé sert à créer le test à la publication, et les deux noms usuels restent reconnus à la lecture."""
    from atelier.generation import bdd, conception

    class Xray(_XrayQuiCree):
        def creer_test_cucumber(self, projet_xray, resume, gherkin, **options):
            self.options = options
            return super().creer_test_cucumber(projet_xray, resume, gherkin)

    assert conception.type_gherkin() == "Cucumber" and conception.noms_gherkin() == {"cucumber", "gherkin"}
    bdd.creer("parcours_a", "A", depuis_xray={"gherkin": GHERKIN, "resume": "A"})
    x = Xray()
    r = conception.publier_bdd("parcours_a", "DEMO", xray=x)
    assert x.options == {} and "test Gherkin créé (DEMO-501, type Xray « Cucumber »)" in r["resultat"]   # défaut : appel inchangé

    m = conception.mapping()
    conception.enregistrer_mapping({"types": [{**t, "xray": "Gherkin"} if t["editeur"] == "bdd" else t for t in m["types"]]})
    assert conception.type_gherkin() == "Gherkin"
    bdd.creer("parcours_b", "B", depuis_xray={"gherkin": GHERKIN, "resume": "B"})
    x = Xray()
    r = conception.publier_bdd("parcours_b", "DEMO", xray=x)
    assert x.options == {"type_test": "Gherkin"} and "type Xray « Gherkin »" in r["resultat"]
    with pytest.raises(ValueError, match="Nom d'un type de test Xray"):
        conception.enregistrer_mapping({"types": [{"xray": "", "editeur": "bdd"}]})


def test_l_editeur_de_code_connait_le_fil(banque):
    """Propriétés d'une suite : revue technique, parcours métier, rangement. Contrôle : une clé locale de scénario n'est
    pas une clé absente."""
    from atelier.adapters import facade
    from atelier.generation import bdd, conception, editeur

    bdd.creer("DEMO-11", "Virement simple", depuis_xray={"gherkin": GHERKIN, "resume": "Virement simple"})
    g = facade.studio_generer_depuis_bdd("DEMO-11", ecrire=True)
    p = editeur.proprietes(g["chemin"])
    assert p["suite"]["revue"] == "Generated" and p["suite"]["parcours"] == ["Faire un virement"] and p["suite"]["structure"]["conforme"]
    assert p["tests"][0]["parcours"] == "Faire un virement"

    lint = lambda tag: [x["message"] for x in editeur.lint(f"*** Test Cases ***\nUn test\n    [Tags]    {tag}\n    Initialiser Le Test    &{{JDD_X}}\n    Log    x\n")["problemes"]
                        if "tag" in x["message"]]  # noqa: E731
    assert lint("DEMO-11") == []
    assert lint("smoke") == ["Test « Un test » sans tag de clé Xray."]
    bdd.creer("parcours_releve", "Exporter un relevé", depuis_xray={"gherkin": GHERKIN, "resume": "Exporter un relevé"})
    assert "clé locale d'un scénario pas encore publié dans Xray" in lint("parcours_releve")[0]
    conception.publier_bdd("parcours_releve", "DEMO", xray=_XrayQuiCree())
    assert "publié dans Xray sous DEMO-501 : remplacer le tag par DEMO-501" in lint("parcours_releve")[0]


def test_sans_xray_l_identifiant_bdd_suffit_aux_conventions(banque, monkeypatch):
    """Xray non utilisé : l'identifiant du test BDD en tag satisfait les conventions, comme le contrôle « identifiant »
    de la revue (aucune publication Xray exigée) ; un test sans identifiant reste signalé."""
    from atelier.generation import bdd, editeur
    from atelier.intelligence import chemin

    monkeypatch.setattr(chemin, "integrations", lambda: {"xray": False, "jira": False})
    bdd.creer("parcours_releve", "Exporter un relevé", depuis_xray={"gherkin": GHERKIN, "resume": "Exporter un relevé"})
    lint = lambda tag: [x["message"] for x in editeur.lint(f"*** Test Cases ***\nUn test\n    [Tags]    {tag}\n    Initialiser Le Test    &{{JDD_X}}\n    Log    x\n")["problemes"]
                        if "tag" in x["message"]]  # noqa: E731
    assert lint("parcours_releve    e2e") == []
    assert lint("smoke") == ["Test « Un test » sans tag de clé Xray."]


def test_suite_du_parcours_retrouvee_par_le_tag_bdd_sans_xray(monkeypatch):
    """Projet sans Xray : les tests portent l'identifiant de leur scénario BDD en tag (pas de clé Xray). La suite du
    parcours se retrouve par ce tag, et par le nœud du parcours que portent les scénarios du MBT."""
    from atelier.discovery import parcours_utilisateur
    from atelier.generation import bdd, conception
    from atelier.generation import suites_parcours as sp

    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "mbt_panier_1"}, {"cle": "mbt_panier_2"}])
    monkeypatch.setattr(bdd, "charger", lambda cle: {"cle": cle, "parcours": "parcours:panier"})
    monkeypatch.setattr(conception, "cle_xray_du_scenario", lambda cle: "")
    monkeypatch.setattr(parcours_utilisateur, "_lire", lambda pid: {"id": pid, "noeud": "parcours:panier"})
    inv = {"tests": {"p.robot::A": {"fichier": "tests/panier/p.robot", "cles_xray": [], "tags": ["mbt_panier_1", "mbt"]},
                     "x.robot::B": {"fichier": "tests/autre/x.robot", "cles_xray": [], "tags": ["autre"]}}}
    p = {"id": "PU-panier", "nom": "Panier", "exigences": []}                                     # résumé sans « noeud »
    assert sp.suite_du_parcours(p, inv, sauf_cle="mbt_panier_2") == "tests/panier/p.robot"


def test_remplacer_ne_change_que_les_cas_du_scenario():
    """Scénario modifié, test déjà dans la suite partagée : seuls ses cas (son tag) sont remplacés, le reste est gardé."""
    from atelier.generation import suites_parcours as sp

    suite = SUITE.replace("*** Keywords ***", "Virement au plafond\n    [Tags]    DEMO-13\n    Given Ancienne Etape\n\n"
                                               "Virement différé\n    [Tags]    DEMO-14\n    Given Se Connecter\n\n*** Keywords ***")
    r = sp.remplacer(suite, GENERE, "DEMO-13")
    c = r["contenu"]
    assert r["remplaces"] == ["Virement au plafond"] and r["tests"] == ["Virement au plafond"] and r["keywords"] == ["Saisir Le Plafond"]
    assert "Ancienne Etape" not in c and "When Saisir Le Plafond" in c and c.count("[Tags]    DEMO-13") == 1
    assert c.index("Virement simple") < c.index("Virement au plafond") < c.index("Virement différé")   # à sa place
    assert "Resource    ../../resources/socle/virement.resource" in c and c.count("*** Test Cases ***") == 1
    with pytest.raises(ValueError, match="rien à remplacer"):
        sp.remplacer(SUITE, GENERE, "DEMO-13")                                                         # absent : rien à remplacer
    with pytest.raises(FileExistsError, match="autre scénario"):
        sp.remplacer(suite, GENERE.replace("Virement au plafond\n", "Virement différé\n"), "DEMO-13")  # nom d'un autre test


def test_un_test_deja_dans_la_suite_du_parcours_se_met_a_jour(banque):
    """Le scénario d'un test déjà ajouté à la suite du parcours change : remplacer=True met à jour ses seuls cas, les
    autres tests de la suite restent identiques ; l'ancienne version est sauvegardée ; un scénario validé est refusé."""
    from atelier.adapters import facade
    from atelier.domain import projet as pj
    from atelier.generation import bdd

    for cle, titre in (("DEMO-11", "Virement simple"), ("DEMO-13", "Virement au plafond")):
        bdd.creer(cle, titre, depuis_xray={"gherkin": GHERKIN, "resume": titre})
        facade.studio_generer_depuis_bdd(cle, ecrire=True)
    g = facade.studio_generer_depuis_bdd("DEMO-13")
    chemin = g["chemin"]
    avant = pj.lire_fichier(chemin)
    cas = avant[avant.index("*** Test Cases ***"):]
    bloc_11 = cas[cas.index("\nVirement simple\n"):cas.index("\nVirement au plafond\n")]
    assert "[Tags]    DEMO-11" in bloc_11

    m = bdd.charger("DEMO-13")
    m["scenarios"][0]["etapes"].append({**m["scenarios"][0]["etapes"][-1], "texte": "Contrôler Le Plafond"})
    bdd.sauver(m)
    assert "remplacer=True" in facade.studio_generer_depuis_bdd("DEMO-13")["ajout_refuse"]
    with pytest.raises(FileExistsError):
        facade.studio_generer_depuis_bdd("DEMO-13", ecrire=True)                                        # sans demande : rien
    g = facade.studio_generer_depuis_bdd("DEMO-13", ecrire=True, remplacer=True)
    apres = pj.lire_fichier(chemin)
    assert g["tests_remplaces"] == ["Virement au plafond"] and g["sauvegarde"].startswith("studio/remplaces/")
    assert bloc_11 in apres and "Contrôler Le Plafond" in apres and apres.count("Virement au plafond\n") == 1

    apercu = facade.studio_generer_depuis_bdd("DEMO-13")
    # la sauvegarde (studio/remplaces/) n'est pas une suite du dépôt : la suite du parcours reste la vraie suite
    assert apercu["chemin"] == chemin, apercu["chemin"]
    with pytest.raises(PermissionError, match="maintenance"):
        bdd.ecrire_generation({**bdd.charger("DEMO-13"), "statut": "validé"}, apercu, remplacer=True)
    assert pj.lire_fichier(chemin) == apres
    # maintenance ouverte sur le test validé : la mise à jour du code n'est pas bloquée
    en_maintenance = {**bdd.charger("DEMO-13"), "statut": "validé", "maintenance": {"cause": "test", "etat": "en_cours"}}
    assert bdd.ecrire_generation(en_maintenance, apercu, remplacer=True)["tests_remplaces"] == ["Virement au plafond"]
