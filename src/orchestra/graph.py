from langgraph.graph import StateGraph, START, END

from src.orchestra.state import OrchestraState
from src.orchestra.nodes.supervisor import supervisor_node
from src.orchestra.nodes.offer_agent import offer_agent_node
from src.orchestra.nodes.analysis_agent import analysis_agent_node
from src.orchestra.nodes.doc_qa_agent import doc_qa_agent_node


def _route(state: OrchestraState) -> str:
    """Conditional edge: reads state["route"] set by the supervisor node."""
    return state.get("route") or "document_qa"


def build_graph() -> StateGraph:
    graph = StateGraph(OrchestraState)

    graph.add_node("supervisor",    supervisor_node)
    graph.add_node("offer_agent",   offer_agent_node)
    graph.add_node("analytics",     analysis_agent_node)
    graph.add_node("doc_qa",        doc_qa_agent_node)

    graph.add_edge(START, "supervisor")

    graph.add_conditional_edges(
        "supervisor",
        _route,
        {
            "offer_letter":  "offer_agent",
            "analytics":     "analytics",
            "document_qa":   "doc_qa",
        },
    )

    graph.add_edge("offer_agent", END)
    graph.add_edge("analytics",   END)
    graph.add_edge("doc_qa",      END)

    return graph


advanced_graph = build_graph().compile()
