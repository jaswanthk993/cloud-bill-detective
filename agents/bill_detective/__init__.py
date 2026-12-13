"""Export root_agent lazily for `adk web agents` without requiring ADK during offline tool tests."""

from __future__ import annotations

from typing import Any

__all__ = ["agent", "root_agent"]


def __getattr__(name: str) -> Any:
    if name in ("agent", "root_agent"):
        from . import agent as agent_module

        return agent_module if name == "agent" else agent_module.root_agent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
