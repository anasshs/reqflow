"""Anomalies de l'application (QAFlow › Plans de test › Anomalies) : les bugs que les QE déclarent dans Jira, vus par squad.

L'atelier ne crée AUCUNE anomalie. Il les lit (celles posées sur un résultat de test ou liées à un plan), calcule des
indicateurs — ouvertes / fermées, délai de résolution, non assignées, par squad et par qualification — et permet UNE
écriture, décidée bug par bug par le QE : poser sa QUALIFICATION, une étiquette Jira `qualif-<valeur>`.

Qualifications : une liste courte (environnement, clarté de l'US, jeu de données, ambiguïté fonctionnelle), que le projet
peut compléter. Une saisie libre passe d'abord par les synonymes (« environment », « infra », « recette KO » → env) : on
n'ajoute une valeur que si elle n'existe pas déjà sous un autre nom, pour ne pas polluer les étiquettes."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

import yaml

from atelier.domain import projet

PREFIXE = "qualif-"
QUALIFS_DEFAUT = {
    "env": {"libelle": "Environnement", "synonymes": ["environnement", "environment", "environ", "infra", "infrastructure", "plateforme", "serveur",
                                                      "recette ko", "recette indisponible", "configuration", "config", "deploiement", "build", "reseau"]},
    "clarte-us": {"libelle": "Clarté de l'US", "synonymes": ["clarte", "us pas claire", "us incomplete", "us floue", "specification", "spec", "criteres",
                                                             "critere d'acceptation", "exigence incomplete", "redaction us"]},
    "jdd": {"libelle": "Jeu de données", "synonymes": ["jeu de donnees", "jeux de donnees", "donnees", "donnee", "data", "dataset", "jeu de test",
                                                       "compte de test", "donnees de test"]},
    "ambiguite-fonctionnelle": {"libelle": "Ambiguïté fonctionnelle", "synonymes": ["ambiguite", "ambigu", "ambigue", "fonctionnel flou", "regle floue",
                                                                                   "regle de gestion", "interpretation", "comportement attendu flou"]},
}
CHAMPS = ["summary", "status", "priority", "assignee", "created", "updated", "resolutiondate", "labels", "issuetype"]


def _plat(texte: str) -> str:
    """Sans accents, sans majuscules, sans ponctuation : ce qui sert à comparer deux libellés."""
    t = unicodedata.normalize("NFKD", str(texte or "").casefold())
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).split())


def _slug(texte: str) -> str:
    return _plat(texte).replace(" ", "-")[:40].strip("-")


def _fichier():
    return projet.PROJECT_DIR / "anomalies" / "qualifications.yaml"


def qualifications() -> dict:
    """{valeur: {libelle, synonymes, origine}} : la liste de base, puis celles ajoutées par le projet."""
    out = {k: {**v, "origine": "atelier"} for k, v in QUALIFS_DEFAUT.items()}
    f = _fichier()
    try:
        lu = (yaml.safe_load(f.read_text("utf-8")) or {}).get("qualifications") or {} if f.exists() else {}
    except (OSError, yaml.YAMLError):
        lu = {}
    for k, v in lu.items():
        if isinstance(v, dict) and _slug(k):
            base = out.get(_slug(k), {"libelle": str(v.get("libelle") or k), "synonymes": [], "origine": "projet"})
            out[_slug(k)] = {**base, "libelle": str(v.get("libelle") or base["libelle"]),
                             "synonymes": list(dict.fromkeys([*base["synonymes"], *[str(x) for x in v.get("synonymes") or []]]))}
    return out


def resoudre(texte: str) -> dict:
    """La qualification que désigne une saisie : {valeur, libelle, etiquette, nouvelle, via}. Une valeur, un libellé ou
    un synonyme connus (aux accents, à la casse et à la ponctuation près) ramènent à la qualification existante ;
    `nouvelle` n'est vrai que si rien ne correspond."""
    plat = _plat(texte)
    if not plat:
        raise ValueError("Qualification vide.")
    q = qualifications()
    for k, v in q.items():  # correspondance exacte : la valeur, son libellé, un de ses synonymes
        formes = {_plat(k), _plat(v["libelle"]), *(_plat(s) for s in v["synonymes"])}
        if plat in formes:
            return {"valeur": k, "libelle": v["libelle"], "etiquette": PREFIXE + k, "nouvelle": False, "via": "" if plat in (_plat(k), _plat(v["libelle"])) else "synonyme"}
    mots = set(plat.split())
    for k, v in q.items():  # un synonyme entier présent dans la saisie (« recette KO depuis hier » → env)
        for s in sorted({_plat(v["libelle"]), *(_plat(x) for x in v["synonymes"])}, key=len, reverse=True):
            if s and (set(s.split()) <= mots if " " in s else s in mots):
                return {"valeur": k, "libelle": v["libelle"], "etiquette": PREFIXE + k, "nouvelle": False, "via": "synonyme"}
    valeur = _slug(texte)
    return {"valeur": valeur, "libelle": " ".join(str(texte).split())[:60], "etiquette": PREFIXE + valeur, "nouvelle": True, "via": ""}


