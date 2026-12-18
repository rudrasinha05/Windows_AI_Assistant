"""Modular Skills & Integrations Registry for SILVI."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any

from ..security.permissions import PermissionLevel


@dataclass
class SkillEntry:
    id: str
    name: str
    category: str
    description: str
    permission_level: PermissionLevel
    enabled: bool = True
    healthy: bool = True
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["permission_level"] = self.permission_level.value
        return d


class SkillsRegistry:
    """Manages built-in skills, MCP integrations, and provider health checks."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillEntry] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        defaults = [
            SkillEntry("voice_gemini_live", "Gemini Live Voice", "voice", "Real-time speech-to-speech in Hindi, Hinglish, and English", PermissionLevel.CONTROLLED),
            SkillEntry("desktop_computer_use", "Windows Computer Use", "desktop", "Permission-gated window inspection, keyboard/mouse, and file search", PermissionLevel.CONTROLLED),
            SkillEntry("screen_understanding", "Screen Understanding", "multimodal", "Authorized screenshot capture and visual inspection", PermissionLevel.SENSITIVE),
            SkillEntry("project_manager", "Project Manager", "projects", "Multi-project workspace, milestones, and pause/resume controls", PermissionLevel.CONTROLLED),
            SkillEntry("multi_agent_supervisor", "Multi-Agent Orchestrator", "agents", "Durable SQLite task engine with Hermes, Claude Code, Codex, and Ollama", PermissionLevel.CONTROLLED),
            SkillEntry("semantic_memory", "Semantic Memory", "memory", "Project-isolated persistent facts and preferences", PermissionLevel.READ_ONLY),
            SkillEntry("mcp_integrations", "MCP Integrations", "integrations", "Model Context Protocol external tool connectors", PermissionLevel.SENSITIVE),
        ]
        for s in defaults:
            self._skills[s.id] = s

    def list_skills(self) -> list[SkillEntry]:
        return list(self._skills.values())

    def set_enabled(self, skill_id: str, enabled: bool) -> bool:
        if skill_id not in self._skills:
            return False
        self._skills[skill_id].enabled = enabled
        return True

    def health_summary(self) -> dict[str, Any]:
        all_skills = self.list_skills()
        return {
            "total": len(all_skills),
            "enabled": sum(1 for s in all_skills if s.enabled),
            "healthy": sum(1 for s in all_skills if s.healthy),
        }
