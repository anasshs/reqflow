"""Profil applicatif (cahier docs/APPLICATION_KNOWLEDGE_EVIDENCE.md, incrément 1) : la connaissance déclarée d'une
application nomme les écrans observés, fournit les données de référence, nourrit le contexte de l'agent et se confronte
à l'observation sans jamais l'écraser. Application fictive."""
import pytest


def TC(regles):
    """Texte et rattachement (écran, sinon module) des règles : ce que ces tests vérifient."""
    return [{"texte": r["texte"], "cible": r["cible"]} for r in regles]


def _el(cle, libelle, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id={cle}"]}


@pytest.fixture
def boutique(projet):
    from atelier.discovery import carte

    carte.creer_app("Boutique", ["web"], web={"url": "https://boutique.exemple"}, type_="web")
    return carte


PROFIL = {
    "ecrans": [{"nom": "Panier", "url": "/cart", "titre": "Shopping cart", "module": "Panier"},
               {"nom": "Paiement carte", "url": "https://boutique.exemple/checkout/payment", "titre": "Paiement", "module": "Panier"},
               {"nom": "Politique de retour", "url": "/pages/returns", "module": "Informations"},
               {"nom": "", "url": "/vide"}],                                                   # sans nom : ignoré
    "donnees": [{"cle": "email client", "valeur": "client.test@example.com", "description": "E-mail fictif"},
                {"cle": "MOT_DE_PASSE", "valeur": "jamais-ecrit", "secret": True}],
    "regles": "Le passage au paiement exige au moins un produit.\n\nL'e-mail est obligatoire pour payer.",
    "technique": "Application monopage : le paiement change de page sans recharger l'onglet.",
}


def test_profil_enregistre_normalise_et_donnees_de_reference(boutique):
    from atelier.discovery import donnees, profil

    p = profil.enregistrer(PROFIL)
    assert [e["nom"] for e in p["ecrans"]] == ["Panier", "Paiement carte", "Politique de retour"]
    assert [d["cle"] for d in p["donnees"]] == ["EMAIL_CLIENT", "MOT_DE_PASSE"]
    assert p["donnees"][1]["valeur"] == "" and p["donnees"][1]["secret"]                    # un secret n'est jamais écrit
    assert [r["texte"] for r in p["regles"]] == ["Le passage au paiement exige au moins un produit.", "L'e-mail est obligatoire pour payer."]
    assert "jamais-ecrit" not in (boutique._dir() / "app.yaml").read_text("utf-8")
    assert (donnees._lire("valeurs").get("EMAIL_CLIENT") or {}).get("defaut") == "client.test@example.com"  # ce que l'agent saisira
    assert profil.enregistrer({"technique": "Iframes de paiement."})["ecrans"]               # une section mise à jour, les autres gardées


def test_import_yaml_et_refus_d_un_fichier_sans_section(boutique):
    from atelier.discovery import profil

    p = profil.importer("profil:\n  ecrans:\n    - nom: Accueil\n      url: /\n  regles:\n    - Le panier vide n'a pas de bouton Checkout.\n")
    assert [e["nom"] for e in p["ecrans"]] == ["Accueil"] and TC(p["regles"]) == [{"texte": "Le panier vide n'a pas de bouton Checkout.", "cible": ""}]
    with pytest.raises(ValueError):
        profil.importer("titre: rien d'utile\n")


def test_ecran_observe_prend_le_nom_du_profil(boutique):
    """Un nouvel écran à l'adresse d'un écran attendu prend son nom métier et son module (provenance « profil ») ;
    un écran hors profil reste à nommer ; un nom déjà porté n'est pas repris."""
    from atelier.discovery import profil

    profil.enregistrer(PROFIL)
    panier = boutique.observer([_el(f"ligne_{i}", f"Ligne {i}", "texte") for i in range(6)], "web", "boutique.exemple/cart")
    e = boutique.ecran(panier["id"])
    assert e["nom"] == "panier" and e["module"] == "Panier" and e.get("provenance_nom") == "profil"
    autre = boutique.observer([_el(f"blog_{i}", f"Article {i}", "lien") for i in range(6)], "web", "boutique.exemple/blog")
    assert not boutique.ecran(autre["id"]).get("nom")
    assert profil.ecran_attendu("boutique.exemple/pages/returns/", "", "web")["nom"] == "Politique de retour"
    assert profil.ecran_attendu("boutique.exemple/inconnu", "Shopping cart", "web") is None  # adresse déclarée : le titre seul ne suffit pas


def test_confrontation_confirme_contredit_non_vu_nouveau(boutique):
    """Confrontation des écrans attendus et observés : rien n'est écrasé, la contradiction est signalée."""
    from atelier.discovery import profil

    profil.enregistrer(PROFIL)
    boutique.observer([_el("titre", "Shopping cart", "texte")] + [_el(f"l_{i}", f"Ligne {i}", "texte") for i in range(5)], "web", "boutique.exemple/cart")
    boutique.observer([_el("titre", "Checkout", "texte")] + [_el(f"p_{i}", f"Champ {i}", "champ") for i in range(5)], "web", "boutique.exemple/checkout/payment")
    boutique.observer([_el(f"b_{i}", f"Billet {i}", "lien") for i in range(6)], "web", "boutique.exemple/blog")
    c = profil.confronter()
    # même adresse, titre différent : le titre observé n'est qu'une supposition (le texte du titre n'a pas été capté) —
    # l'écran est confirmé par son adresse, son titre reste à vérifier ; jamais une fausse contradiction
    assert [x["attendu"]["nom"] for x in c["confirmes"]] == ["Panier", "Paiement carte"] and c["contredits"] == []
    assert "Paiement" in c["confirmes"][1]["titre_a_verifier"] and "titre_a_verifier" not in c["confirmes"][0]
    assert [a["nom"] for a in c["non_vus"]] == ["Politique de retour"]
    e = boutique.ecran(c["confirmes"][1]["ecran"]["id"])
    an = profil.proposition_anomalie(PROFIL["ecrans"][1], e)                                   # proposée, jamais créée
    assert an["titre"] == "Écran « Paiement carte » : titre « Checkout » au lieu de « Paiement »" and "À qualifier" in an["texte"]
    assert len(c["nouveaux"]) == 1
    assert [e["titre"] for e in profil.lire()["ecrans"]][1] == "Paiement"                    # la déclaration n'est pas écrasée


def test_extrait_pour_l_agent_et_vue_de_la_page(boutique):
    from atelier.discovery import parcours_utilisateur as pu, profil
    from atelier.intelligence import qaflow

    assert profil.extrait("discovery") == {}                                                  # pas de profil : rien
    profil.enregistrer(PROFIL)
    x = profil.extrait("discovery")
    assert x["provenance"].startswith("déclarée") and [e["nom"] for e in x["ecrans_attendus"]][0] == "Panier"
    assert all("valeur" not in d for d in x["donnees_de_reference"])                          # l'agent saisit par référence
    assert profil.extrait("mbt")["regles"][0].startswith("Le passage au paiement")
    p = pu.enregistrer("", {"nom": "Ajout au panier", "plateforme": "web", "objectif": "Ajouter", "resultat_attendu": "Panier"})
    assert pu.cadre_agent(p["id"])["profil_application"]["ecrans_attendus"]
    v = qaflow.connaissance_application()
    assert v["application"]["nom"] == "Boutique" and v["etapes"]["decrire"] == 4 and v["tests"]["bdd"] == 0


# ---------------------------------------------------------------------------------------------- incrément 2

def test_regle_rattachee_a_un_ecran_ou_un_module(boutique):
    """« Cible : texte » rattache la règle quand la cible est un écran ou un module du profil ; un « : » ordinaire
    garde la phrase entière ; la forme {texte, cible} d'un fichier est acceptée."""
    from atelier.discovery import profil

    p = profil.enregistrer({**PROFIL, "regles": "panier : L'e-mail est obligatoire.\nNote : rien n'est bloqué.\nInformations : titre = libellé du lien."})
    assert TC(p["regles"]) == [{"texte": "L'e-mail est obligatoire.", "cible": "Panier"},
                           {"texte": "Note : rien n'est bloqué.", "cible": ""},
                           {"texte": "titre = libellé du lien.", "cible": "Informations"}]
    p = profil.importer("profil:\n  regles:\n    - texte: Un panier vide n'a pas de Checkout.\n      cible: Panier\n")
    assert TC(p["regles"]) == [{"texte": "Un panier vide n'a pas de Checkout.", "cible": "Panier"}]
    assert profil.ligne_regle(p["regles"][0]) == "Panier : Un panier vide n'a pas de Checkout."
    p = profil.enregistrer({"regles": "Panier : Sur « Paiement carte », je reviens en arrière : on arrive sur « Panier »"})
    assert TC(p["regles"]) == [{"texte": "je reviens en arrière : on arrive sur « Panier »", "cible": "Paiement carte"}]  # l'écran nommé l'emporte


def test_profil_dans_le_knowledge_graph(boutique):
    """Écran attendu observé : déclaration et confrontation ajoutées sans rien écraser ; non vu : nœud déclaré à
    valider ; règle : nœud « regle » déclaré qui concerne son écran ou son module."""
    from atelier.discovery import connaissance, profil
    from atelier.domain.graphe import Graphe

    profil.enregistrer({**PROFIL, "regles": ["Panier : L'e-mail est obligatoire.", "Informations : le titre reprend le lien.", "Tout est en euros."]})
    boutique.observer([_el("titre", "Shopping cart", "texte")] + [_el(f"l_{i}", f"Ligne {i}", "texte") for i in range(5)], "web", "boutique.exemple/cart")
    g = Graphe("connaissance")
    connaissance._depuis_carte(g)
    connaissance._depuis_profil(g)
    panier = g.noeuds["ecran:panier"]
    assert panier.provenance == "observé" and panier.proprietes["confrontation"] == "confirmé" and panier.proprietes["attendu"]["titre"] == "Shopping cart"
    retour = g.noeuds["ecran:politique_de_retour"]
    assert (retour.provenance, retour.statut, retour.proprietes["confrontation"]) == ("déclaré", "à valider", "non vu")
    assert "module:Informations|contient|ecran:politique_de_retour" in g.relations
    regles = {n.proprietes["texte"]: n for n in g.noeuds.values() if n.id.startswith("regle:profil-")}
    assert all(n.provenance == "déclaré" and n.statut == "à valider" for n in regles.values())
    cible = {t: [r.vers for r in g.sortants(n.id) if r.type == "concerne"] for t, n in regles.items()}
    assert cible == {"L'e-mail est obligatoire.": ["ecran:panier"], "le titre reprend le lien.": ["module:Informations"],
                     "Tout est en euros.": ["application:boutique"]}


def test_extrait_filtre_par_parcours_et_maitrise(boutique):
    """Avec un parcours : ses écrans, leurs modules, leurs règles et les règles générales ; ce qui reste à vérifier
    en tête ; un module maîtrisé (tous ses écrans attendus confirmés) n'est donné que par ses noms."""
    from atelier.discovery import parcours_utilisateur as pu, profil

    profil.enregistrer({**PROFIL, "regles": ["Panier : L'e-mail est obligatoire.", "Informations : le titre reprend le lien.", "Tout est en euros."]})
    p = pu.enregistrer("", {"nom": "Payer le panier", "plateforme": "web", "objectif": "Aller du panier au paiement", "resultat_attendu": "Paiement carte"})
    x = profil.extrait("discovery", parcours=p["id"])
    assert x["perimetre"]["modules"] == ["Panier"]
    assert [e["nom"] for e in x["ecrans_attendus"]] == ["Panier", "Paiement carte"] and x["ecrans_attendus"][0]["etat"] == "non vu"
    assert x["regles"] == ["Panier : L'e-mail est obligatoire.", "Tout est en euros."]           # pas la règle du module Informations
    assert len(profil.extrait("discovery")["regles"]) == 3                                       # sans parcours : tout
    boutique.observer([_el("titre", "Shopping cart", "texte")] + [_el(f"l_{i}", f"Ligne {i}", "texte") for i in range(5)], "web", "boutique.exemple/cart")
    boutique.observer([_el("titre", "Paiement", "texte")] + [_el(f"p_{i}", f"Champ {i}", "champ") for i in range(5)], "web", "boutique.exemple/checkout/payment")
    x = profil.extrait("discovery", parcours=p["id"])
    assert x["modules_maitrises"] == {"Panier": ["Paiement carte", "Panier"]} and x["ecrans_attendus"] == []
    assert pu.cadre_agent(p["id"])["profil_application"]["perimetre"]["parcours"] == p["id"]


def test_regle_du_profil_repond_a_une_question_du_mbt(boutique):
    """Une règle écrite comme la question du MBT (« Écran : je touche « X » : on arrive sur « Y » », ou la condition)
    tranche la question d'office : validée par le profil ; un rejet du QA n'est jamais changé."""
    from atelier.discovery import profil
    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt

    profil.enregistrer({**PROFIL, "regles": ["Panier : le panier contient au moins un produit", "Autre chose : sans rapport"]})
    m = {"etats": {"A": {"nom": "Panier"}, "B": {"nom": "Paiement"}}, "actions": {},
         "transitions": {"T": {"de": "A", "vers": "B", "garde": "C1", "provenance": "observé", "validation": "validé"}},
         "conditions": {"C1": cm.element("déduit", "test", libelle="Le panier contient au moins un produit"),
                        "C2": cm.element("déduit", "test", libelle="autre chose")}}
    assert [q["id"] for q in mbt.points_a_confirmer(m, [], ["T"])] == ["C1"]
    assert mbt._confirmer_par_le_profil(m) == ["conditions/C1"]
    assert m["conditions"]["C1"]["valide_par"] == "profil de l'application" and not mbt.points_a_confirmer(m, [], ["T"])
    m["conditions"]["C1"].update(validation="rejeté")
    assert mbt._confirmer_par_le_profil(m) == [] and m["conditions"]["C1"]["validation"] == "rejeté"
    assert mbt._forme_question("Sur « Fiche produit », je touche « Add to bag » : on arrive sur « Panier » ?") \
        == mbt._forme_question("Sur Fiche produit, je touche Add to bag: on arrive sur Panier")


def test_reponse_validee_rejoint_les_regles_du_profil(boutique, monkeypatch):
    """« Oui, c'est la règle » sur une question du MBT : l'élément est validé et la réponse rejoint les règles du profil,
    rattachée à l'écran de départ (une seule fois)."""
    from atelier.discovery import profil
    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt

    profil.enregistrer(PROFIL)
    m = {"id": "M1", "etats": {"A": {"nom": "Panier"}, "B": {"nom": "Paiement carte"}}, "actions": {},
         "transitions": {"T": {"de": "A", "vers": "B", "garde": "C1", "provenance": "déduit", "validation": "à valider", "hypothese": True}},
         "conditions": {"C1": cm.element("déduit", "test", libelle="Le panier contient au moins un produit")}}
    valides = []
    monkeypatch.setattr(cm, "exiger", lambda mid: m)
    monkeypatch.setattr(cm, "valider", lambda mid, c, e, auteur="": valides.append((c, e)) or {"ok": True})
    monkeypatch.setattr(mbt, "application_du_modele", lambda m_: "")
    regle_t = mbt.regle_de_la_reponse(m, "transitions", "T")
    assert regle_t["cible"] == "Panier" and regle_t["texte"].endswith("on arrive sur « Paiement carte »")
    mbt.valider_et_retenir("M1", "conditions", "C1")
    mbt.valider_et_retenir("M1", "conditions", "C1")                                          # pas de doublon
    assert valides == [("conditions", "C1")] * 2
    assert TC(profil.lire()["regles"][2:]) == [{"texte": "Le panier contient au moins un produit", "cible": "Panier"}]
    regle = profil.lire()["regles"][2]                                       # validée par la QA : « validé »
    assert profil.lire()["validations_qa"][regle["id"]]["texte"] == regle["texte"]


# ---------------------------------------------------------------------------------------------- incrément 3

def test_reussites_stables_et_niveau_fiabilise():
    """3 réussites réelles d'affilée APRÈS la dernière modification, scénario et suite validés : fiabilisé ;
    sinon on dit ce qui manque."""
    from atelier.generation import maintenance as mt

    r = [{"statut": "PASS", "fin": "2026-11-28T10:00:00"}, {"statut": "FAIL", "fin": "2026-11-28T11:00:00"}] + \
        [{"statut": "PASS", "fin": f"2026-11-28T1{h}:00:00"} for h in (2, 3, 4)]
    modif = mt._date("2026-11-28T09:00:00")
    assert mt.reussites_stables(r, modif) == 3
    assert mt.reussites_stables(r, mt._date("2026-11-28T13:30:00")) == 1                      # une modification remet à zéro
    b = {"cle": "x", "statut": "validé"}
    c = {"verifie": True, "stable": True, "etat": "Validé", "detail": [{"reussites_stables": 3}]}
    assert mt.niveau(b, None) == "conçu" and mt.niveau(b, {"verifie": False}) == "généré"
    assert mt.niveau(b, c) == "fiabilisé" and mt.manque_pour_fiabiliser(b, c) == []
    c2 = {**c, "stable": False, "etat": "À valider", "detail": [{"reussites_stables": 1}], "runs_requis": 3}
    assert mt.niveau(b, c2) == "exécuté"
    assert mt.manque_pour_fiabiliser(b, c2) == ["2 run(s) réel(s) réussi(s) de plus depuis la dernière modification", "suite à valider par un humain"]
    assert mt.niveau({"statut": "brouillon"}, c) == "exécuté"                                # scénario encore à valider


def test_proposition_qui_cite_une_regle_du_profil_est_validee(boutique):
    """L'agent cite la règle (regle_profil) : la règle déclarée valide l'élément ; une citation inventée le laisse à
    valider ; et les indicateurs comptent ce que le profil a tranché."""
    from atelier.discovery import profil
    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt, qaflow

    profil.enregistrer({**PROFIL, "regles": ["Panier : le client saisit son e-mail dans le panier, avant Checkout."]})
    m = cm.nouveau("parcours", "payer")
    m["etats"] = {"E1": cm.element("observé", "carte", nom="Panier", type="metier", initial=True, final=False)}
    cm.sauver(m, "test")
    r = mbt.deposer_propositions(m["id"], {
        "etats": [{"nom": "Panier avec e-mail", "justification": "règle", "regle_profil": "Panier : le client saisit son e-mail dans le panier, avant Checkout."},
                  {"nom": "Panier bloqué", "justification": "?", "regle_profil": "Panier : règle inventée"}],
        "transitions": [{"de": "Panier", "vers": "Panier avec e-mail", "action": "je saisis l'e-mail",
                         "regle_profil": "le client saisit son e-mail dans le panier, avant Checkout"}]})
    m = cm.charger(m["id"])
    par_nom = {e["nom"]: e for e in m["etats"].values()}
    assert par_nom["Panier avec e-mail"]["valide_par"] == "profil de l'application"
    assert par_nom["Panier bloqué"]["validation"] == "à valider"
    assert len(r["valides_par_le_profil"]) == 2 and all(t["valide_par"] == "profil de l'application" for t in m["transitions"].values())
    ms = qaflow.mesure_connaissance({"contredits": []})
    assert ms["reponses_profil"] == 2 and ms["parcours"][0]["par_le_profil"] == 2                # l'état et la transition



def test_non_rejoint_le_profil_et_tranche_d_office(boutique, monkeypatch):
    """« Non » sur une question du MBT : rejet avec motif ET règle « Non : … » au profil ; la même question, dans un
    autre modèle, est rejetée d'office avec la règle pour motif."""
    from atelier.discovery import profil
    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt

    profil.enregistrer(PROFIL)

    def modele():
        return {"id": "M1", "etats": {"A": {"nom": "Panier vide"}, "B": {"nom": "Paiement carte"}}, "actions": {},
                "transitions": {"T": {"de": "A", "vers": "B", "provenance": "déduit", "validation": "à valider", "hypothese": True}},
                "conditions": {}}
    m = modele()
    rejets = []
    monkeypatch.setattr(cm, "exiger", lambda mid: m)
    monkeypatch.setattr(cm, "rejeter", lambda mid, c, e, motif, auteur="": rejets.append((c, e, motif)) or {"ok": True})
    monkeypatch.setattr(mbt, "application_du_modele", lambda m_: "")
    mbt.rejeter_et_retenir("M1", "transitions", "T", "pas de bouton Checkout sur un panier vide")
    assert rejets == [("transitions", "T", "pas de bouton Checkout sur un panier vide")]
    r = profil.lire()["regles"][-1]
    assert r["cible"] == "Panier vide" and r["texte"].startswith("Non : ")
    autre = modele()
    assert mbt._confirmer_par_le_profil(autre) == ["transitions/T"]
    t = autre["transitions"]["T"]
    assert t["validation"] == "rejeté" and t["rejete_par"] == "profil de l'application" and t["motif_rejet"].startswith("Règle déclarée : Non :")
    assert not mbt.points_a_confirmer(autre, [], ["T"])


def test_citation_d_une_regle_sur_un_element_existant(boutique):
    """L'agent cite une règle sur un élément déjà au modèle : « confirme » le valide, « contredit » le rejette avec la
    règle pour motif ; une décision du QA et une citation inventée ne changent rien."""
    from atelier.discovery import profil
    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt

    profil.enregistrer({**PROFIL, "regles": ["Panier : Un panier vide n'affiche pas de bouton Checkout.", "Panier : l'e-mail est saisi dans le panier."]})
    m = cm.nouveau("parcours", "payer")
    m["etats"] = {"V": cm.element("observé", "carte", nom="Panier vide", type="metier"), "P": cm.element("observé", "carte", nom="Paiement", type="metier"),
                  "E": cm.element("déduit", "ia", nom="Panier avec e-mail", type="metier")}
    m["transitions"] = {"T1": cm.element("déduit", "ia", de="V", vers="P", action="", garde="", issue=""),
                        "T2": {**cm.element("déduit", "ia", de="V", vers="E", action="", garde="", issue=""), "validation": "validé", "valide_par": "qa"}}
    cm.sauver(m, "test")
    mbt.deposer_propositions(m["id"], {"citations": [
        {"element": "transitions/T1", "regle_profil": "Panier : Un panier vide n'affiche pas de bouton Checkout.", "sens": "contredit"},
        {"element": "etats/E", "regle_profil": "Panier : l'e-mail est saisi dans le panier.", "sens": "confirme"},
        {"element": "transitions/T2", "regle_profil": "Panier : Un panier vide n'affiche pas de bouton Checkout.", "sens": "contredit"},
        {"element": "etats/P", "regle_profil": "règle inventée", "sens": "contredit"}]})
    m = cm.charger(m["id"])
    assert m["transitions"]["T1"]["validation"] == "rejeté" and m["transitions"]["T1"]["motif_rejet"].startswith("Règle déclarée : Panier")
    assert m["etats"]["E"]["valide_par"] == "profil de l'application"
    assert m["transitions"]["T2"]["valide_par"] == "qa" and m["etats"]["P"]["validation"] == "validé"


# ---------------------------------------------------------------------------------------------- incrément 5

def test_seuls_les_tests_impactes_par_un_build_sont_a_reprouver(monkeypatch):
    """Un écran modifié par un nouveau build : seuls les tests qui passent par lui (analyse d'impact) sont à reprouver ;
    un run réussi après le changement les reprouve."""
    from atelier.discovery import carte, connaissance
    from atelier.generation import maintenance as mt

    monkeypatch.setattr(carte, "ecrans", lambda *a, **k: [
        {"id": "e1", "nom": "panier", "changements": [{"type": "build", "build": "2.0", "date": "2026-11-29T10:00:00"}]},
        {"id": "e2", "nom": "accueil", "changements": []}])
    monkeypatch.setattr(connaissance, "construire", lambda *a, **k: type("G", (), {"noeuds": {"ecran:panier": 1, "ecran:accueil": 1}})())
    monkeypatch.setattr(connaissance, "analyser_impact", lambda g, nid: {"direct": {"tests_robot":
                        ["test_robot:tests/panier.robot::Ajout"] if nid == "ecran:panier" else []}})
    assert mt.a_reprouver() == {"tests/panier.robot::Ajout": [{"ecran": "panier", "build": "2.0", "date": "2026-11-29T10:00:00"}]}
    b = {"statut": "validé"}
    c = {"verifie": False, "stable": False, "etat": "Validé", "a_reprouver": ["écran « panier » modifié (build 2.0)"], "detail": []}
    assert mt.niveau(b, c) == "à reprouver"
    assert mt.manque_pour_fiabiliser(b, c)[0] == "à reprouver : écran « panier » modifié (build 2.0)"
    assert mt.niveau(b, {**c, "verifie": True, "stable": True}) == "fiabilisé"                  # reprouvé après le changement
    monkeypatch.setattr(carte, "ecrans", lambda *a, **k: [{"id": "e2", "nom": "accueil"}])
    monkeypatch.setattr(connaissance, "construire", lambda *a, **k: (_ for _ in ()).throw(AssertionError("graphe inutile")))
    assert mt.a_reprouver() == {}                                                              # aucun changement : pas de graphe



def test_nombre_de_runs_pour_fiabiliser_reglable(projet):
    """1 run réussi par défaut (fiable tant que le test ne change pas) ; réglable de 1 à 10, tracé."""
    from atelier.generation import maintenance as mt
    from atelier.intelligence import gouvernance

    assert mt.runs_requis() == 1
    v = {"suites": [{"fichier": "a.robot", "etat": "Validé", "tests": [{"id": "a.robot::T", "nom": "T", "bdd": ["k"], "verifie": True,
                                                                         "reussites_stables": 1}]}]}
    assert mt.cycle_bdd(v)["k"]["stable"] and mt.niveau({"statut": "validé"}, mt.cycle_bdd(v)["k"]) == "fiabilisé"
    gouvernance.enregistrer_parametres({"seuils": {**gouvernance.parametres()["seuils"], "runs_fiabilisation": 3}})
    assert mt.runs_requis() == 3
    c = mt.cycle_bdd(v)["k"]
    assert not c["stable"] and mt.besoins_pour_fiabiliser({"statut": "validé"}, c)["runs"] == 2
    import pytest
    with pytest.raises(ValueError):
        gouvernance.enregistrer_parametres({"seuils": {"runs_fiabilisation": 0}})
    assert gouvernance.historique_parametres()[-1]["changements"]["seuils.runs_fiabilisation"] == {"avant": 1, "apres": 3}


# ---------------------------------------------------------------------------------------------- tests fiabilisés exploités

def test_echec_d_un_test_fiabilise_est_un_defaut_probable_de_l_application():
    """Un test fiabilisé et inchangé qui échoue : défaut probable de l'application, même si son élément est introuvable ;
    une panne d'environnement ou de réseau reste en tête."""
    from atelier.execution import echecs

    msg = "Element 'id=checkout' did not match any elements after 10 seconds"
    assert echecs.hypotheses(msg)[0]["categorie"] == "Locator Issue"
    h = echecs.hypotheses(msg, None, {"prouve": {"reussites": 3}})
    assert h[0]["categorie"] == "Application Defect" and "3 réussite(s)" in h[0]["preuves"][0]
    assert echecs.hypotheses("Connection refused: net::ERR_CONNECTION_REFUSED", None, {"prouve": {"reussites": 1}})[0]["categorie"] \
        in ("Network Issue", "Environment Issue")


def test_keywords_et_locators_prouves_par_les_tests_fiabilises(monkeypatch):
    """Les keywords et locators des tests fiabilisés (suite validée, runs réussis) sont « prouvés » ; ceux d'un test non
    validé ne le sont pas."""
    from atelier.execution import depot_robot
    from atelier.generation import maintenance as mt

    inv = {"tests": {"a.robot::A": {}, "b.robot::B": {}}}
    monkeypatch.setattr(depot_robot, "lire_depot", lambda *a, **k: inv)
    monkeypatch.setattr(depot_robot, "dependances_test", lambda i, tid: {"keywords": ["kw_" + tid[0]], "locators": [["ecran", "cle_" + tid[0]]]})
    v = {"suites": [{"fichier": "a.robot", "etat": "Validé", "tests": [{"id": "a.robot::A", "reussites_stables": 1}]},
                    {"fichier": "b.robot", "etat": "À valider", "tests": [{"id": "b.robot::B", "reussites_stables": 5}]}]}
    p = mt.prouves(v)
    assert p["keywords"] == {"kw_a"} and p["locators"] == {("ecran", "cle_a")} and p["tests"] == ["a.robot::A"]


def test_question_de_l_agent_courte_details_au_contexte(projet):
    """Une question trop longue garde sa première phrase ; le reste passe au contexte (affiché replié)."""
    from atelier.integrations import questions_agent as qa

    longue = ("Je remplace le keyword vide « Panier avec e-mail s'affiche » par son implémentation ? Le fichier "
              "resources/pages/panier.resource contient un stub généré ; overwrite=True est nécessaire car l'outil refuse "
              "d'écrire un fichier existant qui contient d'autres keywords.")
    q = qa.poser(longue, "validation", contexte="Erreur de l'outil : fichier existant.", proposition="Implémenter le keyword.")
    assert q["question"] == "Je remplace le keyword vide « Panier avec e-mail s'affiche » par son implémentation ?"
    assert q["contexte"].startswith("Le fichier resources/pages/panier.resource") and q["contexte"].endswith("fichier existant.")
    assert qa.poser("Quel jeu de données pour le panier ?")["question"] == "Quel jeu de données pour le panier ?"


def test_tests_de_la_demande_avec_leur_etat(monkeypatch):
    """L'écran de l'agent montre les tests BDD cités par la demande, avec leur niveau à jour et ce qu'il faut pour
    les rejouer ; une clé voisine (préfixe) n'est pas confondue."""
    from atelier.generation import bdd, maintenance
    from atelier.intelligence import qaflow

    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "mbt_panier_1", "titre": "Panier vide", "statut": "validé"},
                                                {"cle": "mbt_panier_10", "titre": "Autre", "statut": "validé"}])
    monkeypatch.setattr(maintenance, "cycle_bdd", lambda *a, **k: {"mbt_panier_1": {
        "verifie": True, "stable": False, "etat": "À valider", "suites": ["tests/p.robot"],
        "detail": [{"id": "tests/p.robot::Panier vide", "statut": "PASS", "fin": "2026-11-29T01:17:48", "historique": ["FAIL", "PASS"]}]}})
    qaflow._CACHE_TESTS_DEMANDE.clear()
    t = qaflow.tests_de_la_demande("Automatise les tests suivants : mbt_panier_1.")
    assert [x["cle"] for x in t] == ["mbt_panier_1"]
    assert t[0]["niveau"] == "exécuté" and t[0]["tests"] == ["tests/p.robot::Panier vide"] and t[0]["historique"] == ["FAIL", "PASS"]
    assert t[0]["dernier"]["statut"] == "PASS"


