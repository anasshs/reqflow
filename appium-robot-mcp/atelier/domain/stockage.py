"""Stockage hébergé d'un projet de tests (QA Intelligent sur Vercel, phase 1 : docs/HEBERGEMENT_VERCEL.md).

Principe du miroir : l'atelier lit et écrit ses fichiers de connaissance directement (plus de 400 accès dans
120 modules). Plutôt que de réécrire chacun, la version hébergée garde les fichiers dans Supabase et les recopie dans
un dossier de travail (/tmp sur Vercel) avant d'appeler les moteurs inchangés ; les fichiers modifiés sont ensuite
renvoyés. La version locale n'utilise pas ce module : le projet de tests reste un dossier du poste.

- Texte (YAML, JSON, JSONL, .feature, .md…) : table `documents`, collection « fichier », clé = chemin relatif,
  doc = {texte, sha}, version contrôlée (deux écritures concurrentes : la seconde est refusée, jamais écrasée).
- Images (vignettes, captures) : Storage Supabase, seau « projets », chemin <projet>/<chemin relatif> ; jamais
  recopiées en bloc, lues à la demande.
- Hors périmètre : code des tests (robot/, results/, Git : il reste sur le poste) et jeux de données (data/, valeurs
  de test possiblement sensibles), fichiers d'environnement et de secrets.

Bibliothèque standard seulement (urllib) : le module tourne aussi dans la fonction Vercel.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# Dossiers de connaissance d'un projet de tests (ce que l'interface affiche et que les moteurs relisent)
PERIMETRE = ("app_map", "bdd", "comportement", "conception", "connaissance", "couverture", "discovery", "gouvernance",
             "patrimoine", "pilotage", "studio", "validations", "analyses", "atelier_regles", "chatbot")
# Jamais dans la base : le référentiel de données de test (valeurs saisies pendant les sessions) ; la copie locale de
# Xray (patrimoine/) : Xray est lu par le poste avec le compte de l'utilisateur, le serveur n'en garde rien (décision
# de l'utilisateur du 2026-12-03).
EXCLUS = ("discovery/donnees", "patrimoine", "studio/demandes_cursor.json")  # + la file de demandes à l'agent du poste
EXT_TEXTE = {".yaml", ".yml", ".json", ".jsonl", ".md", ".feature", ".txt", ".csv", ".robot", ".resource", ".mdc"}
EXT_IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
FICHIERS_SANS_EXT = (".app_courante",)  # application choisie dans le projet (app_map/.app_courante)
SEAU = "projets"
# Historique des versions dans la base : gardé RETENTION_JOURS jours (variable QAI_RETENTION_HISTORIQUE_JOURS)
RETENTION_JOURS = int(os.environ.get("QAI_RETENTION_HISTORIQUE_JOURS") or 30)
_PURGE_HISTORIQUE = {"t": -1e9}
COLLECTION = "fichier"


class Conflit(Exception):
    """Le document a changé dans la base depuis sa recopie : l'écriture est refusée (rien n'est écrasé)."""


def sha(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def dans_le_perimetre(rel: str) -> bool:
    rel = rel.replace("\\", "/")
    if any(rel == e or rel.startswith(e + "/") for e in EXCLUS):
        return False
    morceaux = rel.split("/")
    if any(m.startswith(".env") or m in ("secrets", ".git") for m in morceaux):
        return False
    return morceaux[0] in PERIMETRE


def fichiers_locaux(dossier: Path) -> dict[str, Path]:
    """Fichiers de connaissance d'un dossier de projet, par chemin relatif (séparateur « / »)."""
    out: dict[str, Path] = {}
    for top in PERIMETRE:
        base = dossier / top
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.is_file():
                rel = p.relative_to(dossier).as_posix()
                if dans_le_perimetre(rel) and (p.suffix.lower() in (EXT_TEXTE | EXT_IMAGE) or p.name in FICHIERS_SANS_EXT):
                    out[rel] = p
    return out


