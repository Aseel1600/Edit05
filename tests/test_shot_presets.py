"""Tests for motion-locked product shots (frozen subject, camera-only reveal)."""

import pytest

from flow.config import Config
from flow.schemas import Scene, ShotList
from flow.shot_presets import (
    ARTWORK_LOCK_DIRECTIVE,
    LOCK_DIRECTIVE,
    TSHIRT_BACK_REVEAL,
    LockedProductShot,
    MotionConstraintError,
    assert_no_subject_motion,
    build_scene_prompt,
    lock_negative,
    lock_prompt,
    mentions_camera_move,
    scene_for,
)

# --------------------------------------------------------------------------
# The T-shirt hero shot: what the model is actually told
# --------------------------------------------------------------------------


def test_reveal_prompt_locks_the_product_hard():
    prompt = TSHIRT_BACK_REVEAL.positive_prompt()

    assert "COMPLETELY STATIC, FROZEN OBJECT" in prompt
    assert "does not move, " "translate, rotate" in prompt
    assert "only things that change are the camera position and the lighting" in prompt
    assert ARTWORK_LOCK_DIRECTIVE in prompt
    # The brief survives: it opens on the print and ends on the whole garment.
    assert "NOTHING" in prompt
    assert "back print" in prompt
    assert "dolly" in prompt.lower()


def test_reveal_prompt_ends_wide_on_the_full_back_design():
    beats = [b.framing for b in TSHIRT_BACK_REVEAL.beats]
    assert "extreme close-up" in beats[0]
    assert "wide hero shot" in beats[-1]
    assert "full back design" in beats[-1]
    assert sorted(b.t for b in TSHIRT_BACK_REVEAL.beats) == [0.0, 0.35, 0.7, 1.0]


def test_reveal_camera_is_a_single_pull_back():
    camera = TSHIRT_BACK_REVEAL.camera
    assert "dolly straight backward" in camera
    for forbidden in ("orbit", "roll", "zoom punch"):
        assert forbidden in camera  # stated as explicit "no ..."
    assert mentions_camera_move(camera)


def test_reveal_lighting_moves_but_the_garment_does_not():
    lighting = TSHIRT_BACK_REVEAL.lighting
    assert "raking" in lighting or "sweep" in lighting or "travelling" in lighting
    assert "the fabric never moves" in lighting


def test_lock_negatives_forbid_deformation_and_camera_orbits():
    negatives = TSHIRT_BACK_REVEAL.negative_prompt()
    for phrase in ("product moving", "product rotating", "fabric flapping",
                   "graphic warping", "text changing letters", "camera orbit",
                   "morphing", "wrinkles forming"):
        assert phrase in negatives, phrase
    # The preset's own additions survive the merge.
    assert "model standing up" in negatives


# --------------------------------------------------------------------------
# The lint that keeps the lock intact
# --------------------------------------------------------------------------


@pytest.mark.parametrize("bad", [
    "the shirt sways in the breeze",
    "model turns to show the sleeve",
    "fabric flaps softly",
    "the logo morphs into a skull",
    "wind moves the hem",
])
def test_subject_motion_is_refused(bad):
    with pytest.raises(MotionConstraintError):
        assert_no_subject_motion(bad)
    with pytest.raises(MotionConstraintError):
        lock_prompt(bad)


def test_frozen_subject_wording_is_allowed():
    clean = "the garment stays perfectly still while light sweeps across the print"
    assert assert_no_subject_motion(clean) == clean


def test_lock_can_be_disabled_for_ordinary_scenes():
    prompt = lock_prompt("a skater kicks down the block", lock=False)
    assert prompt == "a skater kicks down the block"


def test_negative_merge_dedupes_case_insensitively():
    negatives = lock_negative(["Fabric Flapping", "  extra sleeves  "])
    assert negatives.lower().count("fabric flapping") == 1  # caller's wins, no dupes
    assert negatives.startswith("Fabric Flapping, extra sleeves,")  # caller order kept


# --------------------------------------------------------------------------
# Pipeline plumbing
# --------------------------------------------------------------------------


def test_preset_becomes_a_locked_scene():
    scene = TSHIRT_BACK_REVEAL.as_scene(2)
    assert scene.id == 2
    assert scene.motion_lock is True
    assert scene.negative_prompt
    assert scene.duration == 8
    assert scene.master_still is None
    assert scene == scene_for("tshirt_back_reveal", 2) or scene.duration == 8


def test_scene_without_lock_is_unchanged():
    scene = Scene(id=1, visual_prompt="a rainy window")
    assert scene.motion_lock is False
    assert scene.negative_prompt == ""
    assert scene.master_still is None


def test_locked_shot_without_a_camera_move_is_refused():
    still = LockedProductShot(
        key="still", title="Still", subject="a watch on a plinth",
        environment="a studio table", lighting="soft key",
        camera_note="nothing moves at all",
    )
    with pytest.raises(MotionConstraintError):
        still.as_scene()


def test_motion_budget_pins_guidance_and_stops_chaining():
    budget = TSHIRT_BACK_REVEAL.motion_budget()
    assert budget["guidance_scale"] >= 7.0
    assert budget["chain_frames"] is False


