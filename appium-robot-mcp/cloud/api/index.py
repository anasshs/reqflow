"""API hébergée de QA Intelligent (Vercel, phase 0 : docs/HEBERGEMENT_VERCEL.md).

Fonction Python unique (toutes les routes /api/* y sont réécrites par vercel.json). Lit Supabase par son API REST
(PostgREST) avec la clé de service, sans dépendance de plus que FastAPI. Variables d'environnement Vercel :
SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (jamais dans le dépôt, jamais renvoyées par l'API).

Les écrans pas encore portés répondent 501 avec un message lisible : QAFlow l'affiche à la place du contenu.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # paquet atelier/ copié par cloud/preparer.py

VERSION = "0.2.0-phase1"
app = FastAPI(title="QA Intelligent", docs_url=None, redoc_url=None, openapi_url=None)


# --------------------------------------------------------------------------- Supabase
def _supabase() -> tuple[str, str]:
    url = (os.environ.get("SUPABASE_URL") or "").rstrip("/")
    cle = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or ""
    return url, cle


def supabase_configure() -> bool:
    url, cle = _supabase()
    return bool(url and cle)


def lire_table(table: str, **filtres: str) -> list[dict]:
    """SELECT sur une table par PostgREST (filtres « colonne=eq.valeur »). Erreur réseau → HTTPException 503."""
    url, cle = _supabase()
    if not (url and cle):
        raise HTTPException(503, "Base non configurée : SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY à définir dans Vercel.")
    q = urllib.parse.urlencode({"select": "*", **filtres})
    req = urllib.request.Request(f"{url}/rest/v1/{table}?{q}",
                                 headers={"apikey": cle, "Authorization": f"Bearer {cle}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 — URL Supabase de la configuration
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise HTTPException(503, f"Base : erreur {e.code} sur {table}.") from e
    except OSError as e:
        raise HTTPException(503, "Base injoignable.") from e


# --------------------------------------------------------------------------- miroir du projet (phase 1)
FRAICHEUR_S = 30.0  # une instance relit la base au plus toutes les 30 s (écrans en lecture)
_MIROIRS: dict[str, dict] = {}
_VERROU = threading.Lock()


def projet_actif() -> str:
    ps = lire_table("projets", order="nom.asc", limit="1")
    if not ps:
        raise HTTPException(404, "Aucun projet dans la base.")
    return ps[0]["id"]


def miroir(projet: str, fraicheur_s: float | None = None) -> Path:
    """Recopie les fichiers de connaissance du projet dans /tmp (si la copie a plus de FRAICHEUR_S) et y pointe les
    moteurs de l'atelier, appelés ensuite sans changement."""
    from atelier.domain import projet as projet_atelier
    from atelier.domain import stockage

    with _VERROU:
        m = _MIROIRS.get(projet)
        if not m or time.time() - m["t"] > (FRAICHEUR_S if fraicheur_s is None else fraicheur_s):
            dossier = Path(tempfile.gettempdir()) / "qa-intelligent" / projet
            if dossier.exists():
                shutil.rmtree(dossier)
            try:
                base = stockage.Supabase()
                demo = Path(__file__).resolve().parents[1] / "demo_projet"
                if projet == "demo" and demo.is_dir() and not base.lister(projet):  # amorce : projet fictif du dépôt
                    stockage.importer(base, projet, demo, par="amorce", images=False)
                manifeste = stockage.hydrater(base, projet, dossier)
            except RuntimeError as e:
                raise HTTPException(503, f"Base : {e}") from e
            m = _MIROIRS[projet] = {"dossier": dossier, "manifeste": manifeste, "t": time.time()}
        projet_atelier.PROJECT_DIR = m["dossier"]
        projet_atelier.invalider_depots()
        return m["dossier"]


def moteur(fn, *a, **k):
    """Appelle un moteur de l'atelier sur le miroir du projet actif ; ses erreurs deviennent des réponses lisibles."""
    miroir(projet_actif())
    try:
        return fn(*a, **k)
    except (KeyError, FileNotFoundError) as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


