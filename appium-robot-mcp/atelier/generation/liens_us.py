"""Rapprochement entre un scénario BDD issu du modèle (MBT) et les User Stories du parcours.

Un parcours couvre des US (liées directement, ou filles d'un epic lié). Un scénario du parcours n'en couvre que certaines :
celle dont il vérifie un message cité dans les critères (« Passwords did not match. »), ou celle dont il porte le sujet
(« confirmation différente du mot de passe »). Le lien est calculé, jamais déclaré couvert d'office : un scénario qui ne
ressemble à aucune US du parcours n'en porte aucune."""
from __future__ import annotations

import re

_MESSAGE = re.compile(r"«\s*([^»]{6,220}?)\s*»")
_SEUIL = 0.5  # part des mots du résumé de l'US retrouvés dans le scénario


def _norme(t: str) -> str:
    return " ".join(str(t or "").casefold().split()).rstrip(". ")


def _mots(t: str) -> set[str]:
    from atelier.intelligence import us_connaissance

    return us_connaissance._mots(t)


def us_couvertes(titre: str, textes: list[str], us: list[dict]) -> list[dict]:
    """US que le scénario couvre : [{cle, raison}]. us : [{cle, resume, criteres_jira, description}]."""
    corps = " ".join([titre or "", *[str(t or "") for t in textes]])
    messages = {_norme(m) for m in _MESSAGE.findall(corps)}
    mots = _mots(corps)
    # sujet propre à chaque US : les mots de son résumé que les autres US du parcours ne portent pas (« inscription »,
    # « mot de passe » sont partout : ils ne désignent aucune US)
    sujets = {u["cle"]: _mots(u.get("resume") or "") for u in us}
    partages = {w for w in set().union(*sujets.values() or [set()]) if sum(w in x for x in sujets.values()) >= 2}
    out = []
    for u in us:
        cites = {_norme(m) for m in _MESSAGE.findall(f"{u.get('criteres_jira') or ''}\n{u.get('description') or ''}")}
        commun = cites & messages
        if commun:
            out.append({"cle": u["cle"], "raison": f"vérifie le message « {sorted(commun)[0][:80]} » de ses critères"})
            continue
        sujet = sujets[u["cle"]] - partages
        if len(sujet & mots) >= 2 and len(sujet & mots) / len(sujet) >= _SEUIL:
            out.append({"cle": u["cle"], "raison": "même sujet que l'US"})
    return out


def us_du_scenario(m: dict, parcours: str) -> list[str]:
    """Clés des US du parcours que couvre ce scénario BDD (modèle de bdd.py). Parcours sans US connue : []."""
    try:
        from atelier.intelligence import mbt, testabilite_us

        connues = testabilite_us._us()
        us = [connues[c] for c in mbt.us_du_parcours(parcours) if c in connues]
    except Exception:  # noqa: BLE001 — sans US lisibles, le scénario n'en porte aucune
        return []
    etapes = [e for s in m.get("scenarios") or [] for e in s.get("etapes") or []]
    textes = [str(e.get("texte") or "") for e in etapes]
    try:  # message attendu porté par une donnée (ATTENDU_…) : le scénario le vérifie sans le citer
        from atelier.discovery import donnees

        utilisees = {str(e.get("variable") or "").upper() for e in etapes} | {w for t in textes for w in re.findall(r"\bATTENDU_\w+", t)}
        for v in donnees.variables():
            if v["cle"] in utilisees and v["cle"].startswith("ATTENDU_") and v["sensibilite"] != "secrète":
                textes += [f"« {x} »" for x in [v["valeurs"].get("defaut"), *(v["valeurs"].get("profils") or {}).values()] if x]
    except Exception:  # noqa: BLE001 — référentiel illisible : seuls les messages cités comptent
        pass
    textes += [l for s in m.get("scenarios") or [] for l in s.get("exemples") or []]
    return [x["cle"] for x in us_couvertes(m.get("titre") or "", textes, us)]


def scenarios_de_l_us(cle: str) -> list[dict]:
    """Scénarios BDD qui couvrent l'US (lien porté par le scénario) : [{cle, titre, statut}]."""
    from atelier.generation import bdd

    out = []
    for b in bdd.lister():
        m = bdd.charger(b["cle"]) or {}
        liees = set(m.get("us") or []) | set((m.get("mbt") or {}).get("related_user_story_ids") or [])
        if not liees and m.get("parcours"):  # scénario écrit avant ce rapprochement : le lien est calculé à la lecture
            liees = set(us_du_scenario(m, m["parcours"]))
        if cle in liees or f"user_story:{cle}" in liees:
            out.append({"cle": b["cle"], "titre": m.get("titre") or b.get("titre") or "", "statut": m.get("statut") or ""})
    return out
