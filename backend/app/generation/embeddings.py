"""One embedding implementation for both ingestion and query vectors."""

import math

from openai import APIConnectionError, APIStatusError, OpenAI

from backend.app.core.config import OpenAISettings
from backend.app.core.telemetry import ProviderTelemetry
from backend.app.ingestion.chunks import DIMENSIONS, EMBEDDING_MODEL


class ProviderError(RuntimeError):
    """Safe user-facing provider failure; do not display raw provider exceptions."""


class OpenAIEmbedder:
    def __init__(self, settings: OpenAISettings):
        if settings.embedding_model != EMBEDDING_MODEL:
            raise ValueError("The embedding model differs from the approved index configuration.")
        self.client = OpenAI(api_key=settings.api_key, timeout=30, max_retries=2)
        self.telemetry = ProviderTelemetry()

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.telemetry.attempt()
        try:
            response = self.client.embeddings.create(
                model=EMBEDDING_MODEL, dimensions=DIMENSIONS,
                input=texts, encoding_format="float",
            )
        except APIConnectionError:
            raise ProviderError("Cannot reach OpenAI. Check the connection and retry.") from None
        except APIStatusError as exc:
            messages = {401: "OpenAI rejected the configured API key.",
                        403: "OpenAI access is not permitted for this API key.",
                        429: "OpenAI quota or rate limit reached; check billing or retry later.",
                        400: "OpenAI rejected an embedding input; indexing has not been activated."}
            raise ProviderError(messages.get(exc.status_code, "OpenAI embedding request failed. Retry later.")) from None
        self.telemetry.record(response, embedding=True)
        data = sorted(response.data, key=lambda row: row.index)
        if [row.index for row in data] != list(range(len(texts))):
            raise ProviderError("OpenAI returned incomplete embedding results.")
        vectors = [row.embedding for row in data]
        for vector in vectors:
            if len(vector) != DIMENSIONS or not all(math.isfinite(x) for x in vector) or not any(vector):
                raise ProviderError("OpenAI returned an invalid embedding vector.")
        return vectors

    def close(self):
        self.client.close()
