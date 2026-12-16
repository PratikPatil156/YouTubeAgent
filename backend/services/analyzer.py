import json
import re
from typing import Any, Dict, List

from langchain_core.prompts import PromptTemplate
from langchain_groq import ChatGroq

from services.llm import extract_llm_api_key, invoke_with_fallback


def smart_sample_transcript(transcript_text: str, max_chars: int = 11000, language: str = "en") -> str:
    """
    Samples transcript start, middle, and end to stay safely below Groq free-tier TPM limits.
    """
    if len(transcript_text) <= max_chars:
        return transcript_text

    part = max_chars // 3
    start = transcript_text[:part]
    mid_idx = (len(transcript_text) // 2) - (part // 2)
    mid = transcript_text[mid_idx : mid_idx + part]
    end = transcript_text[-part:]

    is_hindi = str(language).lower().startswith("hi")
    mid_marker = "... [वीडियो का मध्य भाग] ..." if is_hindi else "... [Middle Section of Video] ..."
    end_marker = "... [वीडियो का अंतिम भाग] ..." if is_hindi else "... [Final Section of Video] ..."

    return f"{start}\n\n{mid_marker}\n\n{mid}\n\n{end_marker}\n\n{end}"


def clean_promotional_fluff(text: str) -> str:
    """Strips YouTube calls-to-action, 'Next Steps' sections, and outro sign-offs."""
    if not text:
        return ""
    patterns = [
        r"(?i)\n+(-{3,}|\*{3,})?\s*\n*(\*\*|#+)?\s*(Next Steps?|What to do next|Next steps for viewers|अगले कदम|Action items)[^\n]*[\s\S]*$",
        r"(?i)\n*(\*\*|#+)?\s*(Next step:)[^\n]*[\s\S]*$",
        r"(?i)\n*(\*\*|#+)?\s*(Drop a comment|Leave a comment|कमेंट करें|Subscribe|सब्सक्राइब)[^\n]*[\s\S]*$",
        r"(?i)\n*The speaker offers[^.\n]*drop a comment[^\n]*",
        r"(?i)\n*(Happy building!?|Happy learning!?|Happy coding!?|Thanks for watching!?|देखने के लिए धन्यवाद!?).*$",
    ]
    cleaned = text
    for p in patterns:
        cleaned = re.sub(p, "", cleaned)
    return cleaned.strip()


def analyze_video_content(llm: ChatGroq, transcript_text: str, language: str = "en") -> str:
    """Generates a 4-section structured markdown breakdown of what was taught in the video."""
    safe_transcript = smart_sample_transcript(transcript_text, max_chars=9000, language=language)
    is_hindi = str(language).lower().startswith("hi")

    if is_hindi:
        lang_rule = "Provide a well-structured, insightful, and comprehensive analysis in Hindi / Hinglish with emojis."
        s1 = "### 1. 🎬 संक्षिप्त सार (Quick Summary)\nGive a crisp 2-3 sentence overview in Hindi of what this video is about."
        s2 = "### 2. 📚 क्या-क्या सिखाया/पढ़ाया गया है (What Was Taught?)\nBreak down the main lessons, concepts, tools, or techniques taught in the video with bullet points or clean markdown tables in Hindi."
        s3 = "### 3. 🔍 मुख्य चर्चा के बिंदु (Key Discussion Points)\nHighlight major themes, arguments, problems discussed, or solutions in Hindi."
        s4 = "### 4. 💡 मुख्य निष्कर्ष (Key Takeaways)\nWhat are the top 3-5 key takeaways a viewer should remember in Hindi?"
    else:
        lang_rule = "Provide a well-structured, insightful, and comprehensive analysis strictly in clear, professional English with emojis."
        s1 = "### 1. 🎬 Quick Summary\nGive a crisp 2-3 sentence overview of what this video is about and its main purpose."
        s2 = "### 2. 📚 What Was Taught? (Core Lessons & Concepts)\nBreak down the main lessons, concepts, theories, tools, or techniques taught in the video with bullet points or a clean markdown table."
        s3 = "### 3. 🔍 Key Discussion Points & Topics\nHighlight the major themes, arguments, problems discussed, or solutions presented."
        s4 = "### 4. 💡 Key Takeaways & Actionable Insights\nWhat are the top 3-5 key takeaways a viewer should remember after watching this?"

    formatting_rule = (
        "STRICT CONTENT & FORMATTING RULES:\n"
        "- Focus strictly on the educational concepts, lessons, and content taught in the video. Do NOT invent concepts not present in the transcript.\n"
        "- NEVER include 'Next step:', 'Next Steps', or recommendations on what the viewer should do next.\n"
        "- NEVER include YouTube promotional fluff, calls-to-action, or channel outro remarks (e.g. 'drop a comment', 'check description', 'subscribe', 'happy building!').\n"
        "- Conclude immediately after Section 4 (Key Takeaways). Do NOT add any extra sections, concluding advice, or sign-offs.\n"
        "- Write strictly in clean, beautiful GitHub Flavored Markdown with headers (##, ###), bold highlights (**term**), and bullet lists (- or •).\n"
        "- If using tables, keep table cells readable and use standard markdown table syntax."
    )

    prompt = PromptTemplate(
        template=f"""
You are an expert AI YouTube Content Analyst & Educator.
A user wants to understand what is being discussed and taught in this YouTube video.

Here is the transcript of the video:
---
{{transcript}}
---

Language requirement: {lang_rule}

{formatting_rule}

{s1}

{s2}

{s3}

{s4}

Write in an engaging, easy-to-read, beautifully structured markdown format with emojis. Stop after Section 4.
""",
        input_variables=["transcript"],
    )

    chain = prompt | llm
    api_key_str = extract_llm_api_key(llm)
    res = invoke_with_fallback(llm, chain, {"transcript": safe_transcript}, api_key_str)
    return clean_promotional_fluff(res.content)


def _normalize_quiz(quiz_items: list) -> List[Dict[str, Any]]:
    """Ensures every MCQ has clean A/B/C/D options and a matching correct_answer string."""
    letters = ["A", "B", "C", "D"]
    normalized = []
    for idx, item in enumerate(quiz_items):
        if not isinstance(item, dict):
            continue
        q_text = item.get("question", f"Question {idx + 1}")
        opts = item.get("options", [])
        if not isinstance(opts, list) or len(opts) < 2:
            continue

        clean_opts = []
        for o_idx, opt in enumerate(opts[:4]):
            opt_str = str(opt).strip()
            if not re.match(r"^[A-D]\)", opt_str, re.IGNORECASE):
                opt_str = f"{letters[o_idx]}) {opt_str}"
            clean_opts.append(opt_str)

        raw_ans = str(item.get("correct_answer", "")).strip()
        matched_ans = clean_opts[0]
        m = re.match(r"^([A-D])[\)\.\:]?\s*", raw_ans, re.IGNORECASE)
        if m and (len(raw_ans) <= 3 or raw_ans[1:2] in (")", ".", ":", " ")):
            letter = m.group(1).upper()
            for opt in clean_opts:
                if opt.upper().startswith(f"{letter})"):
                    matched_ans = opt
                    break
        else:
            for opt in clean_opts:
                opt_content = opt[3:].strip().lower()
                if raw_ans.lower() in opt_content or opt_content in raw_ans.lower():
                    matched_ans = opt
                    break

        normalized.append({
            "id": item.get("id", idx + 1),
            "question": q_text,
            "options": clean_opts,
            "correct_answer": matched_ans,
            "explanation": item.get("explanation", "Based on the content taught in the video."),
        })
    return normalized


def generate_video_quiz(
    llm: ChatGroq,
    transcript_text: str,
    num_questions: int = 5,
    language: str = "en",
) -> List[Dict[str, Any]]:
    """Generates interactive MCQ assessment questions grounded in the video transcript."""
    safe_transcript = smart_sample_transcript(transcript_text, max_chars=8000, language=language)
    is_hindi = str(language).lower().startswith("hi")
    lang_instruction = (
        "Generate the questions, options, and explanations in Hindi / Hinglish."
        if is_hindi
        else "Generate all questions, options, and explanations strictly in English."
    )

    prompt = PromptTemplate(
        template=f"""
You are an expert educator. Based strictly on the following YouTube video transcript, generate {{num_questions}} high-quality questions to test what was taught in this video.

Language Instruction: {lang_instruction}

Include:
- Multiple Choice Questions (MCQs) that test understanding of key concepts actually taught in the video (do not invent facts outside the transcript).
- For each question provide:
  - id: integer
  - question: string (in the required language)
  - options: list of 4 options (A, B, C, D)
  - correct_answer: string (e.g. "B) ...")
  - explanation: string explaining why this is correct based on what was taught in the video.

Transcript:
---
{{transcript}}
---

IMPORTANT: Output ONLY valid JSON array with no extra markdown formatting or backticks around it.
Format:
[
  {{{{
    "id": 1,
    "question": "Question text here?",
    "options": ["A) Option 1", "B) Option 2", "C) Option 3", "D) Option 4"],
    "correct_answer": "B) Option 2",
    "explanation": "Explanation based on video content"
  }}}}
]
""",
        input_variables=["transcript", "num_questions"],
    )

    chain = prompt | llm
    api_key_str = extract_llm_api_key(llm)
    res = invoke_with_fallback(llm, chain, {"transcript": safe_transcript, "num_questions": num_questions}, api_key_str)
    content = res.content.strip()

    if content.startswith("```json"):
        content = content[7:]
    elif content.startswith("```"):
        content = content[3:]
    if content.endswith("```"):
        content = content[:-3]
    content = content.strip()

    try:
        data = json.loads(content)
        if isinstance(data, list):
            norm = _normalize_quiz(data)
            if norm:
                return norm
        elif isinstance(data, dict):
            for k in ("quiz", "questions", "data"):
                if k in data and isinstance(data[k], list):
                    norm = _normalize_quiz(data[k])
                    if norm:
                        return norm
    except Exception:
        match = re.search(r"\[\s*\{.*\}\s*\]", content, re.DOTALL)
        if match:
            try:
                raw_list = json.loads(match.group(0))
                if isinstance(raw_list, list):
                    norm = _normalize_quiz(raw_list)
                    if norm:
                        return norm
            except Exception:
                pass

    fallback_q = "What is the primary topic discussed in this video?" if not is_hindi else "वीडियो का मुख्य विषय क्या है?"
    fallback_a = "Main Concept 1" if not is_hindi else "मुख्य विषय 1"
    fallback_exp = "This topic was discussed comprehensively in the video." if not is_hindi else "वीडियो में इसके बारे में विस्तार से चर्चा की गई है।"

    return [{
        "id": 1,
        "question": fallback_q,
        "options": [f"A) {fallback_a}", "B) Alternative 2", "C) Alternative 3", "D) Alternative 4"],
        "correct_answer": f"A) {fallback_a}",
        "explanation": fallback_exp,
    }]
