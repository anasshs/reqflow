"""Runs Robot Framework : lancement (JDD vérifiés avant, listeners Xray et cartographie), bilan
d'un output.xml. Une indisponibilité Xray / Jira / carte n'interrompt jamais un run."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from atelier.discovery import carte, session
from atelier.domain import evenements, projet
from atelier.execution import jdd

LISTENERS = Path(__file__).resolve().parent / "listeners"
EN_COURS: dict = {"proc": None, "arret": False}


def env_robot(base: dict | None = None) -> dict:
    """Environnement du processus Robot. PYTHONIOENCODING « encodage:erreurs » (ex. utf-8:surrogateescape, que posent
    certains terminaux et agents) est valide pour Python, mais une partie de la chaîne Robot le prend pour un nom
    d'encodage : LookupError à chaque message, erreur en boucle, run bloqué sans output.xml. Seul l'encodage est gardé."""
    env = dict(os.environ if base is None else base)
    v = env.get("PYTHONIOENCODING", "")
    if ":" in v:
        env["PYTHONIOENCODING"] = v.split(":", 1)[0] or "utf-8"
    if env.get("JIRA_BASE_URL") and not env.get("JIRA_BASE"):  # listeners de projet qui lisent JIRA_BASE (même URL)
        env["JIRA_BASE"] = env["JIRA_BASE_URL"]
    return env


def environnement_des_jeux(target: str, fichiers: list[str] | None = None) -> dict:
    """Run lancé sans environnement de données alors que la suite utilise &{JDD_<NOM>} : sans injection, Robot échoue
    sur « Variable '&{JDD_…}' not found » avant la première étape. Un seul environnement porte tous les jeux référencés :
    il est retenu ({"env"}). Aucun, ou plusieurs : le run n'est pas lancé ({"bloque": conseil}). Suite sans JDD : {}."""
    import re

    cibles = fichiers or [target]
    chemins = [p for c in cibles for p in ([projet.safe_path(c)] if projet.safe_path(c).is_file() else projet.safe_path(c).rglob("*.robot"))]
    # usage réel du jeu (&{JDD_<NOM>} ou ${JDD_<NOM>}[…]) : une mention dans une documentation (${ENV:JDD_…}) ne compte pas
    noms = sorted({n for f in chemins for n in re.findall(r"[&$]\{JDD_([A-Z0-9_]+)\}", f.read_text("utf-8", errors="ignore"))})
    if not noms:
        return {}
    complets = [e for e in jdd.environnements() if not any(jdd.detecter(c, e)["inconnus"] for c in cibles)]
    if len(complets) == 1:
        return {"env": complets[0], "references": noms}
    jeux = ", ".join(f"JDD_{n}" for n in noms)
    return {"references": noms, "bloque": (
        f"La suite utilise {jeux} : choisir l'environnement des données ({', '.join(complets)}) avant de lancer le run."
        if complets else f"La suite utilise {jeux}, absent(s) de data/jdd : créer le jeu (Discovery › Données › Jeu de données "
                         "des tests) ou corriger la suite.")}


def selection_tests(ids: list[str]) -> dict:
    """Tests choisis un par un (« <fichier>::<nom du test> », identifiants de l'inventaire) : fichiers à passer à Robot,
    noms pour --test, et cible commune (fichier ou dossier) pour le bilan et l'historique. Un identifiant sans « :: »
    désigne toute la suite."""
    fichiers, noms, entiers = [], [], set()
    for i in ids or []:
        f, _, nom = str(i).partition("::")
        f = projet.relatif(projet.safe_path(f))
        if not projet.safe_path(f).is_file():
            raise FileNotFoundError(f"Suite introuvable : {f}")
        if f not in fichiers:
            fichiers.append(f)
        if nom:
            noms.append(nom)
        else:
            entiers.add(f)
    if not fichiers:
        raise ValueError("Aucun test choisi.")
    if entiers and noms:  # --test filtrerait aussi les suites choisies entières
        raise ValueError("Choisir des suites entières, ou des tests précis, pas les deux dans le même run.")
    cible = fichiers[0] if len(fichiers) == 1 else Path(os.path.commonpath(fichiers)).as_posix()
    return {"fichiers": fichiers, "noms": list(dict.fromkeys(noms)), "cible": cible}


