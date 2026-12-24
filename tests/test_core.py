from pathlib import Path


def test_required_project_files_exist():
    root = Path(__file__).resolve().parents[1]
    assert (root / "app.py").is_file()
    assert (root / "requirements.txt").is_file()
    assert (root / "knowledge" / "laptop_buying_guide.md").is_file()


def test_demo_catalogue_is_explicitly_not_live():
    app = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "not live retailer" in app.lower()
    assert "MIN_BUDGET = 15000" in app
