"""Questions de l'agent pendant une demande : il demande au lieu de s'arrêter, l'automaticien répond dans QAFlow
(Travail de l'agent en direct), le travail continue. Aucun agent réel n'est lancé."""
import sys
import threading

import pytest


@pytest.fixture
def demande(projet, monkeypatch):
    from atelier.integrations import boite_cursor

    monkeypatch.setattr(boite_cursor, "_derniere_ecoute", lambda: {"active": True})
    d = boite_cursor.deposer("Automatiser · paiement de facture", "Automatise le scénario.", mode="boite")
    assert d["statut"] == "en attente"
    pris = boite_cursor.suivante(0)
    assert pris["demande"]["id"] == d["id"]
    return pris


def _repondre_quand_posee(qid_attendu=None, **reponse):
    from atelier.integrations import questions_agent

    def f():
        for _ in range(200):
            l = questions_agent.lister(ouvertes=True)
            if l and (not qid_attendu or l[0]["id"] == qid_attendu):
                questions_agent.repondre(l[0]["id"], **reponse)
                return
            threading.Event().wait(0.05)
    threading.Thread(target=f).start()


def test_la_demande_dit_de_poser_la_question_au_lieu_de_s_arreter(demande):
    assert demande["demande"]["id"] in demande["demande"]["texte"]
    assert "atelier_question" in demande["demande"]["texte"] and "NE T'ARRÊTE PAS" in demande["demande"]["texte"]


def test_question_reponse_sans_arreter_la_demande(demande):
    from atelier.adapters import facade
    from atelier.integrations import boite_cursor, questions_agent

    did = demande["demande"]["id"]
    _repondre_quand_posee(reponse="Jeu LIGNE_SANS_FACTURE, numero_ligne=0600000000", choix="")
    r = facade.atelier_question("Quelle ligne sans facture ouverte utiliser en recette ?", "jdd",
                                contexte="Scénario « Aucune facture à payer »", proposition="Créer un jeu LIGNE_SANS_FACTURE", attente_s=5)
    assert r["statut"] == "répondue" and "LIGNE_SANS_FACTURE" in r["reponse"] and "Continue" in r["consigne"]
    q = questions_agent.lister(did)[0]
    assert q["demande"] == did and q["titre_demande"].startswith("Automatiser")      # rattachée à la demande prise
    assert next(x for x in boite_cursor._lire() if x["id"] == did)["statut"] == "prise"  # la demande n'est pas close

    # pas de réponse dans le délai d'un appel : « ouverte », l'agent rappelle atelier_reponse
    r = facade.atelier_question("Quel module pour ce test ?", "choix", ["facture", "paiements"], attente_s=0.2)
    assert r["statut"] == "ouverte" and "atelier_reponse" in r["consigne"]
    with pytest.raises(ValueError, match="Choix inconnu"):
        questions_agent.repondre(r["id"], choix="autre")
    _repondre_quand_posee(r["id"], choix="facture")
    r2 = facade.atelier_reponse(r["id"], attente_s=5)
    assert r2["statut"] == "répondue" and r2["choix"] == "facture"
    with pytest.raises(ValueError, match="n'attend plus"):
        questions_agent.repondre(r["id"], reponse="encore")


def test_secret_refuse_annulation_et_expiration(demande, monkeypatch):
    from atelier.adapters import facade
    from atelier.integrations import questions_agent

    q = questions_agent.poser("Quel compte de connexion ?", "jdd")
    with pytest.raises(PermissionError, match="env:"):
        questions_agent.repondre(q["id"], reponse="identifiant=123 mot de passe: Azerty1")
    assert questions_agent.repondre(q["id"], reponse="COMPTE_VALIDE, mot de passe {{env:MOT_DE_PASSE_VALIDE}}")["statut"] == "répondue"

    q = questions_agent.poser("Reformuler l'étape « je touche réponse du facturier » ?", "validation", proposition="La supprimer")
    questions_agent.annuler(q["id"], "fais sans")
    assert facade.atelier_reponse(q["id"], 1)["statut"] == "annulée"

    q = questions_agent.poser("Une question oubliée", "metier")
    monkeypatch.setattr(questions_agent, "EXPIRATION_S", -1)
    assert facade.atelier_reponse(q["id"], 1)["statut"] == "expirée"
    with pytest.raises(ValueError):
        questions_agent.repondre(q["id"], reponse="trop tard")
    with pytest.raises(KeyError):
        questions_agent.attendre("Q-../../x", 0)


def test_activite_a_decider_et_travail_en_direct(demande):
    from atelier.integrations import questions_agent
    from atelier.intelligence import qaflow

    did = demande["demande"]["id"]
    q = questions_agent.poser("Réutiliser « Ouvrir Le Facturier » ?", "choix", ["Réutiliser", "Créer un nouveau keyword"])
    t = next(x for x in qaflow.activite()["taches"] if x["id"] == did)
    assert t["etat"] == "a_decider" and t["action"]["type"] == "repondre" and t["lien"] == f"#agent/{did}"
    v = qaflow.travail_agent(did)
    assert v["ouvertes"] == 1 and v["questions"][0]["id"] == q["id"] and v["demande"]["etat"] == "en_cours"
    questions_agent.repondre(q["id"], choix="Réutiliser")
    assert next(x for x in qaflow.activite()["taches"] if x["id"] == did)["etat"] == "en_cours"


