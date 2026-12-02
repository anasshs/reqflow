"""Exécuter depuis QAFlow : choisir QUOI lancer (une sélection de tests, un Test Plan Xray, un parcours), voir les jeux de
données que ces tests vont utiliser, les changer avant le run, pour ce run seulement ou en les gardant dans le code.

- perimetre(mode, reference, tests) : les tests Robot du dépôt de l'application à lancer, les clés Xray sans test Robot,
  et les jeux de données (&{NOM} du dépôt) que chaque test utilise (corps du test et de ses keywords) ;
- valider_surcharges(surcharges) : seuls les champs à valeur écrite en clair se changent. Un champ sensible (mot de passe,
  identifiant, code…) ou qui renvoie à une autre variable (${…}, %{…}) ne se change jamais d'ici : il reste lu dans
  l'environnement du poste ;
- garder_dans_le_code(surcharges) : réécrit la valeur dans le fichier du jeu (resources/variables/…), rien d'autre ;
- pour ce run seulement : run_robot(jdd_surcharges=…) les applique par le listener jdd_surcharge_listener (le code ne
  change pas)."""
from __future__ import annotations

import re
from pathlib import Path

from atelier.domain import projet
from atelier.execution import depot_robot, jdd

MODES = {"selection": "Sélection de tests", "plan": "Test Plan Xray", "parcours": "Parcours"}
_REF = re.compile(r"[$&@]\{([A-Za-z][A-Za-z0-9_]*)")
_CLE = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")


def _corps(racine: Path, fichier: str, ligne: int, cache: dict) -> str:
    """Texte d'un test ou d'un keyword : de sa ligne de nom jusqu'au bloc suivant (ligne non indentée)."""
    if fichier not in cache:
        try:
            cache[fichier] = (racine / fichier).read_text("utf-8", errors="replace").splitlines()
        except OSError:
            cache[fichier] = []
    lignes, out = cache[fichier], []
    for i in range(max(ligne, 1), len(lignes)):  # ligne : 1-indexée, celle du nom ; le corps commence juste après
        brut = lignes[i]
        if brut.startswith("***") or (brut and not brut[0].isspace() and not brut.startswith("#")):
            break
        out.append(brut)
    return "\n".join(out)


def jeux_des_tests(ids: list[str], inv: dict | None = None) -> dict[str, list[str]]:
    """Test → jeux du dépôt qu'il utilise (cités dans son corps ou dans celui de ses keywords, transitivement)."""
    inv = inv or depot_robot.lire_depot()
    connus = {j["jeu"] for j in jdd.jeux_robot()}
    racine, cache, par_kw, out = projet.racine_code(), {}, {}, {}
    for tid in ids:
        t = inv["tests"].get(tid)
        if not t:
            continue
        noms = set(_REF.findall(_corps(racine, t["fichier"], t["ligne"], cache)))
        for k in depot_robot.fermeture_keywords(inv, t.get("keywords") or []):
            if k not in par_kw:
                kw = inv["keywords"][k]
                par_kw[k] = set(_REF.findall(_corps(racine, kw["fichier"], kw["ligne"], cache)))
            noms |= par_kw[k]
        out[tid] = sorted(noms & connus)
    return out


def _tests_robot(inv: dict, cles: list[str]) -> tuple[list[str], list[str]]:
    """Clés Xray → tests Robot qui les portent en tag ; et les clés sans test Robot."""
    par_cle: dict[str, list[str]] = {}
    for t in inv["tests"].values():
        for k in t.get("cles_xray") or []:
            par_cle.setdefault(k, []).append(t["id"])
    ids, absents = [], []
    for k in cles:
        if par_cle.get(k):
            ids += par_cle[k]
        else:
            absents.append(k)
    return list(dict.fromkeys(ids)), absents


