"""Postes appairés à QA Intelligent hébergé et file des demandes relayées au connecteur (phase 2,
docs/HEBERGEMENT_VERCEL.md).

Le connecteur du poste n'ouvre aucun port : il appelle l'API hébergée (HTTPS sortant). L'API hébergée dépose une
demande (méthode, chemin, corps) dans la table « commandes » ; le connecteur la prend, la rejoue sur sa copie locale de
l'atelier, et rend la réponse (statut, type, corps). L'API hébergée attend cette réponse et la renvoie à la page.

Appairage : la page crée un code court (10 min) ; le connecteur l'échange contre un jeton. Seule l'empreinte SHA-256 du
jeton est gardée dans la base ; le jeton vit dans le coffre du poste.

Les tables passent par une petite interface (Tables) : PostgREST en production, mémoire dans les tests.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone

DUREE_CODE_S = 600
EN_LIGNE_S = 30          # un poste vu il y a moins de 30 s est « en ligne »
ATTENTE_REPONSE_S = 55   # l'API hébergée attend la réponse du poste au plus 55 s (ouverture d'une session Appium)
TAILLE_MAX_REPONSE = 3_000_000  # octets ; au-delà le connecteur répond 413 (limite de 4,5 Mo par requête Vercel)
ALPHABET_CODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sans 0/O ni 1/I

# Chemins relayés au poste quand un poste est en ligne. Le connecteur a sa propre liste (il ne rejoue rien d'autre).
# Xray / Jira : lus par le poste avec le compte de l'utilisateur (secrets dans son coffre, aucune copie dans la base).
# Discovery : la session (driver Appium, écran courant, gestes) vit dans le processus du connecteur, donc tout ce qui la
# lit ou la pilote y va ; la connaissance qu'elle produit revient à la base par la synchronisation du connecteur.
RELAIS = ("/api/devices", "/api/frame.png", "/api/run", "/api/executions", "/api/execution/direct",
          "/api/qaflow/execution", "/api/centre/file", "/api/tests-automatises",
          "/api/discovery", "/api/qaflow/session", "/api/qaflow/fin-discovery", "/api/ecran", "/api/session",
          "/api/action", "/api/connecter", "/api/patrimoine", "/api/xray", "/api/jira", "/api/carte/vignette", "/api/carte/miniature", "/api/apps/source/tester",
          # parcours US (Jira lu par le poste) et demandes à l'agent (Claude Code / Cursor du poste, MCP de son atelier)
          "/api/testabilite", "/api/qaflow/agent", "/api/qaflow/chat", "/api/agent", "/api/cursor", "/api/agents-ia",
          "/api/mcp/activite",
          # données de test (référentiel de la Discovery, jeux des tests) : jamais dans la base, lues et écrites sur le poste
          "/api/donnees", "/api/donnees-tests", "/api/jdd", "/api/jdd-variantes", "/api/qaflow/donnees-saisie",
          # travail confié à l'agent du poste (Claude Code / Cursor, réglé dans le projet du poste) : le serveur n'a ni
          # l'agent ni son réglage ; exécuté ici, il retomberait sur le chat de Cursor
          "/api/automatisation", "/api/intelligence/analyser-jira",
          # questions de l'agent et décisions retenues : répondre relance l'agent du poste
          "/api/qaflow/questions", "/api/qaflow/decisions")
# Chemins à paramètre : données de test d'un parcours ; demandes à l'agent (Discovery par l'IA, exploration, analyses
# « …/ia », « …-ia », interprétation d'une release)
RELAIS_MOTIFS = (re.compile(r"^/api/qaflow/parcours/[^/]+/(jdd|donnee|deroule|explorer)(/.*)?$"),
                 # fiche d'un parcours : son jeu de données et ses contrôles se lisent dans le référentiel du poste
                 re.compile(r"^/api/qaflow/parcours/[^/]+$"),
                 # liste des parcours : ses chiffres (tests automatisés, exécutés, en échec) viennent du dépôt Robot, qui
                 # reste sur le poste ; calculée sur le miroir, elle afficherait 0 automatisé
                 re.compile(r"^/api/qaflow/parcours$"),
                 # opérations sur un scénario BDD (valider, associer le jeu…) : le jeu de données du parcours, associé
                 # d'office à la validation, n'existe que sur le poste
                 re.compile(r"^/api/bdd/[^/]+/operation$"),
                 re.compile(r"^/api/kanban/parcours/[^/]+/(jdd|donnee)$"),
                 re.compile(r"^/api/.+/ia(/.*)?$"), re.compile(r"^/api/[^?]+-ia$"),
                 re.compile(r"^/api/releases/[^/]+/interpreter$"))
# Opérations du magasin de connaissance que le connecteur peut demander (synchronisation de son projet avec la base)
OPERATIONS_BASE = ("lister", "versions", "lire_docs", "inserer", "mettre_a_jour", "supprimer", "historiser", "deposer_image")


def relaye(chemin: str) -> bool:
    return any(chemin == p or chemin.startswith(p + "/") for p in RELAIS) or any(m.match(chemin) for m in RELAIS_MOTIFS)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="seconds")


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- tables
class TablesMemoire:
    """Tables en mémoire (tests, essais hors ligne) : même contrat que TablesSupabase."""

    def __init__(self):
        self.t: dict[str, list[dict]] = {}
        self.verrou = threading.Lock()

    @staticmethod
    def _ok(ligne: dict, filtres: dict) -> bool:
        return all(str(ligne.get(k)) == str(v) for k, v in filtres.items())

    def lire(self, table: str, ordre: str = "", **filtres) -> list[dict]:
        with self.verrou:
            out = [dict(x) for x in self.t.get(table, []) if self._ok(x, filtres)]
        if ordre:
            out.sort(key=lambda x: str(x.get(ordre, "")))
        return out

    def inserer(self, table: str, ligne: dict) -> dict:
        with self.verrou:
            self.t.setdefault(table, []).append(dict(ligne))
        return dict(ligne)

    def maj(self, table: str, valeurs: dict, **filtres) -> list[dict]:
        out = []
        with self.verrou:
            for x in self.t.get(table, []):
                if self._ok(x, filtres):
                    x.update(valeurs)
                    out.append(dict(x))
        return out

    def maj_ids(self, table: str, valeurs: dict, ids: list[str], **filtres) -> list[dict]:
        """Une seule mise à jour pour plusieurs lignes (id dans la liste et filtres) ; rend les lignes touchées."""
        out, ids = [], {str(i) for i in ids}
        with self.verrou:
            for x in self.t.get(table, []):
                if str(x.get("id")) in ids and self._ok(x, filtres):
                    x.update(valeurs)
                    out.append(dict(x))
        return out

    def supprimer(self, table: str, **filtres) -> None:
        with self.verrou:
            self.t[table] = [x for x in self.t.get(table, []) if not self._ok(x, filtres)]

    def supprimer_avant(self, table: str, colonne: str, date_iso: str) -> None:
        limite = _date(date_iso)
        with self.verrou:
            self.t[table] = [x for x in self.t.get(table, []) if not ((_date(x.get(colonne)) or limite) < limite)]


class TablesSupabase:
    """Tables par PostgREST (clé de service, côté API hébergée seulement)."""

    def __init__(self, base=None):
        from atelier.domain import stockage

        self.base = base or stockage.Supabase()

    @staticmethod
    def _q(filtres: dict, ordre: str = "") -> str:
        q = {k: f"eq.{v}" for k, v in filtres.items()}
        if ordre:
            q["order"] = f"{ordre}.asc"
        return urllib.parse.urlencode(q)

    def lire(self, table: str, ordre: str = "", **filtres) -> list[dict]:
        return self.base._appel("GET", f"/rest/v1/{table}?select=*&{self._q(filtres, ordre)}") or []

    def inserer(self, table: str, ligne: dict) -> dict:
        r = self.base._appel("POST", f"/rest/v1/{table}", ligne, {"Prefer": "return=representation"}) or [ligne]
        return r[0]

    def maj(self, table: str, valeurs: dict, **filtres) -> list[dict]:
        return self.base._appel("PATCH", f"/rest/v1/{table}?{self._q(filtres)}", valeurs,
                                {"Prefer": "return=representation"}) or []

    def maj_ids(self, table: str, valeurs: dict, ids: list[str], **filtres) -> list[dict]:
        if not ids:
            return []
        liste = ",".join(re.sub(r"[^0-9A-Za-z-]", "", str(i)) for i in ids)  # identifiants uuid : rien d'autre ne passe
        q = self._q(filtres)
        return self.base._appel("PATCH", f"/rest/v1/{table}?id=in.({liste})" + (f"&{q}" if q else ""), valeurs,
                                {"Prefer": "return=representation"}) or []

    def supprimer(self, table: str, **filtres) -> None:
        self.base._appel("DELETE", f"/rest/v1/{table}?{self._q(filtres)}")

    def supprimer_avant(self, table: str, colonne: str, date_iso: str) -> None:
        self.base._appel("DELETE", f"/rest/v1/{table}?{urllib.parse.urlencode({colonne: f'lt.{date_iso}'})}")


# --------------------------------------------------------------------------- appairage
def creer_code(tables, organisation: str = "demo") -> dict:
    code = "".join(secrets.choice(ALPHABET_CODE) for _ in range(6))
    expire = _maintenant() + timedelta(seconds=DUREE_CODE_S)
    tables.inserer("appairages", {"code": code, "organisation_id": organisation, "expire_le": _iso(expire)})
    return {"code": code, "expire_le": _iso(expire), "duree_s": DUREE_CODE_S}


def appairer(tables, code: str, nom: str) -> dict:
    """Code valide et pas encore utilisé → nouveau poste et son jeton (rendu une seule fois)."""
    code = (code or "").strip().upper().replace("-", "").replace(" ", "")
    lignes = tables.lire("appairages", code=code) if code else []
    a = lignes[0] if lignes else None
    if not a or a.get("poste_id") or (_date(a.get("expire_le")) or _maintenant()) < _maintenant():
        raise PermissionError("Code d'appairage inconnu, expiré ou déjà utilisé : crée un nouveau code dans QA Intelligent.")
    poste_id = "poste-" + uuid.uuid4().hex[:12]
    jeton = secrets.token_urlsafe(32)
    tables.maj("appairages", {"poste_id": poste_id}, code=code)  # code consommé : un seul poste par code
    tables.inserer("postes", {"id": poste_id, "organisation_id": a.get("organisation_id") or "demo",
                              "nom": (nom or "Poste")[:80], "jeton_empreinte": empreinte(jeton), "vu_le": _iso(_maintenant())})
    return {"poste_id": poste_id, "jeton": jeton, "organisation": a.get("organisation_id") or "demo"}


def poste_du_jeton(tables, jeton: str) -> dict:
    if not jeton:
        raise PermissionError("Jeton du connecteur absent.")
    p = tables.lire("postes", jeton_empreinte=empreinte(jeton))
    if not p:
        raise PermissionError("Jeton du connecteur inconnu : refais l'appairage.")
    return p[0]


def vu(tables, poste_id: str) -> None:
    tables.maj("postes", {"vu_le": _iso(_maintenant())}, id=poste_id)


def en_ligne(poste: dict) -> bool:
    d = _date(poste.get("vu_le"))
    return bool(d and (_maintenant() - d).total_seconds() < EN_LIGNE_S)


def postes(tables, organisation: str = "demo") -> list[dict]:
    out = []
    for p in tables.lire("postes", ordre="nom", organisation_id=organisation):
        out.append({"id": p["id"], "nom": p["nom"], "vu_le": p.get("vu_le"), "en_ligne": en_ligne(p),
                    "appareils": [{k: a.get(k) for k in ("udid", "plateforme", "modele", "etat", "vu_le")}
                                  for a in tables.lire("appareils", ordre="udid", poste_id=p["id"])]})
    return out


def poste_en_ligne(tables, organisation: str = "demo") -> dict | None:
    """Le poste en ligne vu le plus récemment (un seul poste servi à la fois tant qu'il n'y a pas de comptes)."""
    vivants = [p for p in tables.lire("postes", organisation_id=organisation) if en_ligne(p)]
    return max(vivants, key=lambda p: p.get("vu_le") or "") if vivants else None


def publier_appareils(tables, poste_id: str, appareils: dict) -> int:
    """Remplace les téléphones du poste par ceux que le connecteur voit (forme de list_devices de l'atelier)."""
    details = {d["udid"]: d.get("details", "") for d in appareils.get("android", [])}
    etats = {"device": "connecte", "unauthorized": "a_autoriser", "offline": "hors_ligne"}
    tous = appareils.get("android_tous") or [{"udid": u, "etat": "device"} for u in details]
    lignes = [{"udid": d["udid"], "plateforme": "android", "modele": details.get(d["udid"], "")[:200],
               "etat": etats.get(d.get("etat"), d.get("etat") or "connecte")} for d in tous]
    lignes += [{"udid": d["udid"], "plateforme": "ios", "modele": f"simulateur {d.get('nom', '')}".strip()}
               for d in appareils.get("ios_simulateurs", [])]
    lignes += [{"udid": u, "plateforme": "ios", "modele": "iPhone"} for u in appareils.get("ios_physiques", [])]
    tables.supprimer("appareils", poste_id=poste_id)
    for x in lignes:
        tables.inserer("appareils", {"etat": "connecte", **x, "poste_id": poste_id, "vu_le": _iso(_maintenant())})
    vu(tables, poste_id)
    return len(lignes)


# --------------------------------------------------------------------------- file des demandes
# Une demande peut porter une valeur saisie (miroir « Saisir », outil type_text) et sa réponse une image de l'écran :
# rien ne doit rester dans la base. Le corps est effacé dès que le poste prend la demande, la ligne supprimée dès que
# la réponse est lue ou que l'attente est abandonnée, et toute ligne de plus de PURGE_S est purgée (fonction coupée en
# pleine attente, poste qui ne répond jamais).
PURGE_S = 600
_purge = {"t": 0.0}


def purger(tables, force: bool = False) -> None:
    if not force and time.monotonic() - _purge["t"] < 60:
        return
    _purge["t"] = time.monotonic()
    tables.supprimer_avant("commandes", "cree_le", _iso(_maintenant() - timedelta(seconds=PURGE_S)))


def deposer(tables, poste_id: str, methode: str, chemin: str, corps: bytes = b"", type_contenu: str = "") -> str:
    purger(tables)
    cid = str(uuid.uuid4())
    tables.inserer("commandes", {"id": cid, "poste_id": poste_id, "methode": methode, "chemin": chemin,
                                 "corps": base64.b64encode(corps or b"").decode("ascii"), "type_contenu": type_contenu,
                                 "etat": "en_attente", "cree_le": _iso(_maintenant())})
    return cid


def prendre(tables, poste_id: str, maximum: int = 40, vu_aussi: bool = True) -> list[dict]:
    """Demandes en attente du poste, marquées « prise » en une seule mise à jour filtrée sur l'état (deux connecteurs ne
    prennent jamais la même). Les écritures (réponse à l'agent, lancement…) passent avant les lectures : les pages
    ouvertes relisent sans cesse (miroir de l'écran, activité), une écriture coincée derrière elles expirerait.
    Les lectures identiques sont fusionnées par le connecteur : en prendre beaucoup d'un coup ne coûte pas plus."""
    if vu_aussi:
        vu(tables, poste_id)
    attente = tables.lire("commandes", ordre="cree_le", poste_id=poste_id, etat="en_attente")
    if not attente:
        return []
    attente.sort(key=lambda c: c.get("methode") in ("GET", "HEAD"))  # tri stable : l'ordre d'arrivée reste dans chaque groupe
    choisies = attente[:maximum]
    prises = {str(x.get("id")) for x in tables.maj_ids("commandes", {"etat": "prise", "pris_le": _iso(_maintenant()), "corps": ""},
                                                        [c["id"] for c in choisies], etat="en_attente")}
    return [{k: c.get(k) for k in ("id", "methode", "chemin", "corps", "type_contenu", "cree_le")}
            for c in choisies if str(c["id"]) in prises]


def repondre(tables, poste_id: str, cid: str, statut: int, type_contenu: str, corps_b64: str) -> None:
    if len(corps_b64 or "") > TAILLE_MAX_REPONSE * 4 // 3 + 8:
        statut, type_contenu = 413, "application/json"
        corps_b64 = base64.b64encode(json.dumps({"detail": "Réponse du poste trop lourde pour être relayée."}).encode()).decode()
    if not tables.maj("commandes", {"etat": "finie", "statut": int(statut), "reponse_type": type_contenu,
                                    "reponse": corps_b64, "fini_le": _iso(_maintenant())}, id=cid, poste_id=poste_id):
        raise KeyError(f"Demande {cid} inconnue pour ce poste.")


def repondre_lot(tables, poste_id: str, reponses: list[dict]) -> dict:
    """Plusieurs réponses du poste en un seul appel (le connecteur les regroupe) : moins d'aller-retours vers l'API
    hébergée. Une demande déjà abandonnée par la page est comptée « perdue », sans erreur."""
    from concurrent.futures import ThreadPoolExecutor

    def une(r: dict) -> bool:
        try:
            repondre(tables, poste_id, str(r.get("id", "")), int(r.get("statut") or 500), str(r.get("type") or "application/json"),
                     str(r.get("corps") or ""))
            return True
        except KeyError:
            return False
    lot = [r for r in reponses or [] if isinstance(r, dict)][:100]
    if not lot:
        return {"rendues": 0, "perdues": 0}
    with ThreadPoolExecutor(min(8, len(lot))) as pool:
        ok = list(pool.map(une, lot))
    return {"rendues": sum(ok), "perdues": len(ok) - sum(ok)}


def attendre(tables, cid: str, delai_s: float = ATTENTE_REPONSE_S, pas_s: float = 0.4) -> dict | None:
    """Réponse du poste ({statut, type, corps}) ou None si le délai passe (la demande est alors supprimée : une réponse
    tardive du poste est refusée, rien n'est gardé)."""
    fin = time.monotonic() + delai_s
    while True:
        c = (tables.lire("commandes", id=cid) or [{}])[0]
        if c.get("etat") == "finie":
            tables.supprimer("commandes", id=cid)  # la réponse a servi : rien ne reste dans la base
            return {"statut": int(c.get("statut") or 500), "type": c.get("reponse_type") or "application/json",
                    "corps": base64.b64decode(c.get("reponse") or "")}
        if time.monotonic() >= fin:
            tables.supprimer("commandes", id=cid)  # abandonnée : ni la demande ni une réponse tardive ne restent
            return None
        # la plupart des réponses arrivent en moins de 2 s : relire vite au début, puis au pas normal
        time.sleep(min(pas_s, 0.15) if delai_s - (fin - time.monotonic()) < 2 else pas_s)
