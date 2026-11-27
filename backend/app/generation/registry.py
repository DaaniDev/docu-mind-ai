"""Provider registry: maps a provider name to a configured LLMProvider."""

from collections.abc import Callable

from app.core.config import Settings
from app.core.errors import ServiceUnavailable, ValidationFailed
from app.generation.base import LLMProvider
from app.generation.gemini import GeminiProvider
from app.generation.ollama import OllamaProvider

# (settings, model override, per-request API key)
ProviderFactory = Callable[[Settings, str | None, str | None], LLMProvider]


def _ollama(settings: Settings, model: str | None, _api_key: str | None) -> LLMProvider:
    if settings.environment == "cloud":
        raise ServiceUnavailable("Ollama is not available in cloud mode. Use Gemini.")
    return OllamaProvider(
        settings.ollama_base_url, model or settings.ollama_model, settings.ollama_timeout_s
    )


def _gemini(settings: Settings, model: str | None, api_key: str | None) -> LLMProvider:
    # A key sent by the user takes precedence: their quota, their choice.
    key = api_key or settings.server_gemini_key
    if not key:
        raise ServiceUnavailable(
            "Gemini needs an API key. Add your own key in Settings "
            "(or set DOCUMIND_GEMINI_API_KEY on the server)."
        )
    return GeminiProvider(
        key,
        model or settings.gemini_model,
        settings.gemini_timeout_s,
        settings.gemini_base_url,
    )


PROVIDERS: dict[str, ProviderFactory] = {"ollama": _ollama, "gemini": _gemini}


def create_provider(
    settings: Settings,
    name: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> LLMProvider:
    provider = name or settings.effective_default_provider
    factory = PROVIDERS.get(provider)
    if factory is None:
        raise ServiceUnavailable(f"Unknown LLM provider '{provider}'.")
    # Model choice is locked to protect the server's key; with their own key, users may choose.
    own_key = api_key is not None and provider == "gemini"
    if model is not None and not settings.model_selection_enabled and not own_key:
        raise ValidationFailed("Model selection is disabled on this server.")
    return factory(settings, model, api_key)
