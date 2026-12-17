"""Evaluate only decisions actually recorded before a future opening auction."""
import argparse
import json
from datetime import timedelta
from pathlib import Path

import pandas as pd

from agents.audit import AUDIT_FILE, SCAN_FILE, verify
from agents.market import history, last_session, schedule


def recorded_decisions(path):
    verify(path)
    events = []
    if not Path(path).exists():
        return events
    with open(path, encoding="utf-8") as f:
        for line in f:
            record = json.loads(line)
            at = pd.Timestamp(record["recorded_at_utc"])
            if at.tzinfo is None:
                raise ValueError("Missing audit timezone")
            for ticker, data in record.get("analysis", {}).items():
                decision = data.get("decision", {})
                if decision.get("action") in ("BUY", "SELL", "HOLD"):
                    events.append((at, ticker, decision["action"], decision.get("score"),
                                   data.get("sentiment", {}).get("signal")))
    return sorted(events, key=lambda event: event[0])


def evaluate_events(events, sessions, prices, horizon):
    seen = set()
    rows = []
    for at, symbol, action, score, tone in events:
        # Even an intraday signal must wait until a strictly later regular open.
        i = sessions.market_open.searchsorted(at, side="right")
        if i == len(sessions):
            raise ValueError("Calendar does not extend to next open")
        entry = sessions.index[i]
        if (entry, symbol) in seen:
            continue
        seen.add((entry, symbol))
        row = {"recorded_utc": at.isoformat(), "ticker": symbol, "action": action, "score": score,
               "sentiment": tone, "entry": entry.date(), "status": "pending"}
        end = i + horizon - 1
        if end < len(sessions) and sessions.index[end] <= prices["SPY"].index[-1]:
            exit_day = sessions.index[end]
            def outcome(ticker):
                frame = prices[ticker]
                return 100 * (frame.at[exit_day, "Close"] / frame.at[entry, "Open"] - 1)
            move = outcome(symbol)
            row.update(status="observed", end=exit_day.date(), stock_pct=move, spy_pct=outcome("SPY"),
                       gap_pp=move - outcome("SPY"))
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", action="store_true", help="Evaluate the original paper log instead of scans")
    parser.add_argument("--sessions", type=int, default=5, choices=[1, 5, 20, 63])
    args = parser.parse_args()
    source = AUDIT_FILE if args.paper else SCAN_FILE
    events = recorded_decisions(source)
    if not events:
        print("No recorded decisions yet.")
        return
    until = last_session()
    start = min(events[0][0].tz_convert("America/New_York").date(), until.date()) - timedelta(days=5)
    calendar = schedule(start, until.date() + timedelta(days=14))
    prices = {s: history(s, str(start), until) for s in sorted({"SPY"} | {e[1] for e in events})}
    result = evaluate_events(events, calendar, prices, args.sessions)
    name = "paper" if args.paper else "scans"
    folder = Path("local_runs")
    folder.mkdir(exist_ok=True)
    result.to_csv(folder / f"forward_{name}_{args.sessions}d.csv", index=False)
    print(result.to_string(index=False, float_format=lambda x: f"{x:+.2f}"))
    print("First recorded action per symbol and next open. Gross market moves, including HOLD observations.")
    print("These overlapping observations are not independent trades or portfolio returns.")


if __name__ == "__main__":
    main()
