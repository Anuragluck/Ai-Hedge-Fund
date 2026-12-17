from langgraph.graph import StateGraph, START, END
from agents.state import HedgeFundState
from agents.data_fetcher import fetch_market_data
from agents.analysts import technical_analyst, fundamental_analyst, sentiment_analyst, risk_analyst
from agents.portfolio_mgr import portfolio_manager
from agents.challenge import challenge_analyst

workflow = StateGraph(HedgeFundState)
workflow.add_node("data_fetcher", fetch_market_data)
workflow.add_node("tech_analyst", technical_analyst)
workflow.add_node("fundamental_analyst", fundamental_analyst)
workflow.add_node("sentiment_analyst", sentiment_analyst)
workflow.add_node("risk_analyst", risk_analyst)
workflow.add_node("portfolio_boss", portfolio_manager)
workflow.add_node("challenge_analyst", challenge_analyst)

workflow.add_edge(START, "data_fetcher")
workflow.add_edge("data_fetcher", "tech_analyst")
workflow.add_edge("data_fetcher", "fundamental_analyst")
workflow.add_edge("data_fetcher", "sentiment_analyst")
workflow.add_edge("data_fetcher", "risk_analyst")
workflow.add_edge(["tech_analyst", "fundamental_analyst", "sentiment_analyst", "risk_analyst"], "portfolio_boss")
workflow.add_edge("portfolio_boss", "challenge_analyst")
workflow.add_edge("challenge_analyst", END)

app = workflow.compile()
