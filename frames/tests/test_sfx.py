"""Offline HTTP, generation, and shared page contract checks."""
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request
import wave

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import frames_server as fs
import sfx
import sfx_generate as gen


def request(base, route, data=None, headers=None):
    req = urllib.request.Request(base + route, data=None if data is None else json.dumps(data).encode(),
                                 headers=headers or {'Content-Type': 'application/json'})
    return urllib.request.urlopen(req)


def json_request(base, route, data=None):
    with request(base, route, data) as r: return json.load(r)


@pytest.fixture
def service(tmp_path, monkeypatch):
    lib = tmp_path / 'library'; lib.mkdir()
    monkeypatch.setenv('FRAMES_SFX_LIB', str(lib))
    monkeypatch.setenv('FRAMES_SFX_LOG', str(tmp_path / 'generations.jsonl'))
    entries = []
    for name, seconds, category in [('whoosh', .6, 'air'), ('whoosh-long', 5, 'air'), ('hit', 2, 'hits')]:
        folder = lib / category; folder.mkdir(exist_ok=True)
        (folder / (name+'.mp3')).write_bytes(b'0123456789')
        entries.append(dict(path=category+'/'+name+'.mp3', category=category, name=name, seconds=seconds,
                            lufs=-55 if seconds==.6 else -20, tags=[name], size=10, mtime=0))
    (lib / 'sfx_index.json').write_text(json.dumps(entries))
    data = tmp_path / 'project' / 'frames.json'; data.parent.mkdir()
    fs.write_data(data, {'video': 'Test video', 'frames': [{'id': 'event', 'frame': 12, 'what': 'Arrive'}], 'requests': []})
    journal = tmp_path / 'journal.json'
    server = ThreadingHTTPServer(('127.0.0.1', 0), fs.app(data, journal_path=journal))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    yield f'http://127.0.0.1:{server.server_port}', tmp_path, data
    server.shutdown(); server.server_close(); thread.join()


def test_shared_header_and_journal_version(service):
    base, _, data = service
    for page in ['/', '/journal', '/sounds']:
        with request(base, page) as r: html = r.read().decode()
        assert '<header id="shared-header"></header><script src="/header.js"></script>' in html
        assert '<h1>Frames' not in html and '<h1>Project journal' not in html
    with request(base, '/header.js') as r: script = r.read().decode()
    for text in ['Resolve bridge', 'Sound effects', 'aria-current', 'document.title', 'updated ']: assert text in script
    assert json_request(base, '/api/project')['video'] == 'Test video'
    fs.write_data(data, {'frames': [], 'requests': []})
    assert json_request(base, '/api/project')['video'] == 'project'
    before = json_request(base, '/api/journal/version')
    json_request(base, '/api/journal', dict(who='codex', project='test', task='Test', link='file'))
    after = json_request(base, '/api/journal/version')
    assert after['version'] != before['version'] and after['count'] == 1
    with request(base, '/journal') as r: script = r.read().decode()
    for text in ['5000', 'visibilityState', 'visibilitychange', 'opened', 'scrollTo', '10000', 'version']:
        assert text in script


def test_search_filters_and_audio(service):
    base, root, _ = service
    found = json_request(base, '/api/sfx?q=WHOOSH&max=1')
    assert [r['name'] for r in found['sounds']] == ['whoosh']
    assert Path(found['sounds'][0]['absolute_path']).is_absolute()
    assert found['categories'] == {'air': 2, 'hits': 1}
    assert len(json_request(base, '/api/sfx?min=1&max=4&category=hits')['sounds']) == 1
    assert not json_request(base, '/api/sfx?q=hit&category=air')['sounds']
    for rel in ['../secret', '/etc/passwd', 'air/../../secret']:
        from urllib.parse import urlencode
        with pytest.raises(urllib.error.HTTPError) as error:
            request(base, '/api/sfx/audio?' + urlencode({'path': rel}))
        assert error.value.code == 400
    (root / 'library' / 'escape.mp3').symlink_to(root / 'journal.json')
    with pytest.raises(urllib.error.HTTPError): request(base, '/api/sfx/audio?path=escape.mp3')
    with request(base, '/api/sfx/audio?path=air/whoosh.mp3', headers={'Range':'bytes=2-5'}) as r:
        assert r.status == 206 and r.read() == b'2345'
        assert r.headers['Content-Range'] == 'bytes 2-5/10'
        assert r.headers['Content-Type'] == 'audio/mpeg'
    with request(base, '/api/sfx/audio?path=air/whoosh.mp3', headers={'Range':'bytes=-3'}) as r:
        assert r.read() == b'789'
    with pytest.raises(urllib.error.HTTPError) as error:
        request(base, '/api/sfx/audio?path=air/whoosh.mp3', headers={'Range':'bytes=99-'})
    assert error.value.code == 416


