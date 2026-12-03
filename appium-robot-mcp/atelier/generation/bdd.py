"""Construction BDD : scénario Gherkin représenté en graphe d'étapes, synchronisé avec le fichier .feature.

Stockage dans le projet de tests (versionné, relu en MR) :
  bdd/<clé>.feature   texte Gherkin (source de vérité textuelle, éditable à la main)
  bdd/<clé>.yaml      modèle : étapes, branches, liens (écran, locator, JDD, API), validations

Synchronisation dans les deux sens : toute modification du modèle réécrit le .feature ; un .feature
modifié à la main (plus récent que le .yaml) est relu et les liens sont conservés pour les étapes
dont le texte n'a pas changé.

Contrôles qualité (sans IA, vérifiables) : assertion manquante, donnée littérale dans un step (la
convention impose le JDD), étape non reliée à un écran, absence de branche négative, jeu de données
absent, étapes non validées, étape proche d'un keyword existant (réutiliser plutôt que créer un doublon).
"""
from __future__ import annotations

from atelier.domain.yaml_rapide import charger as charger_yaml

import os
import re
import uuid
from datetime import datetime
from pathlib import Path

import yaml

from atelier.domain import projet

MOTS = {
    "given": "given", "when": "when", "then": "then", "and": "and", "but": "but", "*": "and",
    "soit": "given", "étant donné": "given", "étant donnée": "given", "étant donnés": "given",
    "étant données": "given", "etant donne": "given", "sachant que": "given", "quand": "when",
    "lorsque": "when", "lorsqu'": "when", "alors": "then", "et": "and", "et que": "and", "mais": "but",
    "mais que": "but",
}
MOTS_EN = {"given": "Given", "when": "When", "then": "Then", "and": "And", "but": "But"}
MOTS_FR = {"given": "Étant donné", "when": "Quand", "then": "Alors", "and": "Et", "but": "Mais"}
TYPES_SCENARIO = ("principal", "alternatif", "negatif")
TAGS_PROVENANCE = ("discovery",)  # d'où vient le brouillon, pas ce que fait le test : jamais repris en [Tags] Robot
# Données littérales : nombres et texte entre guillemets doubles ou « ». Les apostrophes du français
# (« d'erreur », « s'affiche ») ne sont pas des délimiteurs.
LITTERAL = re.compile(r"\d[\d\s.,]*\d|\b\d+\b|\"[^\"]+\"|«[^»]+»")
# libellé d'interface entre guillemets (bouton, lien, écran, message) : un nom de l'application, pas une donnée de test
LIBELLE_UI = re.compile(r"(?:touche|clique sur|écran|ecran|bouton|lien|onglet|menu|message|champ|rubrique)\s+«[^»]+»"
                        r"|«[^»]+»\s+(?:s'affiche|est\s+affiché)", re.I)


def litteral(texte: str) -> bool:
    """Le texte d'une étape contient-il une donnée littérale (à passer par le jeu de données) ? Les libellés
    d'interface entre guillemets (« je touche « Checkout » », « l'écran « Panier » s'affiche ») n'en sont pas."""
    return bool(LITTERAL.search(LIBELLE_UI.sub(" ", texte or "")))
_RE_ETAPE = re.compile(r"^\s*(" + "|".join(sorted((re.escape(m) for m in MOTS), key=len, reverse=True))
                       + r")\s+(.*)$", re.IGNORECASE)


def _dossier() -> Path:
    return projet.PROJECT_DIR / os.environ.get("BDD_DIR", "bdd")


def _slug(cle: str) -> str:
    return cle if re.match(r"^[A-Z][A-Z0-9_]+-\d+$", cle) else projet.slug(cle, 80, "scenario")


def _id() -> str:
    return "s" + uuid.uuid4().hex[:7]


def _etape(mot: str, texte: str, **kw) -> dict:
    t = MOTS.get(mot.strip().lower(), "and")
    return {"id": kw.get("id") or _id(), "mot": mot.strip(), "type": t, "texte": texte.strip(),
            "ecran": kw.get("ecran", ""), "locator": kw.get("locator", ""), "jdd": kw.get("jdd", ""),
            "api": kw.get("api", ""), "assertion": bool(kw.get("assertion", t == "then")),
            "valide": bool(kw.get("valide", False)), "resultat_attendu": kw.get("resultat_attendu", ""),
            **({"variable": kw["variable"]} if kw.get("variable") else {}),  # variable du référentiel Discovery utilisée pour ce champ
            **({"predefinie": kw["predefinie"]} if kw.get("predefinie") else {})}  # étape prédéfinie (SMS par adb : etapes_sms.py)


# =========================================================================== Gherkin <-> modèle
def parser(texte: str) -> dict:
    """Texte Gherkin -> modèle (Feature, Contexte, Scénarios, étapes)."""
    m = {"langue": "en", "feature": "", "description": [], "contexte": [], "scenarios": [], "tags": []}
    courant, tags_attente, exemples = None, [], None
    for brut in texte.splitlines():
        ligne = brut.strip()
        if not ligne:
            continue
        if exemples is not None and ligne.startswith("|"):  # lignes du tableau Examples, conservées telles quelles
            exemples.append(ligne)
            continue
        if ligne.startswith("#"):
            lg = re.match(r"#\s*language\s*:\s*(\w+)", ligne)
            if lg:
                m["langue"] = lg.group(1).lower()
            continue
        if ligne.startswith("@"):
            tags_attente += [t[1:] for t in ligne.split() if t.startswith("@")]
            continue
        cle, _, reste = ligne.partition(":")
        mot_cle = cle.strip().lower()
        if mot_cle in ("examples", "scenarios", "exemples") and _ and m["scenarios"]:
            exemples = m["scenarios"][-1].setdefault("exemples", [])
            courant = None
            continue
        exemples = None
        if mot_cle in ("feature", "fonctionnalité", "fonctionnalite") and _:
            m["feature"], m["tags"], tags_attente = reste.strip(), tags_attente, []
            courant = None
            continue
        if mot_cle in ("background", "contexte") and _:
            courant = m["contexte"]
            continue
        if mot_cle in ("scenario", "scénario", "scenario outline", "plan du scénario", "example", "exemple") and _:
            typ = "negatif" if "negatif" in tags_attente else "alternatif" if "alternatif" in tags_attente else (
                "principal" if not m["scenarios"] else "alternatif")
            sc = {"id": _id(), "nom": reste.strip(), "type": typ,
                  "tags": [t for t in tags_attente if t not in TYPES_SCENARIO], "etapes": [], "depuis": ""}
            if mot_cle in ("scenario outline", "plan du scénario"):
                sc["plan"] = True
            for t in tags_attente:
                if t.startswith("depuis:"):
                    sc["depuis"] = t.split(":", 1)[1]
            sc["tags"] = [t for t in sc["tags"] if not t.startswith("depuis:")]
            m["scenarios"].append(sc)
            courant, tags_attente = sc["etapes"], []
            continue
        e = _RE_ETAPE.match(ligne)
        if e and courant is not None:
            courant.append(_etape(e.group(1), e.group(2)))
        elif courant is None and m["feature"]:
            m["description"].append(ligne)
    _marquer_assertions(m)
    return m


