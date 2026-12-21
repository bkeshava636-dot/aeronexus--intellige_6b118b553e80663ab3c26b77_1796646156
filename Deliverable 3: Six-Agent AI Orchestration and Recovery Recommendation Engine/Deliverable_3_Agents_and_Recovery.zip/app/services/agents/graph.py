"""LangGraph sequential orchestration for the six AeroNexus agents (Subtask 3.2.5)."""

from __future__ import annotations

from functools import partial
from typing import Any, Optional

from langgraph.graph import END, START, StateGraph

from app.services.agents.baggage_agent import run_baggage_agent
from app.services.agents.crew_agent import run_crew_agent
from app.services.agents.flight_delay_agent import run_flight_delay_agent
from app.services.agents.gate_agent import run_gate_agent
from app.services.agents.passenger_agent import run_passenger_agent
from app.services.agents.resolution_agent import run_resolution_agent
from app.services.agents.state import AgentState, PIPELINE_SEQUENCE
from app.services.providers.groq_client import GroqClient


def build_agent_graph(*, groq_client: Optional[GroqClient] = None) -> Any:
    """Compile the sequential six-agent LangGraph ``StateGraph``.

    Execution order:
      START -> flight_delay_agent -> passenger_agent -> gate_agent
            -> baggage_agent -> crew_agent -> resolution_agent -> END
    """
    graph = StateGraph(AgentState)

    resolution_node = (
        partial(run_resolution_agent, groq_client=groq_client)
        if groq_client is not None
        else run_resolution_agent
    )

    graph.add_node("flight_delay_agent", run_flight_delay_agent)
    graph.add_node("passenger_agent", run_passenger_agent)
    graph.add_node("gate_agent", run_gate_agent)
    graph.add_node("baggage_agent", run_baggage_agent)
    graph.add_node("crew_agent", run_crew_agent)
    graph.add_node("resolution_agent", resolution_node)

    graph.add_edge(START, PIPELINE_SEQUENCE[0])
    for current_node, next_node in zip(PIPELINE_SEQUENCE, PIPELINE_SEQUENCE[1:]):
        graph.add_edge(current_node, next_node)
    graph.add_edge(PIPELINE_SEQUENCE[-1], END)

    return graph.compile()


def run_agent_pipeline(
    initial_state: AgentState,
    *,
    groq_client: Optional[GroqClient] = None,
) -> AgentState:
    """Execute the full six-agent LangGraph pipeline on a canonical ``AgentState``."""
    compiled = build_agent_graph(groq_client=groq_client)
    return compiled.invoke(initial_state)
