"""Connecteur QA Intelligent (phase 2, docs/HEBERGEMENT_VERCEL.md).

    python -m connecteur appairer CODE [--url https://qa-intelligent.vercel.app] [--nom "PC de ..."]
    python -m connecteur [--projet DOSSIER] [--port 8775]
    python -m connecteur preparer [--workspace DOSSIER]   # crée Workspace-QA (CLAUDE.md, .mcp.json) ; installeur
    python -m connecteur claude               # ouvre Claude Code dans Workspace-QA
    python -m connecteur poste                # assistant « Préparer le poste » (Node, Appium, Java, adb, Claude…)
    python -m connecteur brancher-claude      # déclare aussi le MCP hébergé à Claude Code hors de Workspace-QA
    python -m connecteur entetes              # en-tête d'accès au MCP hébergé (appelé par Claude Code, pas par toi)

Le connecteur n'ouvre aucun port vers l'extérieur : il appelle QA Intelligent hébergé (HTTPS sortant, proxy d'entreprise
respecté) pour prendre les demandes du poste, les rejoue sur une copie de l'atelier qu'il fait tourner en local
(127.0.0.1, port à part), et rend les réponses. Il publie aussi les téléphones vus par adb toutes les 10 s.

Isolation : sa copie de l'atelier a son propre dossier de données (connecteur/emplacements.py) et travaille dans
Workspace-QA (par défaut une copie du projet de démonstration) ; l'atelier local habituel et ses projets ne sont pas
touchés.
Le jeton du poste est gardé dans le coffre du système (Gestionnaire d'identifiants Windows), jamais dans un fichier.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import platform
import secrets
import shutil
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

URL_DEFAUT = "https://qa-intelligent.vercel.app"
SERVICE_COFFRE = "qa-intelligent-connecteur"
from connecteur import emplacements  # noqa: E402 — après l'ajout de RACINE au chemin

DOSSIER = emplacements.donnees()
PERIODE_APPAREILS_S = 10


# --------------------------------------------------------------------------- configuration et coffre
def lire_config() -> dict:
    f = DOSSIER / "config.json"
    return json.loads(f.read_text("utf-8")) if f.exists() else {}


def ecrire_config(c: dict) -> None:
    DOSSIER.mkdir(parents=True, exist_ok=True)
    (DOSSIER / "config.json").write_text(json.dumps(c, indent=2, ensure_ascii=False), "utf-8")


def garder_jeton(poste_id: str, jeton: str) -> None:
    import keyring

    keyring.set_password(SERVICE_COFFRE, poste_id, jeton)


def lire_jeton(poste_id: str) -> str:
    if os.environ.get("QAI_JETON"):
        return os.environ["QAI_JETON"]
    import keyring

    return keyring.get_password(SERVICE_COFFRE, poste_id) or ""


# --------------------------------------------------------------------------- appels sortants
def _contexte_tls():
    ca = os.environ.get("QAI_CA_BUNDLE") or os.environ.get("XRAY_CA_BUNDLE")
    return ssl.create_default_context(cafile=ca) if ca else None


class Nuage:
    def __init__(self, url: str, jeton: str = ""):
        self.url = url.rstrip("/")
        self.jeton = jeton
        self.tls = _contexte_tls()

    def appel(self, methode: str, chemin: str, corps=None, delai: float = 40.0):
        h = {"Content-Type": "application/json", "User-Agent": "qa-intelligent-connecteur/1"}
        if self.jeton:
            h["Authorization"] = f"Bearer {self.jeton}"
        data = json.dumps(corps).encode("utf-8") if corps is not None else None
        if self._persistante():
            return self._appel_persistant(methode, chemin, data, h, delai)
        req = urllib.request.Request(self.url + chemin, data=data, method=methode, headers=h)
        with urllib.request.urlopen(req, timeout=delai, context=self.tls) as r:  # noqa: S310 — URL de QA Intelligent
            return json.loads(r.read().decode("utf-8") or "null")

    def _persistante(self) -> bool:
        """Connexion HTTPS gardée ouverte (une par fil) : sans nouvelle poignée de main TLS à chaque réponse rendue.
        Derrière un proxy d'entreprise (HTTPS_PROXY), urllib garde la main : il sait passer par le proxy."""
        return self.url.startswith("https://") and not urllib.request.getproxies().get("https")

    def _appel_persistant(self, methode: str, chemin: str, data, h: dict, delai: float):
        import http.client
        import urllib.parse

        hote = urllib.parse.urlsplit(self.url)
        local = self.__dict__.setdefault("_fils", threading.local())
        for essai in (1, 2):  # connexion fermée par le serveur entre deux appels : on la rouvre une fois
            cx = getattr(local, "cx", None)
            if cx is None:
                cx = local.cx = http.client.HTTPSConnection(hote.hostname, hote.port or 443, timeout=delai,
                                                            context=self.tls or ssl.create_default_context())
            cx.timeout = delai
            if cx.sock is not None:
                cx.sock.settimeout(delai)
            try:
                cx.request(methode, (hote.path or "") + chemin, body=data, headers=h)
                r = cx.getresponse()
                contenu = r.read()
            except (http.client.HTTPException, ConnectionError, ssl.SSLError, OSError) as e:
                cx.close()
                local.cx = None
                if essai == 2 or isinstance(e, TimeoutError):
                    raise urllib.error.URLError(e) from e
                continue
            if r.status >= 400:
                raise urllib.error.HTTPError(self.url + chemin, r.status, r.reason, r.headers, io.BytesIO(contenu))
            return json.loads(contenu.decode("utf-8") or "null")


