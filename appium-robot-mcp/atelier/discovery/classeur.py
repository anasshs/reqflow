"""Classeur Excel de la connaissance d'une application : UN fichier, un onglet par sujet (Guide, Écrans, Données,
Parcours, Règles), à remplir hors de l'atelier puis à importer dans QAFlow › Connaissance. Plus simple que le YAML pour
tout le monde ; la saisie directe dans QAFlow reste le chemin principal.

Import SANS RÉGRESSION : chaque onglet AJOUTE ou COMPLÈTE, rien n'est supprimé ni vidé —
  Écrans    retrouvés par leur nom : une cellule remplie complète l'écran, une cellule vide ne change rien ;
  Données   retrouvées par leur clé : idem ; « Secret = oui » rend la donnée secrète et sa valeur n'est JAMAIS lue ;
  Parcours  créés ou complétés (profil.importer_parcours : exigences ajoutées, jamais retirées) ;
  Règles    ajoutées, doublons ignorés (profil.importer_tableau).
Un onglet absent ou vide n'a aucun effet. La lecture et l'écriture du .xlsx n'utilisent que la bibliothèque standard."""
from __future__ import annotations

import csv
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"

# onglet -> [(titre de colonne, clé interne, largeur, liste de valeurs proposées)]
ONGLETS = {
    "Écrans": [("Nom", "nom", 26, None), ("Module", "module", 18, None), ("Repère visible (mobile)", "repere", 28, None),
               ("Activité (Android)", "activite", 26, None), ("Adresse (web)", "url", 24, None), ("Titre", "titre", 22, None),
               ("Description", "description", 40, None)],
    "Données": [("Clé", "cle", 30, None), ("Valeur", "valeur", 30, None), ("Secret", "secret", 10, ("oui", "non")),
                ("Description", "description", 50, None)],
    "Parcours": [("Nom", "nom", 28, None), ("Objectif", "objectif", 40, None), ("Point de départ", "point_depart", 30, None),
                 ("Résultat attendu", "resultat_attendu", 44, None), ("Exigences (clés Jira, séparées par des virgules)", "exigences", 26, None),
                 ("Plateforme", "plateforme", 12, ("android", "ios", "web")), ("Qui navigue", "pilote", 14, ("moi", "ia_confirme", "ia"))],
    "Règles": [("Module", "module", 18, None), ("Écran", "ecran", 20, None), ("Type", "type", 14, ("règle", "message", "comportement", "donnée", "technique")),
               ("Énoncé", "texte", 60, None), ("Élément ou repère", "element", 28, None), ("Source", "source", 14, None),
               ("Statut", "statut", 11, ("attendu", "observé", "supposé")),
               # calculée à l'export (vérifications prouvées par un scénario fiabilisé), jamais lue à l'import
               ("Prouvées (calculé)", "prouvees", 14, None)],
}

