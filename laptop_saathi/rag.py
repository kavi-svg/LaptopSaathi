"""Retrieval-augmented Bittu assistant with ChromaDB and optional LLM providers.

The app deliberately falls back to transparent local retrieval when ChromaDB or a
provider is unavailable. Never treat demo catalogue prices as live offers.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIR = ROOT / ".chroma"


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
        # Rebuild this small local collection when the document set changes.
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
        # First-run model download, optional dependency, or local DB issues should
        # not make the core shopping assistant unusable.
        pass
    return _lexical_retrieve(query, docs, limit)


def _generate_with_provider(question: str, context: list[str]) -> str | None:
    provider = os.getenv("LLM_PROVIDER", "none").strip().lower()
    if provider in ("", "none", "local"):
        return None
    model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    prompt = (
        "You are Bittu, LaptopSaathi's careful laptop-buying assistant. "
        "Answer only from the supplied context. If context does not contain an answer, "
        "say so and ask a useful follow-up. Do not invent specifications, reviews, "
        "availability, or current prices. Clearly identify demo prices as illustrative. "
        "Use simple, friendly language.\n\n"
        f"CONTEXT:\n{chr(10).join('- ' + item for item in context)}\n\n"
        f"USER QUESTION: {question}"
    )
    if provider in ("openai", "ollama"):
        from openai import OpenAI
        client_args = {}
        if api_key:
            client_args["api_key"] = api_key
        elif provider == "ollama":
            client_args["api_key"] = "ollama"
        if base_url:
            client_args["base_url"] = base_url
        elif provider == "ollama":
            client_args["base_url"] = "http://localhost:11434/v1"
        client = OpenAI(**client_args)
        response = client.chat.completions.create(
            model=model or ("llama3.1" if provider == "ollama" else "gpt-4o-mini"),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        return response.choices[0].message.content or None
    if provider == "gemini":
        import google.generativeai as genai
        if not api_key:
            raise ValueError("Set LLM_API_KEY to use Gemini.")
        genai.configure(api_key=api_key)
        client = genai.GenerativeModel(model or "gemini-1.5-flash")
        return client.generate_content(prompt).text
    if provider == "anthropic":
        import anthropic
        if not api_key:
            raise ValueError("Set LLM_API_KEY to use Anthropic.")
        client = anthropic.Anthropic(api_key=api_key)
        response = client.messages.create(
            model=model or "claude-3-5-haiku-latest",
            max_tokens=700,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
    raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")


def answer(question: str, documents: Iterable[str]) -> str:
    context = retrieve(question, documents)
    if not context:
        return (
            "I couldn't find a useful match in my current catalogue or knowledge base. "
            "Tell me your budget and what you want to use the laptop for."
        )
    try:
        generated = _generate_with_provider(question, context)
        if generated:
            return generated
    except Exception as exc:
        # Keep the retrieval-only experience available and disclose provider failure.
        provider_note = f"\n\n(LLM provider unavailable: {exc.__class__.__name__}; showing retrieved sources.)"
    else:
        provider_note = ""
    return (
        "I found these relevant notes in LaptopSaathi's local knowledge base:\n\n"
        + "\n\n".join(f"• {item}" for item in context)
        + "\n\nThis is grounded in the local demo catalogue and buying guide, not a live "
        "market-price check. Share your budget and workload for a more focused recommendation."
        + provider_note
    )
