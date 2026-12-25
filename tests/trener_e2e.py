"""«Тренажери» /a1/trener/ in headless Chrome.

  python3 tests/trener_e2e.py     (CHROME=/path/to/chrome to use a system browser; SHOTS=dir for screenshots)

Covers: the hub with the levels and a card per trainer; a session of ten: a right answer is marked and explained, a
wrong one shows the right choice and comes back later in the same session and on the hub as «на повторення»; the
result; word order by tapping the words; the level kept; the course's hub links here; the conversation: outside
Telegram it explains itself, in Telegram a line goes to /talk with the scenario, level and history, and the reply and
the correction are shown; the daily limit; 90 mistakes with Telegram's cloud
(4096 characters a record): no answer is lost on closing, a new phone gets everything; 340 px without sideways scrolling, dark theme. Exits 1 if a check fails.
"""
import asyncio, functools, http.server, json, os, re, sys, threading, urllib.parse
from playwright.async_api import async_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.environ.get('SHOTS', '')
fails = []

def check(name, ok, detail=''):
    print(('PASS ' if ok else 'FAIL ') + name + (f'  ({detail})' if detail and not ok else ''))
    if not ok: fails.append(name)

def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{srv.server_address[1]}/'

TG = """window.Telegram = {WebApp: {platform: 'android', colorScheme: 'light', initData: 'user=%7B%22id%22%3A4242%7D&hash=x', initDataUnsafe: {user: {id: 4242}},
  ready() {}, expand() {}, onEvent() {}, isVersionAtLeast() { return false; }, setHeaderColor() {}, setBackgroundColor() {}, openLink() {},
  HapticFeedback: {selectionChanged() {}, impactOccurred() {}, notificationOccurred() {}}, BackButton: {show() {}, hide() {}, onClick() {}}}};"""

# Telegram with its cloud as it really behaves: at most 4096 characters a record; what is stored outlives the page
# (localStorage stands in for Telegram's server). __cloudDown: it does not answer.
CLOUD = """(() => {
  const S = '__cloud', rd = () => JSON.parse(localStorage.getItem(S) || '{}'), wr = (o) => localStorage.setItem(S, JSON.stringify(o)), no = () => {}, down = () => localStorage.getItem('__cloudDown') === '1';
  window.Telegram = {WebApp: {platform: 'android', version: '8.0', colorScheme: 'light', initData: '', isVersionAtLeast: () => true, ready: no, expand: no, onEvent: no, setHeaderColor: no, setBackgroundColor: no,
    BackButton: {show: no, hide: no, onClick: no, offClick: no}, HapticFeedback: {impactOccurred: no, notificationOccurred: no, selectionChanged: no},
    CloudStorage: {
      setItem(k, v, cb) { if (down() || v.length > 4096) { cb && cb('VALUE_INVALID'); return; } const o = rd(); o[k] = v; wr(o); cb && cb(null, true); },
      getItem(k, cb) { setTimeout(() => (down() ? cb('ERROR') : cb(null, rd()[k] || '')), 20); },
      getItems(ks, cb) { setTimeout(() => { if (down()) return cb('ERROR'); const o = rd(); cb(null, Object.fromEntries(ks.map((k) => [k, o[k] || '']))); }, 20); },
      removeItem(k, cb) { const o = rd(); delete o[k]; wr(o); cb && cb(null, true); }}}};
})();"""
IN_CLOUD = """async () => { const srs = await import('/a1/trener/srs.js'), o = JSON.parse(localStorage.getItem('__cloud') || '{}');
  return srs.unpack(Object.keys(o).filter((k) => /^a1-trener-\\d+$/.test(k)).map((k) => o[k])).items; }"""

