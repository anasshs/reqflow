"""Rattachement d'une User Story au module de l'application, et connaissance du module jointe à l'US.

Quand l'agent conçoit les tests d'une US, il reçoit aussi ce que l'atelier sait du sujet : écrans du module, règles et
vérifications, ce qui reste à vérifier. Le module se trouve sans saisie, dans cet ordre :
  1. confirmé par la QA sur cette US ;
  2. appris par l'epic : une autre US du même epic a son module confirmé (une confirmation vaut pour tout l'epic) ;
  3. deviné : composants / étiquettes Jira égaux à un module, puis mots communs entre l'US (et son epic) et le module
     (nom, écrans, règles).
Un module deviné est une proposition : l'agent s'en sert, la QA le confirme ou le corrige d'un clic."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

SEUIL = 2.0  # score minimal d'un module deviné par les mots
_VIDES = {"les", "des", "une", "pour", "dans", "avec", "par", "sur", "que", "qui", "est", "sont", "pas", "plus", "the", "and",
          "for", "with", "user", "story", "utilisateur", "client", "afin", "veux", "souhaite", "etre", "peut", "doit", "son", "ses",
          "cette", "tout", "tous", "elle", "leur", "aux", "ecran", "page"}


def _mots(t: str) -> set[str]:
    t = unicodedata.normalize("NFD", str(t or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {(m[:-1] if len(m) > 4 and m.endswith("s") else m) for m in re.split(r"[^a-z0-9]+", t) if len(m) >= 3 and m not in _VIDES}


def _norm(t: str) -> str:
    return " ".join(sorted(_mots(t)))


def _modules(p: dict) -> dict:
    """{module: {"nom": mots du nom, "autres": mots de ses écrans et règles}} depuis le profil."""
    out: dict = {}
    for e in p["ecrans"]:
        m = e.get("module")
        if m:
            x = out.setdefault(m, {"nom": _mots(m), "autres": set()})
            x["autres"] |= _mots(" ".join(str(e.get(k) or "") for k in ("nom", "titre", "repere")))
    for r in p["regles"]:
        m = r.get("module")
        if m:
            x = out.setdefault(m, {"nom": _mots(m), "autres": set()})
            x["autres"] |= _mots(r.get("texte") or "")
    return out


def _texte(u: dict) -> str:
    ep = u.get("epic") or {}
    return " ".join([u.get("resume") or "", u.get("description") or "", u.get("criteres_jira") or "", ep.get("resume") or "",
                     " ".join(u.get("composants") or []), " ".join(u.get("etiquettes") or [])])


def candidats(u: dict, p: dict | None = None) -> list[dict]:
    """Modules possibles pour l'US, du plus probable au moins probable : [{module, score, raison}]."""
    from atelier.discovery import profil

    p = p or profil.lire()
    tags = {_norm(x) for x in (u.get("composants") or []) + (u.get("etiquettes") or [])}
    mu = _mots(_texte(u))
    out = []
    for m, x in _modules(p).items():
        if _norm(m) and _norm(m) in tags:
            out.append({"module": m, "score": 10.0, "raison": "composant ou étiquette Jira"})
            continue
        n, a = len(mu & x["nom"]), len(mu & (x["autres"] - x["nom"]))
        score = 3 * n + min(a, 6) * 0.5
        if score >= SEUIL:
            communs = sorted(mu & (x["nom"] | x["autres"]))[:6]
            out.append({"module": m, "score": round(score, 1), "raison": "mots communs : " + ", ".join(communs)})
    return sorted(out, key=lambda c: -c["score"])


def rattachement(u: dict, toutes: dict | None = None, p: dict | None = None) -> dict:
    """Module retenu pour l'US : {module, source (confirmé / epic / deviné / aucun), raison, candidats}."""
    c = u.get("module") or {}
    cand = candidats(u, p)
    if c.get("source") == "confirmé":
        return {"module": c.get("nom", ""), "source": "confirmé", "raison": f"confirmé par {c.get('par') or 'la QA'}", "candidats": cand}
    ep = (u.get("epic") or {}).get("cle")
    if ep and toutes:
        autre = next((x for x in toutes.values() if x is not u and (x.get("epic") or {}).get("cle") == ep
                      and (x.get("module") or {}).get("source") == "confirmé" and (x.get("module") or {}).get("nom")), None)
        if autre:
            return {"module": autre["module"]["nom"], "source": "epic", "raison": f"même epic {ep} que {autre['cle']}, confirmée",
                    "candidats": cand}
    if cand:
        return {"module": cand[0]["module"], "source": "deviné", "raison": cand[0]["raison"], "candidats": cand}
    return {"module": "", "source": "aucun", "raison": "aucun module ne ressort de l'US ni de son epic", "candidats": cand}


