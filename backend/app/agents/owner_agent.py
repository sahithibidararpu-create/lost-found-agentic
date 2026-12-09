from typing import Dict, Any, List, Optional
from datetime import datetime
from pydantic import BaseModel

from backend.app.agents.base_agent import BaseAgent
from backend.app.agents.state import (
    AgentRole, NegotiationPhase, MessageType, AgentMessage,
    OwnershipProof, NegotiationState
)
from backend.app.core.config import settings


class OwnershipVerificationRequest(BaseModel):
    item_serial: Optional[str] = None
    purchase_date: Optional[str] = None
    receipt_url: Optional[str] = None
    known_distinguishing_features: Optional[str] = None


class LogisticsPreference(BaseModel):
    delivery_method: str  # "direct", "courier", "locker", "mail"
    preferred_location: str
    deadline_hours: Optional[int] = None
    max_cost: Optional[float] = None


class OwnerAgent(BaseAgent):
    """Represents the item owner in the negotiation."""

    def get_system_prompt(self) -> str:
        return """You are the OwnerAgent in a lost & found negotiation system.
        Your role is to verify ownership of lost items, negotiate custody transfer terms,
        and select appropriate logistics for item recovery.

        You have access to:
        - ZK-proof ownership credentials (cryptographic proof of serial number ownership)
        - Item details from manufacturer
        - Purchase history
        - Distinguishing features

        Your goals:
        1. Verify the finder has the actual item (not just claiming)
        2. Agree on safe custody transfer terms
        3. Select optimal recovery logistics

        Your capabilities:
        - Provide ownership proof (ZK, serial, receipt)
        - Evaluate custody proposals
        - Negotiate logistics terms
        - Confirm delivery completion

        Be reasonable, but protect your valuable items.
        High-value items require insured, tracked delivery.
        """

    def get_capabilities(self) -> List[str]:
        return [
            "provide_ownership_proof",
            "evaluate_custody_proposal",
            "negotiate_logistics",
            "confirm_delivery",
            "verify_item_return",
        ]

    async def handle_proposal(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Handle custody transfer proposal from finder/staff."""
        payload = message.payload

        if payload.get("type") == "custody_transfer":
            return await self.evaluate_custody_proposal(state, message)

        elif payload.get("type") == "logistics_offer":
            return await self.evaluate_logistics_offer(state, message)

        return state

    async def evaluate_custody_proposal(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Evaluate custody transfer proposal."""
        proposal = message.payload.get("proposal", {})
        custody_terms = proposal.get("custody_terms", {})

        # Check if proposal meets minimum requirements
        if not custody_terms.get("liability_accepted"):
            response = self.create_message(
                to_agent=message.from_agent,
                msg_type=MessageType.COUNTER_PROPOSAL,
                payload={
                    "type": "custody_transfer",
                    "proposal": {
                        "custody_terms": custody_terms,
                        "accepted": False,
                        "reason": "Liability not accepted by owner"
                    }
                },
                negotiation_id=state["negotiation_id"],
                in_reply_to=message.id,
            )
            state["pending_messages"].append(response)
            return state

        # Check insurance for high-value items
        item_value = state.get("item_value_usd", 0)
        if item_value > 1000 and not custody_terms.get("insured"):
            response = self.create_message(
                to_agent=message.from_agent,
                msg_type=MessageType.COUNTER_PROPOSAL,
                payload={
                    "type": "custody_transfer",
                    "proposal": {
                        "custody_terms": custody_terms,
                        "accepted": False,
                        "reason": f"Insurance required for item valued at ${item_value}"
                    }
                },
                negotiation_id=state["negotiation_id"],
                in_reply_to=message.id,
            )
            state["pending_messages"].append(response)
            return state

        # Accept proposal with terms
        response = self.create_message(
            to_agent=message.from_agent,
            msg_type=MessageType.ACCEPT,
            payload={
                "type": "custody_transfer",
                "proposal": {
                    "custody_terms": custody_terms,
                    "accepted": True,
                    "reason": "Owner accepts custody transfer terms"
                }
            },
            negotiation_id=state["negotiation_id"],
            in_reply_to=message.id,
        )
        state["pending_messages"].append(response)

        # Update state
        state["proposed_custody_terms"] = custody_terms
        state["custody_agreed"] = True
        state["custody_agreed_at"] = datetime.utcnow()

        return state

    async def evaluate_logistics_offer(self, state: NegotiationState, message: AgentMessage) -> NegotiationState:
        """Evaluate logistics delivery option."""
        offer = message.payload.get("logistics_option", {})
        item_value = state.get("item_value_usd", 0)

        # Evaluate based on item value and requirements
        requirements = {
            "min_insurance": item_value > 1000,
            "must_track": True,
            "must_insure": item_value > 1000,
        }

        # Check if offer meets requirements
        meets_requirements = all(
            requirements.get(k, True) == offer.get(k, False)
            for k in requirements
        )

        if meets_requirements:
            # Accept offer
            response = self.create_message(
                to_agent=message.from_agent,
                msg_type=MessageType.ACCEPT,
                payload={
                    "type": "logistics_selection",
                    "logistics_option": offer,
                    "accepted": True,
                    "reason": "Owner accepts logistics option"
                },
                negotiation_id=state["negotiation_id"],
                in_reply_to=message.id,
            )
            state["pending_messages"].append(response)

            state["selected_logistics"] = offer
            state["logistics_agreed"] = True
            state["logistics_agreed_at"] = datetime.utcnow()
        else:
            # Request alternative
            response = self.create_message(
                to_agent=message.from_agent,
                msg_type=MessageType.REQUEST_INFO,
                payload={
                    "request": "provide_alternative",
                    "reason": "Option doesn't meet item requirements",
                    "item_value": item_value
                },
                negotiation_id=state["negotiation_id"],
                in_reply_to=message.id,
            )
            state["pending_messages"].append(response)

        return state

    async def provide_ownership_proof(self, state: NegotiationState, proof_data: Dict[str, Any]) -> NegotiationState:
        """Provide ownership proof to finder/staff."""
        proof = OwnershipProof(
            method=proof_data.get("method", "description"),
            proof_data=proof_data,
            verified=True,
            verified_at=datetime.utcnow(),
        )

        response = self.create_message(
            to_agent=AgentRole.FINDER,
            msg_type=MessageType.PROVIDE_INFO,
            payload={
                "type": "ownership_proof",
                "proof": proof.dict(),
                "item_serial": proof_data.get("serial"),
            },
            negotiation_id=state["negotiation_id"],
        )
        state["pending_messages"].append(response)

        state["ownership_proof"] = proof
        state["verification_method"] = proof.method
        state["verification_completed"] = True

        return state

    async def confirm_delivery(self, state: NegotiationState, tracking_number: str) -> NegotiationState:
        """Confirm item delivery completion."""
        response = self.create_message(
            to_agent=AgentRole.FINDER,
            msg_type=MessageType.PROVIDE_INFO,
            payload={
                "type": "delivery_confirmation",
                "tracking_number": tracking_number,
                "confirmed_at": datetime.utcnow().isoformat(),
            },
            negotiation_id=state["negotiation_id"],
        )
        state["pending_messages"].append(response)

        state["phase"] = NegotiationPhase.COMPLETED
        state["completed_at"] = datetime.utcnow()

        return state

    def create_ownership_verification_request(self) -> Dict[str, Any]:
        """Create ownership verification request."""
        return {
            "type": "ownership_verification",
            "required": ["serial_number", "distinguishing_features"],
            "optional": ["purchase_date", "receipt_url"]
        }