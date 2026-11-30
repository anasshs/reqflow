"""Rattachement d'une US au module de l'application, sans saisie : deviné par les mots, par un composant Jira, appris par
l'epic ; confirmé d'un clic par la QA ; la connaissance du module part avec l'US vers l'agent."""
import pytest

from test_testabilite_us import FauxJira


@pytest.fixture
def us(projet, monkeypatch):
    from atelier.discovery import carte, profil
    from atelier.intelligence import testabilite_us

    monkeypatch.setenv("IA_FOURNISSEUR", "aucun")
    carte.creer_app("Boutique", ["web"], web={"url": "https://boutique.exemple"}, type_="web")
    profil.enregistrer({
        "ecrans": [{"nom": "Panier", "url": "/cart", "titre": "Shopping cart", "module": "Panier"},
                   {"nom": "Paiement carte", "url": "/checkout/payment", "titre": "Paiement", "module": "Panier"},
                   {"nom": "Inscription", "url": "/register", "titre": "Créer un compte", "module": "Compte client"}],
        "regles": [{"texte": "Le passage au paiement exige au moins un produit dans le panier.", "module": "Panier"},
                   {"texte": "L'identifiant d'inscription doit être unique.", "module": "Compte client"}]})
    testabilite_us.enregistrer_espace({"projet_jira": "sq1", "nom": "Squad", "statuts": ["Ready"], "projet_xray": "TAM", "portee": "statuts"})
    j = FauxJira()
    j.us = [
        {"key": "SQ1-20", "fields": {"summary": "Payer le panier par carte", "status": {"name": "Ready"}, "issuetype": {"name": "Story"},
                                     "updated": "2026-11-29T10:00:00.000+0000", "description": None,
                                     "parent": {"key": "SQ1-1", "fields": {"summary": "Tunnel d'achat", "issuetype": {"name": "Epic"}}}}},
        {"key": "SQ1-21", "fields": {"summary": "Afficher le récapitulatif avant validation", "status": {"name": "Ready"},
                                     "issuetype": {"name": "Story"}, "updated": "2026-11-29T10:00:00.000+0000", "description": None,
                                     "parent": {"key": "SQ1-1", "fields": {"summary": "Tunnel d'achat", "issuetype": {"name": "Epic"}}}}},
        {"key": "SQ1-22", "fields": {"summary": "Nouveau formulaire", "status": {"name": "Ready"}, "issuetype": {"name": "Story"},
                                     "updated": "2026-11-29T10:00:00.000+0000", "description": None,
                                     "components": [{"name": "Compte client"}]}},
    ]
    testabilite_us.detecter(jira=j)
    return testabilite_us


def test_module_devine_puis_appris_par_l_epic(us):
    d = us.detail("SQ1-20")
    assert d["epic"] == {"cle": "SQ1-1", "resume": "Tunnel d'achat", "type": "Epic"}
    r = d["sujet"]["rattachement"]
    assert (r["module"], r["source"]) == ("Panier", "deviné")                     # « panier », « payer » / « paiement »
    assert d["sujet"]["connaissance"]["ecrans"][0]["nom"] == "Panier"
    assert any("au moins un produit" in x for x in d["sujet"]["connaissance"]["regles"])
    # l'autre US de l'epic ne dit rien du panier : aucun module
    assert us.detail("SQ1-21")["sujet"]["rattachement"]["source"] == "aucun"
    # une confirmation vaut pour tout l'epic
    us.confirmer_module("SQ1-20", "Panier")
    assert us.detail("SQ1-20")["sujet"]["rattachement"]["source"] == "confirmé"
    r21 = us.detail("SQ1-21")["sujet"]["rattachement"]
    assert (r21["module"], r21["source"]) == ("Panier", "epic")


def test_composant_jira_et_agent(us):
    r = us.detail("SQ1-22")["sujet"]["rattachement"]
    assert (r["module"], r["raison"]) == ("Compte client", "composant ou étiquette Jira")
    a = {x["cle"]: x for x in us.a_traiter()}
    assert a["SQ1-22"]["rattachement"]["module"] == "Compte client"
    assert any("unique" in x for x in a["SQ1-22"]["connaissance"]["regles"])
    assert "à confirmer" in a["SQ1-22"]["connaissance"]["provenance"]


