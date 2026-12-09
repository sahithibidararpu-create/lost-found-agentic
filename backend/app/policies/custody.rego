package lostfound.custody

# =============================================================================
# CUSTODY TRANSFER POLICY ENGINE
# Encodes TSA 49 CFR 1540, CBP 19 CFR 148, Montreal Convention, GDPR
# =============================================================================

# -----------------------------------------------------------------------------
# INPUT SCHEMA (provided by negotiation engine)
# -----------------------------------------------------------------------------
# input = {
#     "item": { "id", "category", "value_usd", "in_secure_area", "crosses_border", "contains_pii" },
#     "from": { "did", "role", "organization", "authorization_level" },
#     "to": { "did", "role", "organization", "authorization_level" },
#     "custody_chain": [ { "holder_did", "holder_role", "timestamp", "signature", "location" } ],
#     "proposed_transfer": { "timestamp", "location", "terms", "liability_acceptance" },
#     "owner_consent": { "given", "timestamp", "scope" },
#     "regulation_context": { "jurisdiction", "applicable_regulations" }
# }

# -----------------------------------------------------------------------------
# MAIN DECISION: Is custody transfer allowed?
# -----------------------------------------------------------------------------

allow_transfer {
    # Basic validity checks
    valid_chain
    authorized_parties
    regulatory_compliance
    liability_terms_acceptable
    owner_consent_valid
    no_conflicting_holds
}

# -----------------------------------------------------------------------------
# CHAIN OF CUSTODY VALIDATION
# -----------------------------------------------------------------------------

valid_chain {
    # Chain must not be empty for transfers after initial finding
    count(input.custody_chain) > 0

    # Last holder in chain must match 'from' party
    input.custody_chain[-1].holder_did == input.from.did

    # Each link must have valid cryptographic signature
    all_valid_signatures

    # No gaps in custody (max 4 hours between transfers for secure items)
    no_custody_gaps
}

all_valid_signatures {
    every link in input.custody_chain satisfies link_valid(link)
}

link_valid(link) {
    # In production: verify cryptographic signature
    # For now: check required fields present
    link.holder_did
    link.holder_role
    link.timestamp
    link.signature
    link.location
}

no_custody_gaps {
    # For high-value or secure items, max 4 hour gap
    not input.item.in_secure_area
    or not input.item.value_usd > 1000
    or max_gap_hours <= 4
}

max_gap_hours = max_gap {
    gaps := [gap | gap := time_diff_hours(input.custody_chain[i].timestamp, input.custody_chain[i+1].timestamp); i := range(0, count(input.custody_chain)-1)]
    max_gap := max(gaps)
}

time_diff_hours(t1, t2) = hours {
    # Simplified: in production use proper timestamp parsing
    hours := (t2 - t1) / 3600
}

# -----------------------------------------------------------------------------
# PARTY AUTHORIZATION
# -----------------------------------------------------------------------------

authorized_parties {
    # From party must be current legitimate holder
    legitimate_holder(input.from)

    # To party must be authorized for this item type/location
    authorized_receiver(input.to, input.item)

    # Both parties must have valid DIDs
    valid_did(input.from.did)
    valid_did(input.to.did)
}

legitimate_holder(party) {
    # Finder can transfer to staff
    party.role == "finder"

    # Staff can transfer to next authorized party
    party.role in {"airline_staff", "airport_lost_found", "tsa", "cbp"}

    # Couriers can receive from authorized staff
    party.role == "courier"
}

authorized_receiver(to_party, item) {
    # TSA required for secure area items
    not item.in_secure_area
    or to_party.role == "tsa"
    or to_party.organization == "TSA"

    # CBP required for cross-border items
    not item.crosses_border
    or to_party.role == "cbp"
    or to_party.organization == "CBP"

    # High-value items need authorized handler
    not item.value_usd > 5000
    or to_party.authorization_level >= "high_value"

    # PII-containing items need GDPR-compliant handler
    not item.contains_pii
    or to_party.organization in {"airport_lost_found", "airline", "cbp"}
}

valid_did(did) {
    startswith(did, "did:")
}

# -----------------------------------------------------------------------------
# REGULATORY COMPLIANCE
# -----------------------------------------------------------------------------

