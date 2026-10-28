import copy
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import labels
import frames_server as fs
from test_frames import serve, post

SAMPLE = Path(__file__).parent / 'data/label_read_sample.json'


def sample():
    return json.loads(SAMPLE.read_text())


@pytest.mark.parametrize('point', [[0, 0], [3840, 2160], [1912.9, 1216.6]])
def test_px_world_round_trip(point):
    assert labels.world_to_px(labels.px_to_world(point)) == pytest.approx(point)


def test_drag_roll_matches_lua_screen():
    label = sample()['labels'][2]
    roll = -15.9
    offset = labels.clamp([212, -123])
    shift = labels.shift(label)
    # Lua puts the label origin at station + R(roll) * offset * scale/1000.
    delta = labels.rotate([v * label['scale']/1000 for v in offset], roll)
    world = [a+b for a, b in zip(label['station'], delta)]
    # Fixed box shifts also live in the unrotated label canvas.
    shifted = labels.rotate([v * label['scale']/1000 for v in shift], roll)
    world = [a+b for a, b in zip(world, shifted)]
    box_screen = labels.rotate(world, -roll)
    dot_screen = labels.rotate(label['station'], -roll)
    expected = [(offset[i]+shift[i])*label['scale']/1000 for i in range(2)]
    assert [box_screen[i]-dot_screen[i] for i in range(2)] == pytest.approx(expected)
    assert [(box_screen[i]-dot_screen[i])*1000/label['scale']-shift[i] for i in range(2)] == pytest.approx(offset)


def test_prefill_and_current_box():
    req = labels.prepare(sample(), 'Test')
    doha, _, ghuwaifat, dubai = req['labels']
    assert doha['prefill'] == {'appear': 2876, 'fade': {'on': False, 'frame': None}, 'leader': False, 'shadow': False}
    assert ghuwaifat['prefill'] == {'appear': 1845, 'fade': {'on': True, 'frame': 2000}, 'leader': False, 'shadow': False}
    assert ghuwaifat['current_box_px'] == pytest.approx([9.24163072379, 166.891630459797])
    assert dubai['current_box_px'] == pytest.approx([-70, 17.249999981785])


def test_clamp():
    assert labels.clamp([12, -30]) == [12, -30]
    x, y = labels.clamp([700, -600])
    assert 499 < x < 500 and -300 < y < -299


def test_render_and_crop_margin(tmp_path):
    # Synthetic image verifies the renderer without writing to the live kit.
    source = tmp_path/'map.png'
    Image.new('RGB', (3840, 2160), '#446688').save(source)
    tracks = tmp_path/'tracks'; tracks.mkdir()
    (tracks/'test_paths.json').write_text(json.dumps({'paths': [[[1900, 1200], [2100, 1200]]]}))
    req = labels.prepare(sample(), 'Map')
    req['other_cities'] = [{'station': [0, 0]}]
    output = tmp_path/'crop.png'
    labels.render_map(req, output, source, tracks)
    with Image.open(output) as image:
        assert image.width == 1600 and image.height > 0
    c = req['crop']
    for l in req['labels']:
        x, y = labels.rotate([l['station'][i]-c['center'][i] for i in range(2)], -req['roll'])
        for ox in [-500, 500]:
            for oy in [-300, 300]:
                dx, dy = labels.shift(l)
                assert abs(x+(ox+dx)*l['scale']/1000)+l['box'][0]/2*l['scale']/1000 < c['width']/2
                assert abs(y+(oy+dy)*l['scale']/1000)+l['box'][1]/2*l['scale']/1000 < c['height']/2


