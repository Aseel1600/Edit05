# Shot pack — "NOTHING" back-print reveal (locked product, camera-only move)

![camera path and lighting rig](locked-product-reveal.svg)

The rule for this shot, in one line: **the T-shirt is a static object. Nothing on
it moves, rotates, deforms, folds, stretches or reshapes. The camera and the
lights are the only moving things in frame.**

The two prompt blocks below are rendered from the code preset, so the doc and the
pipeline can never disagree:

```bash
flow shot-card tshirt_back_reveal          # human-readable shot card
flow shot-card tshirt_back_reveal --json   # prompt + negatives + knobs, pasteable
```

---

## 1. The brief, restated as constraints

| | |
|---|---|
| **Subject** | Black heavyweight cotton tee, back to camera, worn by a seated model who is as frozen as the garment |
| **Artwork** | Shirtless anime swordsman (green waist sash, white bandana, three sheathed katanas), burst of white smoke/grey cloud, distressed white-and-blood-red graffiti wordmark **NOTHING** under the art |
| **Product motion** | **Zero.** No rotation, no sway, no flapping, no wrinkle evolution, no print slide, no letter changes |
| **Camera** | One unbroken slow dolly **straight backward** on the lens axis: starts tight on the print, ends wide on the whole garment |
| **Lighting** | Cinematic low-key; light *travels across* the fabric (that is allowed and it is what makes the shot feel alive) |
| **Length** | 8.0s (or 5s per Flow scene — use the same 0 → 1.0 beat fractions) |
| **Look** | Premium fashion advertisement, realistic luxury product photography |

## 2. Positive prompt (paste as-is)

Rendered straight from `flow.shot_presets.TSHIRT_BACK_REVEAL` by
`scripts/render_shot_doc.py` (a test keeps it in sync — never hand-edit these two
blocks). Never trim the tail: the frozen-object directive and the artwork clause
are the parts that actually hold the shirt still and keep the wordmark spelled
NOTHING.

<!-- BEGIN:positive -->
> a black heavyweight 240gsm cotton t-shirt worn by a seated male model seen from behind,
> completely motionless, back facing the lens, the full back print filling the frame: a
> shirtless anime swordsman with a green waist sash and white bandana and three sheathed
> katanas, burst of white smoke and grey clouds behind him, and a distressed white-and-
> blood-red graffiti wordmark reading NOTHING under the artwork, in a dark empty
> industrial warehouse at dusk, wet polished concrete floor with mirror reflections, tall
> grimy windows high on the back wall, thin volumetric haze in the air, deep black falloff
> at the edges, cinematic low-key product lighting: a hard focused key raking slowly
> across the print from upper left, a cool practical window backlight travelling gradually
> brighter, soft negative fill on the shoulders, a slow specular highlight crawling across
> the wet floor and along the cotton weave; light sweeps across the fabric, the fabric
> never moves, premium fashion advertisement, realistic luxury product photography,
> cinematic colour grade, deep blacks, controlled highlights, 35mm anamorphic, shallow
> depth of field, background softly defocused, camera only (one unbroken slow dolly
> straight backward along the lens axis, constant camera height and angle, no orbit around
> the subject, no pan, no roll, no tilt, no zoom punch, no handheld shake, no rotation of
> the shirt, smooth continuous easing, decelerating to a dead-stop locked hold on the wide
> frame): at 0.00 of the shot: extreme close-up on the printed artwork, the graphic fills
> the entire frame edge to edge, print tack-sharp, fabric texture visible (first frame
> matches the supplied product master exactly); at 0.35 of the shot: close on the upper
> back, print fully readable, shoulder seams just entering frame; at 0.70 of the shot:
> medium shot, whole garment back visible including both sleeves, hem and collar, model
> still frozen; at 1.00 of the shot: wide hero shot, full product and full back design
> completely visible and centred, camera fully stopped (hold perfectly still for the last
> 0.8s), THE PRODUCT IS A COMPLETELY STATIC, FROZEN OBJECT: it does not move, translate,
> rotate, tilt, sway, deform, fold, crease, stretch, shrink or change shape in any way for
> the entire shot. Every seam, stitch, hem, wrinkle and every line of the printed artwork
> stays locked to the exact same geometry and the exact same pixels from the first frame
> to the last. The only things that change are the camera position and the lighting. This
> is a locked-off studio product scan, not a live scene., The back print graphic and its
> lettering are a fixed, perfectly legible artwork: identical linework, identical colours,
> identical letters, no redrawing, no morphing text, no warped or sliding graphics, no
> added or removed details, no flicker on the print.
<!-- END:positive -->

## 3. Negative prompt

<!-- BEGIN:negatives -->
```
garment resizing within frame, print cropping off the hem, model standing up, fabric blowing \
in wind, product moving, product rotating, product drifting, garment swaying, fabric flapping, \
cloth rippling, wrinkles forming, wrinkles changing, fabric stretching, seams shifting, print \
sliding across fabric, graphic warping, logo morphing, text changing letters, misspelled text, \
artwork redrawing, hands touching the garment, person turning around, person moving, head \
turning, camera orbit, camera rotation, camera roll, handheld shake, whip pan, zoom punch, \
cut, scene change, deformation, morphing, melting, extra limbs, flickering
```
<!-- END:negatives -->

