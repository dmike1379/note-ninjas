"""Headless check for Song Trainer > Songs (play-along with .kar/.mid files).
Usage: python checks/song_player_check.py <path-to-a-.kar-file> [expected-first-chord]
The song file stays wherever it is; nothing is copied into the repo. Prints PASS/FAIL per check and DONE."""
import sys, threading, functools, http.server, socketserver, os, time
from playwright.sync_api import sync_playwright

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
song = sys.argv[1]
want_chord = sys.argv[2] if len(sys.argv) > 2 else None
fails = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f'  ({info})' if info else ''), flush=True)
    if not ok: fails.append(name)

H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=REPO)
H.log_message = lambda *a: None
srv = socketserver.TCPServer(('127.0.0.1', 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
print(f'server on {port}', flush=True)

with sync_playwright() as p:
    b = p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
    pg = b.new_page(viewport={'width': 420, 'height': 860})
    errs = []
    pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.add_init_script("localStorage.setItem('noteNinjas1', JSON.stringify({stCat:'songs', me:{}}))")
    pg.goto(f'http://127.0.0.1:{port}/?nntest')
    pg.wait_for_function('window.__nn')
    # parser, straight on the file bytes
    with open(song, 'rb') as f: data = list(f.read())
    r = pg.evaluate("""d => { const raw = window.__nn.midiParse(new Uint8Array(d).buffer);
        return {n: raw.notes.length, cue0: raw.cues[0] && raw.cues[0].label, ncue: raw.cues.length, l0: raw.lines[0] && raw.lines[0].t,
                line0: raw.lines[0] && raw.lines[0].words.map(w => w.x).join(''), nl: raw.lines.length, end: raw.end}; }""", data)
    print('parsed:', r, flush=True)
    check('note-ons ~245', 235 <= r['n'] <= 255, r['n'])
    if want_chord: check('first chord label', r['cue0'] == want_chord, repr(r['cue0']))
    bar = 4 * 60 / 90
    check('first lyric line at bar 5', abs(r['l0'] - 4 * bar) < 0.01, f"{r['l0']:.3f}s vs {4*bar:.3f}s")
    # UI: open Song Trainer in Songs, add the file
    pg.evaluate("document.querySelector('[data-play=\"st\"]').click()")
    pg.wait_for_selector('#spAdd:not([hidden])')
    pg.set_input_files('#spFile', song)
    pg.wait_for_function("window.__nn.sp().song && document.querySelector('#stSel option').value === '0'", timeout=10000)
    check('song saved and listed', pg.eval_on_selector_all('#stSel option', 'o => o.length') >= 1)
    check('chord shown at start', pg.inner_text('#spChord').strip() != '', pg.inner_text('#spChord') + ' / ' + pg.inner_text('#spKeys'))
    lit = pg.eval_on_selector_all('#stKb .tkey.lit', 'k => k.map(x => +x.dataset.m)')
    check('chord keys lit on keyboard', len(lit) >= 2, lit)
    check('all keys on the 2-octave board', pg.evaluate("window.__nn.sp().song.groups.every(g => g.ms.every(m => m >= 60 && m <= 84))"))
    # lyrics around bar 5
    pg.evaluate(f"window.__nn.spSeek({4*bar - 0.3})")
    before = pg.inner_text('#spLine').strip()
    pg.evaluate(f"window.__nn.spSeek({4*bar + 0.05})")
    after = pg.inner_text('#spLine').strip(); now = pg.eval_on_selector_all('#spLine .w.now', 'w => w.map(x => x.textContent)')
    check('no lyric line before bar 5', before == '', repr(before))
    check('first lyric line shows at bar 5', after == r['line0'] and now, f'{after!r} now={now}')
    check('next line shown faintly', pg.inner_text('#spNext').strip() != '', pg.inner_text('#spNext'))
    # speed: song time per real second at 100% and at 50%
    def rate(pct):
        pg.evaluate(f"(() => {{ const s = document.getElementById('spSpeed'); s.value = {pct}; s.dispatchEvent(new Event('input')); }})()")
        pg.evaluate("window.__nn.spSeek(10)"); pg.click('#spPlay') if not pg.evaluate('window.__nn.sp().playing') else None
        pg.wait_for_timeout(300); t0 = pg.evaluate('window.__nn.sp().t'); w0 = time.time()
        pg.wait_for_timeout(1500); t1 = pg.evaluate('window.__nn.sp().t'); w1 = time.time()
        return (t1 - t0) / (w1 - w0)
    r100, r50 = rate(100), rate(50)
    check('playing advances at 100%', 0.8 < r100 < 1.2, f'{r100:.2f}x')
    check('speed slider 50% halves timing', 0.4 < r50 < 0.6, f'{r50:.2f}x')
    check('chord changes while playing', pg.evaluate('window.__nn.sp().gi') > 0)
    pg.click('#spPlay'); pg.wait_for_timeout(100)
    check('pause stops the clock', not pg.evaluate('window.__nn.sp().playing'))
    pg.click('#spRestart'); pg.wait_for_timeout(200)
    t = pg.evaluate('window.__nn.sp().t')
    check('restart goes back to the start and plays', t < 0.6 and pg.evaluate('window.__nn.sp().playing'), f't={t:.2f}')
    pg.click('#spPlay')
    pg.screenshot(path=os.path.join(os.environ.get('TEMP', '.'), 'nn_songs.png'))
    # reload: song still there
    pg.reload(); pg.wait_for_function('window.__nn')
    pg.evaluate("document.querySelector('[data-play=\"st\"]').click()")
    pg.wait_for_function("window.__nn.sp().song", timeout=10000)
    check('song kept after reload', True)
    # other modes still fine
    pg.evaluate("document.querySelector('.home').click()")
    check('no console errors', not errs, errs[:3])
    b.close()
srv.shutdown()
print('FAILED: ' + ', '.join(fails) if fails else 'ALL PASS')
print('DONE')
sys.exit(1 if fails else 0)
