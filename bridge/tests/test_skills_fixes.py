import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'bridge'))
import claude_bridge_client as client


def test_lua_skills_fixes():
    result = subprocess.run(['luajit', str(ROOT/'bridge/tests/skills_fixes_fake.lua'), str(ROOT/'bridge/claude_bridge.lua')], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_new_client_ops(monkeypatch):
    monkeypatch.setattr(client, 'call', lambda op, args, timeout: (op, args))
    assert client.timeline_use('Test') == ('timeline_use', {'name': 'Test'})
    assert client.keys('Inner', 'S1_') == ('keys', {'item': 'Inner', 'prefix': 'S1_'})


@pytest.mark.parametrize('out_override', [False, True])
def test_voice_output_folder(tmp_path, monkeypatch, out_override):
    spec = importlib.util.spec_from_file_location('voice_timing_test', ROOT/'bridge/tools/voice_timing.py')
    voice = importlib.util.module_from_spec(spec); spec.loader.exec_module(voice)
    audio = tmp_path/'audio'/'voice.wav'; audio.parent.mkdir()
    clips = tmp_path/'clips.json'; clips.write_text(__import__('json').dumps([{'file': str(audio)}]))
    output = tmp_path/'result' if out_override else audio.parent
    argv = ['voice_timing', str(audio), str(clips), '--fps', '24']
    if out_override: argv += ['--out', str(output)]
    monkeypatch.setattr(sys, 'argv', argv)
    monkeypatch.setattr(voice, 'transcribe', lambda *args: [])
    voice.main()
    assert (output/'voice_timing.json').read_text() == '[]\n'
    assert (output/'voice_timing.csv').exists()


def test_pack_pixel_metrics(tmp_path):
    from PIL import Image
    before, after = tmp_path/'a.png', tmp_path/'b.png'
    im = Image.new('RGB', (10, 10)); im.save(before)
    im.putpixel((3,4), (1,0,0)); im.save(after)
    result = client.compare_pack_stills(before, after)
    assert result['percent_differing_pixels'] == 1
    assert result['bbox'] == [3,4,4,5]


def test_pack_canonical_suffix(monkeypatch):
    monkeypatch.setattr(client, 'call', lambda *args: pytest.fail('must refuse before access'))
    with pytest.raises(ValueError, match='named explicitly'):
        client.pack_section('', 0, 10, 'section')
    with pytest.raises(ValueError, match='named explicitly'):
        client.pack_section(None, 0, 10, 'section')


def test_check_comp_2d_and_3d():
    script = ROOT.parent/'skills/resolve-bridge/assets/check_comp.lua'
    result = subprocess.run(['luajit', str(ROOT/'bridge/tests/check_comp_fake.lua'), str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_voice_maps_only_matching_source_splits_and_speed(tmp_path):
    spec = importlib.util.spec_from_file_location('voice_source_test', ROOT/'bridge/tools/voice_timing.py')
    voice = importlib.util.module_from_spec(spec); spec.loader.exec_module(voice)
    source = tmp_path/'voice.wav'
    link = tmp_path/'alias.wav'; link.symlink_to(source)
    def clip(file, start, end, ss, se):
        return dict(file=str(file), start=start, end=end, sourceStart=ss, sourceEnd=se)
    clips = [clip(source, 100, 124, 0, 24), clip(link, 200, 248, 24, 48),
             clip(tmp_path/'other'/'voice.wav', 900, 924, 0, 24),
             dict(start=999, end=1023, sourceStart=0, sourceEnd=24)]
    words = [dict(word='split', start=.5, end=1.5)]
    assert voice.map_words(words, clips, source, 24) == [
        dict(word='split', start_frame=112, end_frame=124),
        dict(word='split', start_frame=200, end_frame=224)]
    assert voice.map_words(words, clips, tmp_path/'missing.wav', 24) == []
    # 60 fps timeline: same words land at 60 fps frames
    clips60 = [clip(source, 100, 160, 0, 60)]
    assert voice.map_words(words, clips60, source, 60) == [dict(word='split', start_frame=130, end_frame=160)]


def test_python_flattens_args_before_guard_and_keeps_legacy(monkeypatch, tmp_path):
    captured = []
    monkeypatch.setattr(client, 'backup', lambda _: None)
    monkeypatch.setattr(client, 'studio', lambda: object())
    monkeypatch.setattr(client, 'SNAPS', tmp_path)
    monkeypatch.setattr(client, 'direct_call', lambda fu, op, args, timeout: captured.append(args) or {'ok': True})
    original = {'run': 'return ctx.args.X', 'X': 0, 'args': {'X': 42}}
    client.call('fusion_run', original, 1)
    assert captured[0]['X'] == captured[0]['args']['X'] == 42
    assert original['X'] == 0
    with pytest.raises(ValueError, match='must be a dict'):
        client.call('fusion_run', {'run': 'return 1', 'args': []}, 1)
    # args can't replace the call's own code, so native node calls can't slip in that way
    with pytest.raises(ValueError, match='run is reserved'):
        client.call('fusion_run', {'run': 'return 1', 'args': {'run': "ctx.comp:AddTool('Blur')"}}, 1)
    with pytest.raises(ValueError, match='native node changes'):
        client.call('fusion_run', {'run': "ctx.comp:AddTool('Blur')"}, 1)


def test_pack_summary_order_and_brief():
    result = dict(items=['large'], status='packed', warnings=['check'],
                  still_comparison=[{'frame': 10, 'match': True}], verified=True, manifest='full.json')
    full = client.pack_section_summary(result)
    assert list(full)[:3] == ['status', 'warnings', 'still_comparison']
    assert full == result
    brief = client.pack_section_summary(result, True)
    assert 'items' not in brief and brief['manifest'] == 'full.json'
    assert brief['still_comparison'] == result['still_comparison']
    assert client.pack_section_summary({'status': 'refused', 'refused': ['locked'], 'items': []}, True) == {
        'status': 'refused', 'refused': ['locked']}
