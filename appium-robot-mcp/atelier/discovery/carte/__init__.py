"""
Carte de l'application : un graphe d'écrans (nœuds) et de transitions (liens), par application.

Stockage dans le projet de tests (versionné, relu en MR) :
  app_map/<app>/app.yaml            identité, plateformes, build, langue, liste rouge, comptes
  app_map/<app>/ecrans/<id>.yaml    un fichier par écran : empreintes, états, éléments, locators
  app_map/<app>/transitions.yaml    actions qui mènent d'un écran à un autre, avec leur fiabilité
  app_map/<app>/vignettes/*.png     miniatures des écrans
  app_map/.app_courante             application active

Reconnaissance d'un écran (« empreinte ») :
  - éléments avec identifiant stable (resource-id, accessibility id, data-testid) ;
  - à défaut (Jetpack Compose sans testTag, SwiftUI sans identifier) : textes FIXES de l'interface
    (titres, libellés, boutons) et types d'éléments — montants, dates, numéros sont ignorés ;
  - activité Android ou motif d'URL web en complément.
La correspondance est approximative (similarité >= MAP_SEUIL_SIMILARITE) : un même écran avec un
message d'erreur reste reconnu, la variante est rangée dans ses « états ».
"""
from __future__ import annotations

from atelier.domain import yaml_rapide

import hashlib
import json
import heapq
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

from atelier.discovery.parsing import UIA_ID
from atelier.domain import projet

SEUIL = float(os.environ.get("MAP_SEUIL_SIMILARITE", "0.72"))
SEUIL_LIBELLES = 0.85  # reconnaissance par les seuls libellés (identifiants tous renommés) : plus exigeante
SEUIL_CROISE = float(os.environ.get("MAP_SEUIL_CROISE", "0.6"))  # même écran vu sur l'autre plateforme (iOS ↔ Android)
ID_PREFIX = ("id=", "accessibility_id=", "data-testid=", UIA_ID)  # UIA_ID : testTag Jetpack Compose
INTERACTIFS = ("champ", "bouton", "case", "lien", "liste", "element")

# Actions jamais touchées par l'exploration automatique (app bancaire) — ajustable par application.
LISTE_ROUGE_DEFAUT = [
    r"confirm", r"\bvalid", r"\bpayer\b", r"\bpaie", r"envoyer", r"\bsign", r"supprim", r"cl[oô]tur",
    r"r[ée]sili", r"d[ée]connex", r"d[ée]connecter", r"logout", r"transf[ée]r", r"acheter", r"souscri",
    r"accepter", r"effectuer", r"[ée]mettre", r"bloquer", r"opposition", r"commander", r"recharger",
]
DYN_RE = re.compile(r"\d[\d\s.,]*\d|•|\*{3}|@|\b(dh|mad|eur|usd)\b|€|\$|\d{1,2}[/:]\d{1,2}", re.I)


# =========================================================================== utilitaires
def _racine() -> Path:
    """Dossier de la carte dans le projet de tests (lu à l'appel)."""
    return projet.PROJECT_DIR / os.environ.get("APP_MAP_DIR", "app_map")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def slug(text: str, max_len: int = 40) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return text[:max_len] or "ecran"


def _load(p: Path, defaut):
    return yaml_rapide.lire(p, defaut)  # relu seulement s'il a changé : la carte est lue des centaines de fois par écran


def _dump(p: Path, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120), "utf-8")
    yaml_rapide.oublier(p)
    if p.name == "app.yaml":  # fiche de l'application : dépôts de code à relire
        from atelier.domain import projet

        projet.invalider_depots()


def est_dynamique(t: str) -> bool:
    return not t or len(t) > 40 or bool(DYN_RE.search(t))


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", str(t)).strip().casefold()


def motif_url(url: str) -> str:
    p = urlparse(url)
    path = re.sub(r"/(\d+|[0-9a-f]{8,}|[0-9a-f-]{36})(?=/|$)", "/:id", p.path or "/")
    return f"{p.netloc}{path}"


def similarite(a, b) -> float:
    A, B = set(a or []), set(b or [])
    return len(A & B) / len(A | B) if (A | B) else 0.0


def valeur_id(locator: str) -> str:
    """L'identifiant porté par un locator d'identifiant (« id=x », testTag Compose…)."""
    if locator.startswith(UIA_ID):
        return locator[len(UIA_ID):].rsplit('"', 1)[0]
    return locator.split("=", 1)[1]


def robustesse(locator: str) -> str:
    if locator.startswith(ID_PREFIX):
        return "robuste"
    if locator.startswith(("xpath=//*[@text", "text=", "css=body", "xpath=//hierarchy", "xpath=//")):
        return "fragile"
    return "correct"


# =========================================================================== applications
TYPES_APP = ("mobile", "web", "api")


def type_app(cfg: dict) -> str:
    """Type déclaré, sinon déduit des plateformes (applications créées avant l'existence du type)."""
    if cfg.get("type") in TYPES_APP:
        return cfg["type"]
    p = set(cfg.get("plateformes") or [])
    return "mobile" if p & {"android", "ios"} else "api" if p == {"api"} else "web"


def apps() -> list[dict]:
    if not _racine().exists():
        return []
    out = []
    for d in sorted(_racine().iterdir()):
        if (d / "app.yaml").exists():
            cfg = _load(d / "app.yaml", {})
            out.append({**cfg, "type": type_app(cfg), "slug": d.name, "nb_ecrans": len(list((d / "ecrans").glob("*.yaml")))})
    return out


def dupliquer_app(source: str, nom: str, avec_carte: bool = False) -> dict:
    """Nouvelle application à partir d'une autre : configuration complète (type, plateformes, packages / URL, liste
    rouge, classement des actions, rattachement Xray…) ; avec_carte : écrans et transitions copiés aussi (sinon la
    carte part vide). Les comptes de test ne sont jamais copiés."""
    import shutil

    d = _racine() / source
    if not source or "/" in source or source.startswith(".") or not (d / "app.yaml").exists():
        raise KeyError(f"Application « {source} » inconnue.")
    nom = (nom or "").strip()
    if not nom:
        raise ValueError("Nom de la nouvelle application obligatoire.")
    s = slug(nom)
    cible = _racine() / s
    if cible.exists():
        raise FileExistsError(f"L'application « {nom} » existe déjà.")
    if avec_carte:
        shutil.copytree(d, cible, ignore=shutil.ignore_patterns("comptes*", ".app_courante"))
    else:
        cible.mkdir(parents=True)
    cfg = _load(d / "app.yaml", {})
    cfg.update(nom=nom, cree=_now(), comptes=[], ecran_depart=cfg.get("ecran_depart", "") if avec_carte else "", etape_assistant=1,
               duplique_de=source)
    _dump(cible / "app.yaml", cfg)
    return {**cfg, "slug": s}


def archiver_app(s: str) -> dict:
    """« Suppression » d'une application : son dossier local (carte, écrans, comptes, liste rouge) est déplacé dans
    app_map/.archives/<slug>-<date>, restaurable. Rien n'est supprimé dans Xray ni Jira, ni dans le dépôt de tests."""
    import shutil
    from datetime import datetime as _dt

    d = _racine() / s
    if not s or "/" in s or s.startswith(".") or not (d / "app.yaml").exists():
        raise KeyError(f"Application « {s} » inconnue.")
    cible = _racine() / ".archives" / f"{s}-{_dt.now():%Y%m%d-%H%M%S}"
    cible.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(d), str(cible))
    courante = _racine() / ".app_courante"
    if courante.exists() and courante.read_text("utf-8").strip() == s:
        courante.unlink()
    return {"archive": cible.name, "active": app_courante()}


def archives_apps() -> list[dict]:
    a = _racine() / ".archives"
    return [{"archive": d.name, "nom": _load(d / "app.yaml", {}).get("nom", d.name)}
            for d in sorted(a.iterdir(), reverse=True) if (d / "app.yaml").exists()] if a.exists() else []


def restaurer_app(archive: str) -> dict:
    """Restaure une application archivée sous son slug d'origine (refus si une application de même slug existe)."""
    import re as _re
    import shutil

    src = _racine() / ".archives" / archive
    if "/" in archive or not (src / "app.yaml").exists():
        raise KeyError(f"Archive inconnue : {archive}")
    s = _re.sub(r"-\d{8}-\d{6}$", "", archive)
    if (_racine() / s).exists():
        raise FileExistsError(f"Une application « {s} » existe déjà : la renommer ou l'archiver d'abord.")
    shutil.move(str(src), str(_racine() / s))
    return config_app(s)


def app_courante() -> str | None:
    f = _racine() / ".app_courante"
    if f.exists() and (_racine() / f.read_text("utf-8").strip() / "app.yaml").exists():
        return f.read_text("utf-8").strip()
    lst = apps()
    return lst[0]["slug"] if lst else None


def choisir_app(s: str) -> dict:
    if not (_racine() / s / "app.yaml").exists():
        raise KeyError(f"Application « {s} » inconnue.")
    _racine().mkdir(parents=True, exist_ok=True)
    (_racine() / ".app_courante").write_text(s, "utf-8")
    from atelier.domain import projet

    projet.invalider_depots()  # autre application : autres dépôts de code
    return config_app(s)


def normaliser_dossier(d: str) -> str:
    """Chemin d'un dossier du Test Repository Xray : « /A/B » (racine « / »)."""
    d = "/" + "/".join(x.strip() for x in str(d or "").replace("\\", "/").split("/") if x.strip())
    return d


def normaliser_depot(d: dict | None) -> dict:
    """Dépôt du code des tests de l'application : dossier local (clone), GitLab (https), projet GitLab (groupe/chemin ou
    identifiant), branche cible des merge requests. Le jeton GitLab reste au niveau du projet (coffre / variable)."""
    d = dict(d or {})
    out = {"dossier": str(d.get("dossier") or "").strip(), "gitlab_url": str(d.get("gitlab_url") or "").strip().rstrip("/"),
           "gitlab_projet": str(d.get("gitlab_projet") or "").strip().strip("/"), "branche": str(d.get("branche") or "").strip()}
    if out["gitlab_url"] and not out["gitlab_url"].startswith("https://"):
        raise ValueError("URL GitLab de l'application : https:// attendu.")
    if out["branche"] and not re.fullmatch(r"[\w./-]{1,100}", out["branche"]):
        raise ValueError("Branche cible : lettres, chiffres, / . - _ seulement.")
    return {k: v for k, v in out.items() if v}


def normaliser_depots(l) -> list[dict]:
    """Dépôts de l'application, un par technologie ou famille (robot, uiautomator, espresso, xcuitest…) : chacun son
    dossier local et son GitLab. Une technologie ne peut appartenir qu'à un dépôt."""
    from atelier.generation import technologies

    connues = set(technologies.noms()) | {"robot"}
    out, vues = [], set()
    for d in l or []:
        x = normaliser_depot(d)
        techs = [str(t).strip() for t in (d.get("technologies") or []) if str(t).strip()]
        inconnues = [t for t in techs if t not in connues]
        if inconnues:
            raise ValueError(f"Technologie inconnue pour un dépôt : {', '.join(inconnues)} (connues : {', '.join(sorted(connues))}).")
        doublons = [t for t in techs if t in vues]
        if doublons:
            raise ValueError(f"Technologie déclarée dans deux dépôts : {', '.join(doublons)}.")
        vues |= set(techs)
        if x.get("dossier") or x.get("gitlab_url"):
            out.append({"technologies": techs, **x})
    return out


