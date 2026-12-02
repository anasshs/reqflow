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


def test_observations_de_la_discovery_arrivent_au_mbt(us, monkeypatch):
    """Ce que la Discovery a observé sur les écrans traversés par le parcours (messages, constats de l'agent à valider)
    et son compte rendu sont transmis à l'analyse MBT, même si le profil ne déclare aucun écran attendu et quel que
    soit le titre de la demande de Discovery."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.integrations import boite_cursor
    from atelier.intelligence import qaflow

    p = pu.enregistrer("", {"nom": "Tunnel", "plateforme": "web", "objectif": "Commander"})
    monkeypatch.setattr(pu, "_lire", lambda pid, _l=pu._lire: {**_l(pid), "ecrans": ["e_form"]})
    monkeypatch.setattr(carte, "ecrans", lambda *a, **k: [{"id": "e_form", "nom": "Formulaire commande"}])
    assert len(qaflow._ecrans_observes_du_parcours(p["id"])) == 1                 # l'écran traversé, lu dans la carte
    regles = [{"id": "regle:obs_1", "texte": "Zip Code is required.", "module": "", "ecran": "Formulaire commande", "type": "message",
               "statut": "observé", "origine": "graphe", "detail": "", "source": "Discovery", "verifications": []},
              {"id": "regle:x", "texte": "Code postal obligatoire", "module": "", "ecran": "Formulaire commande", "type": "règle",
               "statut": "supposé", "origine": "graphe", "detail": "Observé : champ vide → « Zip Code is required. »", "source": "agent", "verifications": []}]
    monkeypatch.setattr(qaflow, "regles_connaissance", lambda *a, **k: {"regles": regles})
    monkeypatch.setattr(boite_cursor, "_lire", lambda: [{"id": "DC-1", "statut": "terminée", "titre": "Discovery libre", "resultat": "12 messages relevés",
                                                        "attendus": ["discovery_demarrer"], "ecran": f"/qaflow#parcours/{p['id']}", "texte": ""}])
    o = "\n".join(qaflow.observations_du_parcours(p["id"]))
    assert "message observé sur « Formulaire commande » : « Zip Code is required. »" in o
    assert "constat de la Discovery" in o and "à valider par la QA" in o and "12 messages relevés" in o


def test_titre_metier_et_documentation_d_un_cas_mbt():
    """Titre d'un cas : le refus nommé en premier (trois refus = trois titres distincts dès le début), ou l'aboutissement
    du parcours ; documentation : ce que le test vérifie, son départ, son déroulé, le résultat attendu."""
    from atelier.intelligence import mbt

    m = {"nom": "Parcours Inscription d'un client", "actions": {}, "conditions": {},
         "etats": {"A": {"nom": "Accueil du site", "type": "ecran"}, "F": {"nom": "Formulaire d'inscription", "type": "ecran"},
                   "E1": {"nom": "Inscription refusée : identifiant déjà utilisé", "type": "erreur"},
                   "E2": {"nom": "Inscription refusée : champ obligatoire manquant", "type": "erreur"},
                   "OK": {"nom": "Client inscrit et connecté", "type": "metier"}},
         "transitions": {"t1": {"de": "A", "vers": "F", "evenement": "clic sur Register"},
                         "t2": {"de": "F", "vers": "E1", "evenement": "envoi du formulaire"},
                         "t3": {"de": "E1", "vers": "OK", "evenement": "nouvel identifiant puis envoi", "postconditions": "le message de bienvenue s'affiche"},
                         "t4": {"de": "F", "vers": "E2", "evenement": "envoi du formulaire"},
                         "t5": {"de": "F", "vers": "OK", "evenement": "envoi du formulaire"}}}
    t = mbt.titre_metier
    assert t(m, ["A", "F", "E1"], ["t1", "t2"], []) == "Identifiant déjà utilisé : inscription refusée"
    assert t(m, ["A", "F", "E2"], ["t1", "t4"], []) == "Champ obligatoire manquant : inscription refusée"
    assert t(m, ["A", "F", "E1", "OK"], ["t1", "t2", "t3"], []) == "Identifiant déjà utilisé : inscription refusée, puis acceptée après correction"
    assert t(m, ["A", "F", "OK"], ["t1", "t5"], []) == "Inscription d'un client : client inscrit et connecté"
    # deux refus de suite : les deux motifs, dans l'ordre ; le même refus deux fois : dit « de nouveau »
    m["transitions"].update({"t6": {"de": "E1", "vers": "E2", "evenement": "nouvel envoi"}, "t7": {"de": "E2", "vers": "E2", "evenement": "nouvel envoi"}})
    assert t(m, ["A", "F", "E1", "E2"], ["t1", "t2", "t6"], []) == "Identifiant déjà utilisé, puis champ obligatoire manquant : inscription refusée à chaque envoi"
    assert t(m, ["A", "F", "E2", "E2"], ["t1", "t4", "t7"], []) == "Champ obligatoire manquant : inscription refusée, puis de nouveau au nouvel envoi"
    doc = mbt.documentation_cas(m, ["A", "F", "E1", "OK"], ["t1", "t2", "t3"], [])
    assert doc[0].startswith("Vérifie le refus « Inscription refusée : identifiant déjà utilisé », puis que la correction")
    assert doc[1] == "Départ : Accueil du site." and doc[-1] == "Résultat attendu : le message de bienvenue s'affiche."
    assert "Déroulé :" in doc[2] and "→" in doc[2]


def test_scenarios_perimes_apres_changement_du_point_de_depart(monkeypatch):
    """Un scénario créé depuis un chemin qui ne part pas de l'état initial actuel du modèle est signalé (jamais supprimé)."""
    from atelier.generation import bdd, mbt_bdd

    m = {"id": "M1", "etats": {"A": {"nom": "Accueil du site", "type": "ecran", "initial": True}, "Z": {"nom": "Client connecté", "type": "metier"}}}
    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "ancien", "titre": "Ancien", "statut": "validé"}, {"cle": "bon", "titre": "Bon", "statut": "validé"},
                                                {"cle": "autre", "titre": "Autre modèle", "statut": "validé"}])
    traces = {"ancien": {"mbt": {"model_id": "M1", "state_ids": ["Z", "A"]}}, "bon": {"mbt": {"model_id": "M1", "state_ids": ["A", "Z"]}},
              "autre": {"mbt": {"model_id": "M2", "state_ids": ["Z"]}}}
    monkeypatch.setattr(bdd, "charger", lambda cle: traces.get(cle))
    assert [x["cle"] for x in mbt_bdd.scenarios_perimes(m)] == ["ancien"]
    m["etats"]["A"]["initial"] = False
    assert mbt_bdd.scenarios_perimes(m) == []                                     # sans état initial : rien n'est dit


def test_libelle_anglais_en_er_n_est_pas_conjugue():
    """« Register » est un libellé de bouton, pas un verbe : jamais « je registe » ; un vrai verbe reste conjugué."""
    from atelier.intelligence import mbt

    assert mbt._je("register") == "register" and mbt._je("order") == "order"
    assert mbt._je("valider le virement") == "je valide le virement"
    assert mbt._je("saisir la référence puis valider") == "je saisis la référence puis je valide"
