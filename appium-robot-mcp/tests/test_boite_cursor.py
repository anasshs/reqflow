"""Boîte de demandes à Cursor : dépôt depuis l'atelier, prise par l'agent (MCP), compte rendu ; lancement de l'agent
Cursor en ligne de commande (commande réglable, jamais de shell)."""
from __future__ import annotations

import os
import stat
import sys
import threading
import time

import pytest


@pytest.fixture

def boite(projet, monkeypatch):
    from atelier.integrations import boite_cursor

    monkeypatch.delenv("ATELIER_CURSOR_CLI", raising=False)
    monkeypatch.delenv("ATELIER_CURSOR_CLI_ARGS", raising=False)
    # indépendant du poste : un agent Cursor réellement installé (« agent » dans le PATH) ne doit pas être trouvé ; seul le
    # faux agent du test l'est, et il est lancé par Python (un script .py ne s'exécute pas tel quel sous Windows)
    import subprocess

    vrai_run = subprocess.run
    monkeypatch.setattr(boite_cursor.shutil, "which", lambda c, *a, **k: c if str(c).endswith("faux_agent.py") and os.path.exists(c) else None)
    monkeypatch.setattr(boite_cursor.subprocess, "run",
                        lambda cmd, *a, **k: vrai_run([sys.executable, *cmd] if str(cmd[0]).endswith(".py") else cmd, *a, **k))
    class FauxPopen(subprocess.Popen):  # lancement interruptible de l'agent (Arrêter) : même faux agent ; une classe, car
        def __init__(self, cmd, *a, **k):  # d'autres modules utilisent subprocess.Popen comme type (Popen[bytes])
            super().__init__([sys.executable, *cmd] if str(cmd[0]).endswith(".py") else cmd, *a, **k)

    monkeypatch.setattr(boite_cursor.subprocess, "Popen", FauxPopen)
    return boite_cursor


def _faux_agent(dossier, code_retour=0):
    """Faux agent en ligne de commande : écrit ses arguments (un par ligne) et son dossier de travail."""
    f = dossier / "faux_agent.py"
    f.write_text(f"#!{sys.executable}\nimport os, sys\nprint('ARGS=' + '|'.join(sys.argv[1:]))\nprint('CWD=' + os.getcwd())\n"
                 f"sys.stderr.write('refus du serveur')\nsys.exit({code_retour})\n", "utf-8")
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return str(f)


def test_depot_prise_et_compte_rendu(boite):
    from atelier.adapters import facade

    assert facade.atelier_demande_suivante(0)["demande"] is None and boite.etat()["ecoute"]["active"] is True
    boite.regler_envoi("boite")
    a = boite.deposer("Keywords de DEMO-1", "Vérifie les keywords du scénario DEMO-1.", ["studio_juger_keywords"], "#bdd/DEMO-1")
    b = boite.deposer("Doublons de DEMO-2", "Vérifie les doublons de l'US DEMO-2.")
    assert boite.etat()["en_attente"] == 2 and a["statut"] == "en attente"
    r = facade.atelier_demande_suivante(0)                                   # la plus ancienne d'abord
    assert r["demande"] == {"id": a["id"], "titre": "Keywords de DEMO-1", "texte": "Vérifie les keywords du scénario DEMO-1." + _q(a["id"]),
                            "attendus": ["studio_juger_keywords"]} and r["restantes"] == 1 and "atelier_demande_terminee" in r["consigne"]
    assert boite.annuler(b["id"])["statut"] == "annulée"
    assert facade.atelier_demande_suivante(0)["demande"] is None             # une demande annulée n'est jamais servie
    fin = facade.atelier_demande_terminee(a["id"], "2 étapes jugées, 1 keyword à reprendre ; contact : test@exemple.fr")
    assert fin["statut"] == "terminée" and "atelier_demande_suivante" in fin["consigne"]
    with pytest.raises(ValueError, match="déjà terminée"):                  # une demande finie n'a plus rien à arrêter
        boite.annuler(a["id"])
    d = {x["id"]: x for x in boite.etat()["demandes"]}
    assert d[a["id"]]["resultat"].startswith("2 étapes jugées") and "test@exemple.fr" not in d[a["id"]]["resultat"]   # résumé masqué
    with pytest.raises(ValueError, match="seule une demande prise"):
        facade.atelier_demande_terminee(a["id"], "encore")
    with pytest.raises(KeyError):
        facade.atelier_demande_terminee("DC-inconnue", "x")
    with pytest.raises(ValueError, match="vide"):
        boite.deposer("x", "  ")


def test_l_agent_attend_puis_recoit(boite, monkeypatch):
    threading.Timer(0.3, lambda: boite.deposer("Tardive", "Demande déposée pendant l'attente.", mode="boite")).start()
    t0 = time.time()
    r = boite.suivante(attente_s=5, pause=0.05)
    assert r["demande"]["titre"] == "Tardive" and 0.2 < time.time() - t0 < 3
    t0 = time.time()
    assert boite.suivante(attente_s=1, pause=0.05)["demande"] is None and 0.9 < time.time() - t0 < 2.5   # rend la main
    monkeypatch.setattr(boite, "ATTENTE_MAX_S", 1)                                                         # plafond : jamais plus (40 s en vrai)
    t0 = time.time()
    assert boite.suivante(attente_s=10_000, pause=0.05)["demande"] is None and time.time() - t0 < 2.5
    assert boite.etat()["demandes"][0]["statut"] == "prise"


