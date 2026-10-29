#!/usr/bin/env python3
"""Index the local sound-effects library so sounds can be found by category, words, length and loudness.

    sfx_index.py                      # (re)build the index (only new or changed files are measured)
    sfx_index.py find whoosh short    # search: words match the category and file name; 'short' < 1 s, 'long' > 4 s

Writes sfx_index.json and sfx_index.csv inside the library folder. Needs ffprobe/ffmpeg (Homebrew).
"""
import csv, json, os, re, subprocess, sys
from pathlib import Path

LIB = Path(os.getenv('FRAMES_SFX_LIB', str(Path.home() / 'edit-projects/general/sound effects'))).expanduser()
INDEX = LIB / 'sfx_index.json'
AUDIO = {'.wav', '.mp3', '.aif', '.aiff', '.m4a', '.flac', '.ogg'}


def probe(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=sample_rate,channels',
                          '-of', 'json', str(path)], capture_output=True, text=True)
    info = json.loads(out.stdout or '{}')
    stream = (info.get('streams') or [{}])[0]
    return float(info.get('format', {}).get('duration', 0)), int(stream.get('sample_rate', 0)), int(stream.get('channels', 0))


def loudness(path):
    """Integrated loudness (LUFS) and true peak (dBTP) from ffmpeg's ebur128 filter."""
    err = subprocess.run(['ffmpeg', '-nostats', '-hide_banner', '-i', str(path), '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    summary = err[err.rfind('Summary:'):]
    lufs = re.search(r'I:\s*(-?[\d.]+|-inf) LUFS', summary)
    peak = re.search(r'Peak:\s*(-?[\d.]+|-inf) dBFS', summary)
    val = lambda m: None if not m or m.group(1) == '-inf' else float(m.group(1))
    return val(lufs), val(peak)


def words(text):
    return [w for w in re.split(r'[^0-9a-zA-Z\u0600-\u06FF]+', text.lower()) if w]


def build(library=None):
    LIB = Path(library) if library is not None else globals()['LIB']
    INDEX = LIB / 'sfx_index.json'
    LIB.mkdir(parents=True, exist_ok=True)
    old = {e['path']: e for e in json.loads(INDEX.read_text())} if INDEX.exists() else {}
    entries = []
    for f in sorted(LIB.rglob('*')):
        if f.suffix.lower() not in AUDIO or not f.is_file():
            continue
        rel = str(f.relative_to(LIB))
        stat = f.stat()
        prev = old.get(rel)
        if prev and prev['size'] == stat.st_size and prev['mtime'] == int(stat.st_mtime):
            entries.append(prev)
            continue
        dur, rate, ch = probe(f)
        lufs, peak = loudness(f)
        category = str(f.parent.relative_to(LIB)) if f.parent != LIB else ''
        entries.append({'path': rel, 'category': category, 'name': f.stem.strip(), 'seconds': round(dur, 3),
                        'sample_rate': rate, 'channels': ch, 'lufs': lufs, 'peak_dbtp': peak,
                        'tags': sorted(set(words(category) + words(f.stem))),
                        'size': stat.st_size, 'mtime': int(stat.st_mtime)})
        print(f'measured {rel}', file=sys.stderr)
    INDEX.write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    with (LIB / 'sfx_index.csv').open('w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['path', 'category', 'seconds', 'lufs', 'peak_dbtp', 'channels', 'sample_rate'])
        for e in entries:
            w.writerow([e['path'], e['category'], e['seconds'], e['lufs'], e['peak_dbtp'], e['channels'], e['sample_rate']])
    return entries


def find(terms):
    entries = json.loads(INDEX.read_text())
    want = [t.lower() for t in terms if t not in ('short', 'long')]
    for e in entries:
        if 'short' in terms and e['seconds'] >= 1: continue
        if 'long' in terms and e['seconds'] <= 4: continue
        hay = ' '.join(e['tags']) + ' ' + e['path'].lower()
        if all(t in hay for t in want):
            print(f"{e['seconds']:7.2f}s  {str(e['lufs']):>6} LUFS  {e['path']}")


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'find':
        find(sys.argv[2:])
    else:
        es = build()
        cats = {}
        for e in es: cats[e['category'] or '(top level)'] = cats.get(e['category'] or '(top level)', 0) + 1
        print(f'{len(es)} sounds, {sum(e["seconds"] for e in es)/60:.1f} min; ' + ', '.join(f'{k} {v}' for k, v in sorted(cats.items())))
