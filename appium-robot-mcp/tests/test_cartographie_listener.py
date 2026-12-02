"""Listener de cartographie des runs Robot, sans Appium : faux keywords, faux écrans. Ce qu'un run laisse dans la carte
doit suffire à un graphe pertinent : élément manipulé même si l'écran ne change pas, transition reliée à son élément,
étape MÉTIER (pas l'enveloppe technique), vérification rattachée à son élément et à son écran."""
import pytest


class KW:
    def __init__(self, name, owner="", args=(), status="PASS", type_="KEYWORD"):
        self.name, self.owner, self.args, self.status, self.type = name, owner, tuple(args), status, type_


class Cas:
    def __init__(self, name, tags, status="PASS", message=""):
        self.name, self.tags, self.status, self.message = name, tags, status, message


def _el(cle, libelle, rid, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id=com.demo:id/{rid}"]}


@pytest.fixture
def run(projet, monkeypatch):
    from atelier.discovery import carte
    from atelier.execution.listeners.cartographie_listener import cartographie_listener

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    connexion = [_el("bouton_btnconnect", "Se connecter", "btnConnect"), _el("case_remember", "Se souvenir de moi", "checkBoxRemember", "case"),
                 _el("bouton_btnopenaccount", "Deviens client", "btnOpenAccount")]
    accueil = [_el("texte_welcome", "Bienvenue", "welcome", "texte"), _el("bouton_btnsearch", "Rechercher", "btnSearch")]
    ecrans = {"connexion": carte.observer(connexion, "android"), "accueil": carte.observer(accueil, "android")}
    etat = {"courant": "connexion"}
    variables = {"${LOGIN_REMEMBER}": 'xpath=//*[@resource-id="com.demo:id/checkBoxRemember"]',
                 "${LOGIN_BTN}": "id=com.demo:id/btnConnect", "${locator}": "", "${DASH_SEARCH}": "id=com.demo:id/btnSearch"}
    l = cartographie_listener()

    def observer():
        import time

        o = (ecrans[etat["courant"]], "android", [])
        l.dernier = (o, time.monotonic())
        return o

    monkeypatch.setattr(l, "_observer", observer)
    monkeypatch.setattr(cartographie_listener, "_resoudre", staticmethod(lambda v: variables.get(v, v)))
    monkeypatch.setattr("time.sleep", lambda s: None)

    def jouer(kw, corps=None):
        l.start_keyword(kw, kw)
        if corps:
            corps()
        l.end_keyword(kw, kw)

    return l, jouer, etat, variables, ecrans


def test_un_run_laisse_de_quoi_tracer_un_graphe_pertinent(run):
    from atelier.discovery import carte

    l, jouer, etat, variables, ecrans = run
    t = Cas("Basculer la mémorisation", ["DEMO-1"])
    l.start_test(t, t)

    def cliquer(nom_var, puis=None):
        """« Attendre Et Cliquer    ${X} » du dépôt, qui appelle AppiumLibrary.Click Element    ${locator}."""
        def corps():
            variables["${locator}"] = variables[nom_var]
            a = KW("Click Element", "AppiumLibrary", ["${locator}"])
            l.start_keyword(a, a)
            if puis:
                etat["courant"] = puis
            l.end_keyword(a, a)
        jouer(KW("Attendre Et Cliquer", "actions_mobile", [nom_var]), corps)

    # Quand je coche « Se souvenir de moi » : l'écran ne change pas
    jouer(KW("When Je Coche La Mémorisation", "login_steps"), lambda: jouer(KW("Cocher Se Souvenir De Moi", "login_page"), lambda: cliquer("${LOGIN_REMEMBER}")))
    # Et je valide la connexion : l'écran change
    jouer(KW("And Je Valide La Connexion", "login_steps"), lambda: jouer(KW("Valider La Connexion", "login_page"), lambda: cliquer("${LOGIN_BTN}", "accueil")))
    # Alors le tableau de bord est affiché : vérification d'un élément
    jouer(KW("Then Le Tableau De Bord Est Affiché", "login_steps"),
          lambda: jouer(KW("Wait Until Element Is Visible", "AppiumLibrary", ["${DASH_SEARCH}"])))
    l.end_test(t, t)

    cnx, acc = ecrans["connexion"]["id"], ecrans["accueil"]["id"]
    touches = carte.touches()[cnx]
    assert touches["case_remember"]["tests"] == ["DEMO-1"]                      # manipulée, sans changement d'écran
    assert touches["case_remember"]["libelle"] == "Cocher Se Souvenir De Moi"   # l'étape métier, pas « Attendre Et Cliquer »
    tr = carte.transitions()
    assert len(tr) == 1 and (tr[0]["de"], tr[0]["vers"]) == (cnx, acc)
    assert tr[0]["action"]["cle"] == "bouton_btnconnect" and tr[0]["action"]["libelle"] == "Valider La Connexion"
    assert tr[0]["action"]["locator"] == "id=com.demo:id/btnConnect" and tr[0]["tests"] == ["DEMO-1"]
    etapes = carte.traces()["DEMO-1"][0]["etapes"]
    assert [e["type"] for e in etapes] == ["action", "passage", "verification", "verification"]  # élément vérifié, puis étape « Alors »
    assert etapes[0]["element"] == "case_remember" and etapes[0]["ecran"] == cnx
    v = etapes[2]
    assert v["ecran"] == acc and v["element"] == "bouton_btnsearch" and "${" not in v["cible"]
    assert all(e["phase"] == "corps" for e in etapes)


def test_locator_de_test_rapproche_de_l_element_de_la_carte(run):
    from atelier.discovery import carte

    _, _, _, _, ecrans = run
    cnx = ecrans["connexion"]["id"]
    assert carte.cle_pour_locator(cnx, 'xpath=//*[@resource-id="com.demo:id/btnConnect"]', "android") == "bouton_btnconnect"
    assert carte.cle_pour_locator(cnx, '//*[@text="Deviens client"]', "android") == "bouton_btnopenaccount"
    assert carte.cle_pour_locator(cnx, 'xpath=//x[@resource-id="com.demo:id/absent"] | //*[@resource-id="com.demo:id/checkBoxRemember"]', "android") == "case_remember"
    assert carte.cle_pour_locator(cnx, "id=com.demo:id/inconnu", "android") == ""
    assert carte.enregistrer_touche(cnx, "android", "", '//*[@text="Jean Dupont"]') is None          # jamais un texte comme référence
