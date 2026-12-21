"""One line in .env picks the model: MODEL=provider:model-name."""

from __future__ import annotations

import os

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from .config import ConfigError

# provider: (environment variable with its key, pip extra)
PROVIDERS = {
    "anthropic": ("ANTHROPIC_API_KEY", "anthropic"),
    "openai": ("OPENAI_API_KEY", "openai"),
    "google_genai": ("GOOGLE_API_KEY", "google"),
    "ollama": (None, "ollama"),
}
ALIASES = {"claude": "anthropic", "google": "google_genai", "gemini": "google_genai"}


class ModelError(RuntimeError):
    pass


def load_model(choice: str) -> BaseChatModel:
    provider, _, name = choice.partition(":")
    provider = ALIASES.get(provider.strip().lower(), provider.strip().lower())
    name = name.strip()
    if provider not in PROVIDERS or not name:
        raise ConfigError(
            f"MODEL={choice!r} is not valid. Use provider:model, "
            f"with one of these providers: {', '.join(PROVIDERS)}."
        )
    key, extra = PROVIDERS[provider]
    if key and not os.getenv(key, "").strip():
        raise ConfigError(f"MODEL uses {provider}, so set {key} in .env.")
    options = {"max_tokens": 8000} if provider == "anthropic" else {}
    try:
        return init_chat_model(name, model_provider=provider, **options)
    except ImportError as err:
        raise ConfigError(f'Install support for {provider}: pip install -e ".[{extra}]"') from err


def ask(model: BaseChatModel, schema, system: str, user: str):
    """One structured-output request. Every provider returns the same Pydantic object."""
    # json_schema is each provider's native structured output. The default for some
    # is a forced tool call, which newer Claude models reject.
    structured = model.with_structured_output(schema, method="json_schema")
    result = structured.invoke([("system", system), ("human", user)])
    if result is None:
        raise ModelError("The model returned no answer")
    return result