def normaliser_jira_projets(l) -> list[str]:
    """Projets Jira associés à l'application (clés en majuscules, sans doublon)."""
    cles = [str(x).strip().upper() for x in (l.split(",") if isinstance(l, str) else l or []) if str(x).strip()]
    mauvaises = [c for c in cles if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,19}", c)]
    if mauvaises:
        raise ValueError(f"Clé de projet Jira invalide : {', '.join(mauvaises)}.")
    return list(dict.fromkeys(cles))


def normaliser_tests_xray(tx: dict | None) -> dict:
    """Comment reconnaître les tests de l'application dans le projet Xray : dossiers du Test Repository
    (« dossiers », sous-dossiers compris), valeurs du champ Jira du mapping (« valeurs »), ou ancien format
    composant / libellé. Vide = tout le projet (repository dédié à une seule application)."""
    tx = tx or {}
    out = {}
    if "dossiers" in tx:
        out["dossiers"] = sorted({normaliser_dossier(d) for d in tx["dossiers"] or [] if str(d).strip()})
    if "valeurs" in tx:
        out["valeurs"] = [str(v).strip() for v in tx["valeurs"] or [] if str(v).strip()]
    if not out:
        out = {k: str(v).strip() for k, v in tx.items() if k in ("composant", "libelle") and str(v).strip()}
    return {k: v for k, v in out.items() if v}


def creer_app(nom: str, plateformes: list[str], android: dict | None = None, ios: dict | None = None,
              web: dict | None = None, build: str = "", langue: str = "fr",
              liste_rouge: list[str] | None = None, comptes: list[str] | None = None,
              projet_xray: str = "", tests_xray: dict | None = None, type_: str = "", api: dict | None = None) -> dict:
    """Application du projet de tests (un projet Xray peut en contenir plusieurs). projet_xray : clé du projet Xray
    de rattachement ; tests_xray : comment reconnaître ses tests dans ce projet ({"composant": ..., "libelle": ...})."""
    s = slug(nom)
    if (_racine() / s / "app.yaml").exists():
        raise FileExistsError(f"L'application « {nom} » existe déjà.")
    type_ = type_ or type_app({"plateformes": plateformes})
    if type_ not in TYPES_APP:
        raise ValueError("Type d'application : mobile, web ou api.")
    if type_ == "mobile":
        plateformes = [p for p in plateformes if p in ("android", "ios")]
        if not plateformes:
            raise ValueError("Application mobile : choisir Android et / ou iOS.")
        web = {}
    elif type_ == "web":
        plateformes, android, ios = ["web"], {}, {}
    else:
        plateformes, android, ios, web = ["api"], {}, {}, {}
        if not (api or {}).get("url"):
            raise ValueError("Application API : URL de base obligatoire.")
    cfg = {"nom": nom, "type": type_, "plateformes": plateformes, "android": android or {}, "ios": ios or {},
           "web": web or {}, "api": {k: v for k, v in (api or {}).items() if k in ("url", "openapi") and v}, "build": build, "langue": langue,
           "liste_rouge": {"textes": liste_rouge or LISTE_ROUGE_DEFAUT, "cles": []},
           "comptes": comptes or [], "ecran_depart": "", "etape_assistant": 1, "cree": _now(),
           "projet_xray": (projet_xray or "").strip().upper(),
           "tests_xray": normaliser_tests_xray(tests_xray)}
    _dump(_racine() / s / "app.yaml", cfg)
    choisir_app(s)
    return {**cfg, "slug": s}


def _dir(s: str | None = None) -> Path:
    s = s or app_courante()
    if not s:
        raise RuntimeError("Aucune application : crée-en une avec l'assistant « Nouvelle application ».")
    return _racine() / s


def config_app(s: str | None = None) -> dict:
    d = _dir(s)
    return {**_load(d / "app.yaml", {}), "slug": d.name}


def maj_app(s: str | None = None, **champs) -> dict:
    d = _dir(s)
    cfg = _load(d / "app.yaml", {})
    for k, v in champs.items():
        if v is not None:
            cfg[k] = v
    _dump(d / "app.yaml", cfg)
    return {**cfg, "slug": d.name}


# =========================================================================== écrans
def ecrans(s: str | None = None) -> list[dict]:
    return [_load(f, {}) for f in sorted((_dir(s) / "ecrans").glob("*.yaml"))]


def ecran(ref: str, s: str | None = None, liste: list[dict] | None = None) -> dict:
    """liste : écrans déjà lus (carte.ecrans()), pour chercher plusieurs écrans sans relire la carte à chaque fois."""
    if not str(ref or "").strip():  # une référence vide ne désigne pas « le premier écran sans nom »
        raise KeyError("Écran non précisé.")
    ref_n = _norm(ref)
    if liste is None and re.fullmatch(r"e_[0-9a-f]{6,}", str(ref)):  # identifiant : son seul fichier, pas toute la carte
        e = _load(_dir(s) / "ecrans" / f"{ref}.yaml", {})
        if e and e.get("id") == ref:
            return e
    for e in (ecrans(s) if liste is None else liste):
        if ref in (e.get("id"), e.get("nom")) or ref in (e.get("ids_fusionnes") or []) or ref_n in [_norm(a) for a in e.get("alias", [])] \
                or (e.get("nom") and _norm(e["nom"]) == ref_n):
            return e
    raise KeyError(f"Écran « {ref} » inconnu dans la carte.")


def _save_ecran(e: dict, s: str | None = None):
    e["maj"] = _now()
    _dump(_dir(s) / "ecrans" / f"{e['id']}.yaml", e)


def transitions(s: str | None = None) -> list[dict]:
    return _load(_dir(s) / "transitions.yaml", []) or []


def _save_transitions(ts: list, s: str | None = None):
    _dump(_dir(s) / "transitions.yaml", ts)


def signature(elements: list[dict], sans_ids: bool = False) -> list[str]:
    """Empreinte d'un écran : identifiants stables, à défaut libellés fixes. sans_ids : l'empreinte que l'écran avait
    AVANT d'avoir des identifiants de test (libellés seuls), pour le reconnaître quand ses testTag arrivent."""
    toks = set()
    for e in elements:
        locs = e.get("locators") or []
        idl = next((l for l in locs if l.startswith(ID_PREFIX)), None)
        ident = valeur_id(idl) if idl else ""
        if ident and not sans_ids and not est_dynamique(ident):
            toks.add("id:" + ident)
        elif e.get("libelle") and not est_dynamique(e["libelle"]):
            if sans_ids and ident and e["libelle"] == ident.split("/")[-1]:
                continue  # élément sans texte : son « libellé » n'est que son identifiant
            toks.add(f"{e.get('type', '?')}:{_norm(e['libelle'])}")
    return sorted(toks)


def libelle_technique(lib: str) -> bool:
    """Le « libellé » d'un élément sans texte est son identifiant (« tvLabel », « nav_host_fragment ») : pas un texte affiché."""
    lib = str(lib or "")
    return " " not in lib and bool(re.match(r"^[a-z]+[A-Z]\w*$|^[a-z0-9]+(_[a-z0-9]+)+$", lib))


def titre_probable(elements: list[dict]) -> str:
    textes = [e for e in elements if e.get("libelle") and not est_dynamique(e["libelle"])
              and len(e["libelle"]) >= 3 and e.get("type") in ("texte", "element") and not libelle_technique(e["libelle"])]
    fixes = [e for e in textes if not e.get("cliquable")]  # un lien (« Deviens client ») n'est pas le titre de l'écran
    textes = fixes or textes
    avec_pos = [e for e in textes if e.get("rect")]
    if avec_pos:
        return min(avec_pos, key=lambda e: (e["rect"][1], e["rect"][0]))["libelle"]
    return textes[0]["libelle"] if textes else ""


def _libelles_connus(e: dict, platform: str) -> list[str]:
    """Empreinte par libellés de l'écran cartographié : le reconnaître quand ses identifiants ont TOUS été renommés
    (vues classiques « package:id/x » remplacées par des testTag, ou testTag renommés par les développeurs)."""
    toks = set()
    for el in (e.get("elements") or {}).values():
        locs = (el.get("locators") or {}).get(platform) or []
        lib = el.get("libelle") or ""
        if not locs or not lib or est_dynamique(lib):
            continue
        if lib in {valeur_id(l).split("/")[-1] for l in locs if l.startswith(ID_PREFIX)}:
            continue  # élément sans texte : son « libellé » n'est que son identifiant
        toks.add(f"{el.get('type', '?')}:{_norm(lib)}")
    return sorted(toks)


def _id_court(locator: str) -> str:
    """Identifiant sans paquet (« com.x:id/btn_valider » → « btn_valider ») : un testID React Native / Flutter est
    souvent le même sur Android (resource-id) et sur iOS (accessibilityIdentifier)."""
    return _norm(valeur_id(locator).split("/")[-1]) if locator.startswith(ID_PREFIX) else ""


def _traits_croises(libelles: list[str], ids: list[str]) -> set:
    """Ce qui est commun à un écran quelle que soit la plateforme : ses libellés fixes, et ses identifiants de test
    (un identifiant qui n'est que le libellé, fréquent sur iOS, ne compte qu'une fois)."""
    libs = {_norm(x) for x in libelles if x and not est_dynamique(x) and len(_norm(x)) >= 2}
    return {"l:" + x for x in libs} | {"i:" + x for x in ids if x and x not in libs}


def _traits_observes(elements: list[dict]) -> set:
    return _traits_croises([e.get("libelle") or "" for e in elements],
                           [_id_court(l) for e in elements for l in (e.get("locators") or [])])


def _traits_connus(e: dict, platform: str) -> set:
    """Traits de l'écran cartographié tel qu'il est connu sur les AUTRES plateformes."""
    libs, ids = [], []
    for el in (e.get("elements") or {}).values():
        autres = [l for p, ls in (el.get("locators") or {}).items() if p != platform for l in (ls or [])]
        if not autres:
            continue
        libs.append(el.get("libelle") or "")
        ids += [_id_court(l) for l in autres]
    return _traits_croises(libs, ids)


def score_croise(elements: list[dict], e: dict, platform: str) -> float:
    """Ressemblance d'un écran observé sur une plateforme avec un écran connu seulement sur une autre : libellés et
    identifiants de test communs (une Discovery iOS retrouve les écrans de la Discovery Android au lieu d'en créer)."""
    a, b = _traits_observes(elements), _traits_connus(e, platform)
    commun = len(a & b)
    if commun < 3:  # trop peu pour affirmer que c'est le même écran
        return 0.0
    sc = commun / min(len(a), len(b))  # l'écran le plus petit (souvent l'iOS, plus dépouillé) est presque tout en commun
    titre = titre_probable(elements)
    if titre and e.get("titre") and _norm(titre) != _norm(e["titre"]):
        sc *= 0.6  # titres différents : deux formulaires qui se ressemblent ne sont pas le même écran
    return sc


