"""API hébergée (cloud/api/index.py, phase 0) : sans base configurée elle le dit, avec Supabase simulé elle rend les
projets et l'accueil au format attendu par QAFlow, et les écrans pas encore portés répondent 501."""
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

RACINE = Path(__file__).resolve().parents[1]


@pytest.fixture
def cloud(monkeypatch):
    spec = importlib.util.spec_from_file_location("cloud_api", RACINE / "cloud" / "api" / "index.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    return m


def test_sans_base_configuree(cloud):
    c = TestClient(cloud.app)
    assert c.get("/api/sante").json() == {"ok": True, "version": cloud.VERSION, "base": "non configurée"}
    r = c.get("/api/projets")
    assert r.status_code == 503 and "SUPABASE_URL" in r.json()["detail"]


def test_projets_accueil_et_ecrans_non_portes(cloud, monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://exemple.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "cle-de-test")
    tables = {"projets": [{"id": "demo", "nom": "Démo", "xray_projet": "DEM", "jira_projet": "", "jira_url": ""}],
              "applications": [{"slug": "banque", "nom": "Banque fictive", "type": "mobile", "plateformes": ["android"], "version": "1.0"}],
              "organisations": []}
    monkeypatch.setattr(cloud, "lire_table", lambda t, **f: tables[t])
    c = TestClient(cloud.app)
    assert c.get("/api/sante").json()["base"] == "ok"
    p = c.get("/api/projets").json()
    assert p["actif"] == "demo" and p["projets"][0]["xray_projet"] == "DEM"
    a = c.get("/api/qaflow/accueil").json()
    assert a["application"]["nom"] == "Banque fictive" and a["agent"]["pret"] is False and a["executions"] == []
    r = c.post("/api/discovery/cadrage", json={})
    assert r.status_code == 501 and "phase 0" in r.json()["detail"]


def test_preparer_copie_les_pages(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("cloud_preparer", RACINE / "cloud" / "preparer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "CIBLE", tmp_path / "static")
    assert "qaflow.html" in m.preparer() and (tmp_path / "static" / "qaflow.js").exists()
