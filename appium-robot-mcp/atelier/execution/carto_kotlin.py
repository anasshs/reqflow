"""Cartographie d'un run Kotlin (UI Automator / Espresso) : le socle Kotlin ENREGISTRE (socle/Carto.kt : écran avant / après
chaque action, étape métier k_…, début / fin / rupture de chaque test, dans le dossier de l'APK de test sur l'appareil) ;
l'atelier récupère ce dossier après le run et l'INGÈRE dans la même carte que les runs Robot : écrans observés, transitions
(avec le test qui les a traversées), traces (préambule / corps, vérifications, rupture). Un seul moteur de graphe pour
toutes les technologies : chaque run Kotlin met le graphe et les évolutions de l'application à jour.

Aucune valeur saisie n'est enregistrée côté Kotlin (la cible seulement) ; les textes qui sont des données (noms, libellés
bancaires) sont écartés à la lecture de l'écran (parsing.donnee_probable)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

ARGS = ["-e", "cartographie", "1", "-e", "listener", "ma.simple.tnr.socle.CartoListener"]
_CORPS = re.compile(r"(?i)^(when|then|quand|lorsque|alors)\s+")


def arguments(paquet_listener: str = "") -> list[str]:
    """Arguments d'instrumentation qui activent la cartographie (listener du paquet de tests du projet Kotlin)."""
    if not paquet_listener:
        return list(ARGS)
    return ["-e", "cartographie", "1", "-e", "listener", f"{paquet_listener}.socle.CartoListener"]


def recuperer(udid: str, paquet_tests: str, dest: Path, lanceur=None) -> Path | None:
    """Copie le dossier de cartographie (adb pull) puis le vide sur l'appareil. Selon l'appareil, le dossier externe de l'APK
    de test n'existe pas et le socle écrit dans celui de l'APK hôte (paquet sans « .test ») : les deux sont essayés."""
    dest.mkdir(parents=True, exist_ok=True)
    run = lanceur or (lambda c: subprocess.run(c, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600))
    local = dest / "carto"
    paquets = [paquet_tests] + ([paquet_tests[:-5]] if paquet_tests.endswith(".test") else [])
    for p in paquets:
        distant = f"/sdcard/Android/data/{p}/files/carto"
        r = run(["adb", "-s", udid, "pull", distant, str(dest)])
        if getattr(r, "returncode", 1) == 0 and local.exists():
            run(["adb", "-s", udid, "shell", "rm", "-rf", distant])
            return local
    return None


def _ascii(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower())


def _libelle(k: str) -> str:
    """k_je_me_connecte_au_compte_valide -> « Je Me Connecte Au Compte Valide »."""
    return " ".join(w.capitalize() for w in re.sub(r"^k_", "", k or "").split("_") if w)


def _phases_robot(cle: str) -> dict[str, str]:
    """Étapes de premier niveau du test Robot de même clé (k_ normalisé) -> préambule / corps : le Kotlin porté perd les
    mots Gherkin, le dépôt Robot les garde."""
    try:
        from atelier.execution import depot_robot

        inv = depot_robot.lire_depot()
    except Exception:  # noqa: BLE001
        return {}
    t = next((x for x in inv["tests"].values() if cle and cle in (x.get("cles_xray") or [])), None)
    if not t:
        return {}
    appels = t.get("appels") or []
    i = next((n for n, a in enumerate(appels) if _CORPS.match(a.strip())), None)
    out = {}
    for n, a in enumerate(appels):
        nom = re.sub(r"(?i)^(given|when|then|and|but|étant donné|etant donne|soit|quand|lorsque|alors|et|mais)\s+", "", a.strip())
        out[_ascii(nom)] = "corps" if i is None or n >= i else "preambule"
    return out


def _cible(brut: str) -> str:
    """Cible d'UI Automator (« BySelector [RES='\Qcom.x:id/btn\E'] ») -> locator lisible par la carte (« id=com.x:id/btn »)."""
    brut = re.sub(r"\\[QE]", "", str(brut or ""))
    m = re.search(r"RES='([^']+)'", brut)
    if m:
        return "id=" + m.group(1)
    m = re.search(r"DESC='([^']+)'", brut)
    if m:
        return "accessibility_id=" + m.group(1)
    m = re.search(r"TEXT='([^']+)'", brut)
    return f'xpath=//*[@text="{m.group(1)}"]' if m else brut


