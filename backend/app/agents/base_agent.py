from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from langgraph.graph import StateGraph, END
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, SystemMessage
from langchain_openai import ChatOpenAI

from backend.app.agents.state import (
    NegotiationState, AgentRole, AgentMessage, MessageType,
    NegotiationPhase, OwnershipProof, CustodyTerms, LogisticsTerms
)
from backend.app.core.config import settings


class BaseAgent(ABC):
    """Base class for all negotiation agents."""

    def __init__(self, role: AgentRole, config: Dict[str, Any] = None):
        self.role = role
        self.config = config or {}
        self.llm = ChatOpenAI(
            model=settings.LLM_MODEL,
            temperature=settings.LLM_TEMPERATURE,
            api_key=settings.OPENAI_API_KEY,
        )

    @abstractmethod
    def get_system_prompt(self) -> str:
        """Return the system prompt for this agent."""
        pass

    @abstractmethod
    def get_capabilities(self) -> List[str]:
        """Return list of capabilities this agent has."""
        pass

    async def process_message(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Process an incoming message and return updated state."""
        # Add message to history
        state["messages"].append(message)
        state["updated_at"] = message.timestamp
        state["version"] += 1

        # Process based on message type
        if message.type == MessageType.PROPOSAL:
            return await self.handle_proposal(state, message)
        elif message.type == MessageType.COUNTER_PROPOSAL:
            return await self.handle_counter_proposal(state, message)
        elif message.type == MessageType.REQUEST_INFO:
            return await self.handle_request_info(state, message)
        elif message.type == MessageType.PROVIDE_INFO:
            return await self.handle_provide_info(state, message)
        elif message.type == MessageType.ESCALATE:
            return await self.handle_escalate(state, message)

        return state

    async def handle_proposal(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle a proposal from another agent."""
        # Default: request clarification
        response = AgentMessage(
            id=f"msg-{state['version']}",
            from_agent=self.role,
            to_agent=message.from_agent,
            type=MessageType.REQUEST_INFO,
            payload={"request": "clarify_proposal", "original_proposal": message.payload},
            negotiation_id=state["negotiation_id"],
            in_reply_to=message.id,
        )
        state["pending_messages"].append(response)
        return state

    async def handle_counter_proposal(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle a counter-proposal."""
        return await self.handle_proposal(state, message)

    async def handle_request_info(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle a request for information."""
        response = AgentMessage(
            id=f"msg-{state['version']}",
            from_agent=self.role,
            to_agent=message.from_agent,
            type=MessageType.PROVIDE_INFO,
            payload={"response": "not_implemented"},
            negotiation_id=state["negotiation_id"],
            in_reply_to=message.id,
        )
        state["pending_messages"].append(response)
        return state

    async def handle_provide_info(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle provided information."""
        return state

    async def handle_escalate(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle escalation."""
        state["requires_escalation"] = True
        state["escalation_reason"] = message.payload.get("reason", "Escalated by counterparty")
        state["phase"] = NegotiationPhase.ESCALATED
        return state

    def create_message(
        self,
        to_agent: AgentRole,
        msg_type: MessageType,
        payload: Dict[str, Any],
        negotiation_id: str,
        in_reply_to: Optional[str] = None,
    ) -> AgentMessage:
        """Helper to create a message."""
        return AgentMessage(
            id=f"msg-{negotiation_id[:8]}-{len(payload)}",
            from_agent=self.role,
            to_agent=to_agent,
            type=msg_type,
            payload=payload,
            negotiation_id=negotiation_id,
            in_reply_to=in_reply_to,
        )

    async def evaluate_with_llm(self, prompt: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Evaluate a decision using LLM with structured output."""
        messages = [
            SystemMessage(content=self.get_system_prompt()),
            HumanMessage(content=f"Context: {context}\n\nTask: {prompt}"),
        ]
        response = await self.llm.ainvoke(messages)
        # Parse response - in production use structured output
        return {"reasoning": response.content, "decision": "pending"}

    def get_agent_state(self, state: NegotiationState) -> Dict[str, Any]:
        """Get this agent's internal state."""
        return state["agent_states"].get(self.role.value, {})

    def set_agent_state(self, state: NegotiationState, agent_state: Dict[str, Any]) -> NegotiationState:
        """Set this agent's internal state."""
        state["agent_states"][self.role.value] = agent_state
        return state