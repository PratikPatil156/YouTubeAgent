import html
import re
from typing import Any, Dict, List, Optional, Tuple

from youtube_transcript_api import (
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)


def extract_video_id(url_or_id: str) -> str:
    """
    Extracts the 11-character YouTube video ID from various YouTube URL formats or plain ID.
    Supports watch, youtu.be, shorts, embed, and plain 11-character IDs.
    """
    if not url_or_id:
        return ""
    text = str(url_or_id).strip().strip('"').strip("'")

    if len(text) == 11 and re.match(r"^[a-zA-Z0-9_-]{11}$", text):
        return text

    patterns = [
        r"(?:v=|\/v\/|youtu\.be\/|\/embed\/|\/shorts\/)([a-zA-Z0-9_-]{11})",
        r"[\?&]v=([a-zA-Z0-9_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)

    return ""


def format_timestamp(seconds: float) -> str:
    """Convert seconds into MM:SS or HH:MM:SS format."""
    total_sec = int(seconds)
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    secs = total_sec % 60
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def fetch_youtube_transcript(
    video_id: str,
    preferred_languages: Optional[List[str]] = None,
) -> Tuple[str, List[Dict[str, Any]], str]:
    """
    Fetches and normalizes transcript snippets for a given YouTube video ID.
    Returns (full_text, formatted_snippets, detected_language).
    """
    if preferred_languages is None:
        preferred_languages = ["en", "hi", "en-US", "en-GB", "es", "fr"]

    raw_snippets = []
    detected_lang = "en"

    try:
        api = YouTubeTranscriptApi()
        try:
            transcript_list = api.list(video_id)
            found_transcript = None
            try:
                found_transcript = transcript_list.find_transcript(preferred_languages)
            except NoTranscriptFound:
                for t in transcript_list:
                    found_transcript = t
                    break
            except Exception:
                for t in transcript_list:
                    found_transcript = t
                    break

            if found_transcript:
                detected_lang = getattr(found_transcript, "language", "en")
                fetched = found_transcript.fetch()
                raw_snippets = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else list(fetched)
        except (TranscriptsDisabled, VideoUnavailable):
            raise
        except Exception:
            fetched = api.fetch(video_id, languages=preferred_languages)
            raw_snippets = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else list(fetched)
            detected_lang = getattr(fetched, "language", "en")
    except (TranscriptsDisabled, VideoUnavailable):
        raise
    except Exception:
        if hasattr(YouTubeTranscriptApi, "get_transcript"):
            raw_snippets = YouTubeTranscriptApi.get_transcript(video_id, languages=preferred_languages)
            detected_lang = "auto"
        else:
            raise

    formatted_snippets: List[Dict[str, Any]] = []
    for item in raw_snippets:
        if isinstance(item, dict):
            raw_text = item.get("text", "")
            start = float(item.get("start", 0.0))
            duration = float(item.get("duration", 0.0))
        else:
            raw_text = getattr(item, "text", "")
            start = float(getattr(item, "start", 0.0))
            duration = float(getattr(item, "duration", 0.0))

        text = re.sub(r"\s+", " ", html.unescape(str(raw_text))).strip()
        if text:
            formatted_snippets.append({
                "text": text,
                "start": start,
                "duration": duration,
                "timestamp": format_timestamp(start),
            })

    full_text = " ".join(item["text"] for item in formatted_snippets)
    return full_text, formatted_snippets, detected_lang
