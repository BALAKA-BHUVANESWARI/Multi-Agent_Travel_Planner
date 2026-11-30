"""What the recorded AI tokens would cost at prices you give. No price is built in, and this is never a bill.

Used by the dashboard and by ``python -m evaluation.run_evaluation --records``.
"""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


def load_prices(path: str | Path | None) -> dict | None:
    """{"currency": "...", "models": {name: {"input_per_million": n, "output_per_million": n}}}, or None."""
    if not path:
        return None
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_float=str, parse_int=str)
        currency, models = str(data["currency"]).strip(), data["models"]
        prices = {name: (Decimal(str(m["input_per_million"])), Decimal(str(m["output_per_million"])))
                  for name, m in models.items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, InvalidOperation):
        raise ValueError('the price file must look like {"currency": "USD", "models": {"model name": '
                         '{"input_per_million": 0.0, "output_per_million": 0.0}}}') from None
    if not currency or not prices or any(not v.is_finite() or v < 0 for pair in prices.values() for v in pair):
        raise ValueError("the price file needs a currency and prices of zero or more")
    return {"currency": currency, "models": prices}


def cost(usage: list[dict], prices: dict | None) -> dict:
    """``usage``: rows with model, tokens_in, tokens_out. Money is worked out with Decimal."""
    used: dict = {}
    for row in usage:
        if row.get("tokens_in") or row.get("tokens_out"):
            pair = used.setdefault(row["model"], [0, 0])
            pair[0] += row.get("tokens_in") or 0
            pair[1] += row.get("tokens_out") or 0
    if not used:
        return {"value": None, "note": "not worked out: no AI tokens were used"}
    if prices is None:
        return {"value": None, "note": "not worked out: no prices are configured (--prices FILE or EVAL_PRICES)"}
    total, unpriced, by_model = Decimal(0), [], {}
    for model, (tokens_in, tokens_out) in sorted(used.items()):
        if model not in prices["models"]:
            unpriced.append(model)
            continue
        per_in, per_out = prices["models"][model]
        amount = (per_in * tokens_in + per_out * tokens_out) / Decimal(1_000_000)
        by_model[model] = str(amount.quantize(Decimal("0.000001")))
        total += amount
    if not by_model:
        return {"value": None, "note": "not worked out: no price is given for " + ", ".join(unpriced)}
    note = "from your prices and the recorded tokens; voice is not included. It is not a bill."
    if unpriced:
        note = "PARTIAL: no price for " + ", ".join(unpriced) + ". " + note
    return {"value": str(total.quantize(Decimal("0.000001"))), "currency": prices["currency"],
            "partial": bool(unpriced), "by_model": by_model, "note": note}
