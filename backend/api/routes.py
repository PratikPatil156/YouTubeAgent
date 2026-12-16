from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import logging
from typing import Any, Dict, Tuple
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse, StreamingResponse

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

# In-memory bounded session, video, and analysis caches (prevents memory leaks)
active_sessions: Dict[str, Dict[str, Any]] = {}
video_cache: Dict[str, Dict[str, Any]] = {}
analysis_cache: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
MAX_ANALYSIS_CACHE = 20

_EXECUTOR = ThreadPoolExecutor(max_workers=4)


def _store_session(session_id: str, payload: Dict[str, Any]) -> None:
    if len(active_sessions) >= MAX_ACTIVE_SESSIONS:
        active_sessions.pop(next(iter(active_sessions)), None)
    active_sessions[session_id] = payload


def _store_analysis_cache(key: Tuple[str, str, str], overview: str, quiz: Any) -> None:
    if len(analysis_cache) >= MAX_ANALYSIS_CACHE:
        analysis_cache.pop(next(iter(analysis_cache)), None)
    analysis_cache[key] = {"overview": overview, "quiz": quiz}


def _resolve_transcript_source(req: ProcessVideoRequest, video_id: str) -> Dict[str, Any]:
    """Resolves transcript, snippets, language, and optional cached vector store."""
    is_manual = bool(req.manual_transcript and req.manual_transcript.strip())
    if is_manual:
        full_transcript, snippets = parse_manual_transcript(req.manual_transcript or "")
        detected_lang = "manual"
        vector_store = None
    elif video_id in video_cache:
        cached = video_cache[video_id]
        full_transcript = cached["transcript_text"]
        snippets = cached["snippets"]
        detected_lang = cached["detected_lang"]
        vector_store = cached.get("vector_store")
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
        vector_store = None

    if not full_transcript.strip():
        raise HTTPException(status_code=422, detail="The video transcript was empty or could not be decoded.")

    return {
        "full_transcript": full_transcript,
        "snippets": snippets,
        "detected_lang": detected_lang,
        "vector_store": vector_store,
        "is_manual": is_manual,
    }


def _build_and_cache_vector_store(
    video_id: str,
    snippets: list,
    full_transcript: str,
    detected_lang: str,
    is_manual: bool,
):
    vs = build_vector_store(snippets)
    if not is_manual:
        if len(video_cache) >= MAX_ACTIVE_SESSIONS:
            video_cache.pop(next(iter(video_cache)), None)
        video_cache[video_id] = {
            "transcript_text": full_transcript,
            "snippets": snippets,
            "detected_lang": detected_lang,
            "vector_store": vs,
        }
    return vs


def _get_session_vector_store(session: Dict[str, Any]):
    """Returns ready FAISS vector store, awaiting background indexing if still running."""
    vs = session.get("vector_store")
    if vs is not None:
        return vs
    future = session.get("vector_future")
    if future is not None:
        vs = future.result(timeout=60)
        session["vector_store"] = vs
        session["vector_future"] = None
        return vs
    raise RuntimeError("Vector store is unavailable for this session.")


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
    """Processes a YouTube video with parallel FAISS indexing, Overview, and Quiz."""
    api_key = resolve_api_key(req.groq_api_key)
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Groq API Key is required. Please set it in Settings or your .env file.",
        )

    video_id = extract_video_id(req.url_or_id)
    if not video_id:
        raise HTTPException(
            status_code=400,
            detail="Invalid YouTube URL or Video ID. Please provide a valid link.",
        )

    src = _resolve_transcript_source(req, video_id)
    full_transcript = src["full_transcript"]
    snippets = src["snippets"]
    detected_lang = src["detected_lang"]
    vector_store = src["vector_store"]
    is_manual = src["is_manual"]

    target_lang = req.language or "en"
    cache_key = (video_id, target_lang, req.model_name or "default")
    cached_analysis = None if is_manual else analysis_cache.get(cache_key)

    try:
        llm = get_groq_llm(api_key=api_key, model_name=req.model_name)

        vector_future = (
            None
            if vector_store is not None
            else _EXECUTOR.submit(
                _build_and_cache_vector_store,
                video_id,
                snippets,
                full_transcript,
                detected_lang,
                is_manual,
            )
        )

        if cached_analysis:
            overview = cached_analysis["overview"]
            quiz = cached_analysis["quiz"]
        else:
            overview_future = _EXECUTOR.submit(analyze_video_content, llm, full_transcript, target_lang)
            quiz_future = _EXECUTOR.submit(generate_video_quiz, llm, full_transcript, 5, target_lang)
            overview = overview_future.result()
            quiz = quiz_future.result()
            if not is_manual:
                _store_analysis_cache(cache_key, overview, quiz)

        if vector_future is not None:
            vector_store = vector_future.result()
    except Exception as e:
        logger.error(f"Error processing video {video_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error running video analysis: {str(e)}")

    session_id = str(uuid.uuid4())
    _store_session(
        session_id,
        {
            "video_id": video_id,
            "vector_store": vector_store,
            "vector_future": None,
            "transcript_text": full_transcript,
            "snippets": snippets,
            "overview": overview,
            "quiz": quiz,
            "detected_lang": detected_lang,
        },
    )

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


