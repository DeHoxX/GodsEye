"""Pluggable detection analytics modules for Milestone (e)."""

from app.modules.base import DetectionModule, ModuleContext
from app.modules.registry import ModuleRegistry

__all__ = ["DetectionModule", "ModuleContext", "ModuleRegistry"]
