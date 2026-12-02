"""Observation passive : chaque action faite pendant une session enregistre l'écran courant et la
transition dans la carte de l'application (MAP_PASSIVE=0 pour désactiver)."""
from __future__ import annotations

import os
import time

from atelier.discovery import carte, session
from atelier.domain import evenements

MAP_PASSIF = os.environ.get("MAP_PASSIVE", "1") != "0"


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


def attendre_stable(timeout: float = 4.0) -> list[dict]:
    """Attend que l'écran ne bouge plus (fin d'animation / de chargement) avant de l'identifier."""
    els = session.current_elements(150)
    prev, t0 = None, time.time()
    while time.time() - t0 < timeout:
        sig = carte.signature(els)
        if sig == prev:
            return els
        prev = sig
        time.sleep(0.6)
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
    els = attendre_stable()
    sig0 = avant.get("signature") or ""
    t0 = time.time()
    while sig0 and carte.signature(els) == sig0 and time.time() - t0 < delai:
        time.sleep(0.5)
        els = attendre_stable()
    return els


def avec_carte(action: dict, fn):
    """Exécute une action et enregistre la transition observée (si l'écran change, tout de suite ou un peu plus tard)."""
    if not carte_active():
        return fn()
    sig_avant = ""
    try:
        els_avant = session.current_elements(150)
        sig_avant = carte.signature(els_avant)
        avant = observer(els_avant)  # rattache aussi le geste précédent si l'écran a changé depuis
    except Exception:
        avant = None
    _attente.clear()
    t0 = time.time()
    res = fn()
    try:
        plat = session.etat["platform"]
        els = _attendre_changement({"signature": sig_avant} if avant else {}) if action.get("type") == "tap" else attendre_stable()
        apres = observer(els)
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
