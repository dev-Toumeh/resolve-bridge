---
name: map-camera-moves
description: Designing and keying the 3D camera for map animations in DaVinci Resolve Fusion (the user's style, measured from their own videos). Use when planning or changing camera moves for a map video, turning a voice-over into camera beats, keying Camera3D, or checking whether a camera feels continuous and energetic enough. Version 1 (2026-10-26); the user refines it.
---

# Map camera moves (v1)

The user's most time-consuming job is camera movement; this skill exists so Claude (and Codex)
can produce a first camera the user only needs to touch up. Everything here was measured from the
user's own projects (Resolve `الكويت`, `pakistan`) and their finished video, or learned from their
feedback on gulf_trains (2026-10-25/26).

## 1. The style in one paragraph

Always moving, never parked. A slow drift, then a big quick move to the next subject, framed
completely differently: region-wide, then a city close-up, then wide again, every 2-4 seconds.
The map rolls (±15-40°) between beats. Keys flow *through* each other (Fusion's Smooth), so the
camera keeps moving through every key; only deliberate holds and the very start and end are flat.

**Never an empty map (user, 2026-10-26):** something must always be happening. If no line, train,
label or graphic is animating in a stretch, either build something for it (a sticker, a number,
a pop-up graphic tied to the voice-over) or give the camera a bold move there. Check every gap
between animations, not only the beats.

## 2. Targets (measured; check every camera against them)

| What | Target | Source |
| --- | --- | --- |
| Distance range | close **0.5-0.66** on subjects, wide **3.5-5.3** on overviews | Kuwait/Pakistan keys |
| Beat spacing | a key every **30-110 frames** (24 fps) | Kuwait/Pakistan keys |
| Roll (Rotate Z) | ±15-40° between beats, slow drift (≈0.1°/frame typical) | Kuwait/Pakistan |
| Tilt | small (0-15°), now and then more for drama | Kuwait/Pakistan |
| Keys | flow through (slope = next − previous); flat only for holds and ends | Kuwait: 26 of 34 distance keys flow through |
| Motion of the finished video (optical flow, 2160 wide) | median ≈5 px/frame, 90% ≈24, bursts >40 in ≈5% of frames, **still: ≈1% of frames under 1 px, ≈8% under 2 px** | user's `full-video.mp4` |
| Reference (what they learned from) | median 2.9, still 21% | `videoplayback.mp4` |

## 3. The rig

`Camera3D1` with **Use Target on**: the target sits on the subject; the camera is placed south of it
for tilt: `P = T + d·(0, −sin tilt, cos tilt)`; **Rotate Z still works with Use Target** (roll);
a roll equal to a line's heading (degrees counter-clockwise from north) makes it run up the frame.
Rotate X/Y stay 0. Labels and stickers turn with the roll so they stay upright (their Rotate Z =
camera roll, position orbited around their station; never a Transform3D pivot: it moves the plane).

## 4. From voice-over to beats

1. List the story moments with frames: **ask the user for word timings** (they answer fast), or use
   `bridge/tools/voice_timing.py` for many words.
2. Give each moment a **shot**:

| Shot | Distance | Use for |
| --- | --- | --- |
| `wide` | 3.0-3.7 | the region, the start, "how does X look?" |
| `reveal` | 2.8-3.0 | a whole line or network right after it draws |
| `medium` | 1.0-1.6 | a line drawing, a country |
| `close` | 0.55-0.7 | a train on a station, a sticker, a port as it is named |
| `follow` | 0.7-0.8 | riding with a train: target on the train at its stations |
| `whip` | 1.5-1.8 | a fast travel between two far subjects (the biggest burst) |
| `drift` | ±5% of the last | the slow part before a punch (keeps it moving) |

3. Rhythm: **drift, then punch** (20-30 frames for a big change), arrive a few frames *before*
   the word. Never two holds in a row; if two beats share a target, change distance or roll.
4. Roll: one slow drift through a section (e.g. 20→28° along a north-west line), not a new
   angle per key; swing it on whips.
5. Close shots: put the target between the subject and its label so both are in frame.

## 5. Build and check (gulf_trains tools, `~/edit-projects/resolve-bridge`)

- Beats live in the video config (`kit/configs/<video>.json` → `camera.beats`:
  `[frame, [target x, y] | null, distance, tilt, roll]`, `null` = the user's own framing).
- `kit/build.py <config> <outdir>` → `camera.lua_table`; key it with
  `generators/stroke_tracks/build_camera.lua` through the `fusion_run` MCP tool.
- Check in Resolve, never only in the model: read every frame back and find the largest one-frame
  step (a jump shows as one spike; a designed punch as a smooth rise and fall), the minimum camera
  height, then stills at each beat (`stills` MCP tool) for framing and labels at the edges.
- Planned v1 helpers: `kit/camera_story.py` (story moments → beats) and `kit/camera_check.py`
  (targets above, offline).

## 6. Pitfalls we hit (each cost a round)

- `spline:SetKeyFrames` from a script takes handles **relative** to the key; absolute ones made every
  segment bulge and snap ("jumping between the points").
- Holds and flat handles at turning points read as stops/cuts; a global cubic spline rounds a
  reversal into a fast U-turn at section changes. Use flow-through keys and avoid reversing at speed.
- Rolling with every small bend of a line zig-zags; measure a line's direction over a long stretch.
- Labels at frame edges on close shots; check stills.
- The camera the renderer uses may not be the one you think (gulf_trains renders through `Camera3D1`,
  not `Map_3D_Camera`); read `Renderer3D.CameraSelector`.
- Add depth of field only at the very end, before rendering (user's choice).

## 7. Updating this skill

The user refines it. When they correct a camera, add the rule here with the number behind it
(measure their keys or video, as in section 2) and the date.

## 8. Tools

Turn a timed story into `[frame, target, distance, tilt, roll]` camera beats with
`python kit/camera_story.py kit/configs/<video>.json --story story.json`. The
shot names use the table in section 4; optional per-moment distance, tilt, roll,
and offset values override the defaults. `--write` stores both the beats and
story in the config's `camera` section.

Example story:

```json
[
  {"frame": 0, "shot": "wide", "subject": {"region": [[-0.4, -0.2], [0.3, 0.25]]}},
  {"frame": 120, "shot": "close", "subject": {"city": "riyadh"}}
]
```

Check the planned camera with
`python kit/camera_check.py kit/configs/<video>.json --from 0 --to 785`.
Add `--video rendered.mp4` to compare sampled optical flow from the render.
The report checks distance, key spacing, motion, roll speed, camera height,
and pan reversals against the measured targets above.

## 9. Whole-video first pass that the user liked (syria-railway, 2026-11-23, "amazing")

Script: `~/edit-projects/map-generator/naseem-local/syria-railway/camera/mkcam.py` (vertical 2160x3840, 60 fps, 6207 frames).
- Word times for every place name first (Whisper per clip), then one beat per name, arriving about 5-15 frames
  before the word; a pull-back or whip between sections. 70 beats, 40-175 frames apart at 60 fps.
- Beat = [frame, target, distance, tilt, roll]. Position, target, distance and roll are one Hermite curve each:
  slopes flow through the keys, limited to 2x the smaller neighbouring slope and 0 at turning points, so
  there is no overshoot. Follow shots take their target from the train's own position at that frame.
- Check offline before keying: project every city at its pop frame (dot AND label inside the frame), screen
  speed median/p90/max with the worst frames, share of still frames. Speed targets in section 2 are per 24 fps
  frame: divide by 2.5 at 60 fps. The first pass was too fast; pulling back (x1.45 close, x1.15 medium) fixed most
  of it and kept the map sharper. Final: median 4.5 px/frame, 3.5% still.
- Check the camera's static Rotate X/Y are 0 (a viewer drag had left Y at 6.3: every shot swung sideways), and
  refuse to overwrite user keys without looking at them first.
- `c:BezierSpline({})` on an unkeyed input leaves a stray key at the playhead; run SetKeyFrames(k, true) a second time
  and compare the live curve with the plan.
- The user then asked for closer zooms (2026-11-23): train shots at distance 1.5-2.0 with a beat every 35-50 frames aimed at the
  train (it stays centred); fast-named cities stay wider. Distances here: visible width = 0.191 x distance (map 1.333 wide).