def _marquer_assertions(m: dict):
    for bloc in [m["contexte"]] + [s["etapes"] for s in m["scenarios"]]:
        dernier = ""
        for e in bloc:
            if e["type"] in ("given", "when", "then"):
                dernier = e["type"]
            e["type_effectif"] = dernier or e["type"]
            if e["type_effectif"] == "then" and "assertion_auto" not in e:
                e["assertion"] = True


def serialiser(m: dict) -> str:
    """Modèle -> texte Gherkin (mots-clés dans la langue du scénario)."""
    mots = MOTS_FR if m.get("langue") == "fr" else MOTS_EN
    kw = {"feature": "Fonctionnalité", "contexte": "Contexte", "scenario": "Scénario"} if m.get("langue") == "fr" \
        else {"feature": "Feature", "contexte": "Background", "scenario": "Scenario"}
    out = []
    if m.get("langue") == "fr":
        out.append("# language: fr")
    if m.get("tags"):
        out.append(" ".join("@" + t for t in m["tags"]))
    out.append(f"{kw['feature']}: {m.get('feature') or m.get('titre') or ''}".rstrip())
    out += ["  " + d for d in m.get("description", [])]
    if m.get("contexte"):
        out += ["", f"  {kw['contexte']}:"] + [f"    {mots[e['type']]} {e['texte']}" for e in m["contexte"]]
    for sc in m.get("scenarios", []):
        tags = list(sc.get("tags", []))
        if sc.get("type") in ("negatif", "alternatif"):
            tags.append(sc["type"])
        if sc.get("depuis"):
            tags.append(f"depuis:{sc['depuis']}")
        out.append("")
        if tags:
            out.append("  " + " ".join("@" + t for t in tags))
        plan = sc.get("plan") or bool(sc.get("exemples"))
        titre = ("Plan du scénario" if m.get("langue") == "fr" else "Scenario Outline") if plan else kw["scenario"]
        out.append(f"  {titre}: {sc['nom']}")
        out += [f"    {mots[e['type']]} {e['texte']}" for e in sc["etapes"]]
        if sc.get("exemples"):
            out += ["", f"    {'Exemples' if m.get('langue') == 'fr' else 'Examples'}:"] + [f"      {l}" for l in sc["exemples"]]
    return "\n".join(out) + "\n"


def _fusionner_liens(nouveau: dict, ancien: dict) -> dict:
    """Conserve les liens et validations des étapes dont le texte est inchangé."""
    par_texte = {(e["type"], e["texte"]): e for s in ancien.get("scenarios", []) for e in s["etapes"]}
    par_texte.update({(e["type"], e["texte"]): e for e in ancien.get("contexte", [])})
    for e in nouveau["contexte"] + [x for s in nouveau["scenarios"] for x in s["etapes"]]:
        a = par_texte.get((e["type"], e["texte"]))
        if a:
            for k in ("id", "ecran", "locator", "jdd", "api", "valide", "resultat_attendu", "assertion"):
                e[k] = a.get(k, e[k])
            for k in ("keyword_nouveau", "keyword_lie", "jugement_keyword", "variable", "a_confirmer", "predefinie", "cle_locator"):
                if a.get(k):
                    e[k] = a[k]
    # tout ce que le texte Gherkin ne porte pas est gardé (clé, titre, jeu de données, module, parcours, session, statut…) :
    # sinon une simple retouche du texte rangeait le test dans tests/<application>/sans_module/
    for k, v in ancien.items():
        if k not in nouveau:
            nouveau[k] = v
    return nouveau


# =========================================================================== stockage
def _fichiers(cle: str) -> tuple[Path, Path]:
    d = _dossier()
    s = _slug(cle)
    return d / f"{s}.feature", d / f"{s}.yaml"


def origine(m: dict) -> str:
    """D'où vient le scénario : « mbt » (chemin du modèle comportemental), « discovery » (déroulé d'une session ou chemin
    de la carte), « xray » (test Xray repris), « manuel » (écrit dans l'atelier)."""
    src = str(m.get("source") or "").lower()
    if m.get("mbt") or src == "mbt":
        return "mbt"
    if src.startswith("discovery") or m.get("session"):
        return "discovery"
    if src.startswith("xray") or m.get("cle_xray") or re.fullmatch(r"[A-Z][A-Z0-9_]+-\d+", str(m.get("cle") or "")):
        return "xray"
    return "manuel"


def lister() -> list[dict]:
    """Scénarios BDD du projet ; lus une seule fois pendant le calcul d'un écran (domain/memo.py)."""
    from atelier.domain import memo

    return memo.memoiser(("bdd.lister", str(_dossier())), _lister)


_RESUMES: dict[str, tuple[str, dict]] = {}  # fichier -> (texte, résumé) : réanalysé seulement si son texte change


def _lister() -> list[dict]:
    d = _dossier()
    out = []
    for f in sorted(d.glob("*.yaml")) if d.exists() else []:
        texte = f.read_text("utf-8")
        r = _RESUMES.get(str(f))
        if not r or r[0] != texte:
            m = charger_yaml(texte) or {}
            r = (texte, {"cle": m.get("cle", f.stem), "titre": m.get("titre", ""), "statut": m.get("statut", "brouillon"),
                         "scenarios": len(m.get("scenarios", [])), "maj": m.get("maj", ""), "parcours": m.get("parcours", ""),
                         "session": m.get("session", ""), "origine": origine(m)})
            _RESUMES.clear() if len(_RESUMES) > 5000 else None
            _RESUMES[str(f)] = r
        out.append(dict(r[1]))
    return out


def charger(cle: str) -> dict | None:
    feat, meta = _fichiers(cle)
    if not meta.exists() and not feat.exists():
        return None
    m = charger_yaml(meta.read_text("utf-8")) if meta.exists() else {}
    if feat.exists() and (not meta.exists() or feat.stat().st_mtime > meta.stat().st_mtime + 0.5):
        m = _fusionner_liens(parser(feat.read_text("utf-8")), m or {})  # .feature édité à la main
        m.setdefault("cle", cle)
        sauver(m, auteur="fichier .feature")
    return m


