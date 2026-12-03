"""Parcours utilisateur (initiation de Discovery) : cadrage enregistré avant l'exploration, déroulé par une session,
écrans proposés puis validés. Le lien écran ↔ exigence n'est jamais créé par le cadrage. Application fictive."""
from pathlib import Path

import pytest


def _el(cle, libelle, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id={cle}"]}


EXIGENCES = [{"cle": "DEMO-1", "type": "epic", "resume": "Virements"},
             {"cle": "DEMO-2", "type": "user_story", "resume": "Saisir un virement", "description": "En tant que client…",
              "criteres": ["Le montant est obligatoire", "Le plafond est contrôlé"]},
             {"cle": "DEMO-4", "type": "user_story", "resume": "Consulter les comptes"}]


@pytest.fixture
def banque(projet):
    """Trois écrans déjà vus (accueil, saisie, récapitulatif), trois exigences dans la copie locale, un profil de données."""
    from atelier.discovery import carte, connaissance, donnees
    from atelier.intelligence import patrimoine_xray

    donnees._MEMOIRE.clear()
    donnees._CHOIX.clear()
    carte.creer_app("Banque Web", ["web"], web={"url": "https://recette.exemple.fr"}, type_="web")
    ids = {}
    for nom, cle, libelle in (("accueil", "lien_virements", "Virements"), ("virement_saisie", "bouton_valider", "Valider le virement"),
                              ("virement_recap", "bouton_confirmer", "Confirmer")):
        e = carte.observer([_el(cle, libelle)], "web", f"https://recette.exemple.fr/{nom}")
        carte.renommer(e["id"], nom, "Virements")
        ids[nom] = e["id"]
    patrimoine_xray.enregistrer({"projet": "DEMO", "exigences": EXIGENCES, "tests": []}, "test")
    donnees.enregistrer_variable("MONTANT", {"nom": "Montant du virement", "type": "nombre"})
    donnees.enregistrer_variable("BENEFICIAIRE", {"nom": "Bénéficiaire"})
    donnees.definir_valeur("MONTANT", 25)
    donnees.enregistrer_profil("CLIENT_STANDARD", ["MONTANT", "BENEFICIAIRE"], "Client courant", "profil")
    connaissance.vider_cache()
    return ids


def _graphe():
    from atelier.discovery import connaissance

    connaissance.vider_cache()
    return connaissance.construire()


def _derouler(pid, ecrans):
    """Une session rattachée au parcours, qui traverse les écrans dans l'ordre donné (événements de la carte)."""
    from atelier.discovery import carte, sessions_discovery
    from atelier.domain import evenements

    s = sessions_discovery.creer({"plateforme": "web", "parcours": pid, "device": "navigateur"})
    sessions_discovery.demarrer(s["id"])
    for eid in ecrans:
        evenements.publier({"type": "carte_change", "ecran": {"id": eid, "nom": carte.ecran(eid).get("nom")}})
    return sessions_discovery.arreter(s["id"])


def test_cadrage_controle_et_enregistre(banque):
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.domain import ontologie

    with pytest.raises(ValueError, match="nom du parcours"):
        pu.enregistrer("", {"objectif": "sans nom"})
    with pytest.raises(ValueError, match="copie locale Jira"):
        pu.enregistrer("", {"nom": "Virement", "exigences": ["DEMO-999"]})
    with pytest.raises(ValueError, match="Profil de données inconnu"):
        pu.enregistrer("", {"nom": "Virement", "profil_donnees": "INCONNU"})
    with pytest.raises(ValueError, match="non déclarée"):
        pu.enregistrer("", {"nom": "Virement", "plateforme": "android"})
    assert pu.lister() == []                                                 # un refus n'enregistre rien

    p = pu.enregistrer("", {"nom": "Faire un virement interne", "objectif": "Virer entre deux comptes", "exigences": ["demo-2"]})
    # seule plateforme de l'application (web) : choisie d'office, le parcours est prêt à dérouler
    assert p["id"] == "PU-faire_un_virement_interne" and p["statut"] == "Prêt" and p["noeud"] == "parcours:faire_un_virement_interne"
    assert p["plateforme"] == "web" and p["controles"]["pret"] is True and not p["controles"]["bloquants"]
    assert [x["cle"] for x in p["exigences"]] == ["DEMO-2"] and p["exigences"][0]["criteres"] == ["Le montant est obligatoire", "Le plafond est contrôlé"]
    with pytest.raises(ValueError, match="existe déjà"):
        pu.enregistrer("", {"nom": "faire un virement INTERNE"})

    p = pu.enregistrer(p["id"], {"profil_donnees": "CLIENT_STANDARD", "plateforme": "web", "environnement": "recette", "pilote": "cursor",
                                 "resultat_attendu": "Le virement est confirmé"})
    assert p["statut"] == "Prêt" and p["controles"]["pret"] and p["nom"] == "Faire un virement interne"      # les autres champs restent
    assert [x["cle"] for x in p["donnees"]["pretes"]] == ["MONTANT"] and p["donnees"]["bloquees"][0]["cle"] == "BENEFICIAIRE"
    assert "valeur" not in p["donnees"]["pretes"][0]                          # aucune valeur de donnée dans le cadrage
    assert any("BENEFICIAIRE" in a for a in p["controles"]["avertissements"])
    assert [h["action"] for h in reversed(p["historique"])][:2] == ["création", "modification"]
    assert {h.get("champ") for h in p["historique"]} >= {"profil de données", "qui navigue"}  # plateforme : posée dès la création

    # Knowledge Graph : parcours déclaré (validé) et lien exigence → parcours validé d'office, lu « a le parcours »
    g = _graphe()
    n = g.noeuds["parcours:faire_un_virement_interne"]
    assert (n.statut, n.provenance, n.libelle) == ("validé", "déclaré", "Faire un virement interne")
    rel = g.relations["user_story:DEMO-2|associe_a|parcours:faire_un_virement_interne"]
    assert rel.statut == "validé" and ontologie.metier(rel, g)["type"] == "HAS_JOURNEY"
    assert not [r for r in g.relations.values() if r.type == "impacte"]      # aucun « réalisé par » créé par le cadrage
    assert "PU-faire_un_virement_interne" in p["demande_cursor"] and "discovery_parcours_cadre" in p["demande_cursor"]


def test_modifier_un_parcours_enregistre(banque):
    from atelier.discovery import parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Virement", "exigences": ["DEMO-2"], "plateforme": "web"})
    p = pu.enregistrer(p["id"], {"nom": "Virement interne", "exigences": ["DEMO-1", "DEMO-4"]})
    assert p["id"] == "PU-virement" and p["noeud"] == "parcours:virement"      # l'identifiant et le nœud ne changent pas
    g = _graphe()
    assert g.noeuds["parcours:virement"].libelle == "Virement interne"
    liens = sorted(r.de for r in g.relations.values() if r.vers == "parcours:virement" and r.type == "associe_a")
    assert liens == ["epic:DEMO-1", "user_story:DEMO-4"]                     # DEMO-2 retirée, les deux autres ajoutées
    assert [(x["id"], x["nom"]) for x in pu.lister()] == [("PU-virement", "Virement interne")]
    copie = pu.dupliquer(p["id"], "Virement externe")
    assert copie["id"] == "PU-virement_externe" and [x["cle"] for x in copie["exigences"]] == ["DEMO-1", "DEMO-4"] and copie["sessions"] == []
    assert pu.archiver(p["id"])["statut"] == "Archivé" and [x["id"] for x in pu.lister()] == ["PU-virement_externe"]
    assert len(pu.lister(archives=True)) == 2 and pu.archiver(p["id"], False)["statut"] == "Prêt"


def test_deroule_puis_validation_des_ecrans(banque):
    from atelier.discovery import correlation, parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Faire un virement", "exigences": ["DEMO-2"], "profil_donnees": "CLIENT_STANDARD", "plateforme": "web",
                            "environnement": "recette", "point_depart": "accueil"})
    s = _derouler(p["id"], [banque["accueil"], banque["virement_saisie"], banque["virement_saisie"], banque["virement_recap"]])
    c = s["config"]                                                          # le cadrage a complété la configuration de la session
    assert (c["parcours"], c["perimetre"], c["profil_donnees"], c["environnement"], c["point_depart"]) == \
        (p["id"], "Faire un virement", "CLIENT_STANDARD", "recette", "accueil")
    p = pu.obtenir(p["id"])
    assert p["statut"] == "Validé" and [x["id"] for x in p["sessions"]] == [s["id"]]        # déroulé d'un parcours cadré : validé d'office
    assert [e["nom"] for e in p["ecrans"]] == ["accueil", "virement_saisie", "virement_recap"]             # ordre du déroulé, sans répétition
    assert {e["lien"] for e in p["ecrans"]} == {"validé"} and p["ecrans_a_valider"] == 0
    g = _graphe()
    rel = g.relations["parcours:faire_un_virement|contient|ecran:virement_saisie"]
    assert rel.statut == "validé" and s["id"] in rel.source                  # fait observé, avec le déroulé pour origine

    # Corrélation : l'exigence du parcours est présélectionnée d'abord pour ses écrans (à faire juger par l'IA), jamais un lien
    co = correlation.ecran(banque["virement_recap"])
    assert co["candidats"][0]["cle"] == "DEMO-2" and co["candidats"][0]["parcours"] == ["Faire un virement"]
    assert co["exigences_proposees"] == []                                    # seule l'IA propose
    assert co["realisees"] == [] and not [r for r in g.relations.values() if r.type == "impacte"]
    cand = correlation.correlations_a_juger(banque["virement_recap"])["ecrans"][0]["candidats"][0]
    assert cand["cle"] == "DEMO-2" and cand["parcours"] == ["Faire un virement"]

    # l'utilisateur retire l'accueil, qui n'appartient pas au parcours
    with pytest.raises(ValueError, match="au moins un écran"):
        pu.valider(p["id"], [])
    p = pu.valider(p["id"], [banque["virement_saisie"], banque["virement_recap"]])
    assert p["statut"] == "Validé" and [(e["nom"], e["lien"]) for e in p["ecrans"]] == [("virement_saisie", "validé"), ("virement_recap", "validé")]
    g = _graphe()
    assert "parcours:faire_un_virement|contient|ecran:accueil" not in g.relations
    assert g.relations["parcours:faire_un_virement|contient|ecran:virement_recap"].statut == "validé"

    # nouveau déroulé : l'écran retiré n'est pas reproposé, les écrans validés le restent
    _derouler(p["id"], [banque["accueil"], banque["virement_saisie"]])
    p = pu.obtenir(p["id"])
    assert [e["nom"] for e in p["ecrans"]] == ["virement_saisie", "virement_recap"] and len(p["sessions"]) == 2
    assert {e["lien"] for e in p["ecrans"]} == {"validé"} and [e["au_dernier_deroule"] for e in p["ecrans"]] == [True, False]
    assert "parcours:faire_un_virement|contient|ecran:accueil" not in _graphe().relations


