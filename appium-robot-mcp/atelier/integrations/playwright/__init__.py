"""
Backend web (intégration Playwright) : pilote un navigateur avec Playwright et produit des locators
directement utilisables par Robot Framework Browser library (même moteur Playwright).

Priorité des locators : data-testid > id stable > css name / placeholder > role + nom > texte
> chemin CSS (dernier recours, fragile).

Playwright (API synchrone) tourne dans un thread dédié : le MCP et l'interface web peuvent
l'appeler depuis n'importe quel thread.
"""
from __future__ import annotations

import collections
import concurrent.futures
import os
import time
import urllib.parse
import re
import unicodedata


def url_complete(url: str) -> str:
    """« maw3idgo.com » → « https://maw3idgo.com » : sans protocole, Playwright refuse l'adresse (Cannot navigate to
    invalid URL). Une adresse locale (localhost, 127.0.0.1) prend http ; une adresse complète (http, https, file, about…)
    ou relative (/chemin) est gardée telle quelle."""
    u = (url or "").strip()
    if not u or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", u) and not re.match(r"^[^/:]+:\d+", u) or u.startswith(("/", "#", "?")):
        return u
    local = re.match(r"^(localhost|127\.0\.0\.1|\[::1\])(:|/|$)", u)
    return ("http://" if local else "https://") + u.lstrip("/")