def sauver(m: dict, auteur: str = "automaticien") -> dict:
    if not m.get("cle"):
        raise ValueError("Clé du scénario obligatoire.")
    _marquer_assertions(m)
    for sc in m.get("scenarios", []):
        if sc.get("type") not in TYPES_SCENARIO:
            raise ValueError(f"Type de scénario inconnu : {sc.get('type')}")
    m["maj"] = datetime.now().astimezone().isoformat(timespec="seconds")
    if any(not e.get("valide") for s in m.get("scenarios", []) for e in s["etapes"]):
        m["statut"] = "brouillon"
    feat, meta = _fichiers(m["cle"])
    feat.parent.mkdir(parents=True, exist_ok=True)
    meta.write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False, width=120), "utf-8")
    feat.write_text(serialiser(m), "utf-8")
    os.utime(meta)  # le modèle est la version la plus récente
    from atelier.domain import declarations

    declarations._historiser("bdd_sauvegarde", auteur, f"bdd:{m['cle']}", apres={"statut": m.get("statut")})
    return m


def depuis_texte(cle: str, texte: str) -> dict:
    """Gherkin saisi dans la prévisualisation -> modèle (liens conservés)."""
    m = _fusionner_liens(parser(texte), charger(cle) or {})
    m["cle"] = cle
    return sauver(m)


def creer(cle: str, titre: str = "", depuis_xray: dict | None = None, jdd: str = "") -> dict:
    """Nouveau scénario : depuis le Gherkin Xray (test Cucumber), depuis les étapes manuelles Xray
    (action -> Quand, résultat attendu -> Alors), ou vide."""
    if charger(cle):
        raise FileExistsError(f"Le scénario {cle} existe déjà.")
    x = depuis_xray or {}
    if x.get("gherkin"):
        m = parser(x["gherkin"] if re.search(r"(?im)^\s*(feature|fonctionnalit)", x["gherkin"])
                   else f"Feature: {titre or x.get('resume', cle)}\n  Scenario: {titre or x.get('resume', cle)}\n"
                   + x["gherkin"])
        m["source"] = "xray (gherkin)"
    elif x.get("etapes"):
        m = {"langue": "fr", "feature": titre or x.get("resume") or cle, "description": [], "contexte": [], "tags": [],
             "scenarios": [{"id": _id(), "nom": titre or x.get("resume") or cle, "type": "principal", "tags": [],
                            "depuis": "", "etapes": []}], "source": "xray (étapes manuelles)"}
        et = m["scenarios"][0]["etapes"]
        for i, s in enumerate(x["etapes"]):
            if s.get("action"):
                et.append(_etape("Quand" if i else "Étant donné", s["action"].strip()))
            if s.get("result"):
                et.append(_etape("Alors", s["result"].strip(), resultat_attendu=s["result"].strip()))
    else:
        m = {"langue": "fr", "feature": titre or cle, "description": [], "contexte": [], "tags": [], "source": "nouveau",
             "scenarios": [{"id": _id(), "nom": titre or cle, "type": "principal", "tags": [], "depuis": "", "etapes": []}]}
    m.update(cle=cle, titre=titre or x.get("resume") or m.get("feature") or cle, jdd=jdd, statut="brouillon")
    return sauver(m)


# =========================================================================== édition
def _trouver(m: dict, etape_id: str) -> tuple[list, int]:
    for bloc in [m["contexte"]] + [s["etapes"] for s in m["scenarios"]]:
        for i, e in enumerate(bloc):
            if e["id"] == etape_id:
                return bloc, i
    raise KeyError(f"Étape inconnue : {etape_id}")


def _scenario(m: dict, sid: str) -> dict:
    for s in m["scenarios"]:
        if s["id"] == sid:
            return s
    raise KeyError(f"Scénario inconnu : {sid}")


def ajouter_etape(cle: str, scenario: str, mot: str, texte: str, apres: str = "") -> dict:
    m = _exiger(cle)
    et = _scenario(m, scenario)["etapes"]
    e = _etape(mot, texte)
    pos = next((i + 1 for i, x in enumerate(et) if x["id"] == apres), len(et))
    et.insert(pos, e)
    return sauver(m)


def modifier_etape(cle: str, etape_id: str, **champs) -> dict:
    m = _exiger(cle)
    bloc, i = _trouver(m, etape_id)
    e = bloc[i]
    if "mot" in champs:
        e["mot"] = champs["mot"]
        e["type"] = MOTS.get(champs["mot"].strip().lower(), e["type"])
    if champs.get("texte") is not None and champs["texte"].strip() != e["texte"]:
        e.pop("keyword_nouveau", None)  # nouveau texte : le rapprochement avec le socle est à refaire
        e.pop("keyword_lie", None)
        e.pop("jugement_keyword", None)
        if champs.get("valide") is None:
            e["valide"] = False  # texte modifié : à revalider
    for k in ("texte", "ecran", "locator", "jdd", "api", "resultat_attendu"):
        if k in champs and champs[k] is not None:
            e[k] = str(champs[k]).strip()
    for k in ("assertion", "valide"):
        if k in champs and champs[k] is not None:
            e[k] = bool(champs[k])
    if "assertion" in champs:
        e["assertion_auto"] = False
    if champs.get("keyword_nouveau") is not None:  # décision humaine : cette étape demande bien un nouveau keyword
        if champs["keyword_nouveau"]:
            e["keyword_nouveau"] = True
            e.pop("keyword_lie", None)
        else:
            e.pop("keyword_nouveau", None)
    if champs.get("keyword_lie") is not None:  # décision humaine : réutiliser un keyword existant SANS réécrire l'étape
        nom = str(champs["keyword_lie"]).strip()
        if nom:
            e["keyword_lie"] = lien_keyword(nom, champs.get("arguments_lies"))
            e.pop("keyword_nouveau", None)
        else:
            e.pop("keyword_lie", None)
    return sauver(m)


def lien_keyword(nom: str, arguments: list | None = None, inventaire: dict | None = None) -> dict:
    """Décision « réutiliser sans réécrire » : l'étape garde son texte (le Gherkin de Xray ne change pas) et le test
    généré appelle ce keyword existant (avec ses arguments éventuels). Refus si le keyword n'est pas dans le dépôt."""
    from atelier.execution.depot_robot import cle_appel, normaliser
    from atelier.generation.reutilisation import Rapprocheur

    r = Rapprocheur(inventaire)
    kid = r.exact.get(normaliser(nom)) or r.exact.get(cle_appel(nom))
    if not kid:
        raise ValueError(f"Keyword « {nom} » absent du dépôt : choisir un keyword existant (ou confirmer un nouveau keyword).")
    f = r._fiche(kid)
    return {"keyword": f["keyword"], "fichier": f["fichier"],
            "arguments": [str(a) for a in (arguments or []) if str(a).strip()]}


def supprimer_etape(cle: str, etape_id: str) -> dict:
    m = _exiger(cle)
    bloc, i = _trouver(m, etape_id)
    bloc.pop(i)
    return sauver(m)


def deplacer_etape(cle: str, etape_id: str, sens: int) -> dict:
    m = _exiger(cle)
    bloc, i = _trouver(m, etape_id)
    j = max(0, min(len(bloc) - 1, i + (1 if sens > 0 else -1)))
    bloc.insert(j, bloc.pop(i))
    return sauver(m)