def ajouter_qualification(libelle: str, synonymes: list[str] | None = None) -> dict:
    """Ajoute une qualification au projet (ou des synonymes à une qualification existante). Refuse un doublon de sens."""
    r = resoudre(libelle)
    f = _fichier()
    try:
        data = yaml.safe_load(f.read_text("utf-8")) or {} if f.exists() else {}
    except (OSError, yaml.YAMLError):
        data = {}
    q = data.setdefault("qualifications", {})
    x = q.setdefault(r["valeur"], {"libelle": r["libelle"], "synonymes": []})
    x["synonymes"] = list(dict.fromkeys([*x.get("synonymes", []), *[" ".join(str(s).split()) for s in synonymes or [] if str(s).strip()]]))
    if not r["nouvelle"] and _plat(libelle) not in {_plat(r["valeur"]), _plat(r["libelle"])}:
        x["synonymes"] = list(dict.fromkeys([*x["synonymes"], " ".join(str(libelle).split())]))  # la saisie devient un synonyme
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=True), "utf-8")
    return {**r, "qualifications": qualifications()}


# ----------------------------------------------------------------------------------------------------- lecture
def _jour(iso: str) -> datetime | None:
    try:
        return datetime.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _bug(t: dict) -> dict:
    c = t.get("fields") or {}
    st = c.get("status") or {}
    return {"id": str(t.get("id")), "cle": t.get("key"), "resume": c.get("summary") or "", "statut": st.get("name", ""),
            "ferme": (st.get("statusCategory") or {}).get("key") == "done", "priorite": (c.get("priority") or {}).get("name", ""),
            "assigne": (c.get("assignee") or {}).get("displayName", ""), "cree": c.get("created") or "", "maj": c.get("updated") or "",
            "resolu": c.get("resolutiondate") or "", "type": (c.get("issuetype") or {}).get("name", ""), "etiquettes": list(c.get("labels") or [])}


def _connus() -> dict:
    """{clé: anomalie} de l'application : celles des Test Executions en copie locale, des plans suivis, et la dernière
    relecture Jira (qui prime : statut, assignation, étiquettes à jour)."""
    from atelier.discovery import carte
    from atelier.intelligence import patrimoine_xray

    pat = patrimoine_xray.charger() or {}
    slug = carte.app_courante() if carte.app_courante() else ""
    out: dict = {}
    for e in pat.get("executions") or []:
        if slug and (e.get("applications") or []) and slug not in e["applications"]:
            continue
        for b in e.get("bugs") or []:
            x = out.setdefault(b["cle"], {**b, "executions": []})
            x.update({k: v for k, v in b.items() if v not in ("", None)})
            x["executions"] = [*x["executions"], e["cle"]] if e["cle"] not in x["executions"] else x["executions"]
    for p in (pat.get("plans_suivis") or {}).values():
        if not slug or p.get("application") in ("", slug):
            for b in p.get("bugs") or []:
                x = out.setdefault(b["cle"], {**b})
                x.update({k: v for k, v in b.items() if v not in ("", None, [])})
                x["plans"] = [*x.get("plans", []), p["cle"]] if p["cle"] not in x.get("plans", []) else x.get("plans", [])
    for cle, b in ((pat.get("bugs_suivis") or {}).get("bugs") or {}).items():
        if cle in out:
            out[cle].update(b)
    return out


