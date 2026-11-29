"""
Listener Robot Framework (API v3) — cartographie pendant les runs (tests mobiles AppiumLibrary).

    robot --listener /chemin/cartographie_listener.py:<slug_application> tests/

Après chaque action AppiumLibrary (Click Element, Input Text, Tap…), l'écran est identifié dans la carte de
l'application, l'élément manipulé est noté sur son écran (même si l'écran ne change pas : case cochée, saisie) et, si
l'écran change, la transition est enregistrée (action réelle, élément, étape métier, test qui l'a traversée). Chaque test laisse
aussi sa TRACE : la suite des écrans traversés, phase par phase (préambule « Étant donné » / corps « Quand », « Alors »),
les vérifications réussies (résultats attendus), les données saisies (référence de variable, jamais la valeur) et, s'il
échoue, son POINT DE RUPTURE (écran atteint, message). La carte s'en sert pour les chemins réels du MBT, les points de
départ, les postconditions et la maintenance.

Le run n'est jamais interrompu par la cartographie (erreurs ignorées).
Web (Browser library) : la carte web se construit pendant les sessions du MCP.
"""
from __future__ import annotations

import os
import re
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

ACTIONS = {"click element", "click button", "click text", "tap", "click a point", "input text",
           "input password", "go back", "press keycode", "swipe", "swipe by percent", "scroll",
           "scroll down", "scroll up", "click element at coordinates"}
# vérifications (résultat attendu à un endroit du parcours) : AppiumLibrary et keywords du dépôt « Vérifier … »
VERIFS = re.compile(r"(?i)^(element should|page should contain|wait until (page contains|element is visible)|"
                    r"element (text|attribute) should|v[ée]rifier |.* est affich[ée]e?s?$|.* sont affich[ée]e?s$)")
CORPS = re.compile(r"(?i)^(when|then|quand|lorsque|alors)\s+")
PREAMBULE = re.compile(r"(?i)^(given|[ée]tant\s+donn[ée]e?s?|soit)\s+")
SUITE_ETAPE = re.compile(r"(?i)^(and|et|but|mais)\s+")


def phase_suivante(phase: str, type_: str, nom: str) -> str:
    """Phase d'une étape de premier niveau du test, d'après la STRUCTURE du test et non d'après un seul mot :
    - Test Setup et étapes « Given / Étant donné » (et leurs « And ») : préambule (mise en situation, connexion) ;
    - Test Teardown : clôture (déconnexion, retour à l'accueil) — tout ce qui suit reste en clôture ;
    - toute autre étape (« When », « Then », ou un keyword sans mot Gherkin) : corps, c'est le parcours lui-même.
    Seuls les écrans vus dans le corps appartiennent au parcours testé."""
    t = str(type_ or "KEYWORD").upper()
    if t == "TEARDOWN" or phase == "cloture":
        return "cloture"
    if t == "SETUP":
        return "preambule"
    if t == "KEYWORD":
        if PREAMBULE.match(nom or ""):
            return phase if phase == "corps" else "preambule"  # un « Given » après le corps ne ramène pas en arrière
        if SUITE_ETAPE.match(nom or ""):
            return phase
    return "corps"
KEY_RE = re.compile(os.environ.get("XRAY_TEST_KEY_REGEX", r"^[A-Z][A-Z0-9_]+-\d+$"))
REUTILISE_S = 1.5  # observation juste faite et rien n'a bougé depuis : pas de seconde lecture de l'écran
VERIF_PERIME_S = 4.0  # une vérification relit l'écran si la dernière lecture est plus ancienne (écran arrivé après un chargement)
LOCATOR = re.compile(r"(?i)^(id|xpath|accessibility_id|android|class|name|nsp|chain|css|identifier|-ios [a-z ]+)\s*[=:]|^\(?//")