def ajouter_branche(cle: str, depuis: str, nom: str, type_branche: str = "negatif", etapes: list | None = None) -> dict:
    """Branche alternative ou négative qui part d'une étape du scénario principal : elle reprend les
    étapes précédentes (contexte commun) puis ses propres étapes."""
    if type_branche not in ("alternatif", "negatif"):
        raise ValueError("Une branche est « alternatif » ou « negatif ».")
    m = _exiger(cle)
    bloc, i = _trouver(m, depuis)
    communes = [_etape(e["mot"], e["texte"], ecran=e["ecran"], locator=e["locator"], jdd=e["jdd"],
                       valide=e["valide"]) for e in bloc[: i + 1]]
    propres = [_etape(x.get("mot", "Et"), x["texte"]) for x in (etapes or [])]
    m["scenarios"].append({"id": _id(), "nom": nom, "type": type_branche, "tags": [], "depuis": depuis,
                           "etapes": communes + propres})
    return sauver(m)


def supprimer_scenario(cle: str, sid: str) -> dict:
    m = _exiger(cle)
    sc = _scenario(m, sid)
    if sc["type"] == "principal":
        raise ValueError("Le scénario principal ne se supprime pas.")
    m["scenarios"].remove(sc)
    return sauver(m)


def valider(cle: str) -> dict:
    """Validation humaine du scénario : refusée si un contrôle de gravité haute subsiste."""
    m = _exiger(cle)
    bloquants = [c for c in controles(m) if c["gravite"] == "haute"]
    if bloquants:
        raise ValueError("Validation impossible : " + " ; ".join(c["message"] for c in bloquants))
    for s in m["scenarios"]:
        for e in s["etapes"]:
            e["valide"] = True
    m["statut"] = "validé"
    return sauver(m)


def _exiger(cle: str) -> dict:
    m = charger(cle)
    if not m:
        raise KeyError(f"Scénario {cle} introuvable : le créer d'abord.")
    return m


# =========================================================================== réutilisation du socle
def reutilisation(m: dict, inventaire: dict | None = None) -> dict:
    """Rapprochement de chaque étape avec les keywords du dépôt : {id d'étape: existant | proche | à créer, keyword,
    keywords proches, jugement}. Une étape est « proche » quand les mots, ou le jugement d'une IA (verdict « réutiliser »),
    désignent un keyword existant ; elle redevient « à créer » quand l'automaticien confirme un nouveau keyword. Décisions
    et jugements valent pour toutes les étapes de même texte (une branche reprend les étapes communes)."""
    from atelier.execution.depot_robot import normaliser
    from atelier.generation.reutilisation import Rapprocheur

    etapes = m.get("contexte", []) + [x for s in m.get("scenarios", []) for x in s["etapes"]]
    confirmes = {e["texte"] for e in etapes if e.get("keyword_nouveau")}
    juges = {e["texte"]: e["jugement_keyword"] for e in etapes if e.get("jugement_keyword")}
    r, out = Rapprocheur(inventaire), {}
    for e in etapes:
        x = r.etape(e["texte"], e.get("type_effectif") or e.get("type") or "")
        j = juges.get(e["texte"])
        if j and x["statut"] != "existant":
            x["jugement"] = j
            kid = r.exact.get(normaliser(j.get("keyword") or "")) if j.get("verdict") == "réutiliser" else None
            if kid:  # le keyword jugé équivalent passe en tête des propositions
                x.update(statut="proche", proches=[{**r._fiche(kid), "juge": True}] + [p for p in x["proches"] if p["id"] != kid])
        if x["statut"] == "proche" and e["texte"] in confirmes:
            x.update(statut="à créer", confirme=True)
        lie = e.get("keyword_lie") or {}
        if lie.get("keyword"):  # « réutiliser sans réécrire » : le keyword choisi, l'étape garde son texte (Xray inchangé)
            kid = r.exact.get(normaliser(lie["keyword"]))
            if kid:
                x = {**x, "statut": "existant", **r._fiche(kid), "correspondance": "lié (texte Xray gardé)", "lie": True,
                     "arguments": list(lie.get("arguments") or []), "proches": []}
            else:  # keyword renommé ou supprimé depuis la décision : à retrancher
                x = {**x, "lien_casse": lie["keyword"]}
        out[e["id"]] = x
    return out


def _doublons_possibles(m: dict, inventaire: dict | None = None) -> list[dict]:
    """Étapes proches d'un keyword existant, sans décision : générer leur keyword créerait un doublon probable."""
    r = reutilisation(m, inventaire)
    vus, out = set(), []
    for e in m.get("contexte", []) + [x for s in m.get("scenarios", []) for x in s["etapes"]]:
        x = r[e["id"]]
        if x["statut"] == "proche" and e["texte"] not in vus:
            vus.add(e["texte"])
            out.append({"etape": e["id"], "texte": e["texte"], "keyword": x["proches"][0]["keyword"],
                        "fichier": x["proches"][0]["fichier"], "proches": x["proches"],
                        "jugement": x["jugement"] if x["proches"][0].get("juge") else None})
    return out


def refuser_doublons(m: dict, inventaire: dict | None = None) -> None:
    """Garde avant d'écrire la suite Robot : refuse tant qu'une étape proche d'un keyword existant n'est pas tranchée
    (reprendre le keyword, ou confirmer le nouveau keyword dans Test Design)."""
    d = _doublons_possibles(m, inventaire)
    if d:
        raise ValueError("Écriture refusée : " + " ; ".join(
            f"« {x['texte']} » " + (f"fait la même action que le keyword existant « {x['keyword']} » selon {x['jugement']['source']} "
                                    if x["jugement"] else f"ressemble au keyword existant « {x['keyword']} » ") + f"({x['fichier']})"
            for x in d[:5])
                         + ". Dans Test Design, reprendre le keyword existant ou confirmer qu'un nouveau keyword est nécessaire.")