JS = r"""
(() => {
  if (window.__mcpScan) return;
  const INTER = 'a,button,input,select,textarea,summary,[role],[onclick],[data-testid],[data-test-id],[contenteditable="true"],h1,h2,h3';
  const q = s => String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"');
  const uniq = css => { try { return document.querySelectorAll(css).length === 1; } catch (e) { return false; } };
  const stableId = id => /^[A-Za-z][\w-]*$/.test(id) && !/\d{3,}/.test(id);
  /* texte et rôle ne sont pas forcément uniques (un même lien « Connexion » dans l'en-tête et le pied de page) :
     on compte, et sinon on borne à la zone de la page (en-tête, menu, pied…) ou au lien (href) */
  const texte = e => (e.innerText || '').trim().replace(/\s+/g, ' ');
  const memeTexte = (racine, tag, t) => [...racine.querySelectorAll(tag)].filter(e => texte(e) === t).length;
  const ZONES = 'header,nav,footer,main,aside,[role="banner"],[role="navigation"],[role="contentinfo"],[role="main"],[role="dialog"]';
  const selZone = z => z.id && stableId(z.id) ? '#' + CSS.escape(z.id) : z.getAttribute('role') ? '[role="' + z.getAttribute('role') + '"]' : z.tagName.toLowerCase();
  window.__mcpDescribe = (el) => {
    const r = el.getBoundingClientRect();
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const txt = (el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 80);
    const implicit = {a: 'link', button: 'button', select: 'combobox', textarea: 'textbox'}[tag]
      || (tag === 'input' ? ({checkbox: 'checkbox', radio: 'radio', submit: 'button', button: 'button'}[type] || 'textbox') : '');
    const role = el.getAttribute('role') || implicit;
    const label = el.labels && el.labels[0] ? el.labels[0].innerText.trim() : '';
    const name = el.getAttribute('aria-label') || label || (['button', 'link', 'tab', 'menuitem'].includes(role) ? txt : '')
      || el.getAttribute('title') || '';
    const testid = el.getAttribute('data-testid') || el.getAttribute('data-test-id') || '';
    const nm = el.getAttribute('name'), ph = el.getAttribute('placeholder');
    const locs = [];
    if (testid) locs.push(['data-testid=' + testid, uniq('[data-testid="' + q(testid) + '"],[data-test-id="' + q(testid) + '"]')]);
    if (el.id && stableId(el.id)) locs.push(['id=' + el.id, uniq('#' + CSS.escape(el.id))]);
    if (nm && ['input', 'select', 'textarea'].includes(tag)) { const c = tag + '[name="' + q(nm) + '"]'; locs.push(['css=' + c, uniq(c)]); }
    if (ph) { const c = '[placeholder="' + q(ph) + '"]'; locs.push(['css=' + c, uniq(c)]); }
    const parTexte = txt && txt.length <= 50 && !['input', 'select', 'textarea'].includes(tag);
    const texteUnique = parTexte ? memeTexte(document, tag, txt) === 1 && [...document.querySelectorAll('a,button,[role]')].filter(e => e !== el && texte(e) === txt).length === 0 : false;
    if (parTexte && !texteUnique) {  // ambigu : variantes bornées, gardées seulement si elles désignent un seul élément
      const z = el.closest(ZONES), href = tag === 'a' ? el.getAttribute('href') : '';
      if (z && href) { const c = selZone(z) + ' a[href="' + q(href) + '"]'; if (uniq(c)) locs.push(['css=' + c, true]); }
      if (z && memeTexte(z, tag, txt) === 1 && document.querySelectorAll(selZone(z)).length === 1) locs.push(['css=' + selZone(z) + ' >> text="' + q(txt) + '"', true]);
      if (href && uniq('a[href="' + q(href) + '"]')) locs.push(['css=a[href="' + q(href) + '"]', true]);
    }
    /* nom tiré du texte affiché : innerText suit le CSS (text-transform : « Lun. 23 Nov. » affiché pour un nom accessible
       « lun. 23 nov. ») et role=…[name="…"] compare la casse : le drapeau i rend le locator juste quel que soit le style */
    const casse = name === txt && !el.getAttribute('aria-label') && !label ? ' i' : '';
    if (role && name && name.length <= 60) locs.push(['role=' + role + '[name="' + q(name) + '"' + casse + ']', parTexte && name === txt ? texteUnique : null]);
    if (parTexte) locs.push(['text="' + q(txt) + '"', texteUnique]);
    if (!locs.length) {
      const p = []; let e = el;
      while (e && e.nodeType === 1 && e !== document.body) {
        let i = 1, s = e; while ((s = s.previousElementSibling)) if (s.tagName === e.tagName) i++;
        p.unshift(e.tagName.toLowerCase() + ':nth-of-type(' + i + ')'); e = e.parentElement;
      }
      locs.push(['css=body > ' + p.join(' > '), true]);
    }
    return {tag, type, role, libelle: name || txt || ph || nm || '', testid, id: el.id || '', name: nm || '',
            locators: locs.map(l => l[0]), unique: locs[0][1], rect: [r.x, r.y, r.width, r.height]};
  };
  window.__mcpScan = (max) => {
    const out = [];
    for (const el of document.querySelectorAll(INTER)) {
      const r = el.getBoundingClientRect(), st = getComputedStyle(el);
      if (r.width < 2 || r.height < 2 || st.visibility === 'hidden' || st.display === 'none') continue;
      if (r.bottom < 0 || r.top > innerHeight * 2) continue;
      out.push(window.__mcpDescribe(el));
      if (out.length >= max) break;
    }
    return out;
  };
  window.__mcpAt = (x, y) => {
    const el = document.elementFromPoint(x, y);
    if (!el || el === document.body || el === document.documentElement) return null;
    return window.__mcpDescribe(el.closest(INTER) || el);
  };
})()
"""


def _slug(text: str, max_len: int = 40) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return text[:max_len] or "element"


def _kind(d: dict) -> str:
    role, tag, typ = d.get("role", ""), d.get("tag", ""), d.get("type", "")
    if tag in ("h1", "h2", "h3") or role == "heading":
        return "texte"
    if typ in ("checkbox", "radio") or role in ("checkbox", "radio", "switch"):
        return "case"
    if tag == "select" or role in ("combobox", "listbox"):
        return "liste"
    if role == "textbox" or tag in ("input", "textarea"):
        return "champ"
    if role == "link" or tag == "a":
        return "lien"
    if role in ("button", "tab", "menuitem") or tag == "button":
        return "bouton"
    return "element"


