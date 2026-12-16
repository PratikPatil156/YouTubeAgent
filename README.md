# 🎬 YouTube AI Agent

An intelligent YouTube assistant that breaks down video lessons, quizzes your comprehension, and answers questions using Groq LLM and Hugging Face vector embeddings with anti-hallucination RAG safeguards.

---

## 📁 Project Structure

```text
youtubeAgent/
├── backend/                          # Modular FastAPI & AI Agent Backend
│   ├── server.py                     # FastAPI app entry point & Uvicorn runner
│   ├── core/
│   │   └── config.py                 # Environment loading, model settings & session limits
│   ├── schemas/
│   │   └── requests.py               # Pydantic request models
│   ├── api/
│   │   └── routes.py                 # REST API endpoints (/api/process-video, /api/chat, /api/generate-quiz, etc.)
│   ├── services/
│   │   ├── transcript.py             # YouTube video ID extraction & transcript fetching
│   │   ├── llm.py                    # Groq model resolution, caching & fallback handling
│   │   ├── rag.py                    # HuggingFace embeddings, FAISS chunking, hybrid RAG & anti-hallucination Q&A
│   │   └── analyzer.py               # Structured lesson breakdown & MCQ quiz generation
│   ├── tests/
│   │   ├── test_agent_rag.py         # Unit, Hybrid RAG & FastAPI endpoint tests
│   │   └── eval_rag_live.py          # Live Groq RAG & LLM-as-a-Judge evaluation suite
│   └── requirements.txt              # Python dependencies
├── frontend/                         # React 18 + Vite Dark-Mode UI
│   ├── src/
│   │   ├── App.jsx                   # Main React UI component (with clickable timestamp citations)
│   │   ├── index.css                 # Tailwind & Markdown styles
│   │   └── main.jsx                  # React DOM entry point
│   ├── package.json                  # Frontend dependencies & scripts
│   └── vite.config.js                # Vite build & API proxy configuration
├── .env.example                      # Environment variables template
├── .gitignore                        # Git exclusions
└── README.md                         # Project documentation
```

---

## 🚀 Quick Start

### 1. Backend Setup (Terminal 1)
```bash
cd backend
pip install -r requirements.txt
python server.py
```
Backend runs at `http://127.0.0.1:8000` (FastAPI JSON API).

### 2. Frontend Setup (Terminal 2)
```bash
cd frontend
npm install
npm run dev
```
👉 Open browser: **`http://localhost:5173`**

### 3. API Key Configuration
Add your Groq API key in `.env` in the root folder (or enter it directly in the UI Settings ⚙️):
```env
GROQ_API_KEY=gsk_your_groq_api_key_here
```

---

## 🧪 Running Tests & RAG Evaluation

```bash
# Unit, Hybrid RAG & FastAPI integration tests
python backend/tests/test_agent_rag.py

# Live Groq RAG, Anti-Hallucination & LLM-as-a-Judge benchmark
python backend/tests/eval_rag_live.py
```

---

## ✨ Features

- **Content Breakdown**: Outlines what was taught, core lessons, and takeaways with clean tables (no promotional fluff).
- **Grounded Chat With Video**: Hybrid RAG (FAISS + lexical reranking), zero-temperature grounding, out-of-scope refusal, and clickable `[MM:SS]` timestamp citations that seek the player.
- **Agent Quiz**: 5 interactive MCQs with instant feedback and explanations.
- **Bilingual**: Instant toggle between English 🇬🇧 and Hindi 🇮🇳.
- **Rate-Limit Safe**: Smart transcript sampling and model list caching.
