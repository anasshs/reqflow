"""Carte : écrans importés du dépôt rapprochés des écrans observés, données personnelles jamais gardées (textes variables,
noms retirés), transitions qui retiennent le test qui les a traversées, couverture MBT déduite des runs cartographiés.
Application fictive."""


def _el(cle, libelle, rid, type_="bouton"):
    return {"key": cle, "type": type_, "libelle": libelle, "locators": [f"id=com.demo:id/{rid}"] + ([f"xpath=//*[@text='{libelle}']"] if libelle else [])}


def test_texte_variable_retire_et_titre_recalcule(projet):
    from atelier.discovery import carte

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    els = [_el("texte_titre", "Prénom1", "tvTitle", "texte"), _el("texte_rubrique", "Mes comptes", "tvRubrique", "texte")]
    e = carte.observer(els, "android")
    assert e["titre"] == "Prénom1"                                                  # premier passage : rien ne le distingue
    e = carte.observer([_el("texte_titre", "Prénom2", "tvTitle", "texte"), _el("texte_rubrique", "Mes comptes", "tvRubrique", "texte")], "android")
    e = carte.ecran(e["id"])
    t = e["elements"]["texte_titre"]
    assert t.get("variable") and t["libelle"] == "" and t["locators"]["android"] == ["id=com.demo:id/tvTitle"]
    assert "Prénom" not in str(e) and e["titre"] == "Mes comptes"


def test_retirer_des_noms_de_la_carte(projet):
    from atelier.discovery import carte

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    e = carte.observer([{"key": "texte_dupont", "type": "texte", "libelle": "Dupont Jean", "locators": ["xpath=//*[@text='Dupont Jean']"]},
                        _el("bouton_ok", "Valider", "btnOk")], "android")
    r = carte.retirer_textes(["Dupont"])
    e = carte.ecran(e["id"])
    assert r["elements"] >= 1 and "texte_dupont" not in e["elements"] and "dupont" not in str(e).lower()


def test_ecran_importe_fusionne_avec_l_ecran_observe(projet):
    """Le même écran en double (importé du dépôt / observé au run) : fusion nette, le nom métier et le fichier d'origine
    passent à l'écran observé, qui garde sa signature ; un rapprochement faible reste une proposition."""
    from atelier.discovery import carte

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    ids = [f"champ{i}" for i in range(8)]
    o = carte.observer([_el(f"el_{i}", "", i) for i in ids] + [_el("titre", "Connexion", "tvTitre", "texte")], "android")
    imp = carte.observer([_el(f"login_{i}", "", i) for i in ids[:7]] + [_el("autre", "", "zz")], "android", contexte="import")
    imp = carte.ecran(imp["id"]) if imp["id"] != o["id"] else None
    if imp is None:  # la carte a déjà reconnu le même écran : rien à rapprocher
        return
    imp.update(nom="login", importe_de="resources/locators/login/login_locators.robot")
    carte._save_ecran(imp)
    r = carte.rapprocher_importes(appliquer=False)
    assert [f["importe_nom"] for f in r["fusions"]] == ["login"] and r["fusions"][0]["observe"] == o["id"]
    carte.rapprocher_importes(appliquer=True)
    e = carte.ecran(o["id"])
    assert e["nom"] == "login" and e["importe_de"].endswith("login_locators.robot") and imp["id"] in e["ids_fusionnes"]


def test_transition_retient_le_test_et_couverture_par_les_runs(projet):
    from atelier.discovery import carte, connaissance
    from atelier.intelligence import mbt

    carte.creer_app("Démo web", ["web"], web={"url": "https://demo.test"}, type_="web")
    a = carte.observer([_el("lien_b", "Aller", "aller")], "web", "https://demo.test/a")
    b = carte.observer([_el("bouton_ok", "OK", "ok")], "web", "https://demo.test/b")
    carte.renommer(a["id"], "ecran_a", "Démo")
    carte.renommer(b["id"], "ecran_b", "Démo")
    t = carte.enregistrer_transition(a["id"], b["id"], "web", {"type": "tap", "cle": "lien_b", "libelle": "Aller Plus Loin"},
                                     test_key="DEMO-1")
    t = carte.enregistrer_transition(a["id"], b["id"], "web", {"type": "tap", "cle": "lien_b"}, test_key="DEMO-2")
    assert t["tests"] == ["DEMO-1", "DEMO-2"] and t["action"]["libelle"] == "Aller Plus Loin"
    connaissance.vider_cache()
    m = mbt.construire("module", "Démo")
    g = connaissance.construire()
    trav = mbt._traversees_par_les_runs(m, g)
    assert trav and all(not ok for ok, _ in trav.values())                         # exécutée, pas validée (aucun PASS connu)
    c = mbt.carte(m["id"])
    assert any(x["couverture"] == "execution" for x in c["transitions"])