def test_ecran_renomme_reste_dans_le_parcours(banque):
    from atelier.discovery import carte, parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Virement", "plateforme": "web"})
    _derouler(p["id"], [banque["virement_saisie"]])
    carte.renommer(banque["virement_saisie"], "virement_formulaire", "Virements")
    e = pu.obtenir(p["id"])["ecrans"][0]
    assert (e["nom"], e["lien"]) == ("virement_formulaire", "validé")         # le lien a suivi le renommage
    assert pu.valider(p["id"])["ecrans"][0]["lien"] == "validé"


def test_pour_l_agent_lecture_seule_et_demarrage(banque, monkeypatch):
    from atelier.adapters import facade
    from atelier.discovery import parcours_utilisateur as pu, session, sessions_discovery

    p = pu.enregistrer("", {"nom": "Faire un virement", "objectif": "Virer", "exigences": ["DEMO-2"], "profil_donnees": "CLIENT_STANDARD",
                            "plateforme": "web", "environnement": "recette"})
    assert [x["id"] for x in facade.discovery_parcours_cadre()["parcours"]] == [p["id"]]
    c = facade.discovery_parcours_cadre(p["id"])
    assert c["exigences"][0]["criteres"] and c["donnees"]["bloquees"][0]["cle"] == "BENEFICIAIRE" and "25" not in str(c)   # jamais de valeur
    with pytest.raises(KeyError, match="Parcours inconnu"):
        facade.discovery_parcours_cadre("PU-inconnu")
    with pytest.raises(KeyError):
        pu.obtenir("../../etc")                                              # identifiant contrôlé avant tout accès au disque

    monkeypatch.setattr(session, "plateforme", lambda: "web")
    s = facade.discovery_demarrer(parcours=p["id"])
    assert s["config"]["parcours"] == p["id"] and s["config"]["environnement"] == "recette" and s["config"]["profil_donnees"] == "CLIENT_STANDARD"
    assert pu.obtenir(p["id"])["statut"] == "En cours" and pu.obtenir(p["id"])["session_active"] == s["id"]
    with pytest.raises(ValueError, match="en cours"):
        pu.archiver(p["id"])
    sessions_discovery.arreter(s["id"])
    pu.archiver(p["id"])
    with pytest.raises(ValueError, match="archivé"):
        sessions_discovery.creer({"plateforme": "web", "parcours": p["id"]})
    sans = sessions_discovery.creer({"plateforme": "web"})                   # une Discovery sans parcours reste possible, inchangée
    assert sans["config"]["parcours"] == "" and sans["config"]["perimetre"] == ""


