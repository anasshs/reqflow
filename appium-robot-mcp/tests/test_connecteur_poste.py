"""Assistant « Préparer le poste » (installeur, étape 2)."""
import sys
import time

import pytest

from connecteur import page_poste, poste


def _faux_catalogue(monkeypatch, etats):
    py = sys.executable
    cat = [
        {"id": "node", "nom": "Node", "profils": ("android", "web"), "verifier": lambda: {"ok": etats["node"], "detail": "n"},
         "installer": [[py, "-c", "print('node installé')"]], "manuel": "nodejs.org"},
        {"id": "appium", "nom": "Appium", "profils": ("android",), "verifier": lambda: {"ok": False, "detail": "a"},
         "besoin": ("node",), "installer": [[py, "-c", "print('appium')"]]},
        {"id": "claude", "nom": "Claude", "profils": ("claude",), "verifier": lambda: {"ok": False, "detail": "c", "connexion": True},
         "installer": [[py, "-c", "1"]], "connexion": "se connecter"},
        {"id": "casse", "nom": "Cassé", "profils": ("web",), "verifier": lambda: 1 / 0, "installer": [[py, "-c", "import sys; sys.exit(3)"]]},
    ]
    monkeypatch.setattr(poste, "catalogue", lambda: cat)
    monkeypatch.setattr(poste, "rafraichir_path", lambda: None)
    poste._TRAVAUX.clear()


def _attendre(ident):
    for _ in range(100):
        if poste._TRAVAUX[ident]["etat"] != "en_cours":
            return poste._TRAVAUX[ident]
        time.sleep(0.05)
    raise AssertionError("installation trop longue")


def test_etat_selon_le_profil_et_les_dependances(monkeypatch):
    _faux_catalogue(monkeypatch, {"node": False})
    e = {x["id"]: x for x in poste.etat(["android"])}
    assert set(e) == {"node", "appium"}                                  # seul ce qui sert au profil
    assert e["node"]["installable"] and not e["appium"]["installable"] and e["appium"]["besoin"] == ["node"]
    e = {x["id"]: x for x in poste.etat(["web", "claude"])}
    assert "vérification impossible" in e["casse"]["detail"] and not e["casse"]["ok"]   # n'empêche pas les autres
    assert not e["claude"]["installable"] and e["claude"]["connexion"] == "se connecter"  # compte : c'est l'utilisateur


def test_installation_une_a_la_fois_avec_journal(monkeypatch):
    _faux_catalogue(monkeypatch, {"node": False})
    r = poste.installer("node")
    assert r["lance"] == "node"
    assert "node installé" in _attendre("node")["journal"] and poste._TRAVAUX["node"]["etat"] == "fini"
    poste.installer("casse")
    t = _attendre("casse")
    assert t["etat"] == "echec" and "code 3" in t["journal"]
    poste._TRAVAUX["x"] = {"etat": "en_cours"}
    with pytest.raises(RuntimeError, match="déjà en cours"):
        poste.installer("node")
    with pytest.raises(KeyError):
        poste.installer("inconnu")


def test_page_protegee_par_jeton_et_hote(monkeypatch):
    from fastapi.testclient import TestClient

    _faux_catalogue(monkeypatch, {"node": True})
    profils = {"p": ["android"]}
    app = page_poste.application("J", lambda: profils["p"], lambda p: profils.update(p=p))
    c = TestClient(app, base_url="http://127.0.0.1:8776")
    assert c.get("/").status_code == 200
    assert c.get("/api/etat").status_code == 403                                      # sans jeton
    assert c.post("/api/installer/node", headers={"X-Jeton": "faux"}).status_code == 403
    assert TestClient(app, base_url="http://evil.example").get("/api/etat", headers={"X-Jeton": "J"}).status_code == 403
    e = c.get("/api/etat", headers={"X-Jeton": "J"}).json()
    assert [x["id"] for x in e["etapes"]] == ["node", "appium"] and e["etapes"][0]["ok"]
    assert c.post("/api/profils", headers={"X-Jeton": "J"}, json={"profils": ["web", "pirate"]}).json() == {"profils": ["web"]}
    assert profils["p"] == ["web"]
    assert c.post("/api/installer/inconnu", headers={"X-Jeton": "J"}).status_code == 404


def test_catalogue_reel_coherent():
    ids = [e["id"] for e in poste.catalogue()]
    assert len(ids) == len(set(ids))
    for e in poste.catalogue():
        assert set(e["profils"]) <= set(poste.PROFILS) and all(b in ids[:ids.index(e["id"])] for b in e.get("besoin", ()))
        assert e.get("installer") or e.get("manuel")                                 # toujours une façon de faire
