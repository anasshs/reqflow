"""Adopter un dépôt Robot existant : les tests Gherkin deviennent des scénarios BDD (clé Xray, jeu de données), les
suites deviennent des parcours (techniques écartées d'office), et un run cartographié donne leurs écrans aux parcours."""
import pytest

SUITE = """*** Settings ***
Documentation    Consulter ses comptes — suite historique de l'équipe
Resource    ../../resources/pages/compte.resource

*** Test Cases ***
Consulter le solde
    [Tags]    DEMO-101    smoke
    [Documentation]    Le solde du compte courant s'affiche
    Initialiser Le Test    &{JDD_CLIENT_A}
    Given the customer is logged in
    When he opens his account
    Then the balance is displayed

Mot de passe technique
    [Tags]    DEMO-102
    Ouvrir L'Application
"""
LOGIN = """*** Test Cases ***
Connexion
    [Tags]    DEMO-103
    Étant donné que l'application est ouverte
    Quand je me connecte
    Alors le tableau de bord s'affiche
"""


@pytest.fixture
def depot(tmp_path, monkeypatch):
    from atelier.discovery import carte
    from atelier.domain import projet
    from atelier.execution import orchestrateur

    monkeypatch.setattr(projet, "PROJECT_DIR", tmp_path)
    monkeypatch.setenv("ATELIER_FLUX", "simple")
    monkeypatch.setattr(orchestrateur, "demarrer", lambda: None)
    carte.creer_app("Banque Démo", ["android"])
    d = tmp_path / "tests" / "banque_demo"
    (d / "comptes").mkdir(parents=True)
    (d / "login").mkdir(parents=True)
    (d / "comptes" / "consulter_comptes.robot").write_text(SUITE, "utf-8")
    (d / "login" / "connexion.robot").write_text(LOGIN, "utf-8")
    return tmp_path


def test_analyse_import_parcours_et_ecrans(depot):
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.generation import adoption, bdd, kanban

    a = adoption.analyser()
    assert a["tests"] == 3 and a["gherkin"] == 2 and a["avec_xray"] == 3
    par = {s["suite"].split("/")[-1]: s for s in a["suites"]}
    assert par["consulter_comptes.robot"]["nom"] == "Consulter ses comptes" and par["consulter_comptes.robot"]["type"] == "parcours"
    assert par["connexion.robot"]["type"] == "technique"                                       # suite de connexion : décochée d'office
    r = adoption.importer_scenarios()
    assert sorted(r["crees"]) == ["DEMO-101", "DEMO-103"] and not r["refus"]                   # le test sans Gherkin n'est pas repris
    m = bdd.charger("DEMO-101")
    assert m["jdd"] == "CLIENT_A" and m["statut"] == "validé" and m["origine"]["type"] == "depot"
    texte = bdd.serialiser(m)
    assert "Given the customer is logged in" in texte and "Then the balance is displayed" in texte and "@smoke" in texte
    assert "Quand je me connecte" in bdd.serialiser(bdd.charger("DEMO-103"))                  # Gherkin français gardé
    t = next(x for x in kanban.tableau()["tickets"] if x["id"] == "DEMO-101")
    assert t["xray"] == "DEMO-101" and t["tests"] == ["tests/banque_demo/comptes/consulter_comptes.robot::Consulter le solde"]
    assert adoption.importer_scenarios()["crees"] == []                                         # rien n'est importé deux fois
    assert all(x["deja"] for s in adoption.analyser()["suites"] for x in s["tests"] if x["gherkin"])
    c = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])
    assert len(c["parcours_crees"]) == 1 and c["scenarios_rattaches"] == 1
    pid = c["parcours_crees"][0]
    assert bdd.charger("DEMO-101")["parcours"] == pid and not bdd.charger("DEMO-103").get("parcours")
    assert pid in kanban.tableau()["tickets"][0]["sujets"] or any(pid in x["sujets"] for x in kanban.tableau()["tickets"] if x["id"] == "DEMO-101")
    # run cartographié : la carte retient les tests Xray qui passent par chaque écran
    for nom, tests in (("accueil", ["DEMO-101", "DEMO-103"]), ("compte", ["DEMO-101"]), ("autre", ["DEMO-999"])):
        e = carte.observer([{"key": f"titre_{nom}", "type": "texte", "libelle": nom, "locators": [f"id=titre_{nom}"]}], "android")
        e = carte.ecran(e["id"])
        e["utilise_par"] = tests
        carte._save_ecran(e)
    adoption.ecrans_des_parcours()
    assert len(pu.obtenir(pid)["ecrans"]) == 2                                                # accueil et compte, pas « autre »