# --------------------------------------------------------------------------- client Supabase (PostgREST + Storage)
class Supabase:
    def __init__(self, url: str | None = None, cle: str | None = None, delai: float = 20):
        self.url = (url or os.environ.get("SUPABASE_URL") or "").rstrip("/")
        self.cle = cle or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or ""
        if not (self.url and self.cle):
            raise RuntimeError("SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont nécessaires.")
        self.delai = delai

    def _appel(self, methode: str, chemin: str, corps=None, entetes: dict | None = None, brut: bytes | None = None):
        h = {"apikey": self.cle, "Authorization": f"Bearer {self.cle}", **(entetes or {})}
        data = brut
        if corps is not None:
            data = json.dumps(corps).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.url + chemin, data=data, method=methode, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=self.delai) as r:  # noqa: S310 — URL Supabase de la configuration
                contenu = r.read()
                if (r.headers.get("Content-Type") or "").startswith("application/json"):
                    return json.loads(contenu.decode("utf-8")) if contenu else None
                return contenu
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code == 409:
                raise Conflit(detail) from e
            raise RuntimeError(f"Supabase {methode} {chemin.split('?')[0]} : {e.code} {detail}") from e

    # documents
    def lister(self, projet: str, collection: str = COLLECTION, colonnes: str = "cle,version,doc") -> list[dict]:
        out, debut, page = [], 0, 500
        while True:
            q = urllib.parse.urlencode({"select": colonnes, "projet_id": f"eq.{projet}", "collection": f"eq.{collection}",
                                        "order": "cle.asc"})
            lot = self._appel("GET", f"/rest/v1/documents?{q}", entetes={"Range-Unit": "items", "Range": f"{debut}-{debut + page - 1}"}) or []
            out += lot
            if len(lot) < page:
                return out
            debut += page

    def lire_docs(self, projet: str, cles: list[str], collection: str = COLLECTION) -> list[dict]:
        """Texte de quelques fichiers seulement (cle, version, doc) : la synchronisation ne relit que ce qui a changé."""
        out = []
        for i in range(0, len(cles or []), 50):
            liste = ",".join('"' + str(c).replace("\\", "\\\\").replace('"', '\\"') + '"' for c in cles[i:i + 50])
            q = urllib.parse.urlencode({"select": "cle,version,doc", "projet_id": f"eq.{projet}", "collection": f"eq.{collection}",
                                        "cle": f"in.({liste})"})
            out += self._appel("GET", f"/rest/v1/documents?{q}") or []
        return out

    def inserer(self, projet: str, cle: str, doc: dict, par: str, collection: str = COLLECTION) -> int:
        self._appel("POST", "/rest/v1/documents", [{"projet_id": projet, "collection": collection, "cle": cle, "doc": doc,
                                                    "version": 1, "modifie_par": par}], entetes={"Prefer": "return=minimal"})
        return 1

    def mettre_a_jour(self, projet: str, cle: str, doc: dict, version: int, par: str, collection: str = COLLECTION) -> int:
        """Écrit si la version de la base est toujours `version` ; sinon Conflit."""
        q = urllib.parse.urlencode({"projet_id": f"eq.{projet}", "collection": f"eq.{collection}", "cle": f"eq.{cle}",
                                    "version": f"eq.{version}"})
        r = self._appel("PATCH", f"/rest/v1/documents?{q}", {"doc": doc, "version": version + 1, "modifie_par": par,
                                                              "modifie_le": "now()"}, entetes={"Prefer": "return=representation"})
        if not r:
            raise Conflit(f"{cle} : modifié ailleurs depuis la version {version}")
        return version + 1

    def supprimer(self, projet: str, cle: str, collection: str = COLLECTION) -> None:
        q = urllib.parse.urlencode({"projet_id": f"eq.{projet}", "collection": f"eq.{collection}", "cle": f"eq.{cle}"})
        self._appel("DELETE", f"/rest/v1/documents?{q}")

    def historiser(self, projet: str, cle: str, version: int, doc: dict | None, op: str, par: str) -> None:
        """Version gardée dans l'historique. Un fichier supprimé est effacé de l'historique aussi (il n'en reste qu'une
        trace sans contenu : qui, quand) ; au-delà de RETENTION_JOURS, les anciennes versions sont purgées."""
        if op == "suppression":
            q = urllib.parse.urlencode({"projet_id": f"eq.{projet}", "collection": f"eq.{COLLECTION}", "cle": f"eq.{cle}"})
            self._appel("DELETE", f"/rest/v1/documents_historique?{q}")
            doc = None
        self._appel("POST", "/rest/v1/documents_historique", [{"projet_id": projet, "collection": COLLECTION, "cle": cle,
                                                               "version": version, "doc": doc, "op": op, "par": par}],
                    entetes={"Prefer": "return=minimal"})
        self.purger_historique()

    def purger_historique(self, force: bool = False) -> None:
        import time
        from datetime import datetime, timedelta, timezone

        if not force and time.monotonic() - _PURGE_HISTORIQUE["t"] < 3600:
            return
        _PURGE_HISTORIQUE["t"] = time.monotonic()
        limite = (datetime.now(timezone.utc) - timedelta(days=RETENTION_JOURS)).isoformat(timespec="seconds")
        self._appel("DELETE", f"/rest/v1/documents_historique?{urllib.parse.urlencode({'date': f'lt.{limite}'})}")

    # Storage
    def assurer_seau(self) -> None:
        """Crée le seau privé des images s'il n'existe pas (aucune lecture publique : les images passent par l'API)."""
        try:
            self._appel("POST", "/storage/v1/bucket", {"id": SEAU, "name": SEAU, "public": False})
        except (Conflit, RuntimeError) as e:
            if "already exists" not in str(e).lower() and "duplicate" not in str(e).lower() and not isinstance(e, Conflit):
                raise

    def deposer_image(self, projet: str, rel: str, octets: bytes, type_mime: str) -> None:
        chemin = urllib.parse.quote(f"{projet}/{rel}")
        self._appel("POST", f"/storage/v1/object/{SEAU}/{chemin}", brut=octets,
                    entetes={"Content-Type": type_mime, "x-upsert": "true"})

    def lister_images(self, projet: str) -> list[str]:
        """Chemins relatifs (au projet) des images déposées, en parcourant les dossiers du seau."""
        out, a_voir = [], [""]
        while a_voir:
            sous = a_voir.pop()
            prefixe = f"{projet}/{sous}".rstrip("/")
            for o in self._appel("POST", f"/storage/v1/object/list/{SEAU}", {"prefix": prefixe, "limit": 1000}) or []:
                rel = f"{sous}{o['name']}"
                if o.get("id") is None:  # dossier
                    a_voir.append(rel + "/")
                else:
                    out.append(rel)
        return out

    def supprimer_images(self, projet: str, chemins: list[str]) -> None:
        for i in range(0, len(chemins), 100):
            self._appel("DELETE", f"/storage/v1/object/{SEAU}", {"prefixes": [f"{projet}/{c}" for c in chemins[i:i + 100]]})

    def lire_image(self, projet: str, rel: str) -> bytes:
        return self._appel("GET", f"/storage/v1/object/{SEAU}/{urllib.parse.quote(f'{projet}/{rel}')}")


