"""Une demande à l'agent AJOUTE au dépôt, elle ne modifie pas l'existant.

Au dépôt de la demande, l'atelier prend une photo de l'existant : le corps de chaque keyword, la valeur de chaque locator et
l'empreinte de chaque test (ce qu'il exécute réellement, maintenance.empreinte_test). À la fin, l'écart dit :
- l'existant modifié : keyword existant réécrit ou supprimé, locator existant changé ou supprimé, nouveau keyword qui porte
  le nom d'un keyword existant (Robot ne sait plus lequel appeler : les tests existants cassent) ;
- l'impact RÉEL : les tests existants dont ce qu'ils exécutent a changé. Un keyword, un locator ou un test AJOUTÉ à un
  fichier partagé ne change aucune empreinte : rien à rejouer ;
- parmi eux, les tests SENSIBLES (donnée réelle créée, code / mot de passe faux tapé, compte qu'on peut bloquer) : jamais
  rejoués par l'agent, l'automaticien les rejoue lui-même.
La photo est un petit fichier JSON (studio/photos_existant/<demande>.json) ; aucune valeur de donnée n'y est écrite."""
from __future__ import annotations

import hashlib
import json
import re

from atelier.domain import projet

# nom ou tag d'un test qu'on ne rejoue pas sans l'automaticien : il crée une donnée, ou tape une valeur fausse sur un
# élément qui se bloque après quelques essais (code OBA / OTP / PIN, mot de passe, identifiant)
_SECRET_FAUX = re.compile(r"(oba|otp|pin|code|mot de passe|password|identifiant|compte).{0,40}"
                          r"(invalide|erron|incorrect|faux|fausse|bloqu|inconnu)"
                          r"|(invalide|erron|incorrect|faux|fausse).{0,40}(oba|otp|pin|code|mot de passe|password)"
                          r"|bloqu\w* (du|le) compte|trois [ée]checs|\d+ [ée]checs", re.I)
TAGS_SENSIBLES = {"consomme_donnee", "sensible", "bloquant", "otp"}


def _dossier():
    return projet.PROJECT_DIR / "studio" / "photos_existant"


def _norm(nom: str) -> str:  # comme Robot : casse, espaces et soulignés ignorés
    return re.sub(r"[\s_]+", "", str(nom or "")).casefold()


def sensible(t: dict) -> str:
    """Raison pour laquelle l'agent ne rejoue pas ce test (vide : il peut le rejouer)."""
    tags = {str(x).casefold() for x in t.get("tags") or []}
    if tags & TAGS_SENSIBLES:
        return "tagué " + ", ".join(sorted(tags & TAGS_SENSIBLES))
    if _SECRET_FAUX.search(str(t.get("nom") or "")):
        return "tape une valeur fausse qui peut bloquer le compte (code, mot de passe, identifiant)"
    return ""


def photo() -> dict:
    """L'existant tel qu'il est maintenant : {keywords: {id: {nom, fichier, h}}, locators: {id: h}, tests: {id: {...}}}."""
    from atelier.execution.depot_robot import lire_depot
    from atelier.generation import maintenance

    inv = lire_depot()
    cache: dict = {}
    kws = {}
    for kid, k in inv["keywords"].items():
        lignes = maintenance._lignes(k["fichier"], cache)
        debut, fin = int(k.get("ligne") or 1), int(k.get("fin") or k.get("ligne") or 1)
        corps = "\n".join(x.rstrip() for x in lignes[debut - 1:fin] if x.strip())
        kws[kid] = {"nom": k.get("nom", ""), "fichier": k.get("fichier", ""), "h": hashlib.sha1(corps.encode()).hexdigest(),
                    "doublons": sorted(x.rsplit(":", 1)[0] for x in k.get("doublons") or [])}
    locs = {lid: hashlib.sha1(f"{l.get('valeur', '')}|{'|'.join(l.get('secours') or [])}".encode()).hexdigest()
            for lid, l in inv["locators"].items()}
    tests = {}
    for tid, t in inv["tests"].items():
        try:
            h = maintenance.empreinte_test(inv, tid, cache)
        except Exception:  # noqa: BLE001 — test illisible : comparé sur rien, il ne sera jamais dit impacté à tort
            h = ""
        tests[tid] = {"nom": t.get("nom", ""), "fichier": t.get("fichier", ""), "tags": list(t.get("tags") or []), "h": h}
    return {"keywords": kws, "locators": locs, "tests": tests}


def prendre(did: str) -> None:
    """Photo de l'existant au dépôt de la demande. Une reprise garde la photo d'origine : l'écart se mesure depuis le début."""
    f = _dossier() / f"{did}.json"
    if f.exists():
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(photo(), ensure_ascii=False), "utf-8")


