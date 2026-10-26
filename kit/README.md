# Map animation kit

Build a video's Fusion overlays from one JSON file:

```sh
.venv/bin/python kit/build.py path/to/video.json /tmp/video-build
```

Start a video by copying `configs/gulf_trains.json`. Set `map_package` and `data_dir` paths, frame size, camera scale and track width first. Then add lines with stable keys, display names, source GeoJSON, RGB colour and reveal frames. Add cities with their displayed and Arabic names, line key, longitude/latitude, pop frame and a placement (`side` plus `gap`, or a two-number screen-pixel `offset`), optional box dimensions in screen pixels, leader setting, and label character offset. Add trains with group, car model list, route spec, appear/start/end/hide frames and station anchors `[city_key, frame]`. Set `cleanup` to the path-cleaning thresholds (for example, spur length, loop limits, smoothing, minimum curve radius and maximum shift). Finally define camera beats as `[frame, [target_x,target_y] | null, distance, tilt_degrees, roll_degrees]`; targets are map-plane world coordinates. The builder cleans each configured route GeoJSON into temporary `<line-key>_paths.json` files using the configured cleanup constants.

Build order is tracks, cities, trains, then camera. Inspect the generated groups and outputs in Resolve: confirm line alignment and reveal timing, city dots/labels/leader placement, train direction and station timing, and camera continuity. Resolve is not needed by this offline builder.

The kit includes copies of the generator templates, so a build does not depend on editing or importing the legacy scripts.
