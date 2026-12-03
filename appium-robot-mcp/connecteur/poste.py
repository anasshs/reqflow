"""Préparer le poste : ce qu'il faut à côté du connecteur, vérifié et installé à la demande.

    python -m connecteur poste        # ouvre l'assistant dans le navigateur (127.0.0.1, jeton de session)

Le paquet apporte déjà Python, Robot Framework, AppiumLibrary, la bibliothèque Browser et Playwright. Reste ce qui vit
hors du paquet : Node.js, Appium et son pilote Android, Java, les outils Android (adb), les variables JAVA_HOME /
ANDROID_HOME, le navigateur de Playwright, l'initialisation de la bibliothèque Browser, Claude Code, Cursor.

Règles :
- profil d'abord (mobile Android, web, agent Claude Code / Cursor) : seul ce qui sert est proposé ;
- une installation ne part que sur le clic de l'utilisateur, une étape à la fois, et dit ce qu'elle lance ;
- dans le compte de l'utilisateur quand c'est possible ; quand Windows demande l'administrateur, c'est l'utilisateur
  qui accepte (jamais contourné) ;
- chaque étape donne aussi la commande à copier (poste verrouillé, proxy : à passer au service informatique) ;
- comptes (Claude Code, Cursor) : l'assistant dit où se connecter ; aucun identifiant ne passe par lui ;
- iOS : il faut un Mac, rien n'est installé sur Windows.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

PROFILS = {"android": "Mobile Android", "web": "Web", "claude": "Claude Code", "cursor": "Cursor"}
PROFILS_DEFAUT = ("android", "web", "claude")
WINDOWS = sys.platform == "win32"


# --------------------------------------------------------------------------- outils
def _sortie(cmd: list[str], delai: float = 20) -> str:
    exe = shutil.which(cmd[0])
    if not exe:
        return ""
    try:
        r = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, errors="replace", timeout=delai,
                           **({"creationflags": 0x08000000} if WINDOWS else {}))  # sans fenêtre de console
    except (OSError, subprocess.SubprocessError):
        return ""
    return ((r.stdout or "") + (r.stderr or "")).strip()


def _premiere_ligne(t: str) -> str:
    return next((l.strip() for l in t.splitlines() if l.strip()), "")


def rafraichir_path() -> None:
    """Après une installation (winget, npm), le PATH de ce processus ne bouge pas : on le relit dans le registre
    (utilisateur + machine), comme le ferait une nouvelle fenêtre."""
    if not WINDOWS:
        return
    import winreg

    morceaux = []
    for racine, cle in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                        (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(racine, cle) as k:
                for nom in ("Path", "JAVA_HOME", "ANDROID_HOME"):
                    try:
                        v = os.path.expandvars(winreg.QueryValueEx(k, nom)[0])
                    except OSError:
                        continue
                    if nom == "Path":
                        morceaux.append(v)
                    elif not os.environ.get(nom):
                        os.environ[nom] = v
        except OSError:
            continue
    vus, l = set(), []
    for p in ";".join(morceaux + [os.environ.get("PATH", "")]).split(";"):
        if p and p.lower() not in vus:
            vus.add(p.lower())
            l.append(p)
    os.environ["PATH"] = ";".join(l)


def _variable_utilisateur(nom: str, valeur: str) -> list[str]:
    """Commande qui pose une variable d'environnement du compte (sans administrateur)."""
    return ["setx", nom, valeur] if WINDOWS else ["sh", "-c", f"echo 'export {nom}=\"{valeur}\"' >> ~/.profile"]


def _winget(ident: str) -> list[str]:
    return ["winget", "install", "-e", "--id", ident, "--accept-package-agreements", "--accept-source-agreements"]


# --------------------------------------------------------------------------- vérifications
def _node():
    v = _premiere_ligne(_sortie(["node", "--version"]))
    return {"ok": bool(v), "detail": f"Node.js {v}" if v else "Node.js absent"}


def _java():
    home = os.environ.get("JAVA_HOME", "")
    exe = shutil.which("java") or (str(Path(home) / "bin" / ("java.exe" if WINDOWS else "java")) if home else "")
    if not exe or not Path(exe).exists():
        return {"ok": False, "detail": "Java (JDK) absent"}
    v = _premiere_ligne(_sortie([exe, "-version"]))
    return {"ok": True, "detail": v or "Java présent"}


def _adb():
    from atelier.discovery import session

    a = session.chemin_adb()
    return {"ok": bool(a), "detail": f"adb : {a}" if a else "outils Android (adb) absents"}


def _variables():
    manque = []
    if not os.environ.get("JAVA_HOME"):
        manque.append("JAVA_HOME")
    ah = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not ah or not (Path(ah) / "platform-tools").is_dir():
        manque.append("ANDROID_HOME")
    return {"ok": not manque, "detail": "JAVA_HOME et ANDROID_HOME posés" if not manque else "à poser : " + ", ".join(manque)}