def _squads() -> dict:
    try:
        from atelier.intelligence import testabilite_us

        return {e["projet_jira"]: e.get("nom") or e["projet_jira"] for e in testabilite_us.tous_espaces()}
    except Exception:  # noqa: BLE001 — sans politique des US : la clé du projet Jira sert de nom
        return {}


def vue() -> dict:
    """Anomalies de l'application et indicateurs : au total, par squad (projet Jira de l'anomalie) et par qualification.
    Délai de résolution : de la création à la résolution, en jours, sur les anomalies résolues. Lecture seule, sans réseau."""
    from atelier.intelligence import patrimoine_xray

    q, noms, maintenant = qualifications(), _squads(), datetime.now()
    lignes = []
    for b in _connus().values():
        projet_jira = str(b["cle"]).rsplit("-", 1)[0]
        cree, resolu = _jour(b.get("cree", "")), _jour(b.get("resolu", ""))
        etiq = next((e for e in b.get("etiquettes") or [] if str(e).startswith(PREFIXE)), "")
        valeur = etiq[len(PREFIXE):]
        lignes.append({**{k: b.get(k, "") for k in ("cle", "resume", "statut", "priorite", "assigne", "type")}, "ferme": bool(b.get("ferme")),
                       "cree": (b.get("cree") or "")[:10], "resolu": (b.get("resolu") or "")[:10], "projet_jira": projet_jira,
                       "squad": noms.get(projet_jira, projet_jira),
                       "delai_j": round((resolu - cree).total_seconds() / 86400, 1) if cree and resolu else None,
                       "age_j": round((maintenant - cree).total_seconds() / 86400, 1) if cree and not b.get("ferme") else None,
                       "qualification": valeur, "qualification_libelle": (q.get(valeur) or {}).get("libelle") or valeur,
                       "etiquettes_lues": "etiquettes" in b, "executions": b.get("executions") or [], "plans": b.get("plans") or []})
    lignes.sort(key=lambda l: (l["ferme"], l["cree"]), reverse=False)
    lignes.sort(key=lambda l: l["ferme"])

    def indicateurs(l: list[dict]) -> dict:
        delais = [x["delai_j"] for x in l if x["delai_j"] is not None]
        ages = [x["age_j"] for x in l if x["age_j"] is not None]
        return {"anomalies": len(l), "ouvertes": sum(not x["ferme"] for x in l), "fermees": sum(x["ferme"] for x in l),
                "non_assignees": sum(1 for x in l if not x["ferme"] and not x["assigne"]),
                "delai_moyen_j": round(sum(delais) / len(delais), 1) if delais else None, "resolues_mesurees": len(delais),
                "age_moyen_j": round(sum(ages) / len(ages), 1) if ages else None,
                "qualifiees": sum(1 for x in l if x["qualification"])}

    par_squad: dict = {}
    for x in lignes:
        par_squad.setdefault(x["squad"], []).append(x)
    par_qualif: dict = {}
    for x in lignes:
        par_qualif.setdefault(x["qualification"], []).append(x)
    pat = patrimoine_xray.charger() or {}
    return {"anomalies": lignes, "kpi": indicateurs(lignes),
            "par_squad": sorted(({"squad": s, **indicateurs(l)} for s, l in par_squad.items()), key=lambda g: (-g["ouvertes"], -g["anomalies"], g["squad"])),
            "par_qualification": sorted(({"valeur": v, "libelle": (q.get(v) or {}).get("libelle") or v or "Non qualifiée", **indicateurs(l)}
                                         for v, l in par_qualif.items()), key=lambda g: (g["valeur"] == "", -g["anomalies"])),
            "qualifications": [{"valeur": k, "libelle": v["libelle"], "origine": v["origine"]} for k, v in q.items()],
            "lu": (pat.get("bugs_suivis") or {}).get("date", "")}