class cartographie_listener:
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self, app: str = ""):
        self.app = app or None
        self.test_key = None
        self.avant = None
        self.etapes: list[str] = []  # keywords métier en cours (« Valider La Connexion ») : libellé des transitions
        self.pile: list[bool] = []   # pour chaque keyword ouvert : compté comme étape métier ?
        self.profondeur = 0
        self.phase = "preambule"
        self.trace: list[dict] = []
        self.dernier = None          # (observation, instant) : réutilisée si une action suit immédiatement

    def _driver(self):
        from robot.libraries.BuiltIn import BuiltIn

        return BuiltIn().get_library_instance("AppiumLibrary")._current_application()

    def _observer(self):
        from atelier.discovery import carte as app_map
        from atelier.discovery.parsing import parse_elements as _parse_elements

        drv = self._driver()
        plat = str(drv.capabilities.get("platformName", "")).lower()
        plat = "ios" if "ios" in plat else "android"
        ctx = ""
        if plat == "android":
            try:
                ctx = drv.current_activity or ""
            except Exception:
                pass
        els = _parse_elements(drv.page_source, plat)
        build = app_map.config_app(self.app).get("build", "")
        obs = app_map.observer(els, plat, ctx, build=build, vignette_cb=drv.get_screenshot_as_png,
                               test_key=self.test_key, s=self.app)
        self.dernier = ((obs, plat, els), time.monotonic())
        return obs, plat, els

    @staticmethod
    def _est_action(result) -> bool:
        lib = getattr(result, "owner", None) or getattr(result, "libname", "") or ""
        nom = (getattr(result, "name", "") or getattr(result, "kwname", "") or "").lower()
        return str(lib) == "AppiumLibrary" and nom in ACTIONS

    @staticmethod
    def _metier(result) -> bool:
        """Keyword du dépôt (pas une bibliothèque ni un keyword technique) : une étape métier, ex. « Valider La Connexion »."""
        lib = str(getattr(result, "owner", None) or getattr(result, "libname", "") or "")
        technique = re.search(r"(?i)(^|_)(ui|common|commun|outils|utils|assertions)(_|$)|ui_keywords", lib)
        return getattr(result, "type", "KEYWORD") == "KEYWORD" and not technique and lib not in (
            "AppiumLibrary", "BuiltIn", "Collections", "String", "OperatingSystem", "DateTime", "Process")

    @staticmethod
    def _resoudre(valeur: str) -> str:
        """« ${LOGIN_BTN} » -> son locator réel (portée du keyword appelant) ; inchangé si la variable est inconnue."""
        if "${" not in valeur and "%{" not in valeur:
            return valeur
        try:
            from robot.libraries.BuiltIn import BuiltIn

            return str(BuiltIn().replace_variables(valeur))
        except Exception:
            return valeur

    def _enveloppe_ui(self, data) -> bool:
        """Keyword du dépôt qui reçoit un LOCATOR en argument (« Attendre Et Cliquer    ${BTN} ») : une enveloppe technique
        autour d'une action, pas une étape métier — quel que soit le fichier où il est rangé."""
        for a in list(getattr(data, "args", ()))[:3]:
            a = str(a)
            if "=" in a.split("${", 1)[0] and not LOCATOR.match(a):  # argument nommé (timeout=5s)
                continue
            if LOCATOR.match(self._resoudre(a)):
                return True
        return False

    def _reference(self, ecran_id: str, locator: str, plat: str) -> str:
        """Élément désigné par un locator : sa clé dans la carte, sinon son identifiant ; jamais un texte (donnée possible)."""
        from atelier.discovery import carte as app_map

        if not locator:
            return ""
        cle = app_map.cle_pour_locator(ecran_id, locator, plat, self.app) if ecran_id else ""
        return cle or next(iter(sorted(i for i in app_map.identites_locator(locator) if ":" not in i)), "")

    def _ecran(self, obs) -> dict:
        return {"ecran": obs.get("id", ""), "nom": obs.get("nom") or obs.get("titre") or ""}

    def _noter(self, entree: dict):
        if len(self.trace) < 400:
            self.trace.append({**entree, "phase": self.phase, "etape": (self.etapes[-1] if self.etapes else "")[:120]})

    def start_test(self, data, result):
        self.test_key = next((t for t in data.tags if KEY_RE.match(t)), None)
        self.etapes, self.profondeur, self.phase, self.trace, self.dernier, self.pile = [], 0, "preambule", [], None, []

    def end_test(self, data, result):
        try:
            from atelier.discovery import carte as app_map

            rupture = None
            if result.status == "FAIL":
                try:
                    obs, _, _ = self._observer()
                    rupture = {**self._ecran(obs), "message": str(result.message or "")[:300],
                               "etape": (self.etapes[-1] if self.etapes else "")[:120]}
                except Exception:
                    rupture = {"ecran": "", "nom": "", "message": str(result.message or "")[:300]}
            app_map.enregistrer_trace(self.test_key or "", result.name, result.status, self.trace, rupture, s=self.app, structure=True)
        except Exception:
            pass

    def start_keyword(self, data, result):
        self.profondeur += 1
        if self.profondeur == 1:  # étape de premier niveau : préambule (Setup, Given), corps, ou clôture (Teardown)
            self.phase = phase_suivante(self.phase, getattr(result, "type", "KEYWORD"),
                                        getattr(data, "name", "") or getattr(result, "name", "") or "")
        metier = not self._est_action(result) and self._metier(result) and not self._enveloppe_ui(data)
        self.pile.append(metier)
        if metier:
            self.etapes.append(getattr(result, "name", "") or "")
        if self._est_action(result):
            try:
                if self.dernier and time.monotonic() - self.dernier[1] < REUTILISE_S:
                    self.avant = self.dernier[0]
                else:
                    self.avant = self._observer()
            except Exception:
                self.avant = None

    def end_keyword(self, data, result):
        self.profondeur = max(0, self.profondeur - 1)
        nom_kw = getattr(result, "name", "") or ""
        if (self.pile.pop() if self.pile else False) and self.etapes:
            self.etapes.pop()
        if result.status == "PASS" and VERIFS.match(nom_kw) and self.trace is not None:
            # résultat attendu vérifié à cet endroit du parcours (la cible, jamais une valeur saisie)
            try:
                args = [str(a) for a in getattr(data, "args", ())][:1]
                if not self.dernier or time.monotonic() - self.dernier[1] > VERIF_PERIME_S:
                    self._observer()  # avant toute action du test, ou écran arrivé seul après un chargement
                ecran, plat = self.dernier[0][0], self.dernier[0][1]
                brut = args[0] if args else ""
                ref = self._reference(ecran.get("id", ""), self._resoudre(brut), plat) if brut else ""
                self._noter({"type": "verification", **self._ecran(ecran), "verification": nom_kw[:120],
                             "cible": (ref or brut)[:160], "element": ref[:80]})
            except Exception:
                pass
        if not self._est_action(result) or not self.avant:
            return
        try:
            from atelier.discovery import carte as app_map

            time.sleep(0.8)  # laisse l'écran se stabiliser
            apres, plat, _ = self._observer()
            avant = self.avant[0]
            args = [str(a) for a in getattr(data, "args", ())]
            nom = nom_kw.lower()
            typ = "press_back" if nom == "go back" else "type_text" if "input" in nom else \
                "swipe" if ("swipe" in nom or "scroll" in nom) else "tap"
            if typ == "type_text" and len(args) > 1:
                # donnée saisie : la RÉFÉRENCE (${JDD.montant}), jamais la valeur
                ref = args[1] if "${" in args[1] or "%{" in args[1] else "<valeur littérale>"
                self._noter({"type": "saisie", **self._ecran(avant), "donnee": ref[:120]})
            if result.status != "PASS":
                return
            # « ${locator} » : la valeur réelle, pas le nom de la variable du keyword
            loc = self._resoudre(args[0]) if args and typ in ("tap", "type_text") else ""
            libelle = (self.etapes[-1] if self.etapes else "")[:120]
            cle = app_map.cle_pour_locator(avant["id"], loc, plat, self.app) if loc else ""
            if loc:  # l'élément a été manipulé, que l'écran change ou non (case cochée, saisie, œil du mot de passe)
                app_map.enregistrer_touche(avant["id"], plat, cle, loc, typ, libelle, self.test_key, s=self.app)
            if apres["id"] != avant["id"]:
                # locator résolu gardé seulement s'il désigne l'élément par un identifiant ; par un texte (nom d'un
                # bénéficiaire, chiffre du clavier du code), c'est la référence écrite dans le test qui est gardée
                sur = any(":" not in i for i in app_map.identites_locator(loc))
                action = {"type": typ, "locator": loc if sur else (args[0] if args and typ in ("tap", "type_text") else ""),
                          "libelle": libelle, "cle": cle}
                app_map.enregistrer_transition(avant["id"], apres["id"], plat, action, source="tnr", s=self.app,
                                               test_key=self.test_key)
                self._noter({"type": "passage", "de": avant["id"], **self._ecran(apres), "action": action["libelle"] or typ,
                             "element": cle})
            elif typ == "tap" and loc:
                self._noter({"type": "action", **self._ecran(avant), "action": libelle or typ,
                             "element": cle or self._reference("", loc, plat)})
        except Exception:
            pass
        finally:
            self.avant = None