def _mime(rel: str) -> str:
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
            ".gif": "image/gif"}.get(Path(rel).suffix.lower(), "application/octet-stream")


# --------------------------------------------------------------------------- miroir
def hydrater(base: Supabase, projet: str, dossier: Path) -> dict[str, dict]:
    """Recopie les fichiers texte du projet dans `dossier` ; rend le manifeste {chemin: {version, sha}} qui sert à
    savoir, après le travail des moteurs, ce qui a changé."""
    dossier.mkdir(parents=True, exist_ok=True)
    manifeste: dict[str, dict] = {}
    for d in base.lister(projet):
        rel = d["cle"]
        if not dans_le_perimetre(rel):
            continue
        cible = (dossier / rel).resolve()
        if dossier.resolve() not in cible.parents:  # clé forgée (« ../ ») : jamais écrite hors du dossier
            continue
        texte = (d.get("doc") or {}).get("texte", "")
        try:
            cible.parent.mkdir(parents=True, exist_ok=True)
            cible.write_text(texte, "utf-8", newline="")
        except OSError:  # chemin trop long ou nom refusé par le système : ce fichier manque au miroir, le reste est servi
            continue
        manifeste[rel] = {"version": d["version"], "sha": sha(texte)}
    return manifeste


def pousser(base: Supabase, projet: str, dossier: Path, manifeste: dict[str, dict], par: str = "atelier",
            images: bool = True, supprimer: bool = True) -> dict:
    """Envoie à la base ce qui a changé dans `dossier` depuis le manifeste : fichiers nouveaux, modifiés, supprimés.
    Un fichier modifié ailleurs entre-temps est compté en conflit et n'est pas écrasé."""
    bilan = {"ajoutes": 0, "modifies": 0, "supprimes": 0, "images": 0, "conflits": [], "ignores": 0}
    presents = fichiers_locaux(dossier)
    for rel, p in presents.items():
        ext = p.suffix.lower()
        if ext in EXT_IMAGE:
            if images and rel not in manifeste:
                base.deposer_image(projet, rel, p.read_bytes(), _mime(rel))
                manifeste[rel] = {"version": 0, "sha": "image"}
                bilan["images"] += 1
            continue
        try:
            texte = p.read_text("utf-8")
        except UnicodeDecodeError:
            bilan["ignores"] += 1
            continue
        h = sha(texte)
        connu = manifeste.get(rel)
        if connu and connu["sha"] == h:
            continue
        doc = {"texte": texte, "sha": h}
        try:
            if connu and connu["version"]:
                v = base.mettre_a_jour(projet, rel, doc, connu["version"], par)
                bilan["modifies"] += 1
            else:
                v = base.inserer(projet, rel, doc, par)
                bilan["ajoutes"] += 1
            base.historiser(projet, rel, v, doc, "ecriture", par)
            manifeste[rel] = {"version": v, "sha": h}
        except Conflit:
            bilan["conflits"].append(rel)
    for rel in [r for r, m in manifeste.items() if supprimer and r not in presents and m["sha"] != "image"]:
        base.supprimer(projet, rel)
        base.historiser(projet, rel, manifeste[rel]["version"], None, "suppression", par)
        manifeste.pop(rel)
        bilan["supprimes"] += 1
    return bilan


