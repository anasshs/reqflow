"""API hébergée de QA Intelligent (Vercel, phase 0 : docs/HEBERGEMENT_VERCEL.md).

Fonction Python unique (toutes les routes /api/* y sont réécrites par vercel.json). Lit Supabase par son API REST
(PostgREST) avec la clé de service, sans dépendance de plus que FastAPI. Variables d'environnement Vercel :
SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (jamais dans le dépôt, jamais renvoyées par l'API).

Les écrans pas encore portés répondent 501 avec un message lisible : QAFlow l'affiche à la place du contenu.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

VERSION = "0.1.0-phase0"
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


# --------------------------------------------------------------------------- routes
@app.get("/api/sante")
def sante() -> dict:
    base = "non configurée"
    if supabase_configure():
        try:
            lire_table("organisations", limit="1")
            base = "ok"
        except HTTPException as e:
            base = e.detail
    return {"ok": True, "version": VERSION, "base": base}


@app.get("/api/projets")
def projets() -> dict:
    ps = lire_table("projets", order="nom.asc")
    return {"projets": [{"id": p["id"], "nom": p["nom"], "xray_projet": p.get("xray_projet", ""),
                         "jira_projet": p.get("jira_projet", ""), "jira_url": p.get("jira_url", "")} for p in ps],
            "actif": ps[0]["id"] if ps else "", "fichier": "base hébergée", "journal": []}


@app.get("/api/qaflow/accueil")
def accueil() -> dict:
    ps = lire_table("projets", order="nom.asc")
    apps = lire_table("applications", projet_id=f"eq.{ps[0]['id']}", order="nom.asc") if ps else []
    a = apps[0] if apps else None
    application = {"slug": a["slug"], "nom": a["nom"], "version": a.get("version", ""), "plateformes": a.get("plateformes") or [],
                   "type": a.get("type", "")} if a else None
    return {"application": application,
            "applications": [{"slug": x["slug"], "nom": x["nom"]} for x in apps],
            "jira_url": ps[0].get("jira_url", "") if ps else "",
            "agent": {"pret": False, "comment": "", "raison": "Aucun poste relié : le connecteur arrive à la phase 2.",
                      "a_faire": "", "nom": ""},
            "centre": {"executions": 0, "en_cours": 0, "en_file": 0, "passes": 0, "echecs": 0, "taux_reussite": None,
                       "duree_moyenne_s": None, "instables": 0, "runners_actifs": 0},
            "executions": [], "plans": [], "release": None,
            "activite": {"a_decider": 0, "en_cours": 0, "echec": 0}}


@app.api_route("/api/{reste:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def pas_encore(reste: str, request: Request) -> JSONResponse:
    return JSONResponse({"detail": "Pas encore disponible dans la version hébergée (phase 0)."}, status_code=501)