def test_donnee_probable_jamais_gardee_a_l_observation():
    """Nom ou libellé bancaire en capitales : une donnée, pas un libellé ; ni locator ni libellé dans la carte."""
    from atelier.discovery.parsing import donnee_probable, parse_elements

    assert donnee_probable("DUPONT JEAN MARIE") and donnee_probable("VIR.EMIS WEB VERS DUPONT (*)")
    assert not donnee_probable("Mes comptes") and not donnee_probable("RIB") and not donnee_probable("Recharges & Factures")
    assert donnee_probable("VIR WEB VERS Jean Dupont (*)") and donnee_probable("VIR WEB VERS Jean Dupont")   # tiers en casse libre
    assert not donnee_probable("QR Code de paiement") and not donnee_probable("Mot de passe oublié")
    xml = ('<hierarchy><node class="android.widget.TextView" resource-id="com.demo:id/tvLabel" text="DUPONT JEAN MARIE" '
           'displayed="true" bounds="[0,0][10,10]"/></hierarchy>')
    els = parse_elements(xml, "android")
    assert els and "DUPONT" not in str(els)


def test_traces_purge_et_doublons_observes(projet):
    from atelier.discovery import carte

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    a = carte.observer([_el("bouton_a", "", "a1"), _el("texte_t", "Accueil", "tvT", "texte")], "android")
    b = carte.observer([_el("bouton_b", "", "b1"), _el("texte_u", "Détail", "tvU", "texte")], "android")
    carte.enregistrer_trace("DEMO-1", "Un test", "FAIL",
                            [{"type": "passage", "de": a["id"], "ecran": b["id"], "phase": "corps", "action": "Ouvrir"}],
                            {"ecran": b["id"], "message": "Élément attendu mais non affiché"})
    t = carte.traces()["DEMO-1"][0]
    assert t["statut"] == "FAIL" and t["rupture"]["ecran"] == b["id"] and len(carte.traces()["DEMO-1"]) == 1
    for i in range(4):
        carte.enregistrer_trace("DEMO-1", "Un test", "PASS", [])
    assert len(carte.traces()["DEMO-1"]) == carte.TRACES_GARDEES
    # transition d'avant la correction du listener (« ${locator} ») retirée quand une récente relie les mêmes écrans
    carte.enregistrer_transition(a["id"], b["id"], "android", {"type": "tap", "locator": "${locator}"})
    carte.enregistrer_transition(a["id"], b["id"], "android", {"type": "tap", "locator": "id=com.demo:id/a1"}, test_key="DEMO-1")
    assert carte.purger_transitions_anciennes() == 1 and len(carte.transitions()) == 1


def test_modele_replie_les_chargements_et_carte_enrichie(projet):
    """Un écran « Chargement … » entre deux écrans disparaît du modèle (transition directe) ; la carte MBT donne, par état,
    les éléments identifiés jamais touchés (sans aucun texte affiché)."""
    from atelier.discovery import carte, connaissance
    from atelier.intelligence import mbt

    carte.creer_app("Démo web", ["web"], web={"url": "https://demo.test"}, type_="web")
    a = carte.observer([_el("lien_b", "Aller", "aller"), _el("bouton_jamais", "Jamais", "jamais")], "web", "https://demo.test/a")
    ch = carte.observer([_el("texte_ch", "Chargement …", "sablier", "texte")], "web", "https://demo.test/chargement")
    b = carte.observer([_el("bouton_ok", "OK", "ok")], "web", "https://demo.test/b")
    for x, n in ((a, "ecran_a"), (ch, "chargement"), (b, "ecran_b")):
        carte.renommer(x["id"], n, "Démo")
    carte.enregistrer_transition(a["id"], ch["id"], "web", {"type": "tap", "cle": "lien_b"}, test_key="DEMO-1")
    carte.enregistrer_transition(ch["id"], b["id"], "web", {"type": "tap", "cle": "auto"}, test_key="DEMO-1")
    connaissance.vider_cache()
    m = mbt.construire("module", "Démo")
    noms = {e["nom"] for e in m["etats"].values()}
    assert "chargement" not in noms and any(t.get("via") == "chargement" for t in m["transitions"].values())
    c = mbt.carte(m["id"])
    ea = next(e for e in c["etats"] if e["nom"] in ("ecran_a", "Ecran a"))  # nom lisible dans le graphe
    assert "bouton_jamais" in ea["non_touches"] and "Jamais" not in str(ea["non_touches"])