# =========================================================================== contrôles et statistiques
def controles(m: dict) -> list[dict]:
    out = []

    def c(gravite, code, message, etape=""):
        out.append({"gravite": gravite, "code": code, "message": message, "etape": etape})
    if not m.get("scenarios"):
        c("haute", "vide", "Aucun scénario.")
    for s in m.get("scenarios", []):
        if not s["etapes"]:
            c("haute", "scenario_vide", f"Scénario « {s['nom']} » sans étape.")
            continue
        if not any(e.get("assertion") for e in s["etapes"]):
            c("haute", "assertion_manquante", f"Scénario « {s['nom']} » : aucun résultat vérifié (étape Alors / assertion).")
        for e in s["etapes"]:
            if litteral(e["texte"]):
                c("moyenne", "donnee_litterale", f"Donnée littérale dans « {e['texte']} » : la passer par le jeu de données.",
                  e["id"])
            if e.get("type_effectif", e["type"]) == "when" and not e.get("ecran"):
                c("basse", "ecran_non_relie", f"« {e['texte']} » n'est reliée à aucun écran de la carte.", e["id"])
    try:  # rapprochement avec le socle : un dépôt illisible ne masque pas les autres contrôles
        for d in _doublons_possibles(m):
            if d["jugement"]:
                c("moyenne", "keyword_proche", f"« {d['texte']} » fait la même action que le keyword existant « {d['keyword']} » "
                  f"({d['fichier']}) selon {d['jugement']['source']} : {d['jugement']['justification']} — le reprendre, ou "
                  "confirmer un nouveau keyword.", d["etape"])
            else:
                c("moyenne", "keyword_proche", f"« {d['texte']} » ressemble au keyword existant « {d['keyword']} » "
                  f"({d['fichier']}) : reprendre son libellé pour le réutiliser, ou confirmer un nouveau keyword.", d["etape"])
        rap = reutilisation(m)
        nj = len({e["texte"] for s in m.get("scenarios", []) for e in s["etapes"]
                  if rap[e["id"]]["statut"] == "à créer" and not rap[e["id"]].get("confirme") and not rap[e["id"]].get("jugement")})
        if nj:
            c("info", "keywords_a_juger", f"{nj} étape(s) sans keyword existant d'après les mots : faire vérifier par l'IA "
              "qu'aucun keyword du socle ne fait déjà la même action (synonyme, reformulation).")
        for s in m.get("scenarios", []):
            for e in s["etapes"]:
                if rap[e["id"]].get("lien_casse"):
                    c("haute", "keyword_lie_absent", f"« {e['texte']} » est liée au keyword « {rap[e['id']]['lien_casse']} », absent du "
                      "dépôt (renommé ou supprimé) : choisir un autre keyword ou confirmer un nouveau keyword.", e["id"])
    except Exception:  # noqa: BLE001
        pass
    if m.get("scenarios") and not any(s["type"] == "negatif" for s in m["scenarios"]):
        c("info", "branche_negative", "Aucune branche négative : en ajouter une pour couvrir les cas d'erreur.")
    if not m.get("jdd"):
        donnees = etapes_avec_donnees(m)
        if donnees:  # sans jeu de données, ${JDD} n'existe pas au run : « Variable '${JDD}' not found »
            c("haute", "jdd_requis", f"{len(donnees)} étape(s) utilisent des données (« {donnees[0]} »…) mais aucun jeu de données "
              "n'est associé : l'associer (Jeu de données, à gauche) avant de valider et de générer le script.")
        else:  # aucune étape ne lit de donnée (consultation) : rien ne manque, c'est une information
            c("info", "jdd_absent", "Aucun jeu de données associé : aucune étape n'en utilise (consultation).")
    nv = sum(1 for s in m.get("scenarios", []) for e in s["etapes"] if not e.get("valide"))
    if nv:
        c("info", "non_valide", f"{nv} étape(s) non validée(s).")
    ordre = {"haute": 0, "moyenne": 1, "basse": 2, "info": 3}
    return sorted(out, key=lambda x: ordre[x["gravite"]])


def etapes_avec_donnees(m: dict) -> list[str]:
    """Étapes qui consomment une donnée du jeu (champ renseigné depuis la Discovery, donnée liée dans l'éditeur, ou texte
    « … le jeu de données / la donnée … »)."""
    return [e["texte"] for s in m.get("scenarios", []) for e in s["etapes"]
            if e.get("jdd") or e.get("variable") or re.search(r"(?i)jeu de donn[ée]es|la donn[ée]e\b", e.get("texte", ""))]


def statistiques(m: dict) -> dict:
    principal = next((s for s in m.get("scenarios", []) if s["type"] == "principal"), None)
    etapes = [e for s in m.get("scenarios", []) for e in s["etapes"]]
    return {"etapes": len(principal["etapes"]) if principal else 0,
            "branches": sum(1 for s in m.get("scenarios", []) if s["type"] != "principal"),
            "assertions": sum(1 for e in etapes if e.get("assertion")),
            "etapes_validees": sum(1 for e in etapes if e.get("valide")), "etapes_total": len(etapes),
            "ecrans_relies": sum(1 for e in etapes if e.get("ecran"))}


# =========================================================================== génération Robot
def lignes_des_exemples(s: dict) -> list[dict]:
    """Lignes d'un Plan du Scénario dont le tableau d'exemples porte des colonnes de valeurs (« champ », « message »…) :
    [{colonne: valeur}]. Vide si le tableau ne fait que changer de jeu de données (colonne « jeu », voir jeux_des_exemples)."""
    lignes = [[c.strip() for c in l.strip().strip("|").split("|")] for l in s.get("exemples") or [] if l.strip().startswith("|")]
    if len(lignes) < 2 or {c.lower() for c in lignes[0]} & {"jeu", "jdd"}:
        return []
    return [dict(zip(lignes[0], l)) for l in lignes[1:] if len(l) == len(lignes[0])]


def jeux_des_exemples(s: dict) -> list[str]:
    """Jeux de données des variantes d'un Plan du Scénario : colonne « jeu » (ou « jdd ») du tableau d'exemples."""
    lignes = [[c.strip() for c in l.strip().strip("|").split("|")] for l in s.get("exemples") or [] if l.strip().startswith("|")]
    if len(lignes) < 2:
        return []
    entete = [c.lower() for c in lignes[0]]
    col = next((i for i, c in enumerate(entete) if c in ("jeu", "jdd", "jeu de données")), None)
    return [r[col].upper() for r in lignes[1:] if col is not None and col < len(r) and r[col]]


_SOCLE_TYPE = {"mobile": re.compile(r"AppiumLibrary|Open Application"),
               "web": re.compile(r"Library\s+(Browser|SeleniumLibrary)|Open Browser|New Browser|Navigateur", re.I)}


def _socle_du_type(kws: dict, type_app: str = "") -> dict:
    """Keywords du socle (Initialiser / Terminer Le Test…) définis dans plusieurs fichiers (socle web et socle mobile du
    même dépôt) : la définition retenue est celle du type de l'application, pas la première lue (ordre alphabétique).
    Sinon une suite Appium importerait le socle web et Robot ne saurait plus quel « Initialiser Le Test » appeler."""
    cles = [k for k in ("initialiserletest", "terminerletest", "finaliserletest", "cloturerletest", "fermerletest", "localiser")
            if k in kws and kws[k].get("doublons")]
    if not cles:
        return kws
    try:
        from atelier.generation import pom

        ta = type_app or pom._type_app()
    except Exception:  # noqa: BLE001
        ta = type_app
    motif = _SOCLE_TYPE.get("mobile" if ta in ("mobile", "web-selenium") else "web" if ta else "")
    if not motif:
        return kws
    out = dict(kws)
    for k in cles:
        fichiers = [kws[k]["fichier"]] + [str(d).rsplit(":", 1)[0] for d in kws[k]["doublons"]]
        for f in fichiers:
            try:
                texte = projet.safe_path(f).read_text("utf-8", errors="replace")
            except (OSError, ValueError):
                continue
            if motif.search(texte):
                out[k] = {**kws[k], "fichier": f}
                break
    return out


