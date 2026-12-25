from app.core.config import Settings


class OpenRouterProvider:
    """Configuration-only adapter for optional OpenRouter access."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.openrouter_base_url
        self.model = settings.openrouter_model
        self.enabled = settings.openrouter_enabled
