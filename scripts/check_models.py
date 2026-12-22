"""Check model visibility without sending manuals or running paid generations.

Model metadata visibility does not guarantee a later request will succeed:
quota, billing, endpoint permissions and transient failures can still intervene.
"""

import httpx

from backend.app.core.config import OpenAISettings, load_openai_settings


def check_model_access(settings: OpenAISettings, client: httpx.Client) -> list[str]:
    """Use OpenAI's model metadata endpoint; never print provider bodies/keys."""
    models = [settings.embedding_model, settings.generation_model, settings.router_model]
    visible = []
    for model in models:
        try:
            # Fixed host, no redirects: an environment typo cannot forward keys.
            response = client.get(
                "https://api.openai.com/v1/models/" + model,
                headers={"Authorization": f"Bearer {settings.api_key}"},
                follow_redirects=False,
            )
        except httpx.RequestError:
            raise ValueError("Cannot reach OpenAI. Check your network connection and try again.") from None
        if response.status_code == 401:
            raise ValueError("OpenAI rejected the API key. Check OPENAI_API_KEY in .env.")
        if response.status_code in {403, 404}:
            raise ValueError(f"Model metadata unavailable for {model}; check model ID and account permissions.")
        if response.status_code == 429:
            raise ValueError("OpenAI rate-limited the metadata check. Try again later.")
        if response.status_code != 200:
            raise ValueError(f"OpenAI model check failed (HTTP {response.status_code}).")
        try:
            if response.json().get("id") != model:
                raise ValueError("OpenAI returned unexpected model metadata.")
        except (TypeError, AttributeError, ValueError):
            raise ValueError("OpenAI returned unexpected model metadata.") from None
        visible.append(model)
    return visible


def main():
    try:
        settings = load_openai_settings()
        with httpx.Client(timeout=20) as client:
            for model in check_model_access(settings, client):
                print(f"Model metadata visible: {model}")
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    print("Metadata checks passed. No manuals, embeddings or generation requests were sent.")


if __name__ == "__main__":
    main()
