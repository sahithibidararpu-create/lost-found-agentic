from datetime import datetime
from enum import Enum
from typing import Any, TypedDict

from pydantic import BaseModel, Field


class AgentRole(str, Enum):
    OWNER = "owner"
    FINDER = "finder"
    STAFF = "staff"
    LOGISTICS = "logistics"
    ORCHESTRATOR = "orchestrator"


class NegotiationPhase(str, Enum):
    INITIATED = "initiated"
    OWNERSHIP_VERIFICATION = "ownership_verification"
    CUSTODY_NEGOTIATION = "custody_negotiation"
    LOGISTICS_NEGOTIATION = "logistics_negotiation"
    AGREED = "agreed"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


class MessageType(str, Enum):
    PROPOSAL = "proposal"
    COUNTER_PROPOSAL = "counter_proposal"
    ACCEPT = "accept"
    REJECT = "reject"
    REQUEST_INFO = "request_info"
    PROVIDE_INFO = "provide_info"
    ESCALATE = "escalate"
    SYSTEM = "system"


class AgentMessage(BaseModel):
    id: str
    from_agent: AgentRole
    to_agent: AgentRole
    type: MessageType
    payload: dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    negotiation_id: str
    in_reply_to: str | None = None


class OwnershipProof(BaseModel):
    method: str  # "zk_proof", "description", "serial", "receipt", "biometric"
    proof_data: dict[str, Any]
    verified: bool = False
    verified_at: datetime | None = None


class CustodyTerms(BaseModel):
    transfer_type: str  # "direct", "via_staff", "via_locker", "via_courier"
    from_holder: str
    to_holder: str
    location: str
    timestamp: datetime
    liability_accepted_from: bool
    liability_accepted_to: bool
    insured: bool
    insurance_value: float | None = None
    customs_declared: bool = False
    dpa_signed: bool = False


class LogisticsOption(BaseModel):
    id: str
    provider: str
    service_type: str
    estimated_hours: int
    cost: float
    max_insurance: float | None = None
    supports_tracking: bool = True
    supports_international: bool = False
    requirements: dict[str, Any] = {}


class LogisticsTerms(BaseModel):
    option_id: str
    pickup_location: str
    delivery_location: str
    pickup_time: datetime
    estimated_delivery: datetime
    tracking_number: str | None = None
    insurance_value: float | None = None
    customs_documents: list[str] = []


class NegotiationState(TypedDict):
    # Core identifiers
    negotiation_id: str
    item_id: str
    owner_id: str
    finder_id: str
    staff_id: str | None

    # Current phase
    phase: NegotiationPhase

    # Item context
    item: dict[str, Any]
    item_value_usd: float
    item_in_secure_area: bool
    item_crosses_border: bool
    item_contains_pii: bool

    # Ownership verification
    ownership_proof: OwnershipProof | None
    verification_method: str | None
    verification_completed: bool

    # Custody negotiation
    custody_chain: list[dict[str, Any]]
    proposed_custody_terms: CustodyTerms | None
    custody_agreed: bool
    custody_agreed_at: datetime | None

    # Logistics negotiation
    available_logistics: list[LogisticsOption]
    selected_logistics: LogisticsOption | None
    logistics_terms: LogisticsTerms | None
    logistics_agreed: bool
    logistics_agreed_at: datetime | None

    # Owner consent
    owner_consent: dict[str, Any] | None

    # Messages
    messages: list[AgentMessage]
    pending_messages: list[AgentMessage]

    # Policy evaluation
    policy_decision: dict[str, Any] | None
    requires_escalation: bool
    escalation_reason: str | None

    # Completion
    completed_at: datetime | None
    failure_reason: str | None

    # Agent internal state
    agent_states: dict[str, dict[str, Any]]

    # Metadata
    created_at: datetime
    updated_at: datetime
    version: int


class AgentConfig(BaseModel):
    role: AgentRole
    capabilities: list[str]
    policy_constraints: dict[str, Any]
    llm_config: dict[str, Any] = {}