def test_routes_web(banque):
    from fastapi.testclient import TestClient

    from web_app_loader import charger_app_web

    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200                                     # la page pose le jeton de session
    v = c.get("/api/discovery/cadrage").json()
    assert v["parcours"] == [] and v["options"]["plateformes"] == ["web"] and v["options"]["profils"][0]["nom"] == "CLIENT_STANDARD"
    assert "accueil" in v["options"]["ecrans"]
    assert c.post("/api/discovery/cadrage", json={"objectif": "sans nom"}).status_code == 400
    p = c.post("/api/discovery/cadrage", json={"nom": "Virement", "exigences": ["DEMO-2"], "inconnu": "ignoré"}).json()
    assert p["id"] == "PU-virement"
    p = c.post("/api/discovery/cadrage", json={"id": p["id"], "plateforme": "web"}).json()
    assert p["statut"] == "Prêt" and c.get(f"/api/discovery/cadrage/{p['id']}").json()["nom"] == "Virement"
    assert c.get("/api/discovery/cadrage/PU-inconnu").status_code == 400
    assert c.post(f"/api/discovery/cadrage/{p['id']}/valider", json={}).status_code == 400               # rien à valider avant un déroulé
    assert c.post(f"/api/discovery/cadrage/{p['id']}/archiver", json={"motif": "doublon"}).json()["statut"] == "Archivé"
    assert c.get("/api/discovery/cadrage").json()["parcours"] == [] and len(c.get("/api/discovery/cadrage?archives=true").json()["parcours"]) == 1
    assert c.post(f"/api/discovery/cadrage/{p['id']}/supprimer", json={}).status_code == 404


def test_reste_a_explorer(banque):
    """Ce que les parcours validés et les actions déjà essayées ne couvrent pas : la mesure de l'utilité d'une exploration."""
    from atelier.discovery import carte, parcours_utilisateur as pu, reste

    r = reste.a_explorer()
    s = r["synthese"]
    assert (s["ecrans"], s["hors_parcours"], s["dans_un_parcours"], s["parcours_valides"], s["rien"]) == (3, 3, 0, 0, False)
    assert s["a_essayer"] + s["non_sures"] == 3                               # un élément interactif par écran, aucun essayé
    accueil = next(x for x in r["ecrans"] if x["nom"] == "accueil")
    assert accueil["a_essayer"] == 1 and accueil["a_essayer_exemples"][0]["libelle"] == "Virements"       # un lien de navigation est sûr
    assert next(x for x in r["ecrans"] if x["nom"] == "virement_recap")["non_sures"] == 1                # « Confirmer » : jamais en autonome

    # un parcours cadré puis déroulé : ses écrans traversés en font partie d'office
    p = pu.enregistrer("", {"nom": "Faire un virement", "plateforme": "web"})
    _derouler(p["id"], [banque["accueil"], banque["virement_saisie"]])
    r = reste.a_explorer()
    assert (r["synthese"]["hors_parcours"], r["synthese"]["parcours_valides"]) == (1, 1)
    assert next(x for x in r["ecrans"] if x["nom"] == "accueil")["parcours"] == ["Faire un virement"]
    pu.valider(p["id"], [banque["virement_saisie"]])                                                    # l'accueil retiré
    r = reste.a_explorer()
    par_nom = {x["nom"]: x for x in r["ecrans"]}
    assert (r["synthese"]["hors_parcours"], r["synthese"]["parcours_valides"]) == (2, 1)
    assert par_nom["virement_saisie"]["parcours"] == ["Faire un virement"] and not par_nom["virement_saisie"]["hors_parcours"]
    assert par_nom["accueil"]["hors_parcours"] and par_nom["accueil"]["parcours_proposes"] == []          # retiré à la validation
    assert [x["hors_parcours"] for x in r["ecrans"]] == [True, True, False]                              # le reste d'abord

    # une action essayée ne reste plus à explorer
    carte.marquer_essaye(banque["accueil"], "web", "lien_virements")
    assert next(x for x in reste.a_explorer()["ecrans"] if x["nom"] == "accueil")["a_essayer"] == 0


def test_reste_a_explorer_carte_vide_et_route(projet):
    from fastapi.testclient import TestClient

    from atelier.discovery import carte, reste
    from web_app_loader import charger_app_web

    r = reste.a_explorer()
    assert (r["application"], r["carte_vide"], r["ecrans"], r["perimetres"], r["perimetre"]) == ("", True, [], [], None)   # aucune application
    carte.creer_app("Banque Web", ["web"], web={"url": "https://recette.exemple.fr"}, type_="web")
    r = reste.a_explorer()
    assert r["carte_vide"] and r["synthese"]["ecrans"] == 0 and r["synthese"]["rien"] is False            # carte vide : tout reste à explorer
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    assert c.get("/api/discovery/reste").json()["carte_vide"] is True


