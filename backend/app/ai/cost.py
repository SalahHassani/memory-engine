from __future__ import annotations


def _prices(config, model: str) -> tuple[float, float]:
    # Unknown models are priced like the most expensive known one, so the cap stays safe.
    return config.prices_usd_per_mtok.get(model, max(config.prices_usd_per_mtok.values()))


# Prompt caching: writing the cache costs 1.25x the input price, reading it 0.1x
# (some models read cheaper still; 0.1x keeps the spending cap on the safe side).
CACHE_WRITE_FACTOR = 1.25
CACHE_READ_FACTOR = 0.1
BATCH_FACTOR = 0.5  # Message Batches cost half of the normal price


def request_cost_eur(
    config, model: str, input_tokens: int, output_tokens: int, cache_read_tokens: int = 0, cache_write_tokens: int = 0
) -> float:
    """input_tokens are the uncached ones (the API reports cache reads and writes separately)."""
    p_in, p_out = _prices(config, model)
    usd = (
        input_tokens * p_in
        + cache_write_tokens * p_in * CACHE_WRITE_FACTOR
        + cache_read_tokens * p_in * CACHE_READ_FACTOR
        + output_tokens * p_out
    ) / 1e6
    return round(usd * config.usd_to_eur, 6)


def estimate_cost_eur(config, model: str, payload_chars: int, expected_output_tokens: int = 600) -> float:
    return request_cost_eur(config, model, payload_chars // 3 + 50, expected_output_tokens)
