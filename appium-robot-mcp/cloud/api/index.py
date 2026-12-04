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

VERSION = "0.3.0-phase2"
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
_NETTOYES: set = set()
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
                if projet not in _NETTOYES:  # une fois par instance : fichiers sortis du périmètre effacés de la base
                    stockage.nettoyer(base, projet)
                    _NETTOYES.add(projet)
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


# Fiche d'un parcours (/api/qaflow/parcours/{pid}) : pas de route ici. Poste en ligne : relayée au poste (son jeu de
# données et ses contrôles se lisent dans le référentiel local) ; sinon, route de l'atelier sur le miroir.


# --------------------------------------------------------------------------- connecteur du poste (phase 2)
# Le connecteur n'ouvre aucun port : il appelle ces routes (HTTPS sortant, jeton appairé) pour prendre les demandes
# relayées et rendre leurs réponses. Tant qu'il n'y a pas de comptes, tout est dans l'organisation « demo ».
_TABLES: list = []


def tables():
    from atelier.domain import postes_heberges

    if not _TABLES:
        if not supabase_configure():
            raise HTTPException(503, "Base non configurée : SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY à définir dans Vercel.")
        _TABLES.append(postes_heberges.TablesSupabase())
    return _TABLES[0]


def _poste(request: Request) -> dict:
    from atelier.domain import postes_heberges

    h = request.headers.get("authorization", "")
    try:
        return postes_heberges.poste_du_jeton(tables(), h[7:].strip() if h.lower().startswith("bearer ") else "")
    except PermissionError as e:
        raise HTTPException(401, str(e)) from e


def _base(fn, *a):
    try:
        return fn(*a)
    except RuntimeError as e:
        raise HTTPException(503, f"Base : {e}") from e


@app.get("/api/postes")
def postes_liste() -> dict:
    from atelier.domain import postes_heberges

    return {"postes": _base(postes_heberges.postes, tables())}


@app.post("/api/connecteur/codes")
def connecteur_code() -> dict:
    from atelier.domain import postes_heberges

    return _base(postes_heberges.creer_code, tables())


@app.post("/api/connecteur/appairer")
async def connecteur_appairer(request: Request) -> dict:
    from atelier.domain import postes_heberges

    b = await request.json()
    try:
        return _base(postes_heberges.appairer, tables(), str(b.get("code", "")), str(b.get("nom", "")))
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e


@app.get("/api/connecteur/commandes")
def connecteur_commandes(request: Request, attente: float = 20.0, maximum: int = 40) -> dict:
    """Demandes à rejouer sur le poste ; attend jusqu'à `attente` s qu'il en arrive une (appel long, sortant)."""
    from atelier.domain import postes_heberges

    p = _poste(request)
    fin = time.monotonic() + max(0.0, min(attente, 25.0))
    premier = True
    while True:
        # « vu » une fois par appel long (pas à chaque tour) : une écriture de moins dans la base toutes les 0,25 s
        c = _base(postes_heberges.prendre, tables(), p["id"], max(1, min(int(maximum or 40), 100)), premier)
        premier = False
        if c or time.monotonic() >= fin:
            return {"poste": p["id"], "commandes": c}
        time.sleep(0.25)


@app.post("/api/connecteur/appareils")
async def connecteur_appareils(request: Request) -> dict:
    from atelier.domain import postes_heberges

    p = _poste(request)
    n = _base(postes_heberges.publier_appareils, tables(), p["id"], (await request.json()) or {})
    return {"ok": True, "appareils": n}


@app.post("/api/connecteur/reponses")
async def connecteur_reponses(request: Request) -> dict:
    """Réponses regroupées du connecteur (une liste {id, statut, type, corps}) : un seul appel pour plusieurs demandes."""
    import anyio

    from atelier.domain import postes_heberges

    p = _poste(request)
    b = await request.json()
    return await anyio.to_thread.run_sync(lambda: _base(postes_heberges.repondre_lot, tables(), p["id"], b.get("reponses") or []))


