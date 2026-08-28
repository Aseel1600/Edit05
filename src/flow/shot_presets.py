"""Shot presets — reusable, deterministic prompt packs for constraint-critical moves.

A generative video model has no concept of "the product is a static object": if
the prompt even *mentions* a garment, the model will happily start flapping,
re-seaming and re-drawing it mid-shot. For product work that is a hard fail, so
the constraint has to be stated as loudly as the creative idea — in the positive
prompt, in the negative prompt, and in the payload knobs (higher guidance, no
frame chaining) that keep the model from drifting.

This module gives those shots a first-class home:

* :data:`LOCK_DIRECTIVE` / :data:`LOCK_NEGATIVES` — the canonical frozen-subject
  wording, appended and merged for any scene with ``motion_lock=True``.
* :class:`LockedProductShot` — a declarative shot (subject, lighting, camera
  path) that composes itself into exactly the strings the backend should see.
* :func:`assert_no_subject_motion` — a lint that refuses prompt text which asks
  the *subject* to move, so a writer pass can't silently break the lock.
* :data:`TSHIRT_BACK_REVEAL` — the hero apparel reveal: product welded to the
  frame, camera dollying backward to unveil the full back print.

Presets are pure text + data: they never call a GPU, so they are cheap to test
and safe to reuse from the CLI, the agent tools, and the writer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from flow.schemas import Scene

# --------------------------------------------------------------------------
# The lock
# --------------------------------------------------------------------------

#: Appended verbatim to every motion-locked prompt. Deliberately redundant: the
#: subject-vs-camera distinction is the one instruction video models skip.
LOCK_DIRECTIVE = (
    "THE PRODUCT IS A COMPLETELY STATIC, FROZEN OBJECT: it does not move, "
    "translate, rotate, tilt, sway, deform, fold, crease, stretch, shrink or "
    "change shape in any way for the entire shot. Every seam, stitch, hem, "
    "wrinkle and every line of the printed artwork stays locked to the exact "
    "same geometry and the exact same pixels from the first frame to the last. "
    "The only things that change are the camera position and the lighting. "
    "This is a locked-off studio product scan, not a live scene."
)

#: Artwork fidelity clause — a print is where models love to "improve" details.
ARTWORK_LOCK_DIRECTIVE = (
    "The back print graphic and its lettering are a fixed, perfectly legible "
    "artwork: identical linework, identical colours, identical letters, no "
    "redrawing, no morphing text, no warped or sliding graphics, no added or "
    "removed details, no flicker on the print."
)

#: Negatives that suppress subject motion (merged with any user negatives).
LOCK_NEGATIVES: tuple[str, ...] = (
    "product moving",
    "product rotating",
    "product drifting",
    "garment swaying",
    "fabric flapping",
    "cloth rippling",
    "wrinkles forming",
    "wrinkles changing",
    "fabric stretching",
    "seams shifting",
    "print sliding across fabric",
    "graphic warping",
    "logo morphing",
    "text changing letters",
    "misspelled text",
    "artwork redrawing",
    "hands touching the garment",
    "person turning around",
    "person moving",
    "head turning",
    "camera orbit",
    "camera rotation",
    "camera roll",
    "handheld shake",
    "whip pan",
    "zoom punch",
    "cut",
    "scene change",
    "deformation",
    "morphing",
    "melting",
    "extra limbs",
    "flickering",
)

#: Prompt fragments that mean "the subject itself moves" — forbidden in a lock.
#: Anchored at word boundaries so "anamorphic" is not "morphing".
_SUBJECT_MOTION_WORDS = (
    r"turn(?:s|ed|ing)?\b",
    r"rotat\w*",
    r"spin\w*",
    r"sway\w*",
    r"flap\w*",
    r"ripple\w*",
    r"flutter\w*",
    r"billow\w*",
    r"shift\w*",
    r"slide\w*",
    r"walk\w*",
    r"step(?:s|ping)?\b",
    r"gestur\w*",
    r"shrug\w*",
    r"nod(?:s|ding)?\b",
    r"lean(?:s|ing)?\b",
    r"deform\w*",
    r"morph\w*",
    r"warp\w*",
    r"unfurl\w*",
    r"unfold\w*",
    r"blow(?:s|ing)?\b",
    r"breeze\w*",
    r"wind(?:y|ier|iest)?\b",
)

_MOTION_RE = re.compile(
    r"\b(?:" + "|".join(_SUBJECT_MOTION_WORDS) + r")",
    re.IGNORECASE,
)

#: Prohibitions are how a lock is *stated* ("no rotation", "does not warp"), so
#: a negated verb is not a request for motion — strip those before linting.
_NEGATED_RE = re.compile(
    r"\b(?:no|not|never|without|avoid(?:s|ing)?|cannot|can't|zero|free(?:dom)?(?:\s+of)?|"
    r"absent|static|frozen|motionless|locked)\b(?:[\s,':;]+\w[\w'-]*){0,2}",
    re.IGNORECASE,
)

#: Camera-only verbs — allowed, and required for the shot to read as a camera move.
_CAMERA_ONLY_WORDS = (
    "dolly", "pull back", "pull-back", "track back", "crane", "slider",
    "pedestal", "push in", "rack focus", "parallax",
)


def mentions_camera_move(text: str) -> bool:
    """True when *text* actually specifies a camera move.

    A locked product shot with no camera move is a still image — this keeps a
    preset from quietly degenerating into one.
    """
    lowered = text.lower()
    return any(word in lowered for word in _CAMERA_ONLY_WORDS)


class MotionConstraintError(ValueError):
    """Raised when prompt text asks the locked subject itself to move."""


def assert_no_subject_motion(text: str, *, where: str = "prompt") -> str:
    """Reject *text* that contains subject-motion language.

    Returns *text* unchanged when it is clean, so it can be used inline while
    composing. ``camera`` fragments are exempt — a camera may (must) move.
    """
    hits = sorted({m.group(0).lower() for m in _MOTION_RE.finditer(_NEGATED_RE.sub("", text))})
    if hits:
        raise MotionConstraintError(
            f"motion lock violated in {where}: {', '.join(hits)}. The product "
            f"must stay frozen — move the camera or the lights instead."
        )
    return text


def lock_prompt(
    base: str,
    *,
    camera: str = "",
    lock: bool = True,
    artwork_lock: bool = True,
    extras: Sequence[str] = (),
) -> str:
    """Compose the positive prompt a motion-locked scene should send.

    Every fragment is linted for subject-motion language, but prohibitions are
    exempt on purpose: "no orbit, no roll, no rotation of the shirt" is how a
    camera-only brief is written, and it must not trip the check.
    """
    parts = [assert_no_subject_motion(base, where="visual prompt")]
    if camera:
        parts.append(assert_no_subject_motion(camera, where="camera direction"))
    parts.extend(assert_no_subject_motion(e, where="extra") for e in extras)
    if lock:
        parts.append(LOCK_DIRECTIVE)
        if artwork_lock:
            parts.append(ARTWORK_LOCK_DIRECTIVE)
    return ", ".join(p for p in parts if p)


def lock_negative(extra: Iterable[str] = (), *, lock: bool = True) -> str:
    """Merge user negatives with the frozen-subject negatives, de-duplicated."""
    items = [e.strip() for e in extra if e and e.strip()]
    if lock:
        items.extend(LOCK_NEGATIVES)
    seen: dict[str, str] = {}
    for item in items:
        seen.setdefault(item.lower(), item)
    # Preserve the caller's order and casing (their negatives win the merge).
    return ", ".join(seen.values())


#: Guidance for locked shots — high enough that "the product never moves" is
#: obeyed instead of traded away for the model's default sense of life.
LOCKED_GUIDANCE_SCALE = 7.0

#: Crop applied to the product master still to build the opening frame of a
#: pull-back reveal (2.4× tighter than the full still).
MASTER_START_ZOOM = 2.4


def build_scene_prompt(
    visual_prompt: str,
    *,
    camera: str = "",
    motion_lock: bool = False,
    extras: Sequence[str] = (),
) -> str:
    """Compose a scene's generation prompt: visuals, then camera, then the lock."""
    return lock_prompt(
        visual_prompt,
        camera=camera,
        lock=motion_lock,
        artwork_lock=motion_lock,
        extras=extras,
    )