def test_ligne_de_commande(boite, projet, monkeypatch, tmp_path):
    assert boite.cli()["trouvee"] is False
    with pytest.raises(FileNotFoundError, match="introuvable"):
        boite.deposer("x", "Analyse l'US DEMO-3.", mode="cli")
    assert boite.etat()["demandes"] == []                                    # commande absente : rien n'est déposé
    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    monkeypatch.setenv("ATELIER_CURSOR_CLI_ARGS", "-p --output-format text")
    with pytest.raises(ValueError, match=r"\{demande\}"):
        boite.deposer("x", "Analyse l'US DEMO-3.", mode="cli")
    monkeypatch.delenv("ATELIER_CURSOR_CLI_ARGS")
    c = boite.cli()
    assert c["trouvee"] and c["arguments"] == "-p {demande} --output-format json --approve-mcps --trust" and "--force" not in c["arguments"]
    piege = 'Analyse l\'US DEMO-3 ; rm -rf / && echo "$(whoami)" `id`'
    d = boite.deposer("Analyse", piege, mode="cli", attendre=True)
    assert d["statut"] == "terminée" and d["mode"] == "cli"
    # la demande est UN argument, tel quel : aucun shell ne l'interprète ; l'agent tourne dans le projet de tests
    assert _un_argument(d, f"ARGS=-p|{piege}", "|--output-format|json|--approve-mcps|--trust\n")
    assert f"CWD={os.path.realpath(projet)}" in d["resultat"]
    assert boite.suivante(0)["demande"] is None                              # une demande « cli » n'est jamais servie par la boîte
    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path, code_retour=3))
    d = boite.deposer("Analyse", "Analyse l'US DEMO-4.", mode="cli", attendre=True)
    assert d["statut"] == "échouée" and d["erreur"] == "refus du serveur"