def test_ecrans_deduits_du_depot_proposes_au_parcours(depot):
    """Sans run cartographié : l'écran dont les locators sont utilisés par les keywords des tests du parcours lui est
    proposé (lien déduit, à valider) ; un écran qu'aucun de ses tests ne touche ne l'est pas."""
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import adoption

    carte.maj_app(**{"android": {"app_package": "com.demo.banque"}})
    (depot / "resources" / "locators").mkdir(parents=True)
    (depot / "resources" / "pages").mkdir(parents=True)
    (depot / "resources" / "locators" / "compte_locators.resource").write_text(
        "*** Variables ***\n${SOLDE}    ${SOLDE_${PLATFORM}}\n${SOLDE_ANDROID}    id=${APP_ID}:id/tvSolde\n", "utf-8")
    (depot / "resources" / "pages" / "compte.resource").write_text(
        "*** Settings ***\nResource    ../locators/compte_locators.resource\n\n*** Keywords ***\n"
        "the balance is displayed\n    Wait Until Page Contains Element    ${SOLDE}\n", "utf-8")
    a = adoption.analyser()
    adoption.importer_scenarios()
    pid = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])["parcours_crees"][0]
    for nom, rid in (("compte", "tvSolde"), ("autre", "tvAutre")):
        carte.observer([{"key": f"el_{nom}", "type": "texte", "libelle": nom, "locators": [f"id=com.demo.banque:id/{rid}"]}], "android")
    connaissance.vider_cache()
    r = adoption.ecrans_des_parcours()
    assert r["deduits_du_depot"] == 1
    p = pu.obtenir(pid)
    assert [e["lien"] for e in p["ecrans"]] == ["à valider"]
    rel = next(x for k, x in declarations.charger()["relations"].items() if k.startswith(f"{pu._lire(pid)['noeud']}|contient|"))
    assert rel["provenance"] == "déduit"


def test_apercu_d_un_dossier_sans_l_activer(depot, tmp_path_factory):
    from atelier.generation import adoption

    autre = tmp_path_factory.mktemp("autre")
    a = adoption.apercu(depot)
    assert a["suites"] == 2 and a["tests"] == 3 and a["gherkin"] == 2 and a["avec_xray"] == 3 and a["a_adopter"]
    assert adoption.apercu(autre)["a_adopter"] is False                                       # dossier sans tests Robot


def test_adoption_n_ecrase_pas_la_connaissance(depot):
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.generation import adoption, bdd

    adoption.importer_scenarios()
    p0 = pu.enregistrer("", {"nom": "Parcours déjà conçu", "objectif": "x"})["id"]
    m = bdd.charger("DEMO-101")
    m["parcours"] = p0
    bdd.sauver(m)
    adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": True} for s in adoption.analyser()["suites"]])
    assert bdd.charger("DEMO-101")["parcours"] == p0                                           # rattachement existant gardé
    # locators : celui que la carte connaissait déjà reste le premier
    res = depot / "resources" / "pages"
    res.mkdir(parents=True)
    (res / "compte.resource").write_text("*** Variables ***\n${BTN_SOLDE_ANDROID}    id=demo:id/importe\n", "utf-8")
    adoption.importer_locators()
    e = carte.ecran("compte")
    e["elements"]["btn_solde"]["locators"]["android"] = ["id=demo:id/connu"]
    carte._save_ecran(e)
    adoption.importer_locators()
    assert carte.ecran("compte")["elements"]["btn_solde"]["locators"]["android"] == ["id=demo:id/connu", "id=demo:id/importe"]