ECOUTE = r"""
(() => {
  if (window.__atelierEcoute || window.top !== window) return;  // la page elle-même : les gestes d'un cadre ne sont pas relevés d'ici
  window.__atelierEcoute = true;
  const CLE = '__atelier_gestes';
  const lire = () => { try { return JSON.parse(sessionStorage.getItem(CLE) || '[]'); } catch (e) { return []; } };
  const noter = g => { try { const l = lire(); l.push(g); sessionStorage.setItem(CLE, JSON.stringify(l.slice(-60))); } catch (e) {} };
  const decrire = el => { try { const d = window.__mcpDescribe(el); return {locators: d.locators, libelle: d.name || d.libelle || d.label || ''}; } catch (e) { return null; } };
  document.addEventListener('click', e => {
    if (!e.isTrusted) return;
    if (e.altKey) {  // Alt + clic : « je vérifie que ceci est affiché » — le clic ne navigue pas
      e.preventDefault(); e.stopPropagation();
      const cible = (e.target.closest && e.target.closest('a,button,[role],h1,h2,h3,label,li,td,p,span,img,input')) || e.target;
      const dv = decrire(cible);
      if (dv && dv.locators && dv.locators.length) {
        noter({t: Date.now(), type: 'verification', ...dv, texte: (cible.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 120)});
        const ancien = cible.style.outline; cible.style.outline = '3px solid #22c55e';
        setTimeout(() => { cible.style.outline = ancien; }, 900);
      }
      return;
    }
    if (!e.target || !e.target.closest || /^(INPUT|TEXTAREA)$/.test(e.target.tagName) && !/^(submit|button|checkbox|radio)$/i.test(e.target.type || '')) return;  // cliquer dans un champ n'est pas une action
    // l'élément cliquable le plus proche ; à défaut l'élément lui-même (tuile, image, texte rendu cliquable par un script)
    let el = e.target.closest('a,button,summary,select,[role],[onclick],[data-testid],[data-test-id],input[type=submit],input[type=button],input[type=checkbox],input[type=radio]');
    if (!el) {  // tuile, image : le lien unique de la tuile (4 niveaux au plus) dit ce qui a été cliqué, mieux qu'un chemin CSS
      el = e.target;
      for (let p = e.target, i = 0; p && p !== document.body && i < 4; p = p.parentElement, i++) {
        const liens = p.querySelectorAll('a[href]');
        if (liens.length === 1) { el = liens[0]; break; }
        if (liens.length > 1) break;
      }
    }
    if (el === document.body || el === document.documentElement) return;
    const d = decrire(el);
    if (d && d.locators && d.locators.length) noter({t: Date.now(), type: 'tap', ...d});
  }, true);
  document.addEventListener('change', e => {
    const el = e.target;
    if (!e.isTrusted || !el || !/^(INPUT|TEXTAREA)$/.test(el.tagName) || /^(checkbox|radio|submit|button|file)$/i.test(el.type || '')) return;
    const d = decrire(el);
    if (!d || !d.locators || !d.locators.length) return;
    noter({t: Date.now(), type: 'type_text', ...d, type_html: (el.type || '').toLowerCase(), valeur: String(el.value || '').slice(0, 200)});
  }, true);
  window.__atelierGestes = () => { const l = lire(); try { sessionStorage.removeItem(CLE); } catch (e) {} return l; };
})()
"""


