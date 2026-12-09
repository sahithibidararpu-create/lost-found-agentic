from datetime import datetime
from enum import Enum as PyEnum
from typing import List, Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


class ItemCategory(str, PyEnum):
    ELECTRONICS = "electronics"
    BAGS = "bags"
    CLOTHING = "clothing"
    DOCUMENTS = "documents"
    JEWELRY = "jewelry"
    MEDICAL = "medical"
    SPORTS = "sports"
    TOYS = "toys"
    OTHER = "other"


class ItemStatus(str, PyEnum):
    REPORTED_LOST = "reported_lost"
    REPORTED_FOUND = "reported_found"
    POTENTIAL_MATCH = "potential_match"
    VERIFICATION_PENDING = "verification_pending"
    VERIFIED = "verified"
    CUSTODY_TRANSFER = "custody_transfer"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    DISPUTED = "disputed"
    ARCHIVED = "archived"
    DISPOSED = "disposed"


class CustodyHolderType(str, PyEnum):
    FINDER = "finder"
    AIRLINE_STAFF = "airline_staff"
    AIRPORT_LOST_FOUND = "airport_lost_found"
    TSA = "tsa"
    CBP = "cbp"
    COURIER = "courier"
    SMART_LOCKER = "smart_locker"
    OWNER = "owner"


class NegotiationStatus(str, PyEnum):
    INITIATED = "initiated"
    OWNERSHIP_VERIFICATION = "ownership_verification"
    CUSTODY_NEGOTIATION = "custody_negotiation"
    LOGISTICS_NEGOTIATION = "logistics_negotiation"
    AGREED = "agreed"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    ESCALATED = "escalated"


class VerificationMethod(str, PyEnum):
    ZK_PROOF = "zk_proof"
    DESCRIPTION_MATCH = "description_match"
    SERIAL_NUMBER = "serial_number"
    PURCHASE_RECEIPT = "purchase_receipt"
    BIOMETRIC = "biometric"
    WITNESS = "witness"


class Item(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "items"

    # Basic info
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[ItemCategory] = mapped_column(Enum(ItemCategory), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    color: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    distinguishing_features: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Images
    image_urls: Mapped[List[str]] = mapped_column(ARRAY(String), default=[])
    image_embeddings: Mapped[List[List[float]]] = mapped_column(ARRAY(Vector(384)), default=[])

    # Status & Location
    status: Mapped[ItemStatus] = mapped_column(Enum(ItemStatus), default=ItemStatus.REPORTED_LOST, index=True)
    location_found: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    location_found_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    terminal: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    gate: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Timestamps
    date_lost: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    date_found: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    owner_id: Mapped[Optional[str]] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    finder_id: Mapped[Optional[str]] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)

    owner: Mapped[Optional["User"]] = relationship("User", foreign_keys=[owner_id], back_populates="owned_items")
    finder: Mapped[Optional["User"]] = relationship("User", foreign_keys=[finder_id], back_populates="found_items")

    custody_chain: Mapped[List["CustodyRecord"]] = relationship("CustodyRecord", back_populates="item", order_by="CustodyRecord.timestamp")
    negotiations: Mapped[List["Negotiation"]] = relationship("Negotiation", back_populates="item")
    matches: Mapped[List["ItemMatch"]] = relationship("ItemMatch", back_populates="item", foreign_keys="ItemMatch.item_id")

    __table_args__ = (
        Index("ix_items_status_category", "status", "category"),
        Index("ix_items_location_date", "terminal", "gate", "date_found"),
    )


class User(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    role: Mapped[str] = mapped_column(String(50), default="traveler")  # traveler, staff, admin
    organization: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # airline, airport, TSA, etc.
    did: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # DID for VC
    public_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # For ZK proofs
    reputation_score: Mapped[int] = mapped_column(Integer, default=0)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    owned_items: Mapped[List[Item]] = relationship("Item", foreign_keys="Item.owner_id", back_populates="owner")
    found_items: Mapped[List[Item]] = relationship("Item", foreign_keys="Item.finder_id", back_populates="finder")
    custody_records: Mapped[List["CustodyRecord"]] = relationship("CustodyRecord", back_populates="holder")
    negotiations_as_owner: Mapped[List["Negotiation"]] = relationship("Negotiation", foreign_keys="Negotiation.owner_id", back_populates="owner")
    negotiations_as_finder: Mapped[List["Negotiation"]] = relationship("Negotiation", foreign_keys="Negotiation.finder_id", back_populates="finder")


class CustodyRecord(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "custody_records"

    item_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("items.id"), nullable=False, index=True)
    holder_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=False, index=True)
    holder_type: Mapped[CustodyHolderType] = mapped_column(Enum(CustodyHolderType), nullable=False)

    # Cryptographic proof
    credential_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # VC ID
    credential_proof: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # ZK proof / signature
    previous_record_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # Chain link

    # Location & Context
    location: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    terminal: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    gate: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Verification
    verified_by: Mapped[Optional[str]] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    item: Mapped[Item] = relationship("Item", back_populates="custody_chain")
    holder: Mapped[User] = relationship("User", foreign_keys=[holder_id], back_populates="custody_records")
    verifier: Mapped[Optional[User]] = relationship("User", foreign_keys=[verified_by])

    __table_args__ = (
        Index("ix_custody_item_holder", "item_id", "holder_id"),
    )


class ItemMatch(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "item_matches"

    item_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("items.id"), nullable=False, index=True)
    matched_item_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("items.id"), nullable=False, index=True)

    # Match scores
    visual_similarity: Mapped[float] = mapped_column(Float, nullable=False)
    textual_similarity: Mapped[float] = mapped_column(Float, nullable=False)
    location_proximity: Mapped[float] = mapped_column(Float, nullable=False)
    temporal_proximity: Mapped[float] = mapped_column(Float, nullable=False)
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)

    # Status
    status: Mapped[str] = mapped_column(String(50), default="pending")  # pending, verified, rejected
    verified_by: Mapped[Optional[str]] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    item: Mapped[Item] = relationship("Item", foreign_keys=[item_id], back_populates="matches")
    matched_item: Mapped[Item] = relationship("Item", foreign_keys=[matched_item_id])

    __table_args__ = (
        Index("ix_match_score", "overall_score"),
    )


