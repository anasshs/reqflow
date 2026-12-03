"""Connecteur du poste (phase 2) : appairage par code, téléphones publiés, demande relayée de la page au poste et
réponse rendue, refus d'un jeton inconnu, poste hors ligne = traitement habituel (tables en mémoire)."""
import base64
import importlib.util
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atelier.domain import postes_heberges as ph

RACINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def cloud(monkeypatch):
    spec = importlib.util.spec_from_file_location("cloud_api_connecteur", RACINE / "cloud" / "api" / "index.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setenv("SUPABASE_URL", "https://exemple.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle-de-test")
    m._TABLES[:] = [ph.TablesMemoire()]
    return m


def _appairer(c) -> dict:
    code = c.post("/api/connecteur/codes").json()["code"]
    assert len(code) == 6
    r = c.post("/api/connecteur/appairer", json={"code": code.lower(), "nom": "PC de test"})
    assert r.status_code == 200, r.text
    assert c.post("/api/connecteur/appairer", json={"code": code, "nom": "autre"}).status_code == 403  # code consommé
    return r.json()


def test_appairage_et_telephones_publies(cloud):
    c = TestClient(cloud.app)
    assert c.post("/api/connecteur/appairer", json={"code": "ZZZZZZ"}).status_code == 403
    p = _appairer(c)
    tables = cloud._TABLES[0]
    assert tables.lire("postes")[0]["jeton_empreinte"] == ph.empreinte(p["jeton"])  # le jeton lui-même n'est pas gardé
    assert p["jeton"] not in json.dumps(tables.t)
    h = {"Authorization": f"Bearer {p['jeton']}"}
    assert c.post("/api/connecteur/appareils", json={}, headers={"Authorization": "Bearer faux"}).status_code == 401
    r = c.post("/api/connecteur/appareils", headers=h, json={
        "android": [], "android_tous": [{"udid": "EMU-1", "etat": "unauthorized"}], "ios_simulateurs": [], "ios_physiques": []})
    assert r.json()["appareils"] == 1
    poste = c.get("/api/postes").json()["postes"][0]
    assert poste["en_ligne"] and poste["nom"] == "PC de test"
    assert poste["appareils"][0]["udid"] == "EMU-1" and poste["appareils"][0]["etat"] == "a_autoriser"


def test_demande_relayee_au_poste_et_reponse_rendue(cloud):
    c = TestClient(cloud.app)
    p = _appairer(c)
    h = {"Authorization": f"Bearer {p['jeton']}"}
    vus = []

    def connecteur():  # faux connecteur : prend la demande, répond comme le ferait l'atelier du poste
        poste = TestClient(cloud.app)
        for _ in range(60):
            for d in poste.get("/api/connecteur/commandes?attente=0.5", headers=h).json()["commandes"]:
                vus.append(d)
                corps = json.dumps({"android": [{"udid": "EMU-1", "details": "model:Fictif"}], "recu": d["chemin"]}).encode()
                poste.post(f"/api/connecteur/commandes/{d['id']}", headers=h,
                           json={"statut": 200, "type": "application/json", "corps": base64.b64encode(corps).decode()})
                return

    t = threading.Thread(target=connecteur)
    t.start()
    r = c.get("/api/devices?x=1")
    t.join(30)
    assert r.status_code == 200 and r.headers["x-poste"] == p["poste_id"]
    assert r.json()["android"][0]["udid"] == "EMU-1" and r.json()["recu"] == "/api/devices?x=1"
    assert vus and vus[0]["methode"] == "GET"
    assert cloud._TABLES[0].lire("commandes") == []  # la réponse a servi : rien ne reste


def test_poste_hors_ligne_traitement_habituel(cloud):
    c = TestClient(cloud.app)
    _appairer(c)
    ancien = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    cloud._TABLES[0].maj("postes", {"vu_le": ancien})
    assert not c.get("/api/postes").json()["postes"][0]["en_ligne"]
    r = c.get("/api/devices")
    assert r.status_code == 501 and "connecteur" in r.json()["detail"]


def test_chemins_relayes():
    assert ph.relaye("/api/devices") and ph.relaye("/api/run/arreter") and ph.relaye("/api/executions/123")
    assert not ph.relaye("/api/agents-ia") and not ph.relaye("/api/discovery/cadrage") and not ph.relaye("/api/devicesX")


def test_attente_sans_reponse_abandonne():
    t = ph.TablesMemoire()
    cid = ph.deposer(t, "p1", "GET", "/api/devices")
    assert ph.attendre(t, cid, delai_s=0.2, pas_s=0.05) is None
    assert t.lire("commandes", id=cid)[0]["etat"] == "abandonnee"
    assert ph.prendre(t, "p1") == []  # une demande abandonnée n'est plus servie