SEUIL_STRUCTURE = 0.75  # même titre et mêmes identifiants : même écran, quelles que soient les données affichées
_CONTENEUR = re.compile(r"(?i)^(content|container|root|action_bar_root|nav_host_fragment\w*|toolbar|appbarlayout|"
                        r"collapsingtoolbar|scrollcontent|coordinator\w*|statusbarbackground|navigationbarbackground)$")


def _id_structure(locator: str) -> str:
    """Identifiant de test sans son paquet (« com.banque.app:id/btnSearch » -> « btnsearch »), ou vide : pas un
    identifiant, une valeur changeante, ou un conteneur que tous les écrans partagent."""
    if not locator.startswith(ID_PREFIX):
        return ""
    court = valeur_id(locator).split("/")[-1]
    return "" if est_dynamique(court) or _CONTENEUR.match(court) else _norm(court)


def ids_observes(elements: list[dict]) -> set:
    """Identifiants de test des éléments observés : la STRUCTURE de l'écran, indépendante de ce qu'il affiche."""
    return {i for e in (elements or []) for i in (_id_structure(l) for l in (e.get("locators") or [])) if i}


def ids_connus(e: dict, platform: str) -> set:
    """Identifiants de test que la carte connaît de cet écran sur la plateforme (toutes observations réunies)."""
    return {i for el in (e.get("elements") or {}).values() for i in (_id_structure(l) for l in ((el.get("locators") or {}).get(platform) or [])) if i}


INCLUSION_MEME_URL = 0.75  # web : part des éléments du plus petit relevé retrouvés dans l'autre, à la même adresse


def meme_structure(a: set, b: set) -> float:
    """Ressemblance de deux écrans par leurs identifiants : part commune (0 à 1), ou 0 quand il y en a trop peu pour
    conclure. Un écran vu avec moins d'éléments (liste vide, zone repliée) est reconnu s'il est presque entièrement
    contenu dans l'écran connu et en couvre l'essentiel."""
    if len(a) < 3 or len(b) < 3:
        return 0.0
    commun = len(a & b)
    j = commun / len(a | b)
    if j >= SEUIL_STRUCTURE:
        return j
    return SEUIL_STRUCTURE if commun / len(a) >= 0.85 and commun / len(b) >= 0.6 else j


def _sans_texte_porte(toks: list[str]) -> list[str]:
    """En Compose, le libellé d'un bouton est un nœud texte enfant : il apparaît deux fois (« bouton:valider » et
    « texte:valider »), une seule fois dans une vue classique. On ne garde que l'élément qui le porte."""
    portes = {t.split(":", 1)[1] for t in toks if not t.startswith("texte:")}
    return [t for t in toks if not (t.startswith("texte:") and t.split(":", 1)[1] in portes)]


def _nommer_d_apres_le_profil(e: dict, platform: str, contexte: str, s: str | None = None, elements: list | None = None) -> None:
    """Nouvel écran qui correspond à un écran attendu du profil de l'application (même adresse, même activité, ou même
    titre) : il prend son nom métier et son module (provenance « profil ») — plus de renommage à la main. Un nom déjà
    porté par un autre écran n'est pas repris (la reconnaissance tranchera)."""
    try:
        from atelier.discovery import profil

        x = profil.ecran_attendu(contexte, e.get("titre") or "", platform, s, elements)
        if x and not any(o.get("nom") == slug(x["nom"]) for o in ecrans(s)):
            e.update(nom=slug(x["nom"]), module=x.get("module") or e.get("module") or "", provenance_nom="profil")
    except Exception:  # noqa: BLE001 — profil illisible : l'écran reste à nommer, comme avant
        pass


def reconnaitre(sig: list[str], platform: str, contexte: str = "", elements: list | None = None,
                s: str | None = None):
    best, score = None, 0.0
    obs_locs = {l for e in (elements or []) for l in (e.get("locators") or [])}
    libelles = signature(elements, sans_ids=True) if elements else sig  # l'écran tel qu'il était sans identifiants
    portes, titre = _sans_texte_porte(libelles), titre_probable(elements or [])
    obs_ids = ids_observes(elements or [])
    for e in ecrans(s):
        p = (e.get("plateformes") or {}).get(platform)
        if p and p.get("signature"):
            if platform == "web" and contexte and p.get("contexte") and p["contexte"] != contexte:
                continue
            connues = [p["signature"]] + [st["signature"] for st in e.get("etats", []) if st.get("plateforme") == platform]
            sc = max(similarite(x, c) for x in (sig, libelles) for c in connues)
            if sc < SEUIL and len(libelles) >= 3:  # identifiants renommés : mêmes libellés et même titre
                meme_titre = not titre or not e.get("titre") or _norm(titre) == _norm(e["titre"])
                sl = similarite(portes, _sans_texte_porte(_libelles_connus(e, platform))) if meme_titre else 0.0
                if meme_titre and sl >= SEUIL_LIBELLES:
                    sc = sl
            if sc < SEUIL and platform == "web" and contexte and p.get("contexte") == contexte and elements:
                # même adresse : la même page vue plus haut ou plus bas (seuls les éléments visibles sont relevés, et le
                # titre lu est le premier visible) — un défilement ne crée pas un second écran
                obs_cles = {x.get("key") for x in elements if x.get("key")}
                connues_cles = set((e.get("elements") or {}).keys())
                petit = min(len(obs_cles), len(connues_cles))
                if petit >= 5 and len(obs_cles & connues_cles) / petit >= INCLUSION_MEME_URL:
                    sc = max(sc, SEUIL)
            if sc < SEUIL and titre and e.get("titre") and _norm(titre) == _norm(e["titre"]):
                # même titre et mêmes identifiants de test : le même écran avec d'autres DONNÉES (résultats d'une
                # recherche, liste remplie ou vide, valeur saisie) — jamais un second écran
                st = meme_structure(obs_ids, ids_connus(e, platform))
                if st >= SEUIL_STRUCTURE:
                    sc = max(sc, st)
        else:  # écran importé sans empreinte : on compare les locators connus
            connus = {l for el in (e.get("elements") or {}).values() for l in (el.get("locators", {}).get(platform) or [])}
            sc = (len(connus & obs_locs) / len(connus)) * 0.9 if connus else 0.0
            if platform in ("android", "ios") and elements and any(x != platform for x in (e.get("plateformes") or {})):
                croise = score_croise(elements, e, platform)  # connu sur l'autre plateforme mobile : même écran ?
                if croise >= SEUIL_CROISE:
                    sc = max(sc, SEUIL + (1 - SEUIL) * (croise - SEUIL_CROISE) / (1 - SEUIL_CROISE))
        if sc > score:
            best, score = e, sc
    return (best, score) if score >= SEUIL else (None, score)


def _cle_connue(els: dict, x: dict, platform: str, pris: set, unique: bool = True) -> str | None:
    """Clé de l'élément déjà cartographié que cet élément observé désigne, quand son identifiant de test vient d'arriver
    (ou a changé de nom) : même type et un locator en commun (texte, position relative au libellé…). Les scénarios, les
    keywords et les liens du Knowledge Graph passent par la clé : elle ne doit pas changer avec le locator."""
    locs = set(x.get("locators") or [])
    ids = [valeur_id(l).split("/")[-1] for l in locs if l.startswith(ID_PREFIX)]
    if not ids:
        return None
    libres = {k: el for k, el in els.items() if k not in pris and el.get("type") == x.get("type")
              and (el.get("locators") or {}).get(platform)}
    for k, el in libres.items():
        if locs & set(el["locators"][platform]):
            return k
    # rien en commun (vue classique devenue composant Compose : le texte n'est plus porté par le même nœud) : le même
    # libellé visible, s'il ne désigne qu'un seul élément de ce type de part et d'autre
    lib = x.get("libelle") or ""
    if unique and lib and not est_dynamique(lib) and lib not in ids:
        memes = [k for k, el in libres.items() if _norm(el.get("libelle") or "") == _norm(lib)]
        if len(memes) == 1:
            return memes[0]
    return None


def _cle_autre_plateforme(els: dict, x: dict, platform: str, pris: set) -> str | None:
    """Clé de l'élément déjà connu sur l'autre plateforme que cet élément désigne : même identifiant de test, sinon
    même type et même libellé, s'il est le seul de part et d'autre. Les locators des deux plateformes partagent alors
    la même clé métier (&{LOC_<ECRAN>_ANDROID} et &{LOC_<ECRAN>_IOS} ont les mêmes clés)."""
    libres = {k: el for k, el in els.items() if k not in pris and not (el.get("locators") or {}).get(platform)
              and any(p != platform for p in (el.get("locators") or {}))}
    if not libres:
        return None
    ids = {_id_court(l) for l in x.get("locators") or []} - {""}
    if ids:
        memes = [k for k, el in libres.items() if ids & {_id_court(l) for p, ls in el["locators"].items() for l in ls or []}]
        if len(memes) == 1:
            return memes[0]
    lib = _norm(x.get("libelle") or "")
    if lib and not est_dynamique(lib):
        memes = [k for k, el in libres.items() if _norm(el.get("libelle") or "") == lib
                 and (el.get("type") == x.get("type") or {el.get("type"), x.get("type")} <= {"bouton", "element", "lien"})]
        if len(memes) == 1:
            return memes[0]
    return None


_TEXTE_LOCATOR = re.compile(r"""@text\s*=\s*['"]([^'"]+)['"]""")
_TEXTE_LOCATOR_LARGE = re.compile(r"""(?:@text\s*=\s*|text\(\s*|@text\s*,\s*)['"]([^'"]+)['"]""")


def _marquer_si_variable(e: dict, entry: dict, platform: str) -> bool:
    """Un élément identifié (resource-id) dont le TEXTE change d'une observation à l'autre porte une donnée (prénom du
    client connecté, solde, date), pas un libellé : ses locators par texte sont retirés (aucune donnée personnelle gardée
    dans la carte), il n'a plus de libellé et ne peut plus servir de titre d'écran."""
    locs = entry["locators"].get(platform) or []
    textes = {m.group(1) for l in locs for m in [_TEXTE_LOCATOR.search(l)] if m and not l.startswith(ID_PREFIX)}
    if len(textes) < 2 or not any(l.startswith(ID_PREFIX) for l in locs):
        return False
    entry["locators"][platform] = [l for l in locs if not _TEXTE_LOCATOR.search(l) or l.startswith(ID_PREFIX)]
    anciens = {entry.get("libelle") or ""} | textes
    entry.update(libelle="", variable=True)
    marques = {_norm(x) for x in anciens if x} | {x.casefold() for x in anciens if x}

    def purger(x):  # l'empreinte de reconnaissance (« texte:<libellé> ») ne garde pas la donnée non plus
        if isinstance(x, dict):
            for v in x.values():
                purger(v)
        elif isinstance(x, list):
            x[:] = [v for v in x if not (isinstance(v, str) and any(m and m in v.casefold() for m in marques))]
            for v in x:
                purger(v)
    for champ in ("plateformes", "etats"):
        purger(e.get(champ))
    if e.get("titre") in anciens:
        e["titre"] = ""  # recalculé sur les seuls libellés fixes
        e["titre"] = titre_probable([{"libelle": x.get("libelle"), "type": x.get("type"), "rect": None}
                                     for x in (e.get("elements") or {}).values() if x.get("libelle") and not x.get("variable")])
    return True


