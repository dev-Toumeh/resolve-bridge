# Map animation kit

Build a video's Fusion overlays from one JSON file:

```sh
.venv/bin/python kit/build.py path/to/video.json /tmp/video-build
```

Start a video by copying `configs/gulf_trains.json`. Set `map_package` and `data_dir` paths, frame size, camera scale and track width first. Then add lines with stable keys, display names, source GeoJSON, RGB colour and reveal frames. Add cities with their displayed and Arabic names, line key, longitude/latitude, pop frame and a placement (`side` plus `gap`, or a two-number screen-pixel `offset`), optional box dimensions in screen pixels, leader setting, and label character offset. Add trains with group, car model list, route spec, appear/start/end/hide frames and station anchors `[city_key, frame]`. Set `cleanup` to the path-cleaning thresholds (for example, spur length, loop limits, smoothing, minimum curve radius and maximum shift). Finally define camera beats as `[frame, [target_x,target_y] | null, distance, tilt_degrees, roll_degrees]`; targets are map-plane world coordinates. The builder cleans each configured route GeoJSON into temporary `<line-key>_paths.json` files using the configured cleanup constants.

Build order is tracks, cities, trains, then camera. Inspect the generated groups and outputs in Resolve: confirm line alignment and reveal timing, city dots/labels/leader placement, train direction and station timing, and camera continuity. Resolve is not needed by this offline builder.

The kit includes copies of the generator templates, so a build does not depend on editing or importing the legacy scripts.

## Separate country overlays

Lines/cities without `country` keep the existing Saudi behavior. A line with
`country: "UAE"` builds a separate `uae/tracks.setting` (`UAE_Tracks`, containing
`UAE_Etihad_Rail`) at its own crop and scale. It does not go into `tracks.setting`
or replace Saudi tools. `country_overlays.UAE` specifies `close_distance`,
`sau_reference_distance`, `vertical_fov_degrees`, and a `city_template` path
relative to `data_dir`. The size factor is close/reference distance.

The city template is a native live composition export, not an old generated
city. UAE clones preserve its user-corrected typography, dot Z, native tools,
and camera-roll expressions. Each city gets one scene output; `placement.offset`
is in reference-size pixels. `anchor_file` lets camera-story lookup read a city
anchor from a country build directory; adding anchors does not apply camera keys.

The country build writes `validation.json`: path cleanup, prospective framing,
stroke-width estimates (pinhole and measured homography), label boxes and overlap
checks. The framing is **a calculation, not a rendered UAE camera preview**.
Build to a new output directory to avoid replacing previous generated artifacts.
The existing Saudi live `generators/stroke_tracks/build.lua` must NOT be used to
apply the country output: it replaces Saudi tracks. The delegated UAE third
attempt was applied and saved in `gulf_trains` on 2026-10-26, with numeric
reveal/pop readback and original-graph preservation verified. Its complete
close-up visual layout still needs checking when the UAE camera shot is set;
see the delegated UAE task report. Do not paste again over existing UAE groups.
