"""Observation passive : chaque action faite pendant une session enregistre l'écran courant et la
transition dans la carte de l'application (MAP_PASSIVE=0 pour désactiver)."""
from __future__ import annotations

import os
import threading
import time

from atelier.discovery import carte, session
from atelier.domain import evenements

MAP_PASSIF = os.environ.get("MAP_PASSIVE", "1") != "0"

# Lectures d'écran partagées pendant un geste : la classification de l'action (apprentissage.action_mcp), le surlignage de la
# cible et la carte (avec_carte) lisaient chacun l'écran avant ET après le geste (5 à 6 lectures d'environ 1 s par tap sur
# mobile). Pendant un geste, la lecture d'avant et celle d'après (écran stabilisé) sont faites une fois et partagées.
_local = threading.local()
# Dernier écran stabilisé après un geste : discovery_ecran_courant appelé juste après le réutilise au lieu de relire.
_dernier: dict = {}
FRAICHEUR_S = 3.0


class lecture_partagee:
    """Contexte d'un geste : « avant_els » / « avant_obs » posés par l'appelant, « apres_els » / « apres_obs » rendus."""

    def __enter__(self) -> dict:
        self._prec = getattr(_local, "lu", None)
        _local.lu = {}
        return _local.lu

    def __exit__(self, *exc) -> None:
        _local.lu = self._prec


def lu_en_cours() -> dict | None:
    return getattr(_local, "lu", None)


def dernier_ecran_frais() -> tuple[list[dict], dict | None] | None:
    """(éléments, observation) du dernier écran stabilisé après un geste, s'il date de moins de FRAICHEUR_S secondes
    et qu'aucun autre geste n'a eu lieu depuis ; sinon None (il faut relire l'écran)."""
    d = dict(_dernier)
    if not d or time.time() - d.get("t", 0) > FRAICHEUR_S:
        return None
    return d["els"], d.get("obs")


def oublier_dernier_ecran() -> None:
    _dernier.clear()


def carte_active() -> bool:
    try:
        return MAP_PASSIF and bool(session.etat["platform"]) and bool(carte.app_courante())
    except Exception:
        return False


def contexte() -> str:
    try:
        if session.is_web():
            return carte.motif_url(session.webb().info()["url"])
        if session.etat["platform"] == "android":
            return session.driver().current_activity or ""
    except Exception:
        pass
    return ""


def attendre_stable(timeout: float = 4.0, els: list[dict] | None = None) -> list[dict]:
    """Attend que l'écran ne bouge plus (fin d'animation / de chargement) avant de l'identifier : deux relevés
    identiques de suite. els : premier relevé déjà fait par l'appelant (évite une lecture)."""
    if els is None:
        els = session.current_elements(150)
    prev, t0 = None, time.time()
    while time.time() - t0 < timeout:
        sig = carte.signature(els)
        if sig == prev:
            return els
        prev = sig
        time.sleep(0.4)
        els = session.current_elements(150)
    return els


def hors_application() -> str:
    """Paquet Android au premier plan quand ce n'est pas celui de l'application (bureau, réglages, autre app) ; vide
    sinon, ou si on ne sait pas le dire (web, iOS, paquet non déclaré, driver muet)."""
    try:
        if session.etat.get("platform") != "android" or session.etat.get("driver") is None:
            return ""
        attendu = ((carte.config_app().get("android") or {}).get("app_package") or "").strip()
        courant = (session.driver().current_package or "").strip()
        return courant if attendu and courant and courant != attendu else ""
    except Exception:  # noqa: BLE001 - dans le doute, on observe comme avant
        return ""


def observer(els: list[dict] | None = None, test_key: str | None = None) -> dict | None:
    """Observe l'écran courant dans la carte (créé s'il est inconnu). Hors de l'application (bureau Android, autre
    app) : rien n'est enregistré, pour ne pas ajouter d'écran fantôme à la carte."""
    if not carte_active() or hors_application():
        return None
    if els is not None and not els:  # page vide (en cours de chargement) : jamais un écran de la carte
        return None
    obs = carte.observer(els if els is not None else session.current_elements(150), session.etat["platform"],
                         contexte(), build=carte.config_app().get("build", ""),
                         vignette_cb=session.screenshot_png, test_key=test_key)
    if obs.get("nouveau"):
        evenements.publier({"type": "carte_change", "ecran": obs})
    t = _rattacher_action_en_attente(obs)
    if t:
        obs = {**obs, "transition_attente": t}
    return obs