def nettoyer_textes_variables(s: str | None = None) -> dict:
    """Passe sur toute la carte : éléments à texte variable (données) nettoyés, titres d'écran recalculés sans eux."""
    n_el, n_titres = 0, 0
    for e in ecrans(s):
        titre = e.get("titre")
        touche = False
        for el in (e.get("elements") or {}).values():
            for plat in list((el.get("locators") or {}).keys()):
                if _marquer_si_variable(e, el, plat):
                    n_el += 1
                    touche = True
        if touche:
            n_titres += e.get("titre") != titre
            _save_ecran(e, s)
    return {"elements": n_el, "titres_corriges": n_titres}


_SYSTEME_LIB = re.compile(r"^(Notification\b|Signal\b|Sonnerie\b|Bluetooth\b|Batterie\b|Wi-?Fi\b|\d+G\b|Mode avion|Ne pas déranger|"
                          r"Utiliser la saisie vocale|Paramètres des thèmes|Ouvrir le menu des fonctionnalités|Presse-papiers|"
                          r"Traduction|Emoji|Effacer|Maj\b|Espace\b|Entrée\b)", re.I)
_SYSTEME_LOC = re.compile(r"systemui|inputmethod|android:id/(inputArea|navigationBarBackground|statusBarBackground)|notification_icon|status_bar", re.I)


def retirer_interface_systeme(s: str | None = None) -> dict:
    """Passe sur la carte existante : éléments de l'interface du téléphone enregistrés avec l'écran (barre d'état,
    notifications, touches du clavier) retirés — ils ne font pas partie de l'application testée."""
    n_el, n_ecrans = 0, 0
    for e in ecrans(s):
        avant = n_el
        for k, el in list((e.get("elements") or {}).items()):
            lib = str(el.get("libelle") or "")
            locs = [l for ls in (el.get("locators") or {}).values() for l in ls or []]
            touche_clavier = len(lib) == 1 and el.get("type") == "bouton"
            if _SYSTEME_LIB.match(lib) or touche_clavier or any(_SYSTEME_LOC.search(l) for l in locs) \
                    or k.startswith(("bouton_drip_notification", "image_drip_notification")):
                del e["elements"][k]
                n_el += 1
        if n_el > avant:
            if _SYSTEME_LIB.match(str(e.get("titre") or "")):
                e["titre"] = titre_probable([{"libelle": x.get("libelle"), "type": x.get("type"), "rect": None}
                                             for x in (e.get("elements") or {}).values() if x.get("libelle") and not x.get("variable")])
            _save_ecran(e, s)
            n_ecrans += 1
    return {"elements": n_el, "ecrans": n_ecrans}


def retirer_donnees_probables(s: str | None = None) -> dict:
    """Passe sur la carte existante : textes qui sont des données (parsing.donnee_probable : noms, libellés bancaires en
    capitales) retirés, comme pour une nouvelle observation."""
    from atelier.discovery.parsing import donnee_probable

    vus = set()
    for e in ecrans(s):
        for el in (e.get("elements") or {}).values():
            for t in [el.get("libelle") or ""] + [m.group(1) for ls in (el.get("locators") or {}).values() for l in ls or []
                                                   for m in [_TEXTE_LOCATOR.search(l)] if m]:
                if donnee_probable(t):
                    vus.add(t)
    return {**retirer_textes(sorted(vus), s), "textes": len(vus)}


def retirer_textes(valeurs: list[str], s: str | None = None) -> dict:
    """Retire de la carte des données personnelles vues à l'écran (prénom du client connecté, noms des profils mémorisés) :
    un élément repéré seulement par ce texte est supprimé ; un élément identifié garde son identifiant, perd le texte. Les
    valeurs sont passées à l'appel et ne sont écrites nulle part."""
    vals = [v.casefold() for v in valeurs if v and len(v.strip()) >= 3]
    touche = lambda t: any(v in str(t or "").casefold() for v in vals)  # noqa: E731
    n_el, n_ecrans = 0, 0
    for e in ecrans(s):
        avant = n_el
        for k, el in list((e.get("elements") or {}).items()):
            locs_plats = el.get("locators") or {}
            if not touche(el.get("libelle")) and not any(touche(l) for ls in locs_plats.values() for l in ls or []):
                continue
            restants = {p: [l for l in ls or [] if not touche(l)] for p, ls in locs_plats.items()}
            if not any(l.startswith(ID_PREFIX) for ls in restants.values() for l in ls):
                del e["elements"][k]
            else:
                el.update(locators=restants, libelle="" if touche(el.get("libelle")) else el.get("libelle", ""), variable=True)
            n_el += 1
        if touche(e.get("titre")):
            e["titre"] = titre_probable([{"libelle": x.get("libelle"), "type": x.get("type"), "rect": None}
                                         for x in (e.get("elements") or {}).values() if x.get("libelle") and not x.get("variable")])
            n_el += 1

        def purger(x):  # empreintes de reconnaissance (« texte:<libellé> ») et historique des états
            nonlocal n_el
            if isinstance(x, dict):
                for v in x.values():
                    purger(v)
            elif isinstance(x, list):
                avant_l = len(x)
                x[:] = [v for v in x if not (isinstance(v, str) and touche(v))]
                n_el += avant_l - len(x)
                for v in x:
                    purger(v)
        for champ in ("plateformes", "etats", "changements"):
            purger(e.get(champ))
        if n_el != avant:
            n_ecrans += 1
            _save_ecran(e, s)
    return {"elements": n_el, "ecrans": n_ecrans}


def _fusion_elements(e: dict, elements: list[dict], platform: str, s: str | None = None):
    els = e.setdefault("elements", {})
    gardes = [x for x in elements if x.get("type") in INTERACTIFS
              or (x.get("libelle") and not est_dynamique(x["libelle"]))][:80]
    pris = {x["key"] for x in gardes if x["key"] in els}
    nb: dict = {}
    for x in gardes:
        c = (x.get("type"), _norm(x.get("libelle") or ""))
        nb[c] = nb.get(c, 0) + 1
    for x in gardes:
        k = x["key"]
        retrouve = None
        if k not in els:  # identifiant de test arrivé ou renommé : l'élément déjà connu garde sa clé métier
            retrouve = _cle_connue(els, x, platform, pris, nb[(x.get("type"), _norm(x.get("libelle") or ""))] == 1)
            if not retrouve and nb[(x.get("type"), _norm(x.get("libelle") or ""))] == 1:
                croise = _cle_autre_plateforme(els, x, platform, pris)  # même élément vu sur l'autre plateforme
                if croise:
                    x["key"] = k = croise
            k = x["key"] = retrouve or k
        pris.add(k)
        entry = els.setdefault(k, {"type": x.get("type"), "libelle": "" if est_dynamique(x.get("libelle", "")) else x.get("libelle", ""),
                                   "locators": {}})
        anciens = entry["locators"].get(platform) or []
        nouveaux = [l for l in x.get("locators", []) if l not in anciens]
        a_id = any(l.startswith(ID_PREFIX) for l in anciens)
        ids_nouveaux = [l for l in nouveaux if l.startswith(ID_PREFIX)]
        disparus = [l for l in anciens if l.startswith(ID_PREFIX) and l not in x.get("locators", [])] if retrouve and ids_nouveaux else []
        if disparus:  # l'identifiant a été renommé : l'ancien n'existe plus dans l'application, il ne reste pas en secours
            anciens = [l for l in anciens if l not in disparus]
            e.setdefault("changements", []).append({"type": "identifiant_remplace", "plateforme": platform, "cle": k,
                                                    "ancien": disparus[0], "locator": ids_nouveaux[0],
                                                    "build": config_app(s).get("build", ""), "date": _now()})
        if ids_nouveaux and anciens and not a_id:  # un tag est apparu : on monte en gamme
            e.setdefault("changements", []).append({"type": "amelioration", "plateforme": platform, "cle": k,
                                                    "locator": ids_nouveaux[0], "build": config_app(s).get("build", ""),
                                                    "date": _now()})
        fusion = ids_nouveaux + [l for l in anciens if l.startswith(ID_PREFIX)] + \
            [l for l in anciens if not l.startswith(ID_PREFIX)] + [l for l in nouveaux if not l.startswith(ID_PREFIX)]
        entry["locators"][platform] = list(dict.fromkeys(fusion))[:4]
        _marquer_si_variable(e, entry, platform)
        if x.get("classe"):  # classe native (Button, EditText, ComposeView…) : sélecteurs UI Automator / Espresso
            entry.setdefault("classes", {})[platform] = x["classe"]


