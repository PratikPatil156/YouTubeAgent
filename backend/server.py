from contextlib import asynccontextmanager
import logging
import sys
import threading
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from core.config import load_environment  # noqa: E402
from api.routes import router as api_router  # noqa: E402
from services.rag import get_huggingface_embeddings  # noqa: E402

load_environment()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("youtube-agent")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Pre-warm HuggingFace embedding weights in background so the first video has zero cold-start delay
    def _warmup():
        try:
            get_huggingface_embeddings()
            logger.info("HuggingFace embeddings pre-warmed and ready.")
        except Exception as exc:
            logger.warning(f"Embedding pre-warm skipped: {exc}")

    threading.Thread(target=_warmup, daemon=True).start()
    yield


app = FastAPI(title="YouTube AI Agent API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True, app_dir=str(BASE_DIR))