def test_correction_et_aucun_module(us):
    us.confirmer_module("SQ1-20", "Compte client")                                # corrigé par la QA
    assert us.detail("SQ1-20")["sujet"]["rattachement"]["module"] == "Compte client"
    us.confirmer_module("SQ1-20", "")                                             # hors des modules connus
    s = us.detail("SQ1-20")["sujet"]
    assert s["rattachement"]["source"] == "confirmé" and s["rattachement"]["module"] == "" and "connaissance" not in s


def test_parcours_devine_confirme_et_connaissance_pour_l_agent(us):
    from atelier.discovery import parcours_utilisateur as pu

    achat = pu.enregistrer("", {"nom": "Achat par carte", "plateforme": "web", "objectif": "Remplir le panier puis payer par carte",
                                "resultat_attendu": "La commande est confirmée"})
    compte = pu.enregistrer("", {"nom": "Inscription d'un client", "plateforme": "web", "objectif": "Créer un compte client"})
    s = us.detail("SQ1-20")["sujet"]
    assert (s["parcours"]["parcours"], s["parcours"]["source"]) == (achat["id"], "deviné")   # « panier », « payer », « carte »
    k = s["connaissance_parcours"]
    assert k["cadrage"]["resultat_attendu"] == "La commande est confirmée" and "scenarios_existants" in k
    # l'agent reçoit le parcours avec l'US
    a = {x["cle"]: x for x in us.a_traiter()}
    assert a["SQ1-20"]["parcours"]["parcours"] == achat["id"] and a["SQ1-20"]["connaissance_parcours"]["parcours"] == achat["id"]
    # confirmé pour une US : appris par l'epic pour l'autre ; corrigé ; refusé s'il n'existe pas
    us.confirmer_parcours("SQ1-20", achat["id"])
    r21 = us.detail("SQ1-21")["sujet"]["parcours"]
    assert (r21["parcours"], r21["source"]) == (achat["id"], "epic")
    us.confirmer_parcours("SQ1-22", compte["id"])
    assert us.detail("SQ1-22")["sujet"]["parcours"]["source"] == "confirmé"
    with pytest.raises(KeyError):
        us.confirmer_parcours("SQ1-22", "PU-inconnu")


def test_epic_liee_au_parcours_fait_heriter_toutes_ses_us(us):
    """Côté connaissance, une fois : l'epic est une exigence du parcours ; toutes les US de l'epic prennent ce parcours,
    sans confirmation US par US. L'epic, lue avec les US, est acceptée sans synchronisation Xray."""
    from atelier.discovery import parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Tunnel de commande", "plateforme": "web", "objectif": "Commander"})
    pu.enregistrer(p["id"], {"exigences": ["SQ1-1"]})                              # epic lue avec SQ1-20 et SQ1-21
    for cle in ("SQ1-20", "SQ1-21"):
        r = us.detail(cle)["sujet"]["parcours"]
        assert (r["parcours"], r["source"]) == (p["id"], "lié") and "SQ1-1" in r["raison"]
    assert us.detail("SQ1-22")["sujet"]["parcours"]["source"] != "lié"            # pas de cette epic
    # depuis la fiche de l'US : lier son epic à un autre parcours
    q = pu.enregistrer("", {"nom": "Paiement express", "plateforme": "web", "objectif": "Payer"})
    us.lier_epic_parcours("SQ1-20", q["id"])
    assert "SQ1-1" in pu._lire(q["id"])["exigences"]
    with pytest.raises(ValueError):
        us.lier_epic_parcours("SQ1-22", q["id"])                                    # pas d'epic lue


def test_epic_liee_montre_ses_us_filles_connues(us):
    """Lier une epic n'ajoute pas ses US à la liste du parcours : elles héritent du parcours, et la page les nomme."""
    from atelier.discovery import parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Tunnel", "plateforme": "web", "objectif": "Commander"})
    pu.enregistrer(p["id"], {"exigences": ["SQ1-1", "SQ1-22"]})                   # une epic et une US seule, d'un coup
    ex = {x["cle"]: x for x in pu._exigences(pu._lire(p["id"]))}
    assert pu._lire(p["id"])["exigences"] == ["SQ1-1", "SQ1-22"]                  # la liste garde ce qui est déclaré
    assert [f["cle"] for f in ex["SQ1-1"]["us_filles"]] == ["SQ1-20", "SQ1-21"] and "us_filles" not in ex["SQ1-22"]