def observer(elements: list[dict], platform: str, contexte: str = "", build: str = "",
             vignette_cb=None, test_key: str | None = None, s: str | None = None) -> dict:
    """Reconnaît (ou crée) l'écran correspondant aux éléments observés et met la carte à jour."""
    sig = signature(elements)
    e, score = reconnaitre(sig, platform, contexte, elements, s)
    nouveau = e is None
    if nouveau:
        eid = "e_" + hashlib.sha1(("|".join(sig) + platform + contexte).encode()).hexdigest()[:8]
        e = {"id": eid, "nom": "", "module": "", "alias": [], "titre": titre_probable(elements),
             "plateformes": {}, "elements": {}, "etats": [], "changements": [], "utilise_par": [],
             "essayes": {}, "cree": _now()}
        score = 1.0
        _nommer_d_apres_le_profil(e, platform, contexte, s, elements)
    if not nouveau and platform not in (e.get("plateformes") or {}) and e.get("plateformes"):
        e.setdefault("changements", []).append({"type": "rapprochement_plateforme", "plateforme": platform,
                                                "depuis": sorted(e["plateformes"]), "score": round(score, 2), "date": _now()})
    p = e.setdefault("plateformes", {}).setdefault(platform, {})
    arrives = sorted(t for t in set(sig) - set(p.get("signature") or []) if t.startswith("id:"))
    if not p.get("signature"):
        p["signature"] = sig
    elif arrives and max(similarite(sig, c) for c in [p["signature"]] + [
            st["signature"] for st in e.get("etats", []) if st.get("plateforme") == platform]) < SEUIL:
        # des identifiants de test sont arrivés ou ont été renommés (testTag, accessibilityIdentifier, data-testid) :
        # même écran, reconnu par ses libellés ; son empreinte passe aux nouveaux identifiants, sans doublon ni état parasite
        e.setdefault("changements", []).append({"type": "identifiants", "plateforme": platform, "ajoutes": arrives[:30],
                                                "build": build, "date": _now()})
        p["signature"] = sig
    elif score < 0.999:
        ajoutes = sorted(set(sig) - set(p["signature"]))
        retires = sorted(set(p["signature"]) - set(sig))
        if build and p.get("vu_build") and build != p["vu_build"] and (ajoutes or retires):
            e.setdefault("changements", []).append({"type": "build", "build": build, "plateforme": platform,
                                                    "ajoutes": ajoutes[:30], "retires": retires[:30], "date": _now()})
            e["a_revoir"] = True
            p["signature"] = sig
        elif score < 0.9 and len(e.get("etats", [])) < 6 and not any(
                similarite(sig, st["signature"]) > 0.9 for st in e.get("etats", []) if st.get("plateforme") == platform):
            e.setdefault("etats", []).append({"nom": f"etat_{len(e.get('etats', [])) + 1}", "plateforme": platform,
                                              "signature": sig})
    p["contexte"] = contexte or p.get("contexte", "")
    p["vu_build"] = build or p.get("vu_build", "")
    p["vu_le"] = _now()
    if not e.get("titre"):
        e["titre"] = titre_probable(elements)
    _fusion_elements(e, elements, platform, s)
    if test_key and test_key not in e.setdefault("utilise_par", []):
        e["utilise_par"].append(test_key)
    if vignette_cb and not p.get("vignette"):
        try:
            png = vignette_cb()
            if png:
                nom = f"{e['id']}_{platform}.png"
                (_dir(s) / "vignettes").mkdir(parents=True, exist_ok=True)
                (_dir(s) / "vignettes" / nom).write_bytes(png)
                p["vignette"] = nom
        except Exception:
            pass
    _save_ecran(e, s)
    return {"id": e["id"], "nom": e.get("nom", ""), "titre": e.get("titre", ""), "nouveau": nouveau,
            "score": round(score, 2), "plateforme": platform}


_ID_DANS_LOCATOR = re.compile(r"""(?:resource-id\s*=\s*['"]|(?<![\w-])id=|:id/)([^'"\]\s|]+)""")
_DESC_DANS_LOCATOR = re.compile(r"""(?:content-desc\s*=\s*['"]|accessibility_id=|@name\s*=\s*['"]|@label\s*=\s*['"])([^'"\]|]+)""")


def identites_locator(locator: str) -> set[str]:
    """Ce qui désigne l'élément dans un locator, quelle que soit sa forme : « id=com.x:id/btn », « xpath=//*[@resource-id=
    "com.x:id/btn"] » et « //*[contains(@resource-id,"btn")] | … » parlent du même élément. Identifiants courts
    (« btn »), descriptions d'accessibilité et textes exacts ; minuscules."""
    loc = str(locator or "")
    out = {m.split("/")[-1].casefold() for m in _ID_DANS_LOCATOR.findall(loc) if m}
    if loc.startswith(UIA_ID):
        out.add(valeur_id(loc).split("/")[-1].casefold())
    out |= {"desc:" + _norm(m) for m in _DESC_DANS_LOCATOR.findall(loc) if m}
    out |= {"texte:" + _norm(m) for m in _TEXTE_LOCATOR_LARGE.findall(loc) if m}
    return {x for x in out if x and x not in ("desc:", "texte:")}


def cle_pour_locator(eid: str, locator: str, platform: str, s: str | None = None) -> str:
    """Clé de l'élément de l'écran que ce locator désigne : chaîne identique d'abord, sinon même identifiant, même
    description d'accessibilité ou même texte (un test écrit un XPath là où la carte garde « id=… »)."""
    try:
        elements = ecran(eid, s).get("elements") or {}
    except KeyError:
        return ""
    locator = re.sub(r"\s*>>\s*nth=-?\d+\s*$", "", locator or "")  # « … >> nth=0 » désigne le même élément que « … »
    for k, el in elements.items():
        if locator in (el.get("locators", {}).get(platform) or []):
            return k
    cherche = identites_locator(locator)
    if not cherche:
        return ""
    meilleur, score = "", 0
    for k, el in elements.items():
        ids = set().union(*[identites_locator(l) for l in (el.get("locators", {}).get(platform) or [])] or [set()])
        lib = _norm(el.get("libelle") or "")
        if lib:
            ids |= {"texte:" + lib, "desc:" + lib}
        commun = cherche & ids
        # un identifiant vaut plus qu'un texte ; à égalité, l'élément interactif plutôt que son conteneur
        n = sum(3 if ":" not in c else 1 for c in commun) * 10 + (el.get("type") in ("bouton", "lien", "champ", "case", "onglet"))
        if commun and n > score:
            meilleur, score = k, n
    return meilleur


# =========================================================================== transitions
def _tid(de, vers, platform, action) -> str:
    base = f"{de}|{vers}|{platform}|{action.get('type')}|{action.get('cle') or action.get('locator') or action.get('url', '')}"
    return "t_" + hashlib.sha1(base.encode()).hexdigest()[:8]


def enregistrer_transition(de: str, vers: str, platform: str, action: dict, ok: bool = True,
                           duree_ms: int | None = None, source: str = "observation", s: str | None = None,
                           test_key: str | None = None):
    """Transition observée. test_key : le test (clé Xray) qui l'a traversée pendant un run cartographié — la couverture
    comportementale (MBT) en déduit ce qui est exécuté, et validé si ce test passe."""
    if de == vers:
        return None
    action = {k: v for k, v in action.items() if k in ("type", "cle", "locator", "libelle", "direction", "url")}
    tid = _tid(de, vers, platform, action)
    ts = transitions(s)
    t = next((x for x in ts if x["id"] == tid), None)
    if not t and action.get("cle"):  # même élément entre les mêmes écrans, enregistré jadis par son locator : la même transition
        t = next((x for x in ts if x["de"] == de and x["vers"] == vers and x.get("plateforme") == platform
                  and (x.get("action") or {}).get("cle") == action["cle"] and (x.get("action") or {}).get("type") == action.get("type")), None)
    if not t:
        t = {"id": tid, "de": de, "vers": vers, "plateforme": platform, "action": action, "essais": 0,
             "reussites": 0, "duree_ms": 0, "interdite": False, "source": source, "cree": _now()}
        ts.append(t)
    t["essais"] += 1
    t["reussites"] += 1 if ok else 0
    if duree_ms:
        t["duree_ms"] = int((t["duree_ms"] * (t["essais"] - 1) + duree_ms) / t["essais"])
    if test_key and test_key not in t.setdefault("tests", []):
        t["tests"].append(test_key)
    if action.get("libelle") and source in ("tnr", "kotlin"):
        t["action"]["libelle"] = action["libelle"]  # l'étape métier du dernier run (remplace un ancien libellé technique)
    elif action.get("libelle") and not t["action"].get("libelle"):
        t["action"]["libelle"] = action["libelle"]
    _save_transitions(ts, s)
    return t


def _f_touches(s: str | None = None) -> Path:
    return _dir(s) / "touches.json"


def touches(s: str | None = None) -> dict:
    """{écran: {clé d'élément ou identité: {type, n, tests, libelle}}} : éléments réellement manipulés par un test ou une
    session, que l'écran ait changé ou non. Complète les transitions (qui ne gardent que les changements d'écran)."""
    import json

    try:
        return json.loads(_f_touches(s).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def enregistrer_touche(eid: str, platform: str, cle: str = "", locator: str = "", type_: str = "tap", libelle: str = "",
                       test_key: str | None = None, s: str | None = None) -> dict | None:
    """Un élément de l'écran a été manipulé (toucher, saisie). Désigné par sa clé de la carte, sinon par l'identité de son
    locator (jamais un texte : il peut porter une donnée). Rien n'est gardé de la valeur saisie."""
    import json

    ref = cle or next(iter(sorted(i for i in identites_locator(locator) if ":" not in i)), "")
    if not eid or not ref:
        return None
    d = touches(s)
    x = d.setdefault(eid, {}).setdefault(ref, {"type": type_, "n": 0, "tests": [], "libelle": "", "plateforme": platform})
    x["n"] += 1
    if libelle and not x.get("libelle"):
        x["libelle"] = libelle[:120]
    if test_key and test_key not in x["tests"] and len(x["tests"]) < 80:
        x["tests"].append(test_key)
    f = _f_touches(s)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, f)
    return x


def fusionner_transitions_doublons(s: str | None = None) -> int:
    """Passe sur la carte existante : deux transitions entre les mêmes écrans par le MÊME élément (l'une enregistrée par
    son locator, l'autre par sa clé) n'en font qu'une — essais additionnés, tests réunis, libellé le plus récent."""
    ts = transitions(s)
    gardees: dict = {}
    out, n = [], 0
    for t in sorted(ts, key=lambda x: x.get("cree", "")):
        a = t.get("action") or {}
        k = (t["de"], t["vers"], t.get("plateforme"), a.get("type"), a.get("cle")) if a.get("cle") else None
        g = gardees.get(k) if k else None
        if g is None:
            if k:
                gardees[k] = t
            out.append(t)
            continue
        g["essais"] = g.get("essais", 0) + t.get("essais", 0)
        g["reussites"] = g.get("reussites", 0) + t.get("reussites", 0)
        g["tests"] = list(dict.fromkeys((g.get("tests") or []) + (t.get("tests") or [])))
        if a.get("libelle"):
            g["action"]["libelle"] = a["libelle"]
        n += 1
    if n:
        _save_transitions(out, s)
    return n


def relier_transitions_aux_elements(s: str | None = None) -> dict:
    """Passe sur la carte existante : chaque transition dont l'action n'a pas de clé d'élément est rapprochée de l'élément
    de son écran de départ (cle_pour_locator), et ses touches sont notées. {reliees, sans_element}."""
    ts = transitions(s)
    reliees = sans = 0
    for t in ts:
        a = t.get("action") or {}
        if a.get("cle") or not a.get("locator") or "${" in str(a.get("locator")):
            sans += 0 if a.get("cle") else 1
            continue
        k = cle_pour_locator(t["de"], a["locator"], t.get("plateforme") or "android", s)
        if k:
            a["cle"] = k
            reliees += 1
        else:
            sans += 1
    if reliees:
        _save_transitions(ts, s)
    return {"reliees": reliees, "sans_element": sans, "transitions": len(ts)}


def noter(tid: str, ok: bool, s: str | None = None):
    ts = transitions(s)
    for t in ts:
        if t["id"] == tid:
            t["essais"] += 1
            t["reussites"] += 1 if ok else 0
    _save_transitions(ts, s)


def marquer_essaye(eid: str, platform: str, cle: str, s: str | None = None):
    e = ecran(eid, s)
    lst = e.setdefault("essayes", {}).setdefault(platform, [])
    if cle not in lst:
        lst.append(cle)
        _save_ecran(e, s)


