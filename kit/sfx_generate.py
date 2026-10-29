#!/usr/bin/env python3
"""Generate ElevenLabs sound effects; shared by CLI, Frames and MCP."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
import uuid

import sfx_index


def library():
    return Path(os.getenv('FRAMES_SFX_LIB', str(Path.home() / 'edit-projects/general/sound effects'))).expanduser()


def api_key():
    key = os.getenv('ELEVENLABS_API_KEY', '').strip()
    if not key:
        path = Path.home() / '.config/elevenlabs/.env'
        if path.exists():
            for line in path.read_text().splitlines():
                if line.strip().startswith('ELEVENLABS_API_KEY='):
                    key = line.split('=', 1)[1].strip().strip('\"\'')
    if not key:
        raise ValueError('No ElevenLabs key configured. Set ELEVENLABS_API_KEY or ~/.config/elevenlabs/.env.')
    return key


def slug(value):
    return re.sub(r'[^a-zA-Z0-9_-]+', '-', value).strip('-')[:70] or 'sound'


def generate(prompt, seconds=None, influence=0.3, takes=1, loop=False, project='gulf_trains'):
    if not isinstance(prompt, str) or not prompt.strip(): raise ValueError('Prompt is required')
    if seconds is not None and (type(seconds) not in (int, float) or not math.isfinite(seconds) or not .5 <= seconds <= 22):
        raise ValueError('Length must be 0.5–22 seconds or auto')
    if type(takes) is not int or not 1 <= takes <= 4: raise ValueError('Takes must be 1–4')
    if type(influence) not in (int, float) or not math.isfinite(influence) or not 0 <= influence <= 1: raise ValueError('Influence must be 0–1')
    if type(loop) is not bool: raise ValueError('Loop must be boolean')
    key = api_key()
    payload = {'text': prompt, 'prompt_influence': influence}
    if seconds is not None: payload['duration_seconds'] = seconds
    if loop: payload.update(loop=True, model_id='eleven_text_to_sound_v2')
    folder = library() / 'generated' / slug(project)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    stem = slug(prompt) + '_' + stamp
    files, status = [], None
    log = Path(os.getenv('FRAMES_SFX_LOG', str(Path.home() / 'edit-projects/davinvi-resolve/naseem-local/sfx_generations.jsonl'))).expanduser()
    try:
        for n in range(1, takes + 1):
            req = urllib.request.Request(os.getenv('ELEVENLABS_API_URL', 'https://api.elevenlabs.io/v1/sound-generation'),
                data=json.dumps(payload).encode(), headers={'xi-api-key': key, 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=120) as response:
                    status = response.status
                    audio = response.read()
            except urllib.error.HTTPError as error:
                status = error.code
                raise RuntimeError(f'ElevenLabs HTTP {status}') from None
            except urllib.error.URLError:
                raise RuntimeError('ElevenLabs request failed') from None
            if not audio: raise RuntimeError('ElevenLabs returned empty audio')
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f'{stem}_{n}.mp3'
            if path.exists(): path = folder / f'{stem}_{uuid.uuid4().hex[:8]}_{n}.mp3'
            path.write_bytes(audio)
            files.append(path.resolve())
    finally:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a') as out:
            out.write(json.dumps(dict(time=datetime.now().isoformat(), prompt=prompt, seconds=seconds,
                takes=takes, files=[str(p) for p in files], http_status=status), ensure_ascii=False) + '\n')
        # Same in-process builder as the server; also index any saved partial batch.
        if files:
            sfx_index.build(library())
    return files


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('prompt'); p.add_argument('--seconds', type=float); p.add_argument('--takes', type=int, default=1)
    p.add_argument('--influence', type=float, default=.3); p.add_argument('--loop', action='store_true'); p.add_argument('--project', default='gulf_trains')
    args = p.parse_args()
    print('\n'.join(map(str, generate(**vars(args)))))
