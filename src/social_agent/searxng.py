"""Start and stop SearXNG, the search service that runs in Docker on this computer."""

import secrets
import shutil
import subprocess
import time
from pathlib import Path

import httpx

ADDRESS = "http://127.0.0.1:8890"
IMAGE = "searxng/searxng:2026.12.29-66aa12c6f"  # the version that was tested
NAME = "social-agent-search"
_SETTINGS = """\
use_default_settings:
  engines:
    keep_only: ["google cse", "yahoo"]  # the only two that answered in our test
server:
  secret_key: "{secret}"
  limiter: false
search:
  formats: [html, json]
"""


class SearxngError(Exception):
    pass


def is_running() -> bool:
    try:
        return httpx.get(f"{ADDRESS}/healthz", timeout=3, trust_env=False).is_success
    except httpx.HTTPError:
        return False


def start(folder: Path) -> None:
    """The first start downloads the image."""
    if is_running():
        return
    settings = folder / "searxng" / "settings.yml"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(_SETTINGS.format(secret=secrets.token_hex(32)))
    stop()  # an old one may be left over
    _docker(
        "run", "--detach", "--name", NAME, "--memory", "600m",
        "--publish", f"{ADDRESS.removeprefix('http://')}:8080",  # only from this computer
        "--volume", f"{settings.parent}:/etc/searxng", IMAGE,
    )  # fmt: skip
    for _ in range(60):
        if is_running():
            return
        time.sleep(1)
    raise SearxngError("The search service did not start within a minute")


def stop() -> None:
    _docker("rm", "--force", NAME)


def _docker(*words: str) -> None:
    if not shutil.which("docker"):
        raise SearxngError("Docker is not installed. You can still give links to read.")
    done = subprocess.run(["docker", *words], capture_output=True, text=True, check=False)
    if done.returncode and "No such container" not in done.stderr:
        raise SearxngError(f"Docker said: {done.stderr.strip()[-300:]}")