def actions_depuis(eid: str, platform: str, s: str | None = None) -> set:
    faits = {t["action"].get("cle") or t["action"].get("locator") for t in transitions(s)
             if t["de"] == eid and t["plateforme"] == platform}
    try:
        faits |= set((ecran(eid, s).get("essayes") or {}).get(platform, []))
    except KeyError:
        pass
    return faits


def chemin(depuis: str, vers: str, platform: str, s: str | None = None, sans_retours: bool = False) -> list[dict] | None:
    """Chemin le plus fiable (Dijkstra pondéré par le taux d'échec des transitions). sans_retours : sans retour arrière
    (son arrivée dépend de l'historique : depuis un écran commun à plusieurs parcours, comme l'OTP, il ramène là d'où l'on
    vient) : pour un chemin rejoué depuis l'ouverture de l'application, jamais un enchaînement de parcours différents."""
    if depuis == vers:
        return []
    adj: dict = {}
    for t in transitions(s):
        if t["plateforme"] != platform or t.get("interdite") or t["action"].get("type") in ("type_text", "type_on_keypad")                 or (sans_retours and t["action"].get("type") == "press_back"):
            continue
        fiab = t["reussites"] / max(t["essais"], 1)
        adj.setdefault(t["de"], []).append((1 + 4 * (1 - fiab), t))
    dist, pile, prec = {depuis: 0.0}, [(0.0, depuis)], {}
    while pile:
        d, n = heapq.heappop(pile)
        if n == vers:
            break
        if d > dist.get(n, 1e9):
            continue
        for w, t in adj.get(n, []):
            nd = d + w
            if nd < dist.get(t["vers"], 1e9):
                dist[t["vers"]], prec[t["vers"]] = nd, t
                heapq.heappush(pile, (nd, t["vers"]))
    if vers not in prec:
        return None
    out, n = [], vers
    while n != depuis:
        out.append(prec[n])
        n = prec[n]["de"]
    return list(reversed(out))


# =========================================================================== édition
def ecran_nomme(nom: str, sauf: str = "", s: str | None = None) -> dict | None:
    """Autre écran portant déjà ce nom métier (renommer vers ce nom fusionnerait les deux)."""
    n = slug(nom)
    try:
        exclu = ecran(sauf, s)["id"] if sauf else ""
    except Exception:  # noqa: BLE001 — écran inconnu : aucun à exclure
        exclu = ""
    return next((x for x in ecrans(s) if x.get("nom") == n and x["id"] != exclu), None)


def renommer(eid: str, nom: str, module: str | None = None, alias: list | None = None, s: str | None = None) -> dict:
    """Donne un nom métier. Si le nom existe déjà (ex. même écran vu sur iOS), les deux sont fusionnés."""
    nom = slug(nom)
    e = ecran(eid, s)
    autre = next((x for x in ecrans(s) if x.get("nom") == nom and x["id"] != e["id"]), None)
    if autre:
        return fusionner(e["id"], autre["id"], s)
    ancien = e.get("nom") or e["id"]
    e["nom"] = nom
    if module is not None:
        e["module"] = module
    if alias is not None:
        e["alias"] = alias
    if e.get("nom") and ancien not in (e["id"], nom):  # l'ancien nom reste connu : sa page dans le code se retrouve
        e["anciens_noms"] = sorted(set(e.get("anciens_noms") or []) | {ancien})
    _save_ecran(e, s)
    _suivre_renommage(ancien, nom, s)
    _reporter_nom_dans_les_scenarios(e["id"], [ancien], s)
    return e


def _reporter_nom_dans_les_scenarios(eid: str, anciens: list[str], s: str | None = None):
    """Le nouveau nom d'un écran se lit aussi dans les scénarios BDD et dans le graphe (plus lisible qu'un titre de page ou
    un identifiant). Sans effet pour une application qui n'est pas l'application courante."""
    if s is not None and s != app_courante():
        return
    try:
        from atelier.generation import parcours_bdd

        # le graphe, lui, relit seul le fichier de l'écran modifié (lecture ciblée) : rien à vider ici
        parcours_bdd.aligner_noms_ecrans([eid], anciens)
    except Exception as ex:  # noqa: BLE001 — la carte reste utilisable ; l'écart est signalé, pas masqué
        import warnings

        warnings.warn(f"Nom de l'écran « {eid} » non reporté dans les scénarios : {ex}", stacklevel=2)


def _suivre_renommage(ancien: str, nouveau: str, s: str | None = None, fusion: tuple | None = None):
    """Les liens déclarés dans le Knowledge Graph (exigence « réalisé par » écran, règles…) et les décisions de corrélation
    suivent l'écran renommé ou fusionné : l'identifiant de la carte est stable, celui du graphe porte le nom."""
    if s is not None and s != app_courante():
        return
    try:
        from atelier.domain import declarations

        declarations.renommer_ecran(ancien, nouveau)
        if fusion:
            from atelier.discovery import correlation

            correlation.migrer_ecran(*fusion)
    except Exception as ex:  # noqa: BLE001 — la carte reste utilisable ; l'écart est signalé, pas masqué
        import warnings

        warnings.warn(f"Liens de l'écran « {ancien} » non reportés sur « {nouveau} » : {ex}", stacklevel=2)


def doublons_d_ecrans(s: str | None = None) -> list[dict]:
    """Groupes d'écrans de la carte qui sont le MÊME écran vu avec des données différentes : même titre et mêmes
    identifiants de test (la règle de « reconnaitre »). Pour chaque groupe : l'écran à garder (nommé, sinon le plus
    utilisé par les tests, sinon le plus ancien) et ceux à y fusionner. Lecture seule."""
    par_titre: dict = {}
    for e in ecrans(s):
        if e.get("titre"):
            par_titre.setdefault(_norm(e["titre"]), []).append(e)
    groupes = []
    for es in par_titre.values():
        restants = sorted(es, key=lambda e: (not e.get("nom"), -len(e.get("utilise_par") or []), e.get("cree") or ""))
        while restants:
            tete, autres = restants[0], restants[1:]
            memes = []
            for plat in (tete.get("plateformes") or {}):
                a = ids_connus(tete, plat)
                memes += [x for x in autres if x not in memes and plat in (x.get("plateformes") or {})
                          and max(meme_structure(a, ids_connus(x, plat)), meme_structure(ids_connus(x, plat), a)) >= SEUIL_STRUCTURE]
            if memes:
                groupes.append({"titre": tete.get("titre"), "garder": tete["id"], "nom": tete.get("nom") or "",
                                "fusionner": [x["id"] for x in memes], "tests": len({t for x in [tete] + memes for t in x.get("utilise_par") or []})})
            restants = [x for x in autres if x not in memes]
    return sorted(groupes, key=lambda g: -len(g["fusionner"]))


SEUIL_VISUEL = 6  # distance de Hamming (sur 64) entre empreintes d'image ; constat SimpleQA : même écran 0 à 3,
#                   connexion complète / connexion avec utilisateur mémorisé 10 (écrans différents, jamais confondus)
_EMPREINTES: dict = {}


def empreinte_vignette(eid: str, plat: str = "android", s: str | None = None) -> int | None:
    """Empreinte perceptive (dHash 64 bits) de la miniature d'un écran, sans la barre d'état ; None sans miniature ou
    sans Pillow (la comparaison visuelle est alors simplement absente)."""
    f = _dir(s) / "vignettes" / f"{eid}_{plat}.png"
    try:
        cle = (str(f), f.stat().st_mtime)
    except OSError:
        return None
    if cle not in _EMPREINTES:  # gardée aussi sur disque : un redémarrage ne recalcule pas les 60 images
        disque = _empreintes_disque(s)
        connue = disque.get(f.name)
        if connue and connue[0] == cle[1]:
            _EMPREINTES[cle] = connue[1]
            return connue[1]
    if cle not in _EMPREINTES:
        try:
            from PIL import Image  # facultatif : présent avec les dépendances de capture ; sinon pas de comparaison visuelle
        except ImportError:
            return None
        try:
            im = Image.open(f).convert("L")
            w, h = im.size
            im = im.crop((0, int(h * 0.05), w, h)).resize((9, 8))
            px = list(im.getdata())
            bits = 0
            for y in range(8):
                for x in range(8):
                    bits = (bits << 1) | (px[y * 9 + x] > px[y * 9 + x + 1])
            _EMPREINTES[cle] = bits
            _empreintes_disque(s)[f.name] = [cle[1], bits]
            _sauver_empreintes(s)
        except Exception:  # noqa: BLE001 — image illisible
            _EMPREINTES[cle] = None
    return _EMPREINTES[cle]


_DISQUE: dict = {}


def _empreintes_disque(s: str | None = None) -> dict:
    """{nom de la miniature: [date du fichier, empreinte]} gardé dans vignettes/.mini/empreintes.json."""
    f = _dir(s) / "vignettes" / ".mini" / "empreintes.json"
    if str(f) not in _DISQUE:
        try:
            _DISQUE[str(f)] = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            _DISQUE[str(f)] = {}
    return _DISQUE[str(f)]


def _sauver_empreintes(s: str | None = None):
    f = _dir(s) / "vignettes" / ".mini" / "empreintes.json"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(_empreintes_disque(s)), "utf-8")
    except OSError:  # écriture impossible : l'empreinte reste en mémoire
        pass


def doublons_visuels(s: str | None = None) -> list[dict]:
    """Écrans de même titre dont les miniatures sont presque identiques, alors que leurs identifiants diffèrent (capture
    pendant un chargement, sous une animation) : le même écran relevé deux fois. Proposés, jamais fusionnés d'office :
    {titre, garder, fusionner, distances}. L'écran gardé : nommé, sinon le plus riche (le plus d'éléments)."""
    par_titre: dict = {}
    for e in ecrans(s):
        if e.get("titre"):
            par_titre.setdefault(_norm(e["titre"]), []).append(e)
    out = []
    for es in par_titre.values():
        if len(es) < 2:
            continue
        restants = sorted(es, key=lambda e: (not e.get("nom"), -len(e.get("elements") or {}), e.get("cree") or ""))
        while restants:
            tete, autres = restants[0], restants[1:]
            memes, dist = [], {}
            for plat in (tete.get("plateformes") or {}):
                a = empreinte_vignette(tete["id"], plat, s)
                if a is None:
                    continue
                for x in autres:
                    b = empreinte_vignette(x["id"], plat, s) if plat in (x.get("plateformes") or {}) else None
                    if b is not None and x not in memes and bin(a ^ b).count("1") <= SEUIL_VISUEL:
                        memes.append(x)
                        dist[x["id"]] = bin(a ^ b).count("1")
            if memes:
                out.append({"titre": tete.get("titre"), "garder": tete["id"], "nom": tete.get("nom") or "",
                            "fusionner": [x["id"] for x in memes], "distances": dist, "visuel": True,
                            "tests": len({t for x in [tete] + memes for t in x.get("utilise_par") or []})})
            restants = [x for x in autres if x not in memes]
    return out