# --------------------------------------------------------------------------
# Declarative shot presets
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class CameraBeat:
    """One timing waypoint of the camera path: ``t`` is normalised 0..1."""

    t: float
    framing: str
    note: str = ""

    def render(self) -> str:
        return f"at {self.t:.2f} of the shot: {self.framing}" + (
            f" ({self.note})" if self.note else ""
        )


@dataclass(frozen=True)
class LockedProductShot:
    """A static-product, camera-only reveal, described once and reused.

    ``subject`` is what is welded to the frame (product + how it is presented),
    ``lighting`` is what may travel, ``beats`` is the camera path. ``visual``
    overrides the composed description when a caller wants full control.
    """

    key: str
    title: str
    subject: str
    environment: str
    lighting: str
    beats: tuple[CameraBeat, ...] = ()
    duration_s: float = 5.0
    look: tuple[str, ...] = (
        "premium fashion advertisement",
        "realistic luxury product photography",
        "shot on 35mm anamorphic, shallow depth of field",
    )
    visual: str = ""
    negatives: tuple[str, ...] = field(default_factory=tuple)
    #: Product master still (path or media id). When set, the opening frame is
    #: *cropped out of this image* rather than re-imagined, so the artwork is
    #: guaranteed byte-for-byte the same print the customer approved.
    master_still: str | None = None
    camera_note: str = (
        "single continuous backward dolly along one straight axis, constant "
        "height, constant orientation, no orbit, no pan, no roll, no zoom punch, "
        "smooth ease-in at the start and a motionless locked hold on the final "
        "frame"
    )
    narration_segment: str = ""

    # -- composition ------------------------------------------------------

    @property
    def camera(self) -> str:
        """The camera path as one instruction line, timing included."""
        if not self.beats:
            return f"camera only: {self.camera_note}"
        beats = "; ".join(b.render() for b in self.beats)
        return f"camera only ({self.camera_note}): {beats}"

    @property
    def visual_description(self) -> str:
        if self.visual:
            return self.visual
        return (
            f"{self.subject}, in {self.environment}, {self.lighting}, "
            + ", ".join(self.look)
        )

    def positive_prompt(self) -> str:
        """Full text prompt — description + camera + the frozen-subject lock."""
        return lock_prompt(self.visual_description, camera=self.camera)

    def negative_prompt(self) -> str:
        return lock_negative(self.negatives)

    def motion_budget(self) -> dict[str, object]:
        """Backend knobs that keep a locked shot locked.

        Higher guidance makes the model obey the "nothing moves" wording rather
        than hallucinate motion; chaining off a previous clip's last frame is
        what makes product geometry creep between scenes, so it is disabled.
        """
        return {
            "guidance_scale": LOCKED_GUIDANCE_SCALE,
            "chain_frames": False,
            "duration": self.duration_s,
            "fps": 24 if self.duration_s > 5 else 16,
        }

    def as_scene(self, scene_id: int = 1) -> Scene:
        """Materialise as a pipeline :class:`~flow.schemas.Scene`.

        Raises :class:`MotionConstraintError` if the shot does not contain an
        actual camera move — the lock only makes sense when something moves.
        """
        camera = self.camera
        if not mentions_camera_move(camera):
            raise MotionConstraintError(
                f"{self.key}: motion-locked shots need an explicit camera move "
                "(dolly / pull-back / crane); otherwise the lock yields a still."
            )
        return Scene(
            id=scene_id,
            duration=int(round(self.duration_s)),
            visual_prompt=self.visual_description,
            camera=camera,
            narration_segment=self.narration_segment,
            motion_lock=True,
            negative_prompt=self.negative_prompt(),
            master_still=self.master_still,
        )

    def storyboard(self) -> str:
        """Human-readable shot card (docs / on-set reference)."""
        lines = [
            f"# {self.title}",
            "",
            f"**Duration:** {self.duration_s:.1f}s · **Motion lock:** on "
            "(product frozen; camera + lights only)",
            "",
            "## Subject (locked, never moves)",
            self.subject,
            "",
            "## Environment",
            self.environment,
            "",
            "## Lighting (moves)",
            self.lighting,
            "",
            "## Camera path",
        ]
        lines += [f"- {b.render()}" for b in self.beats] or ["- (single move)"]
        lines += ["", "## Positive prompt", "```", self.positive_prompt(), "```",
                  "", "## Negative prompt", "```", self.negative_prompt(), "```"]
        return "\n".join(lines)