def test_changer_de_depot_reprend_la_connaissance(tmp_path, monkeypatch):
    from atelier.domain import projet, projets

    monkeypatch.setenv("ATELIER_PROJETS", str(tmp_path / "projets.json"))
    ancien, nouveau = tmp_path / "ancien", tmp_path / "nouveau"
    (ancien / "app_map" / "demo").mkdir(parents=True)
    (ancien / "app_map" / "demo" / "ecrans.json").write_text('{"a": 1}', "utf-8")
    (ancien / "parcours").mkdir()
    (ancien / "parcours" / "p1.yaml").write_text("nom: Virement", "utf-8")
    (ancien / "tests").mkdir()
    (ancien / "tests" / "vieux.robot").write_text("*** Test Cases ***", "utf-8")
    (nouveau / "parcours").mkdir(parents=True)
    (nouveau / "parcours" / "p1.yaml").write_text("nom: Autre", "utf-8")              # version du dépôt, différente
    monkeypatch.setattr(projet, "PROJECT_DIR", ancien.resolve())
    pid = projets.enregistrer({"nom": "Banque Démo", "dossier": str(ancien)})["projets"][0]["id"]
    r = projets.enregistrer({"id": pid, "nom": "Banque Démo", "dossier": str(nouveau)})
    b = r["reprise"]
    assert b["copies"] == 2 and b["conflits"] == ["parcours/p1.yaml"]
    assert (nouveau / "app_map" / "demo" / "ecrans.json").read_text("utf-8") == '{"a": 1}'
    assert (nouveau / "parcours" / "p1.yaml").read_text("utf-8") == "nom: Virement"            # la connaissance l'emporte
    assert [f.read_text("utf-8") for f in (nouveau / "parcours").glob("p1.yaml.conflit-depot-*")] == ["nom: Autre"]
    assert not (nouveau / "tests").exists()                                                     # scripts du dépôt : pas touchés
    assert (ancien / "parcours" / "p1.yaml").exists()                                          # ancien dossier intact
    assert projet.PROJECT_DIR == nouveau.resolve() and r["actif"] == pid              # projet actif : suit son dossier
    import pytest as _p
    with _p.raises(PermissionError):
        projets.enregistrer({"id": pid, "nom": "Banque Démo", "dossier": str(ancien)}, occupe="run en cours")


def test_etapes_gardent_leurs_arguments(depot):
    from atelier.generation import adoption

    (depot / "tests" / "banque_demo" / "comptes" / "args.robot").write_text(
        "*** Test Cases ***\nAvec arguments\n    [Tags]    DEMO-110\n    Given le compte est    ${COMPTE_A}\n    Then le solde est affiché\n", "utf-8")
    s = adoption.lire_suite("tests/banque_demo/comptes/args.robot")
    assert s["tests"][0]["etapes"] == [("given", "le compte est ${COMPTE_A}"), ("then", "le solde est affiché")]


def test_locators_en_robot_un_ecran_par_fichier(depot):
    from atelier.discovery import carte
    from atelier.generation import adoption

    carte.maj_app(**{"android": {"app_package": "com.demo.banque"}})
    f = depot / "resources" / "locators" / "virement" / "transfer_amount_locators.robot"
    f.parent.mkdir(parents=True)
    f.write_text("*** Variables ***\n${MONTANT_INPUT}    ${MONTANT_INPUT_${PLATFORM}}\n"
                 "${MONTANT_INPUT_ANDROID}    id=${APP_ID}:id/etAmount\n${MONTANT_INPUT_IOS}    accessibility_id=amount\n", "utf-8")
    r = adoption.importer_locators()
    assert r["ecrans_crees"] == 1
    assert carte.ecran("transfer_amount")["elements"]["montant_input"]["locators"] == {
        "android": ["id=com.demo.banque:id/etAmount"], "ios": ["accessibility_id=amount"]}


