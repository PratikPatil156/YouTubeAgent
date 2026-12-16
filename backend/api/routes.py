import logging
import uuid
from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from core.config import MAX_ACTIVE_SESSIONS, resolve_api_key
from schemas.requests import ChatRequest, ProcessVideoRequest, QuizRequest, TestGroqRequest
from services.analyzer import analyze_video_content, generate_video_quiz
from services.llm import get_groq_llm
from services.rag import answer_video_query, build_vector_store
from services.transcript import (
    TranscriptFetchError,
    extract_video_id,
    fetch_youtube_transcript,
    parse_manual_transcript,
)

logger = logging.getLogger("youtube-agent")
router = APIRouter()

# In-memory bounded session and video stores (prevents memory leaks)
active_sessions: Dict[str, Dict[str, Any]] = {}
video_cache: Dict[str, Dict[str, Any]] = {}


@router.get("/")
def root():
    """Redirects to the official React UI at http://localhost:5173."""
    return RedirectResponse(url="http://localhost:5173")


@router.get("/api/health")
def health_check():
    return {"status": "ok", "message": "YouTube AI Agent is operational"}


@router.post("/api/test-groq")
def test_groq_connection(req: TestGroqRequest):
    """Diagnostic endpoint to verify connectivity to api.groq.com."""
    key = resolve_api_key(req.groq_api_key)
    if not key:
        return {"success": False, "message": "Groq API Key is missing. Please provide it."}

    try:
        from groq import Groq

        client = Groq(api_key=key, timeout=15.0, max_retries=2)
        resp = client.chat.completions.create(
            messages=[{"role": "user", "content": "Ping test: respond with 'OK'"}],
            model=req.model_name or "llama-3.1-8b-instant",
        )
        return {
            "success": True,
            "message": f"Connection verified! Model replied: {resp.choices[0].message.content.strip()}",
        }
    except Exception as e:
        err_str = str(e)
        logger.error(f"Groq connection test failed: {err_str}")
        return {"success": False, "message": f"Connection failed: {err_str}"}


@router.post("/api/process-video")
def process_video(req: ProcessVideoRequest):
    """Processes a YouTube video: transcript fetch -> FAISS index -> Overview + Quiz."""
    api_key = resolve_api_key(req.groq_api_key)
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Groq API Key is required. Please set it in Settings or your .env file.",
        )

    if not api_key.startswith("gsk_"):
        logger.warning(f"Groq API key does not start with 'gsk_': {api_key[:6]}...")

    video_id = extract_video_id(req.url_or_id)
    if not video_id:
        raise HTTPException(
            status_code=400,
            detail="Invalid YouTube URL or Video ID. Please provide a valid link.",
        )

    full_transcript = ""
    snippets = []
    detected_lang = "unknown"
    vector_store = None

    if req.manual_transcript and req.manual_transcript.strip():
        full_transcript, snippets = parse_manual_transcript(req.manual_transcript)
        detected_lang = "manual"
    elif video_id in video_cache:
        cached = video_cache[video_id]
        full_transcript = cached["transcript_text"]
        snippets = cached["snippets"]
        detected_lang = cached["detected_lang"]
        vector_store = cached["vector_store"]
    else:
        try:
            full_transcript, snippets, detected_lang = fetch_youtube_transcript(video_id)
        except TranscriptFetchError as e:
            logger.warning(f"Transcript fetch blocked/unavailable for {video_id}: {e}")
            raise HTTPException(status_code=422, detail=str(e))
        except Exception as e:
            logger.error(f"Error fetching transcript: {e}")
            raise HTTPException(
                status_code=422,
                detail="Could not retrieve captions for this video. Please paste the transcript manually below.",
            )

    if not full_transcript.strip():
        raise HTTPException(status_code=422, detail="The video transcript was empty or could not be decoded.")

    if vector_store is None:
        try:
            vector_store = build_vector_store(snippets)
            if not (req.manual_transcript and req.manual_transcript.strip()):
                if len(video_cache) >= MAX_ACTIVE_SESSIONS:
                    video_cache.pop(next(iter(video_cache)), None)
                video_cache[video_id] = {
                    "transcript_text": full_transcript,
                    "snippets": snippets,
                    "detected_lang": detected_lang,
                    "vector_store": vector_store,
                }
        except Exception as e:
            logger.error(f"Error building vector store: {e}")
            raise HTTPException(status_code=500, detail=f"Error embedding transcript with Hugging Face: {str(e)}")

    try:
        llm = get_groq_llm(api_key=api_key, model_name=req.model_name)
        target_lang = req.language or "en"
        overview = analyze_video_content(llm, full_transcript, language=target_lang)
        quiz = generate_video_quiz(llm, full_transcript, num_questions=5, language=target_lang)
    except Exception as e:
        logger.error(f"Error with Groq LLM: {e}")
        raise HTTPException(status_code=500, detail=f"Error running Groq LLM inference: {str(e)}")

    if len(active_sessions) >= MAX_ACTIVE_SESSIONS:
        active_sessions.pop(next(iter(active_sessions)), None)

    session_id = str(uuid.uuid4())
    active_sessions[session_id] = {
        "video_id": video_id,
        "vector_store": vector_store,
        "transcript_text": full_transcript,
        "snippets": snippets,
        "overview": overview,
        "quiz": quiz,
        "detected_lang": detected_lang,
    }

    return {
        "session_id": session_id,
        "video_id": video_id,
        "language": detected_lang,
        "overview": overview,
        "quiz": quiz,
        "snippets_count": len(snippets),
        "transcript_preview": full_transcript[:1200] + ("..." if len(full_transcript) > 1200 else ""),
        "snippets": snippets[:150],
    }


@router.post("/api/chat")
def chat(req: ChatRequest):
    """RAG Chat endpoint: answers questions strictly grounded in the video transcript."""
    if not req.query or not req.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    session = active_sessions.get(req.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found. Please process a video first.")

    api_key = resolve_api_key(req.groq_api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="Groq API Key is required.")

    try:
        llm = get_groq_llm(api_key=api_key, model_name=req.model_name, temperature=0.0)
        return answer_video_query(
            llm=llm,
            vector_store=session["vector_store"],
            query=req.query,
            chat_history=req.chat_history,
            language=req.language or "en",
        )
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Error processing question: {str(e)}")


@router.post("/api/generate-quiz")
def generate_quiz(req: QuizRequest):
    """Regenerates fresh MCQ quiz questions for the active video."""
    session = active_sessions.get(req.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    api_key = resolve_api_key(req.groq_api_key)
    if not api_key:
        raise HTTPException(status_code=400, detail="Groq API Key is required.")

    try:
        llm = get_groq_llm(api_key=api_key, model_name=req.model_name)
        quiz = generate_video_quiz(
            llm=llm,
            transcript_text=session["transcript_text"],
            num_questions=req.num_questions or 5,
            language=req.language or "en",
        )
        return {"quiz": quiz}
    except Exception as e:
        logger.error(f"Quiz error: {e}")
        raise HTTPException(status_code=500, detail=f"Error generating quiz: {str(e)}")


@router.get("/api/session/{session_id}/transcript")
def get_full_transcript(session_id: str):
    """Returns the complete list of transcript snippets with timestamps."""
    session = active_sessions.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    return {
        "video_id": session["video_id"],
        "snippets": session["snippets"],
        "full_text": session["transcript_text"],
    }
