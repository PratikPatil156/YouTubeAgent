import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from langchain_core.runnables import Runnable

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import server  # noqa: E402
from api import routes  # noqa: E402
from services import analyzer, llm as llm_service, rag, transcript  # noqa: E402


SAMPLE_SNIPPETS = [
    {"text": "Welcome to this Python FastAPI tutorial.", "start": 0.0, "duration": 5.0, "timestamp": "00:00"},
    {"text": "Today we will learn how to build modern REST APIs.", "start": 5.0, "duration": 5.0, "timestamp": "00:05"},
    {"text": "First install fastapi and uvicorn using pip install fastapi uvicorn.", "start": 15.0, "duration": 5.0, "timestamp": "00:15"},
    {"text": "Make sure you create a virtual environment before installing packages.", "start": 25.0, "duration": 5.0, "timestamp": "00:25"},
    {"text": "You can check the installed version with pip show fastapi.", "start": 35.0, "duration": 5.0, "timestamp": "00:35"},
    {"text": "Now let us create main.py and initialize the FastAPI app.", "start": 40.0, "duration": 5.0, "timestamp": "00:40"},
    {"text": "Pydantic models allow automatic request validation and type checking.", "start": 45.0, "duration": 6.0, "timestamp": "00:45"},
    {"text": "We define a BaseModel class with fields like name string and price float.", "start": 55.0, "duration": 6.0, "timestamp": "00:55"},
    {"text": "If the client sends invalid JSON types FastAPI returns HTTP 422 automatically.", "start": 65.0, "duration": 6.0, "timestamp": "01:05"},
    {"text": "To run the server locally use uvicorn main:app --reload on port 8000.", "start": 90.0, "duration": 5.0, "timestamp": "01:30"},
    {"text": "Open localhost 8000 slash docs in your browser to see Swagger UI.", "start": 100.0, "duration": 5.0, "timestamp": "01:40"},
    {"text": "Swagger UI lets you test POST and GET endpoints interactively.", "start": 115.0, "duration": 5.0, "timestamp": "01:55"},
    {"text": "Dependency injection in FastAPI uses the Depends function for database sessions.", "start": 140.0, "duration": 6.0, "timestamp": "02:20"},
    {"text": "Using yield inside a dependency guarantees the database connection closes cleanly.", "start": 155.0, "duration": 6.0, "timestamp": "02:35"},
    {"text": "This pattern works great with SQLAlchemy and async drivers.", "start": 170.0, "duration": 6.0, "timestamp": "02:50"},
]


class DummyMsg:
    def __init__(self, content: str):
        self.content = content


class DummyLLM(Runnable):
    def __init__(self, reply: str):
        self.reply = reply
        self.model_name = "dummy-model"
        self.temperature = 0.0
        self.groq_api_key = "gsk_dummy"
        self.last_prompt = None

    def invoke(self, prompt_val, config=None, **kwargs):
        self.last_prompt = str(prompt_val)
        return DummyMsg(self.reply)


class TestAgentUnitAndRAGRetrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vector_store = rag.build_vector_store(SAMPLE_SNIPPETS)

    def test_extract_video_id_variants(self):
        vid = "dQw4w9WgXcQ"
        self.assertEqual(transcript.extract_video_id(vid), vid)
        self.assertEqual(transcript.extract_video_id(f"https://www.youtube.com/watch?v={vid}&t=12s"), vid)
        self.assertEqual(transcript.extract_video_id(f"https://youtu.be/{vid}?si=abc"), vid)
        self.assertEqual(transcript.extract_video_id(f"https://www.youtube.com/shorts/{vid}"), vid)
        self.assertEqual(transcript.extract_video_id(f"https://www.youtube.com/embed/{vid}"), vid)
        self.assertEqual(transcript.extract_video_id(""), "")
        self.assertEqual(transcript.extract_video_id("https://example.com/not-youtube"), "")

    def test_format_timestamp(self):
        self.assertEqual(transcript.format_timestamp(0), "00:00")
        self.assertEqual(transcript.format_timestamp(65), "01:05")
        self.assertEqual(transcript.format_timestamp(3725), "01:02:05")

    def test_parse_manual_transcript_formats(self):
        yt_paste = "0:00\nWelcome to the course.\n1:30\nWe run uvicorn on port 8000."
        text, snips = transcript.parse_manual_transcript(yt_paste)
        self.assertEqual(len(snips), 2)
        self.assertEqual(snips[0]["timestamp"], "00:00")
        self.assertEqual(snips[1]["timestamp"], "01:30")
        self.assertEqual(snips[1]["start"], 90.0)
        self.assertIn("port 8000", text)

        inline = "[02:05] Pydantic validates JSON payloads."
        _, snips_in = transcript.parse_manual_transcript(inline)
        self.assertEqual(snips_in[0]["timestamp"], "02:05")
        self.assertEqual(snips_in[0]["start"], 125.0)

    def test_non_chat_models_filtered(self):
        self.assertFalse(llm_service.is_chat_model("canopylabs/orpheus-v1-english"))
        self.assertFalse(llm_service.is_chat_model("whisper-large-v3"))
        self.assertFalse(llm_service.is_chat_model("llama-guard-3-8b"))
        self.assertTrue(llm_service.is_chat_model("openai/gpt-oss-20b"))
        self.assertTrue(llm_service.is_chat_model("llama-3.3-70b-versatile"))

    def test_clean_promotional_fluff(self):
        raw = "## Summary\nLearned FastAPI.\n\nNext Steps:\nSubscribe and drop a comment!\nHappy building!"
        cleaned = analyzer.clean_promotional_fluff(raw)
        self.assertIn("Learned FastAPI.", cleaned)
        self.assertNotIn("Subscribe", cleaned)
        self.assertNotIn("Happy building", cleaned)

    def test_contextualize_query_dedup_and_followup(self):
        history = [
            {"role": "user", "content": "What is Pydantic in this video?"},
            {"role": "assistant", "content": "Pydantic models handle validation [00:45]."},
            {"role": "assistant", "content": "⚠️ Error: transient failure"},
            {"role": "user", "content": "What happens if it fails?"},
        ]
        search_q, cleaned_hist = rag.contextualize_query("What happens if it fails?", history)
        self.assertIn("Pydantic", search_q)
        self.assertIn("fails", search_q)
        self.assertEqual(len(cleaned_hist), 2)

    def test_hybrid_rag_retrieval_precision(self):
        res_port = rag.retrieve_relevant_chunks(self.vector_store, "Which port does the local server run on?", k=4)
        combined = " ".join(d.page_content for d in res_port["docs"])
        self.assertIn("8000", combined)
        self.assertFalse(res_port["low_confidence"])

        res_422 = rag.retrieve_relevant_chunks(self.vector_store, "What happens when invalid JSON is sent?", k=4)
        combined_422 = " ".join(d.page_content for d in res_422["docs"])
        self.assertIn("422", combined_422)

        res_dep = rag.retrieve_relevant_chunks(self.vector_store, "How does yield close database connections?", k=4)
        combined_dep = " ".join(d.page_content for d in res_dep["docs"])
        self.assertIn("Depends", combined_dep)

        starts = [float(d.metadata.get("start", 0.0)) for d in res_port["docs"]]
        self.assertEqual(starts, sorted(starts))

    def test_hybrid_rag_out_of_scope_low_confidence(self):
        res_oos = rag.retrieve_relevant_chunks(self.vector_store, "Who won the 2022 FIFA World Cup?", k=4)
        self.assertTrue(res_oos["low_confidence"])
        self.assertEqual(res_oos["max_lex_ratio"], 0.0)

        res_cake = rag.retrieve_relevant_chunks(self.vector_store, "What is the recipe for chocolate cake?", k=4)
        self.assertTrue(res_cake["low_confidence"])

    def test_answer_video_query_scrubs_hallucinated_timestamps_and_not_found(self):
        retrieval = rag.retrieve_relevant_chunks(self.vector_store, "Which port does the server run on?", k=5)
        valid_ts = retrieval["docs"][0].metadata["timestamp"]
        fake_llm = DummyLLM(f"FastAPI runs on port 8000 [{valid_ts}] and also uses magic [99:99].")
        ans = rag.answer_video_query(fake_llm, self.vector_store, "Which port does the server run on?")
        self.assertTrue(ans["grounded"])
        self.assertNotIn("[99:99]", ans["answer"])
        self.assertIn(f"[{valid_ts}]", ans["answer"])
        self.assertTrue(len(ans["citations"]) >= 1)

        refusal_llm = DummyLLM("This topic is not discussed in this video. The video teaches FastAPI. [NOT_FOUND]")
        ans_oos = rag.answer_video_query(refusal_llm, self.vector_store, "Who won the 2022 FIFA World Cup?")
        self.assertFalse(ans_oos["grounded"])
        self.assertEqual(ans_oos["citations"], [])
        self.assertNotIn("[NOT_FOUND]", ans_oos["answer"])


class TestServerAPIEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def test_health_and_root_redirect(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")

        r_root = self.client.get("/", follow_redirects=False)
        self.assertIn(r_root.status_code, (302, 307))
        self.assertEqual(r_root.headers["location"], "http://localhost:5173")

    def test_validation_errors(self):
        r_bad_url = self.client.post("/api/process-video", json={"url_or_id": "invalid-link", "groq_api_key": "gsk_test"})
        self.assertEqual(r_bad_url.status_code, 400)

        r_empty_chat = self.client.post("/api/chat", json={"session_id": "none", "query": "   ", "groq_api_key": "gsk_test"})
        self.assertEqual(r_empty_chat.status_code, 400)

        r_missing_sess = self.client.post("/api/chat", json={"session_id": "missing-id", "query": "hello", "groq_api_key": "gsk_test"})
        self.assertEqual(r_missing_sess.status_code, 404)

        with patch("api.routes.fetch_youtube_transcript", side_effect=transcript.TranscriptFetchError("YouTube temporarily blocked automated caption requests from this IP.")):
            routes.video_cache.clear()
            r_blocked = self.client.post("/api/process-video", json={"url_or_id": "VLNHV0c47bo", "groq_api_key": "gsk_test"})
            self.assertEqual(r_blocked.status_code, 422)
            self.assertIn("Paste Transcript", r_blocked.json()["detail"]) if "Paste Transcript" in r_blocked.json()["detail"] else self.assertIn("blocked", r_blocked.json()["detail"].lower())

    def test_end_to_end_mocked_pipeline(self):
        routes.active_sessions.clear()
        routes.video_cache.clear()
        dummy_llm = DummyLLM("FastAPI uses uvicorn on port 8000 [01:05].")

        with patch("api.routes.fetch_youtube_transcript", return_value=(" ".join(s["text"] for s in SAMPLE_SNIPPETS), SAMPLE_SNIPPETS, "en")), \
             patch("api.routes.get_groq_llm", return_value=dummy_llm), \
             patch("api.routes.analyze_video_content", return_value="### 1. Quick Summary\nFastAPI tutorial."), \
             patch("api.routes.generate_video_quiz", return_value=[{"id": 1, "question": "Q1?", "options": ["A) 1", "B) 2", "C) 3", "D) 4"], "correct_answer": "A) 1", "explanation": "Exp"}]):

            resp = self.client.post("/api/process-video", json={"url_or_id": "dQw4w9WgXcQ", "groq_api_key": "gsk_test"})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            sid = data["session_id"]
            self.assertEqual(data["video_id"], "dQw4w9WgXcQ")

            chat_resp = self.client.post("/api/chat", json={"session_id": sid, "query": "Which port?", "groq_api_key": "gsk_test"})
            self.assertEqual(chat_resp.status_code, 200)
            self.assertIn("8000", chat_resp.json()["answer"])

            tr_resp = self.client.get(f"/api/session/{sid}/transcript")
            self.assertEqual(tr_resp.status_code, 200)
            self.assertEqual(len(tr_resp.json()["snippets"]), len(SAMPLE_SNIPPETS))

    def test_streaming_ndjson_pipeline_and_analysis_cache(self):
        routes.active_sessions.clear()
        routes.video_cache.clear()
        routes.analysis_cache.clear()
        dummy_llm = DummyLLM("FastAPI runs on port 8000 [01:30].")

        with patch("api.routes.fetch_youtube_transcript", return_value=(" ".join(s["text"] for s in SAMPLE_SNIPPETS), SAMPLE_SNIPPETS, "en")), \
             patch("api.routes.get_groq_llm", return_value=dummy_llm), \
             patch("api.routes.analyze_video_content", return_value="### 1. Quick Summary\nStreamed overview.") as mock_ov, \
             patch("api.routes.generate_video_quiz", return_value=[{"id": 1, "question": "Q1?", "options": ["A) 1", "B) 2", "C) 3", "D) 4"], "correct_answer": "A) 1", "explanation": "Exp"}]):

            with self.client.stream("POST", "/api/process-video-stream", json={"url_or_id": "dQw4w9WgXcQ", "groq_api_key": "gsk_test"}) as resp:
                self.assertEqual(resp.status_code, 200)
                events = [json.loads(line) for line in resp.iter_lines() if line.strip()]

            types = [e["type"] for e in events]
            self.assertEqual(types[0], "session")
            self.assertIn("overview", types)
            self.assertIn("quiz", types)
            self.assertIn("rag_ready", types)
            self.assertEqual(types[-1], "done")
            self.assertEqual(mock_ov.call_count, 1)

            # Second stream call for same video/language should hit analysis_cache without calling LLM again
            with self.client.stream("POST", "/api/process-video-stream", json={"url_or_id": "dQw4w9WgXcQ", "groq_api_key": "gsk_test"}) as resp2:
                self.assertEqual(resp2.status_code, 200)
                events2 = [json.loads(line) for line in resp2.iter_lines() if line.strip()]
            self.assertEqual(mock_ov.call_count, 1)
            self.assertEqual(events2[0]["rag_ready"], True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