def test_ecrans_du_parcours_sans_preambule_ni_garde_et_deductions_perimees_retirees(depot):
    """Les écrans d'un parcours se déduisent du CORPS de ses tests (Quand / Alors) : l'écran de connexion touché par le
    préambule (« Étant donné ») et la popup touchée par un keyword de garde (« … si affichée ») n'en font pas partie. Une
    déduction devenue fausse (posée avant) est retirée ; un lien validé ne l'est jamais."""
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import adoption

    carte.maj_app(**{"android": {"app_package": "com.demo.banque"}})
    (depot / "resources" / "locators").mkdir(parents=True)
    (depot / "resources" / "pages").mkdir(parents=True)
    (depot / "resources" / "locators" / "compte_locators.resource").write_text(
        "*** Variables ***\n${SOLDE}    ${SOLDE_${PLATFORM}}\n${SOLDE_ANDROID}    id=${APP_ID}:id/tvSolde\n"
        "${CONNEXION}    ${CONNEXION_${PLATFORM}}\n${CONNEXION_ANDROID}    id=${APP_ID}:id/btnLogin\n"
        "${POPUP}    ${POPUP_${PLATFORM}}\n${POPUP_ANDROID}    id=${APP_ID}:id/popupOk\n", "utf-8")
    (depot / "resources" / "pages" / "compte.resource").write_text(
        "*** Settings ***\nResource    ../locators/compte_locators.resource\n\n*** Keywords ***\n"
        "the customer is logged in\n    Click Element    ${CONNEXION}\n\n"
        "he opens his account\n    Fermer La Popup Si Affichée\n\n"
        "Fermer La Popup Si Affichée\n    Click Element    ${POPUP}\n\n"
        "the balance is displayed\n    Wait Until Page Contains Element    ${SOLDE}\n", "utf-8")
    a = adoption.analyser()
    adoption.importer_scenarios()
    pid = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])["parcours_crees"][0]
    ecrans = {}
    for nom, rid in (("compte", "tvSolde"), ("connexion", "btnLogin"), ("popup", "popupOk")):
        e = carte.observer([{"key": f"el_{nom}", "type": "texte", "libelle": nom, "locators": [f"id=com.demo.banque:id/{rid}"]}], "android")
        carte.renommer(e["id"], nom)
        ecrans[nom] = e["id"]
    # une déduction ancienne (règle d'avant) : l'écran de connexion rattaché au parcours
    q = pu._lire(pid)
    declarations.ajouter_relation(q["noeud"], "ecran:connexion", "contient", auteur="ia", source=f"{adoption.SOURCE_DEDUITE} « x »")
    q["ecrans"].append(ecrans["connexion"])
    pu._ecrire(q)
    connaissance.vider_cache()
    r = adoption.ecrans_des_parcours()
    assert r["deduits_du_depot"] == 1
    assert pu._lire(pid)["ecrans"] == [ecrans["compte"]]                                  # ni connexion (préambule), ni popup
    rels = declarations.charger()["relations"]
    assert f"{q['noeud']}|contient|ecran:compte" in rels and f"{q['noeud']}|contient|ecran:connexion" not in rels


def test_phases_d_un_test_preambule_corps_cloture():
    """La phase vient de la structure du test : Setup et « Given » = préambule, Teardown = clôture, le reste = corps, même
    quand l'étape du parcours n'a aucun mot Gherkin (« La Rubrique S'Affiche »)."""
    from atelier.execution.listeners.cartographie_listener import phase_suivante as ph

    p = "preambule"
    p = ph(p, "SETUP", "J'Ouvre L'Application"); assert p == "preambule"
    p = ph(p, "KEYWORD", "Given Le Compte De Connexion Est"); assert p == "preambule"
    p = ph(p, "KEYWORD", "And Je Me Connecte"); assert p == "preambule"                       # « And » garde la phase en cours
    p = ph(p, "KEYWORD", "La Rubrique De Consultation S'Affiche"); assert p == "corps"         # sans « Quand » : le corps quand même
    p = ph(p, "KEYWORD", "And Le Solde Est Visible"); assert p == "corps"
    p = ph(p, "KEYWORD", "Given Autre Chose"); assert p == "corps"                             # jamais de retour en arrière
    p = ph(p, "TEARDOWN", "Terminer Le Test"); assert p == "cloture"
    assert ph(p, "KEYWORD", "Then Rien") == "cloture"
    assert ph("preambule", "KEYWORD", "Étant donné que je suis connecté") == "preambule" and ph("preambule", "KEYWORD", "Quand je consulte") == "corps"
    assert ph("preambule", "FOR", "") == "corps"                                               # une boucle dans le test : son corps


