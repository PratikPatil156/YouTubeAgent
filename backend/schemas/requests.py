from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class TestGroqRequest(BaseModel):
    groq_api_key: Optional[str] = None
    model_name: Optional[str] = "openai/gpt-oss-20b"


class ProcessVideoRequest(BaseModel):
    url_or_id: str
    groq_api_key: Optional[str] = None
    model_name: Optional[str] = "openai/gpt-oss-20b"
    manual_transcript: Optional[str] = None
    language: Optional[str] = "en"


class ChatRequest(BaseModel):
    session_id: str
    query: str
    groq_api_key: Optional[str] = None
    model_name: Optional[str] = "openai/gpt-oss-20b"
    chat_history: Optional[List[Dict[str, Any]]] = []
    language: Optional[str] = "en"


class QuizRequest(BaseModel):
    session_id: str
    groq_api_key: Optional[str] = None
    model_name: Optional[str] = "openai/gpt-oss-20b"
    num_questions: Optional[int] = 5
    language: Optional[str] = "en"
