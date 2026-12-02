"""Questions de l'agent pendant une demande : quand il lui manque une information (jeu de données, règle métier, choix entre
deux options, validation d'une hypothèse), l'agent la DEMANDE au lieu de s'arrêter ; l'automaticien répond dans QAFlow
(écran « Travail de l'agent en direct ») et le travail continue, sans relancer la demande.

L'agent (processus MCP) et QAFlow (processus de l'atelier) se parlent par un fichier par question
(studio/questions_agent/Q-….json) : aucune écriture concurrente sur un même fichier. Une réponse ne contient jamais de
secret : un mot de passe ou un code se donne par référence d'environnement ({{env:NOM}})."""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone

from atelier.domain import projet

NATURES = {"jdd": "Jeu de données", "metier": "Question métier", "choix": "Choix", "validation": "Validation", "autre": "Autre"}
ATTENTE_MAX_S = 55          # un appel d'outil MCP ne bloque pas plus longtemps : l'agent rappelle atelier_reponse
EXPIRATION_S = 1800         # sans réponse en 30 minutes : la question expire, l'agent termine en la laissant dans son bilan
_ID = re.compile(r"^Q-[0-9a-f]{10}$")
_SECRET = re.compile(r"(?i)(mot[ _-]?de[ _-]?passe|password|passwd|pin|cvv|otp|secret|token)\s*[:=]\s*\S+")


def _d():
    return projet.PROJECT_DIR / "studio" / "questions_agent"


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _f(qid: str):
    if not _ID.match(str(qid or "")):
        raise KeyError(f"Question inconnue : {qid}")
    return _d() / f"{qid}.json"


def _lire(qid: str) -> dict:
    f = _f(qid)
    if not f.exists():
        raise KeyError(f"Question inconnue : {qid}")
    import time

    for essai in range(6):
        try:
            return json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            if essai == 5:
                raise
            time.sleep(0.05)


