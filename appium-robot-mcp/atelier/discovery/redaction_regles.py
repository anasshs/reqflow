"""Une règle du Knowledge Graph est une phrase fonctionnelle : ce que fait l'application dans une situation donnée.

- Messages observés en Discovery : une question (« Confirmez-vous… ? »), un titre ou un libellé de bouton
  (« Confirmer ») n'est pas une règle ; un vrai message est rédigé « Sur l'écran X, après <action>, l'application
  affiche « … » », avec une action lisible (jamais un xpath ni une clé technique).
- Un message qui redit une règle déjà connue en devient la PREUVE (observé), sans créer de doublon.
- Propositions de l'agent : une idée de test n'est pas une règle (elle va aux cas proposés), une anomalie non plus
  (elle devient une anomalie à qualifier), une question est refusée.
"""
from __future__ import annotations

import re
import unicodedata

_VIDES = set("le la les l un une des du de d à au aux et ou en sur pour par avec sans ne pas peut doit est sont son sa ses "
             "ce cette qui que dans après apres avant lorsque quand si lors une fois être etre champ message "
             "the a an of to is be must can not when if after before".split())
_MOTS_REGLE = re.compile(r"erreur|invalide|incorrect|erron|obligatoire|requis|[ée]chec|impossible|refus|expir|au moins|minimum|"
                         r"maximum|d[ée]pass|insuffisant|non autoris|bloqu|inf[ée]rieur|sup[ée]rieur|doit|succ[eè]s|enregistr", re.I)
_TECHNIQUE = re.compile(r"[/@\[\]=:]|^[a-z]+[A-Z]|_|\bid\b|^\W*$")
_IDEE_TEST = re.compile(r"^\W*(cas de test|id[ée]e de test|test candidat|sc[ée]nario (de test )?candidat|[àa] tester)\b", re.I)
_ANOMALIE = re.compile(r"\b(malgr[ée]|anomalie|bug|d[ée]faut constat|alors qu'(il|elle) (ne )?devrait|au lieu de|"
                       r"comportement (anormal|inattendu)|incoh[ée]ren)", re.I)


def mots(t: str) -> set:
    t = unicodedata.normalize("NFKD", str(t or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 1 and w not in _VIDES}


# =========================================================================== messages observés
def est_regle_observable(message: str) -> bool:
    """Un message d'application qui énonce un comportement, pas une question, un titre ni un bouton."""
    t = " ".join(str(message or "").split()).strip(" .")
    if not t or t.endswith("?"):
        return False
    n = len(t.split())
    if n < 3:  # « Confirmer », « Virement enregistré » : libellé, pas une règle
        return False
    return n >= 6 or bool(_MOTS_REGLE.search(t))


def action_lisible(action: str) -> str:
    """« après avoir appuyé sur « Valider » » ; une clé technique (xpath, id, camelCase) n'est jamais montrée."""
    a = " ".join(str(action or "").split())
    if not a or len(a) > 40 or _TECHNIQUE.search(a):
        return "après l'action de l'utilisateur"
    return f"après « {a} »"


def phrase_observee(message: str, ecran: str = "", action: str = "") -> str:
    m = " ".join(str(message or "").split()).rstrip(".")
    lieu = f"Sur l'écran {ecran}, " if ecran and not _TECHNIQUE.search(ecran) and not ecran.startswith("e_") else ""
    debut = action_lisible(action)
    return (lieu + debut if lieu else debut[0].upper() + debut[1:]) + f", l'application affiche « {m} »."


def regle_correspondante(message: str, regles: list[tuple[str, str]]) -> str:
    """Identifiant de la règle connue que ce message illustre : les mots qui comptent de la plus courte des deux
    phrases sont presque tous dans l'autre (au moins deux). Vide si aucune."""
    mm = mots(message)
    meilleur, score = "", 0.0
    for rid, texte in regles:
        mr = mots(texte)
        commun = len(mm & mr)
        if commun < 2:
            continue
        s = commun / max(1, min(len(mm), len(mr)))
        if s >= 0.6 and s > score:
            meilleur, score = rid, s
    return meilleur


# =========================================================================== propositions de l'agent
def nature_proposee(libelle: str, description: str = "") -> str:
    """« regle », ou « anomalie » (comportement anormal constaté) ; ValueError pour ce qui n'est pas une règle."""
    t = " ".join(str(libelle or "").split())
    if t.endswith("?"):
        raise ValueError("Une question n'est pas une règle : énonce le comportement attendu "
                         "(« Quand …, l'application … »).")
    if _IDEE_TEST.search(t):
        raise ValueError("Une idée de test n'est pas une règle : elle se dépose dans les cas proposés du parcours "
                         "(analyse MBT), la règle qu'elle vérifie se déclare à part.")
    if _ANOMALIE.search(t):  # le libellé seul : une description peut citer un écart sans en être un
        return "anomalie"
    return "regle"