# --------------------------------------------------------------------------
# The hero preset: black tee back-print reveal
# --------------------------------------------------------------------------

TSHIRT_BACK_REVEAL = LockedProductShot(
    key="tshirt_back_reveal",
    title="Back Print Reveal — Static Product, Pulling Camera",
    subject=(
        "a black heavyweight 240gsm cotton t-shirt worn by a seated male model "
        "seen from behind, completely motionless, back facing the lens, the full "
        "back print filling the frame: a shirtless anime swordsman with a green "
        "waist sash and white bandana and three sheathed katanas, burst of white "
        "smoke and grey clouds behind him, and a distressed white-and-blood-red "
        "graffiti wordmark reading NOTHING under the artwork"
    ),
    environment=(
        "a dark empty industrial warehouse at dusk, wet polished concrete floor "
        "with mirror reflections, tall grimy windows high on the back wall, "
        "thin volumetric haze in the air, deep black falloff at the edges"
    ),
    lighting=(
        "cinematic low-key product lighting: a hard focused key raking slowly "
        "across the print from upper left, a cool practical window backlight "
        "travelling gradually brighter, soft negative fill on the shoulders, "
        "a slow specular highlight crawling across the wet floor and along the "
        "cotton weave; light sweeps across the fabric, the fabric never moves"
    ),
    beats=(
        CameraBeat(
            0.0,
            "extreme close-up on the printed artwork, the graphic fills the "
            "entire frame edge to edge, print tack-sharp, fabric texture visible",
            "first frame matches the supplied product master exactly",
        ),
        CameraBeat(
            0.35,
            "close on the upper back, print fully readable, shoulder seams just "
            "entering frame",
        ),
        CameraBeat(
            0.70,
            "medium shot, whole garment back visible including both sleeves, "
            "hem and collar, model still frozen",
        ),
        CameraBeat(
            1.0,
            "wide hero shot, full product and full back design completely "
            "visible and centred, camera fully stopped",
            "hold perfectly still for the last 0.8s",
        ),
    ),
    duration_s=8.0,
    look=(
        "premium fashion advertisement",
        "realistic luxury product photography",
        "cinematic colour grade, deep blacks, controlled highlights",
        "35mm anamorphic, shallow depth of field, background softly defocused",
    ),
    negatives=(
        "garment resizing within frame",
        "print cropping off the hem",
        "model standing up",
        "fabric blowing in wind",
    ),
    camera_note=(
        "one unbroken slow dolly straight backward along the lens axis, "
        "constant camera height and angle, no orbit around the subject, no pan, "
        "no roll, no tilt, no zoom punch, no handheld shake, no rotation of the "
        "shirt, smooth continuous easing, decelerating to a dead-stop locked "
        "hold on the wide frame"
    ),
    narration_segment="",
)


def scene_for(key: str, scene_id: int = 1) -> Scene:
    """Look up a built-in locked preset by key and return it as a Scene."""
    preset = _PRESETS.get(key)
    if preset is None:
        known = ", ".join(sorted(_PRESETS))
        raise KeyError(f"unknown shot preset {key!r} (known: {known})")
    return preset.as_scene(scene_id)


_PRESETS: dict[str, LockedProductShot] = {
    TSHIRT_BACK_REVEAL.key: TSHIRT_BACK_REVEAL,
}


def presets() -> list[LockedProductShot]:
    """All built-in locked shot presets."""
    return list(_PRESETS.values())