def generer_robot(m: dict, inventaire: dict | None = None, cible: str = "", type_app: str = "") -> dict:
    """Suite Robot qui suit les conventions : INITIALISATION (Initialiser Le Test + &{JDD_<NOM>}) puis
    les étapes BDD. Chaque étape est rapprochée d'un keyword existant du dépôt (réutilisation) ;
    sinon un keyword à implémenter est déclaré (il échoue explicitement, jamais en silence).
    Une suite par parcours métier (suites_parcours.py) : si le test appartient à un parcours qui a déjà sa suite,
    « ajout » est vrai et « contenu » est la suite existante complétée (rien n'y est réécrit) ; « ajoute » porte la
    partie nouvelle. cible : chemin imposé par l'appelant (aucun ajout : le fichier ne doit pas exister).
    type_app : mobile (AppiumLibrary) / web (Browser) / api, imposé par la technologie d'automatisation choisie
    (generation/technologies) ; vide = type de l'application active (comportement historique, sortie inchangée)."""
    from atelier.execution import depot_robot

    inv = inventaire if inventaire is not None else depot_robot.lire_depot()
    kws = _socle_du_type(inv["keywords"], type_app)
    rapprochement, confirmes = reutilisation(m, inv), set()  # mots, jugement d'une IA et décisions de l'automaticien
    a_creer, reutilises, resources, proches, ecran_de, etape_de = [], [], set(), {}, {}, {}
    lignes_tests = []
    from atelier.generation import conception

    # le tag est la clé du test Xray : celle créée à la publication du scénario, sinon la clé du scénario
    cle_xray = conception.cle_xray_du_scenario(m["cle"])
    for s in m["scenarios"]:
        # clé du test, puis les tags fonctionnels du Gherkin (fonctionnalité et scénario : smoke, e2e, consomme_donnee…) ;
        # les tags de provenance (« discovery ») ne décrivent pas le test et ne sont pas repris
        tags = list(dict.fromkeys([cle_xray or m["cle"]] + (["negatif"] if s["type"] == "negatif" else [])
                                  + [t for t in [*(m.get("tags") or []), *(s.get("tags") or [])] if t not in TAGS_PROVENANCE]))
        # variantes : un Plan du Scénario dont le tableau d'exemples a une colonne « jeu » donne un test Robot par ligne,
        # chacun avec son jeu de données (un test, une variante par donnée) ; sinon un seul test
        variantes = jeux_des_exemples(s) or [""]
        # plan de scénario à colonnes de valeurs (« <champ> », « <message> ») : un test par ligne, et UN keyword à argument
        # intégré par étape (« je vide le champ ${champ} »), jamais un keyword par valeur
        lignes_ex = lignes_des_exemples(s)
        corps = []
        ecran_courant = ""  # une étape sans écran se passe sur l'écran de l'étape précédente : sa page la reçoit
        for e in s["etapes"]:
            ecran_courant = e.get("ecran") or ecran_courant
            prefixe = MOTS_EN[e["type"]]
            x = rapprochement[e["id"]]
            nom_kw = re.sub(r"<(\w+)>", r"${\1}", e["texte"]) if lignes_ex else e["texte"]
            if x["statut"] == "existant":  # même nom, ou keyword à arguments intégrés : Robot résout l'appel tel quel
                reutilises.append(x["keyword"])
                resources.add(kws[x["id"]]["fichier"])
            elif nom_kw not in a_creer:
                a_creer.append(nom_kw)
                ecran_de[nom_kw] = e.get("ecran") or ecran_courant
                etape_de[nom_kw] = {"type": e["type"], "locator": e.get("locator") or "", "jdd": e.get("jdd") or "",
                                    "texte": nom_kw, **({"predefinie": e["predefinie"]} if e.get("predefinie") else {})}
                if x["proches"]:
                    proches[nom_kw] = x["proches"]
            if x.get("confirme"):
                confirmes.add(nom_kw)
            # keyword existant reconnu sous un nom un peu différent (« que je renseigne… » pour « je renseigne… ») : Robot
            # exige le nom exact, c'est donc le nom du dépôt qui est appelé (sauf keyword à arguments intégrés)
            _nr = lambda t: re.sub(r"[\s_]+", "", str(t or "")).casefold()
            autre_nom = x["statut"] == "existant" and x.get("keyword") and "${" not in x["keyword"] and _nr(x["keyword"]) != _nr(e["texte"])
            if x.get("lie") or x.get("correspondance") == "même étape (forme)" or autre_nom:
                # réutilisé sans réécrire (décision, ou même étape sous une autre forme : « je clique sur le lien X » =
                # « je touche « X » ») : le libellé du scénario reste visible, c'est le keyword du dépôt qui est appelé
                corps.append(f"    # Xray : {e['texte']}")
                corps.append(f"    {prefixe} {x['keyword']}" + "".join(f"    {a}" for a in x.get("arguments") or []))
                continue
            corps.append(f"    {prefixe} {e['texte']}")
        for jeu, ligne in ([(variantes[0], l) for l in lignes_ex] if lignes_ex else [(j, None) for j in variantes]):
            jdd_test = jeu or m.get("jdd") or ""
            if ligne:  # une ligne d'exemples : son nom dans le titre du test, ses valeurs dans les étapes
                jeu = next(iter(ligne.values()), "")
            lignes_tests += ["", f"{s['nom']} — {jeu}" if jeu else s["nom"],
                             *([f"    [Documentation]    {' '.join(str(s['documentation']).split())}"] if s.get("documentation") else []),
                             f"    [Tags]    {'    '.join(tags)}"]
            # bloc INITIALISATION de chaque test (convention) : avec le jeu de données s'il y en a un, sans argument sinon
            # (test de consultation) : sans lui, le navigateur du socle (headless, contexte) n'est pas ouvert proprement
            if jdd_test:  # valeurs {{gen:…}} du jeu : une valeur neuve pour CE test (generation/jeux_robot.py)
                lignes_tests.append(f"    &{{JDD_{jdd_test.upper()}}}=    Valeurs Fraiches    &{{JDD_{jdd_test.upper()}}}")
            lignes_tests.append(f"    Initialiser Le Test    &{{JDD_{jdd_test.upper()}}}" if jdd_test else "    Initialiser Le Test")
            lignes_tests += [re.sub(r"<(\w+)>", lambda mm: ligne.get(mm.group(1), mm.group(0)), l) for l in corps] if ligne else corps
    if "initialiserletest" in kws:
        resources.add(kws["initialiserletest"]["fichier"])
    else:
        a_creer.insert(0, "Initialiser Le Test")
    from atelier.generation import suites_parcours

    # la suite du parcours métier du test (existante : ajout), sinon tests/{application}/{module}/{scenario}.robot (réglable)
    choix = ({"chemin": cible.replace("\\", "/"), "ajout": False, "parcours": "", "raison": "Chemin choisi par l'appelant."} if cible
             else suites_parcours.cible(m, inv))
    cible = choix["chemin"]
    # Page Object Model, toujours : les keywords à implémenter vont dans la page de leur écran, jamais dans la suite
    from atelier.generation import pom

    a_ecrire = []
    for k in a_creer:
        doc = "À implémenter : aucun keyword du dépôt ne correspond."
        if k in proches:
            doc = (f"À implémenter (nouveau keyword confirmé ; proche de « {proches[k][0]['keyword']} »)." if k in confirmes
                   else f"Doublon probable de « {proches[k][0]['keyword']} » ({proches[k][0]['fichier']}) : le réutiliser.")
        a_ecrire.append({"nom": k, "doc": doc, "ecran": ecran_de.get(k, ""), "etape": etape_de.get(k),
                         "args": ["    [Arguments]    &{jdd}"] if k == "Initialiser Le Test" else []})
    fin = next((kws[k] for k in ("terminerletest", "finaliserletest", "cloturerletest", "fermerletest") if k in kws), None)
    if fin:  # Test Teardown du socle : capture si échec, fermeture propre (style professionnel)
        resources.add(fin["fichier"])
    socle = (kws.get("initialiserletest") or kws.get("localiser") or {}).get("fichier", "")
    prep = pom.preparer(a_ecrire, inv, cible, socle if str(socle).endswith(".resource") else "",
                        # étape sans écran : page du module, sinon du parcours — jamais nommée d'après le test
                        projet.slug(m.get("module") or (m.get("parcours") or "").split(":", 1)[-1] or m.get("titre") or m["cle"], 50, "general"),
                        type_app=type_app)
    imports = [f"Resource    {Path(os.path.relpath(projet.PROJECT_DIR / r, (projet.PROJECT_DIR / cible).parent)).as_posix()}"
               for r in sorted(resources | set(prep["imports"])) if r.endswith(".resource")]
    from atelier.generation import jeux_robot

    # suite qui lit un jeu de données : le loader du projet (lançable hors atelier) est importé, à côté de la suite
    avec_jeux = any("&{JDD_" in ligne for ligne in lignes_tests)
    racine = projet.racine_code()  # le loader et la suite sont écrits depuis la racine du code : même base pour le chemin relatif
    rel_jeux = os.path.relpath(racine / jeux_robot.CHEMIN, (racine / cible).parent).replace("\\", "/")
    lignes_jeux = [f"Library    {rel_jeux}", f"Variables    {rel_jeux}"] if avec_jeux else []
    texte = ["*** Settings ***",
             f"Documentation    {m.get('titre') or m['cle']} — généré depuis le scénario BDD {m['cle']} le "
             f"{datetime.now():%d/%m/%Y} (à relire). Page Object Model : les keywords sont dans les pages importées.",
             *imports, *lignes_jeux, *([f"Test Teardown    {fin['nom']}"] if fin else []), "", "*** Test Cases ***", *lignes_tests[1:]]
    out = {"chemin": cible, "contenu": "\n".join(texte).rstrip() + "\n", "keywords_reutilises": sorted(set(reutilises)),
           "keywords_a_creer": a_creer,
           "keywords_proches": [{"etape": k, "keyword": p[0]["keyword"], "fichier": p[0]["fichier"], "confirme": k in confirmes}
                                for k, p in proches.items()],
           "pages": prep["pages"], "pom": True,
           "parcours": choix["parcours"], "ajout": False, "raison_suite": choix["raison"], "cle_xray": cle_xray,
           "tag": cle_xray or m["cle"]}
    if type_app:  # technologie imposée : gardée pour une régénération à l'écriture (ecrire_generation)
        out["type_app"] = type_app
    if choix["ajout"]:  # la suite du parcours existe : on y ajoute le test, sans rien réécrire
        try:
            a = suites_parcours.ajouter(projet.lire_fichier(cible), out["contenu"])
            out.update(ajout=True, ajoute=out["contenu"], contenu=a["contenu"], tests_ajoutes=a["tests"])
        except FileExistsError as e:  # déjà dans la suite : mise à jour d'après le scénario sur demande explicite
            out["ajout_refuse"] = (f"{e} Pour le mettre à jour d'après son scénario BDD (les autres tests de la suite ne "
                                   "sont pas touchés) : remplacer=True.")
        except (ValueError, RuntimeError) as e:
            out["ajout_refuse"] = str(e)
    return out


