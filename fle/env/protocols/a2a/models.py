"""A2A models for the JSON format used by the Factorio message registry."""

from a2a import types

if not hasattr(types.AgentCard, "model_dump"):
    from a2a.compat.v0_3 import types

AgentCapabilities = types.AgentCapabilities
AgentCard = types.AgentCard
AgentProvider = types.AgentProvider
AgentSkill = types.AgentSkill
Message = types.Message
Part = types.Part
Role = types.Role