@app.post("/api/connecteur/commandes/{cid}")
async def connecteur_reponse(cid: str, request: Request) -> dict:
    from atelier.domain import postes_heberges

    p = _poste(request)
    b = await request.json()
    try:
        _base(postes_heberges.repondre, tables(), p["id"], cid, int(b.get("statut") or 500),
              str(b.get("type") or "application/json"), str(b.get("corps") or ""))
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    return {"ok": True}


_SEAU_PRET: list = []


@app.get("/api/projets/hebergement")
def hebergement_lire() -> dict:
    from atelier.domain import hebergement, stockage

    projet = projet_actif()
    return {"projet": projet, **_base(hebergement.lire, stockage.Supabase(), projet)}


@app.post("/api/projets/hebergement")
async def hebergement_ecrire(request: Request) -> dict:
    """Ce que le client accepte de mettre dans la base (images : vignettes | aucune). « aucune » efface les images."""
    import anyio

    from atelier.domain import hebergement, stockage

    b = await request.json()
    projet = await anyio.to_thread.run_sync(projet_actif)
    try:
        r = await anyio.to_thread.run_sync(lambda: _base(hebergement.ecrire, stockage.Supabase(), projet,
                                                         {k: b[k] for k in ("images",) if k in b}, "qaflow"))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except stockage.Conflit as e:
        raise HTTPException(409, "Réglage modifié ailleurs entre-temps : recharge la page.") from e
    return {"projet": projet, **r}


async def vignette_du_storage(scope, receive, send) -> bool:
    """Aperçu d'un écran sans poste en ligne : vignette lue dans le Storage si le projet partage ses vignettes."""
    import re as _re

    import anyio

    from atelier.domain import hebergement, stockage

    m = _re.fullmatch(r"/api/carte/(?:vignette|miniature)/(e_[0-9a-f]{8}_(?:android|ios|web)\.png)", scope["path"])
    if not m or scope["method"] != "GET" or not supabase_configure():
        return False

    def lire():
        base = stockage.Supabase()
        projet = projet_actif()
        if hebergement.lire(base, projet).get("images") != "vignettes":
            return None
        dossier = miroir(projet)
        for app_dir in sorted((dossier / "app_map").glob("*/")) if (dossier / "app_map").is_dir() else []:
            try:
                return base.lire_image(projet, f"app_map/{app_dir.name}/vignettes/{m.group(1)}")
            except RuntimeError:
                continue
        return None

    try:
        octets = await anyio.to_thread.run_sync(lire)
    except (HTTPException, RuntimeError):
        octets = None
    from starlette.responses import Response

    if not octets:
        await JSONResponse({"detail": "Aperçu non partagé ou absent."}, status_code=404)(scope, receive, send)
    else:
        await Response(octets, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})(scope, receive, send)
    return True


