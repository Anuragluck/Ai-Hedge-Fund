"""Check whether a news label can change a decision before risk review."""
from agents.decision import decide

TONES = ("BEARISH", "NEUTRAL", "BULLISH", "N/A")


def challenge_analyst(state):
    fixed = {"technical": state.get("technical_signal"), "fundamental": state.get("fundamental_signal")}
    variants = {tone: decide({**fixed, "sentiment": tone}) for tone in TONES}
    selected = variants.get(state.get("sentiment_signal"), variants["N/A"])
    decision = state["portfolio_decision"]
    if selected["score"] != decision["score"] or selected["action"] != decision["action"]:
        raise ValueError("Portfolio decision disagrees with the recorded signals")
    actions = {tone: case["action"] for tone, case in variants.items()}
    values = [case["score"] for case in variants.values()]
    return {"challenge": {"actions": actions, "min_score": min(values), "max_score": max(values),
                          "sensitive": len(set(actions.values())) > 1,
                          "changed_without_news": decision["action"] != actions["N/A"]}}