def arguments_par_defaut(variables: dict | None = None) -> list[str]:
    """Fichier d'arguments du dépôt pour la plateforme du run (args/android.args, args/ios.args, args/web.args) : c'est le
    lancement habituel du projet. Sans lui, un run lancé par l'atelier perdait PLATFORM et l'alignement du package sur le
    profil (APP_PROFILE dev → package .dev) : tous les locators cherchaient le package de production. Plateforme : celle
    du run (PLATFORM), sinon la première plateforme mobile de l'application, sinon web."""
    plat = str((variables or {}).get("PLATFORM") or "").strip().lower()
    if not plat:
        try:
            from atelier.discovery import carte

            cfg = carte.config_app() if carte.app_courante() else {}
            pl = [str(x).lower() for x in cfg.get("plateformes") or []]
            plat = next((x for x in ("android", "ios") if x in pl), pl[0] if pl else "")
        except Exception:  # noqa: BLE001 — carte illisible : pas de fichier par défaut
            plat = ""
    if not plat:
        return []
    f = projet.racine_code() / "args" / f"{plat}.args"
    return [f"args/{plat}.args"] if f.is_file() else []


def runs_orphelins() -> list[dict]:
    """Runs Robot de ce projet qui tournent encore sans être suivis par cette instance de l'atelier (lancés avant un
    redémarrage) : [{pid, run}]. Deux runs sur le même téléphone se coupent leur session Appium : la file attend leur fin."""
    import json as _json
    import re as _re
    import sys

    suivi = (EN_COURS.get("proc").pid if EN_COURS.get("proc") and EN_COURS["proc"].poll() is None else None)
    try:
        if sys.platform == "win32":
            # sortie en UTF-8 : les noms de tests accentués de la ligne de commande faisaient échouer la lecture (cp1252),
            # la liste revenait vide et un run vivant était clos « interrompu » au redémarrage de l'atelier
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                                "Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Select-Object ProcessId,CommandLine | ConvertTo-Json"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            l = _json.loads(r.stdout or "[]")
            procs = [(x.get("ProcessId"), x.get("CommandLine") or "") for x in (l if isinstance(l, list) else [l])]
        else:
            r = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True, timeout=20)
            procs = [(int(x.split(None, 1)[0]), x.split(None, 1)[1]) for x in r.stdout.splitlines() if x.strip() and " " in x.strip()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    racine = str(projet.PROJECT_DIR / "results" / "runs").lower().replace("\\", "/")
    out = []
    for pid, cmd in procs:
        c = cmd.lower().replace("\\", "/")
        if "-m robot" in c and racine in c and pid != suivi and pid != os.getpid():
            m = _re.search(r"(run-\d{8}-\d{6})", c)
            out.append({"pid": pid, "run": m.group(1).upper() if m else ""})
    return out


def arreter_run() -> str:
    """Demande l'arrêt du run en cours. Linux / macOS : SIGINT, Robot termine proprement et écrit output.xml.
    Windows : un sous-processus ne peut pas recevoir SIGINT ; le run est interrompu (rapport Robot possiblement absent)."""
    import signal
    import sys

    proc = EN_COURS.get("proc")
    if not proc or proc.poll() is not None:
        return "Aucun run en cours."
    EN_COURS["arret"] = True
    if sys.platform == "win32":
        proc.terminate()
        return "Arrêt demandé : le run est interrompu (sous Windows, le rapport Robot du test en cours peut manquer)."
    proc.send_signal(signal.SIGINT)
    return "Arrêt demandé : le test en cours se termine, puis le rapport est écrit."


def deepest_fail(item, path: list[str]) -> list[str]:
    for child in getattr(item, "body", []) or []:
        if getattr(child, "status", None) == "FAIL":
            name = getattr(child, "name", None) or type(child).__name__
            return deepest_fail(child, path + [str(name)])
    return path


def _sources_ecran(item) -> list[str]:
    """Arbres d'écran (« <hierarchy … ») journalisés sous un élément du résultat, dans l'ordre du run."""
    out = []
    for child in getattr(item, "body", []) or []:
        texte = getattr(child, "message", None)
        if getattr(child, "type", "") == "MESSAGE":  # un mot-clé a aussi un « message » (celui de son statut)
            if isinstance(texte, str) and "<hierarchy" in texte[:300]:
                out.append(texte)
        else:
            out += _sources_ecran(child)
    return out


def textes_ecran_echec(test, limite: int = 40) -> list[str]:
    """Textes affichés à l'écran au moment de l'échec, lus dans l'arbre journalisé (le premier de la fin du test, sinon
    le dernier du corps) : un agent qui ne voit pas la capture lit ainsi un popup d'erreur (« Service indisponible »)
    au lieu de supposer une attente trop courte."""
    import xml.etree.ElementTree as ET

    def _lire(source):
        try:
            return ET.fromstring(source[source.index("<hierarchy"):])
        except (ET.ParseError, ValueError):  # « ${x} = <hierarchy… » : la trace d'une affectation est tronquée
            return None

    # premier arbre lisible de la fin du test, sinon le dernier arbre lisible du corps
    candidats = _sources_ecran(getattr(test, "teardown", None)) + list(reversed(_sources_ecran(test)))
    racine = next((r for r in map(_lire, candidats) if r is not None), None)
    if racine is None:
        return []
    vus = []
    for n in racine.iter():
        for attr in ("text", "content-desc"):
            v = " ".join((n.get(attr) or "").split())
            if v and v not in vus:
                vus.append(v)
    return vus[:limite]


def parse_robot_output(output_xml: str = "results/mcp/output.xml") -> dict:
    """Résumé d'un output.xml : stats + tests en échec avec message, keyword fautif et textes affichés à l'écran au
    moment de l'échec (« textes_ecran », quand le run a journalisé l'arbre de l'écran)."""
    from robot.api import ExecutionResult

    result = ExecutionResult(str(projet.safe_path(output_xml)))
    total = result.statistics.total
    failures = []
    for test in result.suite.all_tests:
        if test.status == "FAIL":
            failures.append({"test": test.name, "tags": list(test.tags),
                             "message": test.message[:800],
                             "keyword_en_echec": " > ".join(deepest_fail(test, [])),
                             "textes_ecran": textes_ecran_echec(test)})
    return {"passes": total.passed, "echecs": total.failed,
            "skips": getattr(total, "skipped", 0), "tests_en_echec": failures}


def option_listener(listener, *args) -> str:
    """Valeur de --listener. Robot sépare les arguments par « : », ce qui coupe les chemins Windows
    (« C:\\… ») ; il accepte aussi « ; » comme séparateur : on l'emploie dès qu'un argument contient « : »."""
    args = [str(a) for a in args]
    sep = ";" if any(":" in a for a in args) else ":"
    return sep.join([str(listener), *args])


def cartographie_par_defaut() -> bool:
    """Mettre le graphe à jour pendant un run (cartographie), quand le lancement ne le précise pas : oui pour une
    application mobile, sauf si sa fiche dit non (Paramètres › « Mettre à jour le graphe à chaque run »)."""
    try:
        app = carte.app_courante()
        if not app:
            return False
        cfg = carte.config_app(app)
        mobile = bool(set(cfg.get("plateformes") or []) & {"android", "ios"})
        return mobile and str((cfg.get("automatisation") or {}).get("cartographie_runs", "oui")).lower() not in ("non", "false", "0")
    except Exception:  # noqa: BLE001 — fiche illisible : pas de cartographie implicite
        return False


def run_robot(target: str, include_tags: list[str] | None = None,
              exclude_tags: list[str] | None = None, variables: dict | None = None,
              dry_run: bool = False, output_dir: str = "results/mcp",
              xray_ticket: str = "", xray_mode: str = "live",
              exec_summary: str = "", plan_summary: str = "",
              test_environments: list[str] | None = None,
              jira_transition_start: str = "", jira_transition_end: str = "",
              jira_transition_end_if_fail: str = "",
              attach_screenshots: bool = True, jdd_env: str = "",
              jdd_jeux: list[str] | None = None, events_url: str = "",
              relancer_echecs: bool = False, cartographie: bool | None = None, timeout_s: int = 3600,
              tests: list[str] | None = None, jira_champs_execution: dict | None = None,
              jdd_variantes: dict | None = None, fichiers_arguments: list[str] | None = None,
              jdd_surcharges: dict | None = None) -> dict:
    """Lance une suite ou un dossier Robot Framework du projet puis renvoie le bilan.
    tests : tests précis (« <fichier>::<nom> », d'une ou plusieurs suites) au lieu de target : Robot --test.
    variables : ex. {'PLATFORM': 'android', 'DEVICE': 'emulator-5554'} (sélection du device).

    xray_ticket : une seule clé Jira, dont le type est détecté automatiquement :
      - Test Plan       -> crée une nouvelle exécution et l'ajoute au plan ;
      - Test Execution  -> met à jour cette exécution (tests manquants ajoutés) ;
      - autre ticket (US, epic…) ou clé projet seule (ex. DEMO) -> crée un plan + une exécution.
    xray_mode :
      - 'live' (défaut) : listener du MCP, test run en EXECUTING au démarrage de chaque test,
        PASSED / FAILED à la fin, heures de début et de fin, message d'échec et captures ;
      - 'listener_projet' : listener du projet (ROBOT_XRAY_LISTENER) avec la clé d'exécution ;
      - 'aucun'.
    test_environments : environnements Xray de l'exécution (défaut : valeur de PLATFORM).
    jira_transition_start / _end / _end_if_fail : transition Jira (nom de la transition ou du
      statut cible) appliquée au ticket d'exécution au début du run, à la fin, ou à la fin
      s'il y a au moins un échec.
    jdd_env / jdd_jeux : environnement et jeux de données à injecter (ex. 'recette',
      jdd_jeux vide = jeux référencés par la suite ;
      ['VIREMENT_STANDARD']). Les prérequis sont vérifiés AVANT le run : s'il manque des
      données, le run n'est pas lancé et le bilan indique « bloqué données ». Chaque jeu
      devient un dictionnaire &{JDD_<NOM>} utilisable dans « Initialiser Le Test ».
    jdd_variantes : profil choisi pour un jeu, ex. {'LOGIN_DEMO': 'LOGIN_DEMO_PLUS18'} : les tests qui
      utilisent &{JDD_LOGIN_DEMO} reçoivent les valeurs de la variante (déclarée « variante_de » dans le JDD).
    events_url : URL qui reçoit les événements du run en direct (interface web).
    cartographie : enrichit la carte de l'application pendant le run (écrans et transitions des
      tests mobiles, test Xray qui passe par chaque écran). Ralentit un peu chaque action.
    relancer_echecs : rejoue uniquement les tests en échec du run précédent (même output_dir).
      Pour mettre à jour la même exécution Xray, passer sa clé dans xray_ticket.
    fichiers_arguments : fichiers d'arguments du projet (ex. ['args/android.args', 'args/xray.args']) : le dépôt garde son
      lancement habituel (langue, variables, listeners du projet) ; les options de l'atelier, placées après, l'emportent
      sur une option à valeur unique (dossier de sortie), les listeners s'additionnent.
    La session Appium du MCP est fermée avant le run pour libérer le device."""
    sel = selection_tests(tests) if tests else None
    if sel:
        target = sel["cible"]
    if cartographie is None:  # non précisé au lancement : le réglage de l'application (mobile : oui)
        cartographie = not dry_run and cartographie_par_defaut()
    if fichiers_arguments is None:  # lancement habituel du dépôt (langue, PLATFORM, package du profil, listeners)
        fichiers_arguments = arguments_par_defaut(variables)
    if not dry_run:
        from atelier.integrations import postes_mac

        variables = postes_mac.variables_run(variables)
    if not dry_run:
        from atelier.domain import prerequis

        rfb = prerequis.browser_robot()
        if not rfb["ok"] and prerequis.suites_web(target):
            raise RuntimeError(f"Run web impossible : {rfb['detail']}. {rfb['solution']}")
    if session.etat["platform"]:
        session.stop_session()
    evenements.publier({"type": "run_lance", "suite": target})
    jdd_file = None
    jdd_info: dict | None = None
    if not jdd_env and not jdd_jeux and not dry_run:  # aucun environnement choisi : celui des jeux de la suite, s'il est seul
        # (un dry run ne résout aucune variable : il n'injecte rien et n'est jamais bloqué faute de données)
        choix = environnement_des_jeux(target, sel["fichiers"] if sel else None)
        if choix.get("bloque"):
            return {"statut": "bloqué données", "jdd": {"env": "", "references": choix["references"]}, "conseil": choix["bloque"]}
        jdd_env = choix.get("env", "")
    if jdd_env and not jdd_jeux:  # environnement seul : jeux référencés (&{JDD_<NOM>}) par la suite
        jdd_jeux = sorted({j for c in (sel["fichiers"] if sel else [target]) for j in jdd.detecter(c, jdd_env)["detectes"]})
    if jdd_jeux:
        if not jdd_env:
            raise ValueError("jdd_env est obligatoire avec jdd_jeux.")
        a_resoudre, renommer = jdd.appliquer_variantes(jdd_env, jdd_jeux, jdd_variantes)
        res = jdd.resoudre(jdd_env, a_resoudre, factice=dry_run)  # dry run : noms seulement, aucun secret lu
        res["jeux"] = {renommer.get(k, k): v for k, v in res["jeux"].items()}  # la variante prend la place de sa base
        jdd_info = {"env": jdd_env, "controles": res["controles"], "bloques": res["bloques"],
                    **({"variantes": {b: v for v, b in renommer.items()}} if renommer else {})}
        if res["bloques"]:
            return {"statut": "bloqué données", "jdd": jdd_info,
                    "conseil": "Préparer les données manquantes ou choisir un autre jeu, puis relancer."}
        jdd_info["valeurs"] = jdd.masquer(jdd_env, {k: v for k, v in res["jeux"].items() if k not in renommer.values()}) | \
            {b: jdd.masquer(jdd_env, {v: res["jeux"][b]})[v] for v, b in renommer.items()}
    out_abs = projet.safe_path(output_dir)
    out_abs.mkdir(parents=True, exist_ok=True)
    report_path = out_abs / "xray_live_report.json"
    if report_path.exists():
        report_path.unlink()

    cmd = [sys.executable, "-m", "robot"]
    for a in fichiers_arguments or []:
        cmd += ["--argumentfile", str(projet.safe_path(a))]
    cmd += ["--outputdir", str(out_abs)]  # absolu : Robot tourne dans le dépôt de code, les résultats restent dans le projet
    if cartographie:
        app = carte.app_courante()
        if not app:
            raise RuntimeError("Aucune application dans la carte : crée-la d'abord.")
        cmd += ["--listener", option_listener(LISTENERS / "cartographie_listener.py", app)]
    if relancer_echecs:
        prev = out_abs / "output.xml"
        if not prev.exists():
            raise FileNotFoundError("Aucun run précédent à relancer dans ce dossier de résultats.")
        shutil.copy(prev, out_abs / "output_precedent.xml")
        cmd += ["--rerunfailed", str(out_abs / "output_precedent.xml")]
    if jdd_jeux:
        jdd_file = jdd.ecrire_fichier_variables(res["jeux"], out_abs / ".jdd_resolu.yaml")
        cmd += ["--variablefile", str(jdd_file)]
        generes = {} if dry_run else jdd.valeurs_generees(jdd_env, a_resoudre, 200)
        if generes:  # identifiant unique, e-mail… : une valeur neuve à chaque test du run (un compte créé par test)
            for variante, base in renommer.items():  # la variante résolue prend le nom de sa base
                if f"JDD_{variante.upper()}" in generes:
                    generes[f"JDD_{base.upper()}"] = generes.pop(f"JDD_{variante.upper()}")
            f_generes = out_abs / ".jdd_generes.json"
            f_generes.write_text(json.dumps(generes, ensure_ascii=False), "utf-8")
            cmd += ["--listener", option_listener(LISTENERS / "jdd_genere_listener.py", f_generes)]
    if jdd_surcharges:  # valeurs de jeux changées avant le run (QAFlow › Exécuter), pour ce run seulement
        f_surcharges = out_abs / ".jdd_surcharges.json"
        f_surcharges.write_text(json.dumps(jdd_surcharges, ensure_ascii=False), "utf-8")
        cmd += ["--listener", option_listener(LISTENERS / "jdd_surcharge_listener.py", f_surcharges)]
    live_xray = bool(xray_ticket) and not dry_run and xray_mode == "live"
    if live_xray or events_url:
        platform = str((variables or {}).get("PLATFORM", ""))
        cfg = {
            "ticket": xray_ticket if live_xray else "",
            "events_url": events_url,
            "exec_summary": exec_summary or (f"Exécution auto – {Path(target).stem}"
                                             + (f" – {platform}" if platform else "")
                                             + f" – {datetime.now():%d/%m/%Y %H:%M}"),
            "plan_summary": plan_summary,
            "test_environments": test_environments if test_environments is not None
            else ([platform] if platform else []),
            "transition_start": jira_transition_start,
            "transition_end": jira_transition_end,
            "transition_end_if_fail": jira_transition_end_if_fail,
            "champs_execution": jira_champs_execution or {},  # champs Jira de la Test Execution créée (environnement, build…)
            "attach_screenshots": attach_screenshots,
            "output_dir": str(out_abs),
            "outbox_dir": str(out_abs / "xray" / f"{datetime.now():%Y%m%d-%H%M%S-%f}"),
            "report": str(report_path),
        }
        cfg_path = out_abs / "xray_run_config.json"
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
        listener = LISTENERS / "xray_live_listener.py"
        cmd += ["--listener", option_listener(listener, cfg_path)]
    elif xray_ticket and not dry_run and xray_mode == "listener_projet":
        tpl = os.environ.get("ROBOT_XRAY_LISTENER", "")
        if not tpl:
            raise RuntimeError("ROBOT_XRAY_LISTENER non configuré.")
        cmd += ["--listener", tpl.replace("{exec_key}", xray_ticket),
                "--variable", f"XRAY_EXECUTION_KEY:{xray_ticket}"]

    for t in include_tags or []:
        cmd += ["--include", t]
    for t in exclude_tags or []:
        cmd += ["--exclude", t]
    for k, v in (variables or {}).items():
        cmd += ["--variable", f"{k}:{v}"]
    if dry_run:
        cmd.append("--dryrun")
    for nom in (sel["noms"] if sel else []):
        cmd += ["--test", nom.replace("[", "[[]")]  # motif Robot : « [ » ouvrirait une classe de caractères
    cmd += sel["fichiers"] if sel else [projet.relatif(projet.safe_path(target))]

    try:
        # stdin=DEVNULL : Robot ne lit jamais l'entrée ; hériter d'un tube que le parent lit (serveur MCP HTTP) le bloquait
        proc = subprocess.Popen(cmd, cwd=projet.racine_code(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, errors="replace", env=env_robot())
        EN_COURS["proc"], EN_COURS["arret"] = proc, False
        try:
            sortie, erreurs = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            sortie, erreurs = proc.communicate()
            erreurs += f"\nDélai dépassé ({timeout_s} s) : run interrompu."
    finally:
        EN_COURS["proc"] = None
        if jdd_file and jdd_file.exists():
            jdd_file.unlink()  # contient des secrets résolus : jamais conservé
    bilan: dict = {"commande": " ".join(cmd), "code_retour": proc.returncode,
                   "console_fin": sortie[-3000:], "erreurs": erreurs[-2000:], "output_dir": output_dir}
    if EN_COURS.get("arret"):
        bilan["arrete"] = True
    output = out_abs / "output.xml"
    if output.exists():
        try:
            bilan["resultat"] = parse_robot_output(output.relative_to(projet.PROJECT_DIR).as_posix())
        except Exception as e:  # noqa: BLE001 - run arrêté ou tué : output.xml vide ou tronqué, le bilan (console, arrêt) reste utile
            bilan["rapport_illisible"] = f"output.xml incomplet (run interrompu) : {str(e)[:200]}"
    if report_path.exists():
        bilan["xray"] = json.loads(report_path.read_text("utf-8"))
        if live_xray and bilan["xray"].get("execution"):
            try:  # log.html / report.html n'existent qu'après la fin de Robot : envoi ici, via le journal
                from atelier.execution.journal_xray import envoyer_artefacts

                bilan["xray"]["artefacts"] = envoyer_artefacts(cfg["outbox_dir"], out_abs, bilan["xray"])
            except Exception as e:  # noqa: BLE001 - invariant : jamais d'échec du run à cause de Xray
                bilan["xray"]["artefacts"] = {"envoye": False, "erreur": str(e)[:300]}
    if jdd_info:
        bilan["jdd"] = jdd_info
    if cartographie and not dry_run:
        try:  # le run a mis la carte à jour : les parcours reçoivent les écrans que le CORPS de leurs tests a traversés
            from atelier.generation import adoption

            bilan["parcours"] = adoption.ecrans_des_parcours(depuis_depot=False)
            from atelier.discovery import recalibrage

            recalibrage.lancer_en_fond()  # confronte la carte aux scripts, à part : jamais bloquant
        except Exception as e:  # noqa: BLE001 — invariant : la mise à jour du graphe n'interrompt jamais un run
            bilan["parcours"] = {"erreur": str(e)[:300]}
    evenements.publier({"type": "run_bilan", "bilan": bilan})
    return bilan


def derniers_resultats(dossier: str = "results", reels: bool = False) -> dict:
    """Dernier statut connu de chaque test Robot, lu dans les output.xml du dossier de résultats
    (le plus récent l'emporte). Clé : « <fichier relatif>::<nom du test> ». reels : ignorer les dry runs."""
    base = projet.safe_path(dossier)
    out: dict = {}
    if not base.exists():
        return out
    for f in sorted(base.rglob("output.xml"), key=lambda p: p.stat().st_mtime):
        for cle, x in _tests_du_resultat(f):
            if reels and not x["reel"]:
                continue
            out[cle] = dict(x)
    return out


def historique_resultats(dossier: str = "results") -> dict:
    """Tous les résultats RÉELS de chaque test (dry runs ignorés), du plus ancien au plus récent : clé
    « <fichier relatif>::<nom du test> » -> [{statut, fin}]. Sert à compter les réussites stables (invariant 5)."""
    base = projet.safe_path(dossier)
    out: dict = {}
    if not base.exists():
        return out
    for f in sorted(base.rglob("output.xml"), key=lambda p: p.stat().st_mtime):
        for cle, x in _tests_du_resultat(f):
            if x["reel"]:
                out.setdefault(cle, []).append({"statut": x.get("statut", ""), "fin": x.get("fin", "")})
    return out


def output_complet(f) -> bool:
    """Robot écrit output.xml au fil du run : le fichier n'est complet (balise </robot> finale) qu'à la fin."""
    try:
        with open(f, "rb") as h:
            h.seek(0, 2)
            h.seek(max(0, h.tell() - 200))
            return b"</robot>" in h.read()
    except OSError:
        return False


_MEMOIRE_RESULTATS: dict = {}  # output.xml -> (date, taille, projet, tests lus) : un résultat de run ne change plus


def _tests_du_resultat(f: Path) -> list:
    """Tests d'un output.xml (clé, statut…). Chaque écran relisait tous les output.xml du projet (3 s pour 47 runs) :
    un fichier déjà lu n'est relu que si sa date ou sa taille change."""
    from robot.api import ExecutionResult

    try:
        st = f.stat()
    except OSError:
        return []
    sig = (st.st_mtime_ns, st.st_size, str(projet.PROJECT_DIR))
    m = _MEMOIRE_RESULTATS.get(str(f))
    if m and m[0] == sig:
        return m[1]
    disque = f.with_name(".tests_du_resultat.json")  # lecture déjà faite par un autre processus (gros output.xml : minutes)
    try:
        d = json.loads(disque.read_text("utf-8"))
        if d.get("sig") == [st.st_mtime_ns, st.st_size] and d.get("projet") == str(projet.PROJECT_DIR):
            l = [tuple(x) for x in d["tests"]]
            _MEMOIRE_RESULTATS[str(f)] = (sig, l)
            return l
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not output_complet(f) and time.time() - st.st_mtime < 300:
        return []  # run en cours : Robot écrit encore ce fichier, le lire (secondes pour une campagne) ne donnerait rien
    try:
        res = ExecutionResult(str(f))
    except Exception:
        # run en cours d'écriture : relu au prochain appel ; run arrêté (output.xml tronqué, qui ne bouge plus depuis une
        # minute) : retenu comme vide, sinon chaque écran le relisait en vain (plusieurs secondes pour un gros fichier)
        if time.time() - st.st_mtime > 60:
            _MEMOIRE_RESULTATS[str(f)] = (sig, [])
            try:  # et retenu sur disque : aucun processus ne le relira
                disque.write_text(json.dumps({"sig": [st.st_mtime_ns, st.st_size], "projet": str(projet.PROJECT_DIR), "tests": []}), "utf-8")
            except OSError:
                pass
        return []
    l = []
    for t in res.suite.all_tests:
        src = Path(str(t.source)) if t.source else None
        try:
            rel = projet.relatif(src) if src else ""
        except ValueError:
            rel = str(src)
        l.append((f"{rel}::{t.name}", {"statut": t.status, "message": t.message[:300], "reel": _execute(t),
                                        "fin": str(t.end_time or ""), "output": f.relative_to(projet.PROJECT_DIR).as_posix()}))
    _MEMOIRE_RESULTATS[str(f)] = (sig, l)
    try:
        disque.write_text(json.dumps({"sig": [st.st_mtime_ns, st.st_size], "projet": str(projet.PROJECT_DIR), "tests": l},
                                     ensure_ascii=False), "utf-8")
    except OSError:
        pass  # dossier en lecture seule : la mémoire du processus suffit
    return l


def _execute(element) -> bool:
    """Au moins un keyword réellement exécuté. Un dry run ne lance aucun keyword de bibliothèque (tous « NOT RUN ») :
    un test « PASS » en dry run n'a vérifié ni écran ni assertion."""
    structure = ("KEYWORD", "SETUP", "TEARDOWN", "IF/ELSE ROOT", "IF", "ELSE IF", "ELSE", "FOR", "ITERATION",
                 "TRY/EXCEPT ROOT", "TRY", "EXCEPT", "FINALLY", "WHILE", "GROUP")
    setup = getattr(element, "setup", None)
    for x in [*([setup] if setup and getattr(setup, "name", "") else []), *(getattr(element, "body", None) or [])]:
        if getattr(x, "type", "") not in structure:
            continue
        # un keyword de bibliothèque peut avoir un corps de messages de log : seuls les enfants structurels comptent
        if any(getattr(y, "type", "") in structure for y in (getattr(x, "body", None) or [])):
            if _execute(x):
                return True
        elif getattr(x, "type", "") in ("KEYWORD", "SETUP", "TEARDOWN") and getattr(x, "status", "NOT RUN") != "NOT RUN":
            return True
    return False
