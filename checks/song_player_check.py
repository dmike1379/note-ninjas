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
    pg = b.new_page(viewport={'width': 915, 'height': 412})
    errs = []
    pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.add_init_script("if(!localStorage.getItem('noteNinjas1')) localStorage.setItem('noteNinjas1', JSON.stringify({stCat:'songs', me:{}}))")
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
    pg.wait_for_selector('#spTop', state='visible')
    pg.set_input_files('#spFile', song)
    pg.wait_for_function("window.__nn.sp().song && document.querySelector('#spSel option').value === '0'", timeout=10000)
    check('song saved and listed', pg.eval_on_selector_all('#spSel option', 'o => o.length') >= 1)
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
    check('next line computed (hidden for now)', pg.evaluate("document.getElementById('spNext').textContent") != '')
    check('lyrics not visible', pg.evaluate("['spLine','spNext'].every(i => getComputedStyle(document.getElementById(i)).display === 'none')"))
    # speed arrows: step 10%, clamp at 25% and 150%
    for _ in range(20): pg.click('#spSlow')
    lo = pg.inner_text('#spSpdTxt')
    pg.click('#spFast'); one = pg.inner_text('#spSpdTxt')
    for _ in range(20): pg.click('#spFast')
    hi = pg.inner_text('#spSpdTxt')
    for _ in range(5): pg.click('#spSlow')
    check('speed arrows clamp 25%..150% and step 10%', (lo, one, hi, pg.inner_text('#spSpdTxt')) == ('25%', '30%', '150%', '100%'), (lo, one, hi))
    # speed: song time per real second at 100% and at 50%
    def set_speed(pct):
        for _ in range(20):
            v = int(pg.inner_text('#spSpdTxt').rstrip('%'))
            if v == pct: return
            pg.click('#spFast' if v < pct else '#spSlow')
    def rate(pct):
        set_speed(pct)
        pg.evaluate("window.__nn.spSeek(10)"); pg.click('#spPlay') if not pg.evaluate('window.__nn.sp().playing') else None
        pg.wait_for_timeout(300); t0 = pg.evaluate('window.__nn.sp().t'); w0 = time.time()
        pg.wait_for_timeout(1500); t1 = pg.evaluate('window.__nn.sp().t'); w1 = time.time()
        return (t1 - t0) / (w1 - w0)
    r100, r50 = rate(100), rate(50)
    check('song notes silent by default', pg.evaluate('window.__nn.sp().played') == 0 and pg.get_attribute('#spSnd', 'aria-pressed') == 'false')
    check('playing advances at 100%', 0.8 < r100 < 1.2, f'{r100:.2f}x')
    check('speed slider 50% halves timing', 0.4 < r50 < 0.6, f'{r50:.2f}x')
    check('chord changes while playing', pg.evaluate('window.__nn.sp().gi') > 0)
    pg.click('#spSnd'); pg.evaluate('(() => { const g = window.__nn.sp().song.groups.find(g => g.t > 20); window.__nn.spSeek(g.t - .2); })()'); pg.wait_for_timeout(1200)
    check('speaker on: song notes play', pg.evaluate('window.__nn.sp().played') > 0, pg.evaluate('window.__nn.sp().played'))
    pg.click('#spPlay'); pg.wait_for_timeout(100)
    check('pause stops the clock', not pg.evaluate('window.__nn.sp().playing'))
    pg.click('#spRestart'); pg.wait_for_timeout(200)
    t = pg.evaluate('window.__nn.sp().t')
    check('restart goes back to the start and plays', t < 0.6 and pg.evaluate('window.__nn.sp().playing'), f't={t:.2f}')
    pg.click('#spPlay'); pg.wait_for_timeout(100)
    # falling notes view
    pg.click('#spViewBtn'); pg.wait_for_timeout(200)
    check('falling view on', pg.evaluate("document.getElementById('st').classList.contains('fall') && !document.getElementById('spFall').hidden"))
    lay = pg.evaluate("""(() => { const r = id => document.getElementById(id).getBoundingClientRect(); const c = r('spFall'), k = r('stKb'), b = r('spBox');
        return {gap: k.top - c.bottom, boxAbove: b.bottom <= c.top + 0.5, h: c.height}; })()""")
    check('canvas sits on the keyboard, lyrics above it uncovered', 0 <= lay['gap'] < 1 and lay['boxAbove'] and lay['h'] > 80, lay)
    check('tip label is the chord name', pg.evaluate("window.__nn.sp().song.groups[0].label") == 'A#m')
    bi = pg.evaluate("window.__nn.sp().song.bars.findIndex(b => b.t > 20 && b.m % 12 !== 1)")
    def bar(at):
        pg.evaluate(f"window.__nn.spSeek({at})")
        return pg.evaluate(f"""(() => {{ window.__nn.spDraw(); const G = window.__nn.spGeom(), b = window.__nn.sp().song.bars[{bi}], R = window.__nn.spBarRect(b, G),
            k = document.querySelector('#stKb .tkey[data-m="' + b.m + '"]').getBoundingClientRect(), cv = document.getElementById('spFall');
            const px = cv.getContext('2d').getImageData(Math.round((R.x + R.w / 2) * G.dpr), Math.round(Math.min(G.H - 4, (Math.max(0, R.y0) + R.y1) / 2) * G.dpr), 1, 1).data;
            return {{t: b.t, H: G.H, pps: G.pps, y1: R.y1, dx: (G.r.left + R.x + R.w / 2) - (k.left + k.width / 2), px: [...px]}}; }})()""")
    bt = pg.evaluate(f"window.__nn.sp().song.bars[{bi}].t")
    r1 = bar(bt - 1)
    check('bar lined up with its key', abs(r1['dx']) < 1, f"dx={r1['dx']:.2f}px")
    check('bar is drawn (pixel)', r1['px'][3] > 200 and r1['px'][0] > 200, r1['px'])
    check('1 s early: bar bottom 1 s of fall above keys', abs(r1['y1'] - (r1['H'] - r1['pps'])) < 0.5, f"{r1['y1']:.1f} vs {r1['H'] - r1['pps']:.1f}")
    r0 = bar(bt)
    check('on time: bar bottom meets the keys', abs(r0['y1'] - r0['H']) < 0.5, f"{r0['y1']:.1f} vs {r0['H']:.1f}")
    def fall(pct):
        set_speed(pct)
        bar(bt - 2.5); pg.click('#spPlay'); pg.wait_for_timeout(200)
        a = pg.evaluate(f"window.__nn.spBarRect(window.__nn.sp().song.bars[{bi}], window.__nn.spGeom()).y1"); w0 = time.time()
        pg.wait_for_timeout(800)
        b2 = pg.evaluate(f"window.__nn.spBarRect(window.__nn.sp().song.bars[{bi}], window.__nn.spGeom()).y1"); w1 = time.time()
        pg.click('#spPlay'); return (b2 - a) / (w1 - w0) / r1['pps']
    f100, f50 = fall(100), fall(50)
    check('fall speed at 100%', 0.85 < f100 < 1.15, f'{f100:.2f} s of song per s')
    check('fall speed at 50%', 0.4 < f50 < 0.6, f'{f50:.2f} s of song per s')
    pg.click('#spRestart'); pg.wait_for_timeout(1500); pg.click('#spPlay')
    pg.screenshot(path=os.path.join(os.environ.get('TEMP', '.'), 'nn_fall.png'))
    pg.click('#spViewBtn'); pg.wait_for_timeout(100)
    check('toggle back to hand view', pg.evaluate("document.getElementById('spFall').hidden && !document.getElementById('st').classList.contains('fall')"))
    pg.click('#spViewBtn')
    pg.screenshot(path=os.path.join(os.environ.get('TEMP', '.'), 'nn_songs.png'))
    # reload: song still there
    pg.reload(); pg.wait_for_function('window.__nn')
    pg.evaluate("document.querySelector('[data-play=\"st\"]').click()")
    pg.wait_for_function("window.__nn.sp().song", timeout=10000)
    check('song kept after reload', True)
    check('speaker choice kept after reload', pg.evaluate("window.__nn.save().spSound === true"))
    pg.click('#spSnd')
    check('falling view choice kept after reload', pg.evaluate("window.__nn.save().spView === 'fall' && !document.getElementById('spFall').hidden"))
    # layout at phone and tablet sizes, both views
    def layout(w, h, fall):
        pg.set_viewport_size({'width': w, 'height': h}); pg.wait_for_timeout(250)
        if pg.evaluate("document.getElementById('st').classList.contains('fall')") != fall: pg.click('#spViewBtn'); pg.wait_for_timeout(150)
        pg.evaluate("window.__nn.spSeek(14)"); pg.wait_for_timeout(100)
        return pg.evaluate('''(() => { const r = e => e.getBoundingClientRect(), $ = id => document.getElementById(id);
            const tops = [...$('spTop').children].filter(e => e.offsetParent).map(e => Math.round(r(e).top + r(e).height / 2));
            const fv = !$('spFall').hidden, f = r($('spFall')), k = r($('stKb')), b = r($('spBox'));
            return {rows: Math.max(...tops) - Math.min(...tops) < 6 ? 1 : 2, top: Math.round(r($('spTop')).height), kb: Math.round(k.height), fall: fv ? Math.round(f.height) : 0,
                    share: ((fv ? f.height : 0) + k.height) / innerHeight, fallTop: fv ? f.top : null, fits: k.bottom <= innerHeight + .5,
                    boxOk: fv ? getComputedStyle($('spRow')).display === 'none' : (b.bottom <= k.top + .5 && $('spChord').textContent !== ''),
                    tap: ['spPlay', 'spFast', 'spViewBtn', 'spSel'].every(id => { const e = $(id), q = r(e); return document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2) === e || e.contains(document.elementFromPoint(q.left + q.width / 2, q.top + q.height / 2)); })}; })()''')
    for (w, h, land) in [(915, 412, True), (800, 360, True), (1024, 768, True), (768, 1024, False), (390, 844, False)]:
        for fall in (True, False):
            L = layout(w, h, fall); tag = f"{w}x{h} {'rain' if fall else 'hand'}"
            print(f"  {tag}: topbar {L['top']}px rows={L['rows']} kb {L['kb']}px fall {L['fall']}px share {L['share']:.0%}", flush=True)
            check(f'{tag}: chord line above keys (hand) / hidden (rain); keyboard on screen; controls tappable', L['boxOk'] and L['fits'] and L['tap'], L)
            if fall: check(f'{tag}: rain starts at the top, under the bar', L['fallTop'] <= 1, L['fallTop'])
            if land:
                check(f'{tag}: top bar is one row', L['rows'] == 1)
                check(f'{tag}: keyboard + fall >= {"90" if fall else "65"}% of height', L['share'] >= (.9 if fall else .65), f"{L['share']:.0%}")
            pg.screenshot(path=os.path.join(os.environ.get('TEMP', '.'), f"nn_{w}x{h}_{'rain' if fall else 'hand'}.png"))
    # other modes still fine
    pg.evaluate("document.querySelector('.home').click()")
    check('no console errors', not errs, errs[:3])
    b.close()
srv.shutdown()
print('FAILED: ' + ', '.join(fails) if fails else 'ALL PASS')
print('DONE')
sys.exit(1 if fails else 0)