@router.post("/api/process-video-stream")
def process_video_stream(req: ProcessVideoRequest):
    """
    Streams NDJSON progressive updates as each stage completes in parallel:
      1) session (immediately after transcript fetch)
      2) overview / quiz / rag_ready (whichever finishes first)
      3) done (or error)
    """
    def _event(payload: Dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False) + "\n"

    def _stream():
        api_key = resolve_api_key(req.groq_api_key)
        if not api_key:
            yield _event({
                "type": "error",
                "status": 400,
                "detail": "Groq API Key is required. Please set it in Settings or your .env file.",
            })
            return

        video_id = extract_video_id(req.url_or_id)
        if not video_id:
            yield _event({
                "type": "error",
                "status": 400,
                "detail": "Invalid YouTube URL or Video ID. Please provide a valid link.",
            })
            return

        try:
            src = _resolve_transcript_source(req, video_id)
        except HTTPException as he:
            yield _event({"type": "error", "status": he.status_code, "detail": he.detail})
            return

        full_transcript = src["full_transcript"]
        snippets = src["snippets"]
        detected_lang = src["detected_lang"]
        vector_store = src["vector_store"]
        is_manual = src["is_manual"]

        session_id = str(uuid.uuid4())
        vector_future = (
            None
            if vector_store is not None
            else _EXECUTOR.submit(
                _build_and_cache_vector_store,
                video_id,
                snippets,
                full_transcript,
                detected_lang,
                is_manual,
            )
        )

        session_obj: Dict[str, Any] = {
            "video_id": video_id,
            "vector_store": vector_store,
            "vector_future": vector_future,
            "transcript_text": full_transcript,
            "snippets": snippets,
            "overview": None,
            "quiz": None,
            "detected_lang": detected_lang,
        }
        _store_session(session_id, session_obj)

        yield _event({
            "type": "session",
            "session_id": session_id,
            "video_id": video_id,
            "language": detected_lang,
            "snippets_count": len(snippets),
            "rag_ready": vector_store is not None,
        })

        target_lang = req.language or "en"
        cache_key = (video_id, target_lang, req.model_name or "default")
        cached_analysis = None if is_manual else analysis_cache.get(cache_key)

        if cached_analysis:
            session_obj["overview"] = cached_analysis["overview"]
            session_obj["quiz"] = cached_analysis["quiz"]
            yield _event({"type": "overview", "overview": cached_analysis["overview"]})
            yield _event({"type": "quiz", "quiz": cached_analysis["quiz"]})
            if vector_future is not None:
                try:
                    vs = vector_future.result(timeout=60)
                    session_obj["vector_store"] = vs
                    session_obj["vector_future"] = None
                    yield _event({"type": "rag_ready", "rag_ready": True})
                except Exception as exc:
                    logger.error(f"Vector store background build failed: {exc}")
            yield _event({"type": "done"})
            return

        try:
            llm = get_groq_llm(api_key=api_key, model_name=req.model_name)
        except Exception as exc:
            yield _event({"type": "error", "status": 500, "detail": f"Error initializing Groq LLM: {exc}"})
            return

        future_map = {
            _EXECUTOR.submit(analyze_video_content, llm, full_transcript, target_lang): "overview",
            _EXECUTOR.submit(generate_video_quiz, llm, full_transcript, 5, target_lang): "quiz",
        }
        if vector_future is not None:
            future_map[vector_future] = "rag_ready"

        for fut in as_completed(future_map):
            kind = future_map[fut]
            try:
                res = fut.result()
                if kind == "overview":
                    session_obj["overview"] = res
                    yield _event({"type": "overview", "overview": res})
                elif kind == "quiz":
                    session_obj["quiz"] = res
                    yield _event({"type": "quiz", "quiz": res})
                elif kind == "rag_ready":
                    session_obj["vector_store"] = res
                    session_obj["vector_future"] = None
                    yield _event({"type": "rag_ready", "rag_ready": True})
            except Exception as exc:
                logger.error(f"Streaming stage '{kind}' failed: {exc}")
                if kind == "overview":
                    yield _event({"type": "error", "status": 500, "detail": f"Error running Groq LLM inference: {exc}"})
                    return

        if not is_manual and session_obj["overview"] and session_obj["quiz"]:
            _store_analysis_cache(cache_key, session_obj["overview"], session_obj["quiz"])

        yield _event({"type": "done"})

    return StreamingResponse(_stream(), media_type="application/x-ndjson")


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
        vector_store = _get_session_vector_store(session)
        llm = get_groq_llm(api_key=api_key, model_name=req.model_name, temperature=0.0)
        return answer_video_query(
            llm=llm,
            vector_store=vector_store,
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