def ecrire_generation(m: dict, g: dict, remplacer: bool = False, origine: str = "cursor") -> dict:
    """Écrit ce que generer_robot a préparé : la suite (création, ajout à la suite du parcours, ou remplacement) et
    les pages (Page Object Model), puis met la suite en revue.

    Une suite existante n'est jamais écrasée implicitement. Elle n'est remplacée que si l'appelant le demande
    (remplacer=True) ET qu'elle ne contient que ce test (régénération, ex. passage en Page Object Model) ; l'ancienne
    version est alors sauvegardée dans studio/remplaces/. Si elle contient d'autres tests, elle n'est jamais remplacée
    en entier : avec remplacer=True, seuls les cas du test (ceux qui portent son tag) y sont mis à jour d'après son
    scénario, les autres tests sont conservés ligne pour ligne ; refusé pour un scénario validé (maintenance)."""
    from atelier.execution import depot_robot
    from atelier.generation import pom, studio, suites_parcours

    refuser_doublons(m)  # étape proche d'un keyword existant : à trancher avant d'écrire
    from atelier.generation import projet_robot  # installation et CI du projet (requirements.txt, .gitlab-ci.yml)

    projet_robot.assurer()
    if "Valeurs Fraiches" in str(g.get("contenu") or ""):  # la suite lit un jeu : son loader est écrit à côté (hors atelier)
        from atelier.generation import jeux_robot

        jeux_robot.assurer()
        jeux_robot.assurer_secrets()  # noms et rôles des secrets, jamais de valeur
    if not m.get("jdd") and etapes_avec_donnees(m) and not any(jeux_des_exemples(s) for s in m.get("scenarios") or []):
        raise ValueError(f"Le test {m['cle']} utilise des données (« {etapes_avec_donnees(m)[0]} ») mais aucun jeu de données n'est "
                         "associé : le script échouerait au run (« Variable '${JDD}' not found »). Associer un jeu de données au "
                         "test BDD (Tests BDD › le test › Jeu de données), puis régénérer.")
    cible = g["chemin"]
    g["sauvegarde"] = ""
    if g.get("ajout_refuse") and remplacer and projet.safe_path(cible).exists():
        # le test est déjà dans la suite du parcours et son scénario a changé : seuls ses cas sont remplacés, les autres
        # tests de la suite restent tels quels. Un test validé ne se régénère pas : il passe par la maintenance.
        mt = m.get("maintenance") or {}
        en_maintenance = mt.get("cause") == "test" and mt.get("etat") != "resolu"  # maintenance ouverte : elle met le code à jour
        if m.get("statut") in ("validé", "valide") and not en_maintenance:
            raise PermissionError(f"Le scénario {m['cle']} est validé : son test ne se régénère pas. Passer par une demande de "
                                  "maintenance du test.")
        # préparé de nouveau à l'écriture : les pages (Page Object Model) tiennent compte de ce qui existe maintenant
        g = {**generer_robot(m, None, cible, g.get("type_app", "")), "structure": g.get("structure"),
             **({"technologie": g["technologie"]} if g.get("technologie") else {})}
        try:
            r = suites_parcours.remplacer(projet.lire_fichier(cible), g.get("ajoute") or g["contenu"], g.get("tag") or m["cle"])
        except ValueError:
            r = None  # aucun cas ne porte son tag : régénération entière ci-dessous (contrôlée comme avant)
        if r:
            dossier = studio._dossier() / "remplaces"
            dossier.mkdir(parents=True, exist_ok=True)
            copie = dossier / f"{datetime.now():%Y%m%d-%H%M%S}__{cible.replace('/', '__')}"
            copie.write_text(projet.lire_fichier(cible), "utf-8")
            g = {**g, "contenu": r["contenu"], "ajout": True, "tests_remplaces": r["remplaces"], "tests_ajoutes": r["tests"],
                 "sauvegarde": copie.relative_to(projet.PROJECT_DIR).as_posix()}
            g.pop("ajout_refuse", None)
    if g.get("ajout_refuse") and remplacer:
        # suite du parcours qui porte déjà ce test : la régénérer en entier à son chemin ; le contrôle ci-dessous ne la
        # remplace que si elle ne contient que ce test (sinon refus, comme avant)
        g = {**generer_robot(m, None, cible, g.get("type_app", "")), "structure": g.get("structure"),
             **({"technologie": g["technologie"]} if g.get("technologie") else {})}
    elif g.get("ajout_refuse"):
        raise FileExistsError(g["ajout_refuse"])
    existe = projet.safe_path(cible).exists()
    if existe and not g.get("ajout"):
        inv = depot_robot.lire_depot()
        cles = {m["cle"], g.get("cle_xray") or ""} - {""}
        autres = [t["nom"] for t in inv["tests"].values() if t["fichier"] == cible and not cles & set(t.get("tags") or [])]
        if autres:
            raise FileExistsError(f"{cible} existe et contient d'autres tests ({', '.join(autres[:4])}) : elle n'est pas remplacée. "
                                  "Choisir un autre chemin, ou rattacher le test au parcours métier de cette suite pour l'y ajouter.")
        if not remplacer:
            raise FileExistsError(f"Le test {m['cle']} existe déjà dans {cible} (généré avant). Pour le régénérer (Page Object "
                                  "Model compris) : remplacer=True (studio_generer_depuis_bdd), ou « Remplacer s'il existe » dans "
                                  "l'atelier ; l'ancienne version est sauvegardée.")
        dossier = studio._dossier() / "remplaces"
        dossier.mkdir(parents=True, exist_ok=True)
        copie = dossier / f"{datetime.now():%Y%m%d-%H%M%S}__{cible.replace('/', '__')}"
        copie.write_text(projet.lire_fichier(cible), "utf-8")
        g["sauvegarde"] = copie.relative_to(projet.PROJECT_DIR).as_posix()
    projet.ecrire_fichier(cible, g["contenu"], existe)  # ajout (contenu complété) ou remplacement autorisé ci-dessus
    g["pages_ecrites"] = pom.ecrire(g.get("pages") or [])
    studio.entrer_en_revue(cible, origine)  # validation humaine avant exécution
    g["ecrit"] = cible
    return g


