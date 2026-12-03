"""Discovery piloté par un agent (MCP) : actions classées pendant une session, propositions à valider, provenance
et apprentissages visibles dans le Knowledge Graph."""
import pytest


def _el(cle, libelle, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id={cle}"]}


@pytest.fixture
def app(tmp_path, monkeypatch):
    from atelier.discovery import carte, observation, session
    from atelier.domain import projet

    monkeypatch.setattr(projet, "PROJECT_DIR", tmp_path)
    carte.creer_app("Banque Web", ["web"], web={"url": "https://recette.exemple.fr"}, type_="web")
    ecran = {"els": [_el("bouton_virement", "Nouveau virement"), _el("lien_aide", "Aide", "lien"), _el("champ_montant", "Montant", "champ")]}
    monkeypatch.setattr(session, "plateforme", lambda: "web")
    monkeypatch.setattr(session, "is_web", lambda: False)
    monkeypatch.setattr(session, "current_elements", lambda n=150: ecran["els"])
    monkeypatch.setattr(session, "etat", {**session.etat, "platform": "web"})
    monkeypatch.setattr(observation, "carte_active", lambda: True)
    monkeypatch.setattr(observation, "observer", lambda els=None, test_key=None: carte.observer(
        [e for e in (els if els is not None else ecran["els"]) if e.get("key")], "web", "https://recette.exemple.fr/"))
    return carte, ecran


def test_actions_mcp_classees_seulement_en_session(app):
    from atelier.discovery import apprentissage, sessions_discovery as ds

    faits = []
    with pytest.raises(PermissionError, match="hors session"):  # V2 : action sensible refusée aussi hors session
        apprentissage.action_mcp("tap", "id=bouton_virement", lambda: faits.append("v"))
    assert apprentissage.action_mcp("tap", "id=lien_aide", lambda: faits.append("v")) is None  # navigation hors session : permise
    s = ds.creer({"environnement": "recette"})
    ds.demarrer(s["id"])
    with pytest.raises(PermissionError, match="non autorisée"):
        apprentissage.action_mcp("tap", "id=bouton_virement", lambda: faits.append("v2"))
    apprentissage.action_mcp("type_text", "id=champ_montant", lambda: faits.append("saisie"))  # contrôlée : autorisée par défaut
    from atelier.discovery import classement

    classement.maj_regles(environnements={"recette": ["safe", "controlled", "sensitive"]})
    with pytest.raises(PermissionError, match="réservée à l'automaticien"):  # agent non autorisé sur cet environnement
        apprentissage.action_mcp("tap", "id=bouton_virement", lambda: faits.append("v3"))
    classement.maj_regles(environnements={"recette": ["safe"]})
    with pytest.raises(PermissionError, match="non autorisée"):
        apprentissage.action_mcp("type_text", "id=champ_montant", lambda: faits.append("saisie2"))
    apprentissage.action_mcp("tap", "id=lien_aide", lambda: faits.append("aide"))
    assert faits == ["v", "saisie", "aide"]
    assert sum(e["type"] == "refus" for e in ds.timeline(s["id"])) == 3


def test_ecran_courant_et_propositions_vers_le_graphe(app):
    from atelier.discovery import apprentissage, connaissance, sessions_discovery as ds
    from atelier.intelligence import patrimoine_xray

    carte, _ = app
    s = ds.creer({"environnement": "recette"})
    ds.demarrer(s["id"])
    v = apprentissage.ecran_courant()
    cl = {e["cle"]: (e["classe"], e["autorise"]) for e in v["elements"]}
    assert cl["bouton_virement"] == ("sensitive", False) and cl["lien_aide"] == ("safe", True)
    assert [x["cle"] for x in v["a_essayer"]] == ["lien_aide"] and v["session"]["id"] == s["id"]
    eid = v["ecran"]["id"]

    apprentissage.proposer("nom_ecran", "Accueil client", eid, module="Accueil")
    apprentissage.proposer("fonctionnalite", "Initier un virement", eid, description="bouton Nouveau virement")
    apprentissage.proposer("regle", "Montant obligatoire", eid, agent="claude")
    from atelier.adapters import facade
    from atelier.domain import agent_mcp

    jeton = agent_mcp.definir("claude-code 2.1")  # nom déclaré à la poignée de main MCP
    try:
        facade.discovery_proposer("regle", "Plafond affiché", eid)
    finally:
        agent_mcp.reinitialiser(jeton)
    patrimoine_xray.enregistrer({"projet": "DEMO", "tests": [], "exigences": [{"cle": "DEMO-7", "type": "user_story", "resume": "Accueil"}]}, "test")
    apprentissage.proposer("lien_exigence", "", eid, exigence="DEMO-7")
    with pytest.raises(KeyError):
        apprentissage.proposer("lien_exigence", "", eid, exigence="DEMO-404")
    props = apprentissage.propositions(s["id"])
    assert {p["type"] for p in props} == {"nom_ecran", "fonctionnalite", "regle", "contient", "impacte"}
    assert all("session " + s["id"] in (p["source"] or "") for p in props)
    assert "proposition" in [e["type"] for e in ds.timeline(s["id"])]

    g = connaissance.construire()
    f = g.noeuds["fonctionnalite:initier_un_virement"]
    assert f.statut == "à valider" and "Cursor (MCP) · session" in f.source
    assert g.noeuds["regle:montant_obligatoire"].source.startswith("Claude Desktop (MCP)")
    assert g.noeuds["regle:plafond_affiche"].source.startswith("Claude Code (MCP) · session")  # pas « Cursor »
    loc = next(n for n in g.noeuds.values() if n.type == "locator" and n.libelle == "bouton_virement")
    assert loc.proprietes["classe_action"] == "sensitive"
    assert g.noeuds[f"ecran:{eid}"].proprietes["noms_proposes"]

    # décisions humaines : nom appliqué, fonctionnalité validée, règle rejetée (jamais reproposée)
    nom = next(p for p in props if p["type"] == "nom_ecran")
    apprentissage.decider(nom["id"], True)
    assert carte.ecran(eid)["nom"] == "accueil_client" and carte.ecran(eid)["module"] == "Accueil"
    apprentissage.decider("fonctionnalite:initier_un_virement", True)
    apprentissage.decider("regle:montant_obligatoire", False)
    g = connaissance.construire()
    assert g.noeuds["fonctionnalite:initier_un_virement"].statut == "validé" and "regle:montant_obligatoire" not in g.noeuds
    with pytest.raises(PermissionError):
        from atelier.domain import declarations

        declarations.ajouter_noeud("regle:montant_obligatoire", "regle", "Montant obligatoire", auteur="ia")


def test_agent_autorise_par_environnement_et_liste_rouge_levee(app):
    from atelier.discovery import apprentissage, classement, sessions_discovery as ds

    carte, ecran = app
    ecran["els"] = ecran["els"] + [_el("bouton_valider", "Valider")]
    faits = []
    classement.maj_regles(environnements={"recette": ["safe", "controlled", "sensitive"], "preprod": ["safe"]},
                          agent_sensible={"recette": True}, liste_rouge_levee={"recette": [r"\bvalid"]})
    with pytest.raises(ValueError, match="liste rouge"):
        classement.maj_regles(liste_rouge_levee={"recette": ["inexistant"]})
    s = ds.creer({"environnement": "recette"})
    ds.demarrer(s["id"])
    apprentissage.action_mcp("tap", "id=bouton_virement", lambda: faits.append("virement"))  # sensible : agent autorisé en recette
    apprentissage.action_mcp("tap", "id=bouton_valider", lambda: faits.append("valider"))    # liste rouge levée en recette
    assert faits == ["virement", "valider"]
    assert any(e["type"] == "sensible_agent" for e in ds.timeline(s["id"]))
    # exploration autonome : liste rouge complète, quel que soit l'environnement
    assert not classement.autorise({"key": "bouton_valider", "libelle": "Valider", "type": "bouton"}, "exploration", "recette")["autorise"]
    ds.arreter(s["id"])
    s2 = ds.creer({"environnement": "preprod"})
    ds.demarrer(s2["id"])
    with pytest.raises(PermissionError):
        apprentissage.action_mcp("tap", "id=bouton_valider", lambda: faits.append("valider-preprod"))  # préprod : toujours interdit
    with pytest.raises(PermissionError):
        apprentissage.action_mcp("tap", "id=bouton_virement", lambda: faits.append("virement-preprod"))
    # décisions journalisées ; retrait de l'autorisation
    classement.maj_regles(agent_sensible={})
    j = classement.journal_autorisations()
    assert [x["quoi"] for x in j][:1] == ["agent autorisé sur les actions sensibles"] and j[0]["apres"] is False
    assert {x["quoi"] for x in j} == {"agent autorisé sur les actions sensibles", "liste rouge levée"}


def test_deconnexion_autorisee_par_le_parcours_ou_l_environnement(app):
    """Le bouton btnLogout n'est désigné que par le motif « logout » : autoriser « déconnexion » (cadrage du parcours, ou
    environnement, nom sans casse) vaut pour toute la famille ; l'exploration autonome garde la liste rouge complète."""
    from atelier.discovery import classement

    logout = {"key": "btnLogout", "libelle": "", "type": "bouton"}
    assert not classement.autorise(logout, "guidee", "recette")["autorise"]                        # liste rouge
    assert classement.autorise(logout, "guidee", "recette", autorisees=["d[ée]connex"])["autorise"]  # motif du cadrage
    assert classement.autorise(logout, "guidee", "recette", autorisees=["Déconnexion"])["autorise"]  # mot de la famille
    assert not classement.autorise(logout, "guidee", "recette", autorisees=["Confirmer"])["autorise"]
    assert not classement.autorise({"key": "btn_ok", "libelle": "Confirmer le virement"}, "guidee", "recette",
                                   autorisees=["d[ée]connex"])["autorise"]                           # rien d'autre n'est ouvert
    r = classement.autoriser_deconnexion("Recette")
    assert r["deconnexion_autorisee"] and classement.deconnexion_autorisee("recette")
    assert classement.autorise(logout, "guidee", "RECETTE")["autorise"]                             # environnement sans casse
    assert not classement.autorise(logout, "exploration", "recette")["autorise"]
    assert not classement.autorise({"key": "b", "libelle": "Valider", "type": "bouton"}, "guidee", "recette")["autorise"]
    assert classement.journal_autorisations()[0]["quoi"] == "liste rouge levée"
    assert not classement.autoriser_deconnexion("recette", False)["deconnexion_autorisee"]
    assert not classement.autorise(logout, "guidee", "recette")["autorise"]
    with pytest.raises(ValueError, match="Environnement"):
        classement.autoriser_deconnexion("")


def test_recette_sans_restriction_tout_est_permis_sauf_en_production(app):
    """« Sans restriction » sur une recette : payer, envoyer, ajouter, se déconnecter… permis à l'automaticien, à l'agent
    et à l'exploration, sans confirmation ; journalisé ; refusé pour un environnement de production ; réversible."""
    from atelier.discovery import classement

    payer = {"key": "btn_payer", "libelle": "Confirmer le paiement", "type": "bouton"}
    logout = {"key": "btnLogout", "libelle": "", "type": "bouton"}
    ajouter = {"key": "btn_ajout", "libelle": "Ajouter un bénéficiaire", "type": "bouton"}
    assert not classement.autorise(payer, "guidee", "recette", agent=True)["autorise"]
    assert classement.autoriser_sans_restriction("Recette")["sans_restriction"]
    for el in (payer, logout, ajouter):
        for ctx in ("guidee", "exploration", "suggestion"):
            v = classement.autorise(el, ctx, "RECETTE", agent=True)
            assert v["autorise"] and v.get("sans_restriction") and not v.get("confirmation"), (el, ctx)
    assert classement.deconnexion_autorisee("recette") and classement.exploration_libre("recette")
    assert not classement.autorise(payer, "guidee", "preprod", agent=True)["autorise"]  # les autres environnements gardent leurs règles
    assert classement.journal_autorisations()[0]["quoi"] == "sans restriction (toutes les actions permises)"
    for prod in ("prod", "Production", "PRD"):
        with pytest.raises(ValueError, match="production"):
            classement.autoriser_sans_restriction(prod)
    assert not classement.autoriser_sans_restriction("recette", False)["sans_restriction"]
    assert not classement.autorise(payer, "guidee", "recette", agent=True)["autorise"]


def test_environnement_sans_aucune_classe_ne_retombe_pas_sur_la_politique_par_defaut(app):
    """Une liste vide pour un environnement veut dire « rien n'est permis » (ex. production) ; seul un environnement non
    réglé reçoit la politique par défaut."""
    from atelier.discovery import classement

    saisie = {"key": "champ_montant", "libelle": "Montant", "type": "champ"}
    assert classement.autorise(saisie, "guidee", "inconnu")["autorise"]                      # défaut : controlled permis
    classement.maj_regles(environnements={"production": []})
    assert not classement.autorise(saisie, "guidee", "production")["autorise"]


def test_ecran_courant_dit_a_l_agent_ce_que_son_action_ferait(app):
    """La lecture de l'écran donne à l'agent la classe et l'autorisation de l'environnement de la session, pour
    l'agent : en recette (agent autorisé, liste rouge levée), « Paiements et transferts » est permis, comme le tap."""
    from atelier.discovery import apprentissage, classement, sessions_discovery as ds

    _, ecran = app
    ecran["els"] = [_el("menu_paiements", "Paiements et transferts"), _el("bouton_virement", "Nouveau virement")]
    classement.maj_regles(environnements={"recette": ["safe", "controlled", "sensitive"]}, agent_sensible={"recette": True},
                          liste_rouge_levee={"recette": [r"\bpaie", r"transf[ée]r"]})
    s = ds.creer({"environnement": "recette"})
    ds.demarrer(s["id"])
    cl = {e["cle"]: (e["classe"], e["autorise"]) for e in apprentissage.ecran_courant()["elements"]}
    assert cl["menu_paiements"][0] != "forbidden" and cl["menu_paiements"][1] is True
    assert cl["bouton_virement"] == ("sensitive", True)
    faits = []
    apprentissage.action_mcp("tap", "id=menu_paiements", lambda: faits.append("paiements"))
    assert faits == ["paiements"]                                           # même verdict que la lecture


def test_un_tap_lit_l_ecran_une_fois_avant_et_une_fois_apres(app, monkeypatch):
    """Lectures partagées : la classification de l'action et la carte lisent l'écran une seule fois avant le geste et une
    fois après (écran stabilisé : deux relevés identiques) ; discovery_ecran_courant juste après réutilise ce relevé."""
    from atelier.discovery import apprentissage, observation, session, sessions_discovery as ds

    carte, ecran = app
    lectures = []

    def lire(n=150):
        lectures.append(1)
        return ecran["els"]

    monkeypatch.setattr(session, "current_elements", lire)
    monkeypatch.setattr(observation.time, "sleep", lambda s: None)
    s = ds.creer({"environnement": "recette"})
    ds.demarrer(s["id"])
    suivant = [_el("champ_iban", "IBAN", "champ"), _el("bouton_valider", "Valider")]

    def geste():
        ecran["els"] = suivant

    lectures.clear()
    apprentissage.action_mcp("tap", "id=lien_aide",
                             lambda: observation.avec_carte({"type": "tap", "locator": "id=lien_aide"}, geste))
    assert len(lectures) == 3  # 1 avant, 2 après (stabilité) — au lieu de 5 à 6 avant le partage
    assert len(carte.transitions()) == 1
    lectures.clear()
    v = apprentissage.ecran_courant()
    assert lectures == [] and {e["cle"] for e in v["elements"]} == {"champ_iban", "bouton_valider"}
    observation.oublier_dernier_ecran()
    apprentissage.ecran_courant()
    assert len(lectures) == 1
