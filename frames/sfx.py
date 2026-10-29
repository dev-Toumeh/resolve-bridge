"""Sound library and cue helpers shared by HTTP and MCP."""
import json
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'kit'))
import sfx_index
from sfx_generate import library


def index():
    path = library() / 'sfx_index.json'
    return json.loads(path.read_text()) if path.exists() else []


def search(q='', category=None, minimum=0, maximum=0):
    minimum, maximum = float(minimum), float(maximum)
    if not math.isfinite(minimum) or not math.isfinite(maximum) or min(minimum, maximum) < 0:
        raise ValueError('Length filters must be finite and nonnegative')
    terms = q.lower().split()
    return [e for e in index() if (category is None or e['category'] == category)
            and e['seconds'] >= minimum and (not maximum or e['seconds'] <= maximum)
            and all(t in (' '.join(e.get('tags', [])) + ' ' + e['path']).lower() for t in terms)]


def reindex():
    # Explicit paths avoid changing module globals across concurrent requests.
    return sfx_index.build(library())


def audio_path(rel):
    path = Path(rel)
    if not rel or path.is_absolute() or '..' in path.parts: raise ValueError('Invalid library path')
    full = (library() / path).resolve()
    if not full.is_relative_to(library().resolve()): raise ValueError('Invalid library path')
    return full


def cues(path, changes=None):
    data = json.loads(path.read_text()) if path.exists() else {'cues': []}
    if changes is None: return data
    if not isinstance(changes, list): raise ValueError('Cues must be a list')
    rows = {r['id']: r for r in data['cues']}
    for change in changes:
        if not isinstance(change, dict): raise ValueError('Cue must be an object')
        ident = change.get('id')
        if not isinstance(ident, str) or not ident: raise ValueError('Cue id required')
        if change.get('delete') is True:
            rows.pop(ident, None); continue
        row = dict(id=ident, frame=None, what='', sound='', gain_db=0, status='proposed')
        row.update(rows.get(ident, {})); row.update(change)
        if row['frame'] is not None and type(row['frame']) is not int: raise ValueError('Frame must be an integer')
        if type(row['gain_db']) not in (int, float) or not math.isfinite(row['gain_db']): raise ValueError('Gain must be finite')
        if row['status'] not in ('proposed', 'approved', 'placed'): raise ValueError('Invalid cue status')
        if not all(isinstance(row[k], str) for k in ('what', 'sound')): raise ValueError('Invalid cue text')
        rows[ident] = row
    from frames_server import write_data
    data = {'cues': list(rows.values())}
    write_data(path, data)
    return data
