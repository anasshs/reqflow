"""Liens proposés entre un scénario BDD et les vérifications de la connaissance qu'il couvre.

Une vérification devient « prouvée » quand un scénario qui lui est lié — lien CONFIRMÉ par le QA — est fiabilisé. Pour que
le QA n'ait qu'à confirmer, l'atelier propose les liens dès qu'un scénario existe, sur ce que le scénario fait vraiment :
  - il vérifie un message que la vérification cite (« Passwords did not match. ») ;
  - il utilise une donnée déclenchante que la vérification cite (WRONG_CONFIRM, EXISTING_USERNAME) : une donnée que la
    plupart des scénarios n'utilisent pas.
Une proposition n'est jamais une preuve ; un lien écarté par le QA n'est pas reproposé."""
from __future__ import annotations

import re

_MESSAGE = re.compile(r"«\s*([^»]{12,220}?)\s*»")


def _norme(t: str) -> str:
    return " ".join(str(t or "").casefold().split()).rstrip(". ")


def _messages(*textes: str) -> set[str]:
    return {_norme(m) for t in textes for m in _MESSAGE.findall(str(t or "")) if " " in m.strip()}


def _scenarios() -> dict:
    """{clé: {"textes": texte normalisé de toutes les étapes, "messages": messages cités ou attendus, "variables": données utilisées}}."""
    from atelier.generation import bdd

    attendus: dict = {}
    try:  # valeur d'une donnée ATTENDU_… (message relevé pendant une session) : le scénario la vérifie sans la citer
        from atelier.discovery import donnees

        for v in donnees.variables():
            if v["cle"].startswith("ATTENDU_") and v["sensibilite"] != "secrète":
                vals = [v["valeurs"].get("defaut")] + list((v["valeurs"].get("profils") or {}).values())
                attendus[v["cle"]] = {_norme(x) for x in vals if x}
    except Exception:  # noqa: BLE001 — référentiel illisible : seuls les messages cités comptent
        pass
    out = {}
    for b in bdd.lister():
        m = bdd.charger(b["cle"]) or {}
        etapes = [e for s in m.get("scenarios") or [] for e in s.get("etapes") or []]
        if not etapes:
            continue
        textes = [str(e.get("texte") or "") for e in etapes]
        variables = {str(e.get("variable") or "").upper() for e in etapes if e.get("variable")}
        messages = _messages(*textes)
        for var in variables:
            messages |= attendus.get(var, set())
        out[b["cle"]] = {"messages": messages, "variables": variables}
    return out


def candidats(cles: list[str] | None = None) -> list[dict]:
    """Liens à proposer : [{regle, verification, scenario, raison}] pour les scénarios donnés (tous par défaut)."""
    from atelier.discovery import profil

    sc = _scenarios()
    if not sc:
        return []
    # donnée déclenchante : utilisée par moins de 6 scénarios sur 10 (les données du cas nominal sont partout)
    n = len(sc)
    usage: dict = {}
    for s in sc.values():
        for v in s["variables"]:
            usage[v] = usage.get(v, 0) + 1
    declenchantes = {v for v, k in usage.items() if n >= 3 and k / n < 0.6}
    out = []
    for regle, vs in profil.lire()["verifications"].items():
        for v in vs:
            cites = _messages(v.get("texte"), v.get("preuve"))
            donnees = {str(d).upper() for d in v.get("donnees") or []} & declenchantes
            for cle, s in sc.items():
                if cles is not None and cle not in cles:
                    continue
                commun = cites & s["messages"]
                if commun:
                    raison = f"vérifie le message « {sorted(commun)[0][:80]} »"
                elif donnees & s["variables"]:
                    raison = f"utilise la donnée {sorted(donnees & s['variables'])[0]}"
                else:
                    continue
                out.append({"regle": regle, "verification": v["id"], "scenario": cle, "raison": raison})
    return out


def proposer(cles: list[str] | None = None) -> dict:
    """Écrit les liens proposés (à confirmer par le QA). Rend {proposes, deja, ecartes} ; ne confirme jamais rien."""
    from atelier.discovery import profil

    return profil.proposer_liens(candidats(cles))
