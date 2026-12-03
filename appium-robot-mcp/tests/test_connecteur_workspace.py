"""Workspace-QA et emplacements du connecteur (installeur, étape 1)."""
import json

from connecteur import emplacements, workspace


def test_emplacements_par_defaut_et_imposes(monkeypatch, tmp_path):
    monkeypatch.delenv("QAI_WORKSPACE", raising=False)
    monkeypatch.delenv("QAI_CONNECTEUR_DOSSIER", raising=False)
    monkeypatch.setattr(emplacements.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(emplacements, "ANCIEN", tmp_path / ".qa-intelligent-connecteur")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    assert emplacements.workspace() == tmp_path / "Workspace-QA"                # hors de Documents (OneDrive)
    assert emplacements.workspace({"workspace": str(tmp_path / "W")}) == tmp_path / "W"   # choisi à l'installation
    assert emplacements.projet(None) == tmp_path / "Workspace-QA" / "demo"
    assert "QA Intelligent" in str(emplacements.donnees()) or "qa-intelligent" in str(emplacements.donnees())
    (tmp_path / ".qa-intelligent-connecteur").mkdir()
    (tmp_path / ".qa-intelligent-connecteur" / "config.json").write_text("{}")
    assert emplacements.donnees() == tmp_path / ".qa-intelligent-connecteur"    # poste déjà appairé : rien ne bouge
    monkeypatch.setenv("QAI_WORKSPACE", str(tmp_path / "X"))
    monkeypatch.setenv("QAI_CONNECTEUR_DOSSIER", str(tmp_path / "D"))
    assert emplacements.workspace({"workspace": "ignoré"}) == tmp_path / "X" and emplacements.donnees() == tmp_path / "D"


def test_workspace_prepare_sans_secret_et_idempotent(tmp_path):
    w = tmp_path / "Workspace-QA"
    r = workspace.preparer(w, "https://qa.example/")
    assert not r["erreur"] and len(r["fait"]) == 3
    mcp = json.loads((w / ".mcp.json").read_text("utf-8"))["mcpServers"]["qa-intelligent"]
    assert mcp["type"] == "http" and mcp["url"] == "https://qa.example/api/mcp"
    assert mcp["headersHelper"].endswith("entetes") and "Bearer" not in json.dumps(mcp)   # le jeton reste au coffre
    assert "cursor_regles" in (w / "CLAUDE.md").read_text("utf-8")
    assert workspace.preparer(w, "https://qa.example/")["fait"] == []                     # rien à refaire


def test_workspace_garde_ce_que_l_utilisateur_a_ecrit(tmp_path):
    w = tmp_path / "W"
    w.mkdir()
    (w / "CLAUDE.md").write_text("mes règles", "utf-8")
    (w / ".mcp.json").write_text(json.dumps({"mcpServers": {"autre": {"command": "x"}}}), "utf-8")
    r = workspace.preparer(w, "https://qa.example")
    assert r["fait"] == [".mcp.json mis à jour"]
    assert (w / "CLAUDE.md").read_text("utf-8") == "mes règles"                            # jamais écrasé
    assert set(json.loads((w / ".mcp.json").read_text("utf-8"))["mcpServers"]) == {"autre", "qa-intelligent"}
    (w / ".mcp.json").write_text("{cassé", "utf-8")
    r = workspace.preparer(w, "https://qa.example")
    assert "illisible" in r["erreur"] and (w / ".mcp.json").read_text("utf-8") == "{cassé"  # rien d'écrit à l'aveugle


def test_paquet_contenu_et_python_embarque(tmp_path):
    import zipfile

    from connecteur import paquet

    f = paquet.fichiers_du_code()
    assert "connecteur/__main__.py" in f and "server.py" in f and "atelier/adapters/web/app.py" in f
    assert not [x for x in f if x.startswith(("tests/", "cloud/", ".venv/")) or x.endswith((".env", ".pyc"))]
    assert not [d for d in paquet.dependances() if d.lower().startswith("pytest")] and any("fastapi" in d for d in paquet.dependances())
    z = tmp_path / "embed.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("python312._pth", "python312.zip\n.\n")
        zz.writestr("python312.zip", b"")
        zz.writestr("python.exe", b"")
    paquet.preparer_python(z, tmp_path / "python")
    pth = (tmp_path / "python" / "python312._pth").read_text("utf-8").splitlines()
    assert pth == ["python312.zip", ".", "Lib\site-packages", "..\programme", "import site"]


def test_un_seul_dossier_automatisation(tmp_path):
    import yaml

    p = tmp_path / "demo"
    (p / "tests").mkdir(parents=True)
    (p / "tests" / "a.robot").write_text("Resource    ../resources/x.resource", "utf-8")
    (p / "resources").mkdir()
    (p / "data" / "jdd").mkdir(parents=True)
    (p / "bdd").mkdir()
    for slug, extra in (("web", ""), ("gitlab", "depot:\n  dossier: C:/depots/clone\n")):
        (p / "app_map" / slug).mkdir(parents=True)
        (p / "app_map" / slug / "app.yaml").write_text(f"# fiche\nnom: {slug}\n{extra}", "utf-8")
    fait = workspace.ranger_automatisation(p)
    assert sorted(x.name for x in (p / "Automatisation").iterdir()) == ["data", "resources", "tests"]
    assert not (p / "tests").exists() and (p / "bdd").exists()                            # la connaissance reste au projet
    web = (p / "app_map" / "web" / "app.yaml").read_text("utf-8")
    assert web.startswith("# fiche") and yaml.safe_load(web)["depot"] == {"dossier": "Automatisation"}
    assert yaml.safe_load((p / "app_map" / "gitlab" / "app.yaml").read_text("utf-8"))["depot"]["dossier"] == "C:/depots/clone"
    assert len(fait) == 4 and workspace.ranger_automatisation(p) == []                    # une seule fois


def test_le_code_va_dans_le_depot_automatisation(tmp_path, monkeypatch):
    """L'atelier écrit et lance le code dans Automatisation/ dès que l'application le déclare comme dépôt."""
    from atelier.domain import projet

    monkeypatch.setattr(projet, "PROJECT_DIR", tmp_path)
    monkeypatch.setattr(projet, "depots_application", lambda: [{"dossier": "Automatisation", "technologies": ["robot"]}])
    projet.invalider_depots()
    monkeypatch.setattr(projet, "_memo_depots", {str(tmp_path): (1e18, [{"dossier": "Automatisation", "technologies": ["robot"]}])})
    assert projet.racine_code("robot") == (tmp_path / "Automatisation").resolve()
    assert projet.safe_path("tests/a.robot") == (tmp_path / "Automatisation" / "tests" / "a.robot").resolve()