def appairer(code: str, url: str, nom: str) -> dict:
    try:
        r = Nuage(url).appel("POST", "/api/connecteur/appairer", {"code": code, "nom": nom})
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Appairage refusé ({e.code}) : {_detail(e)}") from e
    garder_jeton(r["poste_id"], r["jeton"])
    ecrire_config({**lire_config(), "url": url, "poste_id": r["poste_id"], "nom": nom})
    return r


def _detail(e: urllib.error.HTTPError) -> str:
    try:
        return json.loads(e.read().decode("utf-8")).get("detail", "")
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- atelier local du connecteur
class AtelierLocal:
    """L'interface de l'atelier, lancée dans ce processus sur 127.0.0.1:<port>, sur le projet du connecteur."""

    def __init__(self, projet: Path, port: int):
        self.projet, self.port = projet, port
        os.environ["WEB_PORT"] = str(port)
        os.environ["ROBOT_PROJECT_DIR"] = str(projet)
        os.environ["ATELIER_DOSSIER"] = str(DOSSIER / "atelier")
        os.environ["ATELIER_CONFIG"] = str(DOSSIER / "atelier-config.json")
        os.environ["ATELIER_JETON_EVENEMENTS"] = secrets.token_urlsafe(32)  # jamais le fichier de jeton de l'atelier local
        from atelier.adapters.web import app as web

        self.web = web

    @staticmethod
    def regler_agent() -> str:
        """Premier lancement : les demandes à l'agent du projet du connecteur partent à Claude Code en ligne de commande
        (claude -p, sans fenêtre, MCP de cet atelier par le .mcp.json du projet). Un réglage déjà fait n'est pas touché."""
        from atelier.integrations import boite_cursor as b

        if b._reglages().get("agent"):
            return f"{b.nom_agent()} ({b.envoi()})"
        b._ecrire_reglages(agent="claude_code", ia="cursor", envoi="cli")
        try:
            c = b.cli()
        except Exception:  # noqa: BLE001
            c = {}
        if not c.get("trouvee"):
            b._ecrire_reglages(envoi="boite")
        return f"Claude Code ({b.envoi()})"

    def demarrer(self) -> None:
        import uvicorn

        serveur = uvicorn.Server(uvicorn.Config(self.web.app, host="127.0.0.1", port=self.port, log_level="warning"))
        serveur.install_signal_handlers = lambda: None  # dans un thread
        threading.Thread(target=serveur.run, daemon=True, name="atelier-connecteur").start()
        for _ in range(100):
            if serveur.started:
                return
            time.sleep(0.1)
        raise SystemExit(f"L'atelier du connecteur n'a pas démarré sur 127.0.0.1:{self.port} (port déjà pris ?).")

    def rejouer(self, methode: str, chemin: str, corps: bytes, type_contenu: str) -> tuple[int, str, bytes]:
        from atelier.domain import postes_heberges

        if not postes_heberges.relaye(chemin.split("?")[0]):
            return 403, "application/json", json.dumps({"detail": "Chemin non relayé par ce connecteur."}).encode()
        if chemin.split("?")[0] == "/api/frame.png" and "leger=" not in chemin:
            chemin += ("&" if "?" in chemin else "?") + "leger=1"  # miroir hébergé : JPEG réduit (moins de 4,5 Mo par requête)
        h = {"Host": f"127.0.0.1:{self.port}", "Cookie": f"atelier_jeton={self.web.JETON_SESSION}"}
        if type_contenu:
            h["Content-Type"] = type_contenu
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{chemin}", data=corps or None, method=methode, headers=h)
        ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # local : jamais par le proxy
        try:
            with ouvreur.open(req, timeout=120) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", "application/json"), e.read()

    def appareils(self) -> dict:
        from atelier.discovery import session

        out = session.list_devices()
        out["android_tous"] = session.diagnostic_devices().get("android_tous", [])
        return out