def fusionner(source: str, cible: str, s: str | None = None) -> dict:
    a, b = ecran(source, s), ecran(cible, s)
    for plat, p in (a.get("plateformes") or {}).items():
        if plat not in b.setdefault("plateformes", {}):
            b["plateformes"][plat] = p
        elif p.get("signature"):
            b.setdefault("etats", []).append({"nom": f"etat_{len(b.get('etats', [])) + 1}", "plateforme": plat,
                                              "signature": p["signature"]})
    for k, el in (a.get("elements") or {}).items():
        dest = b.setdefault("elements", {}).setdefault(k, {"type": el.get("type"), "libelle": el.get("libelle"), "locators": {}})
        for plat, locs in (el.get("locators") or {}).items():
            dest["locators"][plat] = list(dict.fromkeys((dest["locators"].get(plat) or []) + locs))[:4]
    for champ in ("etats", "changements"):
        b.setdefault(champ, []).extend(a.get(champ, []))
    b["utilise_par"] = sorted(set(b.get("utilise_par", [])) | set(a.get("utilise_par", [])))
    b["alias"] = sorted(set(b.get("alias", [])) | set(a.get("alias", [])) | ({a["nom"]} if a.get("nom") else set()))
    # identifiants absorbés : un scénario BDD ou un déroulé qui cite l'ancien écran le retrouve
    b["ids_fusionnes"] = sorted(set(b.get("ids_fusionnes", [])) | set(a.get("ids_fusionnes", [])) | {a["id"]})
    _save_ecran(b, s)
    ts = []
    for t in transitions(s):
        t["de"] = cible if t["de"] == source else t["de"]
        t["vers"] = cible if t["vers"] == source else t["vers"]
        if t["de"] != t["vers"] and not any(x["id"] == t["id"] for x in ts):
            ts.append(t)
    _save_transitions(ts, s)
    (_dir(s) / "ecrans" / f"{a['id']}.yaml").unlink(missing_ok=True)
    _suivre_renommage(a.get("nom") or a["id"], b.get("nom") or b["id"], s, fusion=(a["id"], b["id"]))
    _reporter_nom_dans_les_scenarios(b["id"], [a.get("nom") or "", a.get("titre") or "", a["id"]], s)
    return b


# =========================================================================== traces des runs cartographiés
TRACES_GARDEES = 3  # par test : les plus récentes


def _f_traces(s: str | None = None) -> Path:
    return _dir(s) / "traces.json"


def traces(s: str | None = None) -> dict:
    """{test: [trace la plus récente d'abord]} ; trace = {date, nom, statut, etapes, rupture}. Une étape : passage (de, ecran,
    action), saisie (ecran, donnee = référence de variable), verification (ecran, verification, cible) ; avec sa phase
    (préambule / corps) et son étape métier."""
    import json

    f = _f_traces(s)
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else {}
    except (OSError, ValueError):
        return {}


def enregistrer_trace(test_key: str, nom: str, statut: str, etapes: list[dict], rupture: dict | None = None,
                      s: str | None = None, structure: bool = False) -> dict:
    """structure=True : les phases des étapes viennent de la structure du test (Setup et Given = préambule, corps,
    Teardown = clôture) ; seules ces traces font foi pour dire quels écrans appartiennent au parcours."""
    import json

    cle = test_key or nom
    if not cle:
        return {}
    t = traces(s)
    tr = {"date": _now(), "nom": nom, "statut": statut, "etapes": etapes[:400], **({"rupture": rupture} if rupture else {}),
          **({"phases": "structure"} if structure else {})}
    t[cle] = ([tr] + (t.get(cle) or []))[:TRACES_GARDEES]
    f = _f_traces(s)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(t, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, f)
    return tr


def purger_transitions_anciennes(s: str | None = None) -> int:
    """Transitions enregistrées par un run avant que l'action réelle ne soit lue (locator « ${…} », aucun test retenu) :
    retirées quand une transition récente relie déjà les deux mêmes écrans (sinon gardées : c'est la seule preuve)."""
    ts = transitions(s)
    recentes = {(t["de"], t["vers"]) for t in ts if t.get("tests")}
    garde = [t for t in ts if not ("${" in str(t["action"].get("locator", "")) and not t.get("tests") and (t["de"], t["vers"]) in recentes)]
    if len(garde) != len(ts):
        _save_transitions(garde, s)
    return len(ts) - len(garde)


def fusionner_doublons_observes(appliquer: bool = False, seuil: float = 0.6, s: str | None = None) -> list[dict]:
    """Deux écrans OBSERVÉS de même titre (non vide), même plateforme et empreintes voisines : le même écran enregistré
    deux fois (variante d'état, retour d'un autre chemin). appliquer=True : le plus ancien absorbe l'autre."""
    out = []
    obs = sorted([e for e in ecrans(s) if not e.get("importe_de") and (e.get("titre") or "").strip()], key=lambda e: e.get("cree") or "")
    pris = set()
    for i, a in enumerate(obs):
        if a["id"] in pris:
            continue
        for b in obs[i + 1:]:
            if b["id"] in pris or _norm(a["titre"]) != _norm(b["titre"]):
                continue
            plats = set(a.get("plateformes") or {}) & set(b.get("plateformes") or {})
            sim = max((similarite((a["plateformes"][p] or {}).get("signature"), (b["plateformes"][p] or {}).get("signature")) for p in plats), default=0)
            if sim >= seuil:
                out.append({"garde": a["id"], "absorbe": b["id"], "titre": a["titre"], "similarite": round(sim, 2)})
                pris.add(b["id"])
                if appliquer:
                    fusionner(b["id"], a["id"], s)
    return out


def _identites(e: dict) -> set[str]:
    from atelier.discovery.connaissance import identifiant_locator

    out = set()
    for el in (e.get("elements") or {}).values():
        if el.get("variable"):
            continue
        for locs in (el.get("locators") or {}).values():
            for l in locs or []:
                i = identifiant_locator(str(l))
                if i.startswith(("rid:", "acc:")):
                    out.add(i.split("|", 1)[0])
    return out