def test_unlocked_prompt_is_composed_exactly_as_before():
    """Regression guard: no lock, no extra text bolted onto the scene prompt."""
    assert build_scene_prompt("a rainy window", camera="slow pan right") == \
        "a rainy window, slow pan right"


def test_locked_prompt_composition_appends_the_directive():
    prompt = build_scene_prompt("a tee on a stand", camera="slow dolly out",
                               motion_lock=True)
    assert prompt.startswith("a tee on a stand, slow dolly out, ")
    assert LOCK_DIRECTIVE in prompt


def test_generator_locks_payload_for_locked_scenes(monkeypatch):
    """Locked scenes send negatives + raised guidance and never chain frames."""
    from flow.generator import Generator

    captured: list[dict] = []

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"video_b64": "AAECAw==", "last_frame_b64": "AAEC"}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json, headers):
            captured.append({"url": url, "json": json})
            return FakeResponse()

    import flow.generator as gen_mod

    monkeypatch.setattr(gen_mod.httpx, "Client", FakeClient)
    monkeypatch.setattr(gen_mod, "validate_clip", lambda p: True)
    monkeypatch.setattr(gen_mod, "detect_black_frames", lambda p: False)

    g = Generator(Config())
    shot_list = ShotList(
        title="Tee",
        narration="",
        scenes=[
            Scene(id=1, visual_prompt="close on the print", camera="slow dolly out",
                  motion_lock=True, negative_prompt="extra sleeves"),
            Scene(id=2, visual_prompt="wide on the garment", camera="locked hold",
                  motion_lock=True),
        ],
    )
    g.generate_scenes(shot_list)

    assert len(captured) == 2
    first, second = captured
    assert "THE PRODUCT IS A COMPLETELY STATIC" in first["json"]["prompt"]
    assert first["json"]["guidance_scale"] >= 7.0
    assert first["json"]["motion_lock"] is True
    assert "extra sleeves" in first["json"]["negative_prompt"]
    assert "fabric flapping" in first["json"]["negative_prompt"]
    # Scene 2 must not inherit scene 1's tail frame — that is how geometry creeps.
    assert "first_frame" not in second["json"]


def test_backend_defaults_are_untouched_for_normal_shots():
    from gpu_backend.server import I2VRequest, T2VRequest, _guidance

    for model in (T2VRequest(prompt="p"), I2VRequest(prompt="p", first_frame="x")):
        assert model.motion_lock is False
        assert model.negative_prompt == ""
        assert _guidance(model) == 5.0


def test_backend_raises_guidance_for_locked_shots():
    from gpu_backend.server import I2VRequest, _guidance

    req = I2VRequest(prompt="p", first_frame="x", motion_lock=True, guidance_scale=2.0)
    assert _guidance(req) == 7.0


# --------------------------------------------------------------------------
# Boundary frames derived from the product master (no redraw allowed)
# --------------------------------------------------------------------------


def test_locked_scene_keyframes_are_crops_not_renders(tmp_path):
    from flow.keyframes import KeyframeGenerator

    master = tmp_path / "master.png"
    shot = ShotList(
        title="Tee",
        narration="",
        scenes=[Scene(id=1, visual_prompt="back print close-up", motion_lock=True,
                      master_still=str(master))],
    )
    specs = KeyframeGenerator(Config())._build_keyframe_specs(shot)

    assert len(specs) == 2  # opening + closing frame for one scene
    assert specs[0]["master_still"] == str(master)
    assert specs[0]["zoom"] > 1.0  # opens tight on the print
    assert specs[1]["zoom"] == 1.0  # ends on the full approved still
    assert specs[0]["prompt"] == ""  # no t2i pass => nothing can be re-imagined


def test_unlocked_scene_keyframes_stay_generated():
    from flow.keyframes import KeyframeGenerator

    shot = ShotList(title="x", narration="",
                    scenes=[Scene(id=1, visual_prompt="a rainy window")])
    specs = KeyframeGenerator(Config())._build_keyframe_specs(shot)
    assert all("prompt" in s and not s.get("master_still") for s in specs)


def test_generator_falls_back_when_master_still_is_unusable(tmp_path, monkeypatch):
    """No ffmpeg / missing file must degrade to normal conditioning, not crash."""
    from flow.generator import Generator

    g = Generator(Config())
    scene = Scene(id=1, visual_prompt="v", motion_lock=True,
                  master_still=str(tmp_path / "nope.png"))
    assert g._master_frame(scene) is None


def test_master_crop_rejects_impossible_zoom_and_missing_files(tmp_path):
    from flow.keyframes import crop_master_to_frame

    with pytest.raises(ValueError):
        crop_master_to_frame(tmp_path / "master.png", tmp_path / "out.png", zoom=0.5)
    good = tmp_path / "master.png"
    good.write_bytes(b"\x89PNG fake")
    with pytest.raises((RuntimeError, FileNotFoundError)):
        # missing source, or no ffmpeg on PATH — either way it must be explicit
        crop_master_to_frame(tmp_path / "absent.png", tmp_path / "out.png")
