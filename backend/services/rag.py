import re
from typing import Any, Dict, List, Optional, Tuple

import faiss  # noqa: F401 - load before torch to prevent Windows OpenMP/DLL conflicts
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.prompts import PromptTemplate
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from core.config import EMBEDDING_MODEL_NAME
from services.analyzer import clean_promotional_fluff
from services.llm import extract_llm_api_key, invoke_with_fallback

_embeddings_instance = None

_RAG_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "will", "would", "could", "should", "can", "may", "might", "must",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "up", "about", "into", "over",
    "after", "under", "and", "or", "but", "if", "then", "else", "when", "where", "why", "how",
    "what", "which", "who", "whom", "whose", "this", "that", "these", "those", "it", "its",
    "i", "you", "he", "she", "we", "they", "me", "him", "her", "us", "them", "my", "your",
    "video", "explain", "tell", "say", "said", "talk", "talked", "taught", "teach", "mention",
    "mentioned", "discussed", "discuss", "mean", "please", "give", "example",
    "kya", "hai", "hain", "ko", "ka", "ki", "ke", "me", "mein", "se", "par", "aur", "ya",
    "batao", "bataiye", "samjhao", "isme", "usme", "kaha", "kaise", "kyon", "kaun",
}

_FOLLOWUP_TOKENS = {
    "it", "that", "this", "they", "them", "those", "these", "he", "she", "his", "her",
    "more", "detail", "details", "example", "examples", "elaborate", "clarify", "again",
    "next", "above", "previous", "same", "iska", "iske", "iski", "usme", "usse", "uska",
    "woh", "yeh", "aur", "matlab", "phir",
}

_BROAD_QUERY_PHRASES = (
    "what is this video about", "what's this video about", "summarize", "summary",
    "overview", "main topic", "main point", "key takeaways", "what was taught",
    "what did we learn", "what is taught", "entire video", "whole video",
    "kya sikhaya", "kya padhaya", "kis bare me", "summary do", "mukhya vishay",
)


def get_huggingface_embeddings() -> HuggingFaceEmbeddings:
    """Initializes and caches HuggingFaceEmbeddings singleton."""
    global _embeddings_instance
    if _embeddings_instance is None:
        try:
            _embeddings_instance = HuggingFaceEmbeddings(
                model_name=EMBEDDING_MODEL_NAME,
                model_kwargs={"local_files_only": True},
            )
        except Exception:
            _embeddings_instance = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)
    return _embeddings_instance


def build_vector_store(snippets: List[Dict[str, Any]], chunk_size: int = 500, chunk_overlap: int = 80) -> FAISS:
    """
    Groups transcript snippets by character budget with 1-snippet overlap so chunks stay
    topically focused and preserve accurate timestamps and start seconds in FAISS.
    """
    documents: List[Document] = []
    group_snips: List[Dict[str, Any]] = []
    group_chars = 0

    for i, snip in enumerate(snippets):
        snip_text = snip.get("text", "").strip()
        if not snip_text:
            continue

        group_snips.append(snip)
        group_chars += len(snip_text) + 1

        if group_chars >= 450 or len(group_snips) >= 8 or i == len(snippets) - 1:
            content = " ".join(s["text"] for s in group_snips)
            first_snip = group_snips[0]
            documents.append(
                Document(
                    page_content=content,
                    metadata={
                        "timestamp": first_snip.get("timestamp", "00:00"),
                        "start": float(first_snip.get("start", 0.0)),
                    },
                )
            )
            if i < len(snippets) - 1 and len(group_snips) > 1:
                last_snip = group_snips[-1]
                group_snips = [last_snip]
                group_chars = len(last_snip.get("text", "")) + 1
            else:
                group_snips = []
                group_chars = 0

    if not documents and snippets:
        full_content = " ".join(s.get("text", "") for s in snippets if s.get("text"))
        documents = [Document(page_content=full_content, metadata={"timestamp": "00:00", "start": 0.0})]

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    split_docs = splitter.split_documents(documents)
    return FAISS.from_documents(split_docs, get_huggingface_embeddings())