def test_run_kotlin_ingere_dans_la_meme_carte(projet, tmp_path):
    """Cartographie d'un run Kotlin : le journal du socle (Carto.kt) et ses hiérarchies UI Automator deviennent écrans,
    transitions (avec le test) et trace, comme pour un run Robot ; rupture notée si le test échoue."""
    import json

    from atelier.discovery import carte
    from atelier.execution import carto_kotlin

    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    d = tmp_path / "carto"
    d.mkdir()
    xml = lambda ids: "<hierarchy>" + "".join(  # noqa: E731
        f'<node class="android.widget.Button" resource-id="com.demo:id/{i}" text="" clickable="true" bounds="[0,0][9,9]"/>' for i in ids) + "</hierarchy>"
    (d / "t_1.xml").write_text(xml(["btnLogin", "inputUser", "inputPwd"]), "utf-8")
    (d / "t_2.xml").write_text(xml(["dashboard_navigation", "btnSearch", "tvAccountBalance"]), "utf-8")
    lignes = [{"type": "debut", "test": "demo_7_connexion", "cle": "DEMO-7"},
              {"type": "tap", "cible": "id/btnLogin", "avant": "t_1.xml", "apres": "t_2.xml", "etape": "k_valider_la_connexion",
               "racine": "k_je_me_connecte", "test": "demo_7_connexion", "cle": "DEMO-7"},
              {"type": "verification", "cible": "id/btnSearch", "ecran": "t_2.xml", "etape": "k_le_tableau_de_bord_est_affiche",
               "racine": "k_le_tableau_de_bord_est_affiche", "test": "demo_7_connexion", "cle": "DEMO-7"},
              {"type": "fin", "statut": "FAIL", "message": "Élément absent", "ecran": "t_2.xml", "etape": "k_x", "test": "demo_7_connexion", "cle": "DEMO-7"}]
    (d / "journal.jsonl").write_text("\n".join(json.dumps(x) for x in lignes), "utf-8")
    r = carto_kotlin.ingerer(d)
    assert r == {"tests": 1, "ecrans": 2, "transitions": 1}
    t = carte.transitions()[0]
    assert t["tests"] == ["DEMO-7"] and t["action"]["libelle"] == "Valider La Connexion" and t["source"] == "kotlin"
    tr = carte.traces()["DEMO-7"][0]
    assert tr["statut"] == "FAIL" and tr["rupture"]["message"] == "Élément absent"
    assert [e["type"] for e in tr["etapes"]] == ["passage", "verification"]
    assert carto_kotlin.arguments("ma.demo.tnr")[-1] == "ma.demo.tnr.socle.CartoListener"


def test_cartographie_kotlin_recuperee_chez_l_apk_hote(tmp_path):
    """Le dossier externe de l'APK de test peut ne pas exister : le socle écrit chez l'APK hôte, l'atelier y va aussi."""
    from atelier.execution import carto_kotlin

    appels = []

    class R:
        def __init__(self, code): self.returncode = code

    def lanceur(c):
        appels.append(c)
        if c[3] == "pull" and "/ma.demo/" in c[4]:
            (tmp_path / "carto").mkdir()
            return R(0)
        return R(1 if c[3] == "pull" else 0)

    local = carto_kotlin.recuperer("X", "ma.demo.test", tmp_path, lanceur)
    assert local == tmp_path / "carto"
    assert [c[4] for c in appels if c[3] == "pull"] == ["/sdcard/Android/data/ma.demo.test/files/carto", "/sdcard/Android/data/ma.demo/files/carto"]
    assert appels[-1][-1] == "/sdcard/Android/data/ma.demo/files/carto"           # vidé sur l'appareil après copie


