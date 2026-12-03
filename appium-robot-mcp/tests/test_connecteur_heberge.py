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
    assert ph.relaye("/api/discovery/agir") and ph.relaye("/api/qaflow/session/S1") and ph.relaye("/api/ecran/point")
    assert ph.relaye("/api/devices") and ph.relaye("/api/run/arreter") and ph.relaye("/api/executions/123")
    # liste des parcours : relayée (ses chiffres viennent du dépôt Robot du poste) ; poste hors ligne : servie par le cloud
    assert ph.relaye("/api/qaflow/parcours") and not ph.relaye("/api/devicesX") and not ph.relaye("/api/agentX")


def test_parcours_us_et_agent_relayes():
    # US (Jira lu par le poste) et demandes à l'agent : exécutés par l'atelier du connecteur, jamais par le serveur
    for c in ("/api/testabilite/importer", "/api/testabilite/us/DEMO-1", "/api/qaflow/agent/demander", "/api/qaflow/chat",
              "/api/qaflow/chat/historique", "/api/agent/sessions", "/api/cursor/envoi", "/api/agents-ia/installer",
              "/api/mcp/activite"):
        assert ph.relaye(c), c


def test_file_de_l_agent_hors_de_la_base():
    from atelier.domain import stockage

    assert not stockage.dans_le_perimetre("studio/demandes_cursor.json")
    assert stockage.dans_le_perimetre("studio/empreintes_tests.json")


def test_attente_sans_reponse_abandonne():
    t = ph.TablesMemoire()
    cid = ph.deposer(t, "p1", "GET", "/api/devices")
    assert ph.attendre(t, cid, delai_s=0.2, pas_s=0.05) is None
    assert t.lire("commandes") == []  # abandonnée : supprimée, plus servie
    with pytest.raises(KeyError):
        ph.repondre(t, "p1", cid, 200, "application/json", "")  # réponse tardive refusée, rien n'est écrit


def test_aucune_valeur_saisie_ne_reste_dans_la_base():
    t = ph.TablesMemoire()
    secret = b'{"valeur": "Demo#2026"}'
    cid = ph.deposer(t, "p1", "POST", "/api/discovery/saisir", secret)
    pris = ph.prendre(t, "p1")
    assert base64.b64decode(pris[0]["corps"]) == secret  # le poste la reçoit
    assert "RGVtbyMyMDI2" not in json.dumps(t.t) and t.lire("commandes", id=cid)[0]["corps"] == ""  # la base ne la garde pas
    # ligne oubliée (fonction coupée pendant l'attente) : purgée au-delà de PURGE_S
    t.inserer("commandes", {"id": "vieille", "poste_id": "p1", "corps": "eA==", "etat": "en_attente",
                            "cree_le": (datetime.now(timezone.utc) - timedelta(seconds=ph.PURGE_S + 5)).isoformat()})
    ph.purger(t, force=True)
    assert [c["id"] for c in t.lire("commandes")] == [cid]


# --------------------------------------------------------------------------- synchronisation de la connaissance
class _NuageDeTest:
    """Le Nuage du connecteur, branché sur l'API hébergée par un TestClient (mêmes erreurs HTTP)."""

    def __init__(self, client, jeton):
        self.c, self.h = client, {"Authorization": f"Bearer {jeton}"}

    def appel(self, methode, chemin, corps=None, delai=0):
        import urllib.error

        r = self.c.request(methode, chemin, json=corps, headers=self.h)
        if r.status_code >= 400:
            raise urllib.error.HTTPError(chemin, r.status_code, r.text, {}, None)
        return r.json()