def test_storage_png_answer_used_and_cli_get(tmp_path, monkeypatch, capsys):
    server, path, base = serve(tmp_path, monkeypatch)
    monkeypatch.setattr(fs, 'LABELS_DIR', tmp_path/'labels')
    fs.LABELS_DIR.mkdir()
    req = labels.prepare(sample(), 'Cities'); req['id'] = '12345678abcdef00'
    Image.new('RGB', (20, 10)).save(fs.LABELS_DIR/f"{req['id']}.png")
    try:
        created = post(base+'/api/requests', req)
        assert created['kind'] == 'labels' and created['status'] == 'open'
        with urllib.request.urlopen(base+f"/api/labels/{req['id']}/map.png") as response:
            assert response.headers['Content-Type'] == 'image/png'
            assert response.read().startswith(b'\x89PNG\r\n\x1a\n')
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(base+'/api/labels/ffffffff/map.png')
        assert error.value.code == 404
        values = {l['group']: {'offset_px': [25, -50], **l['prefill']} for l in req['labels']}
        bad = copy.deepcopy(values); bad[req['labels'][0]['group']]['offset_px'][0] = 500
        with pytest.raises(urllib.error.HTTPError) as error:
            post(base+f"/api/requests/{req['id']}/answer", {'values': bad})
        assert error.value.code == 400
        answered = post(base+f"/api/requests/{req['id']}/answer", {'values': values})
        assert answered['status'] == 'answered' and answered['answer'] == values
        assert json.loads(path.read_text())['frames'] == []
        labels.main(['--port', str(server.server_port), 'get', req['id']])
        assert json.loads(capsys.readouterr().out) == values
        assert post(base+f"/api/requests/{req['id']}/used", {})['status'] == 'used'
    finally:
        server.shutdown(); server.server_close()


def test_label_notification(monkeypatch):
    calls = []
    monkeypatch.setattr(fs.subprocess, 'run', lambda *a, **k: calls.append(a))
    fs.notify('Cities', 4, 'labels')
    assert 'Claude needs label positions' in calls[0][0][-1]


def test_page_polling_preserves_focus_and_unchanged_state():
    """Exercise the actual polling function with a minimal DOM, without a browser."""
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is needed for the page polling regression check')
    page = (SAMPLE.parents[2]/'page.html').read_text()
    script = page.split('<script>')[1].split('</script>')[0]
    script = script.replace(';refresh();setInterval(refresh,2000);', ';')
    harness = """
let writes=0;
const nodes=new Map();
global.document={activeElement:null,title:'',querySelector:s=>{
 if(!nodes.has(s))nodes.set(s,{addEventListener(){},set innerHTML(v){writes++}});
 return nodes.get(s);
},querySelectorAll:()=>[]};
let state={requests:[],frames:[]};
global.fetch=async()=>({json:async()=>state});
global.setTimeout=()=>{};
"""
    checks = """
(async()=>{
 await refresh();if(!writes)throw Error('initial render missing');
 let initial=writes;await refresh();await refresh(true);if(writes!==initial)throw Error('unchanged redraw');
 state={requests:[],frames:[],revision:1};
 document.activeElement={tagName:'INPUT'};
 await refresh();await refresh(true);if(writes!==initial)throw Error('focused input redraw');
 document.activeElement=null;await refresh();if(writes===initial)throw Error('deferred update lost');
 initial=writes;state.revision=2;dragging=true;
 await refresh();if(writes!==initial)throw Error('redraw during drag');
 dragging=false;await refresh();if(writes===initial)throw Error('drag update lost');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    result = subprocess.run([node], input=harness+script+checks, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_counter_answer_keeps_count_end():
    import frames_server
    req = {"labels": [{"group": "KWT_Counter", "counter": {"end": 2645}}]}
    value = {"offset_px": [10, -5], "appear": 2606, "fade": {"on": True, "frame": 2699}, "leader": False, "count_end": 2650}
    assert frames_server.validate_label_answer(req, {"KWT_Counter": value})["KWT_Counter"]["count_end"] == 2650
    with pytest.raises(ValueError):
        frames_server.validate_label_answer(req, {"KWT_Counter": {**value, "count_end": "2650"}})


def test_page_has_counter_mode():
    page = (Path(__file__).resolve().parents[1] / "page.html").read_text()
    assert "Count starts" in page and "Count ends" in page and "Fade starts" in page
    assert "move ${l.counter?'counter':'label'}" in page
