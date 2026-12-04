"""Les règles du Knowledge Graph sont des phrases fonctionnelles : pas de bouton, de question, d'idée de test ni
d'anomalie parmi elles ; un message observé qui redit une règle connue en devient la preuve."""
from __future__ import annotations

import pytest


def _msg(detail, action="Continuer"):
    return {"type": "message", "detail": detail, "action": action}


def test_bouton_et_question_ne_sont_pas_des_regles(projet):
    from atelier.discovery import comportements
    from atelier.domain import declarations

    crees = comportements.proposer_regles([_msg("Confirmer", "ivIconLeft"), _msg("Confirmez-vous les informations suivantes ?"),
                                           _msg("Le champ Motif est obligatoire")], "Saisie du virement")
    assert len(crees) == 1
    n = declarations.charger()["noeuds"][crees[0]]
    assert n["libelle"] == "Sur l'écran Saisie du virement, après « Continuer », l'application affiche « Le champ Motif est obligatoire »."
    assert n["proprietes"]["message"] == "Le champ Motif est obligatoire" and n["statut"] == "à valider"


def test_action_technique_jamais_montree():
    from atelier.discovery import redaction_regles as R

    assert R.phrase_observee("Le champ Motif est obligatoire", "e_5d9e205a", "xpath_android_widget_EditText_1_") == \
        "Après l'action de l'utilisateur, l'application affiche « Le champ Motif est obligatoire »."


def test_message_qui_redit_une_regle_en_devient_la_preuve(projet):
    from atelier.discovery import comportements
    from atelier.domain import declarations

    declarations.ajouter_noeud("regle:montant_min", "regle", "Montant minimum de virement : 200", auteur="ia")
    crees = comportements.proposer_regles([_msg("Le montant du virement est inférieur au minimum par transaction 200")], "Type d'ordre")
    assert crees == []
    n = declarations.charger()["noeuds"]["regle:montant_min"]
    assert n["proprietes"]["observations"][0]["message"].startswith("Le montant du virement")
    assert n["statut"] == "à valider"  # la preuve ne valide rien
    comportements.proposer_regles([_msg("Le montant du virement est inférieur au minimum par transaction 200")], "Type d'ordre")
    assert len(declarations.charger()["noeuds"]["regle:montant_min"]["proprietes"]["observations"]) == 1  # pas de doublon


def test_agent_idee_de_test_refusee_anomalie_deplacee(projet):
    from atelier.discovery import apprentissage
    from atelier.domain import declarations

    with pytest.raises(ValueError, match="idée de test"):
        apprentissage.proposer("regle", "Cas de test candidat : un virement confirmé une seule fois n'apparaît qu'une fois")
    with pytest.raises(ValueError, match="question"):
        apprentissage.proposer("regle", "Le montant minimum est-il de 200 ?")
    r = apprentissage.proposer("regle", "Virement enregistré malgré l'erreur de délai OBA", description="Observé : deux lignes.")
    assert r["nature"] == "anomalie" and r["id"].startswith("bug:")
    assert declarations.charger()["noeuds"][r["id"]]["type"] == "bug"
    from atelier.intelligence import alertes

    assert any(a["titre"] == "Virement enregistré malgré l'erreur de délai OBA" for a in alertes.lister()["alertes"])  # menu Alertes
    r = apprentissage.proposer("regle", "Quand le motif est vide, l'application affiche « Le champ Motif est obligatoire »")
    assert r["id"].startswith("regle:")


def test_regle_de_l_agent_observee_et_message_rattache(projet):
    from atelier.domain import declarations
    from atelier.intelligence import qaflow

    declarations.ajouter_noeud("regle:motif", "regle", "Le motif du virement est obligatoire",
                               description="Observé : après « Continuer » sans motif, le message s'affiche.", auteur="ia")
    declarations.ajouter_noeud("regle:supposee", "regle", "Un virement est plafonné à 1000", description="Déduit du cadrage.", auteur="ia")
    declarations.ajouter_noeud("regle:obs_x", "regle", "Le champ Motif est obligatoire",
                               description="Message observé pendant une session Discovery après « Continuer ».", auteur="ia")
    rs = {r["id"]: r for r in qaflow._regles_du_graphe("app")}
    assert rs["regle:motif"]["statut"] == "observé"
    assert rs["regle:supposee"]["statut"] == "supposé"
    assert "regle:obs_x" not in rs and rs["regle:motif"]["ids_rattaches"] == ["regle:obs_x"]
    assert "Observé : « Le champ Motif est obligatoire »" in rs["regle:motif"]["detail"]
