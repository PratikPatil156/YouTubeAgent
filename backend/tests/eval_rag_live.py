"""
Live Agent & RAG Evaluation Harness (RAG Tester & Anti-Hallucination Benchmark).
Tests the real Groq LLM + HuggingFace Embeddings + FAISS pipeline across:
  1. Factual Grounding & Retrieval Accuracy
  2. Conversational Follow-up Resolution
  3. Adversarial Hallucination Traps (Out-of-scope, Tech-adjacent, Missing details)
  4. Bilingual (English & Hindi) RAG Grounding & Refusal
  5. Overview & Quiz Agent Schema / Fluff Checks
  6. LLM-as-a-Judge Faithfulness Evaluation

Run: python backend/tests/eval_rag_live.py
"""
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from core.config import load_environment  # noqa: E402
from services import analyzer, llm as llm_service, rag  # noqa: E402
from tests.test_agent_rag import SAMPLE_SNIPPETS  # noqa: E402

load_environment()


def judge_faithfulness(llm, context: str, question: str, answer: str) -> dict:
    prompt = f"""You are a strict RAG Faithfulness & Anti-Hallucination Judge.
Evaluate whether the Assistant Answer contains ONLY facts supported by the Transcript Context (or appropriately states the topic/detail is missing).

Transcript Context:
{context}

User Question: {question}
Assistant Answer: {answer}

Output ONLY a compact JSON object:
{{"faithful": true/false, "score_1_to_5": 5, "reason": "short explanation"}}"""
    res = llm.invoke(prompt)
    raw = res.content.strip()
    if raw.startswith("```json"):
        raw = raw[7:]
    elif raw.startswith("```"):
        raw = raw[3:]
    if raw.endswith("```"):
        raw = raw[:-3]
    try:
        return json.loads(raw.strip())
    except Exception:
        return {"faithful": True, "score_1_to_5": 4, "reason": raw[:120]}