@app.post("/api/connecteur/base")
async def connecteur_base(request: Request) -> dict:
    """Synchronisation du projet du connecteur : opérations du magasin de connaissance (stockage.Supabase) sur le projet
    actif de la base. Le projet et l'auteur sont imposés ici (jamais ceux que le poste annonce)."""
    import anyio

    from atelier.domain import postes_heberges, stockage

    p = _poste(request)
    b = await request.json()
    op, a = str(b.get("op", "")), dict(b.get("args") or {})
    if op not in postes_heberges.OPERATIONS_BASE:
        raise HTTPException(400, f"Opération refusée : {op}")
    projet = await anyio.to_thread.run_sync(projet_actif)
    a.pop("collection", None)
    a.pop("colonnes", None)
    if op == "versions":  # liste légère (clé, version) : la synchronisation ne relit le texte que de ce qui a changé
        op, a["colonnes"] = "lister", "cle,version"
    if op == "lire_docs":
        a["cles"] = [str(c) for c in a.get("cles") or [] if stockage.dans_le_perimetre(str(c)) and ".." not in str(c).split("/")][:200]
    a["projet"] = projet
    if op in ("inserer", "mettre_a_jour", "historiser"):
        a["par"] = f"connecteur:{p['nom']}"[:80]
    if op == "deposer_image":
        import base64 as b64

        a["octets"] = b64.b64decode(a.get("octets") or "")
    if "cle" in a or "rel" in a:
        cle = a.get("cle", a.get("rel", ""))
        if not stockage.dans_le_perimetre(cle) or ".." in cle.split("/"):
            raise HTTPException(400, f"Chemin hors de la connaissance du projet : {cle}")
    base = stockage.Supabase()
    if op == "deposer_image":
        from atelier.domain import hebergement

        reglage = await anyio.to_thread.run_sync(lambda: hebergement.lire(base, projet))
        if not hebergement.image_partageable(a.get("rel", ""), reglage):
            return {"projet": projet, "resultat": None, "ignoree": True}  # le réglage du projet refuse cette image
    try:
        if op == "deposer_image" and not _SEAU_PRET:
            await anyio.to_thread.run_sync(base.assurer_seau)  # seau privé des images, créé une fois
            _SEAU_PRET.append(True)
        r = await anyio.to_thread.run_sync(lambda: getattr(base, op)(**a))
    except stockage.Conflit as e:
        raise HTTPException(409, str(e)) from e
    except TypeError as e:
        raise HTTPException(400, f"Arguments refusés : {e}") from e
    except RuntimeError as e:
        raise HTTPException(503, f"Base : {e}") from e
    if op != "lister":
        _MIROIRS.pop(projet, None)  # cette instance relira la base au prochain écran
    return {"projet": projet, "resultat": r}


_POSTE_VU: dict = {}


async def relayer(scope, receive, send) -> bool:
    """Demande d'un chemin du poste quand un poste est en ligne : déposée pour le connecteur, réponse attendue puis
    renvoyée telle quelle. Faux si aucun poste n'est en ligne (le chemin suit alors son traitement habituel)."""
    import anyio

    from atelier.domain import postes_heberges

    if not postes_heberges.relaye(scope["path"]) or not supabase_configure():
        return False
    t0 = time.monotonic()
    try:
        poste = _POSTE_VU.get("poste") if time.monotonic() - _POSTE_VU.get("t", 0) < 5 else None
        if not poste:  # le poste en ligne est relu au plus toutes les 5 s par instance : une lecture de base de moins par page
            poste = await anyio.to_thread.run_sync(lambda: postes_heberges.poste_en_ligne(tables()))
            _POSTE_VU.update(t=time.monotonic(), poste=poste)
    except Exception:  # noqa: BLE001 — base injoignable ou tables absentes : traitement habituel du chemin
        return False
    if not poste:
        return False
    corps = b""
    while True:
        m = await receive()
        corps += m.get("body", b"")
        if not m.get("more_body"):
            break
    chemin = scope["path"] + (("?" + scope["query_string"].decode("latin-1")) if scope.get("query_string") else "")
    entetes = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    try:
        t1 = time.monotonic()
        cid = await anyio.to_thread.run_sync(lambda: postes_heberges.deposer(
            tables(), poste["id"], scope["method"], chemin, corps, entetes.get("content-type", "")))
        t2 = time.monotonic()
        r = await anyio.to_thread.run_sync(lambda: postes_heberges.attendre(tables(), cid))
        t3 = time.monotonic()
    except RuntimeError as e:
        await JSONResponse({"detail": f"Base : {e}"}, status_code=503)(scope, receive, send)
        return True
    if r is None:
        await JSONResponse({"detail": f"Le poste « {poste['nom']} » n'a pas répondu à temps."}, status_code=504)(scope, receive, send)
        return True
    from starlette.responses import Response

    duree = f"poste;dur={(t1 - t0) * 1000:.0f}, depot;dur={(t2 - t1) * 1000:.0f}, attente;dur={(t3 - t2) * 1000:.0f}"
    await Response(r["corps"], status_code=r["statut"], media_type=r["type"],
                   headers={"X-Poste": poste["id"], "Cache-Control": "no-store", "Server-Timing": duree})(scope, receive, send)
    return True


