"""Optional stateless LangGraph adapter for the existing legal pipeline."""

from __future__ import annotations

from typing import Any, TypedDict

from agentic_rag import AgenticRagResult, AgenticRagRunner, RouterDecision


class LegalState(TypedDict, total=False):
    query: str
    document: str
    route: RouterDecision
    router_used: bool
    retrieval: dict[str, Any]
    result: AgenticRagResult


def run_legal_graph(
    runner: AgenticRagRunner,
    *,
    masked_query: str,
    masked_document_context: str,
    request: Any = None,
) -> AgenticRagResult:
    from langgraph.graph import END, START, StateGraph

    def route(state: LegalState):
        result, used = runner._route(state["query"])
        return {"route": result, "router_used": used}

    def retrieve(state: LegalState):
        result = runner._retrieve(
            masked_query=state["query"], masked_document_context=state["document"],
            router_decision=state["route"], request=request,
        )
        return {"retrieval": result}

    def verify(state: LegalState):
        return {"result": runner._answer_with_retrieval(state["query"], state["retrieval"], state["router_used"])}

    graph = StateGraph(LegalState)
    graph.add_node("plan_query", route)
    graph.add_node("retrieve", retrieve)
    graph.add_node("verify", verify)
    graph.add_edge(START, "plan_query")
    graph.add_edge("plan_query", "retrieve")
    graph.add_edge("retrieve", "verify")
    graph.add_edge("verify", END)
    result = graph.compile().invoke(
        {"query": masked_query, "document": masked_document_context}, {"recursion_limit": 8},
    )
    return result["result"]
