from codekg.agent.tasks.cross_plane import build_cross_plane_prompt
from codekg.agent.tasks.implicit import build_implicit_prompt
from codekg.agent.tasks.subsystems import build_subsystems_prompt

TASK_BUILDERS = {
    "subsystems": build_subsystems_prompt,
    "cross_plane": build_cross_plane_prompt,
    "implicit": build_implicit_prompt,
}

__all__ = [
    "TASK_BUILDERS",
    "build_cross_plane_prompt",
    "build_implicit_prompt",
    "build_subsystems_prompt",
]