def test_routes(demande):
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web

    from atelier.integrations import questions_agent

    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    c.get("/qaflow")
    q = questions_agent.poser("Quel environnement ?", "metier")
    assert c.get("/api/qaflow/questions").json()[0]["id"] == q["id"]
    v = c.get(f"/api/qaflow/agent/{demande['demande']['id']}").json()
    assert v["ouvertes"] == 1 and "fil" in v
    r = c.post(f"/api/qaflow/questions/{q['id']}/repondre", json={"reponse": "recette"})
    assert r.status_code == 200 and r.json()["statut"] == "répondue"
    assert c.post(f"/api/qaflow/questions/{q['id']}/repondre", json={"reponse": "x"}).status_code == 400


def test_le_delai_de_l_agent_ne_court_pas_pendant_une_question(demande, monkeypatch):
    """Un agent en ligne de commande qui attend une réponse n'est pas coupé à la fin de son délai."""
    from atelier.integrations import boite_cursor, questions_agent

    did = demande["demande"]["id"]
    questions_agent.poser("Quel module ?", "metier", demande=did)
    r = boite_cursor._lancer_agent(did, [sys.executable, "-c", "import time; time.sleep(7); print('fini')"], delai=2)
    assert r.returncode == 0 and "fini" in r.stdout


def test_le_delai_de_l_agent_ne_court_pas_pendant_une_confirmation(demande, monkeypatch):
    """Discovery assistée : l'action de l'agent qui attend la confirmation de l'automaticien ne consomme pas son délai."""
    from atelier.integrations import boite_cursor

    did = demande["demande"]["id"]
    monkeypatch.setattr(boite_cursor, "_attend_une_confirmation", lambda: True)
    r = boite_cursor._lancer_agent(did, [sys.executable, "-c", "import time; time.sleep(7); print('fini')"], delai=2)
    assert r.returncode == 0 and "fini" in r.stdout


def test_agent_arrete_en_attente_puis_relance_par_la_reponse(projet, monkeypatch):
    """L'agent lancé par l'atelier s'arrête au lieu d'attendre longtemps : la demande reste suspendue (pas « terminée »),
    sa question n'expire pas, et la réponse de l'automaticien relance la MÊME demande avec la réponse."""
    import subprocess
    import time

    from atelier.adapters import facade
    from atelier.integrations import boite_cursor, questions_agent

    monkeypatch.setattr(boite_cursor, "cli", lambda: {"trouvee": True, "valide": True, "connecte": True, "delai_s": 60})
    monkeypatch.setattr(boite_cursor, "_ligne", lambda texte, did="": ["agent", texte])
    appels = []

    def agent(did, ligne, delai):
        appels.append(ligne[1])
        if len(appels) == 1:  # premier passage : pose sa question, puis s'arrête sans clore
            questions_agent.poser("Ajouter le tag consomme_donnee ?", "validation", ["Oui", "Non"], demande=did)
            return subprocess.CompletedProcess(ligne, 0, "Arrêté : j'attends la réponse.", "")
        facade.atelier_demande_terminee(did, "Tag ajouté, tests vérifiés.")
        return subprocess.CompletedProcess(ligne, 0, "fini", "")

    monkeypatch.setattr(boite_cursor, "_lancer_agent", agent)
    d = boite_cursor.deposer("Automatiser", "Automatise les tests.", mode="cli", attendre=True)
    assert d["statut"] == "prise" and d["suspendue"]                              # ni terminée, ni échouée
    q = questions_agent.lister(d["id"])[0]

    # attente longue : la consigne dit de s'arrêter (agent lancé par l'atelier) ; la question n'expire pas
    monkeypatch.setattr(questions_agent, "PAUSE_S", -1)
    monkeypatch.setattr(questions_agent, "EXPIRATION_S", -1)
    r = facade.atelier_reponse(q["id"], 0)
    assert r["statut"] == "ouverte" and "SANS appeler atelier_demande_terminee" in r["consigne"]

    rep = questions_agent.repondre(q["id"], choix="Oui")
    assert rep["demande_relancee"]
    for _ in range(100):
        s = next(x for x in boite_cursor._lire() if x["id"] == d["id"])
        if s["statut"] == "terminée":
            break
        time.sleep(0.05)
    assert s["statut"] == "terminée" and s["reprises"] == 1 and not s["suspendue"]
    assert "REPRISE" in appels[1] and "Oui" in appels[1]                          # la réponse est dans la consigne
    assert len(boite_cursor._lire()) == 1                                         # aucune nouvelle demande
    assert boite_cursor.reprendre(d["id"]) is False                                # terminée : rien à relancer