def test_synchro_du_connecteur_par_l_api(cloud, monkeypatch, tmp_path):
    from connecteur.synchro import BaseParAPI, Synchro
    from tests.test_stockage_heberge import FausseBase

    base = FausseBase()
    base.docs[("demo", "fichier", "bdd/a.feature")] = {"doc": {"texte": "Fonctionnalité: A\n", "sha": ""}, "version": 1}
    monkeypatch.setattr("atelier.domain.stockage.Supabase", lambda *a, **k: base)
    monkeypatch.setattr(cloud, "projet_actif", lambda: "demo")
    c = TestClient(cloud.app)
    p = _appairer(c)
    nuage = _NuageDeTest(c, p["jeton"])
    s = Synchro(BaseParAPI(nuage), tmp_path / "projet", journal=lambda m: None)
    assert s.demarrer() == 1 and (tmp_path / "projet" / "bdd" / "a.feature").read_text("utf-8") == "Fonctionnalité: A\n"

    # le poste écrit (Discovery) → la base reçoit, signé du connecteur
    (tmp_path / "projet" / "app_map" / "banque").mkdir(parents=True)
    (tmp_path / "projet" / "app_map" / "banque" / "app.yaml").write_text("nom: Banque\n", "utf-8")
    (tmp_path / "projet" / "discovery" / "donnees").mkdir(parents=True)
    (tmp_path / "projet" / "discovery" / "donnees" / "referentiel.yaml").write_text("MOT_DE_PASSE: x\n", "utf-8")
    assert s.pousser()["ajoutes"] == 1
    assert ("demo", "fichier", "app_map/banque/app.yaml") in base.docs
    assert not any("donnees" in k[2] for k in base.docs)  # données de test : restent sur le poste

    # la base change (écran hébergé) → le poste la reçoit
    base.docs[("demo", "fichier", "bdd/a.feature")] = {"doc": {"texte": "Fonctionnalité: A2\n", "sha": ""}, "version": 2}
    assert s.tirer() == 1 and "A2" in (tmp_path / "projet" / "bdd" / "a.feature").read_text("utf-8")

    # changé des deux côtés → conflit, rien d'écrasé
    base.docs[("demo", "fichier", "bdd/a.feature")] = {"doc": {"texte": "base\n", "sha": ""}, "version": 3}
    (tmp_path / "projet" / "bdd" / "a.feature").write_text("poste\n", "utf-8")
    assert s.tirer() == 0 and (tmp_path / "projet" / "bdd" / "a.feature").read_text("utf-8") == "poste\n"
    assert s.pousser()["conflits"] == ["bdd/a.feature"] and base.docs[("demo", "fichier", "bdd/a.feature")]["doc"]["texte"] == "base\n"


def test_base_du_connecteur_refuse_hors_perimetre(cloud, monkeypatch):
    from tests.test_stockage_heberge import FausseBase

    monkeypatch.setattr("atelier.domain.stockage.Supabase", lambda *a, **k: FausseBase())
    monkeypatch.setattr(cloud, "projet_actif", lambda: "demo")
    c = TestClient(cloud.app)
    h = {"Authorization": f"Bearer {_appairer(c)['jeton']}"}
    doc = {"texte": "x", "sha": ""}
    assert c.post("/api/connecteur/base", headers=h, json={"op": "inserer", "args": {"cle": "../../etc/x.yaml", "doc": doc}}).status_code == 400
    assert c.post("/api/connecteur/base", headers=h, json={"op": "inserer", "args": {"cle": "data/jdd/a.yaml", "doc": doc}}).status_code == 400
    assert c.post("/api/connecteur/base", headers=h, json={"op": "_appel", "args": {}}).status_code == 400
    assert c.post("/api/connecteur/base", json={"op": "lister", "args": {}}).status_code == 401


# --------------------------------------------------------------------------- MCP hébergé (phase 3)
_ENTETES_MCP = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _rpc(c, jeton, methode, params=None, n=1):
    r = c.post("/api/mcp", headers={**_ENTETES_MCP, "Authorization": f"Bearer {jeton}"},
               json={"jsonrpc": "2.0", "id": n, "method": methode, "params": params or {}})
    return r