GUIDE = [
    ("CONNAISSANCE DE L'APPLICATION — classeur à remplir", ""),
    ("", ""),
    ("À quoi il sert", "Dire à l'atelier ce que tu sais de l'application, pour que l'agent nomme les écrans, saisisse les bonnes données et "
                       "vérifie les bonnes règles. Tout est facultatif : remplis ce que tu sais."),
    ("Le plus simple", "Tu peux aussi tout saisir directement dans QAFlow › Connaissance, sans ce fichier."),
    ("Un seul fichier", "Un classeur par application. Garde-le dans le dépôt des tests (ex. docs/connaissance/) et complète-le au fil des parcours."),
    ("Comment l'importer", "QAFlow › Connaissance › onglet « 1 · Décrire l'application » › « Préparer hors ligne » › Importer le fichier. "
                           "Vérifie d'abord que la bonne application est sélectionnée en haut de QAFlow."),
    ("Sans risque", "L'import AJOUTE ou COMPLÈTE : rien n'est supprimé, une cellule vide ne vide rien. Tu peux réimporter le même fichier."),
    ("Règles d'écriture", "Une ligne = un élément. Ne change pas la première ligne (les titres de colonnes) ni le nom des onglets."),
    ("Secrets", "JAMAIS de mot de passe, code ou carte réels : mets « oui » dans la colonne Secret et laisse la valeur vide. "
                "La valeur se tape dans QAFlow › Discovery › Données."),
    ("", ""),
    ("ONGLET ÉCRANS", "Les écrans attendus. Nom = nom métier (deviendra le nom de la page Robot)."),
    ("  Repère visible", "MOBILE, le plus important : un texte ou un identifiant visible seulement sur cet écran. Ex. « Mes comptes »."),
    ("  Exemple", "Tableau de bord | Comptes | Mes comptes | | | | Premier écran après la connexion"),
    ("ONGLET DONNÉES", "Les données de test que l'agent saisit. Clé en MAJUSCULES (ex. IDENTIFIANT_VALIDE)."),
    ("  Astuce", "Préfixe ATTENDU_ pour un message que l'application doit afficher (ex. ATTENDU_MESSAGE_ERREUR)."),
    ("  Exemple", "MOT_DE_PASSE_VALIDE | (vide) | oui | Mot de passe du compte de recette"),
    ("ONGLET PARCOURS", "Les parcours à tester. Un parcours existant (même nom) est seulement complété."),
    ("  Résultat attendu", "LE PLUS IMPORTANT : ce qui prouve que le parcours a réussi ; l'IA s'arrête quand elle le voit."),
    ("  Qui navigue", "moi (tu navigues) · ia_confirme (l'IA navigue, tu confirmes chaque action) · ia (l'IA seule)."),
    ("  Exemple", "Consulter ses comptes | Voir ses comptes et soldes | Écran Connexion | Le tableau de bord affiche les comptes | | android | ia_confirme"),
    ("ONGLET RÈGLES", "Les règles métier et messages à vérifier. Énoncé obligatoire, une phrase vérifiable à l'écran."),
    ("  Type", "règle · message · comportement · donnée · technique"),
    ("  Statut", "attendu (on le sait) · observé (déjà vu) · supposé (à vérifier). Vide = attendu."),
    ("  Prouvées", "Calculé par l'atelier : vérifications prouvées par un test fiabilisé (ex. 2/5). Pour information, ignoré à l'import."),
    ("  Modifier une règle", "Une règle est reconnue par son énoncé : changer l'énoncé ici crée une NOUVELLE règle (l'ancienne reste). "
                             "Pour corriger le texte d'une règle existante, fais-le dans QAFlow (onglet 2). L'import signale les énoncés presque identiques."),
    ("  Exemple", "Authentification | Connexion | règle | Trois mots de passe faux bloquent l'accès | Message de blocage | US-123 | attendu"),
]


# =========================================================================== lecture
def _col(ref: str) -> int:
    lettres = re.sub(r"\d", "", ref or "").upper()
    return sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(lettres))) - 1 if lettres else -1


def lire_feuilles(contenu: bytes) -> dict[str, list[list[str]]]:
    """{nom de l'onglet : lignes}. Une cellule vide (non écrite par Excel) reste à sa place."""
    try:
        z = zipfile.ZipFile(io.BytesIO(contenu))
    except zipfile.BadZipFile:
        raise ValueError("Fichier Excel illisible (.xlsx attendu).") from None
    with z:
        noms = z.namelist()
        partages = []
        if "xl/sharedStrings.xml" in noms:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{{{NS}}}si"):
                partages.append("".join(t.text or "" for t in si.iter(f"{{{NS}}}t")))
        cibles = {}
        if "xl/_rels/workbook.xml.rels" in noms:
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
                cible = r.get("Target", "").lstrip("/")
                cibles[r.get("Id")] = cible if cible.startswith("xl/") else "xl/" + cible
        out = {}
        for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{{{NS}}}sheet"):
            chemin = cibles.get(s.get(f"{{{NS_R}}}id"), "")
            if chemin not in noms:
                continue
            lignes = []
            for row in ET.fromstring(z.read(chemin)).iter(f"{{{NS}}}row"):
                cellules = {}
                for c in row.findall(f"{{{NS}}}c"):
                    i = _col(c.get("r", "")) if c.get("r") else len(cellules)
                    if c.get("t") == "inlineStr":
                        v = "".join(t.text or "" for t in c.iter(f"{{{NS}}}t"))
                    else:
                        e = c.find(f"{{{NS}}}v")
                        v = e.text if e is not None and e.text else ""
                        if c.get("t") == "s" and v:
                            v = partages[int(v)]
                    cellules[i] = str(v or "")
                lignes.append([cellules.get(i, "") for i in range(max(cellules) + 1)] if cellules else [])
            out[s.get("name", "")] = lignes
        return out