def ingerer(dossier: Path, app: str | None = None) -> dict:
    """Journal + hiérarchies -> carte (écrans, transitions), traces des tests. {tests, ecrans, transitions}."""
    from atelier.discovery import carte
    from atelier.discovery.parsing import parse_elements

    journal = dossier / "journal.jsonl"
    if not journal.exists():
        return {"tests": 0, "ecrans": 0, "transitions": 0}
    build = carte.config_app(app).get("build", "")
    vus: dict[str, dict] = {}

    def ecran(fichier: str, cle: str) -> dict | None:
        if not fichier:
            return None
        if fichier not in vus:
            f = dossier / fichier
            if not f.exists():
                return None
            els = parse_elements(f.read_text("utf-8", errors="replace"), "android")
            vus[fichier] = carte.observer(els, "android", build=build, test_key=cle or None, s=app)
        return vus[fichier]

    tests, n_trans = 0, 0
    courant: dict = {}
    for ligne in journal.read_text("utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(ligne)
        except ValueError:
            continue
        typ, cle = ev.get("type"), ev.get("cle", "")
        if typ == "debut":
            courant = {"cle": cle, "nom": ev.get("test", ""), "etapes": [], "phases": _phases_robot(cle)}
            continue
        if not courant:
            continue
        phase = courant["phases"].get(_ascii(re.sub(r"^k_", "", ev.get("racine", ""))), "corps")
        etape = _libelle(ev.get("etape", ""))
        if typ in ("tap", "saisie"):
            a, b = ecran(ev.get("avant", ""), cle), ecran(ev.get("apres", ""), cle)
            cible = _cible(ev.get("cible", ""))
            genre = "tap" if typ == "tap" else "type_text"
            el = carte.cle_pour_locator(a["id"], cible, "android", app) if a and cible else ""
            if a and cible:  # élément manipulé, que l'écran change ou non (comme le listener Robot)
                carte.enregistrer_touche(a["id"], "android", el, cible, genre, etape, cle or None, s=app)
            if typ == "saisie" and a:
                courant["etapes"].append({"type": "saisie", "ecran": a["id"], "nom": a.get("nom") or "", "donnee": "<valeur Kotlin>",
                                          "phase": phase, "etape": etape})
            if a and b and a["id"] != b["id"]:
                carte.enregistrer_transition(a["id"], b["id"], "android", {"type": genre, "locator": cible, "libelle": etape, "cle": el},
                                             source="kotlin", s=app, test_key=cle or None)
                n_trans += 1
                courant["etapes"].append({"type": "passage", "de": a["id"], "ecran": b["id"], "nom": b.get("nom") or "",
                                          "action": etape or typ, "phase": phase, "etape": etape, "element": el})
            elif a and typ == "tap" and cible:
                courant["etapes"].append({"type": "action", "ecran": a["id"], "nom": a.get("nom") or "", "action": etape or typ,
                                          "phase": phase, "etape": etape, "element": el})
        elif typ == "verification":
            e = ecran(ev.get("ecran", ""), cle)
            if e:
                cible = _cible(ev.get("cible", ""))
                el = carte.cle_pour_locator(e["id"], cible, "android", app) if cible else ""
                courant["etapes"].append({"type": "verification", "ecran": e["id"], "nom": e.get("nom") or "", "verification": etape,
                                          "cible": el or next(iter(sorted(i for i in carte.identites_locator(cible) if ":" not in i)), ""),
                                          "element": el, "phase": phase, "etape": etape})
        elif typ == "fin":
            rupture = None
            if ev.get("statut") == "FAIL":
                e = ecran(ev.get("ecran", ""), cle)
                rupture = {"ecran": (e or {}).get("id", ""), "nom": (e or {}).get("nom", ""), "message": ev.get("message", ""),
                           "etape": _libelle(ev.get("etape", ""))}
            carte.enregistrer_trace(cle or courant["nom"], courant["nom"], ev.get("statut", ""), courant["etapes"], rupture, s=app)
            tests += 1
            courant = {}
    return {"tests": tests, "ecrans": len({e["id"] for e in vus.values() if e}), "transitions": n_trans}


def recuperer_et_ingerer(udid: str, paquet_tests: str, dossier_run: Path, app: str | None = None, lanceur=None) -> dict:
    local = recuperer(udid, paquet_tests, dossier_run, lanceur)
    if not local:
        return {"ok": False, "message": "Aucune cartographie récupérée sur l'appareil (cartographie inactive ou dossier absent)."}
    r = ingerer(local, app)
    shutil.rmtree(local, ignore_errors=True)  # hiérarchies brutes : plus utiles une fois ingérées
    return {"ok": True, **r}
