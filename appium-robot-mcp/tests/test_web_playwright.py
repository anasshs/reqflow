"""Web en réel : Playwright sur un site HTML local (tests/fixtures/sites/), servi en 127.0.0.1."""
from __future__ import annotations

import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

from conftest import FIXTURES

pytest.importorskip("playwright")

if not os.environ.get("WEB_BROWSER_EXECUTABLE") and Path("/opt/pw-browsers/chromium").exists():
    os.environ["WEB_BROWSER_EXECUTABLE"] = "/opt/pw-browsers/chromium"


@pytest.fixture(scope="module")
def site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES / "sites"))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def session_web(projet, site):
    import server

    try:
        server.start_session(platform="web", url=f"{site}/accueil.html")
    except Exception as e:  # navigateur absent sur ce poste
        pytest.skip(f"Navigateur indisponible : {e}")
    yield server
    server.stop_session()


def test_elements_et_locators_browser_library(session_web):
    els = {e["key"]: e for e in session_web.get_screen_elements()["elements"]}
    assert els["lien_lien_comptes"]["locators"][0] == "data-testid=lien-comptes"
    assert els["lien_lienaide"]["locators"][0] == "id=lienAide"
    assert els["champ_montant"]["locators"][:2] == ["id=montant", 'css=input[name="montant"]']
    assert els["case_cgu"]["type"] == "case"
    assert session_web.check_locator("data-testid=lien-comptes")["nb_trouves"] == 1


def test_actions_et_carte_passive(session_web, site):
    s = session_web
    s.map_create_app("Site démo", ["web"], url=f"{site}/accueil.html")
    depart = s.where_am_i()
    s.tap("data-testid=lien-comptes")
    arrivee = s.where_am_i()
    assert arrivee["id"] != depart["id"]
    sorties = s.screen_info(depart["id"])["sorties"]
    assert [x["vers"] for x in sorties] == [arrivee["id"]]
    s.press_back()
    assert s.where_am_i()["id"] == depart["id"]
    assert s.goto_screen(arrivee["id"])["arrive"]


def test_exploration_bornee_par_un_perimetre(session_web, site):
    """Pendant une session bornée au module « Accueil » : l'exploration découvre « comptes » (le delta) et l'explore,
    arrive sur « aide » (déjà connu, hors périmètre), enregistre la transition, mais n'essaie rien depuis cet écran."""
    import app_map
    from atelier.discovery import sessions_discovery

    s = session_web
    s.map_create_app("Site périmètre", ["web"], url=f"{site}/accueil.html")
    accueil = s.where_am_i()["id"]
    s.open_url(f"{site}/aide.html")
    aide = s.where_am_i()["id"]
    app_map.renommer(accueil, "accueil", "Accueil")
    app_map.renommer(aide, "aide", "Aide")
    s.open_url(f"{site}/accueil.html")
    session = sessions_discovery.creer({"plateforme": "web", "perimetre_noeud": "module:Accueil"})
    sessions_discovery.demarrer(session["id"])
    try:
        bilan = s.explore(max_ecrans=6, profondeur=3, duree_max_s=120)
    finally:
        sessions_discovery.arreter(session["id"])
    assert bilan["arret"] == "terminé" and bilan["perimetre"] == "Accueil"
    assert bilan["nouveaux"] >= 1 and bilan["hors_perimetre"] >= 1            # « comptes » découvert ; arrivée sur « aide » comptée
    touches = [t for t in app_map.transitions() if t["action"].get("type") == "tap"]
    assert any(t["vers"] == aide for t in touches)                            # la sortie du périmètre est une connaissance : enregistrée
    assert not [t for t in touches if t["de"] == aide]                        # mais rien n'a été essayé depuis l'écran hors périmètre
    assert not (app_map.ecran(aide).get("essayes") or {}).get("web")
    comptes = next(e["id"] for e in app_map.ecrans() if e["id"] not in (accueil, aide))
    assert [t for t in touches if t["de"] == comptes]                         # l'écran découvert, lui, a été exploré


def test_exploration_respecte_les_invariants(session_web, site):
    s = session_web
    s.map_create_app("Site explo", ["web"], url=f"{site}/accueil.html")
    bilan = s.explore(max_ecrans=6, profondeur=3, duree_max_s=120)
    assert bilan["arret"] == "terminé"
    assert bilan["ignores_liste_rouge"] >= 1           # « Se déconnecter »
    assert bilan["transitions"] >= 2                   # comptes, aide
    s.open_url(f"{site}/accueil.html")
    from web_backend import WebBackend  # noqa: F401  (le backend est celui du MCP)
    stockage = s._webb()._run(lambda: s._webb().page.evaluate("Object.assign({}, localStorage)"))
    assert "saisie" not in stockage, "l'exploration a saisi du texte"
    assert "case" not in stockage, "l'exploration a coché une case"
    assert "deconnexion" not in stockage, "l'exploration a déclenché une action de la liste rouge"
    urls = [e for e in s.list_screens()]
    import app_map
    contextes = [p.get("contexte", "") for e in app_map.ecrans() for p in e["plateformes"].values()]
    assert not any("localhost:9" in c for c in contextes), "un lien externe a été cartographié"
    assert len(urls) >= 3


