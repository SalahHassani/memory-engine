from __future__ import annotations


def _prices(config, model: str) -> tuple[float, float]:
    # Unknown models are priced like the most expensive known one, so the cap stays safe.
    return config.prices_usd_per_mtok.get(model, max(config.prices_usd_per_mtok.values()))


def request_cost_eur(config, model: str, input_tokens: int, output_tokens: int) -> float:
    p_in, p_out = _prices(config, model)
    usd = input_tokens / 1e6 * p_in + output_tokens / 1e6 * p_out
    return round(usd * config.usd_to_eur, 6)


def estimate_cost_eur(config, model: str, payload_chars: int, expected_output_tokens: int = 600) -> float:
    return request_cost_eur(config, model, payload_chars // 3 + 50, expected_output_tokens)
