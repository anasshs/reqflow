"""Décisions retenues : une réponse de l'automaticien à une question de l'agent, gardée pour les demandes suivantes.

Sans elles, une réponse ne vaut que pour sa demande (et ses reprises) : au parcours suivant, l'agent repose la même
question (« l'écran OTP est-il le même ? », « faut-il comparer la date à une valeur fixe ? »). Retenir une réponse en fait
une décision, jointe à chaque nouvelle demande déposée à l'agent (boite_cursor.deposer), avec sa portée :
  - « application » : vaut pour l'application courante du projet (ex. l'écran OTP de SimpleQA est commun aux achats) ;
    rangée dans le projet (connaissance/decisions_retenues.json), donc partagée par ceux qui ouvrent ce projet ;
  - « tous » : vaut pour toutes les applications et tous les projets du poste (ex. jamais de numéro de compte dans un
    jeu de données) ; rangée dans le dossier de l'atelier (~/.atelier).
Le texte de la décision est celui de l'automaticien (proposé à partir de la question et de la réponse, modifiable).
Rattrapage : a_retenir() liste les réponses déjà données et pas encore retenues. Aucun secret n'est retenu.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime

from atelier.domain import projet

PORTEES = {"application": "Cette application", "tous": "Tous les projets"}
MAX_CONSIGNE = 40          # décisions jointes à une demande (les plus récentes d'abord)
_verrou = threading.RLock()


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _f_projet():
    return projet.PROJECT_DIR / "connaissance" / "decisions_retenues.json"


def _f_poste():
    from atelier.domain import magasin

    return magasin.dossier_poste() / "decisions_retenues.json"


def _lire(f) -> list[dict]:
    try:
        return json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        return []


def _ecrire(f, l: list[dict]):
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(l, ensure_ascii=False, indent=1), "utf-8")


def _app() -> str:
    try:
        from atelier.discovery import carte

        return carte.app_courante() or ""
    except Exception:  # noqa: BLE001 — aucune application active
        return ""


def texte_propose(q: dict) -> str:
    """Décision proposée à partir de la question et de la réponse : « question → réponse », à reformuler au besoin."""
    rep = " ".join(x for x in (q.get("choix"), q.get("reponse")) if x and x != "D'accord avec ta proposition.")
    if not rep and q.get("proposition"):
        rep = "oui : " + str(q["proposition"])
    return f"{str(q.get('question') or '').strip()} → {rep.strip() or 'oui'}"[:800]


def retenir(qid: str, portee: str, texte: str = "", par: str = "") -> dict:
    """Retient la réponse à une question (déjà répondue) comme décision, pour l'application ou pour tous les projets."""
    from atelier.integrations import questions_agent

    if portee not in PORTEES:
        raise ValueError(f"Portée : {', '.join(PORTEES)}.")
    q = questions_agent._lire(qid)
    if q.get("statut") != "répondue":
        raise ValueError("Seule une question répondue se retient : réponds d'abord.")
    texte = " ".join(str(texte or texte_propose(q)).split())[:800]
    if not texte:
        raise ValueError("Décision vide.")
    if questions_agent._SECRET.search(texte):
        raise PermissionError("Pas de secret dans une décision retenue : la référence d'environnement suffit ({{env:…}}).")
    d = {"id": "DR-" + uuid.uuid4().hex[:8], "texte": texte, "portee": portee, "app": _app() if portee == "application" else "",
         "question": qid, "demande": q.get("demande", ""), "date": _maintenant(), "par": par or "automaticien"}
    f = _f_projet() if portee == "application" else _f_poste()
    with _verrou:
        l = [x for x in _lire(f) if x.get("question") != qid]  # retenir de nouveau : la dernière formulation remplace
        _ecrire(f, [*l, d])
    return d