def test_mcp_heberge_jeton_outils_ici_et_au_poste(cloud, monkeypatch):
    from atelier.adapters import facade
    from atelier.adapters.mcp import heberge

    c = TestClient(cloud.app)
    assert _rpc(c, "faux", "tools/list").status_code == 401
    p = _appairer(c)

    r = _rpc(c, p["jeton"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "essai", "version": "1"}})
    assert r.status_code == 200, r.text
    outils = {t["name"]: t for t in _rpc(c, p["jeton"], "tools/list").json()["result"]["tools"]}
    assert set(outils) == {f.__name__ for f in facade.OUTILS}  # mêmes noms que le MCP local
    assert "udid" in outils["start_session"]["inputSchema"]["properties"]  # mêmes signatures

    # outil de connaissance : exécuté ici (sur le miroir)
    appels = []
    monkeypatch.setattr(cloud, "_mcp_ici", lambda fn, k: appels.append(fn.__name__) or [{"ecrans": 3}])
    r = _rpc(c, p["jeton"], "tools/call", {"name": "list_screens", "arguments": {}})
    assert appels == ["list_screens"] and '"ecrans"' in r.text

    # outil du téléphone : relayé au connecteur du poste, exécuté là-bas
    def connecteur():
        poste = TestClient(cloud.app)
        h = {"Authorization": f"Bearer {p['jeton']}"}
        for _ in range(60):
            for d in poste.get("/api/connecteur/commandes?attente=0.5", headers=h).json()["commandes"]:
                assert d["methode"] == "MCP" and d["chemin"] == "tap"
                args = json.loads(base64.b64decode(d["corps"]))["args"]
                rep = {"ok": True, "resultat": heberge.emballer(f"touché {args['locator']}")}
                poste.post(f"/api/connecteur/commandes/{d['id']}", headers=h, json={
                    "statut": 200, "type": "application/json", "corps": base64.b64encode(json.dumps(rep).encode()).decode()})
                return

    t = threading.Thread(target=connecteur)
    t.start()
    r = _rpc(c, p["jeton"], "tools/call", {"name": "tap", "arguments": {"locator": "id=ok"}})
    t.join(30)
    assert "touché id=ok" in r.text and '"isError":false' in r.text.replace(" ", "")

    # poste hors ligne : erreur lisible, rien n'est déposé
    cloud._TABLES[0].maj("postes", {"vu_le": "2000-01-01T00:00:00+00:00"})
    r = _rpc(c, p["jeton"], "tools/call", {"name": "tap", "arguments": {"locator": "id=ok"}})
    assert "pas en ligne" in r.text and cloud._TABLES[0].lire("commandes", etat="en_attente") == []


def test_outil_execute_sur_le_poste_local_image_et_erreur(monkeypatch):
    from mcp.server.fastmcp import Image

    from atelier.adapters import facade
    from atelier.adapters.mcp import heberge

    def screenshot():
        return Image(data=b"\x89PNGxx", format="png")

    def tap(locator: str):
        raise RuntimeError("élément introuvable")

    monkeypatch.setattr(facade, "OUTILS", [screenshot, tap])
    r = heberge.executer_sur_le_poste_local("screenshot", {})
    assert r["ok"] and heberge.deballer(r["resultat"]).data == b"\x89PNGxx"
    r = heberge.executer_sur_le_poste_local("tap", {"locator": "x"})
    assert not r["ok"] and "introuvable" in r["erreur"]
    assert not heberge.executer_sur_le_poste_local("rm_rf", {})["ok"]
    assert heberge.ici("knowledge_graph") and not heberge.ici("tap") and not heberge.ici("write_project_file")


# --------------------------------------------------------------------------- réglage d'hébergement : images partagées ou non
class _BaseAvecImages:
    def __new__(cls):
        from tests.test_stockage_heberge import FausseBase

        b = FausseBase()
        b.lister_images = lambda projet: [k.split("/", 1)[1] for k in b.images if k.startswith(projet + "/")]
        b.supprimer_images = lambda projet, chemins: [b.images.pop(f"{projet}/{c}", None) for c in chemins]
        b.lire_image = lambda projet, rel: b.images[f"{projet}/{rel}"]
        return b


def test_images_selon_le_reglage_du_projet(cloud, monkeypatch, tmp_path):
    base = _BaseAvecImages()
    base.docs[("demo", "fichier", "app_map/banque/app.yaml")] = {"doc": {"texte": "nom: Banque\n", "sha": ""}, "version": 1}
    monkeypatch.setattr("atelier.domain.stockage.Supabase", lambda *a, **k: base)
    monkeypatch.setattr(cloud, "projet_actif", lambda: "demo")
    monkeypatch.setattr(cloud, "_SEAU_PRET", [True])
    c = TestClient(cloud.app)
    h = {"Authorization": f"Bearer {_appairer(c)['jeton']}"}
    png = base64.b64encode(b"\x89PNG-vignette").decode()
    vignette = "app_map/banque/vignettes/e_0123abcd_android.png"

    def deposer(rel):
        return c.post("/api/connecteur/base", headers=h, json={"op": "deposer_image", "args": {"rel": rel, "octets": png, "type_mime": "image/png"}}).json()

    assert c.get("/api/projets/hebergement").json()["images"] == "vignettes"  # défaut : vignettes partagées
    assert deposer(vignette)["resultat"] is None and "demo/" + vignette in base.images
    assert deposer("studio/sessions_agent/1/img_0001.png").get("ignoree")  # captures de l'agent : jamais
    assert deposer("app_map/banque/vignettes/.mini/e_0123abcd_android.jpg").get("ignoree")
    assert list(base.images) == ["demo/" + vignette]

    # aperçu sans poste en ligne : lu dans le Storage
    cloud._TABLES[0].maj("postes", {"vu_le": "2000-01-01T00:00:00+00:00"})
    r = c.get("/api/carte/miniature/e_0123abcd_android.png")
    assert r.status_code == 200 and r.content == b"\x89PNG-vignette"

    # le client refuse les images : celles déjà déposées sont effacées, les suivantes refusées, plus d'aperçu hébergé
    r = c.post("/api/projets/hebergement", json={"images": "aucune"}).json()
    assert r["images"] == "aucune" and r["images_effacees"] == 1 and base.images == {}
    assert deposer(vignette).get("ignoree") and base.images == {}
    assert c.get("/api/carte/vignette/e_0123abcd_android.png").status_code == 404
    assert c.post("/api/projets/hebergement", json={"images": "toutes"}).status_code == 400


