"""Chat streaming endpoint stub."""

import asyncio

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import get_user
from app.core.security import AuthUser


router = APIRouter()


class ChatRequest(BaseModel):
    message: str


@router.post("/stream")
async def stream_chat(
    request: ChatRequest,
    current_user: AuthUser = Depends(get_user),
) -> StreamingResponse:
    del current_user

    async def generate():
        response = (
            "Chat streaming is ready. "
            "The retrieval and language-model pipeline is the next implementation step. "
            f"Received: {request.message}"
        )
        for word in response.split():
            yield f"data: {word}\n\n"
            await asyncio.sleep(0.02)
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
