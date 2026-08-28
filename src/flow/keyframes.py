"""Keyframe generator — produces boundary images for parallel FLF2V."""

from __future__ import annotations

import base64
from pathlib import Path

import httpx
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn

from flow.config import Config
from flow.schemas import ShotList
from flow.shot_presets import MASTER_START_ZOOM

console = Console()


class KeyframeGenerator:
    """Generates keyframe images at scene boundaries for FLF2V infill."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.backend_url = config.gpu_backend.url

    def generate_keyframes(
        self, shot_list: ShotList, output_dir: Path
    ) -> list[Path]:
        """Produce a keyframe image for each scene boundary.

        For N scenes, produces N+1 keyframes (start and end of each). Motion-
        locked scenes with a product master still get their boundaries *cropped
        out of that still* instead of being re-generated — the artwork in frame
        one is then provably the artwork that was approved, and the model's only
        remaining job is camera travel.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        keyframes: list[Path] = []

        specs = self._build_keyframe_specs(shot_list)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task(
                "Generating keyframes...", total=len(specs)
            )

            for i, spec in enumerate(specs):
                progress.update(
                    task,
                    description=f"Keyframe {i + 1}/{len(specs)}",
                )
                path = output_dir / f"keyframe_{i:04d}.png"
                self.materialize_keyframe(spec, path)
                keyframes.append(path)
                progress.advance(task)

        return keyframes

    def materialize_keyframe(self, spec: dict, output_path: Path) -> Path:
        """Realise one keyframe spec (a master-still crop, or a generated image)."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if spec.get("master_still"):
            return crop_master_to_frame(
                spec["master_still"],
                output_path,
                zoom=spec.get("zoom", 1.0),
                focus_x=spec.get("focus_x", 0.5),
                focus_y=spec.get("focus_y", 0.45),
            )
        self._generate_image(spec["prompt"], output_path)
        return output_path

    def _build_keyframe_specs(self, shot_list: ShotList) -> list[dict]:
        """Boundary frames for every scene, plus the closing frame of the last.

        A locked scene anchored by ``master_still`` yields crop specs (no t2i
        call, no redraw); everything else yields the generated-image prompts the
        pipeline has always used.
        """
        specs: list[dict] = []
        for i, scene in enumerate(shot_list.scenes):
            anchor = scene.master_still if scene.motion_lock else None
            if anchor:
                # Reveal shots open tight on the product and end on the full
                # frame; both come from the same pixels.
                specs.append({
                    "prompt": "",
                    "master_still": anchor,
                    "zoom": MASTER_START_ZOOM if i == 0 else 1.0,
                })
                continue
            prompt = (
                f"{scene.visual_prompt}, "
                f"opening frame, {scene.camera}, "
                f"cinematic still photograph, high quality"
            )
            specs.append({"prompt": prompt})

        if shot_list.scenes:
            last = shot_list.scenes[-1]
            if last.motion_lock and last.master_still:
                specs.append({
                    "prompt": "",
                    "master_still": last.master_still,
                    "zoom": 1.0,
                })
            else:
                specs.append({
                    "prompt": (
                        f"{last.visual_prompt}, "
                        f"closing frame, cinematic still, high quality"
                    )
                })
        return specs

    def _build_keyframe_prompts(self, shot_list: ShotList) -> list[str]:
        """Build prompts for each scene boundary keyframe."""
        prompts: list[str] = []
        for i, scene in enumerate(shot_list.scenes):
            # Start frame of each scene
            prompt = (
                f"{scene.visual_prompt}, "
                f"opening frame, {scene.camera}, "
                f"cinematic still photograph, high quality"
            )
            prompts.append(prompt)

        # Final frame of last scene
        if shot_list.scenes:
            last = shot_list.scenes[-1]
            prompts.append(
                f"{last.visual_prompt}, "
                f"closing frame, cinematic still, high quality"
            )
        return prompts

    def generate_keyframe(self, prompt: str, output_path: Path) -> Path:
        """Generate a single boundary keyframe image (public, scene-level API).

        Lets an interactive caller produce one keyframe at a time (e.g. to pin a
        scene boundary, preview it, or regenerate it) without running the full
        :meth:`generate_keyframes` pass.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        self._generate_image(prompt, output_path)
        return output_path

    def _generate_image(self, prompt: str, output_path: Path) -> None:
        """Generate a single keyframe image via GPU backend."""
        with httpx.Client(timeout=120) as client:
            resp = client.post(
                f"{self.backend_url.rstrip('/')}/generate/t2i",
                json={
                    "prompt": prompt,
                    "resolution": self.config.gpu_backend.resolution,
                },
                headers={
                    "Authorization": (
                        f"Bearer {self.config.gpu_backend.api_key}"
                    )
                },
            )
            resp.raise_for_status()
            result = resp.json()

        image_data = base64.b64decode(result["image_b64"])
        output_path.write_bytes(image_data)