def test_donnees_de_test_relayees_au_poste():
    # jeux de données et référentiel : jamais dans la base, donc lus et écrits par l'atelier du poste
    for c in ("/api/qaflow/donnees-saisie", "/api/qaflow/parcours/PU-virement/jdd", "/api/qaflow/parcours/PU-virement/donnee",
              "/api/qaflow/parcours/PU-virement/donnee/retirer", "/api/kanban/parcours/PU-1/jdd",
              "/api/kanban/parcours/PU-1/donnee", "/api/donnees/propositions", "/api/donnees-tests", "/api/jdd",
              "/api/jdd/recette", "/api/jdd-variantes", "/api/discovery/donnees"):
        assert ph.relaye(c), c
    for c in ("/api/kanban/parcours/PU-1/enrichir",):
        assert not ph.relaye(c), c


def test_referentiel_des_donnees_a_cote_des_jeux(tmp_path, monkeypatch):
    from atelier.discovery import donnees
    from atelier.domain import projet

    monkeypatch.setattr(projet, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(projet, "racine_code", lambda *a: tmp_path / "Automatisation")
    assert donnees._def_dir() == tmp_path / "Automatisation" / "data" / "discovery"
    (tmp_path / "data" / "discovery").mkdir(parents=True)  # référentiel rangé avant le dossier Automatisation
    assert donnees._def_dir() == tmp_path / "data" / "discovery"


def test_demandes_a_l_agent_relayees_au_poste():
    # l'agent et son réglage sont sur le poste : exécutées par le serveur, ces demandes partiraient vers le chat de Cursor
    for c in ("/api/qaflow/parcours/PU-virement/deroule/ia", "/api/qaflow/parcours/PU-virement/explorer",
              "/api/qaflow/parcours/PU-virement/mbt/ia", "/api/mbt/ia", "/api/graphes/ia", "/api/discovery/correlation/ia",
              "/api/redondances/ia", "/api/bdd/CLE-1/keywords-ia", "/api/bdd/CLE-1/ia", "/api/echecs/ia",
              "/api/releases/R1/interpreter", "/api/automatisation/lancer", "/api/intelligence/analyser-jira",
              "/api/qaflow/questions", "/api/qaflow/questions/Q-1/repondre", "/api/qaflow/decisions"):
        assert ph.relaye(c), c
    for c in ("/api/discovery/cadrage", "/api/bdd/CLE-1"):
        assert ph.relaye(c) == c.startswith("/api/discovery"), c
    assert ph.relaye("/api/qaflow/parcours/PU-virement")  # fiche : jeu de données lu sur le poste


def test_ecritures_prises_avant_les_lectures():
    t = ph.TablesMemoire() if hasattr(ph, "TablesMemoire") else None
    if t is None:
        import pytest
        pytest.skip("pas de tables en mémoire")
    for i in range(20):
        ph.deposer(t, "P1", "GET", f"/api/mcp/activite?{i}")
    ph.deposer(t, "P1", "POST", "/api/qaflow/questions/Q-1/repondre", b"{}", "application/json")
    pris = ph.prendre(t, "P1")
    assert pris[0]["methode"] == "POST" and len(pris) == 21  # une seule mise à jour pour toutes
    assert len(ph.prendre(t, "P1", maximum=5)) == 0