class Negotiation(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "negotiations"

    item_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("items.id"), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)
    finder_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=False)

    status: Mapped[NegotiationStatus] = mapped_column(Enum(NegotiationStatus), default=NegotiationStatus.INITIATED, index=True)

    # Ownership Verification
    verification_method: Mapped[Optional[VerificationMethod]] = mapped_column(Enum(VerificationMethod), nullable=True)
    verification_proof: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # ZK proof, etc.
    verification_completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Custody Agreement
    custody_terms: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # JSON terms
    custody_agreed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Logistics
    logistics_option_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    logistics_terms: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    logistics_agreed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Completion
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Agent state (for resumability)
    agent_state: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    item: Mapped[Item] = relationship("Item", back_populates="negotiations")
    owner: Mapped[User] = relationship("User", foreign_keys=[owner_id], back_populates="negotiations_as_owner")
    finder: Mapped[User] = relationship("User", foreign_keys=[finder_id], back_populates="negotiations_as_finder")

    __table_args__ = (
        Index("ix_negotiation_status_parties", "status", "owner_id", "finder_id"),
    )


class VerificationCredential(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "verification_credentials"

    user_id: Mapped[str] = mapped_column(PG_UUID(as_uuid=False), ForeignKey("users.id"), nullable=False, index=True)
    credential_type: Mapped[str] = mapped_column(String(100), nullable=False)  # "ownership", "identity", "employment"
    credential_data: Mapped[dict] = mapped_column(JSON, nullable=False)  # VC payload
    credential_proof: Mapped[str] = mapped_column(Text, nullable=False)  # VC proof/signature
    issuer_did: Mapped[str] = mapped_column(String(255), nullable=False)
    subject_did: Mapped[str] = mapped_column(String(255), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped[User] = relationship("User")


class LogisticsOption(Base, UUIDMixin, TimestampMixin):
    __tablename__ = "logistics_options"

    provider: Mapped[str] = mapped_column(String(100), nullable=False)  # "courier", "locker", "flight_tag", "mail"
    provider_name: Mapped[str] = mapped_column(String(255), nullable=False)
    service_type: Mapped[str] = mapped_column(String(100), nullable=False)

    # Capabilities
    max_weight_kg: Mapped[float] = mapped_column(Float, nullable=True)
    max_dimensions_cm: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # {l,w,h}
    supports_international: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_secure: Mapped[bool] = mapped_column(Boolean, default=False)
    supports_tracking: Mapped[bool] = mapped_column(Boolean, default=True)
    supports_insurance: Mapped[bool] = mapped_column(Boolean, default=False)
    max_insurance_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Coverage
    origin_airports: Mapped[List[str]] = mapped_column(ARRAY(String), default=[])
    destination_countries: Mapped[List[str]] = mapped_column(ARRAY(String), default=[])

    # Pricing
    base_price: Mapped[float] = mapped_column(Float, nullable=False)
    price_per_kg: Mapped[float] = mapped_column(Float, default=0)
    price_per_km: Mapped[float] = mapped_column(Float, default=0)

    # SLA
    estimated_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    cutoff_time_hours: Mapped[int] = mapped_column(Integer, default=24)

    # Status
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    api_endpoint: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    api_credentials: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)