def test_seuls_les_ecrans_du_corps_entrent_dans_le_parcours(depot):
    """Run cartographié : la connexion (préambule) et la déconnexion (clôture) ne sont pas des écrans du parcours ; un
    écran déjà rattaché n'est pas repris une seconde fois ; l'assainissement liste d'abord, n'applique que sur demande, et
    ne touche pas à un écran ajouté à la main."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import adoption

    a = adoption.analyser()
    adoption.importer_scenarios()
    pid = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])["parcours_crees"][0]
    ids = {}
    for nom in ("connexion", "accueil", "compte", "manuel"):
        e = carte.ecran(carte.observer([{"key": f"titre_{nom}", "type": "texte", "libelle": nom, "locators": [f"id=titre_{nom}"]}], "android")["id"])
        e["utilise_par"] = [] if nom == "manuel" else ["DEMO-101"]
        carte._save_ecran(e)
        ids[nom] = e["id"]
    carte.enregistrer_trace("DEMO-101", "Consulter le solde", "PASS", [
        {"type": "passage", "de": "", "ecran": ids["connexion"], "phase": "preambule"},
        {"type": "passage", "de": ids["connexion"], "ecran": ids["accueil"], "phase": "preambule"},
        {"type": "passage", "de": ids["accueil"], "ecran": ids["compte"], "phase": "corps"},
        {"type": "verification", "ecran": ids["compte"], "phase": "corps"},
        {"type": "passage", "de": ids["compte"], "ecran": ids["connexion"], "phase": "cloture"}], structure=True)
    adoption.ecrans_des_parcours()
    assert set(pu._lire(pid)["ecrans"]) == {ids["accueil"], ids["compte"]}                    # d'où part le corps, et où il va ; pas la connexion
    adoption.ecrans_des_parcours()
    assert len(pu._lire(pid)["ecrans"]) == 2                                                  # rien n'est rattaché deux fois
    # parcours hérité d'avant la correction : la connexion rattachée par le run, un doublon, et un écran ajouté à la main
    q = pu._lire(pid)
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran(ids["connexion"]), "contient", source=f"{adoption.SOURCE_RUN} « x »")
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran(ids["manuel"]), "contient", source="déclaré par l'automaticien")
    q["ecrans"] += [ids["connexion"], ids["compte"], ids["manuel"]]
    pu._ecrire(q)
    r = adoption.assainir_parcours()
    b = r["parcours"][pid]
    assert r["applique"] is False and [x["ecran"] for x in b["retire"]] == [ids["connexion"]] and b["retire"][0]["motif"] == "hors du corps des tests"
    assert b["doublons"] == [ids["compte"]] and ids["manuel"] in b["garde"] and len(pu._lire(pid)["ecrans"]) == 5        # rien n'a changé
    adoption.assainir_parcours(appliquer=True)
    assert pu._lire(pid)["ecrans"] == [ids["accueil"], ids["compte"], ids["manuel"]]
    assert f"{q['noeud']}|contient|{pu._noeud_ecran(ids['connexion'])}" not in declarations.charger()["relations"]
    assert adoption.assainir_parcours()["parcours"] == {}                                     # plus rien à assainir


PAQUET = "com.banque.demonstration.application.mobile.recette"  # identifiants de plus de 40 caractères, comme une vraie app


def _vue(titre, ids, donnees=()):
    """Un écran observé : son titre, ses éléments identifiés (structure) et les lignes d'une liste (données, sans identifiant)."""
    els = [{"key": "titre", "type": "texte", "libelle": titre, "locators": [f"id={PAQUET}:id/tvTitle"], "rect": [0, 10, 300, 40]}]
    els += [{"key": i, "type": "bouton", "libelle": i, "locators": [f"id={PAQUET}:id/{i}"], "rect": [0, 100 + 40 * k, 300, 30]} for k, i in enumerate(ids)]
    els += [{"key": f"ligne_{k}", "type": "bouton", "libelle": d, "cliquable": True, "locators": [f"android=new UiSelector().text(\"{d}\")"],
             "rect": [0, 500 + 40 * k, 300, 30]} for k, d in enumerate(donnees)]
    return els


def test_meme_ecran_avec_d_autres_donnees_n_est_pas_un_second_ecran(depot):
    """Reconnaissance par la structure : une liste de résultats différente, une liste vide ou une ligne de plus ne créent
    jamais un écran ; deux étapes d'un formulaire au même titre mais aux champs différents restent deux écrans."""
    from atelier.discovery import carte

    structure = ["editText", "btnSearch", "imgDelete", "customRecyclerView", "ivIcon", "tvLabel"]
    villes_m = ["Marrakech", "Marrakech Plaza", "Marrakech-Médina", "Marrakech-Safi", "El Bour", "Ryads Parc", "Menara", "Gueliz"]
    villes_t = ["Tanger", "Tanger Med", "Tanger-Médina", "Tangerang", "Tangermünde", "Allemagne", "Malabata", "Achakar"]
    a = carte.observer(_vue("Ta destination", structure, villes_m), "android")
    b = carte.observer(_vue("Ta destination", structure, villes_t), "android")
    c = carte.observer(_vue("Ta destination", structure), "android")                                   # liste vide
    d = carte.observer(_vue("Ta destination", [x for x in structure if x != "imgDelete"], villes_m[:2]), "android")   # un élément en moins
    assert a["id"] == b["id"] == c["id"] == d["id"] and len(carte.ecrans()) == 1
    e1 = carte.observer(_vue("Transfert", ["accountSelector", "beneficiarySelector", "inputType", "btnContinue"]), "android")
    e2 = carte.observer(_vue("Transfert", ["inputAmount", "inputDate", "feesInput", "btnContinue"]), "android")
    assert e1["id"] != e2["id"] and len(carte.ecrans()) == 3                                            # deux étapes : deux écrans