def _appium():
    v = _premiere_ligne(_sortie(["appium", "--version"], 40))
    return {"ok": bool(v), "detail": f"Appium {v}" if v else "Appium absent"}


def _pilote_android():
    home = Path(os.environ.get("APPIUM_HOME") or Path.home() / ".appium").expanduser()
    ok = (home / "node_modules" / "appium-uiautomator2-driver").is_dir()
    return {"ok": ok, "detail": "pilote uiautomator2 installé" if ok else "pilote uiautomator2 absent"}


def _navigateur():
    from atelier.domain import prerequis

    r = prerequis.navigateur()
    return {"ok": r["ok"], "detail": r["detail"]}


def _browser():
    from atelier.domain import prerequis

    r = prerequis.browser_robot()
    return {"ok": r["ok"], "detail": r["detail"]}


def _claude():
    v = _premiere_ligne(_sortie(["claude", "--version"], 40))
    if not v:
        return {"ok": False, "detail": "Claude Code absent"}
    from atelier.integrations import boite_cursor

    if not boite_cursor._claude_connecte():
        return {"ok": False, "detail": f"Claude Code {v} installé, pas connecté", "connexion": True}
    return {"ok": True, "detail": f"Claude Code {v}, connecté"}


def _chemin_cursor() -> str:
    cands = [shutil.which("cursor") or ""]
    if WINDOWS:
        cands.append(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "cursor" / "Cursor.exe"))
    return next((c for c in cands if c and Path(c).exists()), "")


def _cursor():
    c = _chemin_cursor()
    return {"ok": bool(c), "detail": f"Cursor : {c}" if c else "Cursor absent"}


def _cursor_agent():
    a = shutil.which("agent") or shutil.which("cursor-agent")
    return {"ok": bool(a), "detail": "agent de Cursor en ligne de commande présent" if a else "agent de Cursor en ligne de commande absent"}


def _telephone():
    from atelier.discovery import session

    tous = session.diagnostic_devices().get("android_tous", [])
    prets = [d for d in tous if d.get("etat") == "device"]
    if prets:
        return {"ok": True, "detail": f"{len(prets)} téléphone(s) prêt(s)"}
    if tous:
        return {"ok": False, "detail": "téléphone vu, à autoriser : accepter « Autoriser le débogage USB » sur l'écran"}
    return {"ok": False, "detail": "aucun téléphone branché"}


