"""Schema definitions for Flow pipeline data."""

from __future__ import annotations

from pydantic import BaseModel


class Scene(BaseModel):
    id: int
    duration: int = 5
    visual_prompt: str
    camera: str = ""
    narration_segment: str = ""
    characters: list[str] = []
    # --- motion lock (product photography) ---
    # Freeze the subject: only camera + lighting may move. Implies a stronger
    # prompt directive, motion-suppressing negatives, no cross-scene frame
    # chaining, and a higher guidance scale. See flow.shot_presets.
    motion_lock: bool = False
    negative_prompt: str = ""
    # Master product still used to derive the opening frame by cropping, so the
    # artwork can never be redrawn by the model.
    master_still: str | None = None


class Character(BaseModel):
    description: str
    reference_image: str | None = None


class ShotList(BaseModel):
    title: str
    narration: str
    scenes: list[Scene]
    characters: dict[str, Character] = {}


class GeneratedClip(BaseModel):
    scene_id: int
    path: str
    duration: float
    last_frame_path: str | None = None
