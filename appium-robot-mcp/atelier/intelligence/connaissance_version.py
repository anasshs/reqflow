"""Connaissance versionnée par version de l'application.

Une version figée garde l'état du profil (écrans, règles, vérifications) telle qu'elle était à cette version. Une release
(sa version et sa Release Note) propose les règles à revérifier : celles dont le texte recoupe une de ses évolutions.
Une proposition n'est jamais une décision : seul le QA revoit une règle. Une règle à revérifier porte la version et la
release qui la concernent, jusqu'à ce qu'elle soit levée (un run réel l'a reprouvée, ou le QA la lève).

Stockage : base de l'atelier (collection connaissance_versions, une fiche par application), avec contrôle de version."""
from __future__ import annotations

import re
from datetime import datetime

SEUIL = 0.34  # recouvrement des mots (Jaccard) entre une évolution et une règle, pour proposer la revérification


COLLECTION = "connaissance_versions"  # base de l'atelier (SQLite), une fiche par application


def _cle(app: str | None = None) -> str:
    from atelier.discovery import carte

    return re.sub(r"[^a-z0-9_-]+", "-", (app or carte.app_courante() or "application").lower()).strip("-") or "application"


def _lire(app: str | None = None) -> tuple[dict, int | None]:
    """(versions et revues de l'application, numéro de version lu) ; le numéro sert à refuser une écriture concurrente."""
    from atelier.domain import magasin

    doc = magasin.lire(COLLECTION, _cle(app))
    if not doc:
        return {"versions": [], "revues": {}}, None
    return {"versions": list(doc.get("versions") or []), "revues": dict(doc.get("revues") or {})}, doc.get("_version")


def _ecrire(d: dict, app: str | None = None, version: int | None = None) -> None:
    from atelier.domain import magasin

    magasin.ecrire(COLLECTION, _cle(app), {"versions": d["versions"], "revues": d["revues"]}, version=version, par="atelier")


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _resume(v: dict) -> dict:
    return {k: v[k] for k in ("version", "figee", "regles", "verifications")}


def figer(version: str, app: str | None = None) -> dict:
    """Fige la connaissance actuelle comme celle de la version donnée (la refiger remplace l'instantané)."""
    from atelier.discovery import profil

    version = str(version or "").strip()[:40]
    if not version:
        raise ValueError("Version obligatoire (celle de l'application, ex. 2.4.0).")
    p = {k: v for k, v in profil.lire(app).items() if k != "maj"}
    d, ver = _lire(app)
    inst = {"version": version, "figee": _maintenant(), "regles": len(p["regles"]),
            "verifications": sum(len(v) for v in p["verifications"].values()), "profil": p}
    d["versions"] = [v for v in d["versions"] if v["version"] != version] + [inst]
    _ecrire(d, app, ver)
    return _resume(inst)


def versions(app: str | None = None) -> dict:
    d, _ = _lire(app)
    return {"versions": sorted((_resume(v) for v in d["versions"]), key=lambda v: v["figee"], reverse=True),
            "a_revoir": [{"regle": k, **v} for k, v in sorted(d["revues"].items())]}


def proposer(rid: str, app: str | None = None) -> dict:
    """Règles à revérifier pour une release : celles dont le texte recoupe une évolution de sa Release Note."""
    from atelier.discovery import profil
    from atelier.intelligence import releases

    r = releases.obtenir(rid)
    regles = profil.lire(app)["regles"]
    evolutions = [e for e in r.get("evolutions") or [] if (e.get("texte") or "").strip()]
    propositions = []
    for e in evolutions:
        me = releases._mots(e["texte"])
        if not me:
            continue
        for rg in regles:
            mr = releases._mots(rg.get("texte") or "")
            if not mr:
                continue
            score = len(me & mr) / len(me | mr)
            if score >= SEUIL:
                propositions.append({"regle": rg["id"], "texte": rg.get("texte", ""), "evolution": e["id"],
                                     "evolution_texte": e["texte"], "score": round(score, 2)})
    propositions.sort(key=lambda x: -x["score"])
    return {"release": rid, "version": r.get("version", ""), "evolutions": len(evolutions), "propositions": propositions[:60]}


def revoir(regles: list[str], version: str, release: str, raison: str = "", app: str | None = None) -> dict:
    """Marque des règles à revérifier pour une version (décision du QA, confirmée)."""
    from atelier.discovery import profil

    connues = {r["id"] for r in profil.lire(app)["regles"]}
    inconnues = [x for x in regles if x not in connues]
    if inconnues:
        raise KeyError(f"Règle inconnue dans le profil : {', '.join(inconnues)}")
    d, ver = _lire(app)
    for x in regles:
        d["revues"][x] = {"version": version, "release": release, "raison": str(raison or "")[:200], "depuis": _maintenant()}
    _ecrire(d, app, ver)
    return versions(app)


def lever(regle: str, app: str | None = None) -> dict:
    """Lève la revérification d'une règle (reprouvée par un run réel, ou décision du QA)."""
    d, ver = _lire(app)
    d["revues"].pop(regle, None)
    _ecrire(d, app, ver)
    return versions(app)
