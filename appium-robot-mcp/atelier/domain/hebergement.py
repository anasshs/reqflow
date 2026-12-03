"""Réglages d'hébergement d'un projet (QA Intelligent hébergé) : ce que le client accepte de mettre dans la base.

Rangés dans la base elle-même (documents, collection « reglage », clé « hebergement »), versionnés comme le reste.
- images : « vignettes » (défaut) — les vignettes des écrans de la carte (app_map/<app>/vignettes/e_<id>_<plateforme>.png)
  vont au Storage privé, pour les aperçus (écran de départ, carte, graphe) même quand aucun poste n'est en ligne ;
  « aucune » — aucune image dans la base : les aperçus passent par le connecteur du poste (affichés quand il est en
  ligne, « pas d'aperçu » sinon). Passer à « aucune » efface les images déjà déposées.
Les autres images (captures des sessions de l'agent, studio/…, miniatures recalculées) ne sont jamais déposées.
Le contrôle est fait côté serveur : un poste ne peut pas déposer une image que le réglage refuse.
"""
from __future__ import annotations

import re

COLLECTION = "reglage"
CLE = "hebergement"
DEFAUT = {"images": "vignettes"}
CHOIX = {"images": ("vignettes", "aucune")}
_VIGNETTE = re.compile(r"app_map/[^/]+/vignettes/e_[0-9a-f]{8}_(android|ios|web)\.png")


def lire(base, projet: str) -> dict:
    for d in base.lister(projet, collection=COLLECTION):
        if d["cle"] == CLE:
            return {**DEFAUT, **{k: v for k, v in (d.get("doc") or {}).items() if k in DEFAUT}}
    return dict(DEFAUT)


def ecrire(base, projet: str, changements: dict, par: str) -> dict:
    for k, v in changements.items():
        if k not in CHOIX or v not in CHOIX[k]:
            raise ValueError(f"Réglage refusé : {k} = {v!r} (choix : {CHOIX.get(k, ())})")
    actuel = {d["cle"]: d for d in base.lister(projet, collection=COLLECTION)}.get(CLE)
    nouveau = {**lire(base, projet), **changements}
    if actuel:
        base.mettre_a_jour(projet, CLE, nouveau, actuel["version"], par, collection=COLLECTION)
    else:
        base.inserer(projet, CLE, nouveau, par, collection=COLLECTION)
    if nouveau["images"] == "aucune":
        nouveau["images_effacees"] = effacer_images(base, projet)
    return nouveau


def image_partageable(rel: str, reglage: dict) -> bool:
    return reglage.get("images") == "vignettes" and bool(_VIGNETTE.fullmatch(rel.replace("\\", "/")))


def effacer_images(base, projet: str) -> int:
    chemins = base.lister_images(projet)
    if chemins:
        base.supprimer_images(projet, chemins)
    return len(chemins)