def _norm(t: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFD", str(t or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def _lignes_onglet(feuilles: dict, onglet: str) -> list[dict]:
    """Lignes d'un onglet en dictionnaires (clés internes), d'après les titres de la première ligne ; lignes vides ignorées."""
    nom = next((n for n in feuilles if _norm(n) == _norm(onglet)), None)
    if nom is None:
        return []
    lignes = [l for l in feuilles[nom] if any(str(c).strip() for c in l)]
    if not lignes:
        return []
    par_titre = {_norm(t): k for t, k, _, _ in ONGLETS[onglet]}
    par_titre.update({_norm(k): k for _, k, _, _ in ONGLETS[onglet]})
    entete = [par_titre.get(_norm(c), next((k for t, k in par_titre.items() if t and _norm(c).startswith(t)), "")) for c in lignes[0]]
    return [{k: str(l[i]).strip() for i, k in enumerate(entete) if k and i < len(l) and str(l[i]).strip()} for l in lignes[1:]]


def est_classeur_connaissance(contenu: bytes) -> bool:
    """Un .xlsx de la connaissance (onglets Écrans / Données / Parcours) plutôt qu'un simple tableau de règles."""
    try:
        noms = {_norm(n) for n in lire_feuilles(contenu)}
    except ValueError:
        return False
    return bool(noms & {_norm("Écrans"), _norm("Données"), _norm("Parcours")})


# =========================================================================== import
def importer(contenu: bytes, app: str | None = None) -> dict:
    """Ajoute ou complète la connaissance depuis le classeur ; rend le bilan par onglet."""
    from atelier.discovery import profil

    feuilles = lire_feuilles(contenu)
    p = profil.lire(app)
    bilan: dict = {}

    # Écrans : par nom ; une cellule remplie complète, une cellule vide ne change rien
    lignes = _lignes_onglet(feuilles, "Écrans")
    if lignes:
        ecrans = [dict(e) for e in p["ecrans"]]
        index = {profil._norm(e.get("nom")): e for e in ecrans}
        n_ajout = n_comp = 0
        for x in lignes:
            if not x.get("nom"):
                continue
            e = index.get(profil._norm(x["nom"]))
            if e is None:
                e = {"nom": x["nom"]}
                ecrans.append(e)
                index[profil._norm(x["nom"])] = e
                n_ajout += 1
            elif any(x.get(k) and x[k] != e.get(k) for k in x if k != "nom"):
                n_comp += 1
            for k, v in x.items():
                if k != "nom" and v:
                    e[k] = v
        profil.enregistrer({"ecrans": ecrans}, app)
        bilan["ecrans"] = {"ajoutes": n_ajout, "completes": n_comp}

    # Données : par clé ; un secret n'a jamais de valeur (celle du fichier est ignorée)
    lignes = _lignes_onglet(feuilles, "Données")
    if lignes:
        donnees = [dict(d) for d in profil.lire(app)["donnees"]]
        index = {d["cle"]: d for d in donnees}
        n_ajout = n_comp = 0
        ignorees = []
        for x in lignes:
            cle = re.sub(r"[^A-Z0-9_]", "_", str(x.get("cle") or "").strip().upper()).strip("_")
            if not cle:
                continue
            secret = _norm(x.get("secret")) in ("oui", "o", "yes", "y", "x", "vrai", "true", "1")
            d = index.get(cle)
            if d is None:
                d = {"cle": cle, "valeur": "", "description": "", "secret": False}
                donnees.append(d)
                index[cle] = d
                n_ajout += 1
            elif (x.get("valeur") and x["valeur"] != d.get("valeur")) or (x.get("description") and x["description"] != d.get("description")) \
                    or (secret and not d.get("secret")):
                n_comp += 1
            if secret:
                d["secret"], d["valeur"] = True, ""
            if x.get("valeur"):
                if d.get("secret"):
                    ignorees.append(cle)  # jamais de valeur de secret dans le profil
                else:
                    d["valeur"] = x["valeur"]
            if x.get("description"):
                d["description"] = x["description"]
        profil.enregistrer({"donnees": donnees}, app)
        bilan["donnees"] = {"ajoutees": n_ajout, "completees": n_comp,
                            **({"secrets_ignores": ignorees} if ignorees else {})}

    # Parcours : créés ou complétés, jamais remplacés
    lignes = _lignes_onglet(feuilles, "Parcours")
    if lignes:
        liste = [{**x, "exigences": [k for k in re.split(r"[,;\s]+", x.get("exigences", "")) if k]} for x in lignes if x.get("nom")]
        bilan["parcours"] = profil.importer_parcours(liste)

    # Règles : ajoutées, doublons ignorés (même chemin que le tableau des règles)
    lignes = _lignes_onglet(feuilles, "Règles")
    deja = _textes_hors_profil(app) if lignes else set()
    connues = [x for x in lignes if x.get("texte") and profil._norm(x["texte"]) in deja]  # du Knowledge Graph : déjà connues
    lignes = [x for x in lignes if x not in connues]
    if connues and not any(x.get("texte") for x in lignes):
        bilan["regles"] = {"ajoutees": 0, "ignorees": len(connues)}
    if any(x.get("texte") for x in lignes):
        tampon = io.StringIO()
        w = csv.writer(tampon, delimiter=";")
        cols = [(t, k) for t, k, _, _ in ONGLETS["Règles"] if k != "prouvees"]  # colonne calculée : jamais importée
        w.writerow([t for t, _ in cols])
        for x in lignes:
            w.writerow([x.get(k, "") for _, k in cols])
        bilan["regles"] = profil.importer_tableau("classeur.csv", tampon.getvalue().encode("utf-8"), app)
        bilan["regles"]["ignorees"] += len(connues)

    if not bilan:
        raise ValueError("Aucun onglet rempli : Écrans, Données, Parcours ou Règles.")
    return bilan


# =========================================================================== écriture
def _cellule(ref: str, valeur: str, style: int = 0) -> str:
    s = f' s="{style}"' if style else ""
    return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{escape(str(valeur))}</t></is></c>'


def _lettre(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _feuille(lignes: list[list[str]], largeurs: list[int], listes: list | None = None, entete: bool = True, figer: bool = True) -> str:
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(largeurs))
    vue = ('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
           '</sheetView></sheetViews>') if figer else ""
    rows = []
    for r, l in enumerate(lignes, 1):
        style = 1 if entete and r == 1 else 2
        rows.append(f'<row r="{r}">' + "".join(_cellule(f"{_lettre(c)}{r}", v, style) for c, v in enumerate(l) if str(v) != "") + "</row>")
    validations = ""
    if listes:
        dv = [f'<dataValidation type="list" allowBlank="1" showDropDown="0" sqref="{_lettre(i)}2:{_lettre(i)}1000">'
              f'<formula1>"{escape(",".join(v))}"</formula1></dataValidation>' for i, v in enumerate(listes) if v]
        if dv:
            validations = f'<dataValidations count="{len(dv)}">{"".join(dv)}</dataValidations>'
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="{NS}" xmlns:r="{NS_R}">{vue}'
            f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>{validations}</worksheet>')


STYLES = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="{NS}">'
          '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
          '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FF1E2761"/><bgColor indexed="64"/></patternFill></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
          '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf></cellXfs>'
          '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
          '</styleSheet>')