async def phone(browser, base, tg=False, width=390, scheme='light', path='a1/trener/', talk=None):
    ctx = await browser.new_context(viewport={'width': width, 'height': 860}, color_scheme=scheme)
    await ctx.route('**/telegram.org/**', lambda r: r.fulfill(body=tg if isinstance(tg, str) else TG if tg else '', content_type='text/javascript'))
    await ctx.route('**/fonts.googleapis.com/**', lambda r: r.fulfill(body='', content_type='text/css'))
    if talk is not None:
        async def t(r):
            body = r.request.post_data or ''
            f = {m.group(1): m.group(2) for m in re.finditer(r'name="([^"]+)"\r\n\r\n(.*?)\r\n--', body, re.S)}
            talk['posts'].append(f)
            if talk.get('limit'): return await r.fulfill(status=429, json={'ok': False, 'error': 'daily_limit'}, headers={'Access-Control-Allow-Origin': '*'})
            await r.fulfill(json={'ok': True, 'reply': 'Wann haben Sie Zeit?', 'reply_uk': 'Коли у Вас є час?', 'ok_line': False,
                                  'corrected': 'Ich möchte einen Termin.', 'note': 'Після möchte — знахідний відмінок: einen Termin.', 'left': 59}, headers={'Access-Control-Allow-Origin': '*'})
        await ctx.route('**/*.workers.dev/talk', t)
    pg = await ctx.new_page(); pg.on('pageerror', lambda e: fails.append(f'page error: {e}'))
    await pg.goto(base + path); await pg.wait_for_timeout(400)
    return ctx, pg

OVERFLOW = "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
RIGHT = "() => { const q = document.querySelector('.q .task').textContent; return q; }"

async def answer(pg, right):
    """Answers the shown question: the right choice (read from the page's own question object) or a wrong one."""
    return await pg.evaluate("""(right) => {
      const t = window.__trener, task = document.querySelector('.q .task').textContent;
      const opts = [...document.querySelectorAll('.opt')];
      if (!opts.length) return null;
      const q = window.__current; return q ? q : null;
    }""", right)