# --------------------------------------------------------------------------
# Master-still derived keyframes (for motion-locked product shots)
# --------------------------------------------------------------------------


def crop_master_to_frame(
    master_still: str | Path,
    output_path: str | Path,
    *,
    zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
    size: tuple[int, int] | None = None,
) -> Path:
    """Crop *master_still* into a generation frame at *zoom*.

    Motion-locked shots must **open on the real artwork**, not on a re-imagined
    copy of it. Cropping the approved product master keeps the print exactly
    itself (a crop is a rescale, not a redraw), which removes the one thing a
    video model will otherwise take liberties with: the graphic on frame one.

    ``focus_x``/``focus_y`` are the normalised centre of the crop in the source
    (0.5/0.5 = dead centre); ``zoom`` of 2.4 means "240% tighter than the full
    still".
    """
    if zoom < 1.0:
        raise ValueError(f"zoom must be >= 1.0 (got {zoom})")
    src, dst = Path(master_still), Path(output_path)
    if not src.exists():
        raise FileNotFoundError(f"no master still at {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    z = f"{zoom:.6f}"
    crop = (
        f"crop='iw/({z})':'ih/({z})'"
        f":'(iw-iw/({z}))*{focus_x:.6f}':'(ih-ih/({z}))*{focus_y:.6f}'"
    )
    tail = f",scale={size[0]}:{size[1]}" if size else ""
    _run_ffmpeg(["-i", str(src), "-vf", f"{crop}{tail}", "-frames:v", "1"], dst)
    return dst


def derive_locked_keyframes(
    master_still: str | Path,
    output_dir: str | Path,
    *,
    start_zoom: float = MASTER_START_ZOOM,
    focus_x: float = 0.5,
    focus_y: float = 0.45,
    size: tuple[int, int] | None = None,
) -> tuple[Path, Path]:
    """Build the first/last keyframes of a locked reveal from one master still.

    Both boundary frames come from the *same* pixels, so the only thing the
    model can interpolate between them is camera travel — the product cannot
    rotate, reshape or re-render because nothing in either boundary frame changed.
    Returns ``(start_frame, end_frame)``.
    """
    out = Path(output_dir)
    start = crop_master_to_frame(
        master_still, out / "locked_start.png",
        zoom=start_zoom, focus_x=focus_x, focus_y=focus_y, size=size,
    )
    end = crop_master_to_frame(
        master_still, out / "locked_end.png",
        zoom=1.0, focus_x=focus_x, focus_y=focus_y, size=size,
    )
    return start, end


def _run_ffmpeg(args: list[str], output_path: Path) -> None:
    """Run an ffmpeg still-extraction job, with a readable error on failure."""
    import shutil
    import subprocess

    if shutil.which("ffmpeg") is None:
        raise RuntimeError(
            "ffmpeg is required to derive keyframes from a product master still"
        )
    proc = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", *args, str(output_path)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed to derive {output_path.name}: {proc.stderr.strip()}")