class WebBackend:
    def __init__(self):
        self._ex = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright")
        self.pw = self.browser = self.page = None
        self.reseau = collections.deque(maxlen=2000)  # appels XHR / fetch observés (sans corps, sans en-têtes)

    def _run(self, fn, *args, **kwargs):
        return self._ex.submit(fn, *args, **kwargs).result()

    @property
    def active(self) -> bool:
        return self.page is not None

    def _page(self):
        if self.page is None:
            raise RuntimeError("Aucune session web. Appelle start_session(platform='web', url=...).")
        self.page.evaluate(JS)
        self.page.evaluate(ECOUTE)  # page ouverte avant l'écoute (ou script d'ouverture refusé) : posée ici
        return self.page

    # ------------------------------------------------------------------ session
    def start(self, url: str, browser: str = "chromium", headless: bool = True,
              width: int = 1366, height: int = 768) -> dict:
        return self._run(self._start, url, browser, headless, width, height)

    def _start(self, url, browser, headless, width, height):
        from playwright.sync_api import sync_playwright

        if self.pw is None:
            self.pw = sync_playwright().start()
        if self.browser:
            self.browser.close()
        exe = os.environ.get("WEB_BROWSER_EXECUTABLE")  # navigateur fourni (poste sans téléchargement)
        self.browser = getattr(self.pw, browser).launch(headless=headless,
                                                        **({"executable_path": exe} if exe else {}))
        ctx = self.browser.new_context(viewport={"width": width, "height": height},
                                       ignore_https_errors=os.environ.get("WEB_IGNORE_HTTPS") == "1")
        # à chaque page, avant ses propres scripts : la description des éléments et l'écoute des gestes de l'automaticien
        ctx.add_init_script(JS)
        ctx.add_init_script(ECOUTE)
        self.page = ctx.new_page()
        self.page.on("response", self._noter_reponse)
        if url:
            self.page.goto(url_complete(url), wait_until="domcontentloaded")
        return {"url": self.page.url, "titre": self.page.title()}

    def _noter_reponse(self, r):
        """Appel réseau de l'application (XHR / fetch) : méthode, chemin, noms des paramètres, statut. Les valeurs
        des paramètres, les corps et les en-têtes (jetons, cookies) ne sont jamais conservés."""
        try:
            req = r.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            u = urllib.parse.urlsplit(req.url)
            self.reseau.append({"t": time.time(), "methode": req.method, "hote": u.netloc, "chemin": u.path or "/",
                                "parametres": sorted({k for k, _ in urllib.parse.parse_qsl(u.query, keep_blank_values=True)}),
                                "statut": r.status, "type": req.resource_type})
        except Exception:  # noqa: BLE001 - l'observation ne gêne jamais la navigation
            pass

    def textes(self, max_textes: int = 200) -> list[str]:
        """Textes visibles « feuilles » de la page (messages d'erreur, confirmations…), hors empreinte d'écran."""
        js = """(max) => { const out = [];
          for (const el of document.querySelectorAll('p,span,div,li,small,label,strong,em,[role=alert],[aria-live]')) {
            if (out.length >= max) break;
            if ([...el.children].some(c => (c.innerText || '').trim())) continue;
            const t = (el.innerText || '').trim(), r = el.getBoundingClientRect();
            if (t && t.length <= 300 && r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden') out.push(t);
          } return [...new Set(out)]; }"""
        return self._run(lambda: self._page().evaluate(js, int(max_textes)))

    def journal_reseau(self, depuis: float = 0) -> list[dict]:
        return [dict(x) for x in list(self.reseau) if x["t"] >= depuis]

    def stop(self):
        def _stop():
            if self.browser:
                self.browser.close()
            self.browser = self.page = None
        self._run(_stop)

    # ------------------------------------------------------------------ lecture
    def screenshot(self) -> bytes:
        return self._run(lambda: self._page().screenshot(type="png"))

    def window(self) -> dict:
        return self._run(lambda: dict(self._page().viewport_size))

    def source(self, max_chars: int) -> str:
        return self._run(lambda: self._page().content()[:max_chars])

    def info(self) -> dict:
        return self._run(lambda: {"url": self._page().url, "titre": self._page().title()})

    def elements(self, max_elements: int = 120) -> list[dict]:
        raw = self._run(lambda: self._page().evaluate(f"window.__mcpScan({int(max_elements)})"))
        return [self._format(d) for d in raw]

    def element_at(self, xr: float, yr: float) -> dict | None:
        def at():
            p = self._page()
            vp = p.viewport_size
            return p.evaluate(f"window.__mcpAt({xr * vp['width']}, {yr * vp['height']})")
        d = self._run(at)
        return self._format(d) if d else None

    def _format(self, d: dict) -> dict:
        kind = _kind(d)
        base = d.get("testid") or (d.get("id") if d["locators"][0].startswith("id=") else "") \
            or d.get("name") or d.get("libelle") or d.get("tag")
        return {"key": f"{kind}_{_slug(base)}", "type": kind, "classe": d.get("tag"),
                "libelle": d.get("libelle", ""), "locators": d["locators"],
                "locator_unique": d.get("unique"), "rect": d.get("rect")}

    def rect(self, locator: str) -> dict | None:
        def r():
            p = self._page()
            box = p.locator(locator).first.bounding_box(timeout=3000)
            vp = p.viewport_size
            return box and {"x": box["x"] / vp["width"], "y": box["y"] / vp["height"],
                            "w": box["width"] / vp["width"], "h": box["height"] / vp["height"]}
        return self._run(r)

    def check(self, locator: str) -> dict:
        def c():
            loc = self._page().locator(locator)
            n = loc.count()
            info = {"locator": locator, "nb_trouves": n}
            if n:
                first = loc.first
                info.update({"texte": (first.inner_text(timeout=2000) or "")[:200],
                             "affiche": first.is_visible()})
            return info
        return self._run(c)

    # ------------------------------------------------------------------ actions
    def ecoute(self) -> list[dict]:
        """Gestes que l'automaticien a faits LUI-MÊME dans la page depuis le dernier relevé (clics, saisies), puis oubliés.
        Toutes les saisies sont relevées : ce sont des données de test."""
        def lire():
            if self.page is None:
                return []
            try:
                return self.page.evaluate("window.__atelierGestes ? window.__atelierGestes() : []") or []
            except Exception:  # noqa: BLE001 - page en cours de navigation : au relevé suivant
                return []
        return self._run(lire)

    def url(self) -> str:
        return self._run(lambda: self.page.url if self.page is not None else "")

    def _oublier_gestes(self):
        """Après un geste piloté par l'atelier (miroir, agent) : ce que la page vient de noter est ce geste, pas un geste
        de l'automaticien — il ne doit pas être compté deux fois."""
        try:
            self.page.evaluate("window.__atelierGestes && window.__atelierGestes()")
        except Exception:  # noqa: BLE001 - navigation en cours : le relevé suivant repart de la nouvelle page
            pass

    def click(self, locator: str, timeout: float):
        def c():
            self._page().locator(locator).first.click(timeout=timeout * 1000)
            self._oublier_gestes()
        self._run(c)

    def fill(self, locator: str, text: str, clear: bool):
        def f():
            loc = self._page().locator(locator).first
            if clear:
                loc.fill(text)
            else:
                loc.press_sequentially(text)
            self._oublier_gestes()
        self._run(f)

    def press(self, key: str):
        self._run(lambda: self._page().keyboard.press(key))

    def scroll(self, direction: str, ratio: float):
        def s():
            p = self._page()
            vp = p.viewport_size
            dx = {"left": -1, "right": 1}.get(direction, 0) * vp["width"] * ratio
            dy = {"up": 1, "down": -1}.get(direction, 0) * vp["height"] * ratio
            p.mouse.move(vp["width"] / 2, vp["height"] / 2)
            p.mouse.wheel(dx, dy)
        self._run(s)

    def back(self):
        self._run(lambda: self._page().go_back())

    def goto(self, url: str) -> dict:
        def g():
            p = self._page()
            p.goto(url_complete(url), wait_until="domcontentloaded")
            return {"url": p.url, "titre": p.title()}
        return self._run(g)

    def wait(self, locator: str, timeout: float):
        self._run(lambda: self._page().locator(locator).first.wait_for(state="visible", timeout=timeout * 1000))