def test_perimetre_d_exploration(banque):
    """Un module ou un parcours validé borne le reste à explorer, la session et les suggestions. Un écran découvert
    pendant la session fait partie du périmètre : c'est le delta."""
    from atelier.discovery import assistance, carte, parcours_utilisateur as pu, reste, sessions_discovery
    from atelier.domain import evenements

    carte.renommer(banque["accueil"], "accueil", "Accueil")                   # deux modules : Accueil (1 écran), Virements (2)
    assert [(x["noeud"], len(x["ecrans"])) for x in reste.perimetres()] == [("module:Accueil", 1), ("module:Virements", 2)]
    r = reste.a_explorer("module:Virements")
    assert sorted(x["nom"] for x in r["ecrans"]) == ["virement_recap", "virement_saisie"] and r["synthese"]["ecrans"] == 2
    assert r["perimetre"] == {"noeud": "module:Virements", "type": "module", "libelle": "Virements", "ecrans": 2}
    assert reste.a_explorer("virements")["perimetre"]["noeud"] == "module:Virements"       # libellé sans ambiguïté accepté
    with pytest.raises(KeyError, match="Périmètre inconnu"):
        reste.a_explorer("module:Inconnu")

    p = pu.enregistrer("", {"nom": "Saisir un virement", "plateforme": "web"})             # un parcours validé est aussi un périmètre
    _derouler(p["id"], [banque["virement_saisie"]])
    assert "parcours:saisir_un_virement" in [x["noeud"] for x in reste.perimetres()]       # déroulé : écrans validés, déjà un périmètre
    assert reste.perimetre("parcours:saisir_un_virement")["ecrans"] == [banque["virement_saisie"]]

    # la session porte le périmètre ; un texte libre qui ne désigne rien reste un simple libellé
    with pytest.raises(KeyError, match="Périmètre inconnu"):
        sessions_discovery.creer({"plateforme": "web", "perimetre_noeud": "module:Inconnu"})
    libre = sessions_discovery.creer({"plateforme": "web", "perimetre": "les écrans de paiement"})
    assert (libre["config"]["perimetre"], libre["config"]["perimetre_noeud"]) == ("les écrans de paiement", "")
    par_libelle = sessions_discovery.creer({"plateforme": "web", "perimetre": "module:Virements"})   # ce que Cursor passe à discovery_demarrer
    assert par_libelle["config"]["perimetre_noeud"] == "module:Virements"
    s = sessions_discovery.creer({"plateforme": "web", "perimetre_noeud": "module:Virements"})
    assert (s["config"]["perimetre"], s["config"]["perimetre_noeud"]) == ("Virements", "module:Virements")
    assert sessions_discovery.perimetre_actif() is None                       # tant que la session n'est pas démarrée
    sessions_discovery.demarrer(s["id"])
    actif = sessions_discovery.perimetre_actif()
    assert actif["ecrans"] == {banque["virement_saisie"], banque["virement_recap"]} and len(actif["connus_au_debut"]) == 3
    assert sessions_discovery.hors_perimetre(banque["accueil"], actif) and not sessions_discovery.hors_perimetre(banque["virement_saisie"], actif)

    # suggestions : rien hors du périmètre ; un écran découvert pendant la session en fait partie
    hors = assistance.suggerer([_el("lien_virements", "Virements", "lien")], {"id": banque["accueil"]}, "web", ia=False)
    assert hors["suggestions"] == [] and hors["perimetre"] == {"noeud": "module:Virements", "libelle": "Virements", "dans_le_perimetre": False}
    nouveau = carte.observer([_el("lien_plafonds", "Voir mes plafonds", "lien")], "web", "https://recette.exemple.fr/plafonds")
    evenements.publier({"type": "carte_change", "ecran": {"id": nouveau["id"], "nouveau": True}})
    dedans = assistance.suggerer([_el("lien_plafonds", "Voir mes plafonds", "lien")], {"id": nouveau["id"]}, "web", ia=False)
    assert dedans["perimetre"]["dans_le_perimetre"] and [x["cle"] for x in dedans["suggestions"]] == ["lien_plafonds"]
    sessions_discovery.arreter(s["id"])
    assert assistance.suggerer([], {"id": banque["accueil"]}, "web", ia=False)["perimetre"] is None       # hors session : rien n'est borné


def test_ecran_de_passage_reste_a_confirmer(banque):
    """Un écran de chargement ou d'erreur traversé pendant le déroulé n'entre pas d'office dans le parcours."""
    from atelier.discovery import carte, parcours_utilisateur as pu

    attente = carte.observer([_el("sablier", "Chargement en cours")], "web", "https://recette.exemple.fr/attente")
    carte.renommer(attente["id"], "loading_screen", "Virements")
    p = pu.enregistrer("", {"nom": "Virement", "plateforme": "web"})
    _derouler(p["id"], [banque["accueil"], attente["id"], banque["virement_saisie"]])
    liens = {e["nom"]: e["lien"] for e in pu.obtenir(p["id"])["ecrans"]}
    assert liens == {"accueil": "validé", "loading_screen": "à valider", "virement_saisie": "validé"}
    assert pu.obtenir(p["id"])["statut"] == "Exploré"                     # un écran reste à confirmer : pas validé d'office

    # validation depuis l'onglet Écrans de QAFlow : l'écran choisi est confirmé, aucun écran n'est retiré
    with pytest.raises(ValueError, match="Aucun écran"):
        pu.valider_ecrans(p["id"], ["inconnu"])
    r = pu.valider_ecrans(p["id"], [attente["id"], banque["accueil"]])           # l'accueil, déjà validé, n'est pas recompté
    assert r["valides"] == 1 and {e["nom"]: e["lien"] for e in r["parcours"]["ecrans"]} == \
        {"accueil": "validé", "loading_screen": "validé", "virement_saisie": "validé"}
    assert _graphe().relations[f"{pu.obtenir(p['id'])['noeud']}|contient|ecran:loading_screen"].statut == "validé"


def test_point_de_depart_ecran_connu_et_condition_d_arret(banque):
    """Point de départ choisi parmi les écrans de la carte : le chemin connu depuis l'ouverture est montré et donné à l'agent ;
    le résultat attendu est sa condition d'arrêt (obligatoire quand l'IA navigue)."""
    from atelier.discovery import carte
    from atelier.discovery import parcours_utilisateur as pu

    carte.maj_app(None, ecran_depart=banque["accueil"])
    carte.enregistrer_transition(banque["accueil"], banque["virement_saisie"], "web", {"type": "tap", "cle": "lien_virements", "libelle": "Virements"})
    p = pu.enregistrer("", {"nom": "Virement autonome", "plateforme": "web", "point_depart_ecran": banque["virement_saisie"], "pilote": "ia"})
    assert p["point_depart"] == "virement_saisie" and p["point_depart_ecran"] == banque["virement_saisie"]
    a = p["acces_depart"]
    assert a["trouve"] and a["depuis"] == "accueil" and [x["vers"] for x in a["etapes"]] == ["virement_saisie"]
    assert not p["controles"]["pret"] and any("condition d'arrêt" in b for b in p["controles"]["bloquants"])
    with pytest.raises(ValueError, match="pas prêt"):
        pu.confier_deroule(p["id"])

    p = pu.enregistrer(p["id"], {"resultat_attendu": "Le récapitulatif du virement s'affiche"})
    assert p["controles"]["pret"]
    cad = pu.cadre_agent(p["id"])
    assert cad["condition_arret"] == "Le récapitulatif du virement s'affiche" and cad["mode_session"] == "autonome"
    texte = pu.demande_cursor(pu._lire(p["id"]))
    assert f'goto_screen("{banque["virement_saisie"]}")' in texte and "CONDITION D'ARRÊT" in texte and "discovery_verifier" in texte
    with pytest.raises(ValueError, match="inconnu"):
        pu.enregistrer(p["id"], {"point_depart_ecran": "e_inconnu"})
    assert pu.enregistrer(p["id"], {"pilote": "cursor"})["pilote"] == "ia"          # ancien « Cursor navigue »


