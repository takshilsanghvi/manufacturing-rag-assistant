"""Small local usage counters. Never retain prompts, headers, or provider bodies."""


class ProviderTelemetry:
    def __init__(self):
        self.api_calls = 0
        self.reports = []

    def attempt(self):
        # Counts application SDK calls, not hidden SDK retry attempts.
        self.api_calls += 1

    def record(self, response, *, embedding=False):
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        values = {
            "input_tokens": getattr(usage, "prompt_tokens" if embedding else "input_tokens", None),
            "output_tokens": 0 if embedding else getattr(usage, "output_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        }
        if all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in values.values()):
            self.reports.append(values)

    def summary(self):
        # Missing usage must stay unknown, rather than looking like free usage.
        known = bool(self.reports) or self.api_calls == 0
        return {"api_calls": self.api_calls, "reported_calls": len(self.reports),
                **{key: sum(row[key] for row in self.reports) if known else None
                   for key in ("input_tokens", "output_tokens", "total_tokens")}}


def provider_usage(provider, *, executed):
    if not executed:
        return ProviderTelemetry().summary()
    meter = getattr(provider, "telemetry", None)
    return meter.summary() if isinstance(meter, ProviderTelemetry) else None
