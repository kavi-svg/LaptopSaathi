# LaptopSaathi

**Find the right laptop. Understand the price. Buy with confidence.**

LaptopSaathi is an original AI-powered laptop discovery and shopping-assistance platform. Explore laptops by budget and use case, compare specifications, save products, write reviews, and track price changes. Its assistant, **Bittu**, retrieves relevant catalogue and knowledge-base passages, then uses a configurable LLM to generate conversational, grounded answers.

## Features

- Laptop catalogue with filters and a minimum budget of ₹15,000.
- Explainable recommendations based on budget, workload, RAM, storage and portability.
- Side-by-side comparison of up to three laptops.
- SQLite-backed saved products, reviews and price-alert records.
- Saved in-app price alerts and optional email confirmation when an alert is created. Automatic scheduled price-drop checks are not connected yet.
- Bittu conversational RAG assistant: ChromaDB retrieval + Gemini, OpenAI, Anthropic or local Ollama generation.
- Chat history context, source-grounded answers and explicit disclosure when the model is not configured.
- Retrieval-only fallback works without API credentials.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and configure optional integrations, then:

```bash
streamlit run app.py
```

The app initializes its SQLite database on first run. The included laptop catalogue is illustrative demo data; prices are **not live retailer quotes**.

## Configuration

Optional environment variables or Streamlit Community Cloud Secrets: `LLM_PROVIDER` (`openai`, `gemini`, `anthropic`, `ollama`, or `none`), `LLM_MODEL`, `LLM_API_KEY`, and `LLM_BASE_URL`. For Gemini, add this to Streamlit Secrets:

```toml
LLM_PROVIDER = "gemini"
LLM_MODEL = "gemini-2.5-flash"
LLM_API_KEY = "YOUR_PRIVATE_KEY"
```

Create the key in [Google AI Studio](https://aistudio.google.com/app/apikey). Never commit API keys to GitHub or paste them into public issues. Without a configured key, Bittu stays in retrieval-only mode.

## Price-data integrity

Demo prices are not verified market prices. Price history records changes entered in the app. Connect permitted retailer feeds or official product APIs before describing prices as live; do not scrape sites contrary to their terms.

## Project layout

- `app.py` — Streamlit interface, local retrieval assistant and app workflows
- `requirements.txt` — runtime dependencies
- `tests/test_core.py` — core scoring and retrieval tests

Built from scratch for LaptopSaathi. No retailer affiliation is implied.