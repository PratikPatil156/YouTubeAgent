import html
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from youtube_transcript_api import (
    NoTranscriptFound,
    TranscriptsDisabled,
    VideoUnavailable,
    YouTubeTranscriptApi,
)

try:
    from youtube_transcript_api import IpBlocked, RequestBlocked
except ImportError:
    class IpBlocked(Exception):
        pass

    class RequestBlocked(Exception):
        pass


class TranscriptFetchError(Exception):
    """User-friendly transcript retrieval error."""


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


def _timestamp_to_seconds(ts_str: str) -> float:
    parts = [int(p) for p in ts_str.strip().split(":")]
    if len(parts) == 3:
        return float(parts[0] * 3600 + parts[1] * 60 + parts[2])
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    return 0.0


def parse_manual_transcript(raw_text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Parses a manually pasted transcript into timestamped snippets.
    Supports:
      1) YouTube 'Show transcript' format (timestamp line followed by text line)
      2) Inline timestamp format ('[01:23] text' or '01:23 text')
      3) Plain text (chunked cleanly at sentence boundaries)
    """
    cleaned_raw = str(raw_text or "").replace("\r\n", "\n").strip()
    if not cleaned_raw:
        return "", []

    lines = [ln.strip() for ln in cleaned_raw.split("\n") if ln.strip()]
    ts_only_re = re.compile(r"^\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?$")
    ts_inline_re = re.compile(r"^\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.+)$")

    snippets: List[Dict[str, Any]] = []
    pending_ts: Optional[str] = None

    for line in lines:
        m_only = ts_only_re.match(line)
        if m_only:
            pending_ts = m_only.group(1)
            continue

        m_inline = ts_inline_re.match(line)
        if m_inline:
            ts_val = m_inline.group(1)
            text_val = re.sub(r"\s+", " ", m_inline.group(2)).strip()
            sec = _timestamp_to_seconds(ts_val)
            snippets.append({
                "text": text_val,
                "start": sec,
                "duration": 0.0,
                "timestamp": format_timestamp(sec),
            })
            pending_ts = None
            continue

        text_val = re.sub(r"\s+", " ", line).strip()
        if pending_ts is not None:
            sec = _timestamp_to_seconds(pending_ts)
            snippets.append({
                "text": text_val,
                "start": sec,
                "duration": 0.0,
                "timestamp": format_timestamp(sec),
            })
            pending_ts = None
        elif snippets:
            snippets[-1]["text"] = f"{snippets[-1]['text']} {text_val}".strip()

    # If timestamps were detected, return parsed snippets
    if snippets and (len(snippets) > 1 or snippets[0]["start"] > 0):
        full_text = " ".join(s["text"] for s in snippets)
        return full_text, snippets

    # Plain prose fallback: split into ~350-char chunks so RAG search remains granular
    single_text = re.sub(r"\s+", " ", cleaned_raw).strip()
    sentences = re.split(r"(?<=[.!?।])\s+", single_text)
    prose_snippets: List[Dict[str, Any]] = []
    buf = []
    buf_len = 0
    for sent in sentences:
        if not sent:
            continue
        buf.append(sent)
        buf_len += len(sent) + 1
        if buf_len >= 350:
            prose_snippets.append({
                "text": " ".join(buf),
                "start": 0.0,
                "duration": 0.0,
                "timestamp": "00:00",
            })
            buf = []
            buf_len = 0
    if buf:
        prose_snippets.append({
            "text": " ".join(buf),
            "start": 0.0,
            "duration": 0.0,
            "timestamp": "00:00",
        })

    return single_text, prose_snippets or [{"text": single_text, "start": 0.0, "duration": 0.0, "timestamp": "00:00"}]


def _build_youtube_api() -> YouTubeTranscriptApi:
    """Initializes YouTubeTranscriptApi with optional YOUTUBE_PROXY_URL if configured."""
    proxy_url = (os.getenv("YOUTUBE_PROXY_URL") or "").strip()
    if proxy_url:
        try:
            from youtube_transcript_api.proxies import GenericProxyConfig

            return YouTubeTranscriptApi(
                proxy_config=GenericProxyConfig(http_url=proxy_url, https_url=proxy_url)
            )
        except Exception:
            pass
    return YouTubeTranscriptApi()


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
        api = _build_youtube_api()
        try:
            transcript_list = api.list(video_id)
            found_transcript = None
            try:
                found_transcript = transcript_list.find_transcript(preferred_languages)
            except NoTranscriptFound:
                for t in transcript_list:
                    found_transcript = t
                    break

            if found_transcript:
                detected_lang = getattr(found_transcript, "language", "en")
                fetched = found_transcript.fetch()
                raw_snippets = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else list(fetched)
        except (IpBlocked, RequestBlocked) as e:
            raise TranscriptFetchError(
                "YouTube temporarily blocked automated caption requests from this IP. "
                "Please paste the transcript manually using the 'Paste Transcript' option below (or configure YOUTUBE_PROXY_URL)."
            ) from e
        except TranscriptsDisabled as e:
            raise TranscriptFetchError(
                "Captions are disabled for this YouTube video. Please paste the transcript manually below if available."
            ) from e
        except VideoUnavailable as e:
            raise TranscriptFetchError(
                "This YouTube video is unavailable or private. Please check the URL."
            ) from e
        except Exception:
            fetched = api.fetch(video_id, languages=preferred_languages)
            raw_snippets = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else list(fetched)
            detected_lang = getattr(fetched, "language", "en")

    except TranscriptFetchError:
        raise
    except (IpBlocked, RequestBlocked) as e:
        raise TranscriptFetchError(
            "YouTube temporarily blocked automated caption requests from this IP. "
            "Please paste the transcript manually using the 'Paste Transcript' option below (or configure YOUTUBE_PROXY_URL)."
        ) from e
    except TranscriptsDisabled as e:
        raise TranscriptFetchError(
            "Captions are disabled for this YouTube video. Please paste the transcript manually below if available."
        ) from e
    except VideoUnavailable as e:
        raise TranscriptFetchError(
            "This YouTube video is unavailable or private. Please check the URL."
        ) from e
    except Exception as e:
        if hasattr(YouTubeTranscriptApi, "get_transcript"):
            raw_snippets = YouTubeTranscriptApi.get_transcript(video_id, languages=preferred_languages)
            detected_lang = "auto"
        else:
            raise TranscriptFetchError(
                f"Could not retrieve captions for this video ({type(e).__name__}). "
                "You can paste the transcript manually using the 'Paste Transcript' option below."
            ) from e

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