# --------------------------------------------------------------------------- catalogue
def _variables_a_poser() -> list[list[str]]:
    from atelier.discovery import session

    cmds = []
    if not os.environ.get("JAVA_HOME"):
        j = shutil.which("java")
        if j:
            cmds.append(_variable_utilisateur("JAVA_HOME", str(Path(j).resolve().parent.parent)))
    if not (os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")):
        a = session.chemin_adb()
        if a:
            cmds.append(_variable_utilisateur("ANDROID_HOME", str(Path(a).resolve().parent.parent)))
    return cmds


def catalogue() -> list[dict]:
    """Étapes dans l'ordre où les faire. installer : commandes lancées au clic (fonction si elles dépendent du poste) ;
    manuel : ce que l'utilisateur fait lui-même ; besoin : étapes à faire avant."""
    py = sys.executable
    return [
        {"id": "node", "nom": "Node.js (LTS)", "profils": ("android", "web", "claude"), "verifier": _node,
         "installer": [_winget("OpenJS.NodeJS.LTS")] if WINDOWS else None, "admin": True,
         "manuel": "https://nodejs.org (version LTS)"},
        {"id": "java", "nom": "Java (JDK 17)", "profils": ("android",), "verifier": _java,
         "installer": [_winget("EclipseAdoptium.Temurin.17.JDK")] if WINDOWS else None, "admin": True,
         "manuel": "https://adoptium.net (Temurin 17)"},
        {"id": "adb", "nom": "Outils Android (adb)", "profils": ("android",), "verifier": _adb,
         "installer": [_winget("Google.PlatformTools")] if WINDOWS else None,
         "manuel": "https://developer.android.com/tools/releases/platform-tools"},
        {"id": "variables", "nom": "Variables JAVA_HOME et ANDROID_HOME", "profils": ("android",), "verifier": _variables,
         "installer": _variables_a_poser, "besoin": ("java", "adb"),
         "manuel": "Paramètres Windows › Variables d'environnement du compte"},
        {"id": "appium", "nom": "Appium", "profils": ("android",), "verifier": _appium, "besoin": ("node",),
         "installer": [["npm", "install", "-g", "appium"]], "manuel": "npm install -g appium"},
        {"id": "uiautomator2", "nom": "Pilote Appium Android (uiautomator2)", "profils": ("android",), "verifier": _pilote_android,
         "besoin": ("appium",), "installer": [["appium", "driver", "install", "uiautomator2"]],
         "manuel": "appium driver install uiautomator2"},
        {"id": "chromium", "nom": "Navigateur des tests web (Chromium de Playwright)", "profils": ("web",), "verifier": _navigateur,
         "installer": [[py, "-m", "playwright", "install", "chromium"]], "manuel": "python -m playwright install chromium"},
        {"id": "browser", "nom": "Bibliothèque Robot Browser (initialisation)", "profils": ("web",), "verifier": _browser,
         "besoin": ("node",), "installer": [[py, "-m", "Browser.entry", "init"]], "manuel": "python -m Browser.entry init"},
        {"id": "claude", "nom": "Claude Code", "profils": ("claude",), "verifier": _claude, "besoin": ("node",),
         "installer": [["npm", "install", "-g", "@anthropic-ai/claude-code"]],
         "manuel": "npm install -g @anthropic-ai/claude-code",
         "connexion": "Ouvrir un terminal, taper « claude » et se connecter avec son compte (une fois)."},
        {"id": "cursor", "nom": "Cursor", "profils": ("cursor",), "verifier": _cursor,
         "installer": [_winget("Anysphere.Cursor")] if WINDOWS else None, "manuel": "https://cursor.com/download",
         "connexion": "Ouvrir Cursor et se connecter avec son compte."},
        {"id": "cursor_agent", "nom": "Agent de Cursor en ligne de commande", "profils": ("cursor",), "verifier": _cursor_agent,
         "besoin": ("cursor",), "installer": None,
         "manuel": "Dans PowerShell : irm 'https://cursor.com/install?win32=true' | iex (installeur officiel de Cursor)"},
        {"id": "telephone", "nom": "Téléphone Android", "profils": ("android",), "verifier": _telephone, "besoin": ("adb",),
         "installer": None,
         "manuel": "Sur le téléphone : Paramètres › À propos › appuyer 7 fois sur « Numéro de build », puis Options pour les "
                   "développeurs › Débogage USB. Brancher le câble et accepter « Autoriser le débogage USB »."},
    ]


# --------------------------------------------------------------------------- état et installations
_TRAVAUX: dict[str, dict] = {}   # id → {etat: en_cours|fini|echec, journal, debut}
_VERROU = threading.Lock()


def _commandes(e: dict) -> list[list[str]]:
    i = e.get("installer")
    return (i() if callable(i) else i) or []


def etat(profils) -> list[dict]:
    rafraichir_path()
    out, faits = [], {}
    for e in catalogue():
        if not set(e["profils"]) & set(profils):
            continue
        try:
            v = e["verifier"]()
        except Exception as ex:  # noqa: BLE001 — une vérification qui casse ne bloque pas les autres
            v = {"ok": False, "detail": f"vérification impossible : {ex}"}
        faits[e["id"]] = v["ok"]
        manque = [b for b in e.get("besoin", ()) if b in faits and not faits[b]]
        cmds = [] if v["ok"] else _commandes(e)
        out.append({"id": e["id"], "nom": e["nom"], "ok": v["ok"], "detail": v["detail"], "besoin": manque,
                    "installable": bool(cmds) and not manque and not v.get("connexion"),
                    "commandes": [" ".join(f'"{x}"' if " " in x else x for x in c) for c in cmds],
                    "admin": bool(e.get("admin")), "manuel": e.get("manuel", ""),
                    "connexion": e.get("connexion", "") if v.get("connexion") or not v["ok"] else "",
                    "travail": {k: v2 for k, v2 in (_TRAVAUX.get(e["id"]) or {}).items() if k != "proc"}})
    return out


def installer(ident: str) -> dict:
    """Lance l'installation d'une étape (une à la fois), en arrière-plan ; le journal est suivi par la page."""
    e = next((x for x in catalogue() if x["id"] == ident), None)
    if not e:
        raise KeyError(ident)
    with _VERROU:
        if any(t.get("etat") == "en_cours" for t in _TRAVAUX.values()):
            raise RuntimeError("Une installation est déjà en cours : attendre qu'elle finisse.")
        cmds = _commandes(e)
        if not cmds:
            raise ValueError("Rien à installer automatiquement pour cette étape : suivre la consigne affichée.")
        t = {"etat": "en_cours", "journal": "", "debut": time.time()}
        _TRAVAUX[ident] = t

    def lancer():
        try:
            for c in cmds:
                exe = shutil.which(c[0]) or c[0]
                t["journal"] += f"> {' '.join(c)}\n"
                p = subprocess.Popen([exe, *c[1:]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     text=True, errors="replace", **({"creationflags": 0x08000000} if WINDOWS else {}))
                for ligne in p.stdout:
                    t["journal"] = (t["journal"] + ligne)[-20000:]
                if p.wait() != 0:
                    t["etat"] = "echec"
                    t["journal"] += f"\nÉchec (code {p.returncode}).\n"
                    return
            rafraichir_path()
            t["etat"] = "fini"
        except Exception as ex:  # noqa: BLE001
            t["etat"] = "echec"
            t["journal"] += f"\n{type(ex).__name__}: {ex}\n"

    threading.Thread(target=lancer, daemon=True, name=f"installer-{ident}").start()
    return {"lance": ident, "commandes": [" ".join(c) for c in cmds]}