## 4. Camera path, in seconds (8s cut)

| time | beat | framing |
|---|---|---|
| 0.00s | **Tight** | print fills the frame edge to edge; first frame = crop of the product master |
| 2.80s | **Close** | upper back, print fully readable, shoulder seams entering |
| 5.60s | **Medium** | whole back visible — both sleeves, hem, collar; model still frozen |
| 7.20s → 8.00s | **Wide hold** | full product + full back design centred, camera fully stopped |

Speed curve: ease out of frame 1, constant slow travel, decelerate to a dead stop,
hold motionless. Never orbit — an orbit is the single most common way these models
decide to *turn the shirt*.

## 5. Lighting (the only other thing allowed to change)

* **Key** — hard, focused, upper-left, raking across the print. It travels slowly
  left → right over the 8s, which reads as premium without touching geometry.
* **Backlight** — cool practical from the high windows, gradually brighter, gives
  the black cotton a separative edge on black background.
* **Negative fill** — flag the shoulder line so the sleeve silhouettes stay crisp.
* **Floor** — specular highlight crawl on wet concrete; reflections move even though
  the product cannot.
* **Haze** — thin volumetric beams from the windows; drifting haze is free motion.
* **Never** — a light that implies fabric motion (no flicker across wrinkles, no
  rippling caustics on the garment itself).

## 6. How to make the artwork literally incapable of changing

Do not let the model *draw* the product at all. Anchor both ends of the shot to the
same approved master still:

1. Take the product master (the exact back-view photo/render of the print).
2. **Start frame** = the master cropped ~2.4× (tight on the print).
3. **End frame** = the master uncropped (wide).
4. Render **I2V** (start frame only) or **FLF2V** (start + end). Because both
   boundaries contain the same pixels, the only plausible interpolation is camera
   travel — the print cannot be redrawn, and neither can the shirt.

In Flow this is automatic: a scene with `motion_lock = true` and `master_still`
set gets its boundary frames cropped from the still instead of generated, and it is
never chained off the previous clip's last frame (that chaining is what makes
product geometry creep between shots).

```python
from flow.shot_presets import TSHIRT_BACK_REVEAL
from flow.schemas import Scene

scene = TSHIRT_BACK_REVEAL.as_scene(1)
scene.master_still = "storage/master_back.png"   # pins frame one to the real print
```

Or through the agent tool (same thing, one call):

```json
{ "name": "apply_shot_preset",
  "arguments": { "preset_key": "tshirt_back_reveal",
                 "master_still_ref": "med_back_master",
                 "duration_s": 8 } }
```

Any hand-written product shot can be locked too:

```json
{ "name": "generate_video",
  "arguments": { "prompt": "a black tee on a concrete plinth, back print to camera",
                 "motion_lock": true,
                 "master_still_ref": "med_back_master",
                 "negative_prompt": "mannequin" } }
```

`motion_lock` folds in the frozen-object directive, merges the motion/deformation
negatives, raises guidance to ≥ 7.0 and switches the shot to i2v on the master crop.
`flow.shot_presets.assert_no_subject_motion` refuses prompt text that asks the
subject to move ("the shirt sways", "model turns") — so a writer pass cannot quietly
break the lock; move the camera or the lights instead.

## 7. Per-model settings

| Model | What to set |
|---|---|
| **Wan 2.2 I2V / FLF2V (this repo's backend)** | `guidance_scale ≥ 7.0`, `negative_prompt` = §3, `num_inference_steps` 30+, one scene = one continuous move (no cuts), 24fps if you can |
| **Veo 3.1 (Flow)** | image-to-video on the master still; "camera movement: slow dolly out" only, keep the "no zoom/no pan" sentence in the prompt |
| **Kling 2.x** | Camera Move → *Zoom out / dolly back* at the lowest intensity; **turn Motion Brush off for the garment** (paint nothing on the shirt), paint only the background/haze if you must |
| **Runway Gen-4 Aleph / Act-Two-free** | Camera controls → dolly out, disable auto subject motion; no "reference image weight" tricks that let it re-render the print |
| **Higgsfield / Luma** | pick the *Dolly Out* camera preset, not "360 orbit" or "bullet time" — those presets rotate the product by definition |
| **Any model** | if there is a motion/magnitude slider, the product's motion budget is **0**; spend all of it on the camera |

## 8. QC checklist (reject the render if any box fails)

- [ ] Print geometry identical on frame 1, mid-clip and last frame (overlay the master at 50% opacity — any ghosting fails)
- [ ] Wordmark reads **NOTHING** with the same letterforms throughout; no morphing glyphs
- [ ] Sleeve hems and collar in the same pixel positions relative to the body
- [ ] No new wrinkles appear, none disappear, none migrate
- [ ] Camera travels on one axis only: no orbit, no roll, no breathing
- [ ] Motion decelerates to a true locked hold at the end (last ~0.8s dead still)
- [ ] Only the light and the haze changed brightness/position
- [ ] Aspect ratio unchanged mid-shot (no sneaky reframe)