def test_mode_impose_par_le_parcours_et_confirmation(banque, monkeypatch):
    """« L'IA navigue, je confirme » : la session est assistée quoi que l'agent demande ; chaque action attend la décision
    de l'automaticien (fichier partagé avec le processus MCP) ; refusée ou sans réponse, rien n'est fait."""
    import threading

    from atelier.discovery import parcours_utilisateur as pu
    from atelier.discovery import sessions_discovery as sd

    p = pu.enregistrer("", {"nom": "Virement confirmé", "plateforme": "web", "pilote": "ia_confirme", "resultat_attendu": "Virement confirmé"})
    s = sd.creer({"plateforme": "web", "parcours": p["id"], "device": "agent MCP", "mode": "autonome"})
    assert s["config"]["mode"] == "assistee" and s["config"]["pilote"] == "ia_confirme"
    sd.demarrer(s["id"])
    s = sd._lire(s["id"])
    el = {"key": "bouton_valider", "libelle": "Valider le virement"}
    attentes = []

    def repondre(accepter, motif=""):
        for _ in range(100):
            x = sd.action_en_attente(s["id"])
            if x and x["statut"] == "en attente":
                attentes.append(sd.confirmations_en_attente())  # visible hors de l'écran de la session (agent, toast)
                sd.decider(s["id"], x["id"], accepter, motif)
                return
            threading.Event().wait(0.05)

    threading.Thread(target=repondre, args=(True,)).start()
    sd.demander_confirmation(s, "tap", el, "id=bouton_valider", delai_s=5)     # acceptée : rend la main
    assert attentes[0][0]["sid"] == s["id"] and attentes[0][0]["parcours"] == p["id"] and "Valider le virement" in attentes[0][0]["quoi"]
    assert sd.confirmations_en_attente() == []
    # agent arrêté pendant qu'il attendait : passé le délai, l'attente périmée ne bloque plus rien et s'efface
    sd._f_attente(s["id"]).write_text('{"id": "A-1", "statut": "en attente", "quoi": "x", "demande": "2026-01-01T00:00:00+00:00"}', "utf-8")
    assert sd.confirmations_en_attente() == [] and not sd._f_attente(s["id"]).exists()
    threading.Thread(target=repondre, args=(False, "pas ce bouton")).start()
    with pytest.raises(PermissionError, match="pas ce bouton"):
        sd.demander_confirmation(s, "tap", el, "id=bouton_valider", delai_s=5)
    with pytest.raises(PermissionError, match="Sans réponse"):
        sd.demander_confirmation(s, "type_text", {"key": "mot_de_passe"}, "id=mot_de_passe", "s3cret", delai_s=0.3)
    assert sd.action_en_attente(s["id"]) is None
    with pytest.raises(KeyError):
        sd.decider(s["id"], "A-0", True)
    vus = []
    monkeypatch.setattr(sd, "_evenement", lambda sid, e: vus.append(e))
    threading.Thread(target=repondre, args=(True,)).start()
    sd.demander_confirmation(s, "type_text", {"key": "mot_de_passe", "libelle": "Mot de passe"}, "id=mot_de_passe", "s3cret", delai_s=5)
    assert "s3cret" not in str(vus) and "••••" in str(vus)                     # valeur littérale d'un champ sensible masquée
    sd.arreter(s["id"])


def test_deroule_confie_a_l_agent(banque, monkeypatch):
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor

    vus = {}
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, attendus, ecran="": vus.update(t=titre, x=texte, e=ecran) or {"id": "D-1", "mode": "boite"})
    p = pu.enregistrer("", {"nom": "Consulter", "plateforme": "web", "pilote": "moi"})
    with pytest.raises(ValueError, match="Je navigue"):
        pu.confier_deroule(p["id"])
    pu.enregistrer(p["id"], {"pilote": "ia", "resultat_attendu": "Les comptes s'affichent"})
    r = pu.confier_deroule(p["id"], "emulator-5554")
    assert r["demande"] == "D-1" and vus["e"] == f"#session/{p['id']}" and "emulator-5554" in vus["x"]
    assert "Les comptes s'affichent" in vus["x"] and "Tu navigues seul" in vus["x"]


def test_rejouer_la_discovery_avec_ta_reponse_au_compte_rendu(banque, monkeypatch):
    """Depuis la fiche du parcours : le dernier compte rendu de l'agent est lu ; le cadrage modifié et ta réponse à ce
    compte rendu partent avec la nouvelle demande (compte rendu précédent compris), réponse gardée et journalisée."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor

    p = pu.enregistrer("", {"nom": "Consulter", "plateforme": "web", "pilote": "ia", "resultat_attendu": "Les comptes s'affichent"})
    assert pu.dernier_deroule(p["id"]) is None
    boite = [{"id": "DC-1", "titre": "Dérouler le parcours · Autre", "statut": "terminée", "resultat": "autre"},
             {"id": "DC-2", "titre": "Dérouler le parcours · Consulter", "statut": "terminée", "resultat": "Condition 2 non observée."}]
    monkeypatch.setattr(boite_cursor, "_lire", lambda: boite)
    vus = {}
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, *a, **k: vus.update(t=titre, x=texte) or boite.append(
        {"id": "DC-3", "titre": titre, "statut": "nouvelle"}) or {"id": "DC-3", "mode": "boite"})
    monkeypatch.setattr(boite_cursor, "_modifier", lambda did, **c: next(d for d in boite if d["id"] == did).update(c))
    assert pu.dernier_deroule(p["id"])["resultat"] == "Condition 2 non observée."

    pu.enregistrer(p["id"], {"resultat_attendu": "Le solde de chaque compte s'affiche"})  # cadrage mis à jour
    pu.confier_deroule(p["id"], "", retour="Le compte épargne n'est visible qu'après un défilement.")
    assert "Le solde de chaque compte s'affiche" in vus["x"] and "Condition 2 non observée." in vus["x"]
    assert "RÉPONSE DE L'AUTOMATICIEN" in vus["x"] and "après un défilement" in vus["x"]
    d = pu.dernier_deroule(p["id"])
    assert d["id"] == "DC-3" and d["retour"].startswith("Le compte épargne")
    assert pu._lire(p["id"])["historique"][-1]["action"].startswith("déroulé rejoué")
    pu.confier_deroule(p["id"], "")                                     # sans réponse : demande habituelle
    assert "RÉPONSE DE L'AUTOMATICIEN" not in vus["x"]


def test_etapes_deja_automatisees_vers_le_point_de_depart(banque, projet):
    """Les tests du dépôt qui arrivent déjà sur l'écran de départ donnent les étapes à reproduire (préambule Given / And) :
    l'étape la plus juste l'emporte, puis la plus courante."""
    from atelier.discovery import parcours_utilisateur as pu

    (projet / "tests" / "virement").mkdir(parents=True)
    (projet / "tests" / "virement" / "virement.robot").write_text("""*** Test Cases ***