def test_tests_impactes_a_rejouer(monkeypatch):
    """Autres tests qui partagent un fichier avec les tests modifiés : ceux dont le dernier run précède la modification
    sont à rejouer ; un test jamais exécuté ou déjà revérifié ne l'est pas."""
    from atelier.generation import maintenance as mt, maintenir

    monkeypatch.setattr(maintenir, "partages", lambda tests: {"fichiers": {}, "autres": {
        "resources/pages/panier.resource": ["s.robot::B", "s.robot::C"], "tests/s.robot": ["s.robot::D"]}})
    v = {"suites": [{"fichier": "s.robot", "etat": "À valider", "tests": [
        {"id": "s.robot::B", "nom": "B", "verifie": False, "dernier": {"statut": "PASS"}},
        {"id": "s.robot::C", "nom": "C", "verifie": True, "dernier": {"statut": "PASS"}},
        {"id": "s.robot::D", "nom": "D", "verifie": False, "dernier": None}]}]}
    r = mt.tests_impactes(["s.robot::A"], v)
    assert [x["nom"] for x in r["a_rejouer"]] == ["B"] and set(r["fichiers"]) == {"resources/pages/panier.resource", "tests/s.robot"}
    assert mt.tests_impactes([], v) == {"fichiers": {}, "a_rejouer": []}