def ajouter(texte: str, portee: str, par: str = "") -> dict:
    """Décision écrite directement (sans question d'origine) : même portée, même usage."""
    if portee not in PORTEES:
        raise ValueError(f"Portée : {', '.join(PORTEES)}.")
    from atelier.integrations import questions_agent

    texte = " ".join(str(texte or "").split())[:800]
    if not texte:
        raise ValueError("Décision vide.")
    if questions_agent._SECRET.search(texte):
        raise PermissionError("Pas de secret dans une décision retenue : la référence d'environnement suffit ({{env:…}}).")
    d = {"id": "DR-" + uuid.uuid4().hex[:8], "texte": texte, "portee": portee, "app": _app() if portee == "application" else "",
         "question": "", "demande": "", "date": _maintenant(), "par": par or "automaticien"}
    f = _f_projet() if portee == "application" else _f_poste()
    with _verrou:
        _ecrire(f, [*_lire(f), d])
    return d


def lister() -> dict:
    """Décisions en vigueur pour l'application courante : les siennes, puis celles de tous les projets."""
    app = _app()
    return {"application": [x for x in _lire(_f_projet()) if not x.get("app") or x["app"] == app],
            "tous": _lire(_f_poste()), "app": app}


def retirer(did: str) -> dict:
    with _verrou:
        for f in (_f_projet(), _f_poste()):
            l = _lire(f)
            if any(x["id"] == did for x in l):
                _ecrire(f, [x for x in l if x["id"] != did])
                return {"id": did, "retiree": True}
    raise KeyError(f"Décision inconnue : {did}")


def _f_ecartees():
    return projet.PROJECT_DIR / "connaissance" / "reponses_non_retenues.json"


def ecarter(qid: str) -> dict:
    """Retire une réponse du rattrapage sans la retenir (réponse propre à sa demande, ou dépassée) : elle n'est plus
    proposée. Rien n'est supprimé : la question et sa réponse restent dans l'historique de leur demande."""
    from atelier.integrations import questions_agent

    q = questions_agent._lire(qid)  # question inconnue : KeyError
    with _verrou:
        l = _lire(_f_ecartees())
        if q["id"] not in l:
            _ecrire(_f_ecartees(), [*l, q["id"]])
    return {"ecartee": q["id"]}


def a_retenir(limite: int = 50) -> list[dict]:
    """Rattrapage : réponses déjà données (toutes demandes confondues) qui ne sont pas encore des décisions retenues,
    les plus récentes d'abord, avec la décision proposée."""
    from atelier.integrations import questions_agent

    deja = {x.get("question") for x in _lire(_f_projet()) + _lire(_f_poste())} | set(_lire(_f_ecartees()))
    qs = [q for q in questions_agent.lister("", False, limite=500) if q.get("statut") == "répondue" and q["id"] not in deja]
    qs.sort(key=lambda q: q.get("repondu") or q.get("cree") or "", reverse=True)
    return [{"id": q["id"], "demande": q.get("demande", ""), "titre_demande": q.get("titre_demande", ""), "question": q.get("question", ""),
             "reponse": " ".join(x for x in (q.get("choix"), q.get("reponse")) if x), "repondu": q.get("repondu", ""),
             "propose": texte_propose(q)} for q in qs[:limite]]


def consigne() -> str:
    """Bloc joint à chaque demande déposée à l'agent : les décisions en vigueur, à appliquer sans reposer la question."""
    try:
        d = lister()
    except Exception:  # noqa: BLE001 — décisions illisibles : la demande part sans elles
        return ""
    lignes = [f"- [{d['app'] or 'application'}] {x['texte']}" for x in reversed(d["application"])]
    lignes += [f"- [tous les projets] {x['texte']}" for x in reversed(d["tous"])]
    if not lignes:
        return ""
    return ("\n\nDÉCISIONS DÉJÀ PRISES PAR L'AUTOMATICIEN (retenues de ses réponses précédentes) : applique-les et ne repose "
            "pas ces questions ; une décision qui ne convient manifestement plus se signale dans ta question, elle ne "
            "s'ignore pas.\n" + "\n".join(lignes[:MAX_CONSIGNE]))
