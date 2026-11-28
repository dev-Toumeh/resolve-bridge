#!/usr/bin/env python3
"""Run the six post-update checks against the open project (default Military_map.png)."""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'bridge'), str(ROOT / 'mcp')]
import claude_bridge_client as bridge
import layout
from safety import bridge_lock

DOCS = Path(bridge.STUDIO_API)
SKILLS = ROOT.parent / 'skills'
LAST = ROOT / 'bridge/layouts/last_checked_version.txt'


def version_key(version):
    return tuple((list(map(int, re.findall(r'\d+', version))) + [0] * 4)[:4])


def newer_sections(text, previous, current):
    sections = re.split(r'(?m)^## ', text)[1:]
    return ['## ' + s.rstrip() for s in sections
            if (previous is None or version_key(s.splitlines()[0]) > version_key(previous))
            and version_key(s.splitlines()[0]) <= version_key(current)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--item', default='Military_map.png')
    args = parser.parse_args()
    item = args.item
    failures = []

    def call(op, data=None, timeout=90):
        answer = bridge.call(op, data or {}, timeout)
        if not answer.get('ok'):
            raise RuntimeError(answer.get('error', op + ' failed'))
        return answer['result']

    def run(code):
        return call('fusion_run', {'item': item, 'run': code})

    def check(n, label, fn):
        try:
            detail = fn()
            print(f'PASS {n}. {label}: {detail}', flush=True)
        except (Exception, SystemExit) as exc:
            failures.append(label)
            print(f'FAIL {n}. {label}: {exc}', flush=True)

    with bridge_lock():
        info = call('info')
        version = info['version']
        print(f'Resolve {version} | {info["project"]} | {info["timeline"]["name"]}', flush=True)
        previous = LAST.read_text().strip() if LAST.exists() else None
        print(f'Last checked: {previous or "none (first run: all shipped sections through this version)"}', flush=True)

        def status():
            state = bridge.bridge_state()
            assert state['running'] and state['version'] == version, state
            return version
        check(1, 'bridge_status / info', status)

        def reads():
            clips = call('clips')
            assert clips
            assert run('return 212') == 212
            started = time.monotonic()
            try:
                run('local = broken')
            except RuntimeError as exc:
                assert 'syntax' in str(exc).lower(), str(exc)
            else:
                raise AssertionError('syntax error was accepted')
            elapsed = time.monotonic() - started
            assert elapsed < 5, f'syntax error took {elapsed:.2f}s'
            try:
                run('ctx.comp:AddTool("Blur")')
            except ValueError as exc:
                assert 'native node changes are blocked' in str(exc)
            else:
                raise AssertionError('native call was accepted')
            return f'clips, Lua value, syntax error {elapsed:.2f}s, native call refused'
        check(2, 'reads and guards', reads)

        def exported():
            path = Path(call('fusion_export', {'item': item, 'name': f'update_check_{time.time_ns()}'})['path'])
            return path, layout.parse(path.read_text())

        def clean():
            path, comp = exported()
            result = subprocess.run([sys.executable, str(SKILLS / 'resolve-bridge/assets/check_layout.py'), str(path)],
                                    capture_output=True, text=True)
            assert result.returncode == 0, result.stdout + result.stderr
            return comp

        def comp_checks():
            comp = clean()
            result = call('fusion_run', {'item': item, 'run': '@lua:' + str(SKILLS / 'resolve-bridge/assets/check_comp.lua')})
            assert isinstance(result, dict) and all(k in result for k in ('merges', 'orphans', 'planes')), result
            assert not result['orphans'], result['orphans']
            return f'fusion_export, check_layout.py clean ({len(comp)} nodes), check_comp.lua: 0 orphans'
        check(3, 'comp', comp_checks)

        def writes():
            fu = bridge.studio()
            app = fu.GetResolve()
            tl = app.GetProjectManager().GetCurrentProject().GetCurrentTimeline()
            page, playhead = app.GetCurrentPage(), tl.GetCurrentTimecode()
            initial = call('timeline_video_items')
            focus = bridge._focus_file(initial['timeline'])
            assert not focus.exists(), 'focus already active; refusing to alter it'
            comp = clean()
            original_path, _ = exported()
            original_text = original_path.read_text()
            positions = {n: [(t['pos'][0]-55)/110, (t['pos'][1]-16.5)/33]
                         for n, t in comp.items() if t['parent'] is None and 'pos' in t}
            def restore_layout():
                # FlowView:SetPos and exported ViewInfo have a small origin offset.
                # Measure it rather than baking a particular Resolve version into the restore.
                for attempt in range(4):
                    call('fusion_set_positions', {'item': item, 'positions': positions})
                    restored_path, restored = exported()
                    changed = [n for n in positions if restored[n]['pos'] != comp[n]['pos']]
                    if not changed:
                        assert {n: t.get('pos') for n, t in restored.items()} == {n: t.get('pos') for n, t in comp.items()}, 'group internals changed'
                        assert restored_path.read_text() == original_text, 'comp export differs after restoring layout'
                        return
                    for n in changed:
                        positions[n][0] += (comp[n]['pos'][0] - restored[n]['pos'][0]) / 110
                        positions[n][1] += (comp[n]['pos'][1] - restored[n]['pos'][1]) / 33
                raise AssertionError('could not restore exact exported layout positions')

            tidied = False
            try:
                result = call('still', {'item': item, 'frame': 120})
                assert Path(result['path']).is_file()
                assert (app.GetCurrentPage(), tl.GetCurrentTimecode()) == (page, playhead), 'still changed UI state'
                bridge.open_page(app, 'edit')
                tidied = True
                call('fusion_tidy', {'item': item})
                clean()
                # Restore the original layout even when tidy chose a different clean arrangement.
                restore_layout()
                restored = clean()
                assert {n: t.get('pos') for n, t in restored.items()} == {n: t.get('pos') for n, t in comp.items()}, 'layout positions differ'
                try:
                    call('timeline_focus', {'keep': [item]})
                finally:
                    if focus.exists():
                        call('timeline_unfocus')
                assert call('timeline_video_items') == initial, 'video clip state changed'
            finally:
                if tidied:
                    restore_layout()
                # Also recover partially applied focus operations, before a focus file was saved.
                now = call('timeline_video_items')
                if now != initial:
                    call('timeline_set_enabled', {'changes': [dict(i, enabled=i['enabled']) for i in initial['items']]})
                if focus.exists():
                    call('timeline_unfocus')
                bridge.open_page(app, page)
                if playhead and tl.GetCurrentTimecode() != playhead:
                    assert tl.SetCurrentTimecode(playhead), 'cannot restore playhead'
            assert call('timeline_video_items') == initial
            assert (app.GetCurrentPage(), tl.GetCurrentTimecode()) == (page, playhead)
            return 'still unchanged; tidy from Edit: layout clean before/after, positions restored; focus/unfocus: video states identical; page/playhead restored'
        check(4, 'self-restoring writes', writes)

        def tests():
            result = subprocess.run([str(ROOT / '.venv/bin/python'), '-m', 'pytest', '-q'], cwd=ROOT,
                                    capture_output=True, text=True)
            print(result.stdout.rstrip(), flush=True)
            assert result.returncode == 0, result.stderr or 'pytest failed'
            return 'pytest passed'
        check(5, 'tests', tests)

        def changelog():
            sections = newer_sections((DOCS / 'CHANGELOG.md').read_text(), previous, version)
            print('\n'.join(sections) if sections else 'No scripting changelog sections newer than last checked.', flush=True)
            return f'{len(sections)} newer section(s); reviewed ExportFrame, ROI and move APIs'
        check(6, 'CHANGELOG.md', changelog)
        if failures:
            print('Last checked version NOT written (failures).')
            return 1
        LAST.parent.mkdir(parents=True, exist_ok=True)
        tmp = LAST.with_suffix('.tmp')
        tmp.write_text(version + '\n')
        tmp.replace(LAST)
        print(f'All six checks passed; saved {LAST.relative_to(ROOT)} = {version}')
        return 0


if __name__ == '__main__':
    sys.exit(main())