def perimetre(mode: str, reference: str = "", tests: list[str] | None = None, xray=None) -> dict:
    """{mode, libelle, reference, tests: [{id, nom, suite, cles, jeux}], absents: [clés sans test Robot],
    jeux: [{jeu, fichier, champs, tests}]}. mode : selection (tests = ids Robot ou clés Xray), plan (reference = clé du
    Test Plan), parcours (reference = identifiant du parcours QAFlow)."""
    mode = (mode or "").strip().lower()
    if mode not in MODES:
        raise ValueError(f"Quoi lancer : {', '.join(MODES)}.")
    inv = depot_robot.lire_depot()
    absents: list[str] = []
    if mode == "selection":
        choix = [str(x).strip() for x in tests or [] if str(x).strip()]
        if not choix:
            raise ValueError("Choisir au moins un test.")
        ids = [x for x in choix if x in inv["tests"]]
        cles = [x for x in choix if x not in inv["tests"] and _CLE.match(x)]
        inconnus = [x for x in choix if x not in inv["tests"] and not _CLE.match(x)]
        if inconnus:
            raise KeyError(f"Test(s) introuvable(s) dans le dépôt : {', '.join(inconnus[:5])}.")
        plus, absents = _tests_robot(inv, cles)
        ids = list(dict.fromkeys(ids + plus))
    elif mode == "plan":
        ref = (reference or "").strip().upper()
        if not _CLE.match(ref):
            raise ValueError("Clé du Test Plan Xray attendue (ex. TAM-1234).")
        from atelier.generation import perimetre as perimetre_auto

        ids, absents = _tests_robot(inv, [t["cle"] for t in perimetre_auto._cles_plan(ref, xray)])
    else:
        from atelier.intelligence import qaflow

        if not (reference or "").strip():
            raise ValueError("Choisir un parcours.")
        d = qaflow.parcours_detail(reference.strip())
        ids = [t["id"] for s in d.get("scenarios") or [] for t in s.get("tests") or [] if t.get("id") in inv["tests"]]
        sans = [s.get("cle") for s in d.get("scenarios") or [] if not s.get("tests")]
        ids, absents = list(dict.fromkeys(ids)), [c for c in sans if c]
    if not ids:
        raise ValueError("Aucun test automatisé (Robot) à lancer dans ce périmètre"
                         + (f" : {len(absents)} test(s) sans automatisation ({', '.join(absents[:6])})." if absents else "."))
    return {"mode": mode, "libelle": MODES[mode], "reference": reference or "", **_tests_et_jeux(ids, inv), "absents": absents}


def _tests_et_jeux(ids: list[str], inv: dict) -> dict:
    """{tests: [{id, nom, suite, cles, jeux}], jeux: [{jeu, fichier, champs, tests}]} des tests Robot donnés."""
    utilises = jeux_des_tests(ids, inv)
    jeux = []
    for j in jdd.jeux_robot():
        qui = [t for t in ids if j["jeu"] in utilises.get(t, [])]
        if qui:
            jeux.append({**j, "tests": qui, "champs": [dict(c, modifiable=c["valeur"] is not None) for c in j["champs"]]})
    return {"tests": [{"id": t, "nom": inv["tests"][t]["nom"], "suite": inv["tests"][t]["fichier"],
                       "cles": inv["tests"][t].get("cles_xray") or [], "jeux": utilises.get(t, [])} for t in ids],
            "jeux": jeux}


