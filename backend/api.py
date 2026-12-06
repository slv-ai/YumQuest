"""
Run :   uvicorn api:app --port 8000
Docs :   open http://localhost:8000/docs   
"""

import logging
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, StringConstraints

import rag

log = logging.getLogger("yumquest.api")


# -------------------------
# Application startup
# -------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        rag.get_embedder()
        log.info("Embedding model loaded successfully")
    except Exception:
        log.exception("Could not preload embedding model")

    yield


app = FastAPI(
    title="YumQuest API",
    description="Hybrid recipe recommendation API",
    version="1.0.0",
    lifespan=lifespan
)


# -------------------------
# Request models
# -------------------------

class AskRequest(BaseModel):
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            min_length=1,
            max_length=rag.MAX_QUESTION_CHARS
        )
    ]


class FeedbackRequest(BaseModel):
    conversation_id: int
    value: Literal[1, -1]


# -------------------------
# Response models
# -------------------------

class Source(BaseModel):
    id: int
    title: str


class AskResponse(BaseModel):
    id: int
    answer: str
    sources: list[Source]
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost: float | None
    seconds: float



class HistoryItem(BaseModel):
    id: int
    question: str
    answer: str
    model: str | None
    cost: float | None
    feedback: int | None
    created_at: str



# -------------------------
# Error handling
# -------------------------

def run(fn, *args):

    try:
        return fn(*args)

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )

    except Exception:
        log.exception("Unexpected backend error")

        raise HTTPException(
            status_code=500,
            detail="Something went wrong. Check backend logs."
        )


# -------------------------
# Health endpoint
# -------------------------

@app.get("/api/health")
def health():

    def check_database():
        with rag.get_conn() as conn:
            conn.execute("SELECT 1")

    run(check_database)

    return {
        "status": "ok",
        "database": "connected"
    }


# -------------------------
# Ask endpoint
# -------------------------

@app.post(
    "/api/ask",
    response_model=AskResponse
)
def ask(req: AskRequest):

    result = run(
        rag.answer_question,
        req.question
    )

    sources = [
        Source(
            id=recipe[0],
            title=recipe[1]
        )
        for recipe in result["recipes"]
    ]

    return {
        "id": result["id"],
        "answer": result["answer"],
        "sources": sources,
        "model": result["model"],
        "prompt_tokens": result["prompt_tokens"],
        "completion_tokens": result["response_tokens"],
        "cost": (
            float(result["cost"])
            if result["cost"] is not None
            else None
        ),
        "seconds": result["seconds"]
    }


# -------------------------
# Feedback endpoint
# -------------------------

@app.post("/api/feedback")
def feedback(req: FeedbackRequest):

    success = run(
        rag.save_feedback,
        req.conversation_id,
        req.value
    )

    if not success:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found"
        )

    return {
        "ok": True,
        "conversation_id": req.conversation_id,
        "feedback": req.value
    }


# -------------------------
# History endpoint
# -------------------------


@app.get(
    "/api/history",
    response_model=list[HistoryItem]
)
def history(
    limit: int = Query(10, ge=1, le=50)
):

    rows = run(
        rag.recent_conversations,
        limit
    )

    return [
        {
            "id": cid,
            "question": question,
            "answer": answer,
            "model": model,
            "cost": float(cost) if cost is not None else None,
            "feedback": feedback,
            "created_at": created_at.isoformat()
        }
        for (
            cid,
            question,
            answer,
            model,
            cost,
            feedback,
            created_at
        ) in rows
    ]
