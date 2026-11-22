"""
Apply PortalChatAgent SessionProfileSnapshot on the agent side.

Closes inventory gaps:
- templates.load_profile wired into live turns (orchestrator ctx)
- reply persona fields injected into prompt context
- voice block (accent/speed/language_policy/transcription) on ctx
- client-owned profile ids honored when present in snapshot
"""

from __future__ import annotations

from typing import Any


def apply_session_profile(ctx: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """Merge snapshot into agent ctx. Safe no-op if snapshot empty."""
    if not snapshot:
        return ctx

    ctx = dict(ctx or {})
    ctx["session_profile"] = snapshot
    ctx["role_scope"] = snapshot.get("role")

    # Spatie effective permissions + enabled slugs from Core (not a second ACL)
    if snapshot.get("permissions") is not None:
        ctx["permissions"] = list(snapshot.get("permissions") or [])
    if snapshot.get("enabled_agent_slugs") is not None:
        ctx["enabled_agent_slugs"] = list(snapshot.get("enabled_agent_slugs") or [])
    if snapshot.get("reply_lang"):
        ctx["reply_lang"] = snapshot.get("reply_lang")
    if snapshot.get("language_policy"):
        ctx["language_policy"] = snapshot.get("language_policy")

    # 1) Templates + overlays
    template = snapshot.get("template") or {}
    profile_id = template.get("profile_id") or "default"
    overlay = template.get("overlay")
    try:
        from templates.loader import load_profile

        ctx["profile"] = load_profile(profile_id, overlay=overlay)
    except Exception as exc:  # pragma: no cover - scaffold resilience
        ctx["profile_error"] = str(exc)
        ctx["profile"] = {"profile_id": profile_id, "overlay": overlay}

    # 2) Reply persona → prompt knobs (runtime consumer)
    persona = snapshot.get("persona") or {}
    ctx["response_style"] = persona.get("response_style") or (ctx.get("profile") or {}).get("response_style")
    ctx["reply_delay_seconds"] = persona.get("reply_delay_seconds")
    ctx["reply_profile"] = persona.get("reply_profile")
    ctx["default_response"] = persona.get("default_response") or ""
    ctx["custom_response"] = persona.get("custom_response") or ""

    # 3) Voice block (TTS gated by client voice_reply_enabled; quality/style from settings)
    voice = snapshot.get("voice") or (ctx.get("profile") or {}).get("voice") or {}
    quality = voice.get("quality") or voice.get("style") or "natural"
    voice_reply = bool(voice.get("voice_reply_enabled", voice.get("enabled", False)))
    ctx["voice"] = {
        "enabled": voice_reply,
        "voice_reply_enabled": voice_reply,
        "quality": quality,
        "style": quality,
        "accent": voice.get("accent") or persona.get("voice_accent") or "bn-BD",
        "speed": float(voice.get("speed", 1.0)),
        "language_policy": voice.get("language_policy") or "match_user",
        "transcription": bool(voice.get("transcription", True)),
        "tts_available": bool(voice.get("tts_available", False)),
    }

    # 4) Language policy hint for detect / reply language
    ctx["language_policy"] = ctx["voice"]["language_policy"]

    # 5) Enabled agents + packs from client assignment / profile
    if snapshot.get("enabled_agent_slugs"):
        ctx["enabled_agent_slugs"] = list(snapshot["enabled_agent_slugs"])
    if snapshot.get("packs"):
        ctx["enabled_packs"] = snapshot["packs"]

    return ctx