def test_run_d_un_parcours_graphe_sans_doublon_depuis_l_ecran_de_depart(depot):
    """De bout en bout, comme un run cartographié : le parcours reçoit les écrans traversés par le CORPS de son test, à
    partir de l'écran de départ choisi, une seule fois chacun ; rejouer ne change rien ; ce qu'un ancien run avait
    rattaché à tort (connexion) et ce qui était seulement déduit du dépôt sort du parcours."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import adoption

    a = adoption.analyser()
    adoption.importer_scenarios()
    pid = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])["parcours_crees"][0]
    vues = {"connexion": _vue("Connexion", ["editLogin", "editPassword", "btnConnect"]),
            "accueil": _vue("Accueil", ["avatarView", "btnMenu", "soldeView", "navBar"]),
            "recherche": _vue("Planifie ton séjour", ["destinationView", "dateView", "roomView", "btnSearch"]),
            "destination_m": _vue("Ta destination", ["editText", "imgDelete", "customRecyclerView", "ivIcon"], ["Marrakech", "Marrakech Plaza", "Gueliz", "Menara", "El Bour"]),
            "destination_t": _vue("Ta destination", ["editText", "imgDelete", "customRecyclerView", "ivIcon"], ["Tanger", "Tanger Med", "Malabata", "Achakar", "Allemagne"]),
            "resultats": _vue("Choisis ton hôtel", ["chipGroupFilters", "hotelList", "btnMap", "sortView"], ["Hôtel Atlas", "Riad Zitoun"])}

    def jouer():
        """Ce que fait le listener pendant un test : chaque écran est observé pour ce test, et la trace garde les phases."""
        ids = {k: carte.observer(v, "android", test_key="DEMO-101")["id"] for k, v in vues.items()}
        pas = lambda de, vers, phase: {"type": "passage", "de": ids[de] if de else "", "ecran": ids[vers], "phase": phase}  # noqa: E731
        carte.enregistrer_trace("DEMO-101", "Réserver une nuitée", "PASS", [
            pas("", "connexion", "preambule"), pas("connexion", "accueil", "preambule"),
            pas("accueil", "recherche", "corps"), pas("recherche", "destination_m", "corps"), pas("destination_m", "recherche", "corps"),
            pas("recherche", "destination_t", "corps"), pas("destination_t", "resultats", "corps"),
            pas("resultats", "connexion", "cloture")], structure=True)
        return ids

    ids = jouer()
    assert ids["destination_m"] == ids["destination_t"] and len(carte.ecrans()) == 5                     # cinq écrans réels, pas six
    q = pu._lire(pid)
    # héritage d'un ancien run : la connexion rattachée au parcours, et une page de locators seulement déduite du dépôt
    fantome = carte.ecran(carte.observer(_vue("Page de locators", ["x1", "x2", "x3"]), "android")["id"])
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran(ids["connexion"]), "contient", source=f"{adoption.SOURCE_RUN} « x »")
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran(fantome["id"]), "contient", auteur="ia", source=f"{adoption.SOURCE_DEDUITE} « x »")
    q["ecrans"] = [ids["connexion"], fantome["id"]]
    q["point_depart_ecran"] = ids["recherche"]                                                        # « Départ ici »
    pu._ecrire(q)
    r = adoption.ecrans_des_parcours(depuis_depot=False)                                              # ce que fait la fin d'un run cartographié
    attendus = {ids["recherche"], ids["destination_m"], ids["resultats"]}
    assert set(pu._lire(pid)["ecrans"]) == attendus and len(pu._lire(pid)["ecrans"]) == 3              # ni connexion, ni accueil (avant le départ), ni fantôme
    assert r["assainis"].get(pid) == 1
    relations = declarations.charger()["relations"]
    assert {k.split("|contient|")[1] for k in relations if k.startswith(f"{q['noeud']}|contient|")} == {pu._noeud_ecran(i) for i in attendus}
    jouer()                                                                                           # le même run rejoué
    adoption.ecrans_des_parcours(depuis_depot=False)
    assert len(carte.ecrans()) == 6 and sorted(pu._lire(pid)["ecrans"]) == sorted(attendus)            # carte et parcours inchangés (5 + le fantôme)
    assert adoption.assainir_parcours()["parcours"] == {}


def test_doublons_de_la_carte_existante_proposes_a_la_fusion(depot):
    """Carte héritée : deux écrans créés autrefois pour le même écran (mêmes identifiants, autres données) sont proposés
    à la fusion ; deux étapes différentes au même titre ne le sont pas."""
    from atelier.discovery import carte

    structure = ["editText", "imgDelete", "customRecyclerView", "ivIcon"]
    for n, (titre, ids_, donnees) in enumerate([("Ta destination", structure, ["Marrakech"]), ("Ta destination", structure + ["statusView"], ["Tanger"]),
                                                ("Transfert", ["accountSelector", "beneficiarySelector", "inputType"], []), ("Transfert", ["inputAmount", "inputDate", "feesInput"], [])]):
        e = {"id": f"e_ancien{n}", "nom": "", "module": "", "alias": [], "titre": titre, "plateformes": {"android": {"signature": [f"x{n}"]}},
             "elements": {x["key"]: {"type": x["type"], "libelle": x["libelle"], "locators": {"android": x["locators"]}} for x in _vue(titre, ids_, donnees)},
             "etats": [], "changements": [], "utilise_par": ["DEMO-101"] if n == 1 else [], "essayes": {}, "cree": f"2026-01-0{n + 1}"}
        carte._save_ecran(e)
    g = carte.doublons_d_ecrans()
    assert len(g) == 1 and g[0]["titre"] == "Ta destination" and g[0]["garder"] == "e_ancien1" and g[0]["fusionner"] == ["e_ancien0"]   # garde le plus utilisé
    carte.fusionner("e_ancien0", "e_ancien1")
    assert carte.doublons_d_ecrans() == [] and len(carte.ecrans()) == 3


def test_recalibrage_statuts_pages_du_depot_et_consolidation(depot):
    """Recalibrage : le parcours observé fait référence. Une page de locators du dépôt reste « identifiée » et reliée aux
    écrans observés qu'elle couvre (jamais fusionnée d'office) ; ce qu'un run écarte devient « hors périmètre » sans rien
    effacer ; un doublon sûr est fusionné seul et journalisé ; un rapprochement refusé n'est plus proposé."""
    from atelier.discovery import carte, parcours_utilisateur as pu, recalibrage
    from atelier.domain import declarations
    from atelier.generation import adoption

    a = adoption.analyser()
    adoption.importer_scenarios()
    pid = adoption.creer_parcours([{"suite": s["suite"], "nom": s["nom"], "garder": s["type"] == "parcours"} for s in a["suites"]])["parcours_crees"][0]
    obs = lambda nom, ids, donnees=(), test="DEMO-101": carte.observer(_vue(nom, ids, donnees), "android", test_key=test)["id"]  # noqa: E731
    connexion = obs("Connexion", ["editLogin", "editPassword", "btnConnect"])
    recherche = obs("Planifie ton séjour", ["destinationView", "dateView", "roomView", "btnSearch"])
    resultats = obs("Choisis ton hôtel", ["chipGroupFilters", "hotelList", "btnMap", "sortView"])
    # une page de locators du dépôt, jamais observée, qui couvre DEUX écrans réels (et a un identifiant jamais vu)
    page = {"id": "e_page", "nom": "nuitee_page", "module": "", "alias": [], "titre": "", "plateformes": {}, "etats": [], "changements": [],
            "utilise_par": [], "essayes": {}, "importe_de": "resources/locators/nuitee_locators.resource", "cree": "2026-01-01",
            "elements": {k: {"type": "bouton", "libelle": k, "locators": {"android": [f"id={PAQUET}:id/{k}"]}}
                         for k in ("destinationView", "dateView", "btnSearch", "hotelList", "btnMap", "btnAncien")}}
    carte._save_ecran(page)
    carte.enregistrer_trace("DEMO-101", "Réserver", "PASS", [
        {"type": "passage", "de": "", "ecran": connexion, "phase": "preambule"},
        {"type": "passage", "de": connexion, "ecran": recherche, "phase": "preambule"},
        {"type": "passage", "de": recherche, "ecran": resultats, "phase": "corps"}], structure=True)
    q = pu._lire(pid)
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran(connexion), "contient", source=f"{adoption.SOURCE_RUN} « x »")
    declarations.ajouter_relation(q["noeud"], pu._noeud_ecran("e_page"), "contient", auteur="ia", source=f"{adoption.SOURCE_DEDUITE} « x »")
    q["ecrans"] = [connexion, "e_page"]
    pu._ecrire(q)
    r = recalibrage.analyser(pid)
    p = r["parcours"][0]
    assert {d["ecran"]: d["statut"] for d in p["detail"]} == {connexion: "observe", "e_page": "identifie"}
    assert [x["ecran"] for x in p["controles"]["ecrans_inconnus"]] == sorted([recherche, resultats])            # traversés, pas encore dans le parcours
    assert [x["ecran"] for x in p["controles"]["ecrans_non_observes"]] == ["e_page"]
    assert [x["ecran"] for x in p["controles"]["hors_perimetre"]["candidats"]] == [connexion]                  # proposé, pas encore appliqué
    pg = r["pages"][0]
    assert pg["nom"] == "nuitee_page" and {c["ecran"] for c in pg["couvre"]} == {recherche, resultats} and pg["non_confirmes"] == ["btnancien"]
    assert r["synthese"]["pages_du_depot"] == 1 and r["synthese"]["identifies"] == 1 and len(carte.ecrans()) == 4   # lecture seule : rien n'a bougé
    # le run met le parcours à jour : la connexion passe « hors périmètre » (gardée en mémoire), la page n'y est plus déduite
    adoption.ecrans_des_parcours(depuis_depot=False)
    q = pu._lire(pid)
    assert set(q["ecrans"]) == {recherche, resultats} and list(q["ecrans_hors_perimetre"]) == [connexion]
    assert q["ecrans_hors_perimetre"][connexion]["motif"] == "hors du corps des tests" and carte.ecran(connexion)["id"] == connexion   # l'écran existe toujours
    r = recalibrage.analyser(pid)
    assert r["parcours"][0]["statuts"] == {"observe": 2, "identifie": 0, "a_verifier": 0, "hors_perimetre": 1}
    assert sorted(r["parcours"][0]["controles"]["composants"]["pages"][0]["couvre"]) == ["Choisis ton hôtel", "Planifie ton séjour"]
    assert carte.ecran("e_page")["nom"] == "nuitee_page"                                                      # la page du dépôt n'est ni fusionnée ni supprimée
    # doublons hérités : un sûr (mêmes identifiants), un incertain (une partie seulement)
    base = ["editText", "imgDelete", "customRecyclerView", "ivIcon", "tvLabel", "btnBack", "searchBox", "chipA", "chipB", "chipC"]
    for n, ids_ in enumerate([base, base, base[:9] + ["statusView"]]):
        carte._save_ecran({"id": f"e_dest{n}", "nom": "", "module": "", "alias": [], "titre": "Ta destination", "plateformes": {"android": {"signature": [f"x{n}"]}},
                           "elements": {x["key"]: {"type": x["type"], "libelle": x["libelle"], "locators": {"android": x["locators"]}} for x in _vue("Ta destination", ids_)},
                           "etats": [], "changements": [], "utilise_par": ["DEMO-101"] if n == 0 else [], "essayes": {}, "cree": f"2026-02-0{n + 1}"})
    d = recalibrage.doublons()
    assert len(d) == 1 and d[0]["garder"] == "e_dest0" and set(d[0]["fusionner"]) == {"e_dest1", "e_dest2"} and d[0]["sur"] is False   # le groupe contient un incertain
    assert recalibrage.decider("distincts", "e_dest0", ["e_dest2"]) == {"distincts": ["e_dest2"]}
    d = recalibrage.doublons()
    assert d[0]["fusionner"] == ["e_dest1"] and d[0]["sur"] is True                                           # le refusé n'est plus proposé
    rapport = recalibrage.lancer()
    assert rapport["consolidation"]["nombre"] == 1 and "e_dest1" not in {e["id"] for e in carte.ecrans()}
    assert carte.ecran("e_dest1")["id"] == "e_dest0"                                                          # l'ancien identifiant mène à l'écran gardé
    assert recalibrage.dernier()["synthese"]["doublons"] == 0 and recalibrage.doublons() == []
    j = recalibrage.journal()
    assert [x["action"] for x in j][:2] == ["fusion", "écrans distincts"] and j[0]["auteur"] == "recalibrage" and j[0]["absorbe"] == "e_dest1"
    with pytest.raises(ValueError):
        recalibrage.decider("supprimer", "e_dest0", ["e_dest2"])