def test_routes_web(boite, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from web_app_loader import charger_app_web

    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    e = c.get("/api/cursor/boite").json()
    assert e["en_attente"] == 0 and e["ecoute"]["active"] is False and e["cli"]["trouvee"] is False and e["envoi"] == "lien"
    assert c.post("/api/cursor/boite", json={"titre": "x", "texte": "y"}).status_code == 400              # mode « lien » : rien à déposer
    assert c.post("/api/cursor/envoi", json={"envoi": "cli"}).status_code == 400                          # commande absente sur ce poste
    assert c.post("/api/cursor/envoi", json={"envoi": "boite"}).json()["envoi"] == "boite"
    d = c.post("/api/cursor/boite", json={"titre": "Keywords", "texte": "Vérifie les keywords.", "attendus": ["studio_juger_keywords"]}).json()
    assert d["statut"] == "en attente" and c.get("/api/cursor/boite").json()["en_attente"] == 1
    assert c.post("/api/cursor/boite", json={"titre": "x", "texte": "y", "mode": "cli"}).status_code == 400   # commande absente
    assert c.post(f"/api/cursor/boite/{d['id']}/annuler").json()["statut"] == "annulée"
    assert c.post(f"/api/cursor/boite/{d['id']}/annuler").status_code == 400


def test_mode_d_envoi_regle_une_fois_pour_le_projet(boite, projet, monkeypatch, tmp_path):
    assert boite.envoi() == "lien" and set(boite.etat()["envois"]) == {"lien", "boite", "cli"}
    with pytest.raises(ValueError, match="rien n'est déposé"):
        boite.deposer("x", "Analyse l'US DEMO-5.")                           # mode « lien » : la demande s'ouvre dans le chat
    with pytest.raises(ValueError, match="Mode d'envoi"):
        boite.regler_envoi("pigeon")
    with pytest.raises(FileNotFoundError):
        boite.regler_envoi("cli")                                            # refusé tant que la commande manque sur ce poste
    assert boite.regler_envoi("boite")["envoi"] == "boite"
    assert (projet / "atelier_cursor.yaml").read_text("utf-8").strip() == "envoi: boite"      # dans le projet : toute l'équipe
    assert boite.deposer("x", "Analyse l'US DEMO-5.")["mode"] == "boite"                        # plus rien à choisir
    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    boite.regler_envoi("cli")
    assert boite.deposer("x", "Analyse l'US DEMO-6.", attendre=True)["statut"] == "terminée"
    (projet / "atelier_cursor.yaml").write_text("envoi: [illisible", "utf-8")
    assert boite.envoi() == "lien"                                           # réglage illisible : retour au chat, jamais d'erreur


def test_lanceur_windows_la_demande_passe_par_un_fichier(boite, projet, monkeypatch, tmp_path):
    """Sous Windows « agent » est un script .cmd : l'interpréteur de commandes réinterpréterait guillemets, %, & et |.
    La demande est écrite dans le projet ; l'argument n'est plus qu'une consigne courte sans caractère spécial."""
    import re

    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    assert boite._lanceur_script("/usr/bin/agent") is False                       # exécutable : argument direct, comme avant
    with monkeypatch.context() as m:                                              # os.name remis tout de suite : le reste du test tourne sous son vrai système
        m.setattr(boite.os, "name", "nt")
        assert boite._lanceur_script(r"C:\Users\x\AppData\Local\cursor-agent\agent.CMD") and not boite._lanceur_script(r"C:\outils\agent.exe")
    monkeypatch.setattr(boite, "_lanceur_script", lambda exe: True)
    piege = 'Analyse l\'US DEMO-3 "plafond" & del /q * | echo %USERPROFILE% ^ fin'
    d = boite.deposer("Analyse", piege, mode="cli", attendre=True)
    arg = d["resultat"].split("ARGS=-p|", 1)[1].split("|--output-format", 1)[0]
    assert arg == f"Lis le fichier studio/demandes_cursor/{d['id']}.md du projet et execute la demande qu il contient, avec les regles de l atelier."
    assert re.fullmatch(r"[A-Za-z0-9 ./_,-]+", arg)                               # rien que l'interpréteur de commandes puisse réinterpréter
    assert (projet / "studio" / "demandes_cursor" / f"{d['id']}.md").read_text("utf-8") == piege + _q(d["id"])
    boite.regler_envoi("cli")                                                     # le réglage n'écrit aucun fichier de demande
    assert len(list((projet / "studio" / "demandes_cursor").glob("*.md"))) == 1


def test_cursor_ia_de_l_atelier_reglable_sans_variable(boite, projet, monkeypatch):
    """Les boutons « Demander à Cursor » dépendent du fournisseur d'IA : réglable dans les paramètres, sans variable
    d'environnement à taper avant de lancer l'atelier ; la variable, quand elle existe, s'impose."""
    from fastapi.testclient import TestClient

    from atelier.intelligence import fournisseur_ia
    from web_app_loader import charger_app_web

    monkeypatch.delenv("IA_FOURNISSEUR", raising=False)
    ia = boite.etat()["ia"]
    assert ia["fournisseur"] == "aucun" and ia["boutons_cursor"] is False and "cocher" in ia["aide"] and ia["impose"] == ""
    boite.regler_envoi("boite")
    assert boite.regler_ia(True)["ia"] == {"fournisseur": "cursor", "boutons_cursor": True, "impose": "", "aide": ""}
    assert fournisseur_ia.fournisseur() == "cursor" and fournisseur_ia.etat()["appel_direct"] is False
    assert (projet / "atelier_cursor.yaml").read_text("utf-8").split() == ["envoi:", "boite", "ia:", "cursor"]   # les deux réglages cohabitent
    assert boite.regler_envoi("lien")["ia"]["boutons_cursor"] is True and boite.envoi() == "lien"                # l'un n'efface pas l'autre
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    assert c.post("/api/cursor/envoi", json={"envoi": "boite", "ia_cursor": False}).json()["ia"]["fournisseur"] == "aucun"
    assert c.post("/api/cursor/envoi", json={"envoi": "boite", "ia_cursor": True}).json()["ia"]["boutons_cursor"] is True
    # la variable de l'entreprise s'impose, et le réglage du projet ne peut pas la contourner
    monkeypatch.setenv("IA_FOURNISSEUR", "aucun")
    assert fournisseur_ia.fournisseur() == "aucun" and boite.etat()["ia"]["impose"] == "aucun"
    with pytest.raises(ValueError, match="imposé par la variable"):
        boite.regler_ia(True)
    monkeypatch.delenv("IA_FOURNISSEUR")
    (projet / "atelier_cursor.yaml").write_text("ia: anthropic\n", "utf-8")       # un fournisseur à clé ne se règle pas par fichier
    assert fournisseur_ia.fournisseur() == "aucun"


def test_agent_de_l_atelier_cursor_ou_claude_code(boite, projet, monkeypatch):
    """Passer à Claude Code : le choix est gardé pour le projet, les libellés prennent son nom, et les modes d'envoi propres
    à Cursor (lien profond, ligne de commande) basculent sur la boîte de demandes."""
    from fastapi.testclient import TestClient

    from atelier.intelligence import fournisseur_ia
    from web_app_loader import charger_app_web

    monkeypatch.delenv("IA_FOURNISSEUR", raising=False)
    assert boite.agent() == "cursor" and boite.etat()["agent_nom"] == "Cursor"          # historique : Cursor par défaut
    boite.regler_envoi("lien")
    boite.regler_ia(True)
    e = boite.regler_agent("claude_code")
    assert e["agent"] == "claude_code" and e["agent_nom"] == "Claude Code" and e["envoi"] == "boite"
    assert e["ia"]["boutons_cursor"] is True                                            # l'IA de l'atelier reste l'agent MCP
    assert fournisseur_ia.etat()["agent_nom"] == "Claude Code" and "l'agent Claude Code" in fournisseur_ia.etat()["detail"]
    with pytest.raises(ValueError, match="propre à Cursor"):
        boite.regler_envoi("lien")
    boite.regler_ia(False)
    assert "Demander à Claude Code" in boite.etat()["ia"]["aide"]
    with pytest.raises(ValueError, match="Agent"):
        boite.regler_agent("autre")
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    r = c.post("/api/cursor/envoi", json={"agent": "cursor", "ia_cursor": True}).json()  # sans mode d'envoi : le mode courant est gardé
    assert r["agent"] == "cursor" and r["envoi"] == "boite" and r["ia"]["boutons_cursor"] is True
    # bascule depuis la page (Paramètres › IA) : le formulaire renvoie encore le mode « lien » de Cursor
    boite.regler_envoi("lien")
    r = c.post("/api/cursor/envoi", json={"agent": "claude_code", "envoi": "lien", "modele_cursor": "", "ia_cursor": True})
    assert r.status_code == 200, r.text
    assert r.json()["agent"] == "claude_code" and r.json()["envoi"] in ("cli", "boite") and boite.agent() == "claude_code"

def test_ligne_de_commande_serveur_approuve_et_outils_autorises(boite, projet, monkeypatch, tmp_path):
    """Sans fenêtre, l'agent refuse les outils de l'atelier tant que le serveur MCP n'est pas approuvé et que ses outils
    ne sont pas autorisés : l'atelier le vérifie et le dit, au lieu de laisser la demande finir sur des refus."""
    import json
    import types
    from pathlib import Path

    assert boite.verifier_cli()["trouvee"] is False                          # commande absente : dit quoi installer
    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    vus = []

    def faux(sortie):
        def lanceur(ligne, **kw):
            vus.append((ligne[1:], kw["cwd"]))
            return types.SimpleNamespace(stdout=sortie, stderr="", returncode=0)
        return lanceur

    r = boite.verifier_cli(faux("autre: ready\n\x1b[31mappium-robot: not loaded (needs approval)\x1b[0m\n"))
    assert r["serveur"] == "a_approuver" and r["a_faire"].endswith("mcp enable appium-robot")
    assert vus[-1] == (["mcp", "list"], str(projet))                         # interrogé dans le projet de tests, sans shell
    assert boite.verifier_cli(faux("autre: ready\n"))["serveur"] == "absent"
    assert boite.verifier_cli(faux("appium-robot: error (connection refused)\n"))["serveur"] == "en_erreur"
    r = boite.verifier_cli(faux("appium-robot: ready\n"))
    assert r["serveur"] == "charge" and "Autoriser les outils" in r["a_faire"]   # chargé, mais outils pas encore autorisés

    # autorisation : les seuls outils de l'atelier, les permissions existantes du projet sont conservées
    f = Path(projet) / ".cursor" / "cli.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps({"permissions": {"allow": ["Read(**)", "Write(src/**)"], "deny": ["Shell(rm)"]}, "autre": 1}), "utf-8")
    assert boite.cli()["permissions"]["accordee"] is False and boite.cli()["permissions"]["ecritures_bloquees"] is False
    p = boite.autoriser_outils_cli()
    assert p["accordee"] is True and p["ecritures_bloquees"] is True       # Cursor écrit par l'atelier, comme Claude Code
    conf = json.loads(f.read_text("utf-8"))
    assert conf == {"permissions": {"allow": ["Read(**)", "Mcp(appium-robot:*)"], "deny": ["Shell(rm)", "Write(**)"]}, "autre": 1}
    boite.autoriser_outils_cli()
    assert json.loads(f.read_text("utf-8")) == conf                          # sans doublon
    assert boite.verifier_cli(faux("appium-robot: ready\n"))["a_faire"] == ""
    f.write_text("{pas du json", "utf-8")
    assert boite.cli()["permissions"]["erreur"]
    with pytest.raises(ValueError, match="illisible"):
        boite.autoriser_outils_cli()
    assert f.read_text("utf-8") == "{pas du json"                            # jamais écrasé


def test_routes_ligne_de_commande(boite, projet, monkeypatch):
    from fastapi.testclient import TestClient

    from web_app_loader import charger_app_web

    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    assert c.post("/api/cursor/cli/verifier").json()["trouvee"] is False
    assert c.post("/api/cursor/cli/autoriser").json()["accordee"] is True
    assert c.get("/api/cursor/boite").json()["cli"]["permissions"]["accordee"] is True


def test_option_force_choix_explicite(boite, projet, monkeypatch, tmp_path):
    """--force n'est jamais mis par défaut ; l'automaticien peut l'activer pour le projet quand l'agent refuse les outils."""
    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    assert boite.cli()["force"] is False and "--force" not in boite.cli()["arguments"]
    assert boite.regler_force(True)["cli"]["force"] is True
    d = boite.deposer("Analyse", "Analyse l'US DEMO-3.", mode="cli", attendre=True)
    assert _un_argument(d, "ARGS=-p|Analyse l'US DEMO-3.", "|--output-format|json|--approve-mcps|--trust|--force\n")
    monkeypatch.setenv("ATELIER_CURSOR_CLI_ARGS", "-p {demande} --force")
    assert boite.cli()["arguments"] == "-p {demande} --force"                 # jamais en double
    monkeypatch.delenv("ATELIER_CURSOR_CLI_ARGS")
    assert boite.regler_force(False)["cli"]["force"] is False and "--force" not in boite.cli()["arguments"]


def test_claude_code_en_ligne_de_commande(boite, projet, monkeypatch, tmp_path):
    """Avec Claude Code, une demande part tout de suite en ligne de commande (claude -p) dans le projet de tests, avec le
    MCP de l'atelier (.mcp.json) et ses seuls outils autorisés ; personne n'a à « écouter la boîte »."""
    monkeypatch.setenv("ATELIER_CLAUDE_CLI", _faux_agent(tmp_path))
    monkeypatch.delenv("ATELIER_CLAUDE_CLI_ARGS", raising=False)
    monkeypatch.setattr(boite, "_claude_connecte", lambda: True)
    boite.regler_envoi("lien")
    e = boite.regler_agent("claude_code")
    assert e["envoi"] == "cli" and e["cli"]["trouvee"] and e["cli"]["agent"] == "claude_code"   # lien → ligne de commande
    assert e["cli"]["permissions"]["accordee"]
    boite.regler_envoi("boite")                                            # réglé sur la boîte, mais personne n'écoute
    d = boite.deposer("Construire DEMO-1", "Construis le test DEMO-1.", attendre=True)
    assert d["mode"] == "cli" and d["statut"] == "terminée"                # lancé sans attendre un agent à l'écoute
    args = d["resultat"].split("ARGS=")[1].splitlines()[0].split("|")
    assert args[0] == "-p" and _un_argument(d, "ARGS=-p|Construis le test DEMO-1.", "|--output-format")
    assert args[2:] == ["--output-format", "json", "--mcp-config", ".mcp.json", "--allowedTools", "mcp__appium-robot"]
    assert d["resultat"].split("CWD=")[1].strip().endswith(projet.name)       # lancé dans le projet de tests


def test_boite_ecoutee_reste_la_boite(boite, projet, monkeypatch, tmp_path):
    from atelier.adapters import facade

    monkeypatch.setenv("ATELIER_CLAUDE_CLI", _faux_agent(tmp_path))
    monkeypatch.setattr(boite, "_claude_connecte", lambda: True)
    boite.regler_agent("claude_code")
    boite.regler_envoi("boite")
    facade.atelier_demande_suivante(0)                                     # un agent écoute la boîte
    assert boite.deposer("X", "Fais x.")["mode"] == "boite"


def test_claude_code_absent_dit_comment_l_installer(boite, projet, monkeypatch):
    monkeypatch.setenv("ATELIER_CLAUDE_CLI", "claude-introuvable")
    boite.regler_agent("claude_code")
    assert boite.etat()["envoi"] == "boite"                                # rien d'installé : la boîte, sans erreur
    with pytest.raises(FileNotFoundError, match="npm install -g @anthropic-ai/claude-code"):
        boite.regler_envoi("cli")


def test_claude_code_pas_connecte_la_demande_attend(boite, projet, monkeypatch, tmp_path):
    """Installé mais pas encore connecté (« Not logged in ») : la demande reste dans la boîte au lieu d'échouer."""
    monkeypatch.setenv("ATELIER_CLAUDE_CLI", _faux_agent(tmp_path))
    monkeypatch.setattr(boite, "_claude_connecte", lambda: False)
    assert boite.regler_agent("claude_code")["envoi"] == "boite"
    boite.regler_envoi("cli")
    d = boite.deposer("X", "Fais x.")
    assert d["mode"] == "boite" and d["statut"] == "en attente"


def test_demandes_en_attente_relancees_quand_l_agent_est_pret(boite, projet, monkeypatch, tmp_path):
    """Déposée quand Claude Code n'était pas connecté, la demande attend ; dès qu'il l'est (démarrage de l'atelier, ou
    travail en cours), elle part en ligne de commande au lieu de rester dans la boîte."""
    monkeypatch.setenv("ATELIER_CLAUDE_CLI", _faux_agent(tmp_path))
    connecte = {"v": False}
    monkeypatch.setattr(boite, "_claude_connecte", lambda: connecte["v"])
    boite.regler_agent("claude_code")
    d = boite.deposer("X", "Fais x.")
    assert d["mode"] == "boite" and boite.relancer_en_attente() == []      # pas connecté : elle attend
    assert boite.pret()["pret"] is False and "pas connecté" in boite.pret()["raison"]
    connecte["v"] = True
    assert boite.pret()["pret"] is True
    assert boite.relancer_en_attente() == [d["id"]]
    for _ in range(100):
        x = next(y for y in boite.etat()["demandes"] if y["id"] == d["id"])
        if x["statut"] == "terminée":
            break
        time.sleep(0.05)
    assert x["mode"] == "cli" and x["statut"] == "terminée"



def test_arreter_une_demande_en_cours(boite, monkeypatch):
    """Une demande prise par l'agent en ligne de commande s'arrête : son processus est coupé, elle reste « annulée » (le
    retour tardif du processus ne l'écrase pas) ; au redémarrage, une demande restée « prise » est dite interrompue."""
    import subprocess
    import sys
    import threading

    monkeypatch.setattr(boite, "_ligne", lambda texte, did=None: [sys.executable, "-c", "import time; time.sleep(60)"])
    boite.regler_envoi("boite")
    d = boite.deposer("Longue", "Une demande qui dure.", mode="boite")
    boite._modifier(d["id"], mode="cli")
    fil = threading.Thread(target=boite._executer_cli, args=(d["id"], "Une demande qui dure."), daemon=True)
    fil.start()
    for _ in range(100):
        if d["id"] in boite._PROCESSUS:
            break
        threading.Event().wait(0.05)
    p = boite._PROCESSUS[d["id"]]
    r = boite.annuler(d["id"])
    fil.join(20)
    assert r["statut"] == "annulée" and "Arrêtée" in r["erreur"] and p.poll() is not None and not fil.is_alive()
    assert boite._statut(d["id"]) == "annulée"

    e = boite.deposer("Orpheline", "Prise avant un arrêt de l'atelier.", mode="boite")
    boite._modifier(e["id"], statut="prise", mode="cli")
    s = boite.deposer("En pause", "Attend une réponse de l'automaticien.", mode="boite")
    boite._modifier(s["id"], statut="prise", mode="cli", suspendue=True)
    assert boite.reprendre_au_demarrage() == [e["id"]] and boite._statut(e["id"]) == "échouée"
    assert boite._statut(s["id"]) == "prise"  # en pause sur une question : la réponse la relancera
    assert subprocess  # le module reste utilisé par le lanceur réel


def test_liaison_agent_preparee_au_lancement(projet, monkeypatch, tmp_path):
    """Au lancement (et au changement de projet), l'entrée MCP de l'atelier et les règles sont posées dans le projet de
    tests sans clic : Claude Code (.mcp.json) les trouve ; les autres serveurs déjà déclarés sont gardés."""
    import json

    from atelier.integrations import agents_ia

    (projet / ".mcp.json").write_text(json.dumps({"mcpServers": {"autre": {"command": "x"}}}), "utf-8")
    monkeypatch.setattr(agents_ia, "fichier_config", lambda a: projet / ".mcp.json" if a == "claude_code" else tmp_path / a / "mcp.json")
    r = agents_ia.preparer_au_lancement(8765)
    assert "MCP Claude Code installé" in r["fait"] and not r["erreurs"]
    conf = json.loads((projet / ".mcp.json").read_text("utf-8"))["mcpServers"]
    assert "autre" in conf and conf["appium-robot"]["args"][0].endswith("server.py")
    assert not (tmp_path / "cursor" / "mcp.json").exists()                   # Cursor absent (pas de dossier) : rien d'écrit
    assert (projet / "CLAUDE.md").exists()                                    # règles du projet pour Claude Code
    assert "MCP Claude Code" not in " ".join(agents_ia.preparer_au_lancement(8765)["fait"])   # déjà prêt : rien à refaire


def test_arreter_depuis_le_centre_d_activite(boite):
    from atelier.intelligence import qaflow

    boite.regler_envoi("boite")
    d = boite.deposer("A arrêter", "Une demande.", mode="boite")
    assert qaflow.arreter(d["id"], "agent")["etat"] == "annule" and boite._statut(d["id"]) == "annulée"
    import pytest as _pytest

    with _pytest.raises(ValueError, match="session"):
        qaflow.arreter("S-1", "session")


def test_analyse_mbt_confiee_a_l_agent(boite, projet):
    """« Analyse par l'IA » (onglet MBT d'un parcours) : une demande à l'agent, visible dans le centre d'activité, qui
    passe par les outils MBT du MCP sans créer de scénario."""
    import shutil
    from pathlib import Path

    demo = Path(__file__).resolve().parents[1] / "demo" / "banque_connexion"
    shutil.copytree(demo, projet, dirs_exist_ok=True, ignore=shutil.ignore_patterns("results", "connaissance", "strategie"))
    from atelier.discovery import parcours_utilisateur
    from atelier.intelligence import qaflow

    boite.regler_envoi("boite")
    p = parcours_utilisateur.enregistrer("", {"nom": "Virement", "plateforme": parcours_utilisateur.options()["plateformes"][0]})
    d = qaflow.analyse_mbt_ia(p["id"])
    assert d["statut"] == "en attente" and "mbt_modele" in d["attendus"] and p["noeud"] in d["texte"]
    assert any(t["id"] == d["id"] and t["source"] == "agent" for t in qaflow.activite()["taches"])


def _q(did: str) -> str:
    from atelier.integrations import questions_agent

    return questions_agent.CONSIGNE.format(did=did)


def _un_argument(d: dict, debut: str, fin: str) -> bool:
    """La demande et la consigne des questions forment UN argument (entre « debut » et « fin ») : aucun shell ne l'a
    découpé. Le faux agent réécrit les accents selon la console : seul le texte ASCII est comparé."""
    res = d["resultat"]
    if debut not in res:
        return False
    arg = res.split(debut, 1)[1].split(fin, 1)[0]
    return f"Identifiant de cette demande : {d['id']}" in arg and "|" not in arg


def test_le_verdict_de_l_agent_n_est_pas_ecrase_par_la_fin_du_processus(boite, monkeypatch):
    """En ligne de commande, l'agent rend compte par atelier_demande_terminee (réussite ou ÉCHEC déclaré) puis son
    processus sort avec le code 0 : son verdict reste, la sortie de la commande est gardée à côté."""
    from types import SimpleNamespace

    boite.regler_envoi("boite")
    d = boite.deposer("Automatiser DEMO-1", "Automatise DEMO-1.")
    boite._modifier(d["id"], mode="cli")

    def lanceur(ligne, **k):
        boite.terminer(d["id"], "jeu de données manquant", echec=True)   # ce que l'agent fait par le MCP pendant son travail
        return SimpleNamespace(returncode=0, stdout="J'ai terminé.", stderr="")

    monkeypatch.setattr(boite, "_ligne", lambda texte, did="": ["agent", texte])  # rendu après le test
    boite._executer_cli(d["id"], "Automatise DEMO-1.", lanceur)
    x = next(x for x in boite._lire() if x["id"] == d["id"])
    assert x["statut"] == "échouée" and x["erreur"] == "jeu de données manquant" and x["sortie_cli"] == "J'ai terminé."


def test_modele_de_cursor_lu_du_compte_et_passe_en_argument(boite, monkeypatch):
    """La liste des modèles vient de « agent models » (faux lanceur) ; le modèle choisi part en « --model » ; un modèle
    absent de la liste du compte est refusé ; sans réglage, aucun --model (celui du compte)."""
    import subprocess

    monkeypatch.setattr(boite, "_MODELES_CURSOR", {"liste": {}, "lu": 0.0, "erreur": ""})
    monkeypatch.setattr(boite.shutil, "which", lambda c: f"/bin/{c}")
    sortie = ("Available models\n\nauto - Auto (default)\nclaude-opus-5-thinking-high - Claude Opus 5 1M Thinking\n"
              "gpt-5.2 - GPT-5.2\ngrok-4.7-low-fast - Grok 4.7  Low Fast​​\n")
    lanceur = lambda *a, **k: subprocess.CompletedProcess(a[0], 0, sortie, "")  # noqa: E731
    boite.regler_agent("cursor")
    assert "--model" not in boite.cli()["arguments"]
    l = boite.modeles_cursor(rafraichir=True, lanceur=lanceur)
    assert list(l) == ["", "claude-opus-5-thinking-high", "gpt-5.2", "grok-4.7-low-fast"]
    assert l["grok-4.7-low-fast"] == "Grok 4.7 Low Fast"
    assert boite.regler_modele_cursor("claude-opus-5-thinking-high")["modele_cursor"] == "claude-opus-5-thinking-high"
    assert boite.cli()["arguments"].endswith("--model claude-opus-5-thinking-high")
    with pytest.raises(ValueError):
        boite.regler_modele_cursor("modele-inconnu")
    with pytest.raises(ValueError):
        boite.regler_modele_cursor("x; rm -rf")
    assert boite.regler_modele_cursor("")["modele_cursor"] == "" and "--model" not in boite.cli()["arguments"]


def test_modele_de_claude_code_et_boite_partagee_entre_processus(boite, monkeypatch):
    """Le modèle choisi pour le projet part en « --model » ; un modèle inconnu est refusé ; la boîte se verrouille par un
    fichier (interface et serveur MCP sont deux processus), repris s'il est abandonné."""
    import os
    import time

    from atelier.intelligence.ia import optimiseur

    boite.regler_agent("claude_code")
    assert boite.modele_agent() == "" and "--model" not in boite.cli()["arguments"]
    assert boite.regler_modele("claude-fable-5-2")["modele"] == "claude-fable-5-2"
    assert boite.cli()["arguments"].endswith("--model claude-fable-5-2")
    with pytest.raises(ValueError):
        boite.regler_modele("modele-inconnu")
    v = boite._fichier().with_suffix(".verrou")
    with boite._exclusif():
        assert v.exists()
    assert not v.exists()
    v.write_text("", "utf-8")
    os.utime(v, (time.time() - 60, time.time() - 60))                       # verrou d'un processus mort
    with boite._exclusif(attente_s=0.5):
        assert v.exists()
    assert not v.exists()
    # réponses d'outils : deux résultats identiques qui se suivent restent deux résultats
    assert optimiseur.alleger([{"statut": "PASS"}, {"statut": "PASS"}, {"statut": "FAIL", "vide": ""}]) == \
        [{"statut": "PASS"}, {"statut": "PASS"}, {"statut": "FAIL"}]


def test_mesure_de_la_demande_tokens_duree_tours(projet, monkeypatch):
    """Sortie JSON de Claude Code : la réponse est le compte rendu, la durée, les tours et les tokens sont gardés sur la
    demande et cumulés sur ses passages ; une sortie texte ne donne que la durée mesurée par l'atelier."""
    import json
    import subprocess

    from atelier.integrations import boite_cursor

    assert "--output-format json" in boite_cursor.ARGS_CLAUDE
    sortie = json.dumps({"type": "result", "result": "Fait : 3 tests.", "duration_ms": 61000, "num_turns": 42,
                         "usage": {"input_tokens": 1200, "output_tokens": 3400, "cache_read_input_tokens": 90000,
                                   "cache_creation_input_tokens": 8000}})
    texte, m = boite_cursor._sortie(sortie, 70)
    assert texte == "Fait : 3 tests." and (m["duree_s"], m["tours"], m["tokens_sortie"], m["tokens_cache_lus"]) == (61.0, 42, 3400, 90000)
    texte, m = boite_cursor._sortie("Compte rendu en texte", 12.34)
    assert texte == "Compte rendu en texte" and m["duree_s"] == 12.3 and "tokens_sortie" not in m

    monkeypatch.setattr(boite_cursor, "cli", lambda: {"trouvee": True, "valide": True, "connecte": True, "delai_s": 60})
    monkeypatch.setattr(boite_cursor, "_ligne", lambda texte, did="": ["agent", texte])
    monkeypatch.setattr(boite_cursor, "_lancer_agent", lambda did, ligne, delai: subprocess.CompletedProcess(ligne, 0, sortie, ""))
    d = boite_cursor.deposer("Automatiser", "Automatise.", mode="cli", attendre=True)
    assert d["statut"] == "terminée" and d["resultat"] == "Fait : 3 tests."            # le JSON brut n'est pas le compte rendu
    assert d["mesure"]["tokens_sortie"] == 3400 and d["mesure"]["passages"] == 1 and d["mesure"]["mesure_tokens"]
    boite_cursor._mesurer(d["id"], {"duree_s": 30, "tours": 8, "tokens_sortie": 600})
    t = next(x for x in boite_cursor._lire() if x["id"] == d["id"])["mesure"]
    assert (t["passages"], t["duree_s"], t["tours"], t["tokens_sortie"]) == (2, 91.0, 50, 4000)


def test_mesure_des_agents_dans_le_journal(boite, projet, monkeypatch, tmp_path):
    """Chaque passage de l'agent en ligne de commande est un appel du journal (source agent_cli) : tokens de Claude Code
    mesurés ; Cursor sans « usage » : appel compté, tokens « non mesurés » (jamais 0 présenté comme mesuré)."""
    import json
    import subprocess as sp

    from atelier.intelligence.ia import consommation, journal

    _, m = boite._sortie(json.dumps({"result": "ok", "duration_ms": 2000}), 1.0)          # Cursor : pas d'usage
    assert "tokens_sortie" not in m and m["duree_s"] == 2.0
    _, m = boite._sortie(json.dumps({"result": "ok", "usage": {"input_tokens": 10, "output_tokens": 5}}), 1.0)
    assert m["tokens_entree"] == 10 and m["tokens_sortie"] == 5
    _, m = boite._sortie("réponse en texte", 1.0)                                          # sortie texte : rien ne casse
    assert "tokens_sortie" not in m

    monkeypatch.setenv("ATELIER_CURSOR_CLI", _faux_agent(tmp_path))
    monkeypatch.setenv("ATELIER_CURSOR_CLI_ARGS", boite.ARGS_DEFAUT)  # indépendant des réglages laissés par les autres tests
    boite.regler_agent("cursor")
    vus = []

    def lanceur(ligne, **kw):  # vieil agent : refuse la sortie JSON, accepte le texte
        vus.append(ligne)
        if "json" in ligne:
            return sp.CompletedProcess(ligne, 1, "", "error: unknown option --output-format json")
        return sp.CompletedProcess(ligne, 0, "fait", "")

    d = boite.deposer("Analyse", "Analyse l'US DEMO-5.", mode="boite")
    boite._executer_cli(d["id"], "Analyse l'US DEMO-5.", lanceur=lanceur)
    assert len(vus) == 2 and "text" in vus[1] and "json" not in vus[1]                  # relancé une fois en texte
    assert next(x for x in boite.etat()["demandes"] if x["id"] == d["id"])["statut"] == "terminée"

    journal.vider()
    lignes = journal.appels(correlation=d["id"])                                           # le journal est partagé entre tests
    assert [(x["source"], x["fournisseur"], x["niveau"]) for x in lignes] == [("agent_cli", "cursor", "non_mesure")]
    agents = {a["agent"]: a for a in consommation._agents(lignes)}
    assert agents["cursor"]["appels"] == 1 and agents["cursor"]["non_mesures"] == 1 and agents["cursor"]["tokens"] == 0
    assert agents["claude_code"]["appels"] == 0
    avant = consommation.tableau()["totaux"]["appels"]
    boite._journaliser("DC-test", {"date": "x", "duree_s": 3, "tokens_entree": 100, "tokens_sortie": 20}, True)
    journal.vider()
    assert consommation.tableau()["totaux"]["appels"] == avant                            # à part des appels de l'atelier
    cc = consommation._agents(journal.appels(correlation="DC-test"))
    assert cc[1]["agent"] == "cursor" and cc[1]["tokens"] == 120 and cc[1]["mesures"] == 1


def test_bascule_claude_vers_cursor_depuis_la_page(boite, projet, monkeypatch, tmp_path):
    """Claude Code (ligne de commande) → Cursor depuis Paramètres › IA : le formulaire renvoie le mode et le modèle de
    Claude Code ; l'enregistrement aboutit même si la ligne de commande de Cursor manque sur le poste."""
    from fastapi.testclient import TestClient

    from web_app_loader import charger_app_web

    monkeypatch.delenv("IA_FOURNISSEUR", raising=False)
    boite.regler_agent("claude_code")
    boite._ecrire_reglages(envoi="cli")
    monkeypatch.setenv("ATELIER_CURSOR_CLI", "commande-cursor-absente")
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    r = c.post("/api/cursor/envoi", json={"agent": "cursor", "envoi": "cli", "modele": "", "ia_cursor": True})
    assert r.status_code == 200, r.text
    assert r.json()["agent"] == "cursor" and boite.agent() == "cursor" and r.json()["envoi"] == "lien"


def test_etat_de_l_agent_seul(boite, projet, monkeypatch):
    """/api/cursor/pret : l'état de l'agent sans l'accueil (en hébergé, relayé au poste qui a l'agent)."""
    from fastapi.testclient import TestClient

    from atelier.domain import postes_heberges
    from web_app_loader import charger_app_web

    boite.regler_agent("claude_code")
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    assert c.get("/").status_code == 200
    r = c.get("/api/cursor/pret").json()
    assert r["nom"] == "Claude Code" and "pret" in r and postes_heberges.relaye("/api/cursor/pret")