def test_fin_de_demande_signale_les_tests_impactes_non_rejoues(projet, monkeypatch):
    """L'agent termine : le compte rendu dit quels autres tests touchés n'ont pas été rejoués (jamais bloquant)."""
    from atelier.integrations import boite_cursor
    from atelier.intelligence import qaflow

    d = boite_cursor.deposer("Automatiser", "Automatise mbt_panier_1.", [], mode="boite")
    boite_cursor._modifier(d["id"], statut="prise")
    monkeypatch.setattr(boite_cursor, "ecart_existant", lambda d: {"photo": True, "existant_modifie": [], "a_rejouer_par_agent": [],
                        "a_rejouer_par_vous": [{"nom": "Panier vide", "id": "s.robot::B", "raison": "tagué sensible"}]})
    r = boite_cursor.terminer(d["id"], "Test automatisé et vérifié.")
    assert r["tests_impactes_non_rejoues"] == ["Panier vide"]
    fini = next(x for x in boite_cursor._lire() if x["id"] == d["id"])
    assert "à rejouer par vous" in fini["resultat"] and "Panier vide" in fini["resultat"]


def test_ecran_mobile_reconnu_par_son_repere(projet):
    """App mobile à activité unique (Compose) : l'activité ne distingue pas les écrans, le repère visible (texte ou
    identifiant) décide ; iOS sans activité aussi. La confrontation s'en sert."""
    from atelier.discovery import carte, profil

    carte.creer_app("Banque", ["android"], type_="mobile")
    profil.enregistrer({"ecrans": [
        {"nom": "Accueil", "activite": ".MainActivity", "repere": "Mes comptes", "module": "Comptes"},
        {"nom": "Virement", "activite": ".MainActivity", "repere": "btnValiderVirement", "module": "Virements"}]})
    accueil = [{"key": "titre", "libelle": "Mes comptes", "locators": ["id=com.banque:id/titre"]}]
    virement = [{"key": "bouton_valider", "libelle": "Valider", "locators": ["id=com.banque:id/btnValiderVirement"]}]
    assert profil.ecran_attendu(".MainActivity", "", "android", elements=accueil)["nom"] == "Accueil"
    assert profil.ecran_attendu(".MainActivity", "", "android", elements=virement)["nom"] == "Virement"
    assert profil.ecran_attendu(".MainActivity", "", "android", elements=[{"key": "x", "libelle": "Autre", "locators": []}]) is None
    assert not profil.a_le_repere("btnValider", [("b", "Valider", ["id=com.banque:id/btnValiderVirement"])])   # identifiant entier
    e = carte.observer(virement + [{"key": f"c_{i}", "libelle": f"Champ {i}", "locators": [f"id=c{i}"]} for i in range(5)], "android", ".MainActivity")
    assert carte.ecran(e["id"])["nom"] == "virement" and carte.ecran(e["id"])["module"] == "Virements"
    assert [x["attendu"]["nom"] for x in profil.confronter()["confirmes"]] == ["Virement"]


