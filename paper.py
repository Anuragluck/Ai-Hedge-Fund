"""Named paper funds. Preview one completed US session and approve its exact hash."""
import argparse
import json
from contextlib import closing

from agents.config import FEE_BPS, SLIPPAGE_BPS
from agents.ledger import connect, create, reconcile, step, stop, transaction
from agents.market import CACHE, ROOT, STOCKS, UNIVERSE, last_session, load_sample, refresh
from agents.strategies import backtest_plan
from agents.simulator import metrics, simulate


def mix(text):
    return {key: float(value) for key, value in (item.split("=") for item in text.split(","))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices="create list status history halt resume repair preview apply backtest".split())
    parser.add_argument("name", nargs="?", default="research")
    parser.add_argument("--approve")
    parser.add_argument("--mix", type=mix, default="risk21=0.5,trend=0.25,inverse_vol=0.25")
    parser.add_argument("--universe", choices=["stocks", "etfs"], default="stocks")
    parser.add_argument("--capital", type=float, default=100000)
    parser.add_argument("--position", type=float, default=.1)
    parser.add_argument("--gross", type=float, default=.8)
    parser.add_argument("--start", default="2014-01-01", help="Backtest only")
    args = parser.parse_args()
    action, name = args.action, args.name
    if action == "apply" and not args.approve:
        parser.error("Pass the token returned by preview with --approve")
    with closing(connect(ROOT / "local_runs" / "paper.sqlite3")) as db:
        if action == "list":
            for row in db.execute("SELECT name,stopped FROM funds"):
                print(row[0], row[1] or "active")
            return
        if action == "create":
            spec = dict(symbols=STOCKS if args.universe == "stocks" else UNIVERSE,
                        since=str(last_session().date()), capital=args.capital, mix=args.mix,
                        position=args.position, gross=args.gross,
                        commission_bps=FEE_BPS, slippage_bps=SLIPPAGE_BPS)
            create(db, name, spec)
            print(name, spec)
            return
        if action == "halt":
            stop(db, name, "Manual halt")
            return
        with transaction(db, name):
            spec, last, head, stopped = reconcile(db, name, repair=action == "repair")
            if action == "repair":
                print("Reconciliation complete. Check status before resuming.")
                return
            if action == "resume":
                stop(db, name, "")
                return
            if action == "status":
                print(json.dumps(dict(spec=spec, last=last, head=head, stopped=stopped), indent=2))
                return
            if action == "history":
                for (body,) in db.execute("SELECT body FROM sessions WHERE name=? ORDER BY day", (name,)):
                    print(body)
                for event in db.execute("SELECT stamp,message FROM events WHERE name=?", (name,)):
                    print(*event)
                return
        if stopped and action != "backtest":
            raise SystemExit(f"Halted: {stopped}")
        try:
            opens, closes, meta = load_sample(None if (CACHE / "latest").exists() else refresh())
            if closes.index[-1] != last_session():
                opens, closes, meta = load_sample(refresh())
            if closes.index[-1] != last_session():
                raise ValueError("Stale sample")
        except Exception as exc:
            if action != "backtest":
                stop(db, name, f"Data failure: {type(exc).__name__}")
            raise
        if action == "backtest":
            names = spec["symbols"]
            closes = closes[names]
            plan = backtest_plan(closes, closes.index.searchsorted(args.start), spec)
            book, orders = simulate(opens[names], closes, plan, spec["capital"],
                                    spec["commission_bps"], spec["slippage_bps"])
            daily = book.equity / book.equity.shift(1, fill_value=spec["capital"]) - 1
            print(meta["sha256"], book.index[0], book.index[-1], len(orders), "orders")
            print(json.dumps(metrics(daily), indent=2))
            return
        print(json.dumps(step(db, name, opens, closes, args.approve if action == "apply" else None), indent=2))


if __name__ == "__main__":
    main()
