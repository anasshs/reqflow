"""Promptfoo (https://www.promptfoo.dev) pour le module chatbot : outil existant, appelé en ligne de commande. L'atelier
écrit sa configuration, le lance, et relit son résultat ; il n'implémente ni génération ni jugement par IA lui-même.

- evaluer   : `promptfoo eval`. Le « fournisseur » est un script de REJEU (fournisseur_rejeu.py, écrit dans la campagne)
              qui rend la réponse que le chatbot a réellement donnée sur le téléphone : Promptfoo qualifie des réponses
              déjà collectées, il ne parle à aucun modèle pour les produire. Les contrôles déterministes (contient, regex)
              ne demandent aucune clé ; un contrôle en langage naturel (llm-rubric) demande un modèle juge.
- variantes : `promptfoo generate dataset` propose de nouvelles formulations à partir des inputs choisis (modèle requis).
              Elles entrent au référentiel « à valider » : le QA décide.

Le modèle (juge et générateur) se règle dans chatbot/config.yaml (`promptfoo.fournisseur`, ex. « anthropic:messages:
claude-sonnet-5-5 ») ; sa clé reste dans l'environnement du poste (ANTHROPIC_API_KEY…), jamais dans un fichier."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import yaml

DELAI_S = 600
PREFIXES = {"contient": "icontains", "contient pas": "not-icontains", "regex": "regex", "egal": "equals", "égal": "equals"}
REJEU = '''"""Fournisseur de rejeu (généré par l'atelier) : rend à Promptfoo la réponse collectée sur le téléphone pour ce cas."""
import json
from pathlib import Path


def call_api(prompt, options, context):
    cas = (context.get("vars") or {}).get("cas", "")
    f = Path(__file__).with_name("reponses.json")
    r = (json.loads(f.read_text("utf-8")) if f.exists() else {}).get(cas)
    if r is None:
        return {"error": "aucune réponse collectée pour " + cas}
    return {"output": r}
'''


def commande() -> list[str] | None:
    """Ligne de commande de Promptfoo sur ce poste (PROMPTFOO_CLI, sinon « promptfoo » du PATH) ; None s'il est absent.
    Jamais de « npx » implicite : il téléchargerait le paquet sans que personne l'ait décidé."""
    perso = os.environ.get("PROMPTFOO_CLI", "").strip()
    exe = shutil.which(perso or "promptfoo") or shutil.which("promptfoo.cmd")
    return [exe] if exe else None


_VERSIONS: dict = {}  # (exécutable, date du fichier) -> version : « promptfoo --version » met plus de dix secondes


def _version(c: list[str]) -> str:
    """Version de Promptfoo, demandée UNE fois par exécutable (et redemandée s'il est remplacé) : l'écran lit cet état à
    chaque affichage."""
    try:
        cle = (c[0], os.path.getmtime(c[0]))
    except OSError:
        cle = (c[0], 0)
    if cle not in _VERSIONS:
        try:
            v = subprocess.run([*c, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout.strip()[:40]
        except (OSError, subprocess.SubprocessError):
            return ""  # échec non retenu : redemandé au prochain affichage
        _VERSIONS[cle] = v
    return _VERSIONS[cle]


def etat(cfg: dict | None = None) -> dict:
    """{installe, version, fournisseur, cle_presente, pret_juge} — pour dire au QA ce qui marche sur ce poste."""
    c = commande()
    version = _version(c) if c else ""
    fournisseur = str(((cfg or {}).get("promptfoo") or {}).get("fournisseur") or "")
    variable = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}.get(fournisseur.split(":")[0], "")
    cle = bool(os.environ.get(variable)) if variable else bool(fournisseur)
    return {"installe": bool(c), "version": version, "fournisseur": fournisseur, "variable_cle": variable, "cle_presente": cle,
            "pret_juge": bool(c and fournisseur and cle),
            "installer": "npm install -g promptfoo (puis relancer l'atelier), ou PROMPTFOO_CLI=<chemin>"}


def assertions(attendu: str, avec_juge: bool) -> tuple[list[dict], bool]:
    """Résultat attendu d'un input -> contrôles Promptfoo. Une ligne par contrôle : « contient: X », « contient pas: X »,
    « regex: X », « égal: X » (déterministes) ; toute autre ligne est un critère en langage naturel (llm-rubric), qui
    demande un modèle juge. Rend (contrôles, il reste un critère non évaluable faute de juge)."""
    out, sans_juge = [], False
    for ligne in [l.strip() for l in str(attendu or "").splitlines() if l.strip()]:
        m = re.match(r"^(contient pas|contient|regex|[ée]gal)\s*:\s*(.+)$", ligne, re.I)
        if m:
            out.append({"type": PREFIXES[m.group(1).lower()], "value": m.group(2).strip()})
        elif avec_juge:
            out.append({"type": "llm-rubric", "value": ligne})
        else:
            sans_juge = True
    return out, sans_juge


def ecrire_configuration(dossier: Path, cas: list[dict], reponses: dict, cfg: dict) -> dict:
    """promptfooconfig.yaml, reponses.json et fournisseur_rejeu.py de la campagne. {fichier, tests, sans_juge: [cas]}."""
    e = etat(cfg)
    tests, sans_juge = [], []
    for c in cas:
        a, reste = assertions(c.get("expected_result", ""), e["pret_juge"])
        if reste:
            sans_juge.append(c["cas"])
        if a and c["cas"] in reponses:
            tests.append({"description": c["cas"], "vars": {"cas": c["cas"], "user_input": c["user_input"], "intent": c["intent"]}, "assert": a})
    conf = {"description": f"Chatbot — campagne {dossier.name}", "prompts": ["{{user_input}}"],
            "providers": [{"id": "file://fournisseur_rejeu.py", "label": "réponse collectée sur le téléphone"}], "tests": tests}
    if e["pret_juge"]:
        conf["defaultTest"] = {"options": {"provider": e["fournisseur"]}}
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "promptfooconfig.yaml").write_text(yaml.safe_dump(conf, allow_unicode=True, sort_keys=False), "utf-8")
    (dossier / "reponses.json").write_text(json.dumps(reponses, ensure_ascii=False, indent=1), "utf-8")
    (dossier / "fournisseur_rejeu.py").write_text(REJEU, "utf-8")
    return {"fichier": str(dossier / "promptfooconfig.yaml"), "tests": len(tests), "sans_juge": sans_juge}


def _lancer(args: list[str], cwd: Path, lanceur=None) -> subprocess.CompletedProcess:
    c = commande()
    if not c and not lanceur:
        raise FileNotFoundError("Promptfoo n'est pas installé sur ce poste : " + etat()["installer"] + ".")
    env = {**os.environ, "PROMPTFOO_DISABLE_TELEMETRY": "1", "PROMPTFOO_DISABLE_UPDATE": "1", "PROMPTFOO_DISABLE_SHARING": "1",
           "PROMPTFOO_PYTHON": os.environ.get("PROMPTFOO_PYTHON") or __import__("sys").executable, "NO_COLOR": "1"}
    run = lanceur or (lambda ligne, **k: subprocess.run(ligne, **k))
    return run([*(c or ["promptfoo"]), *args], cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
               timeout=DELAI_S, stdin=subprocess.DEVNULL)


def evaluer(dossier: Path, lanceur=None) -> dict:
    """Lance `promptfoo eval` sur la campagne et rend {cas: {succes, raison, controles}} ; {} si aucun test à évaluer."""
    conf = yaml.safe_load((dossier / "promptfooconfig.yaml").read_text("utf-8"))
    if not conf.get("tests"):
        return {}
    sortie = dossier / "promptfoo_resultats.json"
    sortie.unlink(missing_ok=True)
    r = _lancer(["eval", "-c", "promptfooconfig.yaml", "-o", sortie.name, "--no-cache", "--no-progress-bar", "--no-table", "--no-write"], dossier, lanceur)
    if not sortie.exists():
        raise RuntimeError("Promptfoo n'a pas rendu de résultat : " + ((r.stderr or r.stdout or "").strip()[-400:] or f"code {r.returncode}"))
    return lire_resultats(json.loads(sortie.read_text("utf-8")))


def lire_resultats(data: dict) -> dict:
    """Résultat de `promptfoo eval -o x.json` -> {cas: {succes, raison, controles: [{type, valeur, succes, raison}]}}."""
    lignes = (data.get("results") or {}).get("results") if isinstance(data.get("results"), dict) else data.get("results")
    out = {}
    for x in lignes or []:
        cas = ((x.get("vars") or {}).get("cas")) or ((x.get("testCase") or {}).get("vars") or {}).get("cas") or (x.get("testCase") or {}).get("description")
        if not cas:
            continue
        g = x.get("gradingResult") or {}
        controles = [{"type": ((c.get("assertion") or {}).get("type") or ""), "valeur": str((c.get("assertion") or {}).get("value") or "")[:200],
                      "succes": bool(c.get("pass")), "raison": str(c.get("reason") or "")[:300]} for c in g.get("componentResults") or []]
        out[cas] = {"succes": bool(x.get("success", g.get("pass"))), "raison": str(g.get("reason") or x.get("error") or "")[:400],
                    "erreur": str(x.get("error") or "")[:300], "controles": controles}
    return out


def variantes(dossier: Path, inputs: list[dict], cfg: dict, par_input: int = 3, lanceur=None) -> list[dict]:
    """Nouvelles formulations proposées par Promptfoo (`generate dataset`) à partir des inputs choisis. Rend
    [{intent, user_input, expected_widget, expected_result, language}] ; rien n'est ajouté au référentiel ici."""
    e = etat(cfg)
    if not (lanceur or e["pret_juge"]):
        raise RuntimeError("Génération de variantes indisponible : " + (
            "Promptfoo n'est pas installé (" + e["installer"] + ")." if not e["installe"] else
            "aucun modèle réglé (promptfoo.fournisseur dans chatbot/config.yaml)." if not e["fournisseur"] else
            f"la clé du modèle manque dans l'environnement du poste ({e['variable_cle']})."))
    dossier.mkdir(parents=True, exist_ok=True)
    out = []
    par_intent: dict = {}
    for i in inputs:
        par_intent.setdefault(i["intent"], []).append(i)
    for intent, l in par_intent.items():
        conf = {"description": f"Formulations d'utilisateurs d'une application bancaire pour l'intention « {intent} », en {l[0].get('language') or 'fr'}",
                "prompts": ["{{user_input}}"], "providers": [e["fournisseur"] or "echo"],
                "tests": [{"vars": {"user_input": i["user_input"]}} for i in l]}
        f, s = dossier / f"variantes_{re.sub(r'[^a-z0-9]+', '_', intent.lower())}.yaml", dossier / "variantes_sortie.yaml"
        f.write_text(yaml.safe_dump(conf, allow_unicode=True, sort_keys=False), "utf-8")
        s.unlink(missing_ok=True)
        r = _lancer(["generate", "dataset", "-c", f.name, "-o", s.name, "--numPersonas", "1", "--numTestCasesPerPersona", str(max(1, par_input * len(l))),
                     "--instructions", f"Uniquement des reformulations naturelles de la même demande (« {intent} »), dans la même langue, sans donnée personnelle réelle."],
                    dossier, lanceur)
        if not s.exists():
            raise RuntimeError("Promptfoo n'a pas rendu de variantes : " + ((r.stderr or r.stdout or "").strip()[-400:] or f"code {r.returncode}"))
        lu = yaml.safe_load(s.read_text("utf-8")) or {}
        connus = {i["user_input"].casefold() for i in l}
        for t in (lu.get("tests") if isinstance(lu, dict) else lu) or []:
            texte = " ".join(str((t.get("vars") or {}).get("user_input") or "").split())
            if texte and texte.casefold() not in connus:
                connus.add(texte.casefold())
                out.append({"intent": intent, "user_input": texte[:500], "expected_widget": l[0].get("expected_widget", ""),
                            "expected_result": l[0].get("expected_result", ""), "language": l[0].get("language") or "fr"})
    return out