# ---------------------------------------------------------------------------------------------- règles → vérifications → preuves

def test_reprise_de_l_ancien_format_sans_perte(boutique):
    """Les règles {texte, cible} ou en texte seul passent au format étendu : texte d'origine intact, écran et module
    déduits, réponse du MBT typée « comportement », statut « attendu », règle transversale gardée au module."""
    from atelier.discovery import profil

    profil.enregistrer({**PROFIL, "regles": ["Panier : L'e-mail est obligatoire.", "Informations : le titre reprend le lien.",
                                              "Panier : je touche « Ajouter » : on arrive sur « Paiement carte »", "Tout est en euros."]})
    r = {x["texte"]: x for x in profil.lire()["regles"]}
    assert (r["L'e-mail est obligatoire."]["ecran"], r["L'e-mail est obligatoire."]["module"]) == ("Panier", "Panier")
    assert (r["le titre reprend le lien."]["ecran"], r["le titre reprend le lien."]["module"]) == ("", "Informations")   # transverse
    assert r["je touche « Ajouter » : on arrive sur « Paiement carte »"]["type"] == "comportement"
    assert all(x["statut"] == "attendu" and x["id"].startswith("R-") for x in r.values())
    assert r["Tout est en euros."]["cible"] == ""


def _xlsx(lignes):
    import io
    import zipfile

    def cellule(i, v):
        return f'<c r="{"ABCDEFG"[i]}1" t="inlineStr"><is><t>{v}</t></is></c>'
    rows = "".join(f"<row>{''.join(cellule(i, v) for i, v in enumerate(l))}</row>" for l in lignes)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData></worksheet>')
    return b.getvalue()