# --------------------------------------------------------------------------- routes
@app.get("/api/sante")
def sante() -> dict:
    base, fichiers = "non configurée", None
    if supabase_configure():
        try:
            ps = lire_table("projets", order="nom.asc", limit="1")
            base = "ok"
            if ps:  # nombre de fichiers de connaissance du projet actif dans la base (miroir)
                fichiers = len(lire_table("documents", select="cle", projet_id=f"eq.{ps[0]['id']}", collection="eq.fichier"))
        except HTTPException as e:
            base = e.detail
    return {"ok": True, "version": VERSION, "base": base, "fichiers": fichiers}


@app.get("/api/projets")
def projets() -> dict:
    ps = lire_table("projets", order="nom.asc")
    return {"projets": [{"id": p["id"], "nom": p["nom"], "xray_projet": p.get("xray_projet", ""),
                         "jira_projet": p.get("jira_projet", ""), "jira_url": p.get("jira_url", "")} for p in ps],
            "actif": ps[0]["id"] if ps else "", "fichier": "base hébergée", "journal": []}


@app.get("/api/qaflow/parcours")
def qaflow_parcours():
    from atelier.intelligence import qaflow

    return moteur(qaflow.parcours)


@app.get("/api/qaflow/parcours/{pid}")
def qaflow_parcours_detail(pid: str):
    from atelier.intelligence import qaflow

    return moteur(qaflow.parcours_detail, pid)


# --------------------------------------------------------------------------- lectures déléguées à l'atelier
# Toute lecture (GET) sans route ici est confiée à la route de même chemin de l'interface de l'atelier
# (atelier/adapters/web/app.py), sur le miroir du projet : les écrans en lecture marchent sans réécrire leurs moteurs.
# Le middleware de sécurité local de l'atelier (127.0.0.1, jeton de page) n'est pas repris : il est propre au poste.
# Ce qui touche le poste (téléphone, Appium, agents installés, coffre de secrets) attend le connecteur (phase 2).
DU_POSTE = ("/api/devices", "/api/frame.png", "/api/connexions", "/api/agents-ia", "/api/cursor/modeles", "/api/ws",
            "/api/events", "/api/externe")
# Écritures qui restent au poste : téléphone, runs, sessions, code des tests, données de test, comptes, connexions aux
# outils (Xray, Jira, GitLab : secrets du poste), registre des projets (table projets de la base hébergée).
ECRITURES_DU_POSTE = DU_POSTE + (
    "/api/run", "/api/session", "/api/action", "/api/agent", "/api/postes-mac", "/api/connecter", "/api/editeur",
    "/api/studio", "/api/automatisation", "/api/execution", "/api/centre", "/api/projets", "/api/comptes", "/api/connexion",
    "/api/deconnexion", "/api/base", "/api/synchro", "/api/config", "/api/mcp", "/api/ci", "/api/xray", "/api/jira",
    "/api/patrimoine", "/api/assistant", "/api/cerveau", "/api/kanban", "/api/travaux", "/api/lots", "/api/tnr",
    "/api/adoption", "/api/locators", "/api/jdd", "/api/donnees", "/api/donnees-tests", "/api/chatbot",
    "/api/tests-automatises/verifier", "/api/discovery/sessions", "/api/discovery/demarrer", "/api/qaflow/agent",
    "/api/qaflow/session", "/api/apps/source/tester", "/api/discovery/agir", "/api/discovery/saisir",
    "/api/discovery/verifier", "/api/discovery/etape-predefinie", "/api/discovery/deconnexion", "/api/discovery/donnees",
    "/api/discovery/correlation/ia", "/api/discovery/correlation/gitlab", "/api/discovery/sans-restriction")
_ATELIER: dict = {}
_ECRITURE = threading.Lock()  # une écriture à la fois par instance : miroir relu, route, fichiers renvoyés


def routes_atelier():
    """Routeur des routes de l'interface de l'atelier (importée une fois par instance, sans ses tâches de démarrage)."""
    if "routeur" not in _ATELIER:
        os.environ.setdefault("ATELIER_JETON_EVENEMENTS", "heberge")  # pas de fichier de jeton écrit dans le dossier personnel
        os.environ.setdefault("ATELIER_CONFIG", str(Path(tempfile.gettempdir()) / "atelier-config.json"))
        os.environ.setdefault("ATELIER_DOSSIER", str(Path(tempfile.gettempdir()) / "atelier-poste"))  # base locale : /tmp
        from atelier.adapters.web import app as atelier_web

        sous = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # sans le middleware local ni les tâches de démarrage
        sous.router.routes.extend(r for r in atelier_web.app.router.routes if getattr(r, "methods", None))
        _ATELIER["routeur"] = sous
    return _ATELIER["routeur"]