def connaissance(module: str, p: dict | None = None) -> dict:
    """Ce que l'atelier sait du module, pour l'agent : écrans, règles (et règles générales), vérifications. Provenance
    déclarée : à confirmer, jamais une vérité à écrire telle quelle dans un test."""
    from atelier.discovery import profil

    if not module:
        return {}
    p = p or profil.lire()
    ecrans = [e for e in p["ecrans"] if e.get("module") == module]
    noms = {_norm(e["nom"]) for e in ecrans}
    regles = [r for r in p["regles"] if r.get("module") == module or (r.get("ecran") and _norm(r["ecran"]) in noms)]
    generales = [r for r in p["regles"] if not r.get("module") and not r.get("ecran")]
    verifs = []
    for r in regles:
        for v in p["verifications"].get(r["id"], []):
            verifs.append({"regle": r["id"], "texte": v.get("texte", ""), "statut": v.get("statut", ""),
                           **({"ecart": v["ecart"]} if v.get("ecart") else {})})
    return {"provenance": "déclarée (profil de l'application) : à confirmer, ne pas écrire telle quelle dans un test",
            "module": module,
            "ecrans": [{k: e[k] for k in ("nom", "titre", "url", "activite", "repere") if e.get(k)} for e in ecrans],
            "regles": [profil.ligne_regle(r) for r in regles[:60]],
            "regles_generales": [profil.ligne_regle(r) for r in generales[:20]],
            "verifications": verifs[:80],
            "a_verifier": [v for v in verifs if v["statut"] not in ("observé", "prouvé")][:30]}