def preparer_campagne(cid: str, lignes: list[dict] | None = None, libelles: dict | None = None) -> dict:
    """Ce qu'une campagne du centre d'exécution va VRAIMENT lancer (release, TNR) : ses tests Robot (clés Xray et tags de la
    campagne, exclusions retirées), les clés sans test Robot, ses jeux de données, sa cible Xray, ses plateformes.
    lignes : périmètre de la release ({test, categorie, automatise, resume}) pour ranger chaque test dans sa catégorie et
    lister les tests manuels (à exécuter dans Xray) ; libelles : {categorie: libellé}."""
    from atelier.execution import centre

    c = centre.campagne(cid)
    inv = depot_robot.lire_depot()
    exclus = set(c.get("exclus") or [])
    cles = [k for k in c["tests"] if _CLE.match(k) and k not in exclus]
    ids, absents = _tests_robot(inv, cles)
    # Robot sélectionne par TAG (--include), sans tenir compte de la casse : un identifiant « fichier::nom » n'en est pas un
    non_lances = [k for k in c["tests"] if k in inv["tests"]]
    bas = lambda l: {str(x).casefold() for x in l or []}  # noqa: E731
    tags = bas(c.get("tags")) - bas(exclus)
    if tags:
        ids += [t["id"] for t in inv["tests"].values() if tags & bas(t.get("tags"))]
    ids = [t for t in dict.fromkeys(ids)
           if not (bas(exclus) & (bas(inv["tests"][t].get("cles_xray")) | bas(inv["tests"][t].get("tags"))))]
    # Robot ne tourne que sous la cible de la campagne : un test porteur de la clé rangé ailleurs n'est PAS lancé
    cible = str(c.get("cible") or "tests").replace("\\", "/").strip("/")
    sous_cible = lambda t: (inv["tests"][t]["fichier"].replace("\\", "/") + "/").startswith(cible + "/") or inv["tests"][t]["fichier"].replace("\\", "/") == cible  # noqa: E731
    hors_cible = [t for t in ids if not sous_cible(t)]
    ids = [t for t in ids if sous_cible(t)]
    if not ids:
        raise ValueError("Aucun test Robot du dépôt ne correspond à cette campagne"
                         + (f" : {len(absents)} clé(s) sans automatisation ({', '.join(absents[:6])})." if absents else "."))
    out = {"mode": "campagne", "libelle": c["nom"], "reference": c["id"], **_tests_et_jeux(ids, inv), "absents": absents,
           "campagne": {k: c.get(k) or "" for k in ("id", "nom", "type", "environnement", "execution_xray", "plan_xray", "xray_ticket")}
                       | {"plateformes": c["plateformes"], "exclus": sorted(exclus)},
           "manuels": [], "categories": {},
           "hors_cible": [{"nom": inv["tests"][t]["nom"], "suite": inv["tests"][t]["fichier"]} for t in hors_cible][:20], "cible": cible,
           "non_lances": non_lances[:20]}
    from atelier.execution.robot import cartographie_par_defaut

    out["cartographie_defaut"] = cartographie_par_defaut()
    if lignes is not None:
        cat = {x["test"]: x.get("categorie") or "" for x in lignes}
        libelles = libelles or {}
        for t in out["tests"]:
            t["categorie"] = next((cat[k] for k in t["cles"] if k in cat), "")
        out["manuels"] = [{"cle": x["test"], "resume": x.get("resume") or "", "categorie": x.get("categorie") or ""}
                          for x in lignes if not x.get("automatise")]
        out["categories"] = {k: {"libelle": libelles.get(k, k), "tests": sum(t.get("categorie") == k for t in out["tests"])}
                             for k in dict.fromkeys(cat.values()) if k}
    return out


def surcharges_lancement(surcharges: dict | None, garder: bool) -> tuple[dict, list[str]]:
    """Changements de données confirmés avant le lancement d'une campagne : (pour ce run seulement, fichiers réécrits)."""
    s = valider_surcharges(surcharges)
    if s and garder:
        return {}, garder_dans_le_code(s)
    return s, []


def valider_surcharges(surcharges: dict | None) -> dict[str, dict[str, str]]:
    """{jeu: {champ: valeur}} réduit aux changements réels ; refus d'un champ sensible, d'une référence ou d'un inconnu."""
    jeux = {j["jeu"]: {c["champ"]: c for c in j["champs"]} for j in jdd.jeux_robot()}
    out: dict[str, dict[str, str]] = {}
    for jeu, champs in (surcharges or {}).items():
        if jeu not in jeux:
            raise KeyError(f"Jeu de données inconnu : {jeu}.")
        for champ, valeur in (champs or {}).items():
            c = jeux[jeu].get(champ)
            if not c:
                raise KeyError(f"Champ {champ} absent du jeu {jeu}.")
            if c["secret"] or c["valeur"] is None:
                raise PermissionError(f"{jeu}.{champ} ne se change pas d'ici (valeur sensible ou lue dans l'environnement).")
            v = str(valeur if valeur is not None else "").strip()
            if re.search(r"[\r\n\t]|\s{2,}", v):
                raise ValueError(f"{jeu}.{champ} : une valeur sur une ligne, sans double espace.")
            if v != c["valeur"]:
                out.setdefault(jeu, {})[champ] = v
    return out