def test_import_d_un_tableau_csv_ou_excel(boutique):
    """Le tableau à six colonnes s'importe en .csv ou .xlsx : règles ajoutées sans doublon, statut « attendu » par défaut,
    écran inconnu gardé tel quel (jamais inventé), hypothèse lue comme statut « supposé »."""
    from atelier.discovery import profil

    profil.enregistrer(PROFIL)
    csv = ("Module;Écran;Type;Énoncé;Élément ou repère;Source\n"
           "Authentification;Login;Règle métier;Après trois tentatives incorrectes, le compte est bloqué.;Bouton Connexion;Règle existante\n"
           "Panier;Panier;Règle;Le panier vide n'a pas de Checkout.;;US-12\n").encode("utf-8")
    assert profil.importer_tableau("regles.csv", csv) == {"ajoutees": 2, "ignorees": 0}
    assert profil.importer_tableau("regles.csv", csv) == {"ajoutees": 0, "ignorees": 2}                       # pas de doublon
    x = _xlsx([["Module", "Écran", "Type", "Énoncé", "Source", "Statut"],
               ["Authentification", "Login", "Règle", "Le blocage est levé après une durée définie.", "IA", "Hypothèse"]])
    assert profil.importer_tableau("regles.xlsx", x)["ajoutees"] == 1
    r = {x["texte"]: x for x in profil.lire()["regles"]}
    bloque = r["Après trois tentatives incorrectes, le compte est bloqué."]
    assert (bloque["module"], bloque["ecran"], bloque["type"], bloque["statut"], bloque["element"]) == ("Authentification", "Login", "règle", "attendu", "Bouton Connexion")
    assert r["Le blocage est levé après une durée définie."]["statut"] == "supposé"
    with pytest.raises(ValueError, match="Énoncé"):
        profil.importer_tableau("x.csv", "Module;Écran\nA;B\n".encode("utf-8"))


def test_verifications_preuve_obligatoire_et_prouve_calcule(boutique, monkeypatch):
    """Vérifications rangées sous leur règle : « observé » sans preuve reste « supposé », scénario inconnu ignoré, liens
    gardés à la fusion ; PROUVÉ se calcule (scénario lié fiabilisé) ; l'agent ne dépose que pour une règle connue."""
    from atelier.discovery import profil
    from atelier.generation import bdd, maintenance
    from atelier.intelligence import mbt, qaflow

    profil.enregistrer({**PROFIL, "regles": [{"texte": "Après trois tentatives incorrectes, le compte est bloqué.", "module": "Authentification", "ecran": "Login"}]})
    rid = profil.lire()["regles"][0]["id"]
    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "bdd_message", "titre": "Message d'erreur", "statut": "validé"},
                                                {"cle": "bdd_blocage", "titre": "Blocage", "statut": "validé"}])
    v = profil.deposer_verifications(rid, [
        {"texte": "Un message d'erreur apparaît à chaque échec", "statut": "observé", "preuve": "écran Login, message « Identifiants incorrects »",
         "scenarios": ["bdd_message", "bdd_inexistant"]},
        {"texte": "Le compte est bloqué à la 3e tentative", "statut": "observé"}])                       # sans preuve
    assert [x["statut"] for x in v] == ["observé", "supposé"] and v[0]["scenarios"] == ["bdd_message"]
    profil.deposer_verifications(rid, [{"texte": "Un message d'erreur apparaît à chaque échec", "statut": "supposé"}])
    v0 = profil.lire()["verifications"][rid][0]
    assert v0["statut"] == "observé" and v0["scenarios"] == ["bdd_message"]                                # jamais rabaissé, lien gardé
    monkeypatch.setattr(maintenance, "cycle_bdd", lambda *a, **k: {})
    monkeypatch.setattr(maintenance, "niveau", lambda b, c: "fiabilisé" if b["cle"] == "bdd_message" else "conçu")
    monkeypatch.setattr(qaflow, "_regles_du_graphe", lambda app: [])
    r = qaflow.regles_connaissance()["regles"][0]
    assert [x["statut_affiche"] for x in r["verifications"]] == ["prouvé", "supposé"] and r["a_verifier"] == 1
    assert r["statut_affiche"] == "attendu"                                                               # pas tout prouvé
    d = mbt._deposer_verifications([{"regle": rid, "texte": "Le blocage est levé après une durée définie", "statut": "supposé"},
                                    {"regle": "R-inconnue", "texte": "x"}], "test")
    assert d == {"deposees": 1, "constats": 0, "ignorees": 1} and len(profil.lire()["verifications"][rid]) == 3


def test_la_qa_valide_une_regle_observee_sans_run(boutique, monkeypatch):
    """La QA a vu la règle fonctionner : elle la valide d'un geste (« validé », pas « prouvé »), la validation résiste à un
    nouvel enregistrement du profil, un énoncé modifié la rend « à revalider », et elle se retire."""
    from atelier.discovery import profil
    from atelier.generation import bdd, maintenance
    from atelier.intelligence import qaflow

    profil.enregistrer({**PROFIL, "regles": [{"texte": "Le panier vide n'a pas de Checkout.", "ecran": "Panier", "statut": "observé"},
                                             {"texte": "Le total inclut la TVA.", "ecran": "Panier"}]})
    ids = {r["texte"]: r["id"] for r in profil.lire()["regles"]}
    monkeypatch.setattr(bdd, "lister", lambda: [])
    monkeypatch.setattr(maintenance, "cycle_bdd", lambda *a, **k: {})
    monkeypatch.setattr(qaflow, "_regles_du_graphe", lambda app: [])
    regle = lambda t: next(r for r in qaflow.regles_connaissance()["regles"] if r["texte"] == t)  # noqa: E731
    vide = "Le panier vide n'a pas de Checkout."
    assert regle(vide)["a_valider"] and regle(vide)["statut_affiche"] == "observé"
    profil.valider_regles([{"id": ids[vide], "texte": vide}], par="QA")
    r = regle(vide)
    assert r["statut_affiche"] == "validé" and r["validation_qa"]["par"] == "QA" and not r["a_valider"]
    assert qaflow.regles_connaissance()["compte"]["valide"] == 1
    profil.enregistrer({"technique": "application monopage"})                                     # autre section enregistrée
    assert regle(vide)["statut_affiche"] == "validé"                                              # la validation reste
    profil.enregistrer_regle({"id": ids[vide], "texte": "Le panier vide n'a aucun bouton Checkout.", "ecran": "Panier", "statut": "observé"})
    r = regle("Le panier vide n'a aucun bouton Checkout.")
    assert r["a_revalider"] and r["statut_affiche"] == "observé"                                  # énoncé changé : à revalider
    profil.valider_regles([{"id": r["id"], "texte": r["texte"]}], valider=False)
    assert not regle("Le panier vide n'a aucun bouton Checkout.")["a_revalider"]
    with pytest.raises(ValueError, match="Aucune règle"):
        profil.valider_regles([])