def du_poste(chemin: str, prefixes: tuple = DU_POSTE) -> bool:
    return any(chemin == p or chemin.startswith(p + "/") or chemin.startswith(p + "?") for p in prefixes)


def renvoyer(projet: str) -> dict:
    """Après une écriture : fichiers du miroir nouveaux, modifiés ou supprimés renvoyés à la base."""
    from atelier.domain import stockage

    m = _MIROIRS[projet]
    bilan = stockage.pousser(stockage.Supabase(), projet, m["dossier"], m["manifeste"], par="qaflow")
    if bilan["conflits"]:
        _MIROIRS.pop(projet, None)  # la copie n'est plus fiable : relue au prochain appel
    return bilan


class LecturesDeLAtelier:
    """Middleware ASGI : appel sans route propre à l'API hébergée → route de l'atelier, sur le miroir du projet actif
    (lecture), puis renvoi des fichiers modifiés à la base (écriture)."""

    def __init__(self, app):
        self.app = app
        self.propres = None

    def _est_propre(self, scope) -> bool:
        from starlette.routing import Match

        return any(r.matches(scope)[0] == Match.FULL for r in app.router.routes if getattr(r, "name", "") != "pas_encore")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/") or self._est_propre(scope):
            return await self.app(scope, receive, send)
        if scope["method"] not in ("GET", "HEAD"):
            return await self._ecrire(scope, receive, send)
        if du_poste(scope["path"]):
            r = JSONResponse({"detail": "Disponible avec le connecteur du poste (phase 2)."}, status_code=501)
            return await r(scope, receive, send)
        import anyio

        try:
            await anyio.to_thread.run_sync(lambda: miroir(projet_actif()))
            routeur = await anyio.to_thread.run_sync(routes_atelier)
        except HTTPException as e:
            return await JSONResponse({"detail": e.detail}, status_code=e.status_code)(scope, receive, send)
        return await routeur(scope, receive, send)


    async def _ecrire(self, scope, receive, send):
        """Écriture : route de l'atelier sur un miroir relu juste avant, puis fichiers modifiés renvoyés à la base. La
        réponse n'est envoyée qu'après ce renvoi ; un conflit (fichier changé ailleurs entre-temps) la remplace par 409."""
        import anyio

        if du_poste(scope["path"], ECRITURES_DU_POSTE):
            r = JSONResponse({"detail": "Cette action se fait depuis le poste (connecteur, phase 2)."}, status_code=501)
            return await r(scope, receive, send)
        messages: list = []

        async def garder(message):
            messages.append(message)

        await anyio.to_thread.run_sync(_ECRITURE.acquire)
        try:
            try:
                projet = await anyio.to_thread.run_sync(projet_actif)
                await anyio.to_thread.run_sync(lambda: miroir(projet, fraicheur_s=2.0))
                routeur = await anyio.to_thread.run_sync(routes_atelier)
            except HTTPException as e:
                return await JSONResponse({"detail": e.detail}, status_code=e.status_code)(scope, receive, send)
            await routeur(scope, receive, garder)
            statut = next((m.get("status", 200) for m in messages if m["type"] == "http.response.start"), 500)
            if statut < 400:
                try:
                    bilan = await anyio.to_thread.run_sync(lambda: renvoyer(projet))
                except RuntimeError as e:
                    _MIROIRS.pop(projet, None)
                    return await JSONResponse({"detail": f"Enregistrement dans la base impossible : {e}"},
                                              status_code=503)(scope, receive, send)
                if bilan["conflits"]:
                    return await JSONResponse({"detail": "Quelqu'un d'autre a modifié les mêmes éléments entre-temps : "
                                                         "recharge la page puis refais ta modification.",
                                               "conflits": bilan["conflits"][:20]}, status_code=409)(scope, receive, send)
            else:
                _MIROIRS.pop(projet, None)  # écriture refusée : la copie a pu être touchée, relue au prochain appel
        finally:
            _ECRITURE.release()
        for m in messages:
            await send(m)


app.add_middleware(LecturesDeLAtelier)


@app.api_route("/api/{reste:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def pas_encore(reste: str, request: Request) -> JSONResponse:
    return JSONResponse({"detail": "Pas encore disponible dans la version hébergée."}, status_code=501)