Un
    Given Le Client Est Connu
    And Je Me Connecte
    And Je Suis Sur L'Écran Virement Saisie
    When Je Saisis Le Montant

Deux
    Given Le Client Est Connu
    And Je Me Connecte
    And Je Suis Sur L'Écran Virement Saisie
    Then Rien

Trois
    Given Le Client Est Connu
    And Je Suis Sur L'Écran Virement Saisie Et J'Ai Un Plafond Atteint

*** Keywords ***
Je Me Connecte
    No Operation
""", "utf-8")
    k = pu.etapes_vers_depart(["virement_saisie"])
    assert k["etapes"] == ["Given Le Client Est Connu", "And Je Me Connecte", "And Je Suis Sur L'Écran Virement Saisie"] and k["tests"] == 2
    assert pu.etapes_vers_depart(["inconnu_total"])["etapes"] == []
    p = pu.enregistrer("", {"nom": "Saisir", "plateforme": "web", "point_depart_ecran": banque["virement_saisie"], "pilote": "ia",
                            "resultat_attendu": "Récapitulatif affiché"})
    assert p["acces_depart"]["etapes_connues"]["tests"] == 2
    assert "And Je Suis Sur L'Écran Virement Saisie" in pu.demande_cursor(pu._lire(p["id"]))


def test_fin_de_discovery_enchaine_graphe_mbt_bdd(banque, monkeypatch):
    """« Arrêter » une session de parcours : graphe, MBT du parcours, BDD de la session, puis automatisation prête dans
    la technologie de l'application ; le lancement reste un clic (ici simulé : aucun agent réel)."""
    from atelier.discovery import fin_discovery, parcours_utilisateur as pu
    from atelier.generation import perimetre

    p = pu.enregistrer("", {"nom": "Virement", "plateforme": "web"})
    s = _derouler(p["id"], [banque["accueil"], banque["virement_saisie"], banque["virement_recap"]])
    b = fin_discovery.bilan(s["id"])
    assert b and b["termine"] and b["parcours"] == p["id"], {k: (x["statut"], x["detail"]) for k, x in b["etapes"].items()}
    e = b["etapes"]
    assert e["graphe"]["statut"] == "ok" and e["graphe"]["ecrans_parcours"] == 3
    assert e["mbt"]["statut"] == "ok", e["mbt"]["detail"]
    assert e["mbt"]["etats"] >= 3 and e["mbt"]["modele"]
    assert e["bdd"]["statut"] == "ok", e["bdd"]["detail"]
    from atelier.generation import bdd
    assert bdd.charger(e["bdd"]["cle"])["parcours"] == p["id"]                     # le scénario rejoint son parcours
    assert e["automatiser"]["statut"] == "pret" and e["automatiser"]["technologie"] == "robot-web"
    assert e["automatiser"]["tests"] == [e["bdd"]["cle"]]
    vus = {}
    monkeypatch.setattr(perimetre, "automatiser", lambda entree, ref, techno="", *a, **k: vus.update(entree=entree, ref=ref, techno=techno) or {"demande": "D-1"})
    r = fin_discovery.lancer_automatisation(s["id"])
    assert vus == {"entree": "tests", "ref": e["bdd"]["cle"], "techno": "robot-web"} and r["demande"] == "D-1"
    assert fin_discovery.bilan(s["id"])["etapes"]["automatiser"]["statut"] == "lance"
    # une session sans parcours n'a pas de fin de Discovery
    from atelier.discovery import sessions_discovery
    libre = sessions_discovery.creer({"plateforme": "web", "device": "navigateur"})
    sessions_discovery.demarrer(libre["id"])
    sessions_discovery.arreter(libre["id"])
    assert fin_discovery.bilan(libre["id"]) is None


def test_compagnon_dit_ce_qui_reste_a_faire_sur_l_ecran(banque):
    """Pendant la session : boutons jamais touchés, vérifications proposées (titre, libellés, jamais une donnée), écrans
    du parcours restants ; une vérification faite n'est plus proposée."""
    from atelier.discovery import carte, compagnon, parcours_utilisateur as pu, sessions_discovery
    from atelier.domain import evenements

    e = carte.observer([_el("bouton_beneficiaire", "Choisir le bénéficiaire"), _el("lien_aide", "Aide", "lien"),
                        _el("texte_titre", "Saisie du virement", "texte"), _el("ligne_op", "VIR WEB VERS Jean Dupont (*)"),
                        _el("bouton_supprimer", "Supprimer le bénéficiaire")], "web", "https://recette.exemple.fr/virement_saisie")
    p = pu.enregistrer("", {"nom": "Virement", "plateforme": "web", "resultat_attendu": "Le récapitulatif s'affiche"})
    pu._ecrire({**pu._lire(p["id"]), "ecrans": [banque["accueil"], e["id"], banque["virement_recap"]]})
    s = sessions_discovery.creer({"plateforme": "web", "parcours": p["id"], "device": "navigateur"})
    sessions_discovery.demarrer(s["id"])
    evenements.publier({"type": "carte_change", "ecran": {"id": e["id"], "nom": carte.ecran(e["id"]).get("nom")}})
    c = compagnon.conseils(s["id"])
    assert c["ecran"]["id"] == e["id"]
    a_toucher = [x["libelle"] for x in c["a_toucher"]]
    assert "Choisir le bénéficiaire" in a_toucher and "Aide" in a_toucher
    sensibles = [x["libelle"] for x in c["sensibles"]]                       # jamais proposés comme « à essayer »
    assert "Supprimer le bénéficiaire" in sensibles and "Supprimer le bénéficiaire" not in a_toucher
    verifs = [v["libelle"] for v in c["verifications"]]
    assert "Saisie du virement" in verifs and all(v["locator"] for v in c["verifications"])
    assert not any("Dupont" in str(x) for x in (c["a_toucher"], c["verifications"]))            # une donnée n'est jamais proposée
    assert c["parcours"]["visites"] == 1 and c["parcours"]["total"] == 3 and c["parcours"]["resultat_attendu"]
    sessions_discovery._consigner(sessions_discovery._lire(s["id"]), "assertions", {"ecran": e["id"], "element": "Saisie du virement", "mode": "texte"})
    assert "Saisie du virement" not in [v["libelle"] for v in compagnon.conseils(s["id"])["verifications"]]
    sessions_discovery.arreter(s["id"])