def test_cue_updates_suggestions(service):
    base, _, data = service
    row = {'id':'cue.event', 'sound':'air/whoosh.mp3', 'gain_db':-2, 'status':'approved'}
    assert json_request(base, '/api/sfx/cues', row)['cues'][0]['status'] == 'approved'
    assert json_request(base, '/api/sfx/cues', {'suggest':True})['cues'][0]['sound'] == row['sound']
    json_request(base, '/api/sfx/cues', {'id':'cue.event', 'delete':True})
    cues = json_request(base, '/api/sfx/cues', {'suggest':True})
    assert cues['cues'] == [dict(id='cue.event', frame=12, what='Arrive', sound='', gain_db=0, status='proposed')]
    assert json_request(base, '/api/sfx/cues', {'suggest':True}) == cues
    assert json.loads((data.parent / 'sfx_cues.json').read_text()) == cues
    assert json_request(base, '/api/sfx/cues', {'id':'cue.event','gain_db':3})['cues'][0]['what'] == 'Arrive'
    with pytest.raises(urllib.error.HTTPError): json_request(base, '/api/sfx/cues', {'id':'bad', 'status':'wrong'})


@pytest.fixture
def endpoint(monkeypatch):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(8000); out.writeframes(b'\0\0'*8000)
    seen = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.headers.get('xi-api-key'), json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(200); self.end_headers(); self.wfile.write(buf.getvalue())
        def log_message(self, *_): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    monkeypatch.setenv('ELEVENLABS_API_URL', f'http://127.0.0.1:{server.server_port}/generate')
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'offline-secret-never-log')
    yield seen
    server.shutdown(); server.server_close(); thread.join()


def test_generate_fake_endpoint_and_log(service, endpoint):
    base, root, _ = service
    result = json_request(base, '/api/sfx/generate', dict(prompt='soft whoosh', seconds=.6, influence=.4, takes=2, loop=True))
    assert len(result['files']) == 2
    assert all(p.startswith('generated/Test-video/soft-whoosh_') for p in result['files'])
    assert all((root / 'library' / p).is_file() for p in result['files'])
    assert len(endpoint) == 2
    assert endpoint[0][1] == dict(text='soft whoosh', duration_seconds=.6, prompt_influence=.4, loop=True, model_id='eleven_text_to_sound_v2')
    log = (root / 'generations.jsonl').read_text()
    assert 'offline-secret-never-log' not in log and len(log.splitlines()) == 1
    assert json.loads(log)['http_status'] == 200
    assert len(json_request(base, '/api/sfx?category=generated/Test-video')['sounds']) == 2
    paths = gen.generate('auto', project='../../escape')
    assert paths[0].is_relative_to(root / 'library' / 'generated')
    assert 'duration_seconds' not in endpoint[-1][1]
    rebuilt = json_request(base, '/api/sfx/reindex', {})
    assert rebuilt['measured'] == 0
    assert json_request(base, '/api/sfx/reindex', {})['measured'] == 0


def test_missing_key_and_validation(service, monkeypatch):
    base, root, _ = service
    monkeypatch.delenv('ELEVENLABS_API_KEY', raising=False)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: root / 'empty-home'))
    with pytest.raises(urllib.error.HTTPError) as error:
        json_request(base, '/api/sfx/generate', {'prompt':'test'})
    assert 'No ElevenLabs key configured' in error.value.read().decode()
    for change in [{'seconds':.1}, {'takes':5}, {'influence':2}, {'prompt':''}, {'seconds':float('nan')}]:
        with pytest.raises(ValueError): gen.generate(**({'prompt':'test'} | change))
    assert not (root / 'generations.jsonl').exists()


