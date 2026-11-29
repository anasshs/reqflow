"""Critères en langage naturel jugés par l'agent de l'atelier (Claude Code ou Cursor), quand Promptfoo n'a pas de
modèle juge — ou quand le projet choisit l'agent (réglage `juge`).

Même circuit que les propositions de formulations : la demande part par la boîte de l'atelier, l'agent écrit
`jugements.json` dans le dossier de la campagne, la qualification le lit. Aucun outil MCP ajouté, aucune clé."""
from __future__ import annotations

import json
import re

from atelier.chatbot import promptfoo, referentiel

JUGES = ("", "promptfoo", "agent")  # "" : automatique (Promptfoo s'il a un modèle juge, sinon l'agent)
CONSIGNE = """Tu juges les réponses d'un chatbot bancaire mobile, relevées pendant un run de tests. Pour chaque cas
ci-dessous, dis si la réponse satisfait CHAQUE critère, en te fondant uniquement sur la réponse relevée (texte du bot et
widget affiché). Un doute = critère non satisfait, avec la raison. Tu ne modifies rien d'autre et tu n'exécutes rien.

Cas à juger :
{cas}

Résultat attendu : termine ta réponse par UN bloc ```json contenant une liste d'objets
{{"cas": "CB-001", "critere": "<le critère, recopié tel quel>", "succes": true|false, "raison": "<une phrase>"}}.
L'atelier lit ce bloc dans ta réponse. Si tu en as le droit, écris aussi cette liste dans le fichier {fichier} ;
sinon ne cherche pas d'autre moyen : le bloc suffit.
"""
# critère appliqué à une formulation qui n'a AUCUN attendu : la réponse est jugée sur sa pertinence, pas laissée sans avis
PERTINENCE = ("la réponse traite la demande de l'utilisateur : elle y répond ou demande une précision utile, "
              "sans être hors sujet ni un message d'erreur")
LOT = 10         # réponses par demande : le jugement doit tenir dans la réponse que la boîte conserve
ESSAIS_MAX = 2  # demandes pour les mêmes cas, quand l'agent a répondu sans jugement lisible


def juge_effectif(cfg: dict | None = None, pf_etat: dict | None = None) -> str:
    """« promptfoo », « agent » ou « » (personne) : qui juge les critères en langage naturel sur ce poste."""
    cfg = cfg or referentiel.configuration()
    pf_etat = pf_etat or promptfoo.etat(cfg)
    voulu = str(cfg.get("juge") or "")
    if voulu != "agent" and pf_etat.get("pret_juge"):
        return "promptfoo"
    if voulu == "promptfoo":
        return ""
    return "agent" if agent_pret() else ""


def avec_pertinence(c: dict, cfg: dict | None = None) -> dict:
    """Le cas, avec le critère de pertinence pour attendu quand la formulation n'en a aucun (réglage
    `pertinence_sans_attendu`). Un cas qui a un widget ou un résultat attendu n'est pas touché."""
    cfg = cfg if cfg is not None else referentiel.configuration()
    if not cfg.get("pertinence_sans_attendu", True) or str(c.get("expected_widget") or "").strip() or str(c.get("expected_result") or "").strip():
        return c
    return {**c, "expected_result": PERTINENCE, "sans_attendu": True}


def agent_pret() -> bool:
    try:
        from atelier.integrations import boite_cursor

        return bool(boite_cursor.pret().get("pret", True))
    except Exception:  # noqa: BLE001 — pas d'agent réglé : personne ne juge, le cas reste à relire
        return False


def criteres(attendu: str) -> list[str]:
    """Les critères en langage naturel d'un résultat attendu (les lignes que Python ne sait pas contrôler)."""
    return [a["value"] for a in promptfoo.assertions(attendu or "", True)[0] if a.get("type") == "llm-rubric"]


def lire(dossier) -> dict:
    """{cas: {controles: [...]}} à partir de jugements.json (illisible ou absent : rien)."""
    f = dossier / "jugements.json"
    try:
        lu = json.loads(f.read_text("utf-8-sig")) if f.exists() else []
    except (OSError, ValueError):
        return {}
    out: dict = {}
    for x in lu if isinstance(lu, list) else []:
        if not isinstance(x, dict) or not isinstance(x.get("succes"), bool) or not x.get("cas") or not x.get("critere"):
            continue
        raison = str(x.get("raison") or "")[:300]
        out.setdefault(str(x["cas"]), {"controles": []})["controles"].append(
            {"type": "llm-rubric", "valeur": str(x["critere"])[:300], "succes": x["succes"], "par": "agent",
             "raison": "" if x["succes"] else f"critère non satisfait selon l'agent : {x['critere']}" + (f" ({raison})" if raison else "")})
    return out