def test_ia_en_parallele_sans_changer_la_fiche(banque, monkeypatch):
    """« IA en parallèle » : un parcours en « Je navigue » est confié à l'IA pour CE déroulé, sur l'appareil désigné ;
    sa fiche garde son pilote ; sans appareil, refus."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor

    p = pu.enregistrer("", {"nom": "Virement", "plateforme": "web", "resultat_attendu": "Le récapitulatif s'affiche",
                            "point_depart_ecran": banque["accueil"]})
    deposes = []
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, *a, **k: deposes.append(texte) or {"id": "D-9", "mode": "boite"})
    with pytest.raises(ValueError, match="Je navigue"):
        pu.confier_deroule(p["id"], "TEL-B")
    with pytest.raises(ValueError, match="appareil"):
        pu.confier_deroule(p["id"], "", pilote_force="ia")
    r = pu.confier_deroule(p["id"], "TEL-B", pilote_force="ia")
    assert r["demande"] == "D-9" and "TEL-B" in deposes[0] and pu.pilote(pu._lire(p["id"])) == "moi"


def test_retirer_un_ecran_du_parcours_met_a_jour_le_graphe_et_la_couverture(banque):
    """Un écran traversé par erreur sort du parcours : son lien quitte le Knowledge Graph, la carte de couverture suit."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.intelligence import couverture_avancee

    p = pu.enregistrer("", {"nom": "Faire un virement", "plateforme": "web", "environnement": "recette", "point_depart": "accueil"})
    _derouler(p["id"], [banque["accueil"], banque["virement_saisie"], banque["virement_recap"]])
    avant = next(x for x in couverture_avancee.carte(_graphe())["parcours"] if x["libelle"] == "Faire un virement")
    assert [e["nom"] for e in avant["etapes"]] == ["accueil", "virement saisie", "virement recap"] and avant["parcours_utilisateur"] == p["id"]
    assert avant["etapes"][0]["id_carte"] == banque["accueil"]                                   # de quoi retirer l'étape depuis la couverture
    r = pu.retirer_ecrans(p["id"], [banque["accueil"]])
    assert r["retires"] == 1 and [e["nom"] for e in r["parcours"]["ecrans"]] == ["virement_saisie", "virement_recap"]
    g = _graphe()
    assert "parcours:faire_un_virement|contient|ecran:accueil" not in g.relations               # le graphe est la source
    apres = next(x for x in couverture_avancee.carte(g)["parcours"] if x["libelle"] == "Faire un virement")
    assert [e["nom"] for e in apres["etapes"]] == ["virement saisie", "virement recap"]           # la couverture suit
    _derouler(p["id"], [banque["accueil"], banque["virement_saisie"]])                           # un nouveau déroulé ne le repropose pas
    assert banque["accueil"] not in [e["id"] for e in pu.obtenir(p["id"])["ecrans"]]
    with pytest.raises(ValueError, match="au moins un écran"):
        pu.retirer_ecrans(p["id"], [banque["virement_saisie"], banque["virement_recap"]])
    with pytest.raises(ValueError, match="Aucun écran"):
        pu.retirer_ecrans(p["id"], ["inconnu"])


