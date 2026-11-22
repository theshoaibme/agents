from __future__ import annotations

import os
import shlex
import subprocess
from typing import Any, Optional


def _allowlist() -> set[str]:
    raw = os.getenv("TERMINAL_ALLOWLIST", "echo,ls,pwd,date,uname,cat,wc,head,tail")
    return {c.strip() for c in raw.split(",") if c.strip()}


async def sandbox_exec(
    command: str,
    confirmed: bool = False,
    cwd: Optional[str] = None,
    **kwargs: Any,
) -> dict:
    if not confirmed:
        return {"ok": False, "needs_confirm": True, "action": "sandbox_exec", "command": command}
    if os.getenv("TERMINAL_ENABLED", "0") not in ("1", "true", "True", "yes"):
        return {"ok": False, "error": "terminal_pack_disabled", "hint": "Set TERMINAL_ENABLED=1"}
    parts = shlex.split(command)
    if not parts:
        return {"ok": False, "error": "empty_command"}
    bin_name = parts[0]
    if bin_name not in _allowlist():
        return {"ok": False, "error": "command_not_allowlisted", "bin": bin_name, "allowlist": sorted(_allowlist())}
    timeout = float(os.getenv("TERMINAL_TIMEOUT_SEC", "30"))
    try:
        proc = subprocess.run(
            parts,
            cwd=cwd or os.getenv("TERMINAL_CWD") or None,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": (proc.stdout or "")[:8000],
            "stderr": (proc.stderr or "")[:2000],
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