regulatory_compliance {
    # TSA 49 CFR 1540 - Secure area items
    tsa_compliance

    # CBP 19 CFR 148 - International items
    cbp_compliance

    # Montreal Convention Article 17 - Carrier liability
    montreal_compliance

    # GDPR Article 25 - Data protection by design
    gdpr_compliance
}

tsa_compliance {
    # Items in secure area must go through TSA
    not input.item.in_secure_area
    or (
        input.to.role == "tsa"
        and input.proposed_transfer.location in {"security_checkpoint", "sterile_area", "baggage_system"}
    )
}

cbp_compliance {
    # Cross-border items need customs documentation
    not input.item.crosses_border
    or (
        input.to.role == "cbp"
        and input.proposed_transfer.terms.customs_declared == true
    )
}

montreal_compliance {
    # Carrier liability limits apply
    # In production: check airline-specific limits
    true  # Placeholder - would check carrier liability acceptance
}

gdpr_compliance {
    # PII items need data processing agreement
    not input.item.contains_pii
    or (
        input.proposed_transfer.terms.dpa_signed == true
        and input.to.organization in {"airport_lost_found", "airline", "cbp"}
    )
}

# -----------------------------------------------------------------------------
# LIABILITY TERMS
# -----------------------------------------------------------------------------

liability_terms_acceptable {
    # Both parties must accept liability terms
    input.proposed_transfer.terms.from_liability_accepted == true
    input.proposed_transfer.terms.to_liability_accepted == true

    # Insurance required for high-value items
    not input.item.value_usd > 1000
    or input.proposed_transfer.terms.insured == true

    # Liability caps per Montreal Convention
    input.proposed_transfer.terms.liability_cap_sdr <= 1288  # ~$1700 USD
}

# -----------------------------------------------------------------------------
# OWNER CONSENT
# -----------------------------------------------------------------------------

owner_consent_valid {
    # Owner must consent for transfers after verification
    input.owner_consent.given == true

    # Consent must be recent (within 24 hours)
    time_since_consent <= 24

    # Consent scope must cover this transfer
    consent_covers_transfer
}

time_since_consent = hours {
    hours := (input.proposed_transfer.timestamp - input.owner_consent.timestamp) / 3600
}

consent_covers_transfer {
    input.owner_consent.scope == "full"
    or (
        input.owner_consent.scope == "custody_transfer"
        and input.proposed_transfer.terms.transfer_type in input.owner_consent.allowed_transfers
    )
}

# -----------------------------------------------------------------------------
# CONFLICTING HOLDS
# -----------------------------------------------------------------------------

no_conflicting_holds {
    # No police hold
    not has_police_hold

    # No customs hold
    not has_customs_hold

    # No carrier lien
    not has_carrier_lien
}

has_police_hold {
    some hold in input.item.holds
    hold.type == "police"
    hold.active == true
}

has_customs_hold {
    some hold in input.item.holds
    hold.type == "customs"
    hold.active == true
}

has_carrier_lien {
    some hold in input.item.holds
    hold.type == "carrier_lien"
    hold.active == true
}

# -----------------------------------------------------------------------------
# ESCALATION TRIGGERS
# -----------------------------------------------------------------------------

escalate_to_human {
    # High-value dispute
    input.item.value_usd > 10000
    input.proposed_transfer.terms.disputed == true

    # Regulatory conflict
    regulatory_conflict

    # Fraud detected
    fraud_indicators

    # Cross-jurisdictional complexity
    cross_jurisdictional_complexity
}

regulatory_conflict {
    # TSA and CBP requirements conflict
    input.item.in_secure_area
    input.item.crosses_border
    input.to.role != "tsa"
    input.to.role != "cbp"
}

fraud_indicators {
    # Multiple claims for same item
    count(input.item.claims) > 1

    # Finder has low reputation
    input.from.reputation_score < 10

    # Inconsistent location data
    location_inconsistency
}

location_inconsistency {
    some record in input.custody_chain
    record.location != input.proposed_transfer.location
    # Would check geospatial distance in production
}

cross_jurisdictional_complexity {
    input.item.crosses_border
    input.item.in_secure_area
    count(input.regulation_context.applicable_regulations) > 3
}

# -----------------------------------------------------------------------------
# HELPER FUNCTIONS
# -----------------------------------------------------------------------------

# Default deny
default allow_transfer = false
default escalate_to_human = false