def nettoyer(base: Supabase, projet: str, par: str = "nettoyage") -> list[str]:
    """Efface de la base les fichiers sortis du périmètre (ex. patrimoine/ après la décision de ne plus l'héberger),
    historique compris. Rend les chemins effacés."""
    hors = [d["cle"] for d in base.lister(projet, colonnes="cle,version") if not dans_le_perimetre(d["cle"])]
    for rel in hors:
        base.supprimer(projet, rel)
        base.historiser(projet, rel, 0, None, "suppression", par)
    return hors


def importer(base: Supabase, projet: str, dossier: Path, par: str = "import", images: bool = True) -> dict:
    """Envoie un projet de tests du poste dans la base (première fois, ou complément : un fichier déjà présent et
    identique n'est pas renvoyé)."""
    manifeste = {d["cle"]: {"version": d["version"], "sha": (d.get("doc") or {}).get("sha", "")} for d in base.lister(projet)}
    if images:
        base.assurer_seau()
    bilan = pousser(base, projet, Path(dossier), manifeste, par, images, supprimer=False)  # un import n'efface rien
    bilan.pop("supprimes", None)
    return bilan


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Importe un projet de tests dans la base hébergée (Supabase).")
    ap.add_argument("--projet", required=True, help="identifiant du projet dans la base (table projets)")
    ap.add_argument("--dossier", required=True, help="dossier du projet de tests sur le poste")
    ap.add_argument("--sans-images", action="store_true", help="n'envoie pas les vignettes et captures")
    a = ap.parse_args(argv)
    print(json.dumps(importer(Supabase(), a.projet, Path(a.dossier), images=not a.sans_images), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
