"""Bibliothèque Robot du module chatbot : lit la réponse du bot dans la hiérarchie de l'écran (page source Appium) et
écrit le résultat de chaque cas. Aucune décision ici : la qualification se fait après le run (campagne.qualifier).

Lecture d'une réponse (identifiants courts donnés par chatbot/config.yaml) :
- le fil des messages est l'élément `conteneur` ; ses enfants directs sont des bulles ou des widgets ;
- la réponse au dernier message = ce qui suit la dernière bulle de l'utilisateur ; si elle a défilé hors de l'écran, le
  dernier bloc de réponse visible (un bloc se termine par l'élément `fin_reponse`) ;
- textes du bot : éléments `texte_bot` ; widget : identifiant de l'enfant du fil qui n'est ni une bulle ni ignoré ;
  boutons proposés : éléments `actions`. Le contenu des listes (noms, numéros de compte) n'est PAS relevé."""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

_NUMERO = re.compile(r"\d{6,}")


def _court(rid: str) -> str:
    return (rid or "").split("/")[-1]


def _norm(t: str) -> str:
    return " ".join(str(t or "").split()).casefold()


def lire_reponse(source: str, cfg: dict, message: str = "") -> dict:
    """{trouve, complet, textes, widget, widgets, actions} de la réponse du bot au dernier message (voir le module)."""
    vide = {"trouve": False, "complet": False, "ancre": False, "textes": [], "widget": "", "widgets": [], "actions": []}
    try:
        racine = ET.fromstring(source.encode("utf-8"))
    except ET.ParseError:
        return vide
    fil = next((n for n in racine.iter() if _court(n.attrib.get("resource-id", "")) == cfg.get("conteneur")), None)
    if fil is None:
        return vide
    id_user, id_bot, id_actions, id_fin = cfg.get("message_utilisateur"), cfg.get("texte_bot"), cfg.get("actions"), cfg.get("fin_reponse")
    ignorer = set(cfg.get("ignorer") or [])

    def a(n, ident):
        return ident and _court(n.attrib.get("resource-id", "")) == ident

    enfants = list(fil)
    est_user = [any(a(x, id_user) and (x.attrib.get("text") or "").strip() and not any(a(y, id_bot) for y in e.iter())
                    for x in e.iter()) for e in enfants]
    # après la dernière bulle de l'utilisateur qui porte le message envoyé (sinon la dernière bulle de l'utilisateur)
    debut = -1
    for i, e in enumerate(enfants):
        if est_user[i] and (not message or any(_norm(x.attrib.get("text")) == _norm(message) for x in e.iter())):
            debut = i
    ancre = debut >= 0 and bool(message)  # la bulle du message envoyé est à l'écran : ce qui la suit est SA réponse
    if debut < 0:
        debut = max((i for i, u in enumerate(est_user) if u), default=-1)
    reponse = enfants[debut + 1:]
    if debut < 0 and id_fin:  # la bulle de l'utilisateur a défilé hors de l'écran : le dernier bloc de réponse visible
        fins = [i for i, e in enumerate(enfants) if any(a(x, id_fin) for x in e.iter())]
        reponse = enfants[(fins[-2] + 1) if len(fins) > 1 else 0:]
    textes, widgets, actions, complet = [], [], [], False
    for e in reponse:
        # identifiant de l'enfant du fil : le sien, sinon celui du premier descendant qui en porte un (enveloppe sans id)
        rid = next((_court(x.attrib["resource-id"]) for x in e.iter() if x.attrib.get("resource-id")), "")
        bot = [x for x in e.iter() if a(x, id_bot) and (x.attrib.get("text") or "").strip()]
        for x in bot:
            t = _NUMERO.sub("<numéro>", " ".join(x.attrib["text"].split()))
            if t not in textes:
                textes.append(t)
        if rid and rid not in ignorer and rid not in widgets:  # ni une bulle de texte ni un élément ignoré : un widget
            widgets.append(rid)
        for x in e.iter():
            if a(x, id_actions) and (x.attrib.get("text") or "").strip() and x.attrib["text"].strip() not in actions:
                actions.append(x.attrib["text"].strip())
            if a(x, id_fin):
                complet = True
    return {"trouve": bool(textes or widgets), "complet": complet, "ancre": ancre, "textes": textes, "widget": widgets[0] if widgets else "",
            "widgets": widgets, "actions": actions}


class ChatbotLib:
    """Keywords Robot : attendre et lire la réponse, écrire le résultat du cas."""

    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self, dossier: str = "", config: str = ""):
        self.dossier = Path(dossier) if dossier else None
        self.cfg = json.loads(Path(config).read_text("utf-8")) if config else {}
        self.avant = None  # ce que le fil montrait avant l'envoi du message en cours

    def _appium(self):
        from robot.libraries.BuiltIn import BuiltIn

        return BuiltIn().get_library_instance("AppiumLibrary")

    def noter_l_etat_du_chatbot(self) -> None:
        """À appeler AVANT d'envoyer un message : retient ce que le fil montre, pour ne pas prendre l'ancienne réponse
        pour la nouvelle quand la bulle du message défile hors de l'écran."""
        self.avant = self._contenu(lire_reponse(self._appium().get_source(), self.cfg))

    @staticmethod
    def _contenu(r: dict) -> tuple:
        return (tuple(r.get("textes") or []), tuple(r.get("widgets") or []), tuple(r.get("actions") or []))

    def attendre_la_reponse_du_chatbot(self, message: str = "", delai_s: float | None = None) -> dict:
        """Relit l'écran jusqu'à une réponse stable deux lectures de suite (le bot écrit son texte peu à peu), ou le délai.
        Une réponse n'est acceptée que si elle suit la bulle du message envoyé, ou si elle diffère de ce que le fil
        montrait avant l'envoi ; sinon elle est rendue « incertaine » (identique à la précédente : à relire)."""
        fin = time.time() + float(delai_s or self.cfg.get("attente_s") or 30)
        precedent, r = None, lire_reponse("", self.cfg)
        while time.time() < fin:
            r = lire_reponse(self._appium().get_source(), self.cfg, message)
            nouvelle = r["ancre"] or self.avant is None or self._contenu(r) != self.avant
            if r["trouve"] and nouvelle and r == precedent:  # deux lectures identiques : le texte du bot a fini de s'écrire
                return {**r, "incertain": False}
            precedent = r if (r["trouve"] and nouvelle) else None
            time.sleep(1.5)
        return {**r, "incertain": bool(r["trouve"] and not r["ancre"] and self.avant is not None and self._contenu(r) == self.avant)}

    def ecrire_le_resultat_du_cas(self, cas: str, message: str, reponse: dict | None = None, capture: str = "", erreur: str = "",
                                  duree_s: float = 0) -> None:
        """Ajoute une ligne à resultats.jsonl de la campagne (une par cas ; relue après le run pour qualifier)."""
        if not self.dossier:
            return
        ligne = {"cas": cas, "message": message, "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "duree_s": round(float(duree_s or 0), 1),
                 "capture": capture, "erreur": str(erreur or "")[:400], **(reponse or {"trouve": False, "textes": [], "widget": "", "widgets": [], "actions": []})}
        self.avant = None
        with (self.dossier / "resultats.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")

    def terminer_la_campagne(self) -> None:
        """Marque la fin du run de la campagne (lu par l'atelier pour passer à la qualification)."""
        if self.dossier:
            (self.dossier / "fin.json").write_text(json.dumps({"date": time.strftime("%Y-%m-%dT%H:%M:%S")}), "utf-8")


lib_robot = ChatbotLib  # Robot importe la bibliothèque par son chemin : il cherche une classe du nom du fichier