def test_lien_propose_par_l_agent_ne_prouve_rien_avant_confirmation(boutique, monkeypatch):
    """Un scénario cité par l'agent est un lien PROPOSÉ : la vérification n'est pas prouvée tant que le QA ne l'a pas
    confirmé ; confirmé, il compte ; écarté, il disparaît."""
    from atelier.discovery import profil
    from atelier.generation import bdd, maintenance
    from atelier.intelligence import mbt, qaflow

    profil.enregistrer({**PROFIL, "regles": [{"texte": "Le panier vide n'a pas de Checkout.", "ecran": "Panier"}]})
    rid = profil.lire()["regles"][0]["id"]
    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "bdd_vide", "titre": "Panier vide", "statut": "validé"},
                                                {"cle": "bdd_autre", "titre": "Autre", "statut": "validé"}])
    monkeypatch.setattr(maintenance, "cycle_bdd", lambda *a, **k: {})
    monkeypatch.setattr(maintenance, "niveau", lambda b, c: "fiabilisé")
    monkeypatch.setattr(qaflow, "_regles_du_graphe", lambda app: [])
    mbt._deposer_verifications([{"regle": rid, "texte": "Pas de Checkout sur un panier vide", "statut": "supposé",
                                 "scenarios": ["bdd_vide", "bdd_autre"]}], "test")
    v = profil.lire()["verifications"][rid][0]
    assert v["scenarios"] == [] and v["proposes"] == ["bdd_vide", "bdd_autre"]
    assert qaflow.regles_connaissance()["regles"][0]["verifications"][0]["statut_affiche"] == "supposé"   # rien de prouvé
    profil.lier_scenario(rid, v["id"], "bdd_vide")                                                       # le QA confirme
    profil.lier_scenario(rid, v["id"], "bdd_autre", lier=False)                                          # et écarte l'autre
    v = profil.lire()["verifications"][rid][0]
    assert v["scenarios"] == ["bdd_vide"] and v["proposes"] == []
    assert qaflow.regles_connaissance()["regles"][0]["verifications"][0]["statut_affiche"] == "prouvé"


def test_nouvelle_decoupe_de_l_agent_remplace_l_ancienne(boutique, monkeypatch):
    """L'agent redépose une découpe plus fine : elle remplace sa découpe précédente ; ce qui a été observé (avec preuve)
    ou lié par le QA reste ; les données de référence citées sont gardées."""
    from atelier.discovery import profil
    from atelier.generation import bdd

    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "bdd_login", "titre": "Login", "statut": "validé"}])
    profil.enregistrer({**PROFIL, "regles": [{"texte": "Un utilisateur bloqué ne peut pas accéder.", "module": "Authentification"}]})
    rid = profil.lire()["regles"][0]["id"]
    profil.deposer_verifications(rid, [{"texte": "Un utilisateur bloqué n'accède pas", "statut": "supposé"},
                                       {"texte": "L'écran de connexion s'affiche", "statut": "observé", "preuve": "écran Login vu"}],
                                 source="agent MBT", par_agent=True)
    profil.deposer_verifications(rid, [{"texte": "La connexion d'un utilisateur bloqué est refusée", "statut": "supposé", "donnees": ["LOCKED_USERNAME", "password"]},
                                       {"texte": "Un message d'erreur s'affiche", "statut": "supposé"},
                                       {"texte": "Le catalogue n'est pas accessible", "statut": "supposé"}],
                                 source="agent MBT", par_agent=True)
    v = profil.lire()["verifications"][rid]
    assert [x["texte"] for x in v] == ["L'écran de connexion s'affiche", "La connexion d'un utilisateur bloqué est refusée",
                                       "Un message d'erreur s'affiche", "Le catalogue n'est pas accessible"]   # la grossière est partie
    assert v[1]["donnees"] == ["LOCKED_USERNAME", "PASSWORD"]


def test_explorer_ce_qui_reste_a_verifier(boutique, monkeypatch):
    """L'exploration part sur le MÊME parcours : son objectif liste les vérifications supposées (avec leurs données) et
    les règles pas encore découpées ; rien à vérifier → refus clair ; en « Je navigue », c'est l'IA qui explore."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor
    from atelier.intelligence import qaflow

    p = pu.enregistrer("", {"nom": "Commande", "plateforme": "web", "pilote": "ia", "objectif": "Commander", "resultat_attendu": "Confirmation"})
    regles = [{"id": "R-1", "ecran": "Login", "module": "Authentification", "texte": "Un utilisateur bloqué ne peut pas accéder.",
               "verifications": [{"id": "V-1", "texte": "Un message d'erreur s'affiche", "statut_affiche": "supposé", "donnees": ["LOCKED_USERNAME"]},
                                 {"id": "V-2", "texte": "L'écran Login s'affiche", "statut_affiche": "observé"}]},
              {"id": "R-2", "ecran": "", "module": "Navigation", "texte": "On peut se déconnecter.", "verifications": []}]
    monkeypatch.setattr(qaflow, "regles_du_parcours", lambda pid: regles)
    deposes = []
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, attendus, ecran="": deposes.append((titre, texte)) or {"id": "DC-x"})
    r = qaflow.explorer_a_verifier(p["id"])
    assert r["verifications"] == 2 and deposes[0][0].startswith("Explorer ce qui reste à vérifier")
    texte = deposes[0][1]
    assert "- [R-1 | V-1] [Login] Un message d'erreur s'affiche (données : LOCKED_USERNAME)" in texte and "L'écran Login s'affiche" not in texte
    assert '"id": "<V-…>"' in texte and "mbt_deposer_propositions" in texte                     # chaque constat est déposé
    assert "- [Navigation] On peut se déconnecter. (règle pas encore découpée)" in texte and "{{var:CLE}}" in texte
    monkeypatch.setattr(qaflow, "regles_du_parcours", lambda pid: [{**regles[0], "verifications": [regles[0]["verifications"][1]]}])
    with pytest.raises(ValueError, match="Rien à vérifier"):
        qaflow.explorer_a_verifier(p["id"])


def test_message_capte_sans_ses_voisins():
    """Un message nouveau est nettoyé des textes voisins que la capture lui colle : bouton de l'écran, bloc d'aide déjà
    affiché avant l'action ; le message seul devient la règle proposée."""
    from atelier.discovery import comportements as c

    avant = [{"key": "aide", "type": "texte", "libelle": "Accepted usernames are: standard_user locked_out_user"},
             {"key": "login", "type": "bouton", "libelle": "Login"}]
    apres = avant + [{"key": "err", "type": "texte", "libelle": "Epic sadface: Username is required Accepted usernames are: standard_user locked_out_user"},
                     {"key": "cancel", "type": "bouton", "libelle": "Cancel"}]
    msgs = [x["detail"] for x in c.comparer(avant, apres, "Login") if x["type"] == "message"]
    assert "Epic sadface: Username is required" in msgs and not any("Accepted usernames" in m and "sadface" in m for m in msgs)
    assert c.nettoyer_message("Error: First Name is required Cancel", ["Cancel", "X"]) == "Error: First Name is required"


def test_regle_proposee_rattachee_a_la_regle_du_cahier():
    """Une règle proposée (Discovery, agent) qui redit une règle du cahier lui est rattachée (même écran, mots qui
    comptent en commun, ou équivalence posée par l'agent) ; une règle voisine mais différente reste à part."""
    from atelier.intelligence import qaflow

    cahier = [{"id": "R-1", "texte": "L'accès est refusé lorsque les identifiants sont incorrects.", "ecran": "Login"},
              {"id": "R-2", "texte": "Une confirmation est affichée après validation de la commande.", "ecran": "Complete"},
              {"id": "R-3", "texte": "Un utilisateur bloqué ne peut pas accéder à l'application.", "ecran": "Login"}]
    prop = [{"id": "regle:a", "texte": "Accès refusé si identifiants incorrects", "ecran": "Login", "source": "Discovery", "statut": "observé"},
            {"id": "regle:b", "texte": "Le panier est vidé après confirmation de la commande", "ecran": "Complete", "source": "Claude", "statut": "supposé"},
            {"id": "regle:c", "texte": "Un utilisateur bloqué ne peut pas se connecter", "ecran": "", "source": "Claude", "statut": "supposé"}]
    l = qaflow._rattacher_equivalentes([dict(r) for r in cahier], [dict(x) for x in prop], {"regle:c": "R-3"})
    assert [r["id"] for r in l] == ["R-1", "R-2", "R-3", "regle:b"]                      # le panier vidé reste à part
    assert l[0]["ids_rattaches"] == ["regle:a"] and l[2]["ids_rattaches"] == ["regle:c"]   # évidente / posée par l'agent



