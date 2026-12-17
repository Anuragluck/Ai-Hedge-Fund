"""Search monthly target mixtures on development data and apply a validation gate."""
import numpy as np
import optuna
import pandas as pd

from agents.competition import replay
from agents.simulator import metrics


def blend(targets, weights):
    dates = list(targets["Combined"])
    result = {}
    for d in dates:
        total = {}
        for key, share in weights.items():
            for s, fraction in targets[key][d].items():
                total[s] = total.get(s, 0.) + share * fraction
        result[d] = total
    return result


def objective(daily):
    """Growth less a drawdown penalty in percentage points."""
    info = metrics(daily)
    return float(info["CAGR %"] + .30 * info["Max DD %"])


def select(opens, closes, books, trials=24):
    keys = [s for s in ("Momentum", "Learned", "Ensemble", "Fundamental", "Growth",
                        "Combined", "Defensive") if s in books]
    targets = {s: books[s].targets for s in keys}
    def period(start, end):
        mask = (closes.index >= start) & (closes.index < end)
        o, c = opens.loc[mask], closes.loc[mask]
        plans = {k: {d: w for d, w in plan.items() if o.index[0] < d <= o.index[-1]}
                 for k, plan in targets.items()}
        return lambda weights: objective(replay(o, c, blend(plans, weights)).returns)

    # One full calendar month removed before validation and final evaluation.
    train = period("2013-12-01", "2019-12-01")
    check = period("2019-12-31", "2022-12-01")
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=42))
    def fit(trial):
        raw = np.array([trial.suggest_float(k, .01, 1., log=True) for k in keys])
        weights = dict(zip(keys, (raw / raw.sum()).tolist()))
        trial.set_user_attr("weights", weights)
        return train(weights)
    study.optimize(fit, n_trials=trials)
    best = study.best_trial.user_attrs["weights"]
    fixed = {"Combined": 1.}
    candidate, baseline = check(best), check(fixed)
    chosen = best if candidate > baseline else fixed
    report = dict(trials=trials, train_score=study.best_value, validation_score=candidate,
                  validation_fixed=baseline, proposed=best, selected=chosen,
                  selection_date="2023-01-01", seed=42,
                  search=[dict(score=t.value, **t.user_attrs["weights"]) for t in study.trials])
    # No backfill of tuned weights into development or validation.
    plan = blend(targets, chosen)
    for day in plan:
        if day.year < 2023:
            plan[day] = targets["Combined"][day]
    return plan, report