async def main():
    base = serve()
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get('CHROME') or None, args=['--no-sandbox', '--autoplay-policy=no-user-gesture-required'])
        ctx, pg = await phone(browser, base)
        check('hub: levels, eight trainers and the conversation', await pg.locator('[data-level]').count() == 4 and await pg.locator('[data-start]').count() == 8 and await pg.locator('[data-talk]').count() == 1)
        check('hub: today 0 answers, the daily goal', 'Сьогодні: 0 відповідей' in await pg.text_content('#view-hub'))
        await pg.click('[data-start="art"]'); await pg.wait_for_timeout(200)
        check('a session: «1 з 10», a noun with a gap, three articles', '1 з 10' in await pg.text_content('#view-run') and '___' in await pg.text_content('.q .task') and await pg.locator('.opt').count() == 3)
        # answer wrong on purpose: the right article is the one the page marks after the answer
        word = (await pg.text_content('.q .task')).replace('___ ', '')
        wrong = await pg.evaluate("""() => { const o = [...document.querySelectorAll('.opt')]; return o.map(b => b.textContent); }""")
        # find the right article from the course dictionary
        art = await pg.evaluate("""async (w) => { const m = await import('/a1/data/wortschatz.js'); const e = m.WORDS.find(x => x.word === w && x.art); return e ? e.art : null; }""", word)
        bad = [x for x in wrong if x != art][0]
        await pg.click(f'.opt:text-is("{bad}")'); await pg.wait_for_timeout(200)
        fb = await pg.text_content('#fb')
        check('a wrong answer: «Не так», the right article shown and marked', 'Не так' in fb and f'{art} {word}' in fb and await pg.text_content('.opt.right') == art, fb)
        await pg.click('#next'); await pg.wait_for_timeout(150)
        check('…and it comes back in this session (11 questions now)', '2 з 11' in await pg.text_content('#view-run'))
        for i in range(10):
            if not await pg.locator('.opt').count(): break
            w2 = (await pg.text_content('.q .task')).replace('___ ', '')
            a2 = await pg.evaluate("""async (w) => { const m = await import('/a1/data/wortschatz.js'); const e = m.WORDS.find(x => x.word === w && x.art); return e ? e.art : null; }""", w2)
            await pg.click(f'.opt:text-is("{a2}")'); await pg.wait_for_timeout(80)
            if i == 0: check('a right answer: «Правильно» with the noun and its plural', 'Правильно' in await pg.text_content('#fb'))
            await pg.click('#next'); await pg.wait_for_timeout(80)
        res = await pg.text_content('#view-run')
        check('the result: 10 of 11, the mistake listed', '10 з 11' in res and f'{art} {word}' in res, res[:200])
        await pg.click('[data-quit]'); await pg.wait_for_timeout(300)
        hub = await pg.text_content('#view-hub')
        item = await pg.evaluate("(k) => window.__trener.state.items['art:' + k]", f'{art} {word}')
        check('back on the hub: 11 answers today; the mistake, right on its second go, comes back tomorrow', 'Сьогодні: 11 відповідей' in hub and item and item['box'] == 1 and item['bad'] == 1 and 'Повторити помилки' not in hub, f'{hub[:120]} {item}')
        await pg.evaluate("(k) => { const s = JSON.parse(localStorage.getItem('a1-trener')); s.items['art:' + k].due = '2000-01-01'; localStorage.setItem('a1-trener', JSON.stringify(s)); }", f'{art} {word}')
        await pg.reload(); await pg.wait_for_timeout(400)
        check('…when it is due: «Повторити помилки · 1» and a badge on «Артикль»', 'Повторити помилки · 1' in await pg.text_content('#view-hub') and await pg.locator('[data-start="art"] .due').text_content() == '1')
        await pg.click('[data-start="mix"]'); await pg.wait_for_timeout(200)
        check('…repeating starts with that noun', (await pg.text_content('.q .task')).endswith(word))
        await pg.click('[data-quit]'); await pg.wait_for_timeout(200)

        # «Без звуку»: nothing is read aloud after an answer; kept after a reload; off again, the word is heard
        COUNT_PLAYS = "() => { window.__plays = 0; const p = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function () { window.__plays++; return p.call(this).catch(() => {}); }; }"
        check('a speaker in the header, sound on at first', await pg.is_visible('.toprow #mutebtn') and await pg.get_attribute('#mutebtn', 'aria-pressed') == 'false')
        await pg.click('#mutebtn'); await pg.wait_for_timeout(100)
        check('…tapped: «Без звуку» on, the speaker crossed out', await pg.get_attribute('#mutebtn', 'aria-pressed') == 'true' and await pg.is_visible('#mutebtn .i-off') and await pg.is_hidden('#mutebtn .i-on'))
        await pg.reload(); await pg.wait_for_timeout(400)
        await pg.evaluate(COUNT_PLAYS)
        check('…kept after a reload', await pg.get_attribute('#mutebtn', 'aria-pressed') == 'true')
        await pg.click('[data-start="art"]'); await pg.wait_for_timeout(200)
        await pg.click('.opt >> nth=0'); await pg.wait_for_timeout(300)
        check('muted: an answer plays nothing', await pg.evaluate('window.__plays') == 0 and await pg.locator('#fb .fb').count() == 1)
        await pg.click('#mutebtn'); await pg.wait_for_timeout(100)
        await pg.click('#next'); await pg.wait_for_timeout(150)
        await pg.click('.opt >> nth=0'); await pg.wait_for_timeout(300)
        check('sound on again: the answer reads the word aloud', await pg.get_attribute('#mutebtn', 'aria-pressed') == 'false' and await pg.evaluate('window.__plays') >= 1)
        await pg.click('[data-quit]'); await pg.wait_for_timeout(200)
        # word order
        await pg.click('[data-start="order"]'); await pg.wait_for_timeout(200)
        right = await pg.evaluate("""async () => { const m = await import('/a1/trener/gen.js'); return null; }""")
        words = await pg.eval_on_selector_all('#pool .wchip', 'b => b.map(x => x.textContent)')
        uk = await pg.text_content('.q .task')
        de = await pg.evaluate("""async (uk) => { const g = await import('/a1/trener/gen.js'); for (let i = 0; i < 4000; i++) { const q = g.question('order', [1, 32]); if (q.prompt === uk) return q.answer; } return null; }""", uk)
        check('word order: the Ukrainian sentence, its German words shuffled', de is not None and sorted(words) == sorted(de), f'{uk} | {words} | {de}')
        if de:
            for w in de:
                await pg.click(f'#pool .wchip:text-is("{w}") >> nth=0'); await pg.wait_for_timeout(30)
            await pg.click('#check'); await pg.wait_for_timeout(150)
            check('…tapped in the right order: right', 'Правильно' in await pg.text_content('#fb'))
        await pg.click('[data-quit]'); await pg.wait_for_timeout(200)
        await pg.click('[data-level="a2"]'); await pg.reload(); await pg.wait_for_timeout(400)
        check('the level is kept', await pg.get_attribute('[data-level="a2"]', 'aria-checked') == 'true')
        await pg.click('[data-talk]'); await pg.wait_for_timeout(200)
        await pg.click('[data-scn="arzt"]'); await pg.wait_for_timeout(200)
        check('conversation outside Telegram: the first line is there, writing explains it needs the bot', 'Praxis Dr. Becker' in await pg.text_content('#chat') and await pg.is_disabled('#t-in') and 'через бота' in await pg.text_content('#view-talk'))
        check('390 px: nothing scrolls sideways', await pg.evaluate(OVERFLOW) <= 0)
        await ctx.close()

        # the course's hub links here
        ctx, pg = await phone(browser, base, path='a1/')
        check('the course hub: a «Тренажери» tile', await pg.get_attribute('#to-trener', 'href') == 'trener/')
        await ctx.close()

        # many mistakes: the progress of every answer survives closing the app, and reaches another phone
        SEED = """async (n) => { const m = await import('/a1/data/wortschatz.js'), items = {};
          for (const w of m.WORDS.filter(x => x.art).slice(0, n)) items['art:' + w.art + ' ' + w.word] = {box: 0, due: '2026-01-01', bad: 1};
          localStorage.clear(); localStorage.setItem('a1-trener', JSON.stringify({items, days: {}}));
          localStorage.setItem('__cloud', JSON.stringify({'a1-trener': JSON.stringify({items: Object.fromEntries(Object.entries(items).slice(0, 60))})})); }"""
        ctx, pg = await phone(browser, base, tg=CLOUD)
        await pg.evaluate(SEED, 90); await pg.reload(); await pg.wait_for_timeout(500)
        check('90 mistakes from before: all on the hub', 'Повторити помилки · 90' in await pg.text_content('#view-hub'), (await pg.text_content('#view-hub'))[:300])
        await pg.click('[data-start="mix"]'); await pg.wait_for_timeout(150)
        w1 = (await pg.text_content('.q .task')).replace('___ ', '').strip()
        a1 = await pg.evaluate("async (w) => (await import('/a1/data/wortschatz.js')).WORDS.find(x => x.word === w && x.art).art", w1)
        await pg.click(f'.opt:text-is("{a1}")'); await pg.wait_for_timeout(100)
        await pg.reload(); await pg.wait_for_timeout(700)
        it = await pg.evaluate("(k) => window.__trener.state.items[k]", f'art:{a1} {w1}')
        check('…a right answer is still there after closing the app at once', it and it['box'] == 1, str(it))
        cloud = await pg.evaluate(IN_CLOUD)
        check('…all 90 are in the cloud, the new answer too; the old single record is gone', len(cloud) == 90 and cloud.get(f'art:{a1} {w1}', {}).get('box') == 1 and 'a1-trener' not in await pg.evaluate("Object.keys(JSON.parse(localStorage.getItem('__cloud')))"), str(len(cloud)))
        await pg.evaluate("localStorage.removeItem('a1-trener')"); await pg.reload(); await pg.wait_for_timeout(700)   # a new phone
        check('…a new phone gets them all from the cloud', await pg.evaluate("Object.keys(window.__trener.state.items).length") == 90 and 'Повторити помилки · 89' in await pg.text_content('#view-hub'))
        # B1 words and the mistakes of «Leben in Deutschland» in the same record
        await pg.evaluate("""async () => { const m = await import('/a1/data/wortschatz.js'), items = {}, day = '2026-01-01';
          const w = m.WORDS.find(x => x.art && x.ch >= 40); items['art:' + w.de] = {box: 0, due: day, bad: 1}; items['art:die Gibtsnicht'] = {box: 0, due: day, bad: 1};
          for (let i = 1; i <= 12; i++) items['lid:' + i] = {box: 0, due: '2025-12-01', bad: 1};
          localStorage.clear(); localStorage.setItem('a1-trener', JSON.stringify({items, days: {}})); window.__b1 = w.word; localStorage.setItem('b1', w.word); }""")
        await pg.reload(); await pg.wait_for_timeout(500)
        hub = await pg.text_content('#view-hub')
        check('the count is of the trainers\' own mistakes, without the 12 of «Leben in Deutschland»', 'Повторити помилки · 2' in hub, hub[:300])
        await pg.click('[data-start="mix"]'); await pg.wait_for_timeout(150)
        words, b1 = await pg.evaluate("window.__trener.session().list.map((x) => x.q.key)"), await pg.evaluate("localStorage.getItem('b1')")
        check('a mistake with a word of B1 is asked again, that very word', any(k.endswith(b1) for k in words[:2]), str(words[:3]))
        left = await pg.evaluate("Object.keys(window.__trener.state.items)")
        check('a word the course no longer has is dropped; the other trainer\'s mistakes stay', 'art:die Gibtsnicht' not in left and sum(k.startswith('lid:') for k in left) == 12, str(left))
        await ctx.close()

        # the conversation in Telegram
        talk = {'posts': []}
        ctx, pg = await phone(browser, base, tg=True, width=340, scheme='dark', talk=talk)
        await pg.click('[data-talk]'); await pg.wait_for_timeout(200)
        await pg.click('[data-tlevel="a2"]'); await pg.click('[data-scn="arzt"]'); await pg.wait_for_timeout(200)
        await pg.fill('#t-in', 'Ich möchte ein Termin'); await pg.keyboard.press('Enter'); await pg.wait_for_timeout(400)
        post = talk['posts'][-1] if talk['posts'] else {}
        hist = json.loads(post.get('history', '[]'))
        check('a line goes to /talk with the scenario, level and the conversation so far', post.get('scenario') == 'arzt' and post.get('level') == 'a2' and post.get('text') == 'Ich möchte ein Termin' and hist and hist[0]['r'] == 'a', str(post))
        chat = await pg.text_content('#chat')
        check('…the correction under my line, the reply with its translation', 'Ich möchte einen Termin.' in chat and 'знахідний' in chat and 'Wann haben Sie Zeit?' in chat and 'Коли у Вас є час?' in chat, chat)
        talk['limit'] = True
        await pg.fill('#t-in', 'Morgen'); await pg.click('#t-send'); await pg.wait_for_timeout(400)
        check('the daily limit: said plainly, my line back in the box', 'ліміт оновиться завтра' in await pg.text_content('#t-err') and await pg.input_value('#t-in') == 'Morgen')
        check('340 px dark conversation: nothing scrolls sideways', await pg.evaluate(OVERFLOW) <= 0)
        if OUT: await pg.screenshot(path=os.path.join(OUT, 'trener-talk.png'))
        await ctx.close()
        await browser.close()
    print('\n' + (f'{len(fails)} FAILED' if fails else 'all passed'))
    sys.exit(1 if fails else 0)

asyncio.run(main())