def test_constat_de_session_depose_sur_sa_verification(boutique, monkeypatch):
    """Un constat de session (id de la vérification connu) met à jour CETTE vérification — statut, preuve, écart — sans
    toucher à la découpe ; sans preuve il reste « supposé » ; un « observé » n'est pas rabaissé."""
    from atelier.discovery import profil
    from atelier.generation import bdd
    from atelier.intelligence import mbt, qaflow

    monkeypatch.setattr(bdd, "lister", lambda: [])
    monkeypatch.setattr(qaflow, "_regles_du_graphe", lambda app: [])
    profil.enregistrer({**PROFIL, "regles": [{"texte": "Un utilisateur bloqué ne peut pas accéder.", "module": "Authentification"}]})
    rid = profil.lire()["regles"][0]["id"]
    v = profil.deposer_verifications(rid, [{"texte": "La connexion est refusée", "statut": "supposé"},
                                           {"texte": "Un message s'affiche", "statut": "supposé"}], source="agent MBT", par_agent=True)
    r = mbt._deposer_verifications([{"regle": rid, "id": v[1]["id"], "statut": "observé", "preuve": "Login : « Sorry, this user has been locked out. »"},
                                    {"regle": rid, "id": v[0]["id"], "statut": "observé"}], "exploration")
    assert r == {"deposees": 0, "constats": 2, "ignorees": 0}
    apres = {x["id"]: x for x in profil.lire()["verifications"][rid]}
    assert len(apres) == 2                                                                      # la découpe n'a pas bougé
    assert apres[v[1]["id"]]["statut"] == "observé" and "locked out" in apres[v[1]["id"]]["preuve"]
    assert apres[v[0]["id"]]["statut"] == "supposé"                                              # sans preuve : supposé
    profil.observer_verification(rid, v[1]["id"], "supposé")
    assert profil.lire()["verifications"][rid][1]["statut"] == "observé"                         # jamais rabaissé


def test_meme_etape_quelle_que_soit_sa_formulation(boutique):
    """Une donnée citée par sa description ou par sa clé, « je clique sur le lien X » / « je touche « X » » : même
    étape, même keyword — pas une décision à demander au QA."""
    from atelier.discovery import profil
    from atelier.generation import reutilisation as r

    profil.enregistrer({**PROFIL, "donnees": [{"cle": "FIRST_NAME", "valeur": "Jean", "description": "Prénom fictif"}]})
    r._NOMS_DONNEES.clear()
    assert r.forme("je renseigne customer.firstname avec la donnée FIRST_NAME") == \
        r.forme("je renseigne customer.firstname avec la donnée Prénom fictif")
    assert r.forme("je clique sur le lien Register") == r.forme("je touche « Register »")
    assert r.forme("je renseigne x avec la donnée FIRST_NAME") != r.forme("je renseigne x avec la donnée LAST_NAME")


def test_cas_d_erreur_genere_depuis_la_connaissance(monkeypatch):
    """Le chemin vers un état d'erreur reprend ce que la connaissance sait : la donnée qui provoque l'erreur remplace la
    donnée valide (tapée là pendant une session), le champ laissé vide, et le message réellement observé."""
    from atelier.generation import mbt_bdd

    verifs = [{"texte": "Confirmation différente du mot de passe : inscription refusée", "donnees": ["PASSWORD", "WRONG_CONFIRM"]},
              {"texte": "Confirmation différente : le message « Passwords did not match. » s'affiche", "donnees": ["PASSWORD", "WRONG_CONFIRM"]},
              {"texte": "Inscription avec prénom vide refusée : on reste sur register", "donnees": ["LAST_NAME"]}]
    nominales = {"FIRST_NAME": "css=#first", "PASSWORD": "css=#pwd"}
    d = mbt_bdd.declencheur_erreur("Inscription refusée - confirmation différente du mot de passe", nominales,
                                   {"WRONG_CONFIRM": "id=repeatedPassword"}, verifs)
    assert d["saisies"] == {"id=repeatedPassword": "WRONG_CONFIRM"} and d["message"] == "Passwords did not match."
    monkeypatch.setattr(mbt_bdd, "_noms_variables", lambda: {"FIRST_NAME": "Prénom fictif FIRST_NAME", "PASSWORD": "Mot de passe PASSWORD"})
    d = mbt_bdd.declencheur_erreur("Inscription refusée - champ obligatoire manquant", nominales, {}, verifs)
    assert d["vider"] == {"css=#first": "FIRST_NAME"}                                          # « prénom vide » → FIRST_NAME
    assert mbt_bdd.declencheur_erreur("Écran d'accueil affiché", nominales, {}, verifs) == {}


def test_connaissance_versionnee_et_impact_des_releases(boutique, monkeypatch):
    """Une version figée garde la connaissance d'alors ; une release propose les règles à revérifier (proposition),
    et seul le QA les marque ; levée explicite."""
    from atelier.discovery import profil
    from atelier.intelligence import connaissance_version as cv
    from atelier.intelligence import releases

    profil.enregistrer({"regles": [
        {"id": "R-paiement", "texte": "Le paiement par carte affiche la confirmation de commande"},
        {"id": "R-profil", "texte": "La page profil affiche le nom du client"}]})
    s = cv.figer("2.4.0")
    assert s["version"] == "2.4.0" and s["regles"] == 2
    monkeypatch.setattr(releases, "obtenir", lambda rid: {"version": "2.5.0", "evolutions": [
        {"id": "E1", "texte": "Le paiement par carte affiche désormais une confirmation de commande détaillée"}]})
    p = cv.proposer("REL-x")
    assert [x["regle"] for x in p["propositions"]] == ["R-paiement"]        # proposé, pas appliqué
    assert cv.versions()["a_revoir"] == []
    v = cv.revoir(["R-paiement"], "2.5.0", "REL-x", "confirmation détaillée")
    assert v["a_revoir"][0]["regle"] == "R-paiement" and v["a_revoir"][0]["version"] == "2.5.0"
    with pytest.raises(KeyError):
        cv.revoir(["R-inconnue"], "2.5.0", "REL-x")
    assert cv.lever("R-paiement")["a_revoir"] == []
    assert cv.versions()["versions"][0]["version"] == "2.4.0"


def test_liens_scenario_verification_proposes_puis_confirmes_ou_ecartes(boutique, monkeypatch):
    """L'atelier propose les liens entre un scénario et les vérifications qu'il couvre (message vérifié, donnée
    déclenchante) ; une proposition ne prouve rien ; le QA confirme ou écarte ; un lien écarté n'est pas reproposé."""
    from atelier.discovery import profil
    from atelier.generation import bdd, liens_verifications as lv

    profil.enregistrer({"regles": [{"id": "R-conf", "texte": "La confirmation doit être identique au mot de passe"}]})
    profil.deposer_verifications("R-conf", [
        {"id": "V-msg", "texte": "Confirmation différente : message « Passwords did not match. » sous Confirm", "statut": "observé", "preuve": "vu"},
        {"id": "V-don", "texte": "Confirmation différente : inscription refusée", "donnees": ["WRONG_CONFIRM"]},
        {"id": "V-autre", "texte": "Le prénom est obligatoire : message « First name is required. »"}])
    etape = lambda mot, texte, var="": {"mot": mot, "texte": texte, "variable": var}  # noqa: E731
    scenarios = {
        "refus": [etape("Et", "je renseigne repeatedpassword avec la donnée WRONG_CONFIRM", "WRONG_CONFIRM"),
                  etape("Alors", "le message « Passwords did not match. » s'affiche")],
        "nominal": [etape("Et", "je renseigne customer.firstname avec la donnée FIRST_NAME", "FIRST_NAME")],
        "autre1": [etape("Et", "je renseigne customer.firstname avec la donnée FIRST_NAME", "FIRST_NAME")],
        "autre2": [etape("Et", "je renseigne customer.firstname avec la donnée FIRST_NAME", "FIRST_NAME")]}
    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": k} for k in scenarios])
    monkeypatch.setattr(bdd, "charger", lambda cle: {"scenarios": [{"etapes": scenarios[cle]}]} if cle in scenarios else None)
    c = lv.candidats()
    assert {(x["verification"], x["scenario"]) for x in c} == {("V-msg", "refus"), ("V-don", "refus")}
    assert lv.proposer() == {"proposes": 2, "deja": 0, "ecartes": 0}
    v = {x["id"]: x for x in profil.lire()["verifications"]["R-conf"]}
    assert v["V-msg"]["proposes"] == ["refus"] and v["V-msg"]["scenarios"] == []      # proposé, pas confirmé : rien n'est prouvé
    assert lv.proposer()["deja"] == 2                                                # relancé : pas de doublon
    profil.lier_scenario("R-conf", "V-msg", "refus", True)                           # le QA confirme
    profil.lier_scenario("R-conf", "V-don", "refus", False)                          # le QA écarte
    assert lv.proposer() == {"proposes": 0, "deja": 1, "ecartes": 1}                 # l'écarté n'est pas reproposé
    v = {x["id"]: x for x in profil.lire()["verifications"]["R-conf"]}
    assert v["V-msg"]["scenarios"] == ["refus"] and v["V-don"]["proposes"] == [] and v["V-don"]["ecartes"] == ["refus"]