def ecrire_classeur(feuilles: list[tuple[str, str]]) -> bytes:
    """[(nom de l'onglet, XML de la feuille)] -> .xlsx (bibliothèque standard)."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(feuilles) + 1)) + "</Types>")
        z.writestr("_rels/.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{NS_PKG}">'
                                  f'<Relationship Id="rId1" Type="{NS_R}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{NS}" xmlns:r="{NS_R}"><sheets>'
                   + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _) in enumerate(feuilles, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{NS_PKG}">'
                   + "".join(f'<Relationship Id="rId{i}" Type="{NS_R}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(feuilles) + 1))
                   + f'<Relationship Id="rId{len(feuilles) + 1}" Type="{NS_R}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", STYLES)
        for i, (_, xml) in enumerate(feuilles, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)
    return b.getvalue()


def regles_comme_qaflow(p: dict, app: str | None = None) -> list[dict]:
    """Les règles telles que QAFlow les montre (onglet 2) : celles du profil ET celles du Knowledge Graph (observées en
    Discovery, déduites par l'agent), avec leur avancement « 2/5 ». Sans le calcul de QAFlow : celles du profil seules."""
    try:
        from atelier.intelligence import qaflow

        vues = qaflow.regles_connaissance(app)["regles"]
    except Exception:  # noqa: BLE001 — calcul indisponible : le profil seul, sans l'avancement
        return [{k: r.get(k, "") for _, k, _, _ in ONGLETS["Règles"]} for r in p["regles"]]
    out = []
    for r in vues:
        vs = r.get("verifications") or []
        x = {k: str(r.get(k) or "") for _, k, _, _ in ONGLETS["Règles"]}
        x["prouvees"] = f"{sum(v.get('statut_affiche') == 'prouvé' for v in vs)}/{len(vs)}" if vs else "à découper"
        if r.get("origine") == "graphe" and not x["source"]:
            x["source"] = "Discovery"
        out.append(x)
    return out


def _textes_hors_profil(app: str | None = None) -> set:
    """Énoncés des règles connues ailleurs que dans le profil (Knowledge Graph) : réimportées, elles feraient doublon."""
    try:
        from atelier.discovery import profil
        from atelier.intelligence import qaflow

        return {profil._norm(r["texte"]) for r in qaflow.regles_connaissance(app)["regles"] if r.get("origine") != "profil"}
    except Exception:  # noqa: BLE001
        return set()


def exporter(actuel: bool = False, app: str | None = None) -> bytes:
    """Le classeur : modèle vide (titres seulement, le Guide donne des exemples), ou pré-rempli avec la connaissance
    actuelle (actuel=True) pour la compléter. Aucune valeur de secret n'y figure jamais."""
    contenu = {k: [] for k in ONGLETS}
    if actuel:
        from atelier.discovery import parcours_utilisateur as pu
        from atelier.discovery import profil

        p = profil.lire(app)
        contenu["Écrans"] = [{k: e.get(k, "") for _, k, _, _ in ONGLETS["Écrans"]} for e in p["ecrans"]]
        contenu["Données"] = [{"cle": d["cle"], "valeur": "" if d.get("secret") else d.get("valeur", ""),
                               "secret": "oui" if d.get("secret") else "", "description": d.get("description", "")} for d in p["donnees"]]
        for r in pu.lister():
            b = pu._lire(r["id"])
            contenu["Parcours"].append({"nom": b.get("nom", ""), "objectif": b.get("objectif", ""), "point_depart": b.get("point_depart", ""),
                                        "resultat_attendu": b.get("resultat_attendu", ""), "exigences": ", ".join(b.get("exigences") or []),
                                        "plateforme": b.get("plateforme", ""), "pilote": pu.pilote(b) if b.get("pilote") else ""})
        contenu["Règles"] = regles_comme_qaflow(p, app)
    feuilles = [("Guide", _feuille([[a, b] for a, b in GUIDE], [24, 120], entete=True, figer=False))]
    for onglet, colonnes in ONGLETS.items():
        lignes = [[t for t, _, _, _ in colonnes]] + [[x.get(k, "") for _, k, _, _ in colonnes] for x in contenu[onglet]]
        feuilles.append((onglet, _feuille(lignes, [w for _, _, w, _ in colonnes], [v for _, _, _, v in colonnes])))
    return ecrire_classeur(feuilles)
