"""Classeur Excel de la connaissance (Guide, Écrans, Données, Parcours, Règles) : écrit et relu par la bibliothèque
standard, import SANS RÉGRESSION (ajouter ou compléter, jamais supprimer ni vider), aucune valeur de secret. Application
et données fictives."""
import pytest


@pytest.fixture
def boutique(projet):
    from atelier.discovery import carte

    carte.creer_app("Boutique", ["web"], web={"url": "https://boutique.exemple"}, type_="web")
    return carte


def _classeur(onglets: dict) -> bytes:
    """Classeur de test : {onglet: [ligne de titres, lignes…]}."""
    from atelier.discovery import classeur

    return classeur.ecrire_classeur([(nom, classeur._feuille(lignes, [20] * max(len(l) for l in lignes))) for nom, lignes in onglets.items()])


def test_modele_vide_et_relecture(boutique):
    from atelier.discovery import classeur

    f = classeur.lire_feuilles(classeur.exporter())
    assert list(f) == ["Guide", "Écrans", "Données", "Parcours", "Règles"]
    assert f["Écrans"] == [["Nom", "Module", "Repère visible (mobile)", "Activité (Android)", "Adresse (web)", "Titre", "Description"]]
    assert any(l and "Sans risque" in l[0] for l in f["Guide"])
    assert classeur.est_classeur_connaissance(classeur.exporter())
    with pytest.raises(ValueError, match="Aucun onglet rempli"):
        classeur.importer(classeur.exporter())                                   # modèle vide : rien à importer


def test_import_ajoute_ou_complete_sans_rien_effacer(boutique):
    from atelier.discovery import classeur, profil
    from atelier.discovery import parcours_utilisateur as pu

    profil.enregistrer({"ecrans": [{"nom": "Panier", "url": "/cart", "module": "Achat", "titre": "Mon panier"}],
                        "donnees": [{"cle": "EMAIL", "valeur": "client.test@example.com", "description": "E-mail fictif"},
                                    {"cle": "MOT_DE_PASSE", "secret": True}],
                        "regles": [{"texte": "Le panier vide n'a pas de paiement.", "module": "Achat"}]})
    pu.enregistrer("", {"nom": "Payer", "objectif": "Objectif d'origine"})
    contenu = _classeur({
        "Écrans": [["Nom", "Module", "Repère visible (mobile)", "Titre"],
                   ["panier", "", "Total du panier", ""],                          # connu : complété, rien de vidé
                   ["Paiement", "Achat", "Payer maintenant", "Paiement"],          # nouveau
                   ["", "x", "", ""]],                                             # sans nom : ignoré
        "Données": [["Clé", "Valeur", "Secret", "Description"],
                    ["email", "", "", "E-mail de recette"],                        # connu : description complétée, valeur gardée
                    ["mot_de_passe", "valeur-en-clair", "", ""],                   # secret existant : valeur JAMAIS lue
                    ["CODE_OTP", "123456", "oui", "Code de test"]],                # nouveau secret : valeur ignorée
        "Parcours": [["Nom", "Objectif", "Résultat attendu", "Exigences (clés Jira, séparées par des virgules)"],
                     ["Payer", "", "Commande confirmée", ""],
                     ["Rembourser", "Annuler une commande", "Remboursement affiché", ""]],
        "Règles": [["Module", "Écran", "Type", "Énoncé", "Élément ou repère", "Source", "Statut"],
                   ["Achat", "", "règle", "Le panier vide n'a pas de paiement.", "", "", ""],   # doublon : ignoré
                   ["", "Paiement", "message", "Carte refusée : un message s'affiche.", "", "US-9", "supposé"]],
    })
    b = classeur.importer(contenu)
    assert b["ecrans"] == {"ajoutes": 1, "completes": 1}
    assert b["donnees"]["ajoutees"] == 1 and set(b["donnees"]["secrets_ignores"]) == {"MOT_DE_PASSE", "CODE_OTP"}
    assert b["parcours"]["crees"] == ["Rembourser"] and b["parcours"]["completes"] == ["Payer"]
    assert b["regles"] == {"ajoutees": 1, "ignorees": 1}

    p = profil.lire()
    panier = next(e for e in p["ecrans"] if e["nom"] == "Panier")
    assert (panier["url"], panier["module"], panier["titre"], panier["repere"]) == ("/cart", "Achat", "Mon panier", "Total du panier")
    d = {x["cle"]: x for x in p["donnees"]}
    assert d["EMAIL"]["valeur"] == "client.test@example.com" and d["EMAIL"]["description"] == "E-mail de recette"
    assert d["MOT_DE_PASSE"]["secret"] and d["MOT_DE_PASSE"]["valeur"] == "" and d["CODE_OTP"]["secret"] and d["CODE_OTP"]["valeur"] == ""
    assert "valeur-en-clair" not in str(p) and "123456" not in str(p)
    payer = next(x for x in pu.lister() if x["nom"] == "Payer")
    assert pu._lire(payer["id"])["objectif"] == "Objectif d'origine"               # cellule vide : rien de vidé
    regle = next(r for r in p["regles"] if r["texte"].startswith("Carte refusée"))
    # module vide dans le fichier : celui de l'écran (Paiement, module Achat) ; les colonnes ne se décalent pas
    assert (regle["module"], regle["ecran"], regle["type"], regle["statut"]) == ("Achat", "Paiement", "message", "supposé")

    b2 = classeur.importer(contenu)                                                # réimport : rien ne change
    assert b2["ecrans"]["ajoutes"] == 0 and b2["parcours"]["crees"] == [] and b2["regles"]["ajoutees"] == 0