def test_import_excel_cellule_vide_sans_decalage(boutique):
    """Excel n'écrit pas les cellules vides : une règle sans écran garde son type, son énoncé et sa source à leur place."""
    import io
    import zipfile

    from atelier.discovery import profil

    profil.enregistrer(PROFIL)
    rows = ('<row><c r="A1" t="inlineStr"><is><t>Module</t></is></c><c r="B1" t="inlineStr"><is><t>Écran</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>Type</t></is></c><c r="D1" t="inlineStr"><is><t>Énoncé</t></is></c>'
            '<c r="E1" t="inlineStr"><is><t>Source</t></is></c></row>'
            '<row><c r="A2" t="inlineStr"><is><t>Panier</t></is></c>'                      # B2 (écran) absente : cellule vide
            '<c r="C2" t="inlineStr"><is><t>technique</t></is></c><c r="D2" t="inlineStr"><is><t>Chargement à chaque ajout.</t></is></c>'
            '<c r="E2" t="inlineStr"><is><t>équipe</t></is></c></row>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData></worksheet>')
    assert profil.importer_tableau("regles.xlsx", b.getvalue())["ajoutees"] == 1
    r = next(x for x in profil.lire()["regles"] if x["texte"] == "Chargement à chaque ajout.")
    assert (r["module"], r["ecran"], r["type"], r["source"]) == ("Panier", "", "technique", "équipe")


def test_modeles_a_remplir_hors_atelier(boutique):
    """Gabarits téléchargeables (Connaissance) : profil YAML et tableau des règles (Excel avec onglet Guide, CSV), lus
    par l'import tels quels ; le profil ACTUEL sort sans ses règles (elles seraient écrasées) ni valeur de secret, et
    son réimport ne perd rien."""
    import yaml

    from atelier.discovery import profil

    nom, brut, type_ = profil.modele("profil")
    gabarit = yaml.safe_load(brut.decode("utf-8"))
    assert nom.endswith(".yaml") and {"ecrans", "donnees", "regles", "technique"} <= set(gabarit)
    assert "OÙ METTRE CE FICHIER" in brut.decode("utf-8")
    nom, brut, _ = profil.modele("regles")
    lignes = profil._lignes_tableau(nom, brut)
    assert lignes[0][:4] == ["Module", "Écran", "Type", "Énoncé"] and len(lignes) > 2   # premier onglet : les règles
    assert profil._lignes_tableau("x.csv", profil.modele("regles-csv")[1])[0][3] == "Énoncé"
    with pytest.raises(KeyError):
        profil.modele("inconnu")

    profil.enregistrer({**PROFIL, "donnees": [{"cle": "MOT_DE_PASSE", "secret": True, "valeur": "jamais"}, {"cle": "VILLE", "valeur": "Paris"}],
                        "regles": [{"texte": "Le panier vide n'a pas de Checkout.", "module": "Panier", "statut": "observé", "source": "US-12"}]})
    nom, brut, _ = profil.modele("profil", actuel=True)
    texte = brut.decode("utf-8")
    actuel = yaml.safe_load(texte)
    assert nom.startswith("profil_") and "PROFIL ACTUEL" in texte and "regles" not in actuel and "jamais" not in texte
    assert {"cle": "MOT_DE_PASSE", "secret": True} in actuel["donnees"]
    avant = profil.lire()
    profil.importer(texte)                                                         # complété puis réimporté : rien n'est perdu
    apres = profil.lire()
    assert apres["regles"] == avant["regles"] and apres["ecrans"] == avant["ecrans"]
    assert [d["cle"] for d in apres["donnees"]] == [d["cle"] for d in avant["donnees"]]


def test_parcours_du_yaml_crees_ou_completes_sans_regression(boutique):
    """Section « parcours » du YAML : un parcours inconnu est créé ; un parcours connu n'est que complété (champ vide sans
    effet, exigence jamais retirée, nom / sessions / écrans / statut inchangés) ; rien n'est supprimé ; un import répété ne
    réécrit rien ; un YAML sans parcours se comporte comme avant ; le profil actuel exporté reprend les parcours."""
    import yaml

    from atelier.discovery import parcours_utilisateur as pu
    from atelier.discovery import profil
    from atelier.intelligence import patrimoine_xray

    patrimoine_xray.enregistrer({"projet": "DEMO", "exigences": [{"cle": "DEMO-1", "type": "user_story", "resume": "Payer"},
                                                                  {"cle": "DEMO-2", "type": "user_story", "resume": "Rembourser"}],
                                 "tests": []}, "test")
    existant = pu.enregistrer("", {"nom": "Payer son panier", "objectif": "Objectif d'origine", "resultat_attendu": "Commande confirmée",
                                   "exigences": ["DEMO-1"]})
    brut = pu._lire(existant["id"])
    brut["sessions"], brut["ecrans"] = ["DS-1"], [{"id": "e_1", "lien": "validé"}]
    pu._ecrire(brut)
    autre = pu.enregistrer("", {"nom": "Parcours hors fichier"})

    r = profil.importer(yaml.safe_dump({"parcours": [
        {"nom": "payer son panier", "objectif": "", "point_depart": "Panier rempli", "exigences": ["DEMO-2"]},  # connu (casse)
        {"nom": "Rembourser", "objectif": "Annuler une commande", "resultat_attendu": "Remboursement affiché"},  # nouveau
        {"nom": "Exigence inconnue", "exigences": ["NOPE-9"]},                                                    # en erreur
        {"objectif": "sans nom"}]}, allow_unicode=True))
    pi = r["parcours_importes"]
    assert pi["crees"] == ["Rembourser"] and pi["completes"] == ["payer son panier"] and len(pi["erreurs"]) == 2
    p = pu._lire(existant["id"])
    assert p["nom"] == "Payer son panier" and p["objectif"] == "Objectif d'origine"                # vide : rien n'est vidé
    assert p["point_depart"] == "Panier rempli" and p["resultat_attendu"] == "Commande confirmée"
    assert p["exigences"] == ["DEMO-1", "DEMO-2"]                                                 # ajout, jamais retrait
    assert p["sessions"] == ["DS-1"] and p["ecrans"] == [{"id": "e_1", "lien": "validé"}]          # déroulés intacts
    assert pu._lire(autre["id"])["nom"] == "Parcours hors fichier"                                # absent du fichier : gardé
    assert "Exigence inconnue" not in {x["nom"] for x in pu.lister()}

    r = profil.importer(yaml.safe_dump({"parcours": [{"nom": "Payer son panier", "point_depart": "Panier rempli"}]}, allow_unicode=True))
    assert r["parcours_importes"]["inchanges"] == ["Payer son panier"]                            # identique : pas réécrit

    profil.enregistrer(PROFIL)
    avant = profil.lire()
    r = profil.importer(yaml.safe_dump({"technique": "Autre technique"}, allow_unicode=True))      # sans parcours : comme avant
    assert "parcours_importes" not in r and r["technique"] == "Autre technique" and r["ecrans"] == avant["ecrans"]

    nom, brut_yaml, _ = profil.modele("profil", actuel=True)
    exporte = yaml.safe_load(brut_yaml.decode("utf-8"))
    assert {x["nom"] for x in exporte["parcours"]} >= {"Payer son panier", "Rembourser", "Parcours hors fichier"}
    assert "OÙ METTRE CE FICHIER" in brut_yaml.decode("utf-8")                                   # le guide entier, plus coupé
    assert profil.importer(brut_yaml.decode("utf-8"))["parcours_importes"]["crees"] == []         # réimport : rien de créé
