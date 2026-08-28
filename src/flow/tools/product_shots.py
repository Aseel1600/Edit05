"""Locked-product shot tools — frozen-subject reveals where only the camera moves.

The failure mode of AI product video is the product itself animating: fabric
flaps, seams migrate, the back print gets redrawn one frame at a time. These
tools make "the object is welded in place" an explicit, one-call operation:

* ``list_shot_presets`` — the canned locked shots (with their camera paths).
* ``apply_shot_preset`` — drop a preset onto the timeline and queue it, lock on,
  opening on a crop of the approved product master so the artwork is literal.
"""

from __future__ import annotations

import base64
import tempfile
from pathlib import Path

from flow.shot_presets import MASTER_START_ZOOM, lock_prompt, presets
from flow.store.frames import seconds_to_frames
from flow.store.media import GenerationStatus, MediaAsset, MediaType
from flow.store.models import Clip, ClipStatus
from flow.tools import result
from flow.tools.context import ToolContext
from flow.tools.registry import tool


def _preset_map() -> dict:
    return {p.key: p for p in presets()}


def local_still(ctx: ToolContext, ref: str) -> Path | None:
    """Resolve a media id or a filesystem path to a readable local image."""
    if not ref:
        return None
    candidate = Path(ref).expanduser()
    if candidate.exists():
        return candidate
    asset = ctx.project.get_media(ref)
    if asset is None or not asset.url:
        return None
    path = Path(asset.url).expanduser()
    return path if path.exists() else None


def start_frame_b64(still: Path) -> str | None:
    """Base64 of the tight crop the locked shot should open on.

    Falls back to the full master still when ffmpeg cannot crop it: pinning
    frame one to the real artwork matters more than the exact opening framing.
    """
    out = Path(tempfile.mkdtemp(prefix="flow_locked_")) / "start.png"
    try:
        from flow.keyframes import crop_master_to_frame

        crop_master_to_frame(still, out, zoom=MASTER_START_ZOOM)
        data = out.read_bytes()
    except (RuntimeError, FileNotFoundError):
        data = still.read_bytes()
    return base64.b64encode(data).decode() if data else None


@tool("list_shot_presets", "List the built-in motion-locked shot presets "
      "(frozen product, camera-only reveal) with their camera paths and prompts.",
      {"preset_key": {"type": "string", "optional": True,
                       "description": "return one preset instead of all"}})
def list_shot_presets(ctx: ToolContext, args: dict) -> dict:
    table = _preset_map()
    if key := args.get("preset_key"):
        preset = table.get(key)
        if preset is None:
            return result.error("not_found",
                                f"no preset {key!r} (known: {', '.join(sorted(table))})")
        return result.ok(preset=preset.storyboard(), camera=preset.camera,
                         negative_prompt=preset.negative_prompt(),
                         duration_s=preset.duration_s)
    return result.ok(presets=[
        {"key": p.key, "title": p.title, "duration_s": p.duration_s,
         "beats": [b.render() for b in p.beats]}
        for p in table.values()
    ])


@tool("apply_shot_preset", "Queue a motion-locked product shot from a preset: the "
      "product stays completely static (no move/rotate/deform/reshape) and only "
      "the camera + lighting travel. Pass master_still_ref (media id or image path) "
      "to open the shot on a crop of the approved product photo, which is what "
      "keeps the artwork exact.",
      {"project_id": "string?",
       "preset_key": {"type": "string", "enum": sorted(_preset_map())},
       "master_still_ref": {"type": "string", "optional": True},
       "duration_s": {"type": "number", "minimum": 2, "maximum": 30,
                      "optional": True},
       "scene_id": {"type": "string", "optional": True,
                    "description": "regenerate this existing scene in place"},
       "narration": {"type": "string", "optional": True}},
      mutating=True, generates=True)
def apply_shot_preset(ctx: ToolContext, args: dict) -> dict:
    preset = _preset_map().get(args["preset_key"])
    if preset is None:
        return result.error("invalid", f"unknown preset {args['preset_key']!r}")

    duration = float(args.get("duration_s") or preset.duration_s)
    p = ctx.project
    still = local_still(ctx, args.get("master_still_ref", ""))

    prompt = lock_prompt(preset.visual_description, camera=preset.camera)
    negatives = preset.negative_prompt()

    if args.get("scene_id"):
        clip = p.get_clip(args["scene_id"])
        if clip is None:
            return result.error("not_found", f"no scene {args['scene_id']}")
    else:
        frames = seconds_to_frames(duration, p.fps)
        clip = Clip(order_index=p.next_order_index(), source_duration_frames=frames,
                    out_frame=frames)
        p.clips.append(clip)

    clip.visual_prompt = prompt
    clip.negative_prompt = negatives
    clip.motion_lock = True
    clip.model = "wan22"
    clip.first_frame_ref = args.get("master_still_ref") or clip.first_frame_ref
    clip.narration_segment = args.get("narration", "") or clip.narration_segment
    clip.status = ClipStatus.generating

    asset = MediaAsset(
        type=MediaType.video, model="wan22", prompt=prompt,
        generation_status=GenerationStatus.generating,
    )
    p.media.append(asset)
    clip.source_media_id = asset.media_id
    asset.used_by = [clip.clip_id]

    first_frame_b64 = start_frame_b64(still) if still else None
    mode = "i2v" if first_frame_b64 else "t2v"

    if ctx.services is not None and hasattr(ctx.services, "generate_video"):
        from flow.agent import jobs
        ctx.store.save(ctx.project)
        jobs.submit_video(
            ctx.services, ctx.store, ctx.project.project_id,
            clip_id=clip.clip_id, media_id=asset.media_id, prompt=prompt,
            mode=mode, duration_s=int(duration), fps=ctx.project.fps,
            negative_prompt=negatives, motion_lock=True,
            first_frame_b64=first_frame_b64,
        )
    return result.ok(summary=f"queued locked shot '{preset.key}' ({mode})",
                     clip_id=clip.clip_id, media_id=asset.media_id,
                     motion_lock=True, opened_on_master=bool(first_frame_b64),
                     camera=preset.camera)