def choix() -> dict:
    """Ce qui peut se lancer : tests Robot du dépôt de l'application et parcours QAFlow qui ont des tests automatisés."""
    from atelier.intelligence import qaflow

    inv = depot_robot.lire_depot()
    tests = sorted(({"id": t["id"], "nom": t["nom"], "suite": t["fichier"], "cles": t.get("cles_xray") or []}
                    for t in inv["tests"].values() if t["fichier"].startswith("tests/") or "/tests/" in t["fichier"]),
                   key=lambda t: (t["suite"], t["nom"]))
    parcours = [{"id": p["id"], "nom": p["nom"], "automatises": (p.get("tests") or {}).get("automatises", 0),
                 "total": (p.get("tests") or {}).get("total", 0)} for p in qaflow.parcours()]
    from atelier.execution.robot import cartographie_par_defaut

    return {"modes": MODES, "tests": tests, "parcours": [p for p in parcours if p["automatises"]],
            "cartographie_defaut": cartographie_par_defaut()}


def preparer(tests: list[str], surcharges: dict | None, garder: bool) -> dict:
    """Avant la mise en file : tests vérifiés, changements de données validés ; gardés dans le code (fichiers réécrits)
    ou passés au run seulement. {tests, surcharges_run, fichiers_modifies, changements}."""
    inv = depot_robot.lire_depot()
    ids = [t for t in dict.fromkeys(tests or []) if t in inv["tests"]]
    if not ids:
        raise ValueError("Aucun test à lancer.")
    s = valider_surcharges(surcharges)
    fichiers = garder_dans_le_code(s) if s and garder else []
    return {"tests": ids, "surcharges_run": {} if garder else s, "fichiers_modifies": fichiers,
            "changements": sum(len(c) for c in s.values())}


def garder_dans_le_code(surcharges: dict[str, dict[str, str]]) -> list[str]:
    """Réécrit les valeurs (déjà validées) dans les fichiers des jeux ; rend les fichiers modifiés (relatifs au dépôt)."""
    racine, fichiers = projet.racine_code(), []
    par_jeu = {j["jeu"]: j["fichier"] for j in jdd.jeux_robot()}
    for jeu, champs in surcharges.items():
        rel = par_jeu[jeu]
        f = projet.safe_path(str(racine / rel))
        brut = f.read_bytes().decode("utf-8")
        fin_ligne = "\r\n" if "\r\n" in brut else "\n"
        lignes = brut.replace("\r\n", "\n").split("\n")
        dans, restants = False, dict(champs)
        for i, brut in enumerate(lignes):
            m = re.match(r"^&\{([A-Za-z0-9_]+)\}", brut)
            if m:
                dans = m.group(1) == jeu
            elif brut.startswith("***") or (brut.strip() and not brut.lstrip().startswith(("...", "#"))):
                dans = False
            if not dans:
                continue
            for champ in list(restants):
                motif = re.compile(r"(^|\s{2,}|\t)(" + re.escape(champ) + r")=([^\t]*?)(?=\s{2,}|\t|$)")
                if motif.search(brut):
                    v = restants.pop(champ).replace("\\", "\\\\")
                    brut = motif.sub(lambda x: f"{x.group(1)}{x.group(2)}={v}", brut, count=1)
            lignes[i] = brut
        if restants:
            raise KeyError(f"Champ(s) {', '.join(restants)} introuvable(s) dans {rel} (jeu {jeu}).")
        f.write_bytes(fin_ligne.join(lignes).encode("utf-8"))
        fichiers.append(rel)
    return list(dict.fromkeys(fichiers))
