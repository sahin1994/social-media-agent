"""Put the parts together, for the command line and for the web app."""

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from social_agent.graph import Agent
from social_agent.model import OllamaModel
from social_agent.profile import load_profile
from social_agent.search import Search, SearxngEngine, TavilyEngine
from social_agent.store import SavedStep, Store
from social_agent.web import open_client

MODEL = "ornith:9b"  # the smallest model that passed the claim test
TESTED = {MODEL, "qwen3.5:latest"}  # these passed it, see docs/claim-test.md


def home() -> Path:
    return Path(os.environ.get("SOCIAL_AGENT_HOME") or Path.home() / ".social-media-agent")


class Kit:
    """What all runs share. Every run gets its own agent, so two can work at the same time."""

    def __init__(self, folder: Path):
        self.folder, self.store = folder, Store(folder / "agent.db")
        self.model_name = os.environ.get("SOCIAL_AGENT_MODEL") or MODEL
        self.is_tested = self.model_name in TESTED
        engines: list[Any] = [
            SearxngEngine("Google", "google cse"),
            SearxngEngine("Yahoo", "yahoo"),
        ]
        if key := os.environ.get("TAVILY_API_KEY"):
            engines.append(TavilyEngine(key))
        self.search = Search(self.store, engines)
        self._web = open_client()
        self._model_client = httpx.Client(timeout=httpx.Timeout(180, connect=5), trust_env=False)

    def agent(self, on_step: Callable[[SavedStep], None] | None = None) -> Agent:
        """The profile is read again each time, so a new private name counts at once."""
        profile = load_profile(self.folder / "profile.json")
        self.search.private_names = profile.never_mention
        return Agent(self.store, self._model(), self.search, self._web, profile, on_step)

    def model_problem(self) -> str:
        return self._model().problem()

    def _model(self) -> OllamaModel:
        return OllamaModel(self.model_name, client=self._model_client)