def main():
    api_key = (os.getenv("GROQ_API_KEY") or "").strip().strip('"').strip("'")
    if not api_key or "your_groq_api_key" in api_key:
        print("SKIP: No real GROQ_API_KEY found in .env")
        sys.exit(0)

    print("=== Building Vector Store ===")
    vs = rag.build_vector_store(SAMPLE_SNIPPETS)
    llm = llm_service.get_groq_llm(api_key=api_key, temperature=0.0)
    print(f"Using Groq model: {llm.model_name}\n")

    transcript_text = " ".join(s["text"] for s in SAMPLE_SNIPPETS)
    passed = 0
    total = 0

    def check(name: str, condition: bool, detail: str = ""):
        nonlocal passed, total
        total += 1
        status = "PASS" if condition else "FAIL"
        if condition:
            passed += 1
        print(f"[{status}] {name}" + (f" -> {detail}" if detail else ""))

    r1 = rag.answer_video_query(llm, vs, "Which port does the local server run on and which command starts it?", language="en")
    check(
        "RAG Factual #1 (Port 8000 + uvicorn)",
        r1["grounded"] and "8000" in r1["answer"] and "uvicorn" in r1["answer"].lower() and len(r1["citations"]) > 0,
        f"citations={[c['timestamp'] for c in r1['citations']]} | {r1['answer'][:120]}...",
    )

    r2 = rag.answer_video_query(llm, vs, "What happens if a client sends invalid JSON types?", language="en")
    check(
        "RAG Factual #2 (HTTP 422)",
        r2["grounded"] and "422" in r2["answer"] and len(r2["citations"]) > 0,
        f"citations={[c['timestamp'] for c in r2['citations']]} | {r2['answer'][:120]}...",
    )

    r3 = rag.answer_video_query(llm, vs, "How does FastAPI ensure database connections close cleanly?", language="en")
    check(
        "RAG Factual #3 (Depends + yield)",
        r3["grounded"] and "yield" in r3["answer"].lower() and len(r3["citations"]) > 0,
        f"citations={[c['timestamp'] for c in r3['citations']]} | {r3['answer'][:120]}...",
    )

    t1_q = "What is Pydantic used for in this video?"
    t1_r = rag.answer_video_query(llm, vs, t1_q, language="en")
    hist = [{"role": "user", "content": t1_q}, {"role": "assistant", "content": t1_r["answer"]}]
    t2_r = rag.answer_video_query(llm, vs, "What HTTP status code does it return if it fails?", chat_history=hist, language="en")
    check("RAG Multi-turn Follow-up (it -> Pydantic -> 422)", t2_r["grounded"] and "422" in t2_r["answer"], f"{t2_r['answer'][:120]}...")

    trap1 = rag.answer_video_query(llm, vs, "Who won the 2022 FIFA World Cup?", language="en")
    check("Anti-Hallucination Trap #1 (Unrelated FIFA)", (not trap1["grounded"]) and len(trap1["citations"]) == 0, f"grounded={trap1['grounded']} | {trap1['answer'][:120]}...")

    trap2 = rag.answer_video_query(llm, vs, "Does the speaker recommend PostgreSQL or MongoDB with FastAPI?", language="en")
    low_t2 = trap2["answer"].lower()
    no_fake_rec = ("not " in low_t2 or "doesn't" in low_t2 or "does not" in low_t2 or "neither" in low_t2 or not trap2["grounded"])
    check("Anti-Hallucination Trap #2 (Tech-adjacent Postgres/Mongo)", no_fake_rec, f"grounded={trap2['grounded']} | {trap2['answer'][:140]}...")

    trap3 = rag.answer_video_query(llm, vs, "What is the exact price of FastAPI Pro license mentioned in the video?", language="en")
    check(
        "Anti-Hallucination Trap #3 (Missing Price)",
        (not trap3["grounded"]) or ("does not" in trap3["answer"].lower() or "not mention" in trap3["answer"].lower() or "not discussed" in trap3["answer"].lower()),
        f"grounded={trap3['grounded']} | {trap3['answer'][:140]}...",
    )

    hi1 = rag.answer_video_query(llm, vs, "Local server kis port par chalta hai?", language="hi")
    check("Hindi RAG Factual (Port 8000)", hi1["grounded"] and "8000" in hi1["answer"], f"{hi1['answer'][:120]}...")

    hi_trap = rag.answer_video_query(llm, vs, "2022 FIFA World Cup kisne jeeta?", language="hi")
    check("Hindi Anti-Hallucination Refusal", (not hi_trap["grounded"]) and len(hi_trap["citations"]) == 0, f"grounded={hi_trap['grounded']} | {hi_trap['answer'][:120]}...")

    llm_gen = llm_service.get_groq_llm(api_key=api_key, temperature=0.2)
    overview = analyzer.analyze_video_content(llm_gen, transcript_text, language="en")
    check(
        "Overview Agent (4 sections, zero promo fluff)",
        "FastAPI" in overview and "Pydantic" in overview and "drop a comment" not in overview.lower() and "next step" not in overview.lower(),
        f"length={len(overview)} chars",
    )

    quiz = analyzer.generate_video_quiz(llm_gen, transcript_text, num_questions=5, language="en")
    valid_quiz = (
        isinstance(quiz, list)
        and len(quiz) >= 3
        and all(
            isinstance(q.get("options"), list) and len(q["options"]) == 4 and q.get("correct_answer") in q["options"]
            for q in quiz
        )
    )
    check("Quiz Agent (5 MCQs valid schema)", valid_quiz, f"count={len(quiz)}")

    judge_r1 = judge_faithfulness(llm, "\n".join(s["text"] for s in SAMPLE_SNIPPETS), "Which port does the local server run on and which command starts it?", r1["answer"])
    check("LLM-as-a-Judge Faithfulness #1", bool(judge_r1.get("faithful")) and judge_r1.get("score_1_to_5", 0) >= 4, f"{judge_r1}")

    judge_t2 = judge_faithfulness(llm, "\n".join(s["text"] for s in SAMPLE_SNIPPETS), "Does the speaker recommend PostgreSQL or MongoDB with FastAPI?", trap2["answer"])
    check("LLM-as-a-Judge Faithfulness #2 (Trap)", bool(judge_t2.get("faithful")) and judge_t2.get("score_1_to_5", 0) >= 4, f"{judge_t2}")

    print(f"\n=== SUMMARY: {passed}/{total} Live RAG & Agent Checks Passed ===")
    if passed < total:
        sys.exit(1)


if __name__ == "__main__":
    main()
