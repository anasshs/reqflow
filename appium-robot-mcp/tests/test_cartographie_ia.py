"""Cartographie pendant un déroulé où l'IA navigue (leçons du parcours « ajout au panier jusqu'au paiement », 2026-11-28) :
une page qui change après sa relecture garde le geste qui y a mené, l'écran d'arrivée reste dans le parcours, la saisie
de l'agent est consignée pour le BDD, l'objectif qui passe par la liste rouge est signalé avant de confier le parcours,
et le BDD dit l'élément touché au lieu de « je touche l'écran ». Application fictive ; valable web et mobile."""
import types

import pytest


def _el(cle, libelle, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id={cle}"]}


PANIER = [_el("titre", "Shopping cart", "texte"), _el("ec_cart_email_input", "Email", "champ"), _el("checkout", "Checkout")]
PAIEMENT = [_el("titre", "Shopping cart", "texte"), _el("carte", "Card number", "champ"), _el("payer", "Pay $10.00")]


@pytest.fixture
def boutique(projet):
    from atelier.discovery import carte

    carte.creer_app("Boutique", ["web"], web={"url": "https://boutique.exemple"}, type_="web")
    return carte


def test_page_qui_change_apres_sa_relecture_garde_le_geste(boutique, monkeypatch):
    """Le paiement d'un site marchand se charge sans recharger l'onglet : relu juste après le clic, l'écran est encore le
    panier. Le geste est gardé ; la prochaine observation qui trouve un autre écran enregistre la transition avec lui."""
    from atelier.discovery import observation, session

    ecran = {"els": PANIER, "url": "https://boutique.exemple/cart"}
    monkeypatch.setattr(observation, "carte_active", lambda: True)
    monkeypatch.setattr(observation, "hors_application", lambda: "")
    monkeypatch.setattr(observation, "contexte", lambda: ecran["url"])
    monkeypatch.setattr(observation, "time", types.SimpleNamespace(time=__import__("time").time, sleep=lambda s: None))
    monkeypatch.setattr(session, "current_elements", lambda n=150: list(ecran["els"]))
    monkeypatch.setattr(session, "screenshot_png", lambda: None)
    monkeypatch.setitem(session.etat, "platform", "web")
    observation._attente.clear()
    observation.avec_carte({"type": "tap", "locator": "id=checkout"}, lambda: None)   # la page n'a pas encore changé
    assert boutique.transitions() == [] and observation._attente["action"]["locator"] == "id=checkout"
    ecran.update(els=PAIEMENT, url="https://boutique.exemple/cart#checkout")
    obs = observation.observer()                                                       # la lecture suivante (vérification de l'agent)
    t = boutique.transitions()
    assert len(t) == 1 and t[0]["action"]["locator"] == "id=checkout" and t[0]["action"]["cle"] == "checkout"
    assert obs["transition_attente"] == [t[0]["de"], t[0]["vers"]] and not observation._attente
    observation.observer()                                                             # rien de plus : le geste est consommé
    assert len(boutique.transitions()) == 1
    # un autre geste entre-temps annule l'attente : le changement d'écran ne lui est pas attribué à tort
    observation.avec_carte({"type": "tap", "locator": "id=payer"}, lambda: None)
    observation.avec_carte({"type": "swipe", "direction": "up"}, lambda: None)
    assert not observation._attente


def test_ecran_d_arrivee_sans_transition_rattache_d_apres_le_fil(boutique):
    """Le fil de la session montre « tap Checkout » sur le panier puis l'écran de paiement : la transition est rattrapée
    (fin de session) et l'écran d'arrivée reste dans le chemin du parcours ; le suffixe « >> nth=0 » d'un locator
    désigne le même élément (clé retrouvée)."""
    from atelier.discovery import ecoute_web, parcours_utilisateur as pu, sessions_discovery

    accueil = boutique.observer([_el("lien_produit", "1 month consulting", "lien")], "web", "https://boutique.exemple/")["id"]
    panier = boutique.observer(PANIER, "web", "https://boutique.exemple/cart")["id"]
    paiement = boutique.observer(PAIEMENT, "web", "https://boutique.exemple/cart#checkout")["id"]
    boutique.enregistrer_transition(accueil, panier, "web", {"type": "tap", "locator": 'id=lien_produit >> nth=0', "cle": ""})
    d = sessions_discovery._d()
    d.mkdir(parents=True, exist_ok=True)
    sid = "DS-20261128-000001"
    (d / f"{sid}.json").write_text('{"id": "%s", "statut": "Terminée", "config": {}}' % sid, "utf-8")
    (d / f"{sid}.jsonl").write_text("\n".join([
        f'{{"type": "ecran", "ecran": "{accueil}"}}',
        f'{{"type": "transition", "de": "{accueil}", "vers": "{panier}"}}',
        '{"type": "action", "detail": "type_text {\\"locator\\": \\"id=ec_cart_email_input\\", \\"text\\": \\"{{var:EMAIL}}\\"}"}',
        '{"type": "action", "detail": "tap {\\"locator\\": \\"id=checkout\\"}"}',
        f'{{"type": "ecran", "ecran": "{paiement}", "nouveau": true}}',
    ]) + "\n", "utf-8")
    assert pu.chemin_de_session(sid) == [accueil, panier, paiement]                   # l'écran d'arrivée n'est plus perdu
    r = ecoute_web.reparer_transitions()
    assert r["ajoutees"] == [{"de": panier, "vers": paiement, "geste": "id=checkout"}]
    assert [x["cle"] for x in r["reparees"]] == ["lien_produit"]                       # « >> nth=0 » : même élément
    t = {(x["de"], x["vers"]): x for x in boutique.transitions()}
    assert t[(panier, paiement)]["action"]["cle"] == "checkout" and t[(panier, paiement)]["source"] == "reparation"
    assert ecoute_web.reparer_transitions()["ajoutees"] == []                          # une seule fois


def test_saisie_de_l_agent_consignee_pour_le_bdd(boutique, monkeypatch):
    """type_text de l'agent avec {{var:EMAIL}} : la saisie entre dans la session, sur l'écran courant (le BDD dira
    « je renseigne email avec la donnée EMAIL »). Sans référence au référentiel, rien n'est consigné."""
    from atelier.discovery import donnees, observation, session, sessions_discovery

    panier = boutique.observer(PANIER, "web", "https://boutique.exemple/cart")["id"]
    donnees.enregistrer_variable("EMAIL", {"nom": "Adresse e-mail", "type": "email"})
    s = sessions_discovery.creer({"plateforme": "web", "device": "navigateur"})
    sessions_discovery.demarrer(s["id"])
    monkeypatch.setattr(observation, "observer", lambda *a, **k: {"id": panier})
    monkeypatch.setitem(session.etat, "platform", "web")
    assert sessions_discovery.noter_saisie_agent("id=ec_cart_email_input", "texte libre") == {}
    r = sessions_discovery.noter_saisie_agent("id=ec_cart_email_input", "{{var:EMAIL}}")
    assert r == {"ecran": panier, "variables": ["EMAIL"]}
    x = sessions_discovery._lire(s["id"])["saisies"]
    assert [(y["ecran"], y["variable"], y["champ"], y["source"]) for y in x] == [(panier, "EMAIL", "Email", "agent")]
    sessions_discovery.arreter(s["id"])


def test_objectif_qui_passe_par_la_liste_rouge_signale_avant_de_confier(boutique):
    """« Passer à la commande (Checkout) » alors que « checkout » est dans la liste rouge : avertissement avant le départ
    de l'IA (au lieu d'un blocage en cours de route) ; plus rien une fois le motif levé pour l'environnement ; ce que
    l'objectif interdit (« ne jamais payer ») ne compte pas."""
    from atelier.discovery import classement, parcours_utilisateur as pu

    boutique.maj_app(liste_rouge={"textes": ["checkout", r"\bpay\b", "place order"], "cles": []})
    p = {"app": boutique.app_courante(), "pilote": "ia", "plateforme": "web", "environnement": "site public", "resultat_attendu": "Paiement affiché.",
         "objectif": "Ajouter au panier puis passer à la commande (Checkout). Ne jamais pay ni place order."}
    assert pu.liste_rouge_sur_le_chemin(p) == ["checkout"]
    c = pu._controles(p, [], None)
    assert c["pret"] and any("« checkout »" in a and "site public" in a for a in c["avertissements"])
    classement.maj_regles(app=boutique.app_courante(), liste_rouge_levee={"site public": ["checkout"]})
    assert pu.liste_rouge_sur_le_chemin(p) == []
    assert pu.liste_rouge_sur_le_chemin({**p, "environnement": "autre"}) == ["checkout"]   # levé pour cet environnement seulement
    moi = {**p, "pilote": "moi", "environnement": "autre"}
    assert pu.liste_rouge_sur_le_chemin(moi) == ["checkout"] and not any(
        "liste rouge" in a for a in pu._controles(moi, [], None)["avertissements"])          # je navigue : pas d'alerte


def test_bdd_dit_l_element_touche_et_les_noms_d_ecran_en_majuscule(projet):
    from atelier.intelligence import mbt

    assert mbt._nom_dans_locator({"locators": ['web:role=link[name="1 month consulting" i] >> nth=0']}) == "1 month consulting"
    assert mbt._nom_dans_locator({"locator": "accessibility_id=Valider"}) == "Valider"
    assert mbt._nom_dans_locator({"locator": "id=foo"}) == ""
    assert mbt.libelle_action({}, {"libelle": "tap", "cle": "", "locators": ['web:text="Store"']}) == "Store"
    assert mbt._nom_brut({"nom": "panier", "type": "ecran"}) == "Panier" and mbt._nom_brut({"nom": "OTP", "type": "ecran"}) == "OTP"


def test_actions_autorisees_par_le_parcours_ne_bloquent_plus(boutique):
    """Le cadrage du parcours autorise « checkout » : plus de liste rouge ni de confirmation pour cette action pendant
    ses sessions, que l'automaticien navigue ou l'IA ; les autres motifs restent interdits ; l'environnement doit
    toujours permettre la classe de l'action (invariant 6) ; hors du parcours, rien ne change."""
    from atelier.discovery import classement, parcours_utilisateur as pu

    app = boutique.app_courante()
    boutique.maj_app(liste_rouge={"textes": ["checkout", r"\bpay\b"], "cles": []})
    checkout = {"key": "bouton_checkout", "type": "bouton", "libelle": "Checkout"}
    payer = {"key": "bouton_pay", "type": "bouton", "libelle": "Pay $10.00"}
    virement = {"key": "bouton_valider_paiement", "type": "bouton", "libelle": "Valider le paiement"}   # sensible
    assert not classement.autorise(checkout, "guidee", "site public", app=app, agent=True)["autorise"]
    v = classement.autorise(checkout, "guidee", "site public", app=app, agent=True, autorisees=["checkout"])
    assert v["autorise"] and v["par_parcours"] == "checkout" and v["classe"] == "safe"
    assert not classement.autorise(payer, "guidee", "site public", app=app, agent=True, autorisees=["checkout"])["autorise"]
    assert not classement.autorise(checkout, "exploration", "site public", app=app, autorisees=["checkout"])["autorise"]  # exploration : jamais
    # action sensible autorisée par le parcours : plus de confirmation, mais seulement si l'environnement permet le sensible
    assert not classement.autorise(virement, "guidee", "site public", app=app, agent=True, autorisees=["valider le paiement"])["autorise"]
    classement.maj_regles(app=app, environnements={"site public": ["safe", "controlled", "sensitive"]})
    assert classement.autorise(virement, "guidee", "site public", app=app, agent=True, autorisees=["Valider le paiement"])["autorise"]
    assert not classement.autorise(virement, "guidee", "site public", app=app, agent=True)["autorise"]       # sans le parcours : confirmation
    # le cadrage : liste contrôlée, journalisée, lue pour la session du parcours ; la liste rouge sur le chemin en tient compte
    p = pu.enregistrer("", {"nom": "Ajout au panier", "plateforme": "web", "pilote": "ia", "environnement": "site public",
                            "objectif": "Ajouter au panier puis passer au Checkout.", "resultat_attendu": "Paiement affiché.",
                            "actions_autorisees": "checkout, , Checkout\nAdd to bag"})
    assert p["actions_autorisees"] == ["checkout", "Checkout", "Add to bag"] and p["liste_rouge_sur_le_chemin"] == []
    assert pu.actions_autorisees_session({"config": {"parcours": p["id"]}}) == ["checkout", "Checkout", "Add to bag"]
    assert pu.actions_autorisees_session({"config": {}}) == []
    with pytest.raises(ValueError):
        pu.enregistrer(p["id"], {"actions_autorisees": ["x" * 61]})
    pu.enregistrer(p["id"], {"actions_autorisees": ["checkout"]})                    # modification journalisée
    assert any(h.get("champ") == "actions autorisées pendant le Discovery" for h in pu._lire(p["id"])["historique"])


def test_gestes_nommes_redigent_une_etape_je(projet):
    """Libellés de gestes proposés comme des noms (« retrait du produit du panier ») : étape « je … », jamais « je touche
    « retrait … » » ni « le retour au magasin arrive » ; un événement du système reste un événement."""
    from atelier.intelligence import mbt

    lis = lambda l: mbt.action_lisible({"libelle": l, "provenance": "déduit"})  # noqa: E731
    assert lis("retrait du produit du panier") == "je retire le produit du panier"
    assert lis("modification de la quantité du produit") == "je modifie la quantité du produit"
    assert lis("retour au magasin") == "je reviens au magasin" and lis("retour arrière") == "je reviens en arrière"
    assert lis("Ajout d'un bénéficiaire") == "j'ajoute un bénéficiaire"
    assert lis("réponse du facturier") == "la réponse du facturier arrive" and lis("Add to bag") == "je touche « Add to bag »"


def test_geste_qui_reste_sur_l_ecran_dit_son_effet(projet):
    """« Modifier la quantité » laisse sur le panier : l'étape Alors dit l'effet (« la quantité du produit est mise à
    jour »), pas « l'écran Panier s'affiche » ; la question à trancher se lit comme une phrase."""
    from atelier.intelligence import mbt

    cm = mbt.cm
    ded = lambda **k: cm.element("déduit", "agent", "à valider", **k)                # noqa: E731
    m = {"etats": {"E-panier": cm.element("observé", "carte (Discovery)", nom="panier", type="ecran", initial=True, final=False)},
         "actions": {"A-qte": ded(libelle="modification de la quantité du produit", cle="")},
         "conditions": {}, "transitions": {"T-qte": ded(de="E-panier", vers="E-panier", action="A-qte", garde="", issue="")}}
    et = mbt.etapes_lisibles(m, ["E-panier", "E-panier"], ["T-qte"])
    assert [e["texte"] for e in et][1:] == ["je modifie la quantité du produit", "la quantité du produit est mise à jour"]
    q = mbt.points_a_confirmer(m, ["E-panier", "E-panier"], ["T-qte"])[0]["question"]
    assert q == "Sur « Panier », je modifie la quantité du produit : la quantité du produit est mise à jour ?"
    assert mbt.effet_attendu({"libelle": "tap"}, "", m, m["etats"]["E-panier"]).endswith("(à préciser)")


def test_valider_un_bdd_du_parcours_associe_son_jeu_de_donnees(boutique):
    """Un scénario (MBT ou session) qui saisit une donnée sans jeu associé : à la validation, le jeu du parcours est
    associé d'office (environnement « site public » -> fichier data/jdd/site_public.yaml) ; sans parcours, le refus reste."""
    from atelier.discovery import donnees, parcours_utilisateur as pu
    from atelier.generation import bdd, parcours_bdd

    donnees.enregistrer_variable("EMAIL", {"nom": "Adresse e-mail", "type": "email"})
    donnees.definir_valeur("EMAIL", "client.test@example.com")
    donnees.enregistrer_profil("PANIER", ["EMAIL"], "Panier", "profil")
    p = pu.enregistrer("", {"nom": "Ajout au panier", "plateforme": "web", "environnement": "site public", "profil_donnees": "PANIER"})
    m = bdd.creer("mbt_panier")
    m["parcours"] = pu._lire(p["id"])["noeud"]                                       # un scénario MBT porte le nœud du parcours
    m["scenarios"][0]["etapes"] = [bdd._etape("Étant donné", "que je suis sur l'écran Panier"),
                                   bdd._etape("Et", "je renseigne email avec la donnée EMAIL", jdd="email", variable="EMAIL"),
                                   bdd._etape("Quand", "je touche « Checkout »"), bdd._etape("Alors", "l'écran « Paiement » s'affiche")]
    bdd.sauver(m)
    assert parcours_bdd.parcours_du_scenario(m) == p["id"] and donnees._env_du_parcours(p["id"]) == "site_public"
    v = parcours_bdd.valider("mbt_panier")
    assert v["statut"] == "validé" and bdd.charger("mbt_panier")["jdd"] == "PANIER"
    seul = bdd.creer("sans_parcours")
    seul["scenarios"][0]["etapes"] = [bdd._etape("Et", "je renseigne email avec la donnée EMAIL", jdd="email", variable="EMAIL")]
    bdd.sauver(seul)
    with pytest.raises(ValueError):
        parcours_bdd.valider("sans_parcours")


def _inventaire(*noms):
    return {"keywords": {f"k{i}": {"nom": n, "fichier": "resources/pages/boutique.resource", "ligne": i + 1, "doc": ""}
                         for i, n in enumerate(noms)}}


def test_meme_etape_autre_forme_retrouve_son_keyword_sans_decision(projet):
    """Le BDD de session et le MBT écrivent la même action autrement (guillemets, casse, « est affiché » / « s'affiche »,
    nom du champ) : l'étape retrouve le keyword existant, aucune décision n'est demandée. Une vérification d'arrivée n'est
    jamais rapprochée d'un point de départ. Un libellé d'interface entre guillemets n'est pas une donnée littérale."""
    from atelier.generation import bdd, reutilisation as ru

    r = ru.Rapprocheur(_inventaire("l'écran « Fiche produit » s'affiche", "je touche « Add to bag »",
                                   "je renseigne email avec la donnée EMAIL", "que je suis sur l'écran Accueil magasin"))
    for texte, kw in (("l'écran fiche produit est affiché", "l'écran « Fiche produit » s'affiche"), ("je touche add to bag", "je touche « Add to bag »"),
                      ("je renseigne your email address avec la donnée email", "je renseigne email avec la donnée EMAIL")):
        x = r.etape(texte)
        assert x["statut"] == "existant" and x["keyword"] == kw, (texte, x)
    arrivee = r.etape("l'écran « Accueil magasin » s'affiche", "then")
    assert arrivee["statut"] == "à créer" and not arrivee["proches"]                   # pas le keyword de départ
    assert r.etape("que je suis sur l'écran Accueil magasin", "given")["statut"] == "existant"
    assert ru.role("je touche « Checkout »") == "action" and ru.role("l'écran « Panier » s'affiche") == "verification"
    assert not bdd.litteral("je touche « Checkout »") and not bdd.litteral("le message « Solde insuffisant » s'affiche")
    assert bdd.litteral("je saisis le montant « 12,50 DH »") and bdd.litteral("le montant 250 est affiché")


def test_un_bdd_n_est_valide_qu_une_fois_ses_keywords_tranches(projet, monkeypatch):
    """Une étape proche d'un keyword existant, sans décision : la validation du BDD le dit (l'automatisation ne la
    découvrira plus en plein script) ; « Reprendre » ou « Nouveau keyword », puis la validation passe."""
    from atelier.generation import bdd, parcours_bdd, reutilisation as ru

    monkeypatch.setattr(ru, "inventaire", lambda: _inventaire("je valide le virement maintenant"))
    m = bdd.creer("virement")
    m["scenarios"][0]["etapes"] = [bdd._etape("Étant donné", "que je suis sur l'écran Virement"),
                                   bdd._etape("Quand", "je valide le virement"), bdd._etape("Alors", "l'écran « Récapitulatif » s'affiche")]
    bdd.sauver(m)
    proche = next(e for e in bdd.charger("virement")["scenarios"][0]["etapes"] if e["texte"] == "je valide le virement")
    with pytest.raises(ValueError, match="Décisions de keywords"):
        parcours_bdd.valider("virement")
    bdd.modifier_etape("virement", proche["id"], keyword_lie="je valide le virement maintenant")
    assert parcours_bdd.valider("virement")["statut"] == "validé"


def test_les_tests_mbt_d_un_parcours_vont_dans_sa_suite(boutique):
    """Un scénario issu du MBT désigne son parcours par le nœud du Knowledge Graph (« parcours:… ») : il est reconnu
    comme le parcours métier du test (une suite par parcours), comme « PU-… » ou le nom."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import bdd, suites_parcours as sp

    p = pu.enregistrer("", {"nom": "Ajout au panier", "plateforme": "web"})
    noeud = pu._lire(p["id"])["noeud"]
    for voulu in (noeud, p["id"], "Ajout au panier"):
        r = sp.parcours_du_test("mbt_x", {"parcours": voulu})
        assert r and r["id"] == p["id"] and r["choisi"], voulu
    m = bdd.creer("mbt_panier")
    m["parcours"] = noeud
    bdd.sauver(m)
    c = sp.cible(bdd.charger("mbt_panier"), {"fichiers": {}, "tests": {}})
    assert c["parcours"] == "Ajout au panier" and c["chemin"].endswith("ajout_au_panier.robot")


def test_l_execution_en_direct_suit_le_chemin_du_bdd(projet):
    """Run d'un test généré (MBT, Discovery) : chaque étape est située sur l'écran que lui donne son BDD, même si les
    locators du script diffèrent de ceux de la carte ; l'étape « que je suis sur l'écran X » situe aussi le test."""
    from atelier.execution import run_graphe

    s = {"etapes_bdd": {"Panier : checkout": {"je suis sur l'ecran accueil magasin": "ecran:accueil_magasin",
                                              "je touche add to bag": "ecran:fiche_produit", "l'ecran panier s'affiche": "ecran:panier"}}}
    pas = lambda etape: {"test": "Panier : checkout", "etape": etape}  # noqa: E731
    assert run_graphe._ecran_bdd(s, pas("Given que je suis sur l'écran Accueil magasin")) == "ecran:accueil_magasin"
    assert run_graphe._ecran_bdd(s, pas("When je touche « Add to bag »")) == "ecran:fiche_produit"
    assert run_graphe._ecran_bdd(s, pas("Then l'écran « Panier » s'affiche")) == "ecran:panier"
    assert run_graphe._ecran_bdd(s, pas("Initialiser Le Test")) == "" and run_graphe._ecran_bdd(s, {"test": "autre", "etape": "x"}) == ""
    # étape BDD reçue comme keyword (niveau 2, sous l'initialisation) : le nom du keyword situe aussi
    assert run_graphe._ecran_bdd(s, {"test": "Panier : checkout", "etape": "", "nom": "When je touche « Add to bag »"}) == "ecran:fiche_produit"
    assert run_graphe._ecran_bdd(s, {"test": "Panier : checkout", "etape": "", "nom": "fiche_produit.When je touche « Add to bag »"}) == "ecran:fiche_produit"


def test_libelle_autorise_couvre_le_motif_de_liste_rouge_qu_il_contient(boutique):
    """« Shipping & Payment Info » autorisé par le parcours couvre le motif « payment » : plus d'alerte avant le départ,
    et le lien n'est plus bloqué ; « Pay $10.00 » reste interdit."""
    from atelier.discovery import classement, parcours_utilisateur as pu

    app = boutique.app_courante()
    boutique.maj_app(liste_rouge={"textes": ["payment", r"\bpay\b"], "cles": []})
    p = {"app": app, "pilote": "ia", "environnement": "site public", "actions_autorisees": ["Shipping & Payment Info"],
         "objectif": "Ouvrir le lien « Shipping & Payment Info » du pied de page.", "resultat_attendu": "La page s'affiche."}
    assert pu.liste_rouge_sur_le_chemin(p) == []
    assert pu.liste_rouge_sur_le_chemin({**p, "actions_autorisees": []}) == ["payment"]
    lien = {"key": "lien_shipping_payment_info", "type": "lien", "libelle": "Shipping & Payment Info"}
    assert classement.autorise(lien, "guidee", "site public", app=app, agent=True, autorisees=p["actions_autorisees"])["autorise"]
    payer = {"key": "bouton_pay", "type": "bouton", "libelle": "Pay $10.00"}
    assert not classement.autorise(payer, "guidee", "site public", app=app, agent=True, autorisees=p["actions_autorisees"])["autorise"]


def test_web_meme_page_defilee_reste_le_meme_ecran(boutique, monkeypatch):
    """Web : l'accueil vu en haut puis en bas de page (éléments visibles et titre lu différents, même adresse) reste un
    seul écran ; deux adresses différentes restent deux écrans ; une page vide (en chargement) n'en crée aucun."""
    from atelier.discovery import observation

    haut = [_el(f"produit_{i}", f"Produit {i}", "lien") for i in range(18)] + [_el("titre", "Digital Factory", "texte"), _el("bouton_buy", "Buy")]
    bas = [_el(f"produit_{i}", f"Produit {i}", "lien") for i in range(2, 18)] + [_el("titre_2", "Featured Products", "texte"),
                                                                              _el("lien_privacy_policy", "Privacy Policy", "lien"), _el("lien_return_policy", "Return Policy", "lien")]
    a = boutique.observer(haut, "web", "boutique.exemple/")
    b = boutique.observer(bas, "web", "boutique.exemple/")
    assert b["id"] == a["id"] and len(boutique.ecrans()) == 1
    c = boutique.observer(bas, "web", "boutique.exemple/pages/privacy-policy")
    assert c["id"] != a["id"] and len(boutique.ecrans()) == 2
    monkeypatch.setattr(observation, "carte_active", lambda: True)
    monkeypatch.setattr(observation, "hors_application", lambda: "")
    assert observation.observer([]) is None and len(boutique.ecrans()) == 2


def test_geste_d_arrivee_journalise_apres_l_ecran_n_invente_pas_de_retour(boutique):
    """Fil d'un agent : il journalise son clic APRÈS l'écran ouvert ; puis il revient à l'accueil par navigation 19 s plus
    tard. Le clic d'arrivée n'explique pas ce retour : aucune transition « page -> accueil » n'est inventée."""
    from atelier.discovery import ecoute_web, sessions_discovery

    accueil = boutique.observer([_el(f"lien_{i}", f"Lien {i}", "lien") for i in range(6)], "web", "https://boutique.exemple/")["id"]
    page = boutique.observer([_el(f"para_{i}", f"Paragraphe {i}", "texte") for i in range(6)], "web", "https://boutique.exemple/pages/privacy")["id"]
    bas = boutique.observer([_el(f"pied_{i}", f"Pied {i}", "lien") for i in range(6)], "web", "https://boutique.exemple/footer")["id"]
    d = sessions_discovery._d()
    d.mkdir(parents=True, exist_ok=True)
    sid = "DS-20261128-000002"
    (d / f"{sid}.json").write_text('{"id": "%s", "statut": "Terminée", "config": {}}' % sid, "utf-8")
    (d / f"{sid}.jsonl").write_text("\n".join([
        f'{{"date": "2026-11-28T21:01:20+00:00", "type": "ecran", "ecran": "{accueil}"}}',
        f'{{"date": "2026-11-28T21:01:21+00:00", "type": "transition", "de": "{accueil}", "vers": "{page}"}}',
        '{"date": "2026-11-28T21:01:21+00:00", "type": "action", "detail": "tap {\\"locator\\": \\"id=lien_privacy\\"}"}',
        f'{{"date": "2026-11-28T21:01:40+00:00", "type": "ecran", "ecran": "{bas}", "nouveau": true}}',
    ]) + "\n", "utf-8")
    assert ecoute_web._transitions_manquantes([d / f"{sid}.jsonl"]) == []


def test_redaction_des_gestes_proposes_par_l_agent(projet):
    """Libellés de l'agent MBT : « tap sur le lien « X » du footer » -> je touche « X » ; « tap sur un lien du footer » ->
    je touche « un lien du footer » ; « retour arrière du navigateur » -> je reviens en arrière. Les nœuds d'action sans clé
    se distinguent par le nom lu dans leur locator (trois liens ne font jamais une seule action « tap »)."""
    from atelier.discovery import connaissance
    from atelier.intelligence import mbt

    lis = lambda l: mbt.action_lisible({"libelle": l, "provenance": "déduit"})  # noqa: E731
    assert lis("tap sur le lien « politique de retour » du footer") == "je touche « politique de retour »"
    assert lis("tap sur un lien du footer") == "je touche « un lien du footer »"
    assert lis("retour arrière du navigateur") == "je reviens en arrière"
    assert connaissance._nom_du_locator('role=link[name="Return Policy" i] >> nth=-1') == "Return Policy"
    assert connaissance._nom_du_locator("id=foo") == ""


def test_verification_refaite_et_resultat_attendu_d_un_parcours_a_plusieurs_fins(projet):
    """Une vérification refaite avec un autre locator ne s'écrit qu'une fois ; le résultat attendu du cadrage ne s'ajoute
    pas à chaque cas quand le modèle a plusieurs écrans finaux (pied de page : une page par lien), sauf à l'arrivée choisie."""
    from atelier.generation import mbt_bdd

    cm = mbt_bdd.cm
    m = {"etats": {"A": cm.element("observé", "carte", nom="accueil", type="ecran", final=False),
                   "P": cm.element("observé", "carte", nom="privacy", type="ecran", final=True),
                   "R": cm.element("observé", "carte", nom="retour", type="ecran", final=True)}}
    assert mbt_bdd._plusieurs_fins(m)
    m["etats"]["R"]["final"] = False
    assert not mbt_bdd._plusieurs_fins(m)


def test_actions_autorisees_valent_pour_l_automatisation_hors_session(boutique):
    """L'agent automatise les tests du parcours hors session Discovery : les actions autorisées par les parcours de
    l'application valent aussi (le lien « Shipping & Payment Info ») ; un parcours archivé ne compte plus."""
    from atelier.discovery import parcours_utilisateur as pu

    p = pu.enregistrer("", {"nom": "Liens du pied de page", "plateforme": "web", "actions_autorisees": ["Shipping & Payment Info"]})
    pu.enregistrer("", {"nom": "Panier", "plateforme": "web", "actions_autorisees": ["checkout", "Shipping & Payment Info"]})
    assert sorted(pu.actions_autorisees_application()) == ["Shipping & Payment Info", "checkout"]
    pu.archiver(p["id"])
    assert "Shipping & Payment Info" in pu.actions_autorisees_application()           # encore autorisé par « Panier »


def test_meme_phrase_autre_ecran_n_est_pas_un_doublon(projet):
    """« l'écran « Politique retour » s'affiche » face au keyword « l'écran « Politique confidentialite » s'affiche » :
    même phrase, autre écran — pas de décision « doublon ? » à prendre ; une vraie reformulation reste proche."""
    from atelier.generation import reutilisation as ru

    r = ru.Rapprocheur(_inventaire("l'écran « Politique confidentialite » s'affiche",
                                   "« Titre privacy policy » affiche la donnée ATTENDU_TITRE_PRIVACY_POLICY", "Valider Le Virement"))
    assert r.etape("l'écran « Politique retour » s'affiche", "then")["statut"] == "à créer"
    assert r.etape("« Titre return policy » affiche la donnée ATTENDU_TITRE_RETURN_POLICY", "then")["statut"] == "à créer"
    assert r.etape("je valide le virement")["statut"] in ("proche", "existant")
