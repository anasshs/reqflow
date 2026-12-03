"""Jeu de données choisi en créant un parcours : nouveau jeu, profil existant du référentiel, ou copie d'un jeu des tests
(l'original n'est jamais modifié). Même chemin en local et en hébergé (la création passe par le connecteur du poste)."""
import shutil
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "demo" / "banque_connexion"


@pytest.fixture
def pu(projet, monkeypatch):
    shutil.copytree(DEMO, projet, dirs_exist_ok=True, ignore=shutil.ignore_patterns("results", "connaissance", "strategie"))
    from atelier.discovery import parcours_utilisateur
    from atelier.domain import coffre

    monkeypatch.setattr(coffre, "disponible", lambda: False)  # jamais le vrai coffre du poste pendant les tests
    return parcours_utilisateur


def _creer(pu, nom):
    return pu.enregistrer("", {"nom": nom, "plateforme": pu.options()["plateformes"][0], "environnement": "recette"})


def test_options_proposent_les_jeux_des_tests_sans_valeur(pu):
    jeux = {j["jeu"]: j for j in pu.options()["jeux_tests"]}
    assert jeux["CLIENT_ACTIF"]["env"] == "recette" and jeux["CLIENT_ACTIF"]["champs"] == 3
    assert "Demo#2026" not in str(jeux)


def test_nouveau_jeu(pu):
    from atelier.discovery import donnees

    p = _creer(pu, "Virement simple")
    r = donnees.jdd_a_la_creation(p["id"], {"mode": "nouveau"})
    assert r["profil"] == "PARCOURS_VIREMENT_SIMPLE" and pu.obtenir(p["id"])["profil_donnees"] == r["profil"]
    assert donnees.profils_dict()[r["profil"]]["variables"] == []
    q = _creer(pu, "Virement bis")
    with pytest.raises(ValueError, match="existe déjà"):
        donnees.jdd_a_la_creation(q["id"], {"mode": "nouveau", "nom": "parcours_virement_simple"})
    assert donnees.jdd_a_la_creation(q["id"], {"mode": "nouveau", "nom": "virement_perso"})["profil"] == "VIREMENT_PERSO"


def test_profil_existant_partage(pu):
    from atelier.discovery import donnees

    donnees.enregistrer_variable("MONTANT", {"nom": "Montant", "type": "texte"})
    donnees.enregistrer_profil("CLIENT_STANDARD", ["MONTANT"])
    p = _creer(pu, "Paiement facture")
    assert donnees.jdd_a_la_creation(p["id"], {"mode": "profil", "profil": "CLIENT_STANDARD"})["profil"] == "CLIENT_STANDARD"
    assert pu.obtenir(p["id"])["profil_donnees"] == "CLIENT_STANDARD"
    with pytest.raises(ValueError, match="inconnu"):
        donnees.jdd_a_la_creation(p["id"], {"mode": "profil", "profil": "ABSENT"})


def test_copie_d_un_jeu_des_tests(pu, projet):
    from atelier.discovery import donnees
    from atelier.execution import jdd

    avant = (projet / "data" / "jdd" / "recette.yaml").read_text("utf-8")
    p = _creer(pu, "Connexion client")
    r = donnees.jdd_a_la_creation(p["id"], {"mode": "jeu", "env": "recette", "jeu": "CLIENT_ACTIF"})
    assert set(r["repris"]) == {"IDENTIFIANT", "MOT_DE_PASSE", "NOM_AFFICHE"} and not r["a_saisir"]
    assert pu.obtenir(p["id"])["profil_donnees"] == r["profil"] == "PARCOURS_CONNEXION_CLIENT"
    assert jdd.lire("recette", "CLIENT_ACTIF") is not None                      # l'original est toujours là
    j = donnees.jdd_du_parcours(p["id"])
    copie = jdd.lire(j["env"], j["jeu"])["donnees"]
    assert copie["identifiant"] == "client.demo" and copie["mot_de_passe"].startswith("{{env:")  # secret : au coffre, jamais écrit
    texte = (projet / "data" / "jdd" / "recette.yaml").read_text("utf-8")
    assert texte.count("Demo#2026") == avant.count("Demo#2026")               # aucune copie du mot de passe


def test_route_de_creation(pu, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web, module_web

    monkeypatch.setattr(module_web(), "CONFIG_PATH", tmp_path / "atelier.json")
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    c.get("/qaflow")
    plat = pu.options()["plateformes"][0]
    r = c.post("/api/discovery/cadrage", json={"nom": "Ajout bénéficiaire", "plateforme": plat, "environnement": "recette",
                                               "jdd": {"mode": "nouveau"}})
    assert r.status_code == 200, r.text
    assert r.json()["profil_donnees"] == "PARCOURS_AJOUT_BENEFICIAIRE" and r.json()["jdd_creation"]["mode"] == "nouveau"
    r = c.post("/api/discovery/cadrage", json={"nom": "Autre", "plateforme": plat, "jdd": {"mode": "profil", "profil": "ABSENT"}})
    assert r.status_code == 200 and "inconnu" in r.json()["jdd_creation"]["erreur"]   # parcours créé, jeu à choisir ensuite


def test_profil_rattache_mais_absent_recree(pu):
    from atelier.discovery import donnees

    p = _creer(pu, "Virement perdu")
    pu.enregistrer(p["id"], {"profil_donnees": ""})
    f = pu._d() / f"{p['id']}.json"
    import json
    d = json.loads(f.read_text("utf-8")); d["profil_donnees"] = "PARCOURS_PERDU"; f.write_text(json.dumps(d), "utf-8")
    donnees.enregistrer_variable("MONTANT", {"nom": "Montant", "type": "texte"})
    assert donnees.ajouter_au_parcours(p["id"], "MONTANT") == "PARCOURS_PERDU"
    assert donnees.profils_dict()["PARCOURS_PERDU"]["variables"] == ["MONTANT"]
