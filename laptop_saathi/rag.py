"""Bittu: retrieval-augmented AI assistant for LaptopSaathi.

Retrieves relevant catalogue/knowledge passages first, then optionally calls a
configured hosted or local LLM. Secrets are read from environment variables or
Streamlit Community Cloud secrets; never store keys in source code.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIR = ROOT / ".chroma"


def _setting(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value:
        return value.strip()
    try:
        import streamlit as st
        value = st.secrets.get(name, "")
        if not value:
            value = st.secrets.get("bittu", {}).get(name, "")
        if value:
            return str(value).strip()
    except Exception:
        pass
    return default


def provider_config() -> dict[str, str]:
    provider = _setting("LLM_PROVIDER", "none").lower()
    defaults = {
        "openai": "gpt-4o-mini",
        "gemini": "gemini-2.5-flash",
        "anthropic": "claude-3-5-haiku-latest",
        "ollama": "llama3.1",
    }
    return {
        "provider": provider,
        "model": _setting("LLM_MODEL", defaults.get(provider, "")),
        "api_key": _setting("LLM_API_KEY"),
        "base_url": _setting("LLM_BASE_URL"),
    }


def ai_is_configured() -> bool:
    cfg = provider_config()
    if cfg["provider"] in ("", "none", "local"):
        return False
    if cfg["provider"] == "ollama":
        return bool(cfg["base_url"] or "http://localhost:11434/v1")
    return bool(cfg["api_key"])


def _lexical_retrieve(query: str, documents: list[str], limit: int = 5) -> list[str]:
    tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    ranked = []
    for doc in documents:
        words = set(re.findall(r"[a-z0-9]+", doc.lower()))
        score = len(tokens & words) / max(len(tokens), 1)
        if score:
            ranked.append((score, doc))
    ranked.sort(key=lambda x: x[0], reverse=True)
    return [doc for _, doc in ranked[:limit]]


def retrieve(query: str, documents: Iterable[str], limit: int = 5) -> list[str]:
    docs = list(dict.fromkeys(d.strip() for d in documents if d and d.strip()))
    if not docs:
        return []
    try:
        import chromadb

        client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        collection = client.get_or_create_collection(
            name="laptopsaathi_knowledge",
            metadata={"description": "LaptopSaathi catalogue and buying guide"},
        )
        ids = [f"doc-{i}" for i in range(len(docs))]
        existing = collection.get()
        if existing.get("ids") != ids or existing.get("documents") != docs:
            if existing.get("ids"):
                collection.delete(ids=existing["ids"])
            collection.add(ids=ids, documents=docs)
        result = collection.query(query_texts=[query], n_results=min(limit, len(docs)))
        found = (result.get("documents") or [[]])[0]
        if found:
            return found
    except Exception:
        # Keep Bittu available if the optional vector store/model cannot initialize.
        pass
    return _lexical_retrieve(query, docs, limit)


def _generate_with_provider(
    question: str,
    context: list[str],
    chat_history: list[dict[str, str]] | None = None,
) -> str | None:
    cfg = provider_config()
    provider, model, api_key, base_url = (
        cfg["provider"], cfg["model"], cfg["api_key"], cfg["base_url"]
    )
    if provider in ("", "none", "local"):
        return None

    history_text = ""
    if chat_history:
        safe_history = chat_history[-8:]
        history_text = "\n".join(
            f"{'User' if item.get('role') == 'user' else 'Bittu'}: {item.get('content', '')[:1200]}"
            for item in safe_history
            if item.get("role") in ("user", "assistant")
        )

    prompt = (
        "You are Bittu, LaptopSaathi's friendly and careful AI laptop-buying assistant. "
        "Speak in clear, simple language; use Hinglish if the user does. "
        "Use the retrieved context as your source of truth. Do not invent laptop models, "
        "specifications, ratings, reviews, stock, warranty terms or current prices. "
        "Catalogue prices are illustrative demo prices, never live retailer quotes. "
        "If the context is insufficient, say what is missing and ask one focused question. "
        "Explain trade-offs and give a reason for each recommendation. "
        "Do not claim to have checked the internet or a retailer.\n\n"
        f"RECENT CHAT:\n{history_text or '(No previous messages)'}\n\n"
        f"RETRIEVED LAPTOPSAATHI KNOWLEDGE:\n"
        f"{chr(10).join('- ' + item for item in context)}\n\n"
        f"CURRENT USER QUESTION: {question}\n\n"
        "Answer helpfully and directly. When recommending, state the matching evidence "
        "and any important limitation."
    )

    if provider in ("openai", "ollama"):
        from openai import OpenAI
        client_args = {"api_key": api_key or ("ollama" if provider == "ollama" else "")}
        if base_url:
            client_args["base_url"] = base_url
        elif provider == "ollama":
            client_args["base_url"] = "http://localhost:11434/v1"
        client = OpenAI(**client_args)
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.25,
        )
        return response.choices[0].message.content or None

    if provider == "gemini":
        from google import genai
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(model=model, contents=prompt)
        return response.text or None

    if provider == "anthropic":
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=model,
            max_tokens=900,
            temperature=0.25,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(
            block.text for block in response.content
            if getattr(block, "type", "") == "text"
        )

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{provider}'. Choose openai, gemini, anthropic, ollama or none."
    )


def answer(
    question: str,
    documents: Iterable[str],
    chat_history: list[dict[str, str]] | None = None,
) -> str:
    context = retrieve(question, documents)
    if not context:
        return (
            "I couldn't find a useful match in my current catalogue or knowledge base. "
            "Tell me your budget and what you want to use the laptop for."
        )

    cfg = provider_config()
    try:
        generated = _generate_with_provider(question, context, chat_history)
        if generated:
            return generated
        provider_note = ""
        if cfg["provider"] not in ("", "none", "local"):
            provider_note = "\n\nAI provider returned an empty response; showing retrieved sources instead."
    except Exception as exc:
        provider_note = (
            f"\n\nAI connection issue ({exc.__class__.__name__}). "
            "Check your Streamlit Secrets and provider model name; showing retrieved sources for now."
        )

    return (
        "I found these relevant notes in LaptopSaathi's knowledge base:\n\n"
        + "\n\n".join(f"• {item}" for item in context)
        + "\n\nThis is grounded in the local catalogue and buying guide, not a live "
        "market-price check. Share your budget and workload for a more focused recommendation."
        + provider_note
    )
