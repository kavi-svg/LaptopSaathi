# LaptopSaathi

**Find the right laptop. Understand the price. Buy with confidence.**

LaptopSaathi is an original AI-powered laptop discovery and shopping-assistance platform. Explore laptops by budget and use case, compare specifications, save products, write reviews, and track price changes. Its assistant, **Bittu**, retrieves relevant catalogue and knowledge-base passages, then uses a configurable LLM to generate conversational, grounded answers.

## Features

- Starter laptop catalogue with brand, price, processor, RAM, graphics, use-case and text-search filters; minimum budget ₹15,000. Catalogue entries are illustrative demo data, not a verified market feed.
- Explainable recommendations based on budget, workload, RAM, storage and portability.
- Side-by-side comparison of up to four laptops.
- SQLite-backed saved products, reviews and price-alert records.
- Saved in-app price alerts and optional email confirmation when an alert is created. Automatic scheduled price-drop checks are not connected yet.
- Bittu conversational RAG assistant: ChromaDB retrieval + Gemini, OpenAI, Anthropic or local Ollama generation.
- Chat history context, source-grounded answers and explicit disclosure when the model is not configured.
- Retrieval-only fallback works without API credentials.

## Google sign-in setup

Google sign-in uses Streamlit OpenID Connect. Add the following to Streamlit Community Cloud → Manage app → Settings → Secrets, replacing every placeholder. The redirect URI must exactly match your deployed app URL and must also be registered in the Google Cloud OAuth Web client.

```toml
[auth]
redirect_uri = "https://YOUR-APP-NAME.streamlit.app/oauth2callback"
cookie_secret = "GENERATE_A_LONG_RANDOM_SECRET"
client_id = "YOUR_GOOGLE_CLIENT_ID"
client_secret = "YOUR_GOOGLE_CLIENT_SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

Never commit OAuth credentials or `secrets.toml` to GitHub. Until these secrets are configured, the Google sign-in button remains disabled and the app can be explored in guest mode.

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