def test_export_actuel_puis_reimport_sans_perte(boutique):
    from atelier.discovery import classeur, profil
    from atelier.discovery import parcours_utilisateur as pu

    profil.enregistrer({"ecrans": [{"nom": "Panier", "url": "/cart"}], "donnees": [{"cle": "MOT_DE_PASSE", "secret": True, "valeur": "x"}],
                        "regles": [{"texte": "Le total est affiché.", "module": "Achat"}]})
    pu.enregistrer("", {"nom": "Payer", "resultat_attendu": "Commande confirmée"})
    contenu = classeur.exporter(actuel=True)
    f = classeur.lire_feuilles(contenu)
    assert f["Données"][1][:3] == ["MOT_DE_PASSE", "", "oui"]                      # jamais de valeur de secret
    assert f["Parcours"][1][0] == "Payer" and f["Règles"][1][3] == "Le total est affiché."
    avant = profil.lire()
    b = classeur.importer(contenu)
    apres = profil.lire()
    assert apres["ecrans"] == avant["ecrans"] and apres["regles"] == avant["regles"] and apres["donnees"] == avant["donnees"]
    assert b["parcours"]["crees"] == [] and b["regles"]["ajoutees"] == 0


def test_routes_telecharger_et_importer_le_classeur(boutique):
    """QAFlow : le classeur se télécharge (vide ou actuel) et s'importe par la route d'import ; un simple tableau de
    règles .xlsx garde son chemin habituel."""
    import base64

    from fastapi.testclient import TestClient

    from atelier.discovery import classeur, profil
    from web_app_loader import charger_app_web

    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200                                           # session de l'interface
    r = c.get("/api/connaissance/modele/classeur")
    assert r.status_code == 200 and "connaissance_modele.xlsx" in r.headers["content-disposition"]
    assert c.get("/api/connaissance/modele/classeur?actuel=true").status_code == 200
    contenu = _classeur({"Écrans": [["Nom", "Module"], ["Accueil", "Général"]]})
    r = c.post("/api/connaissance/importer", json={"nom": "connaissance.xlsx", "base64": base64.b64encode(contenu).decode()})
    assert r.status_code == 200 and r.json()["classeur"]["ecrans"] == {"ajoutes": 1, "completes": 0}
    regles = profil.modele("regles")[1]                                            # tableau de règles seul : chemin habituel
    assert not classeur.est_classeur_connaissance(regles)
    r = c.post("/api/connaissance/importer", json={"nom": "regles.xlsx", "base64": base64.b64encode(regles).decode()})
    assert r.status_code == 200 and "ajoutees" in r.json()


def test_regle_presque_identique_signalee_et_colonne_prouvees(boutique):
    """Un énoncé retouché dans le fichier est une NOUVELLE règle : elle est ajoutée et signalée comme presque identique à
    l'existante (rien n'est fusionné). La colonne « Prouvées » sort à l'export et n'est jamais lue à l'import."""
    from atelier.discovery import classeur, profil

    profil.enregistrer({"regles": [{"texte": "Trois mots de passe faux bloquent l'accès pendant 15 minutes.", "module": "Authentification"}]})
    contenu = _classeur({"Règles": [["Module", "Écran", "Type", "Énoncé", "Élément ou repère", "Source", "Statut", "Prouvées (calculé)"],
                                    ["Authentification", "", "règle", "Trois mots de passe faux bloquent l'accès pendant 30 minutes.", "", "", "", "5/5"],
                                    ["Panier", "", "règle", "Le total est affiché.", "", "", "", "9/9"]]})
    b = classeur.importer(contenu)["regles"]
    assert b["ajoutees"] == 2 and len(b["proches"]) == 1
    assert b["proches"][0]["existante"].endswith("15 minutes.") and b["proches"][0]["nouvelle"].endswith("30 minutes.")
    assert len(profil.lire()["regles"]) == 3                                       # rien de fusionné, rien de retiré
    f = classeur.lire_feuilles(classeur.exporter(actuel=True))
    assert f["Règles"][0][-1] == "Prouvées (calculé)" and all(len(l) <= 8 for l in f["Règles"])
    assert "9/9" not in str(profil.lire())                                         # colonne calculée : jamais importée


def test_regles_observees_du_graphe_dans_l_excel_sans_doublon_au_reimport(boutique, monkeypatch):
    """L'Excel montre les règles comme QAFlow (onglet 2) : celles du profil ET celles du Knowledge Graph (observées en
    Discovery, statut « observé »). Réimportées, ces dernières ne sont pas recopiées dans le profil (déjà connues)."""
    from atelier.discovery import classeur, profil
    from atelier.intelligence import qaflow

    profil.enregistrer({"regles": [{"texte": "Le total est affiché.", "module": "Panier"}]})
    vraie = qaflow.regles_connaissance

    def avec_graphe(app=None):
        v = vraie(app)
        v["regles"] = v["regles"] + [{"id": "g1", "texte": "Password confirmation is required.", "module": "", "ecran": "Register",
                                      "type": "message", "statut": "observé", "source": "", "element": "", "origine": "graphe",
                                      "verifications": [{"statut_affiche": "prouvé"}, {"statut_affiche": "observé"}]}]
        return v

    monkeypatch.setattr(qaflow, "regles_connaissance", avec_graphe)
    f = classeur.lire_feuilles(classeur.exporter(actuel=True))
    obs = next(l for l in f["Règles"][1:] if l[3] == "Password confirmation is required.")
    assert obs[5:8] == ["Discovery", "observé", "1/2"]
    b = classeur.importer(classeur.exporter(actuel=True))["regles"]
    assert b["ajoutees"] == 0 and b["ignorees"] == 2
    assert [r["texte"] for r in profil.lire()["regles"]] == ["Le total est affiché."]   # rien recopié du graphe
