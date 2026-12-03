"""Workspace-QA : le dossier de travail du poste, où Claude Code est lancé.

    Workspace-QA/
      CLAUDE.md     règles de travail avec QA Intelligent (relu par Claude Code à l'ouverture)
      .mcp.json     MCP hébergé de QA Intelligent : URL + commande qui fournit l'en-tête d'accès (headersHelper),
                    jamais le jeton lui-même (il reste dans le coffre du système)
      <projet>/     copie du projet, synchronisée avec la base par le connecteur ; ce qui ne va jamais dans la base
                    (patrimoine Xray, US Jira, données de test) reste ici, sur le poste

Rien n'est approuvé à la place de l'utilisateur : à la première ouverture, Claude Code demande de faire confiance au
dossier et d'activer le serveur MCP du .mcp.json ; c'est à lui de l'accepter.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

NOM_MCP = "qa-intelligent"
MARQUE = "<!-- qa-intelligent:workspace -->"  # CLAUDE.md écrit par le connecteur : mis à jour ; sinon jamais écrasé

CLAUDE_MD = MARQUE + """
# Workspace-QA — QA Intelligent

Ce dossier contient le travail de test du poste. Chaque sous-dossier est un projet QA Intelligent, synchronisé avec
la base par le connecteur (« Démarrer le connecteur »).

## Outils
- Le serveur MCP **qa-intelligent** (déclaré dans `.mcp.json`) donne tous les outils de l'atelier : connaissance de
  l'application, parcours, BDD, Discovery, téléphone, runs, US, Xray.
- Commencer par l'outil `cursor_regles` : il rend les règles du projet à suivre.
- Les outils du téléphone, du navigateur, des runs, de Jira et de Xray s'exécutent sur ce poste : le connecteur doit
  être démarré. Les outils de connaissance répondent même sans lui.

## Règles
- Passer par les outils de l'atelier plutôt que modifier les fichiers des projets à la main : ce qui est écrit par
  les outils est versionné et partagé avec l'équipe.
- Ne jamais écrire de mot de passe, de jeton ni de clé dans ce dossier ou dans un message.
- Rien n'est publié vers Xray ou Jira sans l'accord de l'utilisateur.
- Restent sur le poste, jamais dans la base : `patrimoine/` (copie Xray), `testabilite/` (US Jira),
  `discovery/donnees/` (données de test).
"""


def commande_entetes() -> str:
    """Commande lancée par Claude Code à chaque connexion pour obtenir l'en-tête d'accès (le jeton lu dans le coffre)."""
    principal = Path(__file__).resolve().parent / "__main__.py"
    return f'"{sys.executable}" "{principal}" entetes'


def entree_mcp(url: str) -> dict:
    return {"type": "http", "url": url.rstrip("/") + "/api/mcp", "headersHelper": commande_entetes()}


def _ecrire(f: Path, texte: str) -> None:
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(texte, "utf-8")
    os.replace(tmp, f)


def preparer(dossier: Path, url: str) -> dict:
    """Crée ou met à jour Workspace-QA (idempotent). Rend ce qui a été fait."""
    fait = []
    if not dossier.exists():
        dossier.mkdir(parents=True)
        fait.append(f"dossier créé : {dossier}")
    md = dossier / "CLAUDE.md"
    actuel = md.read_text("utf-8") if md.exists() else None
    if actuel is None or (actuel.startswith(MARQUE) and actuel != CLAUDE_MD):
        _ecrire(md, CLAUDE_MD)
        fait.append("CLAUDE.md " + ("créé" if actuel is None else "mis à jour"))
    f = dossier / ".mcp.json"
    try:
        d = json.loads(f.read_text("utf-8")) if f.exists() else {}
    except ValueError:
        return {"fait": fait, "erreur": f"{f} illisible : il n'est pas modifié (le corriger ou le supprimer)."}
    voulu = entree_mcp(url)
    if (d.get("mcpServers") or {}).get(NOM_MCP) != voulu:
        existait = f.exists()
        d.setdefault("mcpServers", {})[NOM_MCP] = voulu  # les autres serveurs déclarés par l'utilisateur sont gardés
        _ecrire(f, json.dumps(d, indent=2, ensure_ascii=False) + "\n")
        fait.append(".mcp.json " + ("mis à jour" if existait else "créé"))
    return {"fait": fait, "erreur": ""}
