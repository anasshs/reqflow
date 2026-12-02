"""Refus dans un cas MBT : variantes « champ obligatoire » connues, boucle qui double un état d'erreur, état non connecté."""
from __future__ import annotations


def test_variantes_champ_vide_une_par_champ_connu(monkeypatch):
    """Chaque champ dont la connaissance dit « <champ> vide … « message » » donne une variante ; un champ sans message
    connu n'en donne pas (rien n'est inventé). Une donnée saisie deux fois vise son premier champ."""
    from atelier.generation import mbt_bdd

    monkeypatch.setattr(mbt_bdd, "_noms_variables", lambda: {"PRENOM": "Prénom", "VILLE": "Ville", "NOM": "Nom"})
    verifs = [{"texte": "Inscription refusée : prénom vide → « Le prénom est obligatoire. »", "donnees": []},
              {"texte": "Inscription refusée : ville vide → « La ville est obligatoire. »", "donnees": []}]
    d = mbt_bdd.declencheur_erreur("Inscription refusée : champ obligatoire manquant",
                                   {"PRENOM": "id:prenom", "NOM": "id:nom", "VILLE": "id:ville"}, {}, verifs)
    assert [(v["locator"], v["message"]) for v in d["variantes"]] == [("id:prenom", "Le prénom est obligatoire."),
                                                                       ("id:ville", "La ville est obligatoire.")]
    assert d["vider"] == {"id:prenom": "PRENOM"}  # sans plan : le premier champ connu, comme avant


def _modele():
    return {"etats": {"E-accueil": {"type": "ecran", "nom": "Accueil", "initial": True},
                      "E-form": {"type": "ecran", "nom": "Customer Login"},
                      "E-refus": {"type": "erreur", "nom": "Inscription refusée : champ obligatoire manquant"},
                      "E-visiteur": {"type": "metier", "nom": "Visiteur non connecté sur l'accueil"},
                      "E-compte": {"type": "ecran", "nom": "Mon compte"}},
            "actions": {"A-envoi": {"libelle": "Envoi du formulaire"}, "A-lien": {"libelle": "lien_register"}, "A-out": {"libelle": "log out"}},
            "conditions": {"C-vide": {"libelle": "Au moins un champ obligatoire vide", "validation": "validé"}},
            "transitions": {
                "T-1": {"de": "E-accueil", "vers": "E-form", "action": "A-lien"},
                "T-boucle": {"de": "E-form", "vers": "E-form", "action": "A-envoi", "garde": "C-vide", "issue": "vraie"},
                "T-refus": {"de": "E-form", "vers": "E-refus", "action": "A-envoi", "garde": "C-vide", "issue": "vraie"},
                "T-ok": {"de": "E-form", "vers": "E-compte", "action": "A-envoi"},
                "T-out": {"de": "E-compte", "vers": "E-visiteur", "action": "A-out"},
                "T-retour": {"de": "E-visiteur", "vers": "E-form", "action": "A-lien"}}}


def test_boucle_qui_double_un_refus_n_est_pas_un_second_test():
    """« Le formulaire reste affiché » (boucle) et l'état d'erreur atteint par la même action sous la même condition sont
    le même refus : seul l'état d'erreur reste (message, correction) ; une boucle sans jumeau reste."""
    from atelier.intelligence import mbt

    _, trans = mbt._actifs(_modele(), "exploratoire")
    assert "T-boucle" not in trans and "T-refus" in trans
    m = _modele()
    m["transitions"].pop("T-refus")
    assert "T-boucle" in mbt._actifs(m, "exploratoire")[1]


def test_etat_non_connecte_n_exige_pas_d_etre_authentifie():
    """Un écran nommé « … Login » ne rend pas « authentifié » l'état qui dit lui-même « non connecté », ni l'état initial."""
    from atelier.intelligence import mbt

    auth = mbt._apres_authentification(_modele())
    assert "E-compte" in auth and "E-visiteur" not in auth and "E-accueil" not in auth


def test_scenario_relie_aux_seules_us_qu_il_couvre():
    """Un scénario du parcours porte l'US dont il vérifie un message des critères, ou dont il a le sujet propre ; les mots
    que toutes les US partagent (« inscription », « mot de passe ») ne désignent aucune US."""
    from atelier.generation import liens_us

    us = [{"cle": "U-1", "resume": "Refuser l'inscription quand la confirmation du mot de passe diffère",
           "criteres_jira": "Le message « Les mots de passe diffèrent. » s'affiche."},
          {"cle": "U-2", "resume": "Signaler chaque champ obligatoire manquant du formulaire d'inscription", "criteres_jira": ""},
          {"cle": "U-3", "resume": "Imposer un mot de passe robuste à l'inscription", "criteres_jira": "Un mot de passe trop faible est refusé."}]
    r = liens_us.us_couvertes("Confirmation différente du mot de passe : inscription refusée",
                              ["le message « Les mots de passe diffèrent. » s'affiche"], us)
    assert [x["cle"] for x in r] == ["U-1"]
    r = liens_us.us_couvertes("Champ obligatoire manquant : inscription refusée", ["je vide le champ <champ>"], us)
    assert [x["cle"] for x in r] == ["U-2"]
    assert liens_us.us_couvertes("Déconnexion depuis le compte", ["je touche « Log Out »"], us) == []


def test_agent_arrete_par_quota_n_est_pas_une_demande_terminee():
    """Un agent qui rend la main faute de quota n'a pas fini : la demande doit pouvoir être reprise."""
    from atelier.integrations import boite_cursor

    assert boite_cursor.arret_par_quota("Ta limite d'utilisation est atteinte : j'arrête la demande DC-1 à l'écran de départ.")
    assert boite_cursor.arret_par_quota("Usage limit reached, stopping.")
    assert not boite_cursor.arret_par_quota("Parcours déroulé : 3 écrans, message vérifié.")
