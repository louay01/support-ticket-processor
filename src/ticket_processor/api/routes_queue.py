from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ticket_processor.api.dependencies import get_review_queue
from ticket_processor.review_queue import ReviewQueue
from ticket_processor.schemas import ReviewQueueResponse

router = APIRouter(prefix="/review-queue", tags=["review-queue"])


@router.get("/", response_model=ReviewQueueResponse)
async def list_review_queue(
    queue: Annotated[ReviewQueue, Depends(get_review_queue)],
) -> ReviewQueueResponse:
    items = queue.list_items()
    return ReviewQueueResponse(total=len(items), items=items)


@router.get("/count")
async def get_queue_count(
    queue: Annotated[ReviewQueue, Depends(get_review_queue)],
) -> dict:
    return {"count": queue.count()}


@router.delete("/{ticket_id}", status_code=204)
async def remove_from_review_queue(
    ticket_id: str,
    queue: Annotated[ReviewQueue, Depends(get_review_queue)],
) -> None:
    found = queue.remove(ticket_id)
    if not found:
        raise HTTPException(
            status_code=404,
            detail=f"Ticket '{ticket_id}' not found in review queue.",
        )