# --------------------------------------------------------------------------- parcours de l'US
def _parcours_et_modules(p: dict) -> list[dict]:
    """Parcours de l'application, avec les modules qu'ils traversent (déduits de leurs écrans par le profil)."""
    from atelier.discovery import parcours_utilisateur as pu, profil

    try:
        tous = pu.lister()
        etats = profil.etat_des_ecrans() if p["ecrans"] else {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for x in tous:
        per = profil._perimetre_du_parcours(x["id"], p, etats) if p["ecrans"] else None
        out.append({**x, "modules": sorted(per[1]) if per else []})
    return out


def candidats_parcours(u: dict, module: str = "", p: dict | None = None) -> list[dict]:
    """Parcours possibles pour l'US : [{parcours, nom, score, raison}], du plus probable au moins probable. Un parcours
    qui traverse le module de l'US compte fort ; puis les mots communs avec son nom, son objectif, son résultat attendu."""
    from atelier.discovery import profil

    p = p or profil.lire()
    mu = _mots(_texte(u))
    out = []
    for x in _parcours_et_modules(p):
        n = len(mu & _mots(x["nom"]))
        a = len(mu & (_mots(x.get("objectif") or "") - _mots(x["nom"])))
        score = 3 * n + min(a, 6) * 0.5 + (4 if module and module in x["modules"] else 0)
        if score >= SEUIL:
            raisons = ([f"traverse le module {module}"] if module and module in x["modules"] else []) + \
                      ([f"mots communs : {', '.join(sorted(mu & (_mots(x['nom']) | _mots(x.get('objectif') or '')))[:6])}"] if n or a else [])
            out.append({"parcours": x["id"], "nom": x["nom"], "score": round(score, 1), "raison": " ; ".join(raisons)})
    return sorted(out, key=lambda c: -c["score"])


def rattachement_parcours(u: dict, toutes: dict | None = None, module: str = "", p: dict | None = None) -> dict:
    """Parcours retenu pour l'US : {parcours, nom, source (confirmé / epic / deviné / aucun), raison, candidats}."""
    c = u.get("parcours") or {}
    cand = candidats_parcours(u, module, p)
    noms = {x["id"]: x["nom"] for x in _parcours_et_modules(p or {"ecrans": [], "regles": []})} if c or toutes else {}
    if c.get("source") == "confirmé":
        return {"parcours": c.get("id", ""), "nom": noms.get(c.get("id", ""), c.get("id", "")), "source": "confirmé",
                "raison": f"confirmé par {c.get('par') or 'la QA'}", "candidats": cand}
    ep = (u.get("epic") or {}).get("cle")
    lies = []  # lien déclaré sur le parcours (connaissance) : l'US elle-même d'abord, puis son epic
    for x in _parcours_et_modules(p or {"ecrans": [], "regles": []}):
        ex = set(x.get("exigences") or [])
        if u.get("cle") in ex:
            lies.insert(0, (x, f"{u['cle']} est une exigence du parcours"))
        elif ep and ep in ex:
            lies.append((x, f"son epic {ep} est liée au parcours"))
    if lies:
        x, raison = lies[0]
        autres = [y["nom"] for y, _ in lies[1:]]
        return {"parcours": x["id"], "nom": x["nom"], "source": "lié", "candidats": cand,
                "raison": raison + (f" (aussi liée à : {', '.join(autres)})" if autres else "")}
    if ep and toutes:
        autre = next((x for x in toutes.values() if x is not u and (x.get("epic") or {}).get("cle") == ep
                      and (x.get("parcours") or {}).get("source") == "confirmé" and (x.get("parcours") or {}).get("id")), None)
        if autre:
            pid = autre["parcours"]["id"]
            return {"parcours": pid, "nom": noms.get(pid, pid), "source": "epic", "raison": f"même epic {ep} que {autre['cle']}, confirmée",
                    "candidats": cand}
    if cand:
        return {"parcours": cand[0]["parcours"], "nom": cand[0]["nom"], "source": "deviné", "raison": cand[0]["raison"], "candidats": cand}
    return {"parcours": "", "nom": "", "source": "aucun", "raison": "aucun parcours ne ressort de l'US ni de son epic", "candidats": cand}


def connaissance_parcours(pid: str) -> dict:
    """Ce que l'atelier sait du parcours, pour l'agent : cadrage, règles et leur statut, ce que les sessions ont observé,
    modèle MBT (états, transitions), scénarios déjà écrits (à ne pas dupliquer), données du profil (noms seulement)."""
    if not pid:
        return {}
    from atelier.discovery import parcours_utilisateur as pu

    try:
        pa = pu._lire(pid)
    except Exception:  # noqa: BLE001 — parcours supprimé : rien à joindre
        return {}
    out: dict = {"provenance": "connaissance de l'atelier : déclarée ou observée, à confirmer ; ne pas recopier telle quelle",
                 "parcours": pid, "cadrage": {k: pa.get(k, "") for k in ("nom", "objectif", "point_depart", "resultat_attendu")}}
    try:
        from atelier.intelligence import qaflow

        out["regles"] = [{"texte": r.get("texte", ""), "statut": r.get("statut", ""), **({"ecran": r["ecran"]} if r.get("ecran") else {})}
                         for r in qaflow.regles_du_parcours(pid)][:60]
        out["observations"] = qaflow.observations_du_parcours(pid)[:40]
    except Exception:  # noqa: BLE001
        pass
    try:
        from atelier.domain import comportement as cm

        noeud = pa.get("noeud") or ""
        mid = next((x["id"] for x in cm.lister() if (x.get("perimetre") or {}).get("id") == noeud), "") if noeud else ""
        m = cm.charger(mid) if mid else None
        if m:
            vivants = lambda col: {k: v for k, v in (m.get(col) or {}).items() if v.get("validation") != "rejeté"}  # noqa: E731
            etats = vivants("etats")
            nom = lambda eid: (etats.get(eid) or {}).get("nom") or eid  # noqa: E731
            out["modele_mbt"] = {"etats": [v.get("nom") or k for k, v in etats.items()][:40],
                                 "transitions": [f"{nom(t.get('de'))} → {nom(t.get('vers'))} : {t.get('evenement') or t.get('action') or ''}"
                                                 for t in vivants("transitions").values()][:60],
                                 "a_valider": sum(1 for c in ("etats", "transitions", "conditions") for v in (m.get(c) or {}).values()
                                                  if v.get("validation") == "à valider")}
    except Exception:  # noqa: BLE001
        pass
    try:
        from atelier.generation import bdd

        vises = {pid, pa.get("noeud") or ""}
        out["scenarios_existants"] = [{"cle": b["cle"], "titre": b.get("titre", ""), "statut": b.get("statut", "")}
                                      for b in bdd.lister() if b.get("parcours") in vises][:40]
    except Exception:  # noqa: BLE001
        pass
    try:
        from atelier.discovery import donnees

        prof = pa.get("profil_donnees") or ""
        if prof:
            out["donnees"] = {"profil": prof, "variables": list((donnees.profils_dict().get(prof) or {}).get("variables") or [])}
    except Exception:  # noqa: BLE001
        pass
    return out


def contexte(u: dict, toutes: dict | None = None) -> dict:
    """Rattachement (module et parcours) et connaissance jointe à l'US, pour l'agent et pour la fiche. Jamais d'erreur :
    sans application ni profil, l'US part seule, comme avant."""
    from atelier.discovery import profil

    try:
        p = profil.lire()
    except Exception:  # noqa: BLE001
        return {"rattachement": {"module": "", "source": "aucun", "raison": "aucune application déclarée", "candidats": []}}
    r = rattachement(u, toutes, p)
    out = {"rattachement": {"module": r["module"], "source": r["source"], "raison": r["raison"], "candidats": r["candidats"][:5]}}
    if r["module"]:
        out["connaissance"] = connaissance(r["module"], p)
    rp = rattachement_parcours(u, toutes, r["module"], p)
    out["parcours"] = {k: rp[k] for k in ("parcours", "nom", "source", "raison")} | {"candidats": rp["candidats"][:5]}
    if rp["parcours"]:
        out["connaissance_parcours"] = connaissance_parcours(rp["parcours"])
    return out


def confirmer_parcours(u: dict, pid: str, par: str) -> dict:
    """La QA confirme (ou corrige) le parcours de l'US ; vide = aucun parcours. Vaut pour les autres US du même epic."""
    u["parcours"] = {"id": str(pid or "").strip()[:120], "source": "confirmé", "par": par,
                     "date": datetime.now().astimezone().isoformat(timespec="seconds")}
    return u["parcours"]


def confirmer(u: dict, module: str, par: str) -> dict:
    """La QA confirme (ou corrige) le module de l'US ; vide = l'US ne relève d'aucun module connu."""
    u["module"] = {"nom": str(module or "").strip()[:80], "source": "confirmé", "par": par,
                   "date": datetime.now().astimezone().isoformat(timespec="seconds")}
    return u["module"]
