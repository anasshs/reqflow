"""Code tapé sur un clavier propre à l'application (type_on_keypad) : chaque chiffre de la valeur du jeu de données est
touché, sans que la valeur ni les touches touchées ne sortent (retour de l'outil, événements, erreurs)."""
import pytest


@pytest.fixture
def faux(monkeypatch):
    from atelier.discovery import actions, session

    touches, faites = [], []
    monkeypatch.setattr(session, "click_raw", lambda loc, t=5: touches.append(loc))
    monkeypatch.setattr(session, "action_faite", lambda nom, args: faites.append((nom, args)))
    monkeypatch.setattr(actions, "avec_carte", lambda action, fn: fn())
    return {"touches": touches, "faites": faites, "actions": actions, "session": session}


def test_chaque_chiffre_est_touche(faux):
    r = faux["actions"].type_on_keypad("id=app:id/key{c}", "4071", "id=app:id/valider", affiche="{{var:PIN_OBA}}")
    assert faux["touches"] == ["id=app:id/key4", "id=app:id/key0", "id=app:id/key7", "id=app:id/key1", "id=app:id/valider"]
    assert "4071" not in r and faux["faites"] == [("type_on_keypad", {"locator": "id=app:id/key{c}", "text": "{{var:PIN_OBA}}"})]


def test_modele_sans_c_refuse(faux):
    with pytest.raises(ValueError, match=r"\{c\}"):
        faux["actions"].type_on_keypad("id=app:id/key", "12")


def test_touche_introuvable_sans_le_chiffre(faux, monkeypatch):
    def click(loc, t=5):
        if loc.endswith("7"):
            raise RuntimeError(f"Element {loc} not found")
    monkeypatch.setattr(faux["session"], "click_raw", click)
    with pytest.raises(RuntimeError) as e:
        faux["actions"].type_on_keypad("id=app:id/key{c}", "4071")
    assert "3/4" in str(e.value) and "key7" not in str(e.value) and e.value.__cause__ is None


def test_masquer():
    from atelier.discovery import actions

    assert actions.masquer("Cannot set the element to '4071'. Did you interact?", "4071") == \
        "Cannot set the element to '••••'. Did you interact?"
    assert actions.masquer("rien", "", None) == "rien"


def test_outil_mcp_resout_la_variable_et_masque_les_erreurs(faux, monkeypatch):
    from atelier.adapters import facade
    from atelier.discovery import apprentissage, donnees

    monkeypatch.setattr(apprentissage, "action_mcp", lambda nom, loc, fn, affiche="": fn())
    monkeypatch.setattr(donnees, "resoudre_saisie", lambda t, loc="": "4071" if t == "{{var:PIN_OBA}}" else t)
    r = facade.type_on_keypad("id=app:id/key{c}", "{{var:PIN_OBA}}")
    assert "4071" not in r and len(faux["touches"]) == 4
    assert faux["faites"][-1][1]["text"] == "{{var:PIN_OBA}}"

    def appium(locator, texte, *a, **k):
        raise RuntimeError(f"InvalidElementStateException: Cannot set the element to '{texte}'")
    monkeypatch.setattr(faux["actions"], "type_text", appium)
    with pytest.raises(RuntimeError) as e:
        facade.type_text("id=app:id/pin1", "{{var:PIN_OBA}}")
    assert "4071" not in str(e.value) and "••••" in str(e.value)
