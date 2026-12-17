"""Exhaustive discrete analyst check and five synthetic paper-account scenarios."""
from contextlib import redirect_stdout
import csv
from io import StringIO
from itertools import product
from pathlib import Path

from agents.challenge import challenge_analyst, TONES
from agents.decision import decide
from agents.portfolio_state import apply_orders, new_portfolio
from agents.risk_manager import review_trades

FUNDAMENTALS = ("OVERVALUED", "FAIR", "UNDERVALUED", "N/A")
ACCOUNTS = {
    # Cash, units, average cost, equity peak. All reviews mark the stock at $100.
    "cash": (100000, 0, 0, 100000),
    "below_peak": (80000, 0, 0, 100000),
    "at_cap": (90000, 100, 100, 100000),
    "stop_loss": (95000, 50, 110, 100500),
    "small_holding": (95000, 50, 100, 100000),
}


def audit():
    for technical, fundamental, tone in product(TONES, FUNDAMENTALS, TONES):
        inputs = dict(technical=technical, fundamental=fundamental, sentiment=tone)
        decision = decide(inputs)
        state = {f"{key}_signal": value for key, value in inputs.items()}
        challenge = challenge_analyst({**state, "portfolio_decision": decision})["challenge"]
        decision.update(current_price=100, challenge=challenge)
        for account, policy in product(ACCOUNTS, (False, True)):
            cash, qty, cost, peak = ACCOUNTS[account]
            p = new_portfolio(cash)
            p["peak_equity"] = peak
            if qty:
                p["holdings"]["TEST"] = dict(quantity=qty, avg_price=cost)
            prices = {"TEST": 100}
            orders, summary = review_trades(p, {"TEST": decision}, prices, stable_buys=policy)
            with redirect_stdout(StringIO()):
                apply_orders(p, orders, prices)
            buys = sum(o["quantity"] for o in orders if o["approved"] and o["side"] == "BUY")
            sells = sum(o["quantity"] for o in orders if o["approved"] and o["side"] == "SELL")
            remaining = p["holdings"].get("TEST", {}).get("quantity", 0)
            ok = (p["cash"] == summary["cash_after_orders"] and p["cash"] >= 0
                  and remaining == qty + buys - sells and 0 <= remaining <= 100
                  and (account != "stop_loss" or (sells == qty and not buys))
                  and (account != "below_peak" or not buys)
                  and (not policy or not challenge["sensitive"] or not buys))
            if not ok:
                raise AssertionError((inputs, account, policy, orders))
            yield {**inputs, "proposal": decision["action"], "score": decision["score"],
                   "sensitive": challenge["sensitive"], "without_news": challenge["actions"]["N/A"],
                   "account": account, "stable_buys": policy, "bought": buys, "sold": sells,
                   "cash_after": p["cash"]}


if __name__ == "__main__":
    rows = list(audit())
    output = Path(__file__).resolve().parents[1] / "results" / "decision_audit.csv"
    with output.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(len(rows), "verified reviews")
    for policy in (False, True):
        subset = [r for r in rows if r["stable_buys"] == policy]
        print("Stable buys", policy, "buys", sum(r["bought"] > 0 for r in subset),
              "sells", sum(r["sold"] > 0 for r in subset))
