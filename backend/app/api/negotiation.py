from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List

from backend.app.core.database import get_db
from backend.app.models.lost_found import Negotiation, NegotiationStatus
from backend.app.agents.state import NegotiationState, NegotiationPhase
from backend.app.workflows.negotiation_orchestrator import create_negotiation_workflow
from backend.app.schemas.negotiation import NegotiationCreate, NegotiationResponse

router = APIRouter()

# The orchestrator workflow
orchestrator = create_negotiation_workflow()

@router.post("/", response_model=NegotiationResponse, status_code=status.HTTP_201_CREATED)
async def create_negotiation(
    data: NegotiationCreate,
    db: AsyncSession = Depends(get_db)
):
    """Initiate a new lost & found negotiation."""

    # 1. Create initial negotiation record in DB
    new_neg = Negotiation(
        item_id=data.item_id,
        owner_id=data.owner_id,
        finder_id=data.finder_id,
        status=NegotiationStatus.INITIATED
    )
    db.add(new_neg)
    await db.commit()
    await db.refresh(new_neg)

    # 2. Initialize orchestration state
    initial_state = NegotiationState(
        negotiation_id=new_neg.id,
        item_id=data.item_id,
        owner_id=data.owner_id,
        finder_id=data.finder_id,
        phase=NegotiationPhase.INITIATED,
        # ... fetch item/user context from DB ...
    )

    # 3. Trigger initial agent flow
    # In practice, this would be an async background task or initial graph step
    result_state = await orchestrator.ainvoke(initial_state)

    return new_neg

@router.get("/{negotiation_id}", response_model=NegotiationResponse)
async def get_negotiation(negotiation_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch current negotiation state."""
    neg = await db.get(Negotiation, negotiation_id)
    if not neg:
        raise HTTPException(status_code=404, detail="Negotiation not found")
    return neg

@router.post("/{negotiation_id}/message")
async def send_message(negotiation_id: str, message: dict, db: AsyncSession = Depends(get_db)):
    """Send a message to an agent in the negotiation."""
    # 1. Fetch current negotiation and state
    neg = await db.get(Negotiation, negotiation_id)
    # ... logic to reconstruct state from DB ...

    # 2. Feed message into the orchestrator graph
    # updated_state = await orchestrator.ainvoke(current_state, message)

    # 3. Save updated state to DB

    return {"status": "message_processed"}
