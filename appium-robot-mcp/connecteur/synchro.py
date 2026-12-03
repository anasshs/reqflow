"""Synchronisation de la connaissance entre le projet du connecteur et la base hébergée.

Le connecteur n'a pas la clé de la base : il passe par l'API hébergée (/api/connecteur/base), qui applique les mêmes
opérations que le magasin de connaissance (atelier/domain/stockage.py) sur le projet actif. Les fonctions hydrater /
pousser de stockage sont donc réutilisées telles quelles, avec BaseParAPI à la place de Supabase.

- au démarrage : la connaissance de la base est recopiée dans le projet du poste (le code des tests n'est pas touché) ;
- après chaque demande relayée qui écrit, puis toutes les 5 s : ce que l'atelier du poste a changé part à la base ;
- toutes les 15 s : ce qui a changé dans la base (écrans hébergés) est recopié, si le fichier du poste n'a pas bougé.
Un fichier changé des deux côtés est un conflit : rien n'est écrasé, il est signalé.
"""
from __future__ import annotations

import base64
import threading
import urllib.error
from pathlib import Path

from atelier.domain import stockage


class BaseParAPI:
    """Même contrat que stockage.Supabase (lister, inserer, mettre_a_jour, supprimer, historiser, deposer_image), par
    l'API hébergée. Le projet passé est ignoré par le serveur (projet actif de la base)."""

    def __init__(self, nuage):
        self.nuage = nuage

    def _op(self, operation: str, **args):
        try:
            return self.nuage.appel("POST", "/api/connecteur/base", {"op": operation, "args": args}, delai=60)["resultat"]
        except urllib.error.HTTPError as e:
            if e.code == 409:
                raise stockage.Conflit(operation) from e
            raise RuntimeError(f"QA Intelligent : {operation} refusé ({e.code})") from e

    def lister(self, projet: str, **_):
        return self._op("lister") or []

    def versions(self) -> list[dict] | None:
        """(cle, version) de tous les fichiers, sans leur texte ; None si l'API hébergée ne connaît pas l'opération."""
        try:
            return self._op("versions") or []
        except RuntimeError:
            return None

    def lire_docs(self, cles: list[str]) -> list[dict]:
        return self._op("lire_docs", cles=cles) or []

    def inserer(self, projet: str, cle: str, doc: dict, par: str, **_):
        return self._op("inserer", cle=cle, doc=doc)

    def mettre_a_jour(self, projet: str, cle: str, doc: dict, version: int, par: str, **_):
        return self._op("mettre_a_jour", cle=cle, doc=doc, version=version)

    def supprimer(self, projet: str, cle: str, **_):
        return self._op("supprimer", cle=cle)

    def historiser(self, projet: str, cle: str, version: int, doc, op: str, par: str):
        return self._op("historiser", cle=cle, version=version, doc=doc, op=op)

    def deposer_image(self, projet: str, rel: str, octets: bytes, type_mime: str):
        if len(octets) > 3_000_000:
            return None  # au-delà de la limite d'une requête hébergée : l'image reste sur le poste
        return self._op("deposer_image", rel=rel, octets=base64.b64encode(octets).decode("ascii"), type_mime=type_mime)


class Synchro:
    def __init__(self, base, dossier: Path, journal=print):
        self.base, self.dossier, self.journal = base, Path(dossier), journal
        self.manifeste: dict[str, dict] = {}
        self.verrou = threading.Lock()

    def demarrer(self) -> int:
        """Recopie la connaissance de la base dans le projet du poste ; rend le nombre de fichiers reçus."""
        with self.verrou:
            self.manifeste = stockage.hydrater(self.base, "", self.dossier)
            # fichiers du poste déjà dans le périmètre mais absents de la base : envoyés au premier pousser()
            return len(self.manifeste)

    def pousser(self) -> dict:
        with self.verrou:
            bilan = stockage.pousser(self.base, "", self.dossier, self.manifeste, par="connecteur", supprimer=True)
        envoyes = bilan["ajoutes"] + bilan["modifies"] + bilan["supprimes"] + bilan["images"]
        if envoyes or bilan["conflits"]:
            self.journal(f"Connaissance envoyée : {bilan['ajoutes']} ajouts, {bilan['modifies']} modifications, "
                         f"{bilan['supprimes']} suppressions, {bilan['images']} images"
                         + (f" ; conflits : {', '.join(bilan['conflits'][:5])}" if bilan["conflits"] else ""))
        return bilan

    def tirer(self) -> int:
        """Recopie les fichiers plus récents dans la base, si le fichier du poste n'a pas changé depuis sa dernière
        synchronisation (sinon conflit signalé au prochain pousser)."""
        recus = 0
        legere = getattr(self.base, "versions", None)
        liste = legere() if legere else None
        if liste is not None:  # liste légère : seul le texte des fichiers plus récents que le manifeste est relu
            a_lire = [d["cle"] for d in liste if stockage.dans_le_perimetre(d["cle"])
                      and not ((self.manifeste.get(d["cle"]) or {}).get("version", -1) >= d["version"])]
            liste = self.base.lire_docs(a_lire) if a_lire else []
        else:
            liste = self.base.lister("")
        with self.verrou:
            for d in liste:
                rel, v = d["cle"], d["version"]
                connu = self.manifeste.get(rel)
                if not stockage.dans_le_perimetre(rel) or (connu and connu["version"] >= v):
                    continue
                cible = (self.dossier / rel).resolve()
                if self.dossier.resolve() not in cible.parents:
                    continue
                if connu and cible.exists():
                    try:
                        if stockage.sha(cible.read_text("utf-8")) != connu["sha"]:
                            continue  # changé ici aussi : conflit, rien n'est écrasé
                    except (OSError, UnicodeDecodeError):
                        continue
                texte = (d.get("doc") or {}).get("texte", "")
                try:
                    cible.parent.mkdir(parents=True, exist_ok=True)
                    cible.write_text(texte, "utf-8", newline="")
                except OSError:
                    continue
                self.manifeste[rel] = {"version": v, "sha": stockage.sha(texte)}
                recus += 1
        if recus:
            self.journal(f"Connaissance reçue de QA Intelligent : {recus} fichier(s)")
        return recus
