from pathlib import Path

from laptop_saathi.rag import _lexical_retrieve, provider_config


def test_required_project_files_exist():
    root = Path(__file__).resolve().parents[1]
    assert (root / "app.py").is_file()
    assert (root / "requirements.txt").is_file()
    assert (root / "knowledge" / "laptop_buying_guide.md").is_file()


def test_demo_catalogue_is_explicitly_not_live():
    app = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert "not live retailer" in app.lower()
    assert "MIN_BUDGET = 15000" in app


def test_bittu_retrieves_relevant_knowledge():
    docs = [
        "RAM: 16 GB is a better starting point for coding and multitasking.",
        "Battery: check independent reviews for real-world battery life.",
    ]
    results = _lexical_retrieve("How much RAM for coding?", docs, limit=1)
    assert len(results) == 1
    assert "RAM" in results[0]


def test_bittu_provider_can_be_configured_from_environment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini-test-model")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    cfg = provider_config()
    assert cfg["provider"] == "gemini"
    assert cfg["model"] == "gemini-test-model"
    assert cfg["api_key"] == "test-key"