def projet_par_defaut() -> Path:
    """Projet de Workspace-QA (démonstration : application web fictive), créé une fois : les runs n'écrivent pas dans le
    programme. Un poste installé avant Workspace-QA y retrouve sa copie (recopiée, l'ancienne n'est pas effacée)."""
    cible = emplacements.projet(lire_config())
    if not cible.exists():
        ancien = emplacements.ancien_projet()
        shutil.copytree(ancien if ancien.exists() else RACINE / "demo" / "banque_connexion", cible)
    return cible


def preparer_workspace(url: str) -> Path:
    from connecteur import workspace

    w = emplacements.workspace(lire_config())
    r = workspace.preparer(w, url)
    for f in r["fait"]:
        print(f"Workspace-QA : {f}", flush=True)
    if r["erreur"]:
        print(f"Workspace-QA : {r['erreur']}", flush=True)
    return w


def ouvrir_claude(w: Path) -> None:
    """Claude Code dans Workspace-QA, dans une nouvelle fenêtre (Windows) ou dans ce terminal."""
    import subprocess

    claude = shutil.which("claude")
    if not claude:
        raise SystemExit("Claude Code (commande « claude ») introuvable : l'installer depuis « Préparer le poste ».")
    if sys.platform == "win32":
        subprocess.Popen(["cmd", "/c", "start", "Claude - Workspace-QA", "/d", str(w), "cmd", "/k", "claude"])
    else:
        os.chdir(w)
        os.execvp(claude, [claude])


# --------------------------------------------------------------------------- boucle
def servir(url: str, poste_id: str, projet: Path, port: int) -> None:
    jeton = lire_jeton(poste_id)
    if not jeton:
        raise SystemExit("Pas de jeton pour ce poste : lance d'abord « python -m connecteur appairer CODE ».")
    nuage = Nuage(url, jeton)
    from connecteur.synchro import BaseParAPI, Synchro

    preparer_workspace(url)
    synchro = Synchro(BaseParAPI(nuage), projet, journal=lambda m: print(m, flush=True))
    print(f"Connaissance recopiée depuis QA Intelligent : {synchro.demarrer()} fichier(s)", flush=True)
    from connecteur import workspace

    for f in workspace.ranger_automatisation(projet):  # avant l'atelier : il lit les dépôts au démarrage
        print(f"Workspace-QA : {f}", flush=True)
    atelier = AtelierLocal(projet, port)
    print(f"Agent des demandes : {atelier.regler_agent()}", flush=True)
    atelier.demarrer()

    def synchroniser():
        """Envoie ce qui a changé toutes les 5 s, ou tout de suite après une écriture relayée (réveil) ; relit la base
        toutes les 15 s. Les ouvriers du relais ne l'attendent jamais."""
        tire = time.monotonic()
        while True:
            synchroniser.reveil.wait(5)
            synchroniser.reveil.clear()
            try:
                synchro.pousser()
                if time.monotonic() - tire >= 15:
                    tire = time.monotonic()
                    synchro.tirer()
            except Exception as e:  # noqa: BLE001 — réseau coupé : on réessaie au tour suivant
                print(f"Synchronisation de la connaissance impossible : {e}", flush=True)
    synchroniser.reveil = threading.Event()
    threading.Thread(target=synchroniser, daemon=True, name="synchro").start()
    print(f"Connecteur prêt : poste {poste_id}, projet {projet}, relié à {url}. Ctrl+C pour arrêter.", flush=True)

    def publier():
        while True:
            try:
                n = nuage.appel("POST", "/api/connecteur/appareils", atelier.appareils(), delai=20)["appareils"]
                if publier.dernier != n:
                    print(f"Téléphones publiés : {n}", flush=True)
                    publier.dernier = n
            except Exception as e:  # noqa: BLE001 — réseau coupé : on réessaie au tour suivant
                print(f"Publication des téléphones impossible : {e}", flush=True)
            time.sleep(PERIODE_APPAREILS_S)
    publier.dernier = None
    threading.Thread(target=publier, daemon=True, name="appareils").start()

    from atelier.adapters.mcp import heberge
    from connecteur.relais import Relais

    relais = Relais(nuage, atelier.rejouer, heberge.executer_sur_le_poste_local, apres_ecriture=synchroniser.reveil.set,
                    journal=lambda m: print(m, flush=True))

    def bilan():
        while True:
            time.sleep(60)
            st = relais.stats
            print(relais.bilan() + (f" ; prise : {st.get('prises', 0)} appels, moy. {st.get('prise_s', 0) / max(1, st.get('prises', 0)):.2f} s"), flush=True)
    threading.Thread(target=bilan, daemon=True, name="bilan-relais").start()

    pause = 1.0
    while True:
        try:
            debut = time.monotonic()
            lot = nuage.appel("GET", "/api/connecteur/commandes?attente=20&maximum=40")["commandes"]
            if lot:
                relais.stats["prises"] = relais.stats.get("prises", 0) + 1
                relais.stats["prise_s"] = relais.stats.get("prise_s", 0.0) + (time.monotonic() - debut)
            for c in lot:
                relais.recevoir(c)
            pause = 1.0
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise SystemExit(f"Jeton refusé : {_detail(e)}") from e
            print(f"QA Intelligent répond {e.code} : nouvel essai dans {pause:.0f} s", flush=True)
            time.sleep(pause)
            pause = min(pause * 2, 30)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            print(f"QA Intelligent injoignable ({e}) : nouvel essai dans {pause:.0f} s", flush=True)
            time.sleep(pause)
            pause = min(pause * 2, 30)