def _ecrire(q: dict):
    f = _f(q["id"])
    f.parent.mkdir(parents=True, exist_ok=True)
    import time

    tmp = f.with_name(f"{f.stem}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(q, ensure_ascii=False, indent=1), "utf-8")
    for essai in range(6):  # jamais un fichier à moitié écrit ; sous Windows, l'autre processus peut le lire à cet instant
        try:
            os.replace(tmp, f)
            return
        except PermissionError:
            if essai == 5:
                raise
            time.sleep(0.05)


def _expiree(q: dict) -> bool:
    try:
        t = datetime.fromisoformat(q["cree"]).timestamp()
    except (KeyError, ValueError):
        return False
    return q["statut"] == "ouverte" and time.time() - t > EXPIRATION_S


PAUSE_S = 300               # agent lancé par l'atelier : au-delà, il s'arrête et la réponse le relancera (reprendre)


def _demande(did: str) -> dict:
    from atelier.integrations import boite_cursor

    return next((x for x in boite_cursor._lire() if x["id"] == did), {}) if did else {}


def a_suspendre(q: dict) -> bool:
    """La question attend depuis plus de PAUSE_S et la demande a été lancée par l'atelier (ligne de commande) : l'agent
    peut s'arrêter sans perdre la demande, la réponse la relancera. Un agent qui écoute la boîte (chat) continue d'attendre."""
    try:
        age = time.time() - datetime.fromisoformat(q["cree"]).timestamp()
    except (KeyError, ValueError):
        return False
    return q.get("statut") == "ouverte" and age > PAUSE_S and _demande(q.get("demande", "")).get("mode") == "cli"


def _vue(q: dict) -> dict:
    if _expiree(q) and not _demande(q.get("demande", "")).get("suspendue"):  # demande suspendue : la question attend sa réponse
        q = {**q, "statut": "expirée"}
    return q


def _demande_en_cours() -> dict:
    """La demande que l'agent traite : la plus récente « prise »."""
    from atelier.integrations import boite_cursor

    prises = [d for d in boite_cursor._lire() if d.get("statut") == "prise"]
    return prises[-1] if prises else {}


COURTE = 180  # au-delà, la question se lit mal pour trancher : la première phrase reste, le reste va au contexte


def _question_courte(q: str) -> tuple[str, str]:
    """(question, surplus) : une question trop longue garde sa première phrase (jusqu'au premier « ? », sinon « . ») ;
    le reste devient du contexte. Une question courte reste entière."""
    if len(q) <= COURTE:
        return q, ""
    m = re.search(r"^(.{20,}?[?])\s", q + " ") or re.search(r"^(.{20,}?[.;])\s", q + " ")
    if not m or len(m.group(1)) > 400:
        return q, ""
    return m.group(1).strip(), q[m.end():].strip()


def poser(question: str, nature: str = "metier", options: list[str] | None = None, contexte: str = "",
          proposition: str = "", demande: str = "") -> dict:
    """L'agent pose une question à l'automaticien. options : réponses proposées (nature « choix ») ; proposition : ce que
    l'agent ferait par défaut (affiché, jamais appliqué sans réponse)."""
    question = " ".join(str(question or "").split())[:800]
    if not question:
        raise ValueError("Question vide : une phrase en français est attendue.")
    question, surplus = _question_courte(question)
    if surplus:  # le reste d'une question trop longue passe dans le contexte : rien n'est perdu, tout reste lisible
        contexte = (surplus + ("\n\n" + str(contexte).strip() if str(contexte or "").strip() else ""))
    nature = nature if nature in NATURES else "autre"
    d = {}
    if demande:
        from atelier.integrations import boite_cursor

        d = next((x for x in boite_cursor._lire() if x["id"] == demande), {}) or {}
    d = d or _demande_en_cours()
    q = {"id": "Q-" + uuid.uuid4().hex[:10], "demande": d.get("id", demande or ""), "titre_demande": d.get("titre", ""),
         "question": question, "nature": nature,
         "options": [" ".join(str(o).split())[:200] for o in (options or []) if str(o).strip()][:8],
         "contexte": str(contexte or "").strip()[:2000], "proposition": " ".join(str(proposition or "").split())[:600],
         "cree": _maintenant(), "statut": "ouverte"}
    if q["nature"] == "choix" and len(q["options"]) < 2:
        q["nature"] = "metier"  # un choix sans au moins deux options : une question ouverte
    _ecrire(q)
    try:
        from atelier.domain import evenements

        evenements.publier({"type": "question_agent", "id": q["id"], "demande": q["demande"], "question": question[:200]})
    except Exception:  # noqa: BLE001 — l'interface relit les questions : l'événement n'est qu'un raccourci
        pass
    return q


def attendre(qid: str, attente_s: float = ATTENTE_MAX_S, pause: float = 1.0) -> dict:
    """Attend la réponse (au plus ATTENTE_MAX_S secondes par appel). Rend la question avec sa réponse, ou statut
    « ouverte » (rappeler) / « expirée » / « annulée » (ne plus attendre)."""
    fin = time.time() + max(0.0, min(float(attente_s or 0), ATTENTE_MAX_S))
    while True:
        q = _vue(_lire(qid))
        if q["statut"] != "ouverte" or time.time() >= fin:
            return q
        time.sleep(pause)


def repondre(qid: str, reponse: str = "", choix: str = "", par: str = "") -> dict:
    """L'automaticien répond (texte libre, et/ou une des options proposées). Un secret écrit en clair est refusé."""
    q = _vue(_lire(qid))
    if q["statut"] != "ouverte":
        raise ValueError(f"Question {q['statut']} : elle n'attend plus de réponse.")
    reponse = str(reponse or "").strip()[:3000]
    choix = str(choix or "").strip()
    if choix and q["options"] and choix not in q["options"]:
        raise ValueError("Choix inconnu : prendre une des options proposées, ou répondre en texte.")
    if not reponse and not choix:
        raise ValueError("Réponse vide.")
    if _SECRET.search(reponse):
        raise PermissionError("Pas de secret dans une réponse : donner la référence d'environnement, ex. {{env:MOT_DE_PASSE_VALIDE}}.")
    q.update(statut="répondue", reponse=reponse, choix=choix, repondu=_maintenant(), par=par or "automaticien")
    _ecrire(q)
    try:  # l'agent s'était arrêté en attendant cette réponse : la demande repart d'elle-même
        from atelier.integrations import boite_cursor

        q["demande_relancee"] = boite_cursor.reprendre(q.get("demande", ""))
    except Exception:  # noqa: BLE001 — la réponse est enregistrée ; la reprise se fait aussi depuis le suivi
        q["demande_relancee"] = False
    return q


def annuler(qid: str, motif: str = "") -> dict:
    """L'automaticien ne répond pas (« fais sans » / « arrête-toi là ») : l'agent ne l'attend plus."""
    q = _vue(_lire(qid))
    if q["statut"] != "ouverte":
        raise ValueError(f"Question {q['statut']}.")
    q.update(statut="annulée", reponse=str(motif or "").strip()[:600], repondu=_maintenant())
    _ecrire(q)
    return q


def lister(demande: str = "", ouvertes: bool = False, limite: int = 50) -> list[dict]:
    d = _d()
    if not d.exists():
        return []
    out = []
    for f in sorted(d.glob("Q-*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            q = _vue(json.loads(f.read_text("utf-8")))
        except (OSError, ValueError):
            continue
        if (demande and q.get("demande") != demande) or (ouvertes and q["statut"] != "ouverte"):
            continue
        out.append(q)
        if len(out) >= limite:
            break
    return out


def ouvertes(demande: str) -> bool:
    return bool(lister(demande, ouvertes=True, limite=1))


CONSIGNE = (" — Identifiant de cette demande : {did}. S'il te manque une information pour avancer (jeu de données, règle "
            "métier, choix entre deux options, validation d'une hypothèse, module où ranger le test…), NE T'ARRÊTE PAS : "
            "pose la question avec atelier_question(question, nature, options, contexte, proposition, demande=\"{did}\"), "
            "puis attends la réponse (atelier_reponse(id) tant qu'elle est « ouverte ») et continue avec elle ; si la "
            "consigne d'atelier_reponse te dit de t'arrêter, arrête-toi sans clôturer : la réponse te relancera. Une question à la "
            "fois : « question » = UNE phrase courte (20 mots au plus), fermée, en termes métier, sans chemin de fichier ni "
            "paramètre technique ; « proposition » = ce que tu feras si on te dit oui, en une phrase ; « contexte » = les "
            "détails techniques (fichiers, keywords, erreurs), lus seulement si besoin. Termine en échec seulement si la "
            "réponse est « annulée » ou « expirée ».")
