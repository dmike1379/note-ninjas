"""Headless check: scores and names that come from the room database show as plain text, never run as code.
Usage: python checks/room_text_check.py   Prints PASS/FAIL per check and DONE."""
import threading, functools, http.server, socketserver, os
from playwright.sync_api import sync_playwright

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []
def check(name, ok, info=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f'  ({info})' if info else ''), flush=True)
    if not ok: fails.append(name)

H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=REPO)
H.log_message = lambda *a: None
srv = socketserver.TCPServer(('127.0.0.1', 0), H); port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BAD = '<img src=x onerror="window.__ran=1">'
with sync_playwright() as p:
    b = p.chromium.launch(args=['--mute-audio'])
    pg = b.new_page(viewport={'width': 915, 'height': 412})
    errs = []
    pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.add_init_script("Object.defineProperty(window,'speechSynthesis',{value:{speak(){},cancel(){},pause(){},resume(){},getVoices(){return []},addEventListener(){},speaking:false,pending:false,paused:false}})")
    pg.goto(f'http://127.0.0.1:{port}/?nntest')
    pg.wait_for_function('window.__nn')
    check('escH escapes all 5', pg.evaluate("window.__nn.escH(`<a href='x'>&\"`)") == '&lt;a href=&#39;x&#39;&gt;&amp;&quot;')
    r = pg.evaluate("""bad => { const T = window.__nn; T.setNet({uid:'me', set(){}, now: () => Date.now()}, {host:'me', players:{}});
        T.netEnd({game:'pq', pl:['a','b'], names:{a:bad, b:'Pal'}, scores:{a:bad, b:2}, res:{win:'b'}});
        const big = document.getElementById('ovBig');
        return {imgs: big.querySelectorAll('img').length, text: big.textContent}; }""", BAD)
    pg.wait_for_timeout(300)
    check('end screen: no tag made from a name or score', r['imgs'] == 0, r)
    check('end screen: the text shows as typed', BAD in r['text'], r['text'][:80])
    check('nothing ran', not pg.evaluate('!!window.__ran'))
    check('no page errors', not errs, errs[:3])
    b.close()
srv.shutdown()
print('FAILED: ' + ', '.join(fails) if fails else 'ALL PASS', flush=True)
print('DONE', flush=True)