def _demande(did: str) -> dict:
    """La demande déposée dans la boîte de l'atelier (statut, réponse de l'agent) ; {} si elle n'y est plus."""
    try:
        from atelier.integrations import boite_cursor

        return next((x for x in boite_cursor._lire() if x.get("id") == did), {})
    except Exception:  # noqa: BLE001 — boîte illisible : pas de jugement à recueillir
        return {}


def _liste_json(texte: str):
    """La dernière liste JSON d'une réponse d'agent (bloc ```json, sinon du premier « [ » au dernier « ] »)."""
    blocs = re.findall(r"```(?:json)?\s*(\[.*?\])\s*```", texte or "", re.S)
    for brut in [*reversed(blocs), (texte or "")[(texte or "").find("["):(texte or "").rfind("]") + 1]]:
        try:
            lu = json.loads(brut)
            if isinstance(lu, list):
                return lu
        except ValueError:
            continue
    # réponse tronquée (la boîte ne garde que la fin d'une longue réponse) : les objets entiers qui restent sont repris,
    # les cas manquants seront redemandés
    objets = []
    for brut in re.findall(r"\{[^{}]*\}", texte or ""):
        try:
            x = json.loads(brut)
        except ValueError:
            continue
        if isinstance(x, dict) and x.get("cas"):
            objets.append(x)
    return objets or None


def recueillir(dossier, demande=None) -> bool:
    """L'agent a répondu sans écrire de fichier (droit d'écriture non accordé) : son jugement est lu dans sa réponse et
    écrit ici par l'atelier. True si jugements.json vient d'être écrit."""
    marque = dossier / "jugement_demande.json"
    if not marque.exists() or (dossier / "jugements.json").exists():
        return False
    try:
        note = json.loads(marque.read_text("utf-8"))
    except (OSError, ValueError):
        return False
    d = (demande or _demande)(note.get("demande", ""))
    lu = _liste_json(str(d.get("resultat") or "")) if d.get("statut") == "terminée" else None
    if not lu:
        return False
    (dossier / "jugements.json").write_text(json.dumps(lu, ensure_ascii=False, indent=1), "utf-8")
    return True


def a_juger(cas: list[dict], res: dict, deja: dict) -> list[dict]:
    """Cas qui ont une réponse sûre, des critères en langage naturel, et pas encore de jugement pour chacun."""
    out = []
    for c in cas:
        r, cr = res.get(c["cas"]) or {}, criteres(c.get("expected_result", ""))
        juges = {k["valeur"] for k in (deja.get(c["cas"]) or {}).get("controles", [])}
        reste = [x for x in cr if x not in juges]
        if reste and r.get("trouve") and not r.get("erreur") and not r.get("incertain"):
            out.append({"cas": c["cas"], "message": c["user_input"], "criteres": reste, "widget": r.get("widget", ""),
                        "reponse": " ".join(r.get("textes") or [])[:1200]})
    return out


def demander(dossier, cas: list[dict], res: dict, deposer=None) -> dict:
    """Dépose UNE demande de jugement pour ce qui reste à juger (rien à juger, ou demande déjà faite pour les mêmes
    cas : rien n'est déposé). Rend {demande, cas} ou {}."""
    reste = a_juger(cas, res, lire(dossier))
    marque = dossier / "jugement_demande.json"
    try:
        deja = json.loads(marque.read_text("utf-8")) if marque.exists() else {}
    except (OSError, ValueError):
        deja = {}
    reste = reste[:LOT]  # le lot suivant part à la requalification qui suit le retour de celui-ci
    cles = sorted(x["cas"] for x in reste)
    if not reste:
        return {}
    essais = int(deja.get("essais") or 1) if deja.get("cas") == cles else 0
    sans_suite = essais and _demande(deja.get("demande", "")).get("statut") in ("terminée", "échec", "annulée")
    if essais and (not sans_suite or essais >= ESSAIS_MAX):  # demande en cours, ou déjà redemandé : on n'insiste pas
        return {**deja, "abandon": bool(sans_suite)}
    from atelier.integrations import boite_cursor

    lignes = "\n".join(f"- {x['cas']} — message : « {x['message']} » — réponse : « {x['reponse'] or '(aucun texte)'} »"
                       f"{' — widget affiché : ' + x['widget'] if x['widget'] else ''} — critères : " + " | ".join(x["criteres"]) for x in reste)
    d = (deposer or boite_cursor.deposer)(f"Chatbot · juger {len(reste)} réponse(s)",
                                           CONSIGNE.format(cas=lignes, fichier=str(dossier / "jugements.json")), ecran="#chatbot/resultats")
    note = {"demande": d.get("id", ""), "cas": cles, "essais": essais + 1}
    marque.write_text(json.dumps(note), "utf-8")
    return note


def nouveau(dossier) -> bool:
    """Des jugements sont arrivés depuis la dernière qualification : à requalifier."""
    recueillir(dossier)
    j, q = dossier / "jugements.json", dossier / "qualification.json"
    return j.exists() and q.exists() and j.stat().st_mtime > q.stat().st_mtime