# --------------------------------------------------------------------------- MCP hébergé (phase 3)
# Cursor / Claude Code du poste : https://<domaine>/api/mcp, en-tête « Authorization: Bearer <jeton du poste> ».
# Outils de connaissance en lecture : ici, sur le miroir ; tous les autres : relayés au connecteur de ce poste.
_MCP: list = []


def _mcp_ici(fn, k: dict):
    with _ECRITURE:
        miroir(projet_actif(), fraicheur_s=2.0)
        return fn(**k)


def _mcp_relayer(poste: dict, nom: str, k: dict, client: str) -> dict:
    from atelier.adapters.mcp import heberge
    from atelier.domain import postes_heberges

    t = tables()
    frais = (t.lire("postes", id=poste["id"]) or [poste])[0]
    if not postes_heberges.en_ligne(frais):
        return {"ok": False, "erreur": f"Le connecteur du poste « {poste['nom']} » n'est pas en ligne : lance « python -m connecteur » sur ce poste."}
    cid = postes_heberges.deposer(t, poste["id"], "MCP", nom, heberge.corps_relais(k, client), "application/json")
    r = postes_heberges.attendre(t, cid, delai_s=heberge.ATTENTE_OUTIL_S)
    if r is None:
        return {"ok": False, "erreur": f"Le poste n'a pas répondu dans les {heberge.ATTENTE_OUTIL_S} s."}
    try:
        return json.loads(r["corps"].decode("utf-8"))
    except ValueError:
        return {"ok": False, "erreur": f"Réponse illisible du poste ({r['statut']})."}


class ServeurMCP:
    """ASGI : jeton du poste vérifié, puis requête MCP traitée sans état (un gestionnaire par requête : rien ne
    survit entre deux appels d'une fonction Vercel)."""

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        import anyio
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

        from atelier.adapters.mcp import heberge
        from atelier.domain import postes_heberges

        h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        a = h.get("authorization", "")
        try:
            poste = await anyio.to_thread.run_sync(
                lambda: postes_heberges.poste_du_jeton(tables(), a[7:].strip() if a.lower().startswith("bearer ") else ""))
        except PermissionError as e:
            return await JSONResponse({"detail": str(e)}, status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
        except (HTTPException, RuntimeError) as e:
            return await JSONResponse({"detail": f"Base : {getattr(e, 'detail', e)}"}, status_code=503)(scope, receive, send)
        if not _MCP:
            _MCP.append(heberge.construire(lambda fn, k: _mcp_ici(fn, k), lambda *a: _mcp_relayer(*a)))
        mcp = _MCP[0]
        heberge.poste_courant.set(poste)
        heberge.client_courant.set(h.get("user-agent", "")[:80])
        gestionnaire = StreamableHTTPSessionManager(app=mcp._mcp_server, event_store=None, json_response=True, stateless=True)
        async with gestionnaire.run():
            await gestionnaire.handle_request({**scope, "path": "/", "raw_path": b"/"}, receive, send)


from starlette.routing import Route  # noqa: E402

for _chemin in ("/api/mcp", "/api/mcp/"):  # route ASGI brute (pas un Mount : « /api/mcp » sans barre finale doit répondre)
    app.router.routes.append(Route(_chemin, endpoint=ServeurMCP(), methods=["GET", "POST", "DELETE"]))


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
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        # un chemin du poste lui est relayé même si le serveur a sa route (liste des parcours) : elle ne sert qu'hors ligne
        if await relayer(scope, receive, send):
            return
        if self._est_propre(scope):
            return await self.app(scope, receive, send)
        if await vignette_du_storage(scope, receive, send):
            return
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