def test_generate_and_cli_reindex_immediately(service, endpoint):
    import subprocess
    base, root, _ = service
    files = gen.generate('new searchable shimmer', takes=2, project='direct')
    found = json_request(base, '/api/sfx?q=searchable%20shimmer')['sounds']
    assert {r['path'] for r in found} == {str(p.relative_to(root / 'library')) for p in files}
    result = subprocess.run([sys.executable, str(Path(gen.__file__)), 'cli sparkling chime',
                             '--takes', '2', '--project', 'cli'], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    paths = result.stdout.splitlines()
    assert len(paths) == 2
    found = json_request(base, '/api/sfx?q=sparkling%20chime')['sounds']
    assert {str(root / 'library' / r['path']) for r in found} == set(paths)


def test_shared_play_controls_and_motion_contract():
    page = (Path(fs.__file__).parent / 'sounds.html').read_text()
    assert page.count('function playButton(') == 1
    assert 'playButton(sound.path,sound.name)' in page
    assert 'playButton(row.sound)' in page
    assert 'playButton(path),button' in page
    assert '@media(prefers-reduced-motion:reduce)' in page
    assert 'transform:scale(1.08)' in page and 'transform:none' in page
    assert '.sfx-play:focus-visible{outline:' in page
    assert 'animation:none' in page and 'transition:none' in page
    assert 'conic-gradient' in page and 'mask:radial-gradient' in page
    assert 'tr:has(.sfx-play[aria-pressed=true])' in page
    assert '#takes p:has(.sfx-play[aria-pressed=true])' in page
    assert 'audio.hidden=false' not in page and 'controls hidden' in page
    assert 'window' not in page


def test_playback_shared_state_and_rerenders_in_node():
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('node is needed for playback regression checks')
    page = (Path(fs.__file__).parent / 'sounds.html').read_text()
    script = page.split('<script>')[1].split('</script>')[0]
    harness = r"""
const assert=require('node:assert/strict');
class Element {
 constructor(tag='div'){
  this.tagName=tag;this.children=[];this.dataset={};this.attrs={};this.className='';
  this.value='';this.listeners={};this.disabled=false;this.hidden=true;
  this.style={setProperty:(key,value)=>this.style[key]=value};
  this.classList={toggle:(name,on)=>{
   const names=new Set(this.className.split(' ').filter(Boolean));
   if(on)names.add(name);else names.delete(name);this.className=[...names].join(' ');
  },contains:name=>this.className.split(' ').includes(name),remove:name=>this.classList.toggle(name,false)};
 }
 append(...children){this.children.push(...children)}
 replaceChildren(...children){this.children=children}
 setAttribute(key,value){this.attrs[key]=String(value)}
 getAttribute(key){return this.attrs[key]}
 removeAttribute(key){delete this.attrs[key];if(key==='src')this.src=''}
 addEventListener(name,fn){this.listeners[name]=fn}
 emit(name,event={}){this.listeners[name]?.(event)}
 querySelectorAll(selector){
  return this.children.filter(c=>c instanceof Element).flatMap(c=>[
   ...((selector==='.sfx-play'?c.classList.contains('sfx-play'):c.tagName===selector)?[c]:[]),
   ...c.querySelectorAll(selector)]);
 }
 contains(node){return this===node||this.children.some(c=>c instanceof Element&&c.contains(node))}
 click(){return this.onclick()}
}
const nodes=new Map();
for(const id of ['message','player','search','length','categories','library','cues','takes','generate','add-cue','suggest','reindex'])nodes.set('#'+id,new Element());
nodes.get('#length').value='any';
const player=nodes.get('#player');
player.duration=10;player.currentTime=0;player.paused=true;player.starts=0;player.stops=0;
player.pause=()=>{player.paused=true;player.stops++};
player.load=()=>{player.currentTime=0};
player.play=()=>{player.paused=false;player.starts++;const p=player.nextPlay;player.nextPlay=null;return p||Promise.resolve()};
const docEvents={};
globalThis.document={visibilityState:'hidden',activeElement:null,
 querySelector:s=>nodes.get(s),createElement:tag=>new Element(tag),
 querySelectorAll:s=>[...nodes.values()].flatMap(n=>n.querySelectorAll(s)),
 addEventListener:(name,fn)=>docEvents[name]=fn};
globalThis.setInterval=()=>{};globalThis.addEventListener=()=>{};
const frames=new Map();let frameId=0;
globalThis.requestAnimationFrame=fn=>{frames.set(++frameId,fn);return frameId};
globalThis.cancelAnimationFrame=id=>frames.delete(id);
const sounds=[{path:'air/one.mp3',name:'One',category:'air',seconds:10,lufs:-20,absolute_path:'/one'},
 {path:'air/two.mp3',name:'Two',category:'air',seconds:2,lufs:-20,absolute_path:'/two'}];
globalThis.fetch=async path=>({ok:true,json:async()=>path.startsWith('/api/sfx/generate')?
 {files:['air/one.mp3']}:path.startsWith('/api/sfx/cues')?{cues:[]}:{sounds,categories:{air:2}}});
"""
    checks = r"""
(async()=>{
 const buttons=()=>document.querySelectorAll('.sfx-play');
 const state=(b,active,phase='idle',name=b.dataset.name)=>{
  assert.equal(b.textContent,active?'■':'▶');assert.equal(b.getAttribute('aria-pressed'),String(active));
  assert.equal(b.getAttribute('aria-label'),(active?'Stop ':'Play ')+name);
  assert.equal(b.classList.contains('is-loading'),phase==='loading');
  assert.equal(b.classList.contains('is-playing'),phase==='playing');
 };
 await loadLibrary();cueRows=[{id:'cue.a',what:'Cue',sound:'air/one.mp3',status:'proposed'}];renderCues();
 const form=new Element();form.append(new Element('button'));
 form.querySelector=()=>form.children[0];
 form.elements={prompt:{value:'test'},seconds:{value:''},influence:{value:'.3'},takes:{value:'1'},loop:{checked:false}};
 await nodes.get('#generate').onsubmit({preventDefault(){},currentTarget:form});
 assert.equal(buttons().length,4);buttons().forEach(b=>state(b,false));
 let first=buttons()[0], second=buttons()[1];
 await first.click();assert.equal(player.starts,1);assert.equal(player.hidden,true);
 buttons().filter(b=>b.dataset.path==='air/one.mp3').forEach(b=>state(b,true,'loading'));
 // Polling/filtering replaces buttons while the same audio keeps loading/playing.
 await loadLibrary();renderCues();first=buttons()[0];second=buttons()[1];state(first,true,'loading','One');
 player.emit('playing');state(first,true,'playing');assert.equal(frames.size,1);
 player.currentTime=2.5;player.emit('timeupdate');assert.equal(first.style['--progress'],'90deg');
 player.currentTime=5;const [id,tick]=frames.entries().next().value;frames.delete(id);tick();
 assert.equal(first.style['--progress'],'180deg');
 await loadLibrary();renderCues();first=buttons()[0];second=buttons()[1];
 state(first,true,'playing');assert.equal(first.style['--progress'],'180deg');assert.equal(player.starts,1);
 await first.click();buttons().forEach(b=>state(b,false));assert.equal(player.currentTime,0);
 assert.equal(player.src,'');assert.equal(player.paused,true);assert.equal(frames.size,0);
 await first.click();player.emit('playing');await second.click();state(first,false);state(second,true,'loading');
 assert.equal(player.src,'/api/sfx/audio?path=air%2Ftwo.mp3');assert.equal(frames.size,0);
 player.emit('playing');state(second,true,'playing');player.emit('ended');buttons().forEach(b=>state(b,false));
 await second.click();player.emit('error');state(second,false);assert.match(message.textContent,/Could not play/);
 player.nextPlay=Promise.reject(Error('unsupported'));await first.click();state(first,false);
 // A superseded play() rejection must not clear the next sound.
 let rejectOld;player.nextPlay=new Promise((_,reject)=>rejectOld=reject);
 const old=first.click();await Promise.resolve();await second.click();rejectOld(Error('aborted'));await old;
 state(second,true,'loading');state(first,false);
 docEvents.keydown({key:'Escape'});buttons().forEach(b=>state(b,false));assert.equal(player.paused,true);
 let prevented=0;const space={key:' ',preventDefault(){prevented++},repeat:false};
 first.onkeydown(space);await Promise.resolve();await Promise.resolve();state(first,true,'loading');
 first.onkeydown({...space,repeat:true});state(first,true,'loading');
 first.onkeydown(space);await Promise.resolve();await Promise.resolve();state(first,false);assert.equal(prevented,3);
 assert.equal(frames.size,0);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
    result = subprocess.run([node], input=harness + script + checks, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
