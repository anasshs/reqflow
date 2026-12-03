"""Actions sur le device ou le navigateur, avec surlignage de la cible et carte passive."""
from __future__ import annotations

from atelier.discovery import session
from atelier.discovery.observation import avec_carte


def open_url(url: str) -> dict:
    if not session.is_web():
        raise RuntimeError("open_url est réservé aux sessions web.")
    info = avec_carte({"type": "open_url", "url": url}, lambda: session.webb().goto(url))
    session.action_faite("open_url", {"url": url})
    return info


def tap(locator: str, timeout: float = 10) -> str:
    session.montrer_cible(locator, "tap")
    avec_carte({"type": "tap", "locator": locator}, lambda: session.click_raw(locator, timeout))
    session.action_faite("tap", {"locator": locator})
    return f"Tap effectué sur {locator}"


def type_text(locator: str, text: str, clear: bool = True, hide_keyboard: bool = True, affiche: str | None = None) -> str:
    """affiche : texte publié à la place de la valeur saisie (référence {{var:CLE}} d'une donnée résolue côté serveur)."""
    session.montrer_cible(locator, "saisie")

    def saisir():
        if session.is_web():
            session.webb().fill(locator, text, clear)
            return
        el = session.find(locator)
        if clear:
            el.clear()
        el.send_keys(text)
        if hide_keyboard:
            try:
                session.driver().hide_keyboard()
            except Exception:
                pass
    avec_carte({"type": "type_text", "locator": locator}, saisir)  # la valeur saisie n'est jamais stockée
    session.action_faite("type_text", {"locator": locator, "text": text if affiche is None else affiche})
    return f"Saisie effectuée dans {locator}"


MASQUE = "••••"


def masquer(message: str, *valeurs: str) -> str:
    """Message d'erreur sans les valeurs saisies (Appium recopie parfois le texte envoyé dans son erreur)."""
    m = str(message)
    for v in sorted({str(x) for x in valeurs if x not in (None, "") and len(str(x)) >= 2}, key=len, reverse=True):
        m = m.replace(v, MASQUE)
    return m


def type_on_keypad(modele: str, texte: str, valider: str = "", affiche: str | None = None) -> str:
    """Code tapé sur un clavier propre à l'application (touches à toucher une à une), là où un champ n'accepte pas de
    saisie. modele : locator d'une touche avec {c} à la place du caractère. Ni la valeur ni les touches touchées ne sont
    publiées ou renvoyées : une erreur dit seulement le rang de la touche introuvable."""
    if "{c}" not in (modele or ""):
        raise ValueError("key_locator doit contenir {c} à la place du chiffre (ex. id=com.appli:id/key{c}, "
                         'ou xpath=//*[@text="{c}"]).')
    texte = str(texte or "")
    if not texte:
        raise ValueError("Valeur vide : rien à taper.")

    def saisir():
        for i, c in enumerate(texte, 1):
            try:
                session.click_raw(modele.replace("{c}", c), 10)
            except Exception:  # noqa: BLE001 — l'erreur d'origine nommerait la touche, donc le chiffre
                raise RuntimeError(f"Touche {i}/{len(texte)} du code introuvable avec {modele} (valeur masquée).") from None
        if valider:
            session.click_raw(valider, 10)
    avec_carte({"type": "type_on_keypad", "locator": modele}, saisir)  # la valeur tapée n'est jamais stockée
    session.action_faite("type_on_keypad", {"locator": modele, "text": affiche if affiche is not None else MASQUE})
    return f"Code de {len(texte)} caractère(s) tapé sur le clavier ({modele})" + (f", puis {valider} touché" if valider else "")


def swipe(direction: str = "up", ratio: float = 0.6, duration_ms: int = 600) -> str:
    if session.is_web():
        avec_carte({"type": "swipe", "direction": direction}, lambda: session.webb().scroll(direction, ratio))
        session.action_faite("swipe", {"direction": direction})
        return f"Défilement {direction} effectué"
    size = session.driver().get_window_size()
    w, h = size["width"], size["height"]
    cx, cy, dx, dy = w // 2, h // 2, int(w * ratio / 2), int(h * ratio / 2)
    moves = {"up": (cx, cy + dy, cx, cy - dy), "down": (cx, cy - dy, cx, cy + dy),
             "left": (cx + dx, cy, cx - dx, cy), "right": (cx - dx, cy, cx + dx, cy)}
    if direction not in moves:
        raise ValueError("direction : up, down, left ou right")
    avec_carte({"type": "swipe", "direction": direction},
               lambda: session.driver().swipe(*moves[direction], duration_ms))
    session.action_faite("swipe", {"direction": direction})
    return f"Swipe {direction} effectué"


def press_back() -> str:
    avec_carte({"type": "press_back"}, session.back_raw)
    session.action_faite("press_back", {})
    return "Retour effectué"


def wait_for(locator: str, timeout: float = 15) -> str:
    session.montrer_cible(locator, "attente")
    if session.is_web():
        session.webb().wait(locator, timeout)
    else:
        session.find(locator, timeout)
    return f"{locator} présent"