def test_interface_du_telephone_jamais_dans_la_carte(projet):
    """Barre d'état, notifications et clavier ne sont pas l'application : ignorés à la lecture, retirés de la carte
    existante ; le texte d'un lien n'est pas pris comme titre d'écran."""
    from atelier.discovery import carte
    from atelier.discovery.parsing import paquet_systeme, parse_elements

    assert paquet_systeme("com.android.systemui") and paquet_systeme("com.google.android.inputmethod.latin")
    assert not paquet_systeme("com.demo.app")
    xml = """<hierarchy><node package="com.android.systemui" class="android.widget.ImageView" content-desc="Sonnerie en mode vibreur" bounds="[0,0][10,10]"/>
      <node package="com.demo" class="android.widget.FrameLayout" clickable="true" resource-id="com.demo:id/lien" bounds="[0,20][100,40]">
        <node package="com.demo" class="android.widget.TextView" text="Deviens client" resource-id="com.demo:id/tvLabel" bounds="[0,20][100,40]"/></node>
      <node package="com.demo" class="android.widget.TextView" text="Connexion à ton espace" resource-id="com.demo:id/titre" bounds="[0,60][100,80]"/></hierarchy>"""
    els = parse_elements(xml, "android")
    assert not any("Sonnerie" in str(e.get("libelle")) for e in els)
    assert carte.titre_probable(els) == "Connexion à ton espace"
    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    e = carte.observer([{"key": "image_sonnerie", "type": "image", "libelle": "Sonnerie en mode vibreur", "locators": ["accessibility_id=Sonnerie en mode vibreur"]},
                        {"key": "bouton_a", "type": "bouton", "libelle": "a", "locators": ["id=com.demo:id/a"]},
                        {"key": "bouton_ok", "type": "bouton", "libelle": "Valider", "locators": ["id=com.demo:id/ok"]}], "android")
    r = carte.retirer_interface_systeme()
    assert r["elements"] == 2 and set(carte.ecran(e["id"])["elements"]) == {"bouton_ok"}


def test_branches_jamais_explorees_dans_le_graphe(projet):
    """Un bouton qu'aucun test ne touche reste visible comme branche non couverte, nommé pour un humain ; un conteneur
    de mise en page n'en est pas une ; à la lecture, un bouton identifié sans texte prend le texte de son enfant."""
    from atelier.discovery import carte, connaissance
    from atelier.discovery.parsing import parse_elements
    from atelier.intelligence import mbt

    xml = """<hierarchy><node package="com.demo" class="android.widget.FrameLayout" clickable="true" resource-id="com.demo:id/btnOpenAccount" bounds="[0,0][100,40]">
      <node package="com.demo" class="android.widget.TextView" text="Deviens client" bounds="[0,0][100,40]"/></node></hierarchy>"""
    assert any(e["libelle"] == "Deviens client" and e["locators"][0].endswith("btnOpenAccount") for e in parse_elements(xml, "android"))
    carte.creer_app("Démo", ["android"], android={"app_package": "com.demo"})
    loc = lambda i: [f"id=com.demo:id/{i}"]  # noqa: E731
    a = carte.observer([{"key": "bouton_btnconnect", "type": "bouton", "libelle": "Se connecter", "locators": loc("btnConnect")},
                        {"key": "bouton_btnopenaccount", "type": "bouton", "libelle": "btnOpenAccount", "locators": loc("btnOpenAccount")},
                        {"key": "bouton_scrollview", "type": "bouton", "libelle": "scrollView", "locators": loc("scrollView")}], "android")
    b = carte.observer([{"key": "texte_bienvenue", "type": "texte", "libelle": "Bienvenue", "locators": loc("welcome")}], "android")
    for x, n in ((a, "connexion"), (b, "accueil")):
        carte.renommer(x["id"], n, "Démo")
    carte.enregistrer_transition(a["id"], b["id"], "android", {"type": "tap", "cle": "bouton_btnconnect", "locator": "id=com.demo:id/btnConnect"}, test_key="DEMO-1")
    connaissance.vider_cache()
    m = mbt.construire("module", "Démo")
    c = mbt.carte(m["id"])
    e = next(x for x in c["etats"] if x["nom"] == "Connexion")
    assert e["sorties"] == ["Open account"] and c["compteurs"]["sorties"] >= 1
