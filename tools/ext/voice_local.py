"""Local mic STT / speaker TTS for CallSim testing."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Optional


def voice_enabled() -> bool:
    return os.getenv("CALL_SIM_VOICE", "0") in ("1", "true", "True", "yes")


def stt_backend() -> str:
    return os.getenv("CALL_SIM_STT", "auto").lower()


def tts_backend() -> str:
    return os.getenv("CALL_SIM_TTS", "say").lower()


def mic_device() -> str:
    # avfoundation "video:audio" — audio-only uses none:INDEX
    return os.getenv("CALL_SIM_MIC", "none:0")


def record_microphone(seconds: float = 4.0, out_path: Optional[str] = None, **kwargs: Any) -> dict:
    """Record from default (or CALL_SIM_MIC) macOS mic via ffmpeg."""
    if not shutil.which("ffmpeg"):
        return {"ok": False, "error": "ffmpeg_not_found", "hint": "brew install ffmpeg"}
    seconds = max(1.0, float(seconds))
    out = Path(out_path) if out_path else Path(tempfile.gettempdir()) / "call_sim_mic.wav"
    device = kwargs.get("device") or mic_device()
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "avfoundation",
        "-i",
        device,
        "-t",
        str(seconds),
        "-ac",
        "1",
        "-ar",
        "16000",
        str(out),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=seconds + 15)
        if proc.returncode != 0 or not out.exists() or out.stat().st_size < 100:
            return {
                "ok": False,
                "error": "mic_record_failed",
                "stderr": (proc.stderr or "")[-800:],
                "hint": "Allow Microphone for Terminal/Cursor. List devices: ffmpeg -f avfoundation -list_devices true -i \"\"",
            }
        return {"ok": True, "path": str(out), "seconds": seconds, "device": device}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _wav_duration_s(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return 0.0


def _multipart_body(fields: dict[str, str], file_field: str, file_path: str) -> tuple[bytes, str]:
    """Build multipart/form-data without httpx."""
    boundary = "----BmsCallSimBoundary7MA4YWxkTrZu0gW"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(f"{value}\r\n".encode())
    filename = Path(file_path).name
    raw = Path(file_path).read_bytes()
    chunks.append(f"--{boundary}\r\n".encode())
    chunks.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode()
    )
    chunks.append(b"Content-Type: audio/wav\r\n\r\n")
    chunks.append(raw)
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


async def _transcribe_openai_compatible(audio_path: str) -> dict:
    """POST multipart to OpenAI-style /v1/audio/transcriptions (Groq / OpenAI / gateway)."""
    base = (
        os.getenv("STT_BASE_URL")
        or os.getenv("GROQ_BASE_URL")
        or os.getenv("LLM_BASE_URL")
        or ""
    ).rstrip("/")
    key = (
        os.getenv("STT_API_KEY")
        or os.getenv("GROQ_API_KEY")
        or os.getenv("LLM_API_KEY")
        or os.getenv("OPENAI_API_KEY")
        or os.getenv("AGENTROUTER_API_KEY")
        or ""
    )
    if not key:
        return {"ok": False, "error": "no_stt_api_key"}

    if not base and os.getenv("GROQ_API_KEY"):
        base = "https://api.groq.com/openai"
    if not base:
        base = "https://api.openai.com"
    if base.endswith("/v1"):
        url = f"{base}/audio/transcriptions"
    else:
        url = f"{base}/v1/audio/transcriptions"

    model = os.getenv("STT_MODEL") or os.getenv("WHISPER_MODEL") or "whisper-large-v3-turbo"
    language = os.getenv("CALL_SIM_STT_LANG", "")

    fields = {"model": model, "response_format": "json"}
    if language:
        fields["language"] = language

    try:
        # Prefer httpx when available (agent venv); else stdlib urllib
        try:
            import httpx

            async with httpx.AsyncClient(timeout=90.0) as client:
                with open(audio_path, "rb") as f:
                    files = {"file": (Path(audio_path).name, f, "audio/wav")}
                    headers = {"Authorization": f"Bearer {key}"}
                    r = await client.post(url, headers=headers, data=fields, files=files)
                body_text = r.text
                status = r.status_code
                payload = r.json() if r.content else {}
        except ImportError:
            import json
            import urllib.error
            import urllib.request

            body, content_type = _multipart_body(fields, "file", audio_path)
            req = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": content_type,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=90) as resp:
                    body_text = resp.read().decode("utf-8", errors="replace")
                    status = resp.status
                    payload = json.loads(body_text) if body_text else {}
            except urllib.error.HTTPError as exc:
                body_text = exc.read().decode("utf-8", errors="replace")
                status = exc.code
                payload = {}

        if status >= 400:
            return {"ok": False, "error": f"stt_http_{status}", "body": body_text[:500], "url": url}
        text = (payload.get("text") or "").strip()
        return {"ok": bool(text), "engine": "openai_compatible", "text": text, "model": model, "url": url}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _transcribe_whisper_cli(audio_path: str) -> dict:
    bin_name = shutil.which("whisper") or shutil.which("whisper-cpp")
    if not bin_name:
        return {"ok": False, "error": "whisper_not_installed"}
    path = Path(audio_path)
    try:
        lang = os.getenv("CALL_SIM_STT_LANG", "")
        cmd = [bin_name, str(path), "--model", os.getenv("WHISPER_MODEL", "base"), "--output_format", "txt"]
        if lang:
            cmd.extend(["--language", lang])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, cwd=str(path.parent))
        txt_file = path.with_suffix(".txt")
        text = txt_file.read_text(encoding="utf-8").strip() if txt_file.exists() else (proc.stdout or "").strip()
        return {"ok": bool(text), "engine": "whisper_cli", "text": text}
    except Exception as e:
        return {"ok": False, "error": str(e)}


async def local_stt(audio_path: str, **kwargs: Any) -> dict:
    """Transcribe wav. Backends: auto | whisper | openai | groq."""
    force = bool(kwargs.get("force") or voice_enabled())
    if not force and stt_backend() in ("", "none"):
        return {"ok": False, "error": "voice_stt_disabled", "hint": "Use --mic or CALL_SIM_VOICE=1"}

    path = Path(audio_path)
    if not path.exists():
        return {"ok": False, "error": "audio_missing", "path": audio_path}

    backend = (kwargs.get("backend") or stt_backend() or "auto").lower()
    errors: list[str] = []

    order: list[str]
    if backend in ("auto", "none"):
        order = ["whisper", "openai"]
    elif backend == "groq":
        order = ["openai"]
    else:
        order = [backend]

    for b in order:
        if b == "whisper":
            res = _transcribe_whisper_cli(str(path))
        elif b in ("openai", "groq", "api"):
            res = await _transcribe_openai_compatible(str(path))
        else:
            res = {"ok": False, "error": f"unknown_stt_backend:{b}"}
        if res.get("ok") and res.get("text"):
            return res
        errors.append(f"{b}:{res.get('error')}")

    return {
        "ok": False,
        "error": "stt_unavailable",
        "tried": errors,
        "hint": "Set GROQ_API_KEY or OPENAI_API_KEY / LLM_API_KEY for Whisper API, or brew/pip install whisper",
    }


def speak_text(text: str, **kwargs: Any) -> dict:
    """Play TTS through speakers (macOS say)."""
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "empty_text"}
    backend = (kwargs.get("backend") or tts_backend() or "say").lower()
    if backend in ("", "none"):
        return {"ok": False, "error": "tts_disabled"}

    if backend == "say":
        if not shutil.which("say"):
            return {"ok": False, "error": "say_not_available"}
        voice = kwargs.get("voice") or os.getenv("CALL_SIM_SAY_VOICE", "Samantha")
        # Banglish/BN: Samantha is ok for latin Banglish; override via env
        try:
            proc = subprocess.run(
                ["say", "-v", voice, text],
                capture_output=True,
                text=True,
                timeout=120,
            )
            return {"ok": proc.returncode == 0, "engine": "say", "voice": voice}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"ok": False, "error": f"unknown_tts_backend:{backend}"}


async def local_tts(text: str, out_path: Optional[str] = None, **kwargs: Any) -> dict:
    """Synthesize speech file and/or play aloud when play=True."""
    play = bool(kwargs.get("play", True))
    if play and (tts_backend() == "say" or kwargs.get("backend") == "say"):
        return speak_text(text, **kwargs)

    if not voice_enabled() and not kwargs.get("force"):
        return {"ok": False, "error": "voice_tts_disabled"}

    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "empty_text"}

    backend = tts_backend()
    out = Path(out_path) if out_path else Path(tempfile.gettempdir()) / "call_sim_tts.aiff"

    if backend == "say":
        if not shutil.which("say"):
            return {"ok": False, "error": "say_not_available"}
        try:
            voice = kwargs.get("voice") or os.getenv("CALL_SIM_SAY_VOICE", "Samantha")
            proc = subprocess.run(
                ["say", "-v", voice, "-o", str(out), text],
                capture_output=True,
                text=True,
                timeout=60,
            )
            return {
                "ok": proc.returncode == 0,
                "engine": "say",
                "path": str(out),
                "stderr": (proc.stderr or "")[:500],
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if backend == "piper":
        piper = shutil.which("piper")
        if not piper:
            return {"ok": False, "error": "piper_not_installed"}
        model = os.getenv("PIPER_MODEL", "")
        if not model:
            return {"ok": False, "error": "PIPER_MODEL unset"}
        try:
            wav = out.with_suffix(".wav")
            proc = subprocess.run(
                [piper, "--model", model, "--output_file", str(wav)],
                input=text,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return {"ok": proc.returncode == 0, "engine": "piper", "path": str(wav)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"ok": False, "error": f"unknown_tts_backend:{backend}"}


async def listen_once(seconds: float = 4.0, **kwargs: Any) -> dict:
    """Record mic → STT → return transcript text."""
    rec = record_microphone(seconds=seconds, **kwargs)
    if not rec.get("ok"):
        return rec
    stt = await local_stt(rec["path"], force=True, **kwargs)
    return {
        "ok": bool(stt.get("ok")),
        "text": stt.get("text") or "",
        "audio_path": rec["path"],
        "stt": stt,
        "record": rec,
    }
