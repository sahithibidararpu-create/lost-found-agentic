from typing import TypedDict, List, Optional, Dict, Any, Literal
from datetime import datetime
from pydantic import BaseModel, Field
from enum import Enum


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
    payload: Dict[str, Any]
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    negotiation_id: str
    in_reply_to: Optional[str] = None


class OwnershipProof(BaseModel):
    method: str  # "zk_proof", "description", "serial", "receipt", "biometric"
    proof_data: Dict[str, Any]
    verified: bool = False
    verified_at: Optional[datetime] = None


class CustodyTerms(BaseModel):
    transfer_type: str  # "direct", "via_staff", "via_locker", "via_courier"
    from_holder: str
    to_holder: str
    location: str
    timestamp: datetime
    liability_accepted_from: bool
    liability_accepted_to: bool
    insured: bool
    insurance_value: Optional[float] = None
    customs_declared: bool = False
    dpa_signed: bool = False


class LogisticsOption(BaseModel):
    id: str
    provider: str
    service_type: str
    estimated_hours: int
    cost: float
    max_insurance: Optional[float] = None
    supports_tracking: bool = True
    supports_international: bool = False
    requirements: Dict[str, Any] = {}


class LogisticsTerms(BaseModel):
    option_id: str
    pickup_location: str
    delivery_location: str
    pickup_time: datetime
    estimated_delivery: datetime
    tracking_number: Optional[str] = None
    insurance_value: Optional[float] = None
    customs_documents: List[str] = []


class NegotiationState(TypedDict):
    # Core identifiers
    negotiation_id: str
    item_id: str
    owner_id: str
    finder_id: str
    staff_id: Optional[str]

    # Current phase
    phase: NegotiationPhase

    # Item context
    item: Dict[str, Any]
    item_value_usd: float
    item_in_secure_area: bool
    item_crosses_border: bool
    item_contains_pii: bool

    # Ownership verification
    ownership_proof: Optional[OwnershipProof]
    verification_method: Optional[str]
    verification_completed: bool

    # Custody negotiation
    custody_chain: List[Dict[str, Any]]
    proposed_custody_terms: Optional[CustodyTerms]
    custody_agreed: bool
    custody_agreed_at: Optional[datetime]

    # Logistics negotiation
    available_logistics: List[LogisticsOption]
    selected_logistics: Optional[LogisticsOption]
    logistics_terms: Optional[LogisticsTerms]
    logistics_agreed: bool
    logistics_agreed_at: Optional[datetime]

    # Owner consent
    owner_consent: Optional[Dict[str, Any]]

    # Messages
    messages: List[AgentMessage]
    pending_messages: List[AgentMessage]

    # Policy evaluation
    policy_decision: Optional[Dict[str, Any]]
    requires_escalation: bool
    escalation_reason: Optional[str]

    # Completion
    completed_at: Optional[datetime]
    failure_reason: Optional[str]

    # Agent internal state
    agent_states: Dict[str, Dict[str, Any]]

    # Metadata
    created_at: datetime
    updated_at: datetime
    version: int


class AgentConfig(BaseModel):
    role: AgentRole
    capabilities: List[str]
    policy_constraints: Dict[str, Any]
    llm_config: Dict[str, Any] = {}