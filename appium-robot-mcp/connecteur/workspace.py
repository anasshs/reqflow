"""Workspace-QA : le dossier de travail du poste, où Claude Code est lancé.

    Workspace-QA/
      CLAUDE.md     règles de travail avec QA Intelligent (relu par Claude Code à l'ouverture)
      .mcp.json     MCP hébergé de QA Intelligent : URL + commande qui fournit l'en-tête d'accès (headersHelper),
                    jamais le jeton lui-même (il reste dans le coffre du système)
      <projet>/     copie du projet, synchronisée avec la base par le connecteur ; ce qui ne va jamais dans la base
                    (patrimoine Xray, US Jira, données de test) reste ici, sur le poste
        Automatisation/   le code des tests (tests, resources, data…) : un seul dossier, le « dépôt de tests » des
                          applications (Paramètres › Application › Dépôts de tests, chemin relatif au projet) ;
                          le client le change là, par exemple vers le clone de son dépôt GitLab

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


AUTOMATISATION = "Automatisation"
# dossiers de code qu'un projet range à sa racine tant qu'aucun dépôt n'est déclaré (atelier/domain/projet.CODE)
DOSSIERS_CODE = ("tests", "resources", "libraries", "data", "args", "uiautomator", "espresso", "xcuitest")


def ranger_automatisation(projet: Path) -> list[str]:
    """Un seul dossier pour le code des tests : les dossiers de code restés à la racine du projet vont dans
    Automatisation/ (ensemble : leurs chemins relatifs, ../resources…, restent bons), et chaque application sans dépôt
    déclaré reçoit Automatisation comme dépôt (chemin relatif : le même chez chaque membre de l'équipe). Une application
    qui a déjà un dépôt (un clone GitLab, réglé dans Paramètres) n'est pas touchée."""
    import shutil

    import yaml

    fait = []
    cible = projet / AUTOMATISATION
    for nom in DOSSIERS_CODE:
        src = projet / nom
        if src.is_dir() and not (cible / nom).exists():
            cible.mkdir(exist_ok=True)
            shutil.move(str(src), str(cible / nom))
            fait.append(f"{nom}/ rangé dans {AUTOMATISATION}/")
    for fiche in sorted((projet / "app_map").glob("*/app.yaml")):
        try:
            cfg = yaml.safe_load(fiche.read_text("utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue  # fiche illisible : jamais réécrite à l'aveugle
        if not isinstance(cfg, dict) or cfg.get("depot") or cfg.get("depots"):
            continue
        texte = fiche.read_text("utf-8")
        # ajout en fin de fiche : le reste (commentaires, ordre) est gardé tel quel
        _ecrire(fiche, texte + ("" if texte.endswith("\n") else "\n") + f"depot:\n  dossier: {AUTOMATISATION}\n")
        fait.append(f"dépôt de « {cfg.get('nom') or fiche.parent.name} » : {AUTOMATISATION}")
    return fait
