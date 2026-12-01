"""Cas MBT et code généré (2026-12-01) : tag consomme_donnee, conditions réalisées par les saisies, nom des pages,
repères donnés à l'agent d'automatisation."""
from atelier.generation import mbt_bdd, perimetre, pom


def _e(mot, texte, **k):
    return {"mot": mot, "texte": texte, **k}


def test_condition_realisee_par_les_saisies_disparait():
    etapes = [_e("Alors", "l'écran « Inscription » s'affiche"),
              _e("Étant donné", "que formulaire complet", _condition=True),
              _e("Et", "je renseigne prénom avec la donnée FIRST_NAME"),
              _e("Quand", "j'envoie le formulaire")]
    out = mbt_bdd.conditions_realisees(etapes)
    assert [e["texte"] for e in out] == ["l'écran « Inscription » s'affiche", "je renseigne prénom avec la donnée FIRST_NAME",
                                         "j'envoie le formulaire"]
    assert out[1]["mot"] == "Quand" and out[2]["mot"] == "Et"  # deux actions de suite : Quand … Et …
    assert all("_condition" not in e for e in out)


def test_condition_sans_saisie_reste():
    etapes = [_e("Alors", "x"), _e("Étant donné", "que le client est bloqué", _condition=True), _e("Quand", "je me connecte")]
    out = mbt_bdd.conditions_realisees(etapes)
    assert [e["texte"] for e in out] == ["x", "que le client est bloqué", "je me connecte"]


def test_consomme_donnee(monkeypatch):
    monkeypatch.setattr(mbt_bdd, "_variables_generees", lambda: {"NEW_USERNAME"})
    m = {"etats": {"a": {"type": "ecran"}, "ok": {"type": "ecran"}, "ko": {"type": "erreur"}}}
    saisie = [{"variable": "NEW_USERNAME"}, {"variable": "PASSWORD"}]
    assert mbt_bdd.cree_donnee(saisie, {"etats": ["a", "ok"], "transitions": ["t"]}, m)
    assert not mbt_bdd.cree_donnee(saisie, {"etats": ["a", "ko"], "transitions": ["t"]}, m)  # refusé : rien de créé
    assert not mbt_bdd.cree_donnee([{"variable": "PASSWORD"}], {"etats": ["a", "ok"], "transitions": ["t"]}, m)


def test_nom_page_meme_nom_avec_ou_sans_prefixe(monkeypatch):
    from atelier.discovery import carte

    ecrans = {"e_1": {"id": "e_1", "nom": "", "module": "", "titre": "Bonjour Jean"},
              "e_2": {"id": "e_2", "nom": "", "module": "", "propositions_nom": [{"nom": "confirmation_inscription"}]}}

    def ecran(ref):
        if ref not in ecrans:
            raise KeyError(ref)
        return ecrans[ref]

    monkeypatch.setattr(carte, "ecran", ecran)
    assert pom.nom_page("e_1") == pom.nom_page("ecran:e_1") == "ecran_e_1"  # jamais le titre (nom du client)
    assert pom.nom_page("e_2") == "confirmation_inscription"
    assert pom.nom_page("login") == "login"  # écran absent de la carte : la référence donnée est son nom


def test_reperes_pour_l_agent(monkeypatch):
    from atelier.discovery import donnees
    from atelier.generation import bdd

    scen = {"T1": {"parcours": "parcours:inscription", "scenarios": [{"etapes": [{"variable": "NEW_USERNAME"}, {"variable": "PASSWORD"}]}]}}
    monkeypatch.setattr(bdd, "charger", lambda c: scen.get(c))
    monkeypatch.setattr(bdd, "lister", lambda: [{"cle": "T1", "titre": "Inscription", "statut": "brouillon", "parcours": "parcours:inscription"},
                                                {"cle": "T2", "titre": "Refus identifiant", "statut": "validé", "parcours": "parcours:inscription"},
                                                {"cle": "T3", "titre": "Autre", "statut": "validé", "parcours": "parcours:autre"}])
    monkeypatch.setattr(donnees, "variables", lambda: [{"cle": "NEW_USERNAME", "source": {"type": "generateur"}},
                                                       {"cle": "PASSWORD", "source": {"type": "coffre"}}])
    t = perimetre.reperes_pour_l_agent(["T1"])
    assert "NEW_USERNAME" in t and "PASSWORD" not in t and "consomme_donnee" in t
    assert "T2" in t and "T3" not in t and "T1 «" not in t


def test_ecran_affiche_attend_la_fin_du_chargement_en_web():
    """Web : « l'écran « X » s'affiche » attend la fin du chargement avant le repère ; mobile et autres vérifications : inchangé."""
    e = {"texte": "l'écran « Customer Login » s'affiche"}
    web = pom.corps_etape(e, "ECRAN_TITRE", "web")
    assert web == ["    Wait For Load State    load    timeout=15s", "    Wait For Elements State    ${ECRAN_TITRE}    visible    timeout=15s"]
    assert pom.corps_etape(e, "ECRAN_TITRE", "mobile") == ["    Wait Until Element Is Visible    ${ECRAN_TITRE}    15s"]
    msg = pom.corps_etape({"texte": "le message « Merci » s'affiche"}, "MSG", "web")
    assert msg == ["    Wait For Elements State    ${MSG}    visible    timeout=15s"]


def test_action_apres_un_resultat_ouvre_un_quand():
    etapes = [_e("Étant donné", "que je suis sur l'écran Home"), _e("Quand", "je touche « Register »"),
              _e("Alors", "l'écran « Inscription » s'affiche"), _e("Et", "je renseigne prénom avec la donnée FIRST_NAME"),
              _e("Et", "je renseigne nom avec la donnée LAST_NAME"), _e("Quand", "je valide le formulaire"),
              _e("Alors", "l'écran « Compte » s'affiche"), _e("Et", "« Connexion automatique » est affiché")]
    mots = [e["mot"] for e in mbt_bdd.conditions_realisees(etapes)]
    assert mots == ["Étant donné", "Quand", "Alors", "Quand", "Et", "Quand", "Alors", "Et"]


def test_nom_page_garde_la_page_deja_ecrite(monkeypatch):
    """Écran sans nom métier dont la page existe déjà sous ecran_<id> : elle est gardée (pas de deuxième page au nom
    proposé pendant la Discovery)."""
    from atelier.discovery import carte

    e2 = {"id": "e_2", "nom": "", "module": "", "propositions_nom": [{"nom": "confirmation_inscription"}]}
    monkeypatch.setattr(carte, "ecran", lambda ref: e2)
    monkeypatch.setattr(pom, "_page_existe", lambda nom: nom == "ecran_e_2")
    assert pom.nom_page("e_2") == "ecran_e_2"
    monkeypatch.setattr(pom, "_page_existe", lambda nom: False)
    assert pom.nom_page("e_2") == "confirmation_inscription"