def entetes() -> None:
    """En-têtes HTTP du MCP hébergé, lus dans le coffre à chaque connexion de Claude Code (headersHelper) : le jeton
    n'est écrit dans aucun fichier de configuration."""
    c = lire_config()
    jeton = lire_jeton(c.get("poste_id", "")) if c.get("poste_id") else ""
    if not jeton:
        raise SystemExit("Poste non appairé.")
    print(json.dumps({"Authorization": f"Bearer {jeton}"}))


def brancher_claude(url: str, portee: str = "local") -> None:
    import subprocess

    claude = shutil.which("claude")
    if not claude:
        raise SystemExit("Claude Code (commande « claude ») introuvable sur ce poste.")
    aide = f'"{sys.executable}" "{Path(__file__).resolve()}" entetes'
    config = {"type": "http", "url": url.rstrip("/") + "/api/mcp", "headersHelper": aide}
    subprocess.run([claude, "mcp", "remove", "qa-intelligent", "-s", portee], capture_output=True)
    r = subprocess.run([claude, "mcp", "add-json", "qa-intelligent", json.dumps(config), "-s", portee],
                       capture_output=True, text=True, errors="replace")
    print((r.stdout or r.stderr).strip())
    if r.returncode:
        raise SystemExit(r.returncode)


def main(argv=None) -> None:
    a = argparse.ArgumentParser(prog="python -m connecteur", description="Connecteur QA Intelligent (poste ↔ hébergé)")
    a.add_argument("action", nargs="?", default="servir", choices=("servir", "appairer", "entetes", "brancher-claude",
                                                                 "preparer", "claude", "poste"))
    a.add_argument("code", nargs="?", default="")
    a.add_argument("--url", default="")
    a.add_argument("--nom", default="")
    a.add_argument("--projet", default="")
    a.add_argument("--port", type=int, default=8775)
    a.add_argument("--portee", default="local", choices=("local", "user", "project"))
    a.add_argument("--workspace", default="", help="dossier de travail (défaut : ~/Workspace-QA), gardé pour la suite")
    o = a.parse_args(argv)
    c = lire_config()
    url = o.url or c.get("url") or URL_DEFAUT
    if o.action == "entetes":
        return entetes()
    if o.action == "brancher-claude":
        return brancher_claude(url, o.portee)
    if o.workspace:
        c = {**c, "workspace": str(Path(o.workspace).expanduser().resolve())}
        ecrire_config(c)
    if o.action == "poste":
        from connecteur import page_poste, poste

        def ecrire_profils(p):
            ecrire_config({**lire_config(), "profils": p})

        return page_poste.servir(lambda: lire_config().get("profils") or list(poste.PROFILS_DEFAUT), ecrire_profils)
    if o.action == "preparer":
        print(f"Workspace-QA prêt : {preparer_workspace(url)}")
        return
    if o.action == "claude":
        return ouvrir_claude(preparer_workspace(url))
    if o.action == "appairer":
        if not o.code:
            raise SystemExit("Code d'appairage manquant : python -m connecteur appairer CODE")
        r = appairer(o.code, url, o.nom or f"{platform.node() or 'Poste'}")
        print(f"Poste appairé : {r['poste_id']}. Lance maintenant « python -m connecteur ».")
        return
    if not c.get("poste_id"):
        raise SystemExit("Poste non appairé : crée un code dans QA Intelligent puis « python -m connecteur appairer CODE ».")
    projet = Path(o.projet).expanduser().resolve() if o.projet else projet_par_defaut()
    try:
        servir(url, c["poste_id"], projet, o.port)
    except KeyboardInterrupt:
        print("Connecteur arrêté.")


if __name__ == "__main__":
    main()
