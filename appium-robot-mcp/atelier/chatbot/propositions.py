"""Ce que l'IA propose et que le QA décide : nouvelles formulations par intention, attendus tirés des réponses observées.

Formulations : la demande part à l'agent de l'atelier (Claude Code ou Cursor, selon le réglage du projet). L'agent écrit un
fichier JSON dans `chatbot/propositions/` ; l'atelier l'importe « à valider ». Aucun outil MCP n'est ajouté.

Attendus : après une campagne, ce que le chatbot a réellement affiché devient une PROPOSITION d'attendu (widget, mot
commun aux réponses de l'intention). Adopter un attendu fige le comportement observé : c'est le QA qui l'adopte."""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter

from atelier.chatbot import campagne, referentiel

AXES = {
    "registre": "registre familier ou soutenu",
    "langue": "autre langue de l'application (darija, arabe, anglais)",
    "précision": "plus ou moins de détails (sans montant, avec montant, avec destinataire)",
    "fautes": "fautes de frappe et abréviations",
    "limite": "cas limite (valeur nulle ou énorme, destinataire inconnu, demande ambiguë)",
    "hors périmètre": "demande voisine que le chatbot doit refuser ou rediriger",
}
MAX_FICHIER = 200  # propositions lues par fichier
CONSIGNE = """Tu enrichis le référentiel de tests d'un chatbot bancaire mobile. Propose de NOUVELLES formulations
d'utilisateur pour les intentions ci-dessous, pour élargir la couverture.

Règles :
- Intention avec des axes manquants : {par_axe} formulation(s) par axe manquant. Intention dont tous les axes sont
  couverts : {nombre} formulations nouvelles, réparties sur des axes différents.
- Ne répète aucune formulation déjà présente, même avec une autre ponctuation, d'autres majuscules ou sans accents.
- Formulations réalistes, courtes, telles qu'un client les écrit. Aucune donnée personnelle réelle (ni nom complet, ni
  numéro de compte, ni téléphone) : prénoms courants et montants ronds seulement.
- Tu ne valides rien et tu n'exécutes rien : tes propositions entrent « à valider », le QA décide.

Axes : {axes}

Intentions (formulations déjà présentes, ce qui est demandé) :
{intentions}

Résultat attendu : termine ta réponse par UN bloc ```json contenant une liste d'objets
{{"intent": "...", "user_input": "...", "language": "fr|darija|ar|en", "axe": "<un des axes>"}}, sans autre commentaire après.
L'atelier lit ce bloc dans ta réponse : ne demande aucune autorisation et ne cherche pas d'autre moyen. Si tu as déjà
le droit d'écrire, écris aussi cette liste dans le fichier {fichier}.
"""
LOT = 6  # intentions par demande : les propositions doivent tenir dans la réponse que la boîte de l'atelier conserve
LOTS_MAX = 4


def dossier():
    return referentiel.dossier() / "propositions"


def couverture() -> list[dict]:
    """[{intent, inputs, axes: {axe: nombre}, manquants: [axe]}] — où la couverture est mince."""
    out: dict = {}
    for r in referentiel.lister():
        x = out.setdefault(r["intent"], {"intent": r["intent"], "inputs": 0, "axes": Counter()})
        x["inputs"] += 1
        if r.get("axe"):
            x["axes"][r["axe"]] += 1
    return [{**x, "axes": dict(x["axes"]), "manquants": [a for a in AXES if not x["axes"].get(a)]} for x in out.values()]


