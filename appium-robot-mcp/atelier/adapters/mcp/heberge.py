"""MCP hébergé de QA Intelligent (phase 3, docs/HEBERGEMENT_VERCEL.md).

Cursor et Claude Code du poste se connectent à https://<domaine>/api/mcp (HTTP streamable, sans état), avec le jeton
de leur poste. Mêmes outils, mêmes noms, mêmes signatures que le MCP local (atelier/adapters/facade.py) ; les règles
sont servies par le serveur (outil cursor_regles).

Où s'exécute un outil :
- outils de connaissance en lecture (EXECUTES_ICI) : sur le serveur, sur le miroir du projet de la base ;
- tous les autres (téléphone, navigateur, session Discovery, runs, code des tests, données de test, Xray / Jira,
  propositions à valider dans l'atelier, écritures) : relayés au connecteur du poste du jeton, exécutés dans son
  atelier ; la connaissance qu'ils écrivent revient à la base par la synchronisation du connecteur.
Un outil inconnu de cette liste va au poste : on ne l'exécute jamais par défaut sur le serveur.
"""
from __future__ import annotations

import base64
import contextvars
import functools
import inspect
import json

from atelier.adapters import facade

# Outils de connaissance en lecture seule, sans appareil, sans secret, sans service externe : exécutés par le serveur
EXECUTES_ICI = frozenset({
    "map_apps", "list_screens", "screen_info", "map_tags_report", "knowledge_graph", "mbt_chemins", "impact_analysis",
    "coverage_report", "automation_flow", "discovery_parcours_cadre", "tnr_conventions", "technologies_disponibles",
    "cerveau_application", "parcours_lister", "parcours_etat", "cursor_regles", "coverage_ui", "knowledge_entites",
    "failure_connaissance",
})
ATTENTE_OUTIL_S = 270  # un run de tests ou une exploration peut durer : fonction Vercel réglée à 300 s

INSTRUCTIONS = ("QA Intelligent hébergé. Les outils de connaissance lisent le projet de la base ; les outils du téléphone, "
                "des sessions Discovery et des runs s'exécutent sur le poste de l'utilisateur (connecteur en ligne requis). "
                "Lire d'abord les règles du projet avec l'outil cursor_regles.")

poste_courant: contextvars.ContextVar[dict | None] = contextvars.ContextVar("poste_courant", default=None)
client_courant: contextvars.ContextVar[str] = contextvars.ContextVar("client_courant", default="")


def ici(nom: str) -> bool:
    return nom in EXECUTES_ICI


# --------------------------------------------------------------------------- résultats transportables
def emballer(r) -> dict:
    """Résultat d'un outil → JSON transportable (images en base64)."""
    from mcp.server.fastmcp import Image

    if isinstance(r, Image):
        return {"image": base64.b64encode(r.data or b"").decode("ascii"), "format": r._format or "png"}
    return {"valeur": r}


def deballer(d: dict):
    from mcp.server.fastmcp import Image

    if "image" in d:
        return Image(data=base64.b64decode(d["image"]), format=d.get("format") or "png")
    return d.get("valeur")


def executer_sur_le_poste_local(nom: str, args: dict, client: str = "") -> dict:
    """Côté connecteur : exécute l'outil dans l'atelier du poste. Rend {ok, resultat} ou {ok: False, erreur}."""
    outils = {f.__name__: f for f in facade.OUTILS}
    if nom not in outils:
        return {"ok": False, "erreur": f"Outil inconnu : {nom}"}
    from atelier.domain import agent_mcp

    jeton = agent_mcp.definir(client or "Agent MCP (hébergé)")
    try:
        return {"ok": True, "resultat": emballer(outils[nom](**(args or {})))}
    except Exception as e:  # noqa: BLE001 — l'erreur est rendue à l'agent, lisible
        return {"ok": False, "erreur": f"{type(e).__name__}: {e}"[:2000]}
    finally:
        agent_mcp.reinitialiser(jeton)


# --------------------------------------------------------------------------- serveur
def construire(executer_ici, relayer):
    """FastMCP sans état. executer_ici(fn, kwargs) → résultat ; relayer(poste, nom, kwargs, client) → dict du poste."""
    import anyio
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("qa-intelligent", instructions=INSTRUCTIONS, stateless_http=True, json_response=True)

    def enveloppe(fn):
        nom = fn.__name__

        @functools.wraps(fn)
        async def outil(*a, **k):
            k = dict(inspect.signature(fn).bind_partial(*a, **k).arguments)
            if ici(nom):
                return await anyio.to_thread.run_sync(lambda: executer_ici(fn, k))
            poste = poste_courant.get()
            if not poste:
                raise RuntimeError("Aucun poste associé à ce jeton.")
            client = client_courant.get()
            r = await anyio.to_thread.run_sync(lambda: relayer(poste, nom, k, client))
            if not r.get("ok"):
                raise RuntimeError(r.get("erreur") or "Échec sur le poste.")
            return deballer(r.get("resultat") or {})

        return outil

    for fn in facade.OUTILS:
        mcp.tool(name=fn.__name__, description=inspect.cleandoc(fn.__doc__ or ""))(enveloppe(fn))
    return mcp


def corps_relais(args: dict, client: str) -> bytes:
    return json.dumps({"args": args, "client": client}, ensure_ascii=False, default=str).encode("utf-8")
