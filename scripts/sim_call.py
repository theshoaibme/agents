#!/usr/bin/env python3
"""CLI dual-side CallSim harness — text or mic talk.

Usage:
  python sim_call.py --offline
  python sim_call.py --mic --offline          # talk with mic + hear agent (macOS)
  python sim_call.py --mic                    # mic + live Rust agent :8001

Mic needs: ffmpeg (you have it), Microphone permission for Terminal/Cursor,
and STT via GROQ_API_KEY / OPENAI_API_KEY / LLM_API_KEY (Whisper API) or local whisper.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from typing import Optional

sys.path.insert(0, ".")


RE_CONFIRM = re.compile(
    r"(?i)\b(yes|yeah|ok|okay|sure|confirm|ha+|haan|থিক|pathiye|dispatch)\b"
)
RE_CANCEL = re.compile(r"(?i)\b(cancel|na+|no\b|না|বাতিল)\b")
RE_RESCHEDULE = re.compile(r"(?i)\b(reschedule|later|pore|পরে)\b")
RE_WHEN = re.compile(r"(?i)\b(kobe|কবে|when|delivery\s*time)\b")
RE_FEE = re.compile(r"(?i)\b(charge|fee|koto|delivery\s*cost)\b")


def offline_turn(text: str, ctx: dict) -> dict:
    t = text.strip()
    oid, amt, cur, addr, fee = (
        ctx["order_id"],
        ctx["amount"],
        ctx["currency"],
        ctx["address"],
        ctx["delivery_fee"],
    )
    if RE_CANCEL.search(t):
        return {
            "intent": "cancel",
            "disposition": "cancelled",
            "reply": f"Thik ache, order {oid} cancel kore dilam.",
            "used_llm": False,
        }
    if RE_RESCHEDULE.search(t):
        return {
            "intent": "reschedule",
            "disposition": "rescheduled",
            "reply": "Accha, delivery ta reschedule kore rakhchi.",
            "used_llm": False,
        }
    if RE_FEE.search(t):
        return {
            "intent": "faq_fee",
            "disposition": None,
            "reply": f"Delivery charge {fee} {cur}. Confirm kore dibo?",
            "used_llm": False,
        }
    if RE_WHEN.search(t):
        return {
            "intent": "faq_when",
            "disposition": None,
            "reply": "Dhaka r moddhe usually 24–48 hours. Confirm kore pathiye dibo?",
            "used_llm": False,
        }
    if RE_CONFIRM.search(t):
        return {
            "intent": "confirm",
            "disposition": "confirmed",
            "reply": f"Onek dhonnobad! Order {oid} confirm. Total {amt} {cur}, address {addr}.",
            "used_llm": False,
        }
    return {
        "intent": "ambiguous",
        "disposition": None,
        "reply": f"Ektu clear korben? Order {oid}, total {amt} {cur}. Confirm korbo?",
        "used_llm": True,
    }


def _enable_voice_env() -> None:
    os.environ.setdefault("CALL_SIM_VOICE", "1")
    os.environ.setdefault("CALL_SIM_STT", "auto")
    os.environ.setdefault("CALL_SIM_TTS", "say")


def _speak(text: str) -> None:
    from tools.ext.voice_local import speak_text

    r = speak_text(text)
    if not r.get("ok"):
        print(f"(tts skip: {r.get('error')})")


async def _listen(seconds: float) -> str:
    from tools.ext.voice_local import listen_once

    print(f"  🎤 Listening {seconds:.0f}s — speak now…")
    try:
        got = await listen_once(seconds=seconds)
    except Exception as e:
        print(f"  (stt crashed: {e})")
        got = {"ok": False, "error": str(e)}
    if not got.get("ok"):
        print(f"  (stt failed: {got.get('error')} — {got.get('hint') or got.get('tried')})")
        print("  Tip: export GROQ_API_KEY=...  (or OPENAI_API_KEY / LLM_API_KEY)")
        print("  Type instead, empty to skip:")
        typed = input("YOU> ").strip()
        return typed
    text = (got.get("text") or "").strip()
    if not text:
        print("  (empty transcript — type what you said)")
        return input("YOU> ").strip()
    print(f"  📝 Heard: {text}")
    return text


async def _prompt_user(mic: bool, seconds: float) -> Optional[str]:
    """Return utterance, or None to quit."""
    if mic:
        print("Press Enter to talk  |  type text  |  /q quit  |  /hangup end")
        try:
            line = input("READY> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if line in ("/q", "/quit", "exit"):
            return None
        if line == "/hangup":
            return "/hangup"
        if line:
            return line
        return await _listen(seconds)
    try:
        line = input("YOU> ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return None
    if not line or line in ("/q", "/quit", "exit"):
        return None
    return line


async def live_loop(profile: str, phone: str, merchant: str, mic: bool, seconds: float) -> None:
    from tools.ext.call_sim import call_sim_hangup, call_sim_start, call_sim_utter, prefetch_call_context

    pref = await prefetch_call_context(order_id="ORD-1001")
    start = await call_sim_start(
        merchant_name=merchant,
        customer_phone=phone,
        profile_id=profile,
        prefetch=pref.get("prefetch"),
        sim_bypass_window=True,
        language="bn",
    )
    if not start.get("ok") and not start.get("success"):
        print("Failed to start sim:", start)
        print("Hint: cargo run  (port 8001) or use --offline")
        return
    sim_id = start.get("sim_id") or (start.get("data") or {}).get("sim_id")
    opening = start.get("opening") or ""
    print("SIM", sim_id)
    print("AGENT:", opening)
    if mic and opening:
        _speak(str(opening))

    disposition: Optional[str] = None
    while True:
        line = await _prompt_user(mic, seconds)
        if line is None or line == "/hangup":
            break
        turn = await call_sim_utter(sim_id, line)
        data = turn.get("data") or turn
        reply = data.get("agent_reply") or ""
        print(
            f"AGENT [{data.get('intent')}] ({data.get('latency_ms')}ms llm={data.get('used_llm')}): {reply}"
        )
        if mic and reply:
            _speak(str(reply))
        disposition = data.get("disposition") or disposition
        if disposition in ("confirmed", "cancelled", "rescheduled", "escalated"):
            print("DISPOSITION:", disposition)

    hang = await call_sim_hangup(sim_id, disposition=disposition)
    print("HANGUP:", hang.get("data") or hang)


async def offline_loop(merchant: str, mic: bool, seconds: float) -> None:
    ctx = {
        "order_id": "ORD-1001",
        "amount": 2450,
        "currency": "Taka",
        "address": "Mirpur, Dhaka",
        "delivery_fee": 70,
    }
    opening = f"Assalamu Alaikum, {merchant} theke bolchhilam. Shoaib bolchen ki?"
    print(f"AGENT: {opening}")
    if mic:
        print("(mic mode — Enter to talk, or type Banglish/EN)")
        _speak(opening)
    else:
        print("(offline text — /q to quit)")

    while True:
        line = await _prompt_user(mic, seconds)
        if line is None or line == "/hangup":
            break
        r = offline_turn(line, ctx)
        print(f"AGENT [{r['intent']}] llm={r['used_llm']}: {r['reply']}")
        if mic:
            _speak(r["reply"])
        if r["disposition"] in ("confirmed", "cancelled", "rescheduled"):
            print("DISPOSITION:", r["disposition"])


def main() -> None:
    p = argparse.ArgumentParser(description="BMS Calling Agent local CallSim")
    p.add_argument("--offline", action="store_true", help="No HTTP — local intent mirror")
    p.add_argument("--mic", action="store_true", help="Use microphone + speaker (macOS)")
    p.add_argument("--seconds", type=float, default=4.0, help="Mic listen duration per turn")
    p.add_argument("--profile", default="cod_confirm")
    p.add_argument("--phone", default="+8801712345678")
    p.add_argument("--merchant", default="TrendyMart")
    args = p.parse_args()

    if args.mic:
        _enable_voice_env()
        print("Mic device:", os.getenv("CALL_SIM_MIC", "none:0"), "(SoundCore = none:0 usually)")
        print("Allow Microphone for this app if macOS prompts.")

    if args.offline:
        asyncio.run(offline_loop(args.merchant, args.mic, args.seconds))
    else:
        asyncio.run(live_loop(args.profile, args.phone, args.merchant, args.mic, args.seconds))


if __name__ == "__main__":
    main()
