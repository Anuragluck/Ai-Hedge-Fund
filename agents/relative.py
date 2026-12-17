"""Expanding, benchmark-relative sector forecasts. Daily bars, monthly training origins."""
import numpy as np
import pandas as pd

SECTORS = "XLB XLE XLF XLI XLK XLP XLU XLV XLY".split()
REFS = ["SPY", "QQQ"]
HORIZONS = ("month", 5, 21, 63, 126)
# Switching a unit from the core and back involves four one-way trades.
HURDLE = .004
EMBARGO = 5


def features(close):
    """Only consume the 253 completed sessions preceding the simulated auction."""
    data = close[-253:]
    if data.shape != (253, len(SECTORS) + 2) or not (np.isfinite(data) & (data > 0)).all():
        raise ValueError("Invalid sector history")
    momentum = data[-22] / data[0] - 1
    eligible = np.zeros(len(SECTORS), dtype=bool)
    top = np.argsort(-momentum[:-2], kind="stable")[:2]
    eligible[top] = momentum[top] > momentum[-2:].max()
    daily = data[-63:] / data[-64:-1] - 1
    values = np.array([momentum, data[-1] / data[-64] - 1, data[-1] / data[-22] - 1,
                       daily.std(axis=0), np.minimum(daily, 0).std(axis=0)])
    # Scale each feature within this cross-section, never over future observations.
    x = (values[:, :-2] - values[:, -2:].mean(axis=1, keepdims=True))
    x = x / np.maximum(values.std(axis=1, keepdims=True), 1e-6)
    return x.T.clip(-4, 4), eligible


def _fit(x, y, query):
    # Multi-output ridge. Returns and binary labels use the same fixed penalty.
    center = x.mean(axis=0)
    z = x - center
    weights = np.linalg.solve(z.T @ z + 100 * np.eye(z.shape[1]), z.T @ (y - y.mean(axis=0)))
    return y.mean(axis=0) + (query - center) @ weights


def forecast(opens, closes, calendar, horizon="month", live=False):
    """Return decisions and separately timestamped outcomes for evaluation.

    calendar includes future session *dates*, never future quotes. The optional
    latest non-monthly query is diagnostic and cannot enter the training set.
    """
    if horizon not in HORIZONS or not opens.index.equals(closes.index):
        raise ValueError("Unknown horizon or misaligned sessions")
    n = len(opens)
    if not calendar.is_unique or not calendar.is_monotonic_increasing or not calendar[:n].equals(opens.index):
        raise ValueError("Bad session calendar")
    columns = SECTORS + REFS
    o, c = opens[columns].to_numpy(), closes[columns].to_numpy()
    if not (np.isfinite(o) & (o > 0)).all():
        raise ValueError("Invalid opening prices")
    months = np.flatnonzero(calendar[1:].month != calendar[:-1].month) + 1
    entries = [i for i in months if 253 <= i < n]
    if live:
        if n < 253 or len(calendar) <= n:
            raise ValueError("Missing live calendar")
        if horizon != "month" or n in months:
            entries.append(n)
    rows, history, scored = [], [], []
    for i in entries:
        end = months[months.searchsorted(i, side="right")] if horizon == "month" else i + horizon
        x, candidate = features(c[:i])
        # Both model training and its reliability gate observe the same five-session gap.
        train = [pair for day, pair in history if day < i - EMBARGO]
        if len(train) >= 24:
            tx, ty = (np.concatenate(arr) for arr in zip(*train))
            raw = _fit(tx, ty, x)
            mean, prob = raw[:, :2], raw[:, 2:].clip(.01, .99)
            base = ty[:, 2:].mean(axis=0)
            known = [a for day, a in scored if day < i - EMBARGO]
            # Correct probability bias using prior out-of-sample errors only.
            # Each month has equal influence. Shrink toward zero with 12 pseudo-months.
            if known:
                prob = (prob + np.sum([a[0] for a in known], axis=0) / (12 + len(known))).clip(.01, .99)
            checks = [a[1] for a in known if a[1] is not None][-36:]
            gate = len(checks) >= 24 and bool((np.mean(checks, axis=0) > 0).all())
            proposed = candidate & (prob > .5).all(axis=1) & (mean > 0).all(axis=1)
        else:
            mean = prob = np.full((len(SECTORS), 2), np.nan)
            base = [np.nan, np.nan]
            gate, proposed, checks = False, np.zeros(len(SECTORS), dtype=bool), []
        # Evaluation comes after prediction. Future outcomes stay out of decision columns.
        excess = np.full((len(SECTORS), 2), np.nan)
        if end < n:
            ret = o[end] / o[i] - 1
            excess = ret[:-2, None] - ret[None, -2:] - HURDLE
            hits = (excess > 0).astype(float)
            history.append((end, (x, np.column_stack([excess, hits]))))
            if len(train) >= 24:
                check = None
                if proposed.any():
                    improvement = (hits - base)**2 - (hits - prob)**2
                    check = np.r_[improvement[proposed].mean(axis=0), excess[proposed].mean(axis=0)]
                scored.append((end, ((hits - prob).mean(axis=0), check)))
        for k, symbol in enumerate(SECTORS):
            row = dict(signal=calendar[i-1], entry=calendar[i], exit=calendar[end],
                       horizon=str(horizon), symbol=symbol, training_months=len(train),
                       candidate=candidate[k], proposed=proposed[k], evidence_months=len(checks),
                       approved=gate and proposed[k])
            for j, ref in enumerate(REFS):
                row.update({f"prob_{ref}": prob[k,j], f"base_{ref}": base[j],
                            f"edge_{ref}": mean[k,j], f"actual_{ref}": excess[k,j]})
            rows.append(row)
    return pd.DataFrame(rows)


def scorecard(panel):
    """Compare Brier scores with an expanding historical rate on matched rows."""
    rows = []
    for h, frame in panel.groupby("horizon"):
        for ref in REFS:
            actual, prob, base = [f"{key}_{ref}" for key in ("actual", "prob", "base")]
            valid = frame.dropna(subset=[actual, prob, base])
            for group in ("all", "proposed", "approved"):
                f = valid if group == "all" else valid.loc[valid[group]]
                hit = (f[actual] > 0).astype(float)
                errors = pd.DataFrame({"brier": (hit - f[prob])**2, "baseline": (hit - f[base])**2,
                                       "hit_rate": hit, "mean_probability": f[prob],
                                       "mean_net_gap": f[actual]})
                monthly = errors.groupby(f.entry).mean()
                rows.append(dict(horizon=h, benchmark=ref, group=group, predictions=len(f),
                                 months=len(monthly), **monthly.mean().to_dict()))
    return pd.DataFrame(rows)