def ecart(did: str, tests_demande: list[str] | None = None) -> dict:
    """Ce que la demande a changé dans l'existant et les tests existants à rejouer (agent / automaticien)."""
    f = _dossier() / f"{did}.json"
    if not f.exists():
        return {"photo": False, "existant_modifie": [], "a_rejouer_par_agent": [], "a_rejouer_par_vous": []}
    avant, apres = json.loads(f.read_text("utf-8")), photo()
    ka, kp = avant["keywords"], apres["keywords"]
    modifie = []
    for kid, k in ka.items():
        if kid not in kp:
            modifie.append({"type": "keyword supprimé", "nom": k["nom"], "fichier": k["fichier"]})
        elif kp[kid]["h"] != k["h"] and kp[kid]["fichier"] == k["fichier"]:
            modifie.append({"type": "keyword existant modifié", "nom": k["nom"], "fichier": k["fichier"]})
    for kid, k in kp.items():  # même nom qu'un keyword existant, dans un autre fichier : Robot ne sait plus lequel appeler
        if kid in ka:
            tous = lambda x: {x["fichier"], *(x.get("doublons") or [])}  # noqa: E731 — le premier lu fait foi pour Robot
            for f in sorted(tous(k) - tous(ka[kid])):
                modifie.append({"type": "keyword en double (même nom qu'un keyword existant)", "nom": k["nom"], "fichier": f,
                                "existant": ka[kid]["fichier"]})
    for lid, h in avant["locators"].items():
        if lid not in apres["locators"]:
            modifie.append({"type": "locator supprimé", "nom": lid, "fichier": ""})
        elif apres["locators"][lid] != h:
            modifie.append({"type": "locator existant modifié", "nom": lid, "fichier": ""})
    propres = set(tests_demande or [])
    agent, vous = [], []
    for tid, t in avant["tests"].items():
        n = apres["tests"].get(tid)
        if tid in propres or not t["h"]:
            continue
        if not n:
            modifie.append({"type": "test existant supprimé", "nom": t["nom"], "fichier": t["fichier"]})
            continue
        if n["h"] == t["h"]:
            continue
        x = {"id": tid, "nom": t["nom"], "suite": t["fichier"]}
        raison = sensible(n)
        (vous if raison else agent).append({**x, **({"raison": raison} if raison else {})})
    return {"photo": True, "existant_modifie": modifie, "a_rejouer_par_agent": agent, "a_rejouer_par_vous": vous}


def tests_sensibles(ids: list[str]) -> list[dict]:
    """Tests sensibles parmi une sélection (« fichier::nom », ou un fichier seul = toute la suite)."""
    from atelier.execution.depot_robot import lire_depot

    inv = lire_depot()
    out = []
    for tid, t in inv["tests"].items():
        if any(tid == x or ("::" not in x and t.get("fichier") == x.replace("\\", "/")) for x in ids):
            r = sensible(t)
            if r:
                out.append({"id": tid, "nom": t.get("nom", ""), "raison": r})
    return out


def refuser_si_sensible(ids: list[str]) -> None:
    """Run réel demandé par un agent qui traite une demande de l'atelier : un test sensible ne tourne que si une demande
    EN COURS le cite (l'automaticien l'a choisi). Sinon refus : l'agent ne tape pas un code faux ni ne crée une donnée pour « revérifier » un autre test."""
    sens = tests_sensibles(ids)
    if not sens:
        return
    from atelier.execution.depot_robot import lire_depot
    from atelier.integrations import boite_cursor

    en_cours = [d for d in boite_cursor._lire() if d.get("statut") == "prise"]
    if not en_cours:  # aucune demande de l'atelier en cours : l'automaticien pilote l'agent lui-même dans le chat
        return
    textes = " ".join(str(d.get("texte") or "") for d in en_cours)
    inv = lire_depot()
    refuses = []
    for s in sens:
        t = inv["tests"].get(s["id"]) or {}
        cles = [str(x) for x in (t.get("tags") or []) + (t.get("cles_xray") or []) if len(str(x)) > 3]
        cite = any(re.search(r"(?<![\w-])" + re.escape(c) + r"(?![\w-])", textes) for c in cles) or (s["nom"] and s["nom"] in textes)
        if not cite:
            refuses.append(s)
    if refuses:
        raise PermissionError(
            "Test(s) sensible(s) non demandé(s) : " + " ; ".join(f"« {s['nom']} » ({s['raison']})" for s in refuses[:5])
            + ". L'agent ne les rejoue pas : liste-les dans ton compte rendu, l'automaticien les rejoue lui-même. "
              "Lance seulement le test de la demande (identifiant « fichier::nom du test »).")
