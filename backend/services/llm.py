import hashlib
import time
from typing import Dict, List, Optional, Tuple

from langchain_groq import ChatGroq

from core.config import (
    MODEL_CACHE_TTL_SEC,
    NON_CHAT_MODEL_TOKENS,
    PREFERRED_GROQ_MODELS,
)

_MODEL_LIST_CACHE: Dict[str, Tuple[float, List[str]]] = {}


def is_chat_model(model_id: str) -> bool:
    """Return True if the model ID represents a text chat completion model."""
    low = model_id.lower()
    return not any(tok in low for tok in NON_CHAT_MODEL_TOKENS)


def resolve_groq_model(api_key: str, requested_model: Optional[str] = None) -> str:
    """
    Finds the best active chat model available in the user's Groq account.
    Caches available models per API key hash to minimize latency.
    """
    clean_key = str(api_key).strip().strip('"').strip("'")
    key_hash = hashlib.sha256(clean_key.encode("utf-8")).hexdigest()[:16]
    now = time.time()

    available_ids: Optional[List[str]] = None
    cached = _MODEL_LIST_CACHE.get(key_hash)
    if cached and (now - cached[0]) < MODEL_CACHE_TTL_SEC:
        available_ids = cached[1]
    else:
        try:
            from groq import Groq

            client = Groq(api_key=clean_key, timeout=8.0)
            models_data = client.models.list().data
            available_ids = [m.id for m in models_data]
            _MODEL_LIST_CACHE[key_hash] = (now, available_ids)
        except Exception:
            available_ids = None

    if available_ids:
        if requested_model and requested_model in available_ids and is_chat_model(requested_model):
            return requested_model

        for pref in PREFERRED_GROQ_MODELS:
            if pref in available_ids:
                return pref

        chat_candidates = [mid for mid in available_ids if is_chat_model(mid)]
        if chat_candidates:
            return chat_candidates[0]

    if requested_model and is_chat_model(requested_model):
        return requested_model
    return "openai/gpt-oss-20b"


def get_groq_llm(api_key: str, model_name: Optional[str] = None, temperature: float = 0.2) -> ChatGroq:
    """Creates and returns a ChatGroq LLM instance with a verified active model."""
    if not api_key:
        raise ValueError("Groq API Key is missing. Please provide it in Settings or .env file.")

    clean_key = api_key.strip().strip('"').strip("'")
    active_model = resolve_groq_model(clean_key, model_name)

    return ChatGroq(
        groq_api_key=clean_key,
        model_name=active_model,
        temperature=temperature,
        timeout=45.0,
        max_retries=3,
    )


def extract_llm_api_key(llm: ChatGroq) -> str:
    """Safely extracts string API key from a ChatGroq instance."""
    api_key = getattr(llm, "groq_api_key", None)
    if api_key and hasattr(api_key, "get_secret_value"):
        return api_key.get_secret_value()
    return str(api_key or "")


def invoke_with_fallback(llm: ChatGroq, chain_or_prompt, input_dict: dict, api_key: str):
    """
    Invokes LLM with automatic fallback for 404 (model_not_found) and 413/429 (token limit).
    Handles both transcript-based calls and RAG context-based calls while preserving temperature.
    """
    temp = getattr(llm, "temperature", 0.2)
    current_model = getattr(llm, "model_name", "")

    def _run_with_llm(target_llm: ChatGroq, payload: dict):
        if hasattr(chain_or_prompt, "first") and hasattr(chain_or_prompt, "last"):
            return (chain_or_prompt.first | target_llm).invoke(payload)
        return target_llm.invoke(payload)

    try:
        return chain_or_prompt.invoke(input_dict)
    except Exception as e:
        err_str = str(e).lower()
        clean_key = str(api_key).strip().strip('"').strip("'")

        if "413" in err_str or "too large" in err_str or "tokens per minute" in err_str or "rate_limit" in err_str:
            trimmed_input = dict(input_dict)
            if "transcript" in trimmed_input and isinstance(trimmed_input["transcript"], str):
                trimmed_input["transcript"] = trimmed_input["transcript"][:5000]
            if "context" in trimmed_input and isinstance(trimmed_input["context"], str):
                trimmed_input["context"] = trimmed_input["context"][:4500]
            if "history" in trimmed_input and isinstance(trimmed_input["history"], str):
                trimmed_input["history"] = trimmed_input["history"][-1000:]

            alt_model = "llama-3.1-8b-instant" if current_model == "openai/gpt-oss-20b" else "openai/gpt-oss-20b"
            fallback_llm = ChatGroq(
                groq_api_key=clean_key,
                model_name=alt_model,
                temperature=temp,
                timeout=45.0,
                max_retries=2,
            )
            return _run_with_llm(fallback_llm, trimmed_input)

        if "model_not_found" in err_str or "404" in err_str or "does not exist" in err_str:
            for fallback_model in PREFERRED_GROQ_MODELS:
                if fallback_model != current_model:
                    try:
                        fallback_llm = ChatGroq(
                            groq_api_key=clean_key,
                            model_name=fallback_model,
                            temperature=temp,
                            timeout=45.0,
                            max_retries=3,
                        )
                        return _run_with_llm(fallback_llm, input_dict)
                    except Exception:
                        continue
        raise e