def test_graphe_epic_us_parcours(us):
    """Dans le Knowledge Graph : epic → US (contient), epic → parcours (cadrage), sans lien direct exigence → écran."""
    from atelier.discovery import connaissance, parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Tunnel", "plateforme": "web", "objectif": "Commander"})
    pu.enregistrer(p["id"], {"exigences": ["SQ1-1"]})
    connaissance.vider_cache()
    g = connaissance.construire()
    assert g.noeuds["epic:SQ1-1"].type == "epic" and "user_story:SQ1-20" in g.noeuds
    rel = {(r.de, r.type, r.vers) for r in g.relations.values()} if isinstance(g.relations, dict) else {(r.de, r.type, r.vers) for r in g.relations}
    assert ("epic:SQ1-1", "contient", "user_story:SQ1-20") in rel
    assert ("epic:SQ1-1", "associe_a", pu._lire(p["id"])["noeud"]) in rel
    assert not any(de.startswith(("epic:", "user_story:")) and vers.startswith("ecran:") for de, _, vers in rel)


def test_vue_epic_d_un_coup_d_oeil(us):
    """Vue du graphe centrée sur une epic (deux pas, types limités) : l'epic, ses US, le parcours lié."""
    from atelier.discovery import connaissance, espaces, parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Tunnel", "plateforme": "web", "objectif": "Commander"})
    pu.enregistrer(p["id"], {"exigences": ["SQ1-1"]})
    connaissance.vider_cache()
    v = espaces.vue_connaissance(["epic", "user_story", "bug", "parcours", "ecran"], centre="epic:SQ1-1", profondeur=2)
    ids = {n["id"] for n in v["noeuds"]}
    assert {"epic:SQ1-1", "user_story:SQ1-20", "user_story:SQ1-21", pu._lire(p["id"])["noeud"]} <= ids
    assert "user_story:SQ1-22" not in ids and all("libelle" in n for n in v["noeuds"])
    assert any(n["type"] == "epic" for n in espaces.vue_connaissance(["epic"], patrimoine="tout")["noeuds"])


def test_us_importees_d_un_fichier_sans_jira(projet, monkeypatch):
    """Projet sans Jira : des US (et leur epic) viennent d'un fichier JSON ; marquées fictives, rien ne part vers Jira
    ni Xray, la détection Jira ignore leur squad, et elles suivent le même rattachement que les autres."""
    from conftest import FIXTURES

    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.intelligence import testabilite_us as t

    monkeypatch.setenv("IA_FOURNISSEUR", "aucun")
    carte.creer_app("Banque démo", ["web"], web={"url": "https://banque.exemple"}, type_="web")
    contenu = (FIXTURES / "us" / "us_fictives_demo.json").read_text("utf-8")
    r = t.importer_us(contenu)
    assert (r["squad"], r["importees"], r["nouvelles"]) == ("PARA", 6, 6)
    assert t.importer_us(contenu)["nouvelles"] == 0                                # réimport : mise à jour, pas de doublon
    u = t.detail("PARA-11")
    assert u["fictive"] and u["epic"]["cle"] == "PARA-1" and "already exists" in u["criteres_jira"]
    for action in (lambda: t.envoyer_questions("PARA-11"), lambda: t.publier_cas("PARA-11"), lambda: t.relire("PARA-11")):
        with pytest.raises(ValueError, match="hors Jira"):
            action()
    with pytest.raises(ValueError):
        t.importer_us('{"squad": {"cle": "PARA"}, "us": [{"cle": "AUTRE-1", "resume": "x"}]}')
    # l'epic du fichier se lie à un parcours : ses US en héritent, pas l'US hors epic
    p = pu.enregistrer("", {"nom": "Inscription d'un client", "plateforme": "web", "objectif": "Créer un compte"})
    pu.enregistrer(p["id"], {"exigences": ["PARA-1"]})
    assert t.detail("PARA-12")["sujet"]["parcours"]["source"] == "lié"
    assert t.detail("PARA-20")["sujet"]["parcours"]["source"] != "lié"