def rapprocher_importes(appliquer: bool = False, seuil: int = 6, s: str | None = None) -> dict:
    """Écran IMPORTÉ d'un fichier de locators du dépôt (nom métier, jamais vu sur l'appareil) ↔ écran OBSERVÉ pendant un
    run cartographié ou une Discovery (signature réelle, transitions) : c'est souvent le même écran en double, et le
    modèle d'un parcours montre alors l'importé isolé (impasse, jamais atteint) à côté de l'observé mal nommé.
    Rapprochement par les identités d'éléments communes (resource-id, accessibility id), sans les conteneurs génériques
    présents sur plus d'un quart des écrans. Net (≥ seuil communs, deux fois plus que le 2e candidat, un pour un) :
    appliquer=True fusionne — l'écran observé garde sa signature et ses transitions, prend le nom métier et le fichier
    d'origine de l'importé. Le reste est proposé, jamais fusionné d'office. {fusions, propositions}"""
    tous = ecrans(s)
    ids = {e["id"]: _identites(e) for e in tous}
    freq: dict = {}
    for v in ids.values():
        for i in v:
            freq[i] = freq.get(i, 0) + 1
    generiques = {i for i, n in freq.items() if n > max(3, len(tous) // 4)}
    imp = [e for e in tous if e.get("importe_de")]
    obs = [e for e in tous if not e.get("importe_de")]
    candidats = []
    for o in obs:
        oi = ids[o["id"]] - generiques
        notes = sorted(((len(oi & (ids[x["id"]] - generiques)), x) for x in imp), key=lambda t: -t[0])
        notes = [n for n in notes if n[0]]
        if not notes:
            continue
        (n1, i1), n2 = notes[0], (notes[1][0] if len(notes) > 1 else 0)
        candidats.append({"observe": o, "importe": i1, "communs": n1, "second": n2, "net": n1 >= seuil and n1 >= 2 * n2})
    # un pour un : un écran importé ne va qu'à l'observé qui lui ressemble le plus
    meilleur: dict = {}
    for c in sorted(candidats, key=lambda c: -c["communs"]):
        meilleur.setdefault(c["importe"]["id"], c)
    fusions, propositions = [], []
    for c in candidats:
        o, i = c["observe"], c["importe"]
        ligne = {"observe": o["id"], "observe_nom": o.get("nom") or "", "observe_titre": o.get("titre") or "", "importe": i["id"],
                 "importe_nom": i.get("nom") or i["id"], "communs": c["communs"], "second": c["second"]}
        if c["net"] and meilleur[i["id"]] is c:
            fusions.append(ligne)
        else:
            propositions.append(ligne)
    if appliquer:
        for f in fusions:
            i = ecran(f["importe"], s)
            fusionner(i["id"], f["observe"], s)  # l'observé reste (signature, transitions), l'importé y est absorbé
            o = ecran(f["observe"], s)
            ancien = o.get("nom") or o["id"]
            o.update(nom=i.get("nom") or o.get("nom"), importe_de=i.get("importe_de"), module=o.get("module") or i.get("module", ""))
            _save_ecran(o, s)
            if ancien != o["nom"]:
                _suivre_renommage(ancien, o["nom"], s)
    return {"fusions": fusions, "propositions": propositions}


def supprimer_ecran(eid: str, s: str | None = None):
    e = ecran(eid, s)
    (_dir(s) / "ecrans" / f"{e['id']}.yaml").unlink(missing_ok=True)
    _save_transitions([t for t in transitions(s) if e["id"] not in (t["de"], t["vers"])], s)


def maj_transition(tid: str, interdite: bool | None = None, supprimer: bool = False, s: str | None = None):
    ts = transitions(s)
    if supprimer:
        ts = [t for t in ts if t["id"] != tid]
    else:
        for t in ts:
            if t["id"] == tid and interdite is not None:
                t["interdite"] = interdite
    _save_transitions(ts, s)


def definir_locators(eid: str, cle: str, platform: str, locators: list[str], s: str | None = None) -> dict:
    e = ecran(eid, s)
    el = e.setdefault("elements", {}).setdefault(cle, {"type": "element", "libelle": "", "locators": {}})
    el["locators"][platform] = locators[:4]
    _save_ecran(e, s)
    return el


def marquer_revu(eid: str, s: str | None = None):
    e = ecran(eid, s)
    e["a_revoir"] = False
    _save_ecran(e, s)


def interdit(element: dict, s: str | None = None) -> bool:
    lr = config_app(s).get("liste_rouge") or {}
    txt = f"{element.get('key', '')} {element.get('libelle', '')}"
    return element.get("key") in (lr.get("cles") or []) or \
        any(re.search(m, txt, re.I) for m in (lr.get("textes") or LISTE_ROUGE_DEFAUT))


def proposer_noms(s: str | None = None) -> list[dict]:
    noms = {e.get("nom") for e in ecrans(s) if e.get("nom")}
    out = []
    for e in ecrans(s):
        if e.get("nom"):
            continue
        base = slug(e.get("titre") or "") if e.get("titre") else ""
        if not base:
            ctx = next((p.get("contexte") for p in (e.get("plateformes") or {}).values() if p.get("contexte")), "")
            dernier = re.split(r"[/.]", ctx.rstrip("/").split("/")[-1].rsplit(".", 1)[0] if "/" in ctx else ctx.split(".")[-1])[-1]
            base = slug(dernier) if ctx else e["id"]
        prop, n = base, 2
        while prop in noms:
            prop, n = f"{base}_{n}", n + 1
        noms.add(prop)
        out.append({"id": e["id"], "titre": e.get("titre", ""), "proposition": prop})
    return out


# =========================================================================== vues et rapports
def graphe(s: str | None = None) -> dict:
    cfg = config_app(s)
    nodes = []
    for e in ecrans(s):
        sans_id = sum(1 for el in (e.get("elements") or {}).values() if el.get("type") in INTERACTIFS and any(
            locs and not locs[0].startswith(ID_PREFIX) for locs in (el.get("locators") or {}).values()))
        nodes.append({"id": e["id"], "nom": e.get("nom", ""), "titre": e.get("titre", ""), "module": e.get("module", ""),
                      "plateformes": sorted((e.get("plateformes") or {}).keys()),
                      "vignettes": {p: v.get("vignette") for p, v in (e.get("plateformes") or {}).items() if v.get("vignette")},
                      "couvert": bool(e.get("utilise_par")), "a_revoir": bool(e.get("a_revoir")),
                      "nb_elements": len(e.get("elements") or {}), "sans_id": sans_id, "etats": len(e.get("etats", [])),
                      "cree": e.get("cree", "")})
    libelles = {(e["id"], k): el.get("libelle") for e in ecrans(s) for k, el in (e.get("elements") or {}).items()}
    edges = [{"id": t["id"], "de": t["de"], "vers": t["vers"], "plateforme": t["plateforme"],
              "type": t["action"].get("type"), "label": t["action"].get("libelle")
              or libelles.get((t["de"], t["action"].get("cle"))) or t["action"].get("cle")
              or {"press_back": "retour", "swipe": f"défilement {t['action'].get('direction', '')}",
                  "open_url": "ouverture URL"}.get(t["action"].get("type"), t["action"].get("type")),
              "fiabilite": round(t["reussites"] / max(t["essais"], 1), 2), "essais": t["essais"],
              "interdite": t.get("interdite", False), "source": t.get("source", "")} for t in transitions(s)]
    depart = cfg.get("ecran_depart") or ""
    if nodes and not depart:
        cible = {e["vers"] for e in edges if e["type"] != "press_back"}
        sortants = {e["de"] for e in edges}
        sources = [n for n in nodes if n["id"] in sortants and n["id"] not in cible]
        observes = sorted((n for n in nodes if n["plateformes"]), key=lambda n: n["cree"])
        depart = (sources or observes or nodes)[0]["id"]
    return {"app": cfg, "nodes": nodes, "edges": edges, "depart": depart}


def rapport_tags(s: str | None = None) -> list[dict]:
    """Éléments sans identifiant stable, classés par nombre de tests qui passent par leur écran."""
    lignes = []
    for e in ecrans(s):
        for k, el in (e.get("elements") or {}).items():
            if el.get("type") not in INTERACTIFS:
                continue
            for plat, locs in (el.get("locators") or {}).items():
                if locs and not locs[0].startswith(ID_PREFIX):
                    lignes.append({"ecran": e.get("nom") or e.get("titre") or e["id"], "ecran_id": e["id"],
                                   "cle": k, "libelle": el.get("libelle", ""), "plateforme": plat,
                                   "locator_actuel": locs[0], "usage": len(e.get("utilise_par", [])),
                                   "tag_propose": k if plat != "ios" else k.replace("_", "-")})
    return sorted(lignes, key=lambda x: (-x["usage"], x["ecran"], x["cle"]))


def texte_rapport_tags(lignes: list[dict], app: str) -> str:
    out = [f"Identifiants de test à ajouter — application {app}", "",
           "Android (Jetpack Compose) : activer une fois à la racine",
           "  Modifier.semantics { testTagsAsResourceId = true }",
           "puis ajouter Modifier.testTag(\"<tag>\") sur chaque élément ci-dessous (option active aussi dans le build de recette).",
           "Reprendre le tag proposé tel quel : c'est la clé déjà utilisée par les tests, rien n'est à renommer.",
           "iOS (SwiftUI) : .accessibilityIdentifier(\"<tag>\"). Web : attribut data-testid.", ""]
    for x in lignes:
        out.append(f"- [{x['plateforme']}] écran {x['ecran']} — {x['libelle'] or x['cle']} → tag « {x['tag_propose']} »"
                   f" (utilisé par {x['usage']} test(s), locator actuel : {x['locator_actuel']})")
    return "\n".join(out)


def importer_resources(pattern: str = "**/*.resource", s: str | None = None) -> dict:
    """Amorce la carte avec les locators existants des fichiers .resource du projet."""
    crees, elements_total = 0, 0
    for f in projet.PROJECT_DIR.glob(pattern):
        if "app_map" in f.parts:
            continue
        groupes: dict = {}
        section, courant = "", None
        for brut in f.read_text("utf-8", errors="ignore").splitlines():
            if brut.startswith("***"):
                section = brut.strip("* ").lower()
                courant = None
                continue
            if section not in ("variables", "variable"):
                continue
            toks = [t for t in re.split(r"\t+| {2,}", brut.strip()) if t]
            if not toks or toks[0].startswith("#"):
                continue
            if toks[0] == "..." and courant:
                courant[1].extend(toks[1:])
                continue
            m = re.match(r"^([&$])\{(.+?)\}", toks[0])
            if m:
                courant = (m.group(1) + m.group(2), toks[1:])
                groupes.setdefault(f.stem, []).append(courant)
        cfg = config_app(s)
        prefixe_app = (cfg.get("android") or {}).get("app_package") or ""
        for nom_fichier, variables in groupes.items():
            par_ecran: dict = {}
            # fichier de locators d'un écran (« transfer_amount_locators.robot ») : l'écran porte le nom sans le suffixe
            ecran_fichier = re.sub(r"[_-]?locators?$", "", nom_fichier, flags=re.I) or nom_fichier
            for nom, valeurs in variables:
                plat = "ios" if nom.upper().endswith("_IOS") else "web" if nom.upper().endswith("_WEB") else \
                    "android" if nom.upper().endswith("_ANDROID") else ""
                ecran_nom = re.sub(r"^[&$](LOC_)?|_(ANDROID|IOS|WEB|SECOURS)$", "", nom, flags=re.I)
                ecran_nom = slug(ecran_nom if nom.startswith("&") else ecran_fichier)
                # ${X_ANDROID} et ${X_IOS} : un seul élément « x », un locator par plateforme
                paires = [v.split("=", 1) for v in valeurs if "=" in v] if nom.startswith("&") else \
                    [(slug(re.sub(r"_(ANDROID|IOS|WEB)$", "", nom[1:], flags=re.I)), valeurs[0])] if valeurs else []
                if prefixe_app:  # ${APP_ID} du dépôt = paquet de l'application : le locator devient utilisable tel quel
                    paires = [(c, v.replace("${APP_ID}", prefixe_app)) for c, v in paires]
                for cle, loc in paires:
                    if not re.match(r"^(id|accessibility_id|xpath|css|data-testid|role|text|android|nsp|chain|class|name)=|^//", loc):
                        continue
                    p = plat or ("ios" if loc.startswith(("nsp=", "chain=")) else
                                 "web" if loc.startswith(("css=", "data-testid=", "role=", "text=")) else "android")
                    par_ecran.setdefault(ecran_nom, {}).setdefault(cle, {})[p] = loc
            for ecran_nom, els in par_ecran.items():
                try:
                    e = ecran(ecran_nom, s)
                except KeyError:
                    e = {"id": "e_" + hashlib.sha1(ecran_nom.encode()).hexdigest()[:8], "nom": ecran_nom, "module": "",
                         "alias": [], "titre": "", "plateformes": {}, "elements": {}, "etats": [], "changements": [],
                         "utilise_par": [], "essayes": {}, "importe_de": f.relative_to(projet.PROJECT_DIR).as_posix(), "cree": _now()}
                    crees += 1
                for cle, locs in els.items():
                    el = e["elements"].setdefault(cle, {"type": cle.split("_")[0], "libelle": "", "locators": {}})
                    for p, loc in locs.items():
                        # les locators déjà connus (Discovery, maintenance) gardent leur rang : l'import s'ajoute après
                        el["locators"][p] = list(dict.fromkeys((el["locators"].get(p) or []) + [loc]))[:4]
                        elements_total += 1
                _save_ecran(e, s)
    return {"ecrans_crees": crees, "locators_importes": elements_total}


def exporter_resource(eid: str, chemin_sortie: Path, s: str | None = None) -> Path:
    """Fichier .resource Robot depuis la carte : locator principal + locators de secours (séparés par ||)."""
    e = ecran(eid, s)
    nom = (e.get("nom") or e["id"]).upper()
    lignes = ["*** Settings ***", f"Documentation    Locators de l'écran « {e.get('nom') or e['id']} », générés depuis la carte "
              f"de l'application le {datetime.now():%d/%m/%Y}.",
              "...              Les dictionnaires _SECOURS listent les alternatives (keyword « Localiser » du socle).",
              "", "*** Variables ***"]

    def esc(v):
        v = v.replace("\\", "\\\\")
        return re.sub(r" {2,}", lambda m: " " + "\\ " * (len(m.group()) - 1), v)

    for plat in ("android", "ios", "web"):
        principal, secours = [], []
        for k, el in (e.get("elements") or {}).items():
            locs = (el.get("locators") or {}).get(plat)
            if locs and el.get("type") in INTERACTIFS:
                principal.append(f"{k}={esc(locs[0])}")
                if len(locs) > 1:
                    secours.append(f"{k}={esc(' || '.join(locs[1:]))}")
        for suffixe, items in (("", principal), ("_SECOURS", secours)):
            if items:
                lignes.append(f"&{{LOC_{nom}_{plat.upper()}{suffixe}}}    {items[0]}")
                lignes += [f"...    {i}" for i in items[1:]]
                lignes.append("")
    chemin_sortie.parent.mkdir(parents=True, exist_ok=True)
    chemin_sortie.write_text("\n".join(lignes), "utf-8")
    return chemin_sortie


def resume_ecran(e: dict) -> dict:
    """Vue résumée d'un écran (outils where_am_i, screen_info, name_screen, onglet Carte)."""
    return {"id": e["id"], "nom": e.get("nom", ""), "titre": e.get("titre", ""), "module": e.get("module", ""),
            "plateformes": sorted((e.get("plateformes") or {}).keys()), "etats": [s["nom"] for s in e.get("etats", [])],
            "elements": {k: {"type": v.get("type"), "libelle": v.get("libelle"), "locators": v.get("locators")}
                         for k, v in (e.get("elements") or {}).items()},
            "utilise_par": e.get("utilise_par", []), "a_revoir": e.get("a_revoir", False)}
