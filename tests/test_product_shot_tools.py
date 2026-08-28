"""Tests for the locked-product agent tools (apply_shot_preset / motion_lock)."""

import flow.tools.all  # noqa: F401 — register all tools
from flow.store.media import MediaAsset, MediaType
from flow.store.project import Project
from flow.store.store import ProjectStore
from flow.tools.context import ToolContext, dispatch


class FakeServices:
    """Stands in for the GPU/TTS services so tools take their real submit path."""

    def generate_video(self, *a, **kw):  # pragma: no cover — jobs are faked
        raise AssertionError("the faked queue must swallow the job")

    def generate_narration(self, *a, **kw):  # pragma: no cover
        raise AssertionError("unused")


def make_ctx(with_services: bool = True) -> ToolContext:
    store = ProjectStore(url="sqlite://")  # in-memory
    project = Project(title="Tee drop")
    store.save(project)
    return ToolContext(project=project, store=store,
                       services=FakeServices() if with_services else None)


def _capture_submissions(monkeypatch) -> list[dict]:
    """Intercept the GPU job queue so tests never touch a real backend."""
    from flow.agent import jobs

    seen: list[dict] = []

    def fake_submit(service, store, project_id, **kw):
        seen.append(kw)

    monkeypatch.setattr(jobs, "submit_video", fake_submit)
    return seen


# --- list_shot_presets ---


def test_list_shot_presets_advertises_the_locked_reveal():
    res = dispatch(make_ctx(), "list_shot_presets", {})
    assert res["ok"] is True
    keys = [p["key"] for p in res["presets"]]
    assert "tshirt_back_reveal" in keys
    one = dispatch(make_ctx(), "list_shot_presets",
                   {"preset_key": "tshirt_back_reveal"})
    assert "COMPLETELY STATIC" in one["preset"]
    assert "product rotating" in one["negative_prompt"]


def test_list_shot_presets_unknown_key_is_an_error():
    res = dispatch(make_ctx(), "list_shot_presets", {"preset_key": "nope"})
    assert res["ok"] is False
    assert res["error"]["code"] == "not_found"


# --- apply_shot_preset ---


def test_apply_shot_preset_queues_a_locked_scene(monkeypatch):
    ctx = make_ctx()
    seen = _capture_submissions(monkeypatch)

    res = dispatch(ctx, "apply_shot_preset",
                   {"preset_key": "tshirt_back_reveal", "duration_s": 6})

    assert res["ok"] is True, res
    assert res["motion_lock"] is True
    assert res["opened_on_master"] is False  # no master still supplied
    assert res["camera"]

    clip = ctx.project.clips[0]
    assert clip.motion_lock is True
    assert "THE PRODUCT IS A COMPLETELY STATIC" in clip.visual_prompt
    assert "wide hero shot" in clip.visual_prompt  # the reveal still ends wide
    assert "fabric flapping" in clip.negative_prompt
    assert clip.source_duration_frames == 6 * ctx.project.fps

    assert len(seen) == 1
    job = seen[0]
    assert job["motion_lock"] is True
    assert job["mode"] == "t2v"
    assert "product moving" in job["negative_prompt"]


def test_apply_shot_preset_opens_on_the_master_still(monkeypatch, tmp_path):
    """A supplied product photo pins frame one, so the print cannot be redrawn."""
    still = tmp_path / "master.png"
    still.write_bytes(b"\x89PNG fake")
    ctx = make_ctx()
    ctx.project.media.append(
        MediaAsset(type=MediaType.image, url=str(still), filename="master.png")
    )
    seen = _capture_submissions(monkeypatch)

    res = dispatch(ctx, "apply_shot_preset",
                   {"preset_key": "tshirt_back_reveal",
                    "master_still_ref": ctx.project.media[0].media_id})

    assert res["ok"] is True
    assert res["opened_on_master"] is True
    job = seen[0]
    assert job["mode"] == "i2v"
    assert job["first_frame_b64"]  # ffmpeg may be absent -> full still is used


def test_apply_shot_preset_without_services_still_plans_the_scene():
    """No GPU wired up? The locked scene is still laid out, lock and all."""
    ctx = make_ctx(with_services=False)
    res = dispatch(ctx, "apply_shot_preset", {"preset_key": "tshirt_back_reveal"})
    assert res["ok"] is True
    clip = ctx.project.clips[0]
    assert clip.motion_lock is True
    assert clip.status.value == "generating"


def test_apply_shot_preset_regenerates_in_place(monkeypatch):
    ctx = make_ctx()
    _capture_submissions(monkeypatch)
    first = dispatch(ctx, "apply_shot_preset", {"preset_key": "tshirt_back_reveal"})
    again = dispatch(ctx, "apply_shot_preset",
                     {"preset_key": "tshirt_back_reveal",
                      "scene_id": first["clip_id"]})
    assert again["ok"] is True
    assert again["clip_id"] == first["clip_id"]
    assert len(ctx.project.clips) == 1


# --- generate_video with the lock ---


def test_generate_video_locks_when_asked(monkeypatch):
    ctx = make_ctx()
    seen = _capture_submissions(monkeypatch)

    res = dispatch(ctx, "generate_video",
                   {"prompt": "a black tee on a concrete plinth", "motion_lock": True,
                    "negative_prompt": "mannequin"})

    assert res["ok"] is True and res["motion_lock"] is True
    clip = ctx.project.clips[0]
    assert clip.motion_lock is True
    assert "does not move" in clip.visual_prompt
    assert "mannequin" in clip.negative_prompt
    assert "graphic warping" in clip.negative_prompt
    assert seen[0]["motion_lock"] is True


def test_generate_video_is_untouched_without_the_lock(monkeypatch):
    ctx = make_ctx()
    seen = _capture_submissions(monkeypatch)

    dispatch(ctx, "generate_video", {"prompt": "a skater kicks down the block"})

    clip = ctx.project.clips[0]
    assert clip.motion_lock is False
    assert clip.visual_prompt == "a skater kicks down the block"  # no lock text
    assert seen[0]["motion_lock"] is False


# --- plan_video can lay out a whole locked spot ---


def test_plan_video_persists_the_lock():
    ctx = make_ctx(with_services=False)
    res = dispatch(ctx, "plan_video", {"scenes": [
        {"prompt": "close on the back print", "motion_lock": True,
         "negative_prompt": "mannequin"},
        {"prompt": "a skater kicks down the block"},
    ]})
    assert res["ok"] is True
    locked, free = ctx.project.clips
    assert locked.motion_lock is True
    assert locked.negative_prompt == "mannequin"
    assert free.motion_lock is False