def test_ecran_de_depart_du_parcours_retire_les_ecrans_en_amont(banque):
    """Le parcours commence à l'écran choisi : le chemin pour y arriver en sort, le graphe et la couverture suivent."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.intelligence import couverture_avancee

    p = pu.enregistrer("", {"nom": "Faire un virement", "plateforme": "web", "environnement": "recette", "point_depart": "accueil"})
    _derouler(p["id"], [banque["accueil"], banque["virement_saisie"], banque["virement_recap"]])
    r = pu.definir_depart(p["id"], banque["virement_saisie"], [banque["accueil"]])
    assert r["retires"] == 1 and r["parcours"]["point_depart_ecran"] == banque["virement_saisie"]
    g = _graphe()
    assert "parcours:faire_un_virement|contient|ecran:accueil" not in g.relations
    c = next(x for x in couverture_avancee.carte(g)["parcours"] if x["libelle"] == "Faire un virement")
    assert [e["nom"] for e in c["etapes"]] == ["virement saisie", "virement recap"] and c["depart"] == banque["virement_saisie"]
    with pytest.raises(ValueError, match="pas dans le parcours"):
        pu.definir_depart(p["id"], banque["accueil"])


def test_remettre_au_propre_test_propose_parcours_a_zero_et_suppression(banque):
    """Remettre au propre : un test proposé se supprime ; un parcours se remet à zéro (cadrage gardé) ou se supprime ; tout
    part à la corbeille, rien n'est détruit ; un écran partagé avec un autre parcours n'est jamais supprimé de la carte."""
    from atelier.discovery import carte, nettoyage, parcours_utilisateur as pu
    from atelier.domain import comportement as cm, declarations, projet as projet_
    from atelier.generation import bdd
    from atelier.intelligence import mbt

    ids = banque
    cles = list(ids.values())
    p = pu.enregistrer("", {"nom": "Consulter un compte", "plateforme": "web", "resultat_attendu": "Le solde est affiché."})
    autre = pu.enregistrer("", {"nom": "Autre parcours", "plateforme": "web"})
    pid = p["id"]
    _derouler(pid, cles[:2])
    _derouler(autre["id"], cles[:1])                                                   # le premier écran sert aussi à l'autre parcours
    for cle in ("prop_1", "prop_2", "DEMO-9"):                                      # DEMO-9 : clé de test Xray
        m = bdd.creer(cle)
        m["parcours"] = pid
        bdd.sauver(m)
    mbt.construire("parcours", pu._lire(pid)["noeud"])
    a = nettoyage.apercu(pid)
    assert a["ecrans"] == 2 and a["sessions"] == 1 and a["modele_mbt"] and not a["session_en_cours"]
    assert {t["cle"] for t in a["tests"]} >= {"prop_1", "prop_2", "DEMO-9"} and a["tests_publies"] == ["DEMO-9"]
    avant = len(a["tests"])
    assert [e["id"] for e in a["ecrans_propres"]] == [cles[1]]                         # le second seulement : le premier est partagé
    # 1. un test proposé
    r = nettoyage.supprimer_test("prop_2")
    assert bdd.charger("prop_2") is None and (Path(r["corbeille"]) / "bdd").is_dir() and len(nettoyage.apercu(pid)["tests"]) == avant - 1
    with pytest.raises(PermissionError):
        nettoyage.supprimer_test("DEMO-9")                                             # lié à un test Xray : demande une confirmation
    with pytest.raises(KeyError):
        nettoyage.supprimer_test("INCONNU")
    # 2. remise à zéro : le cadrage reste, tout le reste part à la corbeille
    z = nettoyage.remettre_a_zero(pid, ecrans=True)
    q = pu._lire(pid)
    assert q["nom"] == "Consulter un compte" and q["resultat_attendu"] == "Le solde est affiché." and q["ecrans"] == [] and q["sessions"] == []
    assert "valide" not in q and not q.get("deroules")                                # la validation portait sur les écrans partis
    assert z["sessions"] == 1 and z["tests"] == avant - 2 and z["tests_gardes"] == ["DEMO-9"] and z["modele_mbt"] and z["ecrans_supprimes"] == 1 and z["liens"] >= 1
    assert bdd.charger("prop_1") is None and bdd.charger("DEMO-9") is not None and cm.charger(cm.identifiant("parcours", q["noeud"])) is None
    assert not [k for k in declarations.charger()["relations"] if k.startswith(f"{q['noeud']}|contient|")]
    assert carte.ecran(cles[0])["id"] == cles[0]                                       # l'écran partagé est toujours dans la carte
    with pytest.raises(KeyError):
        carte.ecran(cles[1])
    c = Path(z["corbeille"])
    assert (c / f"{pid}.json").exists() and (c / "bdd").is_dir() and (c / "sessions").is_dir() and (c / "ecrans" / f"{cles[1]}.yaml").exists()
    assert pu._lire(autre["id"])["ecrans"] == [cles[0]]                                # l'autre parcours n'a pas bougé
    # 3. suppression du parcours
    with pytest.raises(PermissionError):
        nettoyage.supprimer_parcours(pid)                                              # un test lié à Xray y est encore rattaché
    assert pu._lire(pid)["id"] == pid
    s = nettoyage.supprimer_parcours(pid, tests_publies=True)
    assert s["supprime"] and bdd.charger("DEMO-9") is None and pid not in {x["id"] for x in pu.lister(archives=True)}
    with pytest.raises(KeyError):
        pu._lire(pid)
    journal = (Path(projet_.PROJECT_DIR) / "corbeille" / "journal.jsonl").read_text("utf-8")
    assert "test supprimé" in journal and "parcours remis à zéro" in journal and "parcours supprimé" in journal


def test_un_ecran_renomme_porte_son_nouveau_nom_dans_le_bdd(banque):
    """Renommer un écran : les étapes des scénarios BDD qui le désignent prennent le nouveau nom, le .feature suit ; le
    reste de l'étape ne change pas ; un second renommage suit aussi ; une fusion reporte le nom de l'écran gardé."""
    from atelier.discovery import carte
    from atelier.generation import bdd, parcours_bdd

    ids = banque
    accueil, saisie, recap = ids["accueil"], ids["virement_saisie"], ids["virement_recap"]
    m = bdd.creer("scn_virement")
    m["scenarios"] = [{"id": "sc1", "nom": "Virement", "type": "principal", "tags": [], "depuis": "", "etapes": [
        bdd._etape("Étant donné", "que je suis sur l'écran accueil", ecran=accueil),
        bdd._etape("Quand", "je touche lien_virements", ecran=accueil),
        bdd._etape("Alors", "l'écran virement saisie est affiché", ecran=saisie),
        bdd._etape("Alors", "l'écran virement recap est affiché", ecran=recap)]}]
    bdd.sauver(m)
    carte.renommer(accueil, "Page d'accueil")
    textes = lambda: [e["texte"] for e in bdd.charger("scn_virement")["scenarios"][0]["etapes"]]  # noqa: E731
    nom = carte.ecran(accueil)["nom"]
    assert textes()[0] == f"que je suis sur l'écran {nom.replace('_', ' ')}" and textes()[1] == "je touche lien_virements"     # l'action n'est pas touchée
    assert f"l'écran {nom.replace('_', ' ')}" in bdd._fichiers("scn_virement")[0].read_text("utf-8")                              # le .feature suit
    carte.renommer(accueil, "tableau_de_bord")
    assert textes()[0] == "que je suis sur l'écran tableau de bord"                                                                # second renommage
    carte.fusionner(recap, saisie)                                                                                                 # le récapitulatif est absorbé
    assert textes()[3] == "l'écran virement saisie est affiché" and bdd.charger("scn_virement")["scenarios"][0]["etapes"][3]["ecran"] == saisie
    assert parcours_bdd.aligner_noms_ecrans()["etapes"] == 0                                                                       # tout est déjà à jour


def test_un_nom_technique_ne_remplace_pas_le_titre_affiche_dans_le_bdd(banque):
    """L'agent nomme un écran d'un identifiant (« planifie_hebergement ») : l'étape qui le désigne par son titre affiché
    (« Planifie ton hébergement ») garde ce texte ; celle qui le désigne par un ancien nom prend le nouveau."""
    from atelier.discovery import carte
    from atelier.generation import bdd

    saisie = banque["virement_saisie"]
    e = carte.ecran(saisie)
    e["titre"] = titre = "Planifie ton hébergement"
    carte._save_ecran(e)
    m = bdd.creer("scn_titre")
    m["scenarios"] = [{"id": "sc1", "nom": "Hôtel", "type": "principal", "tags": [], "depuis": "", "etapes": [
        bdd._etape("Alors", f"l'écran « {titre} » s'affiche", ecran=saisie),
        bdd._etape("Alors", f"l'écran « {carte.ecran(saisie)['id']} » s'affiche", ecran=saisie)]}]
    bdd.sauver(m)
    carte.renommer(saisie, "planifie_hebergement")
    textes = [e["texte"] for e in bdd.charger("scn_titre")["scenarios"][0]["etapes"]]
    assert textes[0] == f"l'écran « {titre} » s'affiche"                 # le titre affiché est gardé
    assert textes[1] == "l'écran « planifie hebergement » s'affiche"    # un identifiant périmé prend le nom courant


def test_consigne_ouvre_directement_l_application_mobile(projet, monkeypatch):
    """La consigne de déroulé donne à start_session le paquet et l'activité de la fiche : une seule ouverture de session.
    Une activité qui a ouvert l'application est retenue dans la fiche si elle n'en avait pas."""
    from atelier.discovery import carte, session
    from atelier.integrations import appium as appium_int
    from atelier.discovery import parcours_utilisateur as pu

    carte.creer_app("Banque Mobile", ["android"], android={"app_package": "fr.exemple.banque"}, type_="mobile")
    assert pu._ouverture_application("android") == ', app_package="fr.exemple.banque"'

    class FauxDriver:
        session_id = "s1"

    monkeypatch.setattr(appium_int, "creer_driver", lambda *a, **k: FauxDriver())
    monkeypatch.setitem(session.etat, "platform", None)
    session.start_session("android", "UDID1", app_package="fr.exemple.banque", app_activity=".Lancement")
    session.etat.update(driver=None, platform=None, udid="")
    assert carte.config_app()["android"]["app_activity"] == ".Lancement"
    assert pu._ouverture_application("android") == ', app_package="fr.exemple.banque", app_activity=".Lancement"'