def test_texte_en_double_locator_borne_et_unique(session_web, site):
    """Même lien « Connexion » en en-tête et en pied de page : le premier locator désigne un seul élément."""
    session_web.open_url(f"{site}/doublon.html")
    liens = [e for e in session_web.get_screen_elements()["elements"] if e.get("libelle") == "Connexion"]
    assert len(liens) == 2
    premiers = sorted(e["locators"][0] for e in liens)
    assert premiers == ['css=footer a[href="/fr/login"]', 'css=nav a[href="/fr/login"]']  # zone la plus proche
    for loc in premiers:
        assert session_web.check_locator(loc)["nb_trouves"] == 1
    aide = next(e for e in session_web.get_screen_elements()["elements"] if e.get("libelle") == "Aide")
    assert 'text="Aide"' in aide["locators"]  # texte unique : inchangé


def test_gestes_de_l_automaticien_dans_le_navigateur_releves_par_la_session(session_web, site):
    """L'automaticien navigue lui-même dans la fenêtre du navigateur (pas par le miroir) : ses clics et ses saisies
    remontent dans la session — action au fil de la session, écran observé, transition, saisie devenue donnée. Un geste
    piloté par l'atelier n'est pas compté deux fois ; aucune saisie n'est écartée (données de test), et la valeur d'un
    mot de passe ne figure ni dans la session ni au fil des actions."""
    from atelier.discovery import carte, ecoute_web, session, sessions_discovery
    from atelier.domain import projet as projet_

    carte.creer_app("Démo écoute", ["web"], web={"url": site})
    s = sessions_discovery.creer({"plateforme": "web", "device": "navigateur", "pilote": "moi"})
    sessions_discovery.demarrer(s["id"])
    w = session.webb()
    ecoute_web._etat.update(dernier="", url="")
    assert ecoute_web.un_tour()["ecran"]                                                   # premier relevé : l'écran de départ est connu
    depart = ecoute_web._etat["dernier"]

    def geste(fn):  # un vrai geste d'utilisateur : souris et clavier, sans passer par les actions pilotées de l'atelier
        w._run(fn)

    # 1. une saisie dans un champ ordinaire, puis une saisie dans un champ de mot de passe
    geste(lambda: (w.page.locator("#montant").click(), w.page.keyboard.type("125"), w.page.keyboard.press("Tab")))
    geste(lambda: w.page.evaluate("""() => { const i = document.createElement('input'); i.type = 'password'; i.id = 'motDePasse'; i.setAttribute('aria-label', 'Mot de passe'); document.body.appendChild(i); }"""))
    geste(lambda: (w.page.locator("#motDePasse").click(), w.page.keyboard.type("TopSecret-9"), w.page.keyboard.press("Tab")))
    b = ecoute_web.un_tour()
    assert b["saisies"] == 2 and b["transition"] is None
    saisies = sessions_discovery._lire(s["id"])["saisies"]
    assert [x["source"] for x in saisies] == ["navigateur", "navigateur"] and saisies[1]["variable"]   # les deux sont gardées
    assert "TopSecret-9" not in (Path(sessions_discovery._d()) / f"{s['id']}.json").read_text("utf-8")      # jamais écrit
    assert "TopSecret-9" not in "".join(f.read_text("utf-8", errors="replace") for f in (Path(projet_.PROJECT_DIR) / "discovery").rglob("*") if f.is_file())
    # 2. un clic qui change de page : action au fil de la session et transition dans la carte
    geste(lambda: w.page.locator("[data-testid=lien-comptes]").click())
    geste(lambda: w.page.wait_for_load_state("domcontentloaded"))
    b = ecoute_web.un_tour()
    assert b["actions"] == 1 and b["transition"] and b["transition"][0] == depart and b["transition"][1] != depart
    t = [x for x in carte.transitions() if x["de"] == depart and x["vers"] == b["transition"][1]]
    assert len(t) == 1 and t[0]["action"]["locator"] == "data-testid=lien-comptes"
    fil = [e for e in sessions_discovery.timeline(s["id"]) if e["type"] == "action"]
    assert any("data-testid=lien-comptes" in e["detail"] for e in fil) and any("type_text" in e["detail"] for e in fil)
    # 2 bis. Alt + clic : une vérification, sans naviguer
    session_web.open_url(f"{site}/accueil.html")
    ecoute_web.un_tour()
    ici = ecoute_web._etat["dernier"]
    geste(lambda: w.page.locator("#lienAide").click(modifiers=["Alt"]))
    b = ecoute_web.un_tour()
    assert b.get("verifications") == 1 and b["transition"] is None and ecoute_web._etat["dernier"] == ici      # la page n'a pas changé
    assert [x["locator"] for x in sessions_discovery._lire(s["id"]).get("assertions", [])] == ["id=lienAide"]
    # 3. un geste piloté par l'atelier (miroir, agent) n'est pas relevé une seconde fois
    session_web.open_url(f"{site}/accueil.html")
    ecoute_web.un_tour()
    avant = len([e for e in sessions_discovery.timeline(s["id"]) if e["type"] == "action"])
    session_web.tap("id=lienAide")
    assert w.ecoute() == []                                                                 # la page a oublié ce clic
    apres = len([e for e in sessions_discovery.timeline(s["id"]) if e["type"] == "action"])
    assert apres == avant + 1                                                               # une seule action : celle du pilote
    # 4. quand l'IA navigue, l'écoute se tait
    sessions_discovery.arreter(s["id"])
    assert ecoute_web.un_tour() == {}


