"""Headless check: the game menu is portrait-only on phones; games still work in landscape.
Usage: python checks/menu_orientation_check.py   Prints PASS/FAIL per check and DONE."""
import sys, os, threading, functools, http.server, socketserver
from playwright.sync_api import sync_playwright
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=REPO); H.log_message = lambda *a: None
srv = socketserver.TCPServer(('127.0.0.1', 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
fails = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f'  ({info})' if info else ''), flush=True)
    if not ok: fails.append(name)
COVER = "getComputedStyle(document.getElementById('turnUp')).display !== 'none' && document.elementFromPoint(innerWidth / 2, innerHeight / 2).closest('#turnUp') !== null"
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    for (w, h, want) in [(915, 412, True), (800, 360, True), (412, 915, False), (1280, 800, False), (1024, 768, False)]:
        pg = b.new_page(viewport={'width': w, 'height': h})
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script("if(!localStorage.getItem('noteNinjas1')) localStorage.setItem('noteNinjas1', JSON.stringify({stCat:'songs', me:{}}))")
        pg.goto(f'http://127.0.0.1:{port}/?nntest'); pg.wait_for_function('window.__nn')
        check(f'{w}x{h} title: turn prompt {"shown, nothing to tap under it" if want else "hidden"}', pg.evaluate(COVER) == want)
        pg.evaluate("document.getElementById('letsgo').click()"); pg.wait_for_function("!document.getElementById('picker').hidden", timeout=15000); pg.wait_for_timeout(500)
        vis = pg.evaluate("!document.getElementById('picker').hidden")
        check(f'{w}x{h} menu: turn prompt {"shown" if want else "hidden"}', vis and pg.evaluate(COVER) == want)
        pg.evaluate("document.querySelector('[data-play=\"st\"]').click()"); pg.wait_for_timeout(400)
        check(f'{w}x{h} Songs screen opens, no prompt over it', pg.evaluate("!document.getElementById('st').hidden && getComputedStyle(document.getElementById('spTop')).display !== 'none'") and not pg.evaluate(COVER))
        pg.evaluate("document.querySelector('#spTop .home').click()"); pg.wait_for_timeout(600)
        check(f'{w}x{h} back to menu: prompt {"back" if want else "still hidden"}', pg.evaluate(COVER) == want)
        if want: pg.screenshot(path=os.path.join(os.environ.get('TEMP', '.'), f'nn_turn_{w}x{h}.png'))
        pg.close()
    check('no page errors', not errs, errs[:3])
    b.close()
srv.shutdown()
print('FAILED: ' + ', '.join(fails) if fails else 'ALL PASS'); print('DONE')
sys.exit(1 if fails else 0)