def demander(intents: list[str] | None = None, par_axe: int = 1, deposer=None, nombre: int = 4) -> dict:
    """Dépose la demande de formulations auprès de l'agent de l'atelier, pour les intentions choisies (aucune : celles
    dont un axe manque, sinon toutes). Une intention dont tous les axes sont couverts reçoit quand même `nombre`
    formulations nouvelles. Rend la demande (suivie dans Activité IA)."""
    from atelier.integrations import boite_cursor

    voulu = {i.casefold() for i in intents or []}
    toutes = couverture()
    cibles = [c for c in toutes if c["intent"].casefold() in voulu] if voulu else ([c for c in toutes if c["manquants"]] or toutes)
    if not cibles:
        raise ValueError("Aucune intention dans le référentiel : en créer une d'abord." if not toutes else "Intention(s) inconnue(s) du référentiel.")
    par_axe, nombre = max(1, min(int(par_axe or 1), 3)), max(1, min(int(nombre or 4), 10))
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    cibles, reste = cibles[:LOT * LOTS_MAX], cibles[LOT * LOTS_MAX:]
    debut = len(list(d.glob("propositions-*"))) + 1
    demandes, attente = [], _attente()
    for n, k in enumerate(range(0, len(cibles), LOT)):
        lot = cibles[k:k + LOT]
        nom = f"propositions-{debut + n:03d}.json"
        lignes = []
        for c in lot:
            deja = [r["user_input"] for r in referentiel.lister(c["intent"])][:40]
            voulues = f"axes manquants : {', '.join(c['manquants'])}" if c["manquants"] else f"tous les axes couverts : {nombre} formulations nouvelles"
            lignes.append(f"- {c['intent']} — déjà : {' | '.join(deja)} — {voulues}")
        texte = CONSIGNE.format(par_axe=par_axe, nombre=nombre, axes=" ; ".join(f"{a} = {v}" for a, v in AXES.items()),
                                intentions="\n".join(lignes), fichier=str(d / nom))
        # écran d'origine : le référentiel, ouvert sur l'intention quand la demande n'en concerne qu'une
        r = (deposer or boite_cursor.deposer)(f"Chatbot · formulations pour {len(lot)} intention(s)" if len(lot) > 1 else f"Chatbot · formulations pour « {lot[0]['intent']} »",
                                               texte, ecran="#chatbot/referentiel" + (f"/{lot[0]['intent']}" if len(lot) == 1 else ""))
        demandes.append(r)
        attente.append({"demande": r.get("id", ""), "fichier": nom, "intentions": [c["intent"] for c in lot]})
        _attente(attente)  # noté tout de suite : la réponse de l'agent sera lue même s'il n'a pas pu écrire le fichier
    return {"demande": demandes[0], "demandes": demandes, "fichier": attente[-len(demandes)]["fichier"], "intentions": [c["intent"] for c in cibles],
            "restantes": [c["intent"] for c in reste]}


def _attente(nouveau: list | None = None) -> list:
    """Demandes déposées dont la réponse n'a pas encore été reprise ([{demande, fichier, intentions}])."""
    f = dossier() / "demandes.attente"
    if nouveau is not None:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(nouveau, ensure_ascii=False), "utf-8")
        return nouveau
    try:
        lu = json.loads(f.read_text("utf-8")) if f.exists() else []
        return lu if isinstance(lu, list) else []
    except (OSError, ValueError):
        return []


def recueillir(demande=None) -> dict:
    """L'agent a répondu sans écrire son fichier (droit d'écriture non accordé) : ses propositions sont lues dans sa
    réponse et le fichier est écrit ici par l'atelier. Rend {en_cours: demandes encore chez l'agent, sans_suite: [...]}."""
    from atelier.chatbot import jugement

    d = dossier()
    reste, sans_suite = [], []
    for a in _attente():
        f = d / str(a.get("fichier") or "")
        if f.exists() or f.with_suffix(".importe").exists():  # l'agent a écrit son fichier lui-même
            continue
        x = (demande or jugement._demande)(a.get("demande", ""))
        statut = x.get("statut")
        if statut in ("en attente", "prise"):
            reste.append(a)
            continue
        lu = jugement._liste_json(str(x.get("resultat") or "")) if statut == "terminée" else None
        if lu:
            f.write_text(json.dumps(lu, ensure_ascii=False, indent=1), "utf-8")
        else:
            sans_suite.append(a.get("demande", ""))
    if reste != _attente():
        _attente(reste)
    return {"en_cours": [a["demande"] for a in reste], "sans_suite": sans_suite,
            "intentions_en_cours": sorted({i for a in reste for i in a.get("intentions") or []})}


def importer() -> dict:
    """Importe les fichiers écrits par l'agent : chaque formulation entre « à valider » (source IA). Un fichier lu est
    renommé « .importe » ; un fichier illisible est laissé en place et signalé."""
    d = dossier()
    suite = recueillir()
    ajoutees, ignorees, erreurs = 0, 0, []
    vues: dict = {}  # intention -> formulations déjà là, ramenées à l'essentiel : un quasi-doublon n'entre pas
    for r in referentiel.lister():
        vues.setdefault(r["intent"].casefold(), set()).add(_essentiel(r["user_input"]))
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            lu = json.loads(f.read_text("utf-8-sig"))
            if not isinstance(lu, list):
                raise ValueError("une liste est attendue")
        except (OSError, ValueError) as e:
            erreurs.append(f"{f.name} : {e}")
            continue
        for x in lu[:MAX_FICHIER]:
            try:
                cle, ess = " ".join(str(x.get("intent") or "").split()).casefold(), _essentiel(str(x.get("user_input") or ""))
                if ess in vues.setdefault(cle, set()):  # même phrase, à la ponctuation, la casse ou les accents près
                    ignorees += 1
                    continue
                vues[cle].add(ess)
                axe = str(x.get("axe") or "").strip().casefold()
                r = referentiel.ajouter(x.get("intent", ""), x.get("user_input", ""), language=x.get("language") or "fr", source="IA",
                                        axe=axe if axe in AXES else "")
                ajoutees, ignorees = ajoutees + (not r.get("existant")), ignorees + bool(r.get("existant"))
            except (ValueError, AttributeError):
                ignorees += 1
        f.replace(f.with_suffix(".importe"))
    return {"ajoutees": ajoutees, "ignorees": ignorees, "erreurs": erreurs, **{k: v for k, v in suite.items() if v}}


