from __future__ import annotations

import os
import tempfile
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from ticket_processor.api.dependencies import get_batch_processor, get_classifier
from ticket_processor.batch import BatchProcessor
from ticket_processor.classifier import TicketClassifier
from google.genai.errors import ClientError as GoogleClientError

from ticket_processor.llm_client import LLMParseError
from ticket_processor.schemas import (
    BatchInput,
    BatchOptions,
    BatchResult,
    ErrorResponse,
    ProcessTicketRequest,
    ProcessTicketResponse,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])


@router.post(
    "/",
    response_model=ProcessTicketResponse,
    status_code=201,
    responses={502: {"model": ErrorResponse}},
)
async def process_single_ticket(
    request: ProcessTicketRequest,
    classifier: Annotated[TicketClassifier, Depends(get_classifier)],
) -> ProcessTicketResponse:
    try:
        result = classifier.process(request.ticket, skip_dedup=request.skip_dedup)
        return ProcessTicketResponse(data=result)
    except LLMParseError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"LLM failed to return valid JSON after retries: {exc}",
        )
    except GoogleClientError as exc:
        status = exc.status_code if hasattr(exc, "status_code") else 502
        if status == 429:
            raise HTTPException(status_code=429, detail="LLM quota exceeded. Please check your API key limits.")
        raise HTTPException(status_code=503, detail=f"LLM API error: {exc}")


@router.post(
    "/batch",
    response_model=BatchResult,
    responses={502: {"model": ErrorResponse}},
)
async def process_batch(
    request: BatchInput,
    processor: Annotated[BatchProcessor, Depends(get_batch_processor)],
) -> BatchResult:
    return processor.process_batch(request.tickets, request.options)


@router.post(
    "/batch/file",
    response_model=BatchResult,
    responses={400: {"model": ErrorResponse}},
)
async def process_batch_file(
    file: Annotated[UploadFile, File(...)],
    skip_dedup: Annotated[bool, Query()] = False,
    processor: Annotated[BatchProcessor, Depends(get_batch_processor)] = ...,
) -> BatchResult:
    suffix = os.path.splitext(file.filename or "upload")[1] or ".json"
    options = BatchOptions(skip_dedup=skip_dedup)

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        return processor.process_file(tmp_path, options)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        os.unlink(tmp_path)