def associer_module(cle: str, module: str) -> dict:
    """Module du scénario : range le test Robot (tests/{application}/{module}/) et le test Xray (dossier du module)."""
    m = _exiger(cle)
    m["module"] = module.strip()
    return sauver(m)


def associer_jdd(cle: str, jdd: str) -> dict:
    m = _exiger(cle)
    m["jdd"] = jdd.strip()
    return sauver(m)


def separer_scenarios(cle: str) -> list[str]:
    """Un test Xray Cucumber porte un seul scénario : un fichier BDD à plusieurs scénarios est découpé avant la
    publication. Le scénario principal garde la clé ; chaque autre scénario devient un BDD à part (clé « <clé>_<nom> »,
    mêmes module, jeu de données et contexte), et le test Robot qui lui correspond (même nom) prend sa clé en tag.
    Renvoie toutes les clés obtenues, la clé d'origine en premier."""
    m = _exiger(cle)
    if len(m.get("scenarios") or []) <= 1:
        return [cle]
    p = next((s for s in m["scenarios"] if s["type"] == "principal"), m["scenarios"][0])
    cles = [cle]
    for s in [x for x in m["scenarios"] if x is not p]:
        nouvelle = f"{cle}_{projet.slug(s['nom'], 40, 'scenario')}".upper()[:80]
        if charger(nouvelle):
            raise FileExistsError(f"Le scénario {nouvelle} existe déjà : découpage de {cle} arrêté.")
        n = {k: v for k, v in m.items() if k not in ("scenarios", "maj")}
        n.update(cle=nouvelle, titre=s["nom"], feature=s["nom"], scenarios=[s], source=f"séparé de {cle} (1 test Xray = 1 scénario)")
        sauver(n, auteur="découpage")
        _retaguer_test(cle, nouvelle, s["nom"])
        cles.append(nouvelle)
    m["scenarios"] = [p]
    sauver(m, auteur="découpage")
    return cles


def _retaguer_test(ancienne: str, nouvelle: str, nom_test: str) -> None:
    """Dans les suites Robot, le test nommé nom_test qui porte le tag « ancienne » le remplace par « nouvelle »."""
    from atelier.execution.depot_robot import lire_depot

    for rel in sorted({t["fichier"] for t in lire_depot()["tests"].values() if ancienne in (t.get("tags") or []) and t["nom"] == nom_test}):
        lignes = projet.lire_fichier(rel).split("\n")
        dans_le_test = False
        for n, ligne in enumerate(lignes):
            if ligne and not ligne[0].isspace():
                dans_le_test = ligne.strip() == nom_test
            elif dans_le_test and ligne.strip().startswith("[Tags]"):
                mots = re.split(r"(\s{2,}|\t)", ligne)
                lignes[n] = "".join(nouvelle if x == ancienne else x for x in mots)
                break
        projet.ecrire_fichier(rel, "\n".join(lignes), True)