def actualiser(jira=None) -> dict:
    """Relit dans Jira (lecture seule) toutes les anomalies connues de l'application : statut, priorité, assignation,
    dates et étiquettes. Rien n'est créé ni modifié."""
    from atelier.integrations.jira import JiraClient
    from atelier.intelligence import patrimoine_xray

    patrimoine_xray.proteger_depot_outil()
    data = patrimoine_xray.charger()
    if not data:
        raise ValueError("Aucune copie locale Xray : synchroniser Jira ou importer les définitions d'abord.")
    jira = jira or JiraClient()
    if not getattr(jira, "enabled", True):
        raise RuntimeError("Jira non configuré (Paramètres › Connexions) : anomalies non relues.")
    cles = sorted(_connus())
    lus: dict = {}
    for i in range(0, len(cles), 80):
        for t in jira.rechercher("key in (" + ", ".join(cles[i:i + 80]) + ")", CHAMPS, 100):
            b = _bug(t)
            lus[b["cle"]] = b
    data["bugs_suivis"] = {"date": datetime.now().astimezone().isoformat(timespec="seconds"), "bugs": lus}
    patrimoine_xray.enregistrer(data, data.get("source") or "Xray")
    return {"anomalies": len(cles), "relues": len(lus)}


def qualifier(cle: str, texte: str, jira=None) -> dict:
    """Pose la qualification d'UNE anomalie : l'étiquette Jira `qualif-<valeur>` (les autres étiquettes du ticket ne sont
    pas touchées ; une qualification précédente est remplacée). `texte` vide : la qualification est retirée. Une saisie
    libre est d'abord ramenée à une qualification existante par les synonymes ; nouvelle, elle est gardée pour le projet."""
    from atelier.integrations.jira import JiraClient
    from atelier.intelligence import patrimoine_xray

    cle = str(cle or "").strip().upper()
    if cle not in _connus():
        raise KeyError(f"Anomalie inconnue de l'application : {cle}.")
    r = resoudre(texte) if str(texte or "").strip() else None
    jira = jira or JiraClient()
    if not getattr(jira, "enabled", True):
        raise RuntimeError("Jira non configuré (Paramètres › Connexions).")
    actuelles = list(((jira.get(f"/rest/api/3/issue/{cle}?fields=labels") or {}).get("fields") or {}).get("labels") or [])
    retirer = [e for e in actuelles if str(e).startswith(PREFIXE) and (not r or e != r["etiquette"])]
    ajouter = [r["etiquette"]] if r and r["etiquette"] not in actuelles else []
    if retirer or ajouter:
        jira.maj_etiquettes(cle, ajouter, retirer)
    if r and r["nouvelle"]:
        ajouter_qualification(r["libelle"])
    data = patrimoine_xray.charger() or {}
    suivis = data.setdefault("bugs_suivis", {"date": "", "bugs": {}})
    b = suivis["bugs"].setdefault(cle, {"cle": cle})
    b["etiquettes"] = [e for e in actuelles if e not in retirer] + ajouter
    patrimoine_xray.enregistrer(data, data.get("source") or "Xray")
    return {"cle": cle, "qualification": r["valeur"] if r else "", "libelle": r["libelle"] if r else "", "etiquette": r["etiquette"] if r else "",
            "nouvelle": bool(r and r["nouvelle"]), "retirees": retirer, "etiquettes": b["etiquettes"]}