def _extract_keywords(text: str) -> List[str]:
    tokens = re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", str(text).lower())
    return [t for t in tokens if len(t) >= 2 and t not in _RAG_STOPWORDS]


def contextualize_query(
    query: str,
    chat_history: Optional[List[Dict[str, Any]]],
) -> Tuple[str, List[Dict[str, str]]]:
    """
    Cleans chat history (removing duplicate current query & error turns) and expands
    pronoun-heavy follow-up queries using the previous user turn.
    """
    cleaned_history: List[Dict[str, str]] = []
    if chat_history:
        for turn in chat_history:
            role = str(turn.get("role", "user")).lower()
            content = turn.get("content", "")
            if not isinstance(content, str) or not content.strip() or content.startswith("⚠️"):
                continue
            cleaned_history.append({"role": role, "content": content.strip()})

    if cleaned_history and cleaned_history[-1]["role"] == "user" and cleaned_history[-1]["content"].lower() == query.strip().lower():
        cleaned_history.pop()

    search_query = query.strip()
    words = set(re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", search_query.lower()))
    is_short_followup = len(search_query.split()) <= 9 and bool(words & _FOLLOWUP_TOKENS)

    if is_short_followup and cleaned_history:
        prev_user_msgs = [m["content"] for m in cleaned_history if m["role"] == "user"]
        if prev_user_msgs:
            search_query = f"{prev_user_msgs[-1]} {search_query}"

    return search_query, cleaned_history[-4:]


def retrieve_relevant_chunks(vector_store: FAISS, query: str, k: int = 5) -> Dict[str, Any]:
    """
    Hybrid Retrieval (FAISS semantic similarity + lexical keyword sweep across docstore).
    Returns chronologically ordered context chunks and retrieval confidence metrics.
    """
    all_docs: List[Document] = []
    if hasattr(vector_store, "docstore") and hasattr(vector_store.docstore, "_dict"):
        all_docs = list(vector_store.docstore._dict.values())

    all_docs_sorted = sorted(all_docs, key=lambda d: float(d.metadata.get("start", 0.0)))
    total_docs = len(all_docs_sorted) if all_docs_sorted else 10
    sem_k = min(max(k * 2, 8), max(total_docs, 1))
    semantic_hits = vector_store.similarity_search_with_score(query, k=sem_k)

    query_keywords = _extract_keywords(query)
    num_tokens = [t for t in query_keywords if any(ch.isdigit() for ch in t)]
    is_broad = any(phrase in query.lower() for phrase in _BROAD_QUERY_PHRASES)

    candidates: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _lexical_score(text: str) -> Tuple[float, bool]:
        if not query_keywords:
            return 0.0, False
        low_text = text.lower()
        text_tokens = set(re.findall(r"[a-zA-Z0-9\u0900-\u097F]+", low_text))
        hits = sum(1 for kw in query_keywords if kw in text_tokens or (len(kw) >= 4 and kw in low_text))
        return hits / len(query_keywords), (any(nt in low_text for nt in num_tokens) if num_tokens else False)

    for doc, l2_dist in semantic_hits:
        cos_sim = max(0.0, 1.0 - (float(l2_dist) / 2.0))
        lex_ratio, exact_num = _lexical_score(doc.page_content)
        hybrid = cos_sim + (0.35 * lex_ratio) + (0.15 if exact_num else 0.0)
        key = (str(doc.metadata.get("timestamp", "00:00")), doc.page_content[:80])
        candidates[key] = {
            "doc": doc,
            "cos_sim": cos_sim,
            "lex_ratio": lex_ratio,
            "exact_num": exact_num,
            "hybrid": hybrid,
        }

    if query_keywords and all_docs_sorted:
        for doc in all_docs_sorted:
            lex_ratio, exact_num = _lexical_score(doc.page_content)
            if lex_ratio >= 0.25 or exact_num:
                key = (str(doc.metadata.get("timestamp", "00:00")), doc.page_content[:80])
                if key not in candidates:
                    candidates[key] = {
                        "doc": doc,
                        "cos_sim": 0.20,
                        "lex_ratio": lex_ratio,
                        "exact_num": exact_num,
                        "hybrid": 0.25 + (0.45 * lex_ratio) + (0.20 if exact_num else 0.0),
                    }

    ranked = sorted(candidates.values(), key=lambda x: x["hybrid"], reverse=True)
    max_cos = max((c["cos_sim"] for c in ranked), default=0.0)
    max_lex = max((c["lex_ratio"] for c in ranked), default=0.0)

    strong = [c for c in ranked if c["cos_sim"] >= 0.22 or c["lex_ratio"] >= 0.25 or c["exact_num"]]
    is_non_ascii_corpus = any(any(ord(ch) > 127 for ch in d.page_content) for d in all_docs_sorted[:5])

    low_confidence = False
    if is_broad and all_docs_sorted:
        step = max(1, len(all_docs_sorted) // k)
        selected_docs = all_docs_sorted[::step][:k]
    elif strong:
        selected_docs = [c["doc"] for c in strong[:k]]
    elif is_non_ascii_corpus or len(all_docs_sorted) <= 4:
        low_confidence = not is_non_ascii_corpus
        selected_docs = all_docs_sorted[:k] if all_docs_sorted else [c["doc"] for c in ranked[:k]]
    else:
        low_confidence = True
        selected_docs = [c["doc"] for c in ranked[:2]]

    selected_docs = sorted(selected_docs, key=lambda d: float(d.metadata.get("start", 0.0)))

    return {
        "docs": selected_docs,
        "max_cos_sim": round(max_cos, 4),
        "max_lex_ratio": round(max_lex, 4),
        "low_confidence": low_confidence,
        "is_broad": is_broad,
    }


def answer_video_query(
    llm: ChatGroq,
    vector_store: FAISS,
    query: str,
    chat_history: Optional[List[Dict[str, Any]]] = None,
    language: str = "en",
) -> Dict[str, Any]:
    """
    Answers user queries about the video using Hybrid RAG, follow-up contextualization,
    zero-temperature grounded prompting, and verified timestamp citation filtering.
    """
    search_query, recent_history = contextualize_query(query, chat_history)
    retrieval = retrieve_relevant_chunks(vector_store, search_query, k=5)
    relevant_docs = retrieval["docs"]

    context_parts = []
    citations = []
    valid_timestamps = set()
    for doc in relevant_docs:
        ts = str(doc.metadata.get("timestamp", "00:00"))
        start_sec = int(float(doc.metadata.get("start", 0.0)))
        valid_timestamps.add(ts)
        context_parts.append(f"[{ts}] {doc.page_content}")
        citations.append({"timestamp": ts, "start": start_sec, "content": doc.page_content})

    context_text = "\n\n".join(context_parts)
    history_str = "".join(f"{t['role'].capitalize()}: {t['content']}\n" for t in recent_history)

    is_hindi = str(language).lower().startswith("hi")
    not_discussed_phrase = (
        "इस वीडियो में इस विषय पर कोई चर्चा नहीं की गई है।"
        if is_hindi
        else "This topic is not discussed in this video."
    )
    lang_rule = (
        "Reply in natural, easy-to-understand Hindi or Hinglish."
        if is_hindi
        else "Reply strictly in fluent, clear, and professional English."
    )

    confidence_note = ""
    if retrieval["low_confidence"]:
        confidence_note = (
            "\nNOTE: Automated retrieval detected weak overlap between the question and the transcript. "
            "Check carefully — if the question is truly unrelated or absent, refuse using [NOT_FOUND]."
        )

    prompt = PromptTemplate(
        template=f"""
You are a strict, evidence-grounded YouTube AI Assistant.
Answer the user's question using ONLY the exact facts spoken in the Video Transcript Context below.

STRICT ANTI-HALLUCINATION RULES:
1. Check carefully whether the question's topic is actually discussed in the Video Transcript Context.
2. If the topic is NOT discussed in the transcript:
   - Reply starting with: "{not_discussed_phrase}" and briefly state in 1 sentence what the video actually covers.
   - Do NOT answer from general knowledge or guess.
   - Append the exact tag [NOT_FOUND] at the very end.
3. If the topic IS discussed in the transcript:
   - State ONLY facts, steps, numbers, tool names, and definitions explicitly present in the transcript context.
   - If the user asks about a detail that is missing (e.g., a price, version, or sub-topic not mentioned), explicitly say the video does not mention that detail rather than filling it in from outside knowledge.
   - Cite ONLY exact [MM:SS] timestamps that appear in the Video Transcript Context below. NEVER invent timestamps.
   - Do NOT include promotional fluff, calls to action (e.g. 'drop a comment', 'check description'), or outro sign-offs.{confidence_note}

Language Requirement: {lang_rule}

Chat History:
{{history}}

Video Transcript Context:
---
{{context}}
---

User Question: {{question}}

Grounded Answer:
""",
        input_variables=["history", "context", "question"],
    )

    api_key_str = extract_llm_api_key(llm)
    if isinstance(llm, ChatGroq) and getattr(llm, "temperature", 0.2) > 0.05:
        grounded_llm = ChatGroq(
            groq_api_key=api_key_str,
            model_name=getattr(llm, "model_name", "openai/gpt-oss-20b"),
            temperature=0.0,
            timeout=getattr(llm, "request_timeout", 45.0) or 45.0,
            max_retries=getattr(llm, "max_retries", 3) or 3,
        )
    else:
        grounded_llm = llm

    chain = prompt | grounded_llm
    res = invoke_with_fallback(
        grounded_llm,
        chain,
        {"history": history_str or "None", "context": context_text, "question": query},
        api_key_str,
    )

    raw_answer = res.content.strip()
    is_not_found = (
        "[NOT_FOUND]" in raw_answer
        or "not discussed in this video" in raw_answer.lower()
        or "video does not discuss" in raw_answer.lower()
        or "not mentioned in this video" in raw_answer.lower()
        or "चर्चा नहीं की गई" in raw_answer
        or "चर्चा नहीं है" in raw_answer
    )

    clean_answer = raw_answer.replace("[NOT_FOUND]", "").strip()
    clean_answer = clean_promotional_fluff(clean_answer)
    clean_answer = re.sub(r"【(\d{1,2}:\d{2}(?::\d{2})?)】", r"[\1]", clean_answer)

    if valid_timestamps and not is_not_found:
        clean_answer = re.sub(
            r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]",
            lambda m: m.group(0) if m.group(1) in valid_timestamps else "",
            clean_answer,
        )
        clean_answer = re.sub(r" {2,}", " ", clean_answer).strip()

    if is_not_found:
        final_citations = []
    else:
        cited_in_answer = set(re.findall(r"\[(\d{1,2}:\d{2}(?::\d{2})?)\]", clean_answer))
        seen_ts = set()
        final_citations = []
        for c in citations:
            ts = c.get("timestamp")
            if ts in cited_in_answer and ts not in seen_ts:
                seen_ts.add(ts)
                final_citations.append(c)
        if not final_citations:
            for c in citations[:2]:
                ts = c.get("timestamp")
                if ts and ts not in seen_ts:
                    seen_ts.add(ts)
                    final_citations.append(c)

    return {
        "answer": clean_answer,
        "citations": final_citations,
        "grounded": not is_not_found,
        "retrieval_meta": {
            "max_cos_sim": retrieval["max_cos_sim"],
            "max_lex_ratio": retrieval["max_lex_ratio"],
            "low_confidence": retrieval["low_confidence"],
            "chunks_used": len(relevant_docs),
        },
    }