def _essentiel(texte: str) -> str:
    """La formulation sans accents, sans ponctuation, sans majuscules ni espaces : deux phrases qui ne diffèrent que par là
    sont la même pour un test."""
    plat = unicodedata.normalize("NFKD", str(texte or "").casefold())
    return "".join(c for c in plat if c.isalnum())


# ----------------------------------------------------------------------------------------------- attendus observés
_VIDES = {"votre", "vous", "pour", "avec", "dans", "quel", "quelle", "quels", "quelles", "souhaitez", "veuillez", "merci", "cette",
          "sont", "être", "avez", "pouvez", "puis", "plus", "vos", "des", "les", "une", "mon", "mes", "est", "que", "qui", "sur"}


def _mots(texte: str) -> set[str]:
    plat = unicodedata.normalize("NFC", texte.casefold())
    return {m for m in re.findall(r"[^\W\d_]{4,}", plat) if m not in _VIDES}


def attendus_proposes(cid: str) -> dict:
    """Pour chaque input de la campagne sans attendu : ce que le run a observé, proposé comme attendu.

    - widget : celui que le chatbot a affiché ; `accord` dit si c'est aussi le widget majoritaire de l'intention.
    - contient : mot présent dans TOUTES les réponses écrites de l'intention (au moins deux réponses) — sinon rien.
    Une réponse incertaine, en erreur ou absente ne propose rien."""
    cas = campagne._lire(cid, "cas.json", [])
    res = campagne.resultats(cid)
    par_intent: dict = {}
    for c in cas:
        r = res.get(c["cas"]) or {}
        if r.get("trouve") and not r.get("incertain") and not r.get("erreur"):
            par_intent.setdefault(c["intent"], []).append((c, r))
    actuels = {r["id"]: r for r in referentiel.lister()}
    lignes = []
    for intent, l in par_intent.items():
        widgets = Counter(r.get("widget") or "" for _, r in l)
        majoritaire = widgets.most_common(1)[0][0]
        textes = [" ".join(r.get("textes") or []) for _, r in l if r.get("textes")]
        communs = set.intersection(*(_mots(t) for t in textes)) if len(textes) >= 2 else set()
        mot = max(communs, key=len) if communs else ""
        for c, r in l:
            a = actuels.get(c["input"]) or c
            if a.get("widget_effectif") or a.get("expected_result"):
                continue
            w = r.get("widget") or ""
            texte = " ".join(r.get("textes") or [])
            contient = mot if (mot and mot in _mots(texte)) else ""
            if not w and not contient:
                continue
            lignes.append({"input": c["input"], "cas": c["cas"], "intent": intent, "user_input": c["user_input"], "widget": w,
                           "accord": bool(w) and w == majoritaire and len(l) > 1, "divergent": len(l) > 1 and w != majoritaire,
                           "contient": contient, "texte": texte[:200]})
    return {"campagne": cid, "lignes": lignes,
            "intentions": [{"intent": i, "reponses": len(l), "widgets": dict(Counter((r.get("widget") or "—") for _, r in l))} for i, l in par_intent.items()]}


def adopter_attendus(cid: str, inputs: list[int]) -> dict:
    """Décision du QA : l'observé devient l'attendu de ces inputs (jamais sur un input qui a déjà un attendu)."""
    voulu = {int(i) for i in inputs}
    existants = {r["id"]: r for r in referentiel.lister()}
    n = 0
    for l in attendus_proposes(cid)["lignes"]:
        r = existants.get(l["input"])
        if l["input"] not in voulu or not r or r["widget_effectif"] or r["expected_result"]:
            continue
        referentiel.modifier(l["input"], expected_widget=l["widget"], expected_result=f"contient: {l['contient']}" if l["contient"] else "")
        n += 1
    return {"adoptes": n}
