from __future__ import annotations

import platform
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

from bridge.config_loader import BridgeConfig


@dataclass
class SandboxResult:
    ok: bool
    provider: str
    detail: str
    stdout: str = ""


class SandboxProvider:
    name = "base"

    def status(self) -> SandboxResult:
        raise NotImplementedError

    def run(self, command: list[str], cwd: str | None = None) -> SandboxResult:
        raise NotImplementedError


class LocalSandbox(SandboxProvider):
    name = "local"

    def status(self) -> SandboxResult:
        return SandboxResult(True, self.name, "process-local (jam default on macOS)")

    def run(self, command: list[str], cwd: str | None = None) -> SandboxResult:
        try:
            proc = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=60)
            return SandboxResult(
                proc.returncode == 0,
                self.name,
                "completed",
                stdout=(proc.stdout or "") + (proc.stderr or ""),
            )
        except Exception as e:
            return SandboxResult(False, self.name, str(e))


class DockerSandbox(SandboxProvider):
    name = "docker"

    def __init__(self, image: str):
        self.image = image

    def status(self) -> SandboxResult:
        if not shutil.which("docker"):
            return SandboxResult(False, self.name, "docker binary not found")
        return SandboxResult(True, self.name, f"image={self.image}")

    def run(self, command: list[str], cwd: str | None = None) -> SandboxResult:
        if not shutil.which("docker"):
            return SandboxResult(False, self.name, "docker not available")
        cmd = ["docker", "run", "--rm", "--network", "none", self.image, *command]
        return LocalSandbox().run(cmd)


class GVisorSandbox(SandboxProvider):
    name = "gvisor"

    def status(self) -> SandboxResult:
        if platform.system().lower() != "linux":
            return SandboxResult(False, self.name, "requires Linux")
        if not shutil.which("runsc"):
            return SandboxResult(False, self.name, "runsc not installed")
        return SandboxResult(True, self.name, "gVisor available")

    def run(self, command: list[str], cwd: str | None = None) -> SandboxResult:
        st = self.status()
        if not st.ok:
            return st
        return SandboxResult(False, self.name, "wire docker+runsc in prod; stub in jam")


class FirecrackerSandbox(SandboxProvider):
    name = "firecracker"

    def status(self) -> SandboxResult:
        if platform.system().lower() != "linux":
            return SandboxResult(False, self.name, "requires Linux+KVM")
        if not shutil.which("firecracker"):
            return SandboxResult(False, self.name, "firecracker not installed")
        return SandboxResult(True, self.name, "Firecracker available")

    def run(self, command: list[str], cwd: str | None = None) -> SandboxResult:
        st = self.status()
        if not st.ok:
            return st
        return SandboxResult(False, self.name, "microVM exec stub in jam")


def get_sandbox(cfg: BridgeConfig) -> SandboxProvider:
    name = (
        cfg.settings.get("sandbox", {}).get("provider")
        or cfg.sandbox.get("default_provider")
        or "local"
    )
    providers = cfg.sandbox.get("providers", {})
    if name == "docker":
        image = providers.get("docker", {}).get("image", "mcr.microsoft.com/playwright:v1.48.0-jammy")
        return DockerSandbox(image)
    if name == "gvisor":
        return GVisorSandbox()
    if name == "firecracker":
        return FirecrackerSandbox()
    return LocalSandbox()