def test_le_clic_explique_le_changement_d_ecran_meme_releve_un_tour_plus_tard(projet, monkeypatch):
    """Page lente : le clic est relevé à un tour, l'écran ne change qu'au suivant. La transition porte quand même ce clic
    (« je touche Add to Bag »), jamais une « navigation » anonyme ; un changement d'écran sans aucun clic connu reste
    une navigation ; les transitions déjà enregistrées ainsi retrouvent leur clic d'après le fil des sessions."""
    from atelier.discovery import carte, ecoute_web, observation, sessions_discovery

    carte.creer_app("Boutique", ["web"], web={"url": "https://boutique.exemple"}, type_="web")
    courant = {"id": "e_produit"}
    monkeypatch.setattr(observation, "observer", lambda *a, **k: dict(courant))
    monkeypatch.setattr(observation, "attendre_stable", lambda *a, **k: [])
    ecoute_web._etat.update(dernier="e_produit", url="https://boutique.exemple/produit", clic=None, transition=None)
    clic = {"type": "tap", "locators": ['role=button[name="Add to Bag" i]'], "libelle": "Add to Bag"}
    b = ecoute_web.traiter([clic], "https://boutique.exemple/produit")
    assert b["actions"] == 1 and b["transition"] is None and ecoute_web._etat["clic"][0] == clic["locators"][0]     # clic gardé en attente
    courant["id"] = "e_panier"
    b = ecoute_web.traiter([], "https://boutique.exemple/panier")                                                # le tour suivant : la page a changé
    assert b["transition"] == ["e_produit", "e_panier"] and ecoute_web._etat["clic"] is None
    t = carte.transitions()[0]
    assert t["action"]["type"] == "tap" and t["action"]["locator"] == clic["locators"][0]
    # page de passage : le clic mène à un écran vu en cours de chargement, puis l'écran définitif arrive sans clic
    courant["id"] = "e_chargement"
    autre = {"type": "tap", "locators": ['role=button[name="Checkout" i]'], "libelle": "Checkout"}
    ecoute_web.traiter([autre], "https://boutique.exemple/commande")
    courant["id"] = "e_commande"
    b = ecoute_web.traiter([], "https://boutique.exemple/commande#etape")
    assert b["passage"] == "e_chargement" and b["transition"] == ["e_panier", "e_commande"]
    assert [(x["de"], x["vers"], x["action"]["type"]) for x in carte.transitions()] == [("e_produit", "e_panier", "tap"), ("e_panier", "e_commande", "tap")]
    carte.maj_transition(carte.transitions()[1]["id"], supprimer=True)
    ecoute_web._etat.update(dernier="e_panier", transition=None)
    courant["id"] = "e_accueil"
    ecoute_web.traiter([], "https://boutique.exemple/")                                                          # adresse tapée : aucun clic connu
    assert [x["action"]["type"] for x in carte.transitions()] == ["tap", "navigation"]
    # réparation : le fil d'une session dit quel clic a précédé une transition restée « navigation »
    d = sessions_discovery._d()
    d.mkdir(parents=True, exist_ok=True)
    (d / "DS-20260101-000000.jsonl").write_text(
        '{"type": "action", "detail": "tap {\\"locator\\": \\"id=logo\\"}"}\n{"type": "transition", "de": "e_panier", "vers": "e_accueil"}\n', "utf-8")
    r = ecoute_web.reparer_transitions()
    assert [x["locator"] for x in r["reparees"]] == ["id=logo"] and r["restent"] == 0
    assert [x["action"]["type"] for x in carte.transitions()] == ["tap", "tap"]


def test_page_qui_change_apres_le_clic_garde_la_transition(session_web, site):
    """Paiement chargé dans la même page 3 s après le clic (site marchand) : relu juste après le clic, l'écran est encore
    le panier ; la lecture suivante trouve le paiement et la transition porte bien le clic sur « Continuer »."""
    import time

    s = session_web
    s.map_create_app("Boutique démo", ["web"], url=f"{site}/panier_spa.html")
    s.open_url(f"{site}/panier_spa.html")
    panier = s.where_am_i()
    s.tap("id=continuer")
    time.sleep(3.5)
    paiement = s.where_am_i()
    assert paiement["id"] != panier["id"]
    sorties = s.screen_info(panier["id"])["sorties"]
    assert [x["vers"] for x in sorties] == [paiement["id"]]