# Un geste dont l'écran n'a pas encore changé quand on le relit (page web qui change sans recharger l'onglet, écran
# mobile lent) : il est gardé ici. La prochaine observation qui trouve un autre écran, sans autre geste entre-temps et
# dans ce délai, enregistre la transition avec CE geste — sinon l'écran arrivé ensuite resterait sans entrée.
ATTENTE_VALABLE_S = 20.0
GESTES_EN_ATTENTE = ("tap", "press_back", "open_url")
_attente: dict = {}


def oublier_geste_en_attente() -> None:
    """Début ou fin de session : un geste d'avant ne doit rien expliquer de ce qui suit."""
    _attente.clear()


def _rattacher_action_en_attente(obs: dict | None) -> list[str] | None:
    a = dict(_attente)
    if not a or not obs or not obs.get("id"):
        return None
    try:
        app = carte.app_courante()
    except Exception:  # noqa: BLE001
        app = ""
    if time.time() - a["t"] > ATTENTE_VALABLE_S or a.get("app") != app:  # trop vieux, ou geste d'une autre application
        _attente.clear()
        return None
    if obs["id"] == a["de"]:
        return None
    _attente.clear()
    try:
        carte.enregistrer_transition(a["de"], obs["id"], a["plateforme"], a["action"], duree_ms=int((time.time() - a["t"]) * 1000))
        evenements.publier({"type": "carte_change", "transition": [a["de"], obs["id"]]})
        return [a["de"], obs["id"]]
    except Exception:  # noqa: BLE001 — l'observation ne doit jamais échouer pour une transition
        return None


def _attendre_changement(avant: dict, delai: float = 2.0) -> list[dict]:
    """Après un geste qui mène souvent ailleurs (tap) : laisse à l'écran le temps de changer avant de le déclarer stable.
    Une page encore identique au relevé d'avant n'est pas « stable », elle n'a pas encore commencé à changer."""
    els = session.current_elements(150)
    sig0 = avant.get("signature") or ""
    t0 = time.time()
    while sig0 and carte.signature(els) == sig0 and time.time() - t0 < delai:  # un relevé par tour tant que rien ne bouge
        time.sleep(0.4)
        els = session.current_elements(150)
    return attendre_stable(els=els)


def avec_carte(action: dict, fn):
    """Exécute une action et enregistre la transition observée (si l'écran change, tout de suite ou un peu plus tard)."""
    if not carte_active():
        return fn()
    sig_avant = ""
    lu = lu_en_cours()
    _dernier.clear()
    try:
        if lu is not None and "avant_els" in lu:  # déjà lu (et observé) par l'appelant pour ce geste
            els_avant, avant = lu["avant_els"], lu.get("avant_obs")
        else:
            els_avant = session.current_elements(150)
            avant = observer(els_avant)  # rattache aussi le geste précédent si l'écran a changé depuis
        sig_avant = carte.signature(els_avant)
    except Exception:
        avant = None
    _attente.clear()
    t0 = time.time()
    res = fn()
    try:
        plat = session.etat["platform"]
        els = _attendre_changement({"signature": sig_avant} if avant else {}) if action.get("type") == "tap" else attendre_stable()
        apres = observer(els)
        if lu is not None:
            lu.update(apres_els=els, apres_obs=apres)
        _dernier.update(els=els, obs=apres, t=time.time())
        if avant and apres and avant["id"] != apres["id"]:
            action["cle"] = carte.cle_pour_locator(avant["id"], action.get("locator", ""), plat)
            carte.enregistrer_transition(avant["id"], apres["id"], plat, action,
                                         duree_ms=int((time.time() - t0) * 1000))
            evenements.publier({"type": "carte_change", "transition": [avant["id"], apres["id"]]})
        elif avant and apres and action.get("type") in GESTES_EN_ATTENTE:
            a = dict(action)
            try:
                a["cle"] = carte.cle_pour_locator(avant["id"], action.get("locator", ""), plat)
            except Exception:  # noqa: BLE001
                pass
            _attente.update({"de": avant["id"], "action": a, "plateforme": plat, "t": time.time(), "app": carte.app_courante()})
    except Exception:
        pass
    return res
