"""Keeps prices.json fresh for the Addesh app. Runs on GitHub several times a day.

The rule for every price: if it cannot be confirmed, it is not used. The last
confirmed price stays, with its real date, so the app never shows a guess."""
import copy, datetime as dt, html, json, os, re, statistics, sys, time
import urllib.error, urllib.parse, urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE, STATE = os.path.join(ROOT, 'prices.json'), os.path.join(ROOT, 'bot', 'state.json')
AGENT = 'AddeshPriceBot/1.0 (+https://github.com/Chris14444/addesh-prices)'
BEIRUT = ZoneInfo('Asia/Beirut')
FIX = os.environ.get('ADDESH_PAGES')            # a folder of saved pages, for tests
NOW = dt.datetime.fromisoformat(os.environ['ADDESH_NOW']) if os.environ.get('ADDESH_NOW') else dt.datetime.now(BEIRUT).replace(microsecond=0)
TODAY = NOW.date()

IPT = 'https://www.iptgroup.com.lb/ipt/en/our-stations/fuel-prices'
SOUK = 'https://soukcompare.com'
SPI = 'https://www.spinneyslebanon.com/default'
MOA = 'https://www.agriculture.gov.lb'
NEWS = [('An-Nahar', 'النهار', 'https://www.annahar.com/sitemap/sitemap-news.xml'),
        ('Al Modon', 'المدن', 'https://www.almodon.com/news-sitemap.xml')]
FRESH_PAGES = [SPI + '/fruits-vegetables/fresh-fruits.html', SPI + '/fruits-vegetables/fresh-vegetables/vegetables.html']

SHOPS = {'Tawfeer': 'taw', 'Hachem Superstore': 'hac', 'Spinneys': 'spi', 'Promarché': 'pro', 'La Valeur': 'lav', 'Le Charcutier': 'cha',
         'Faddoul Supermarket': 'fad', 'Storiom': 'sto', 'Metro Market': 'met', 'Al Makhazen': 'mak', 'Carrefour': 'car',
         'Fahed': 'fah', 'Fahed Supermarket': 'fah', 'Happy': 'hap', 'Happy Supermarket': 'hap', 'Bou Khalil': 'bou', 'Bou Khalil Supermarché': 'bou'}
# Spinneys sells these by the kilo: product number and exact name must both still match
LOOSE = {'apple': (3578, 'APPLE DOUBLE RED REGULAR'), 'avocado': (3509, 'AVOCADO LOCAL'), 'banana': (246408, 'BANANA BALADI'),
         'orange': (1301, 'ORANGE NAVEL EXTRA'), 'grapefruit': (1283, 'GRAPEFRUIT RUBY RED'), 'clementine': (5480, 'CLEMENTINE LOOSE'),
         'custard': (303921, 'CHERIMOYA ANONA LOCAL'), 'apple-green': (40390, 'APPLE GRANNY SMITH LOCAL'), 'apple-yellow': (4457, 'APPLE GOLDEN DELICI EXTRA'),
         'chestnut': (230316, 'CHESTNUT TURKEY EXTRA'), 'lemon': (1295, 'LEMON LOOSE'), 'zucchini': (1439, 'COURGETTES GREEN LOOSE'),
         'cucumber': (1463, 'CUCUMBER LOOSE'), 'potato': (1397, 'POTATO LOOSE'), 'beet': (1385, 'BEETROOT LOOSE'), 'onion': (2873, 'ONION WHITE LOCAL'),
         'tomato': (1457, 'TOMATO G1 EXTRA LOOSE'), 'pepper': (1475, 'CAPSICUM GREEN LOCAL'), 'pepper-col': (1478, 'CAPSICUM RED LOCAL'),
         'mushroom': (1451, 'MUSHROOM WHITE LOOSE'), 'carrot': (1388, 'CARROT LOOSE'), 'eggplant': (1445, 'EGGPLANT ROUND XTRA'),
         'eggplant-long': (1442, 'EGGPLANT LONG'), 'cauliflower': (49897, 'CAULIFLOWER WHITE'), 'garlic-imp': (36634, 'GARLIC LOOSE IMPORTED')}

# What a shop's own product name must say, so another product never slips in under the same page
MUST = {'oil': 'corn oil', 'uht': 'viva', 'labneh': 'labneh', 'coffee': 'cardamom', 'pasta': 'filini', 'tuna': 'tuna', 'water': 'water|tannourine',
        'persil': 'lavender', 'nescafe': 'classic', 'laban': 'laban', 'butter': 'unsalted', 'puck': 'cream cheese', 'hummus': 'chick ?peas',
        'bread': 'pita white', 'bread-small': 'pita white'}
SIZE = {'oil': 3000, 'uht': 1000, 'labneh': 900, 'coffee': 180, 'pasta': 500, 'tuna': 185, 'water': 6000, 'persil': 4000, 'nescafe': 190, 'laban': 2000,
        'butter': 400, 'puck': 200, 'hummus': 400}              # grams or milliliters

MON = {m: i for i, m in enumerate('january february march april may june july august september october november december'.split(), 1)}
MON |= {m[:3]: i for m, i in list(MON.items())}
MEN = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
MAR = ['', 'كانون الثاني', 'شباط', 'آذار', 'نيسان', 'أيار', 'حزيران', 'تموز', 'آب', 'أيلول', 'تشرين الأول', 'تشرين الثاني', 'كانون الأول']
AMON = [('كانون ?ال?[أا]?ثاني|كانون ثاني|كانون 2', 1), ('شباط', 2), ('[أآا]ذار', 3), ('نيسان', 4), ('[أا]يار', 5), ('حزيران', 6), ('تموز', 7), ('[أآا]ب', 8),
        ('[أا]يلول', 9), ('تشرين ?(?:ال)?[أا]ول', 10), ('تشرين ?(?:ال)?ثاني', 11), ('كانون ?(?:ال)?[أا]ول', 12)]

report = []                                      # what happened, in plain words


class Bad(Exception):
    """A page that could not be trusted."""


def say(*a):
    s = ' '.join(str(x) for x in a); report.append(s); print(s, flush=True)


# --- fetching politely ------------------------------------------------------
_robots, _last = {}, {}


def allowed(url):
    """Follows each site's robots.txt, wildcards included."""
    p = urllib.parse.urlsplit(url); host = p.scheme + '://' + p.netloc
    if host not in _robots:
        try: t = again(host + '/robots.txt').decode('utf-8', 'replace')
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) or e.code >= 500: raise Bad(f'{p.netloc} does not let us read its rules ({e.code})')
            t = ''
        rules, mine, named = [], False, False
        for l in t.splitlines():
            k, _, v = l.split('#')[0].partition(':'); k, v = k.strip().lower(), v.strip()
            if k == 'user-agent':
                mine = (mine and not named) or v == '*' or v.lower() in AGENT.lower(); named = False
            elif k in ('allow', 'disallow'):
                named = True
                if mine and v: rules.append((len(v), k == 'allow', re.compile(re.escape(v).replace(r'\*', '.*').replace(r'\$', '$'))))
        _robots[host] = rules
    path = p.path + ('?' + p.query if p.query else '')
    hit = [(n, ok) for n, ok, r in _robots[host] if r.match(path)]
    return max(hit)[1] if hit else True


def page_key(url): return re.sub(r'\W+', '_', urllib.parse.unquote(url))[-120:]


def raw(url, limit=14_000_000):
    if FIX:
        f = os.path.join(FIX, page_key(url))
        if not os.path.exists(f): raise urllib.error.HTTPError(url, 404, 'not saved', {}, None)
        return open(f, 'rb').read()
    host = urllib.parse.urlsplit(url).netloc
    time.sleep(max(0, _last.get(host, 0) + 2 - time.time()))
    q = urllib.request.Request(urllib.parse.quote(url, safe=':/?&=%#+~(),;@!$*\''), headers={'User-Agent': AGENT, 'Accept-Language': 'en,ar'})
    try:
        with urllib.request.urlopen(q, timeout=45) as r:
            if urllib.parse.urlsplit(r.geturl()).netloc.removeprefix('www.') != host.removeprefix('www.'): raise Bad(f'{host} sent us to another site')
            b = r.read(limit)
        if os.environ.get('ADDESH_SAVE'): os.makedirs(os.environ['ADDESH_SAVE'], exist_ok=True); open(os.path.join(os.environ['ADDESH_SAVE'], page_key(url)), 'wb').write(b)
        return b
    finally: _last[host] = time.time()


def again(url):
    """Tries a page three times: the internet hiccups."""
    for n in range(3):
        try: return raw(url)
        except urllib.error.HTTPError as e:
            if e.code < 500 or n == 2: raise
        except OSError:
            if n == 2: raise Bad(f'{urllib.parse.urlsplit(url).netloc} did not answer')
        time.sleep(0 if FIX else 10 * (n + 1))


def get(url, binary=False):
    if not allowed(url): raise Bad('the site asks programs not to read this page')
    try: b = again(url)
    except urllib.error.HTTPError as e: raise Bad(f'{urllib.parse.urlsplit(url).netloc} answered {e.code}')
    return b if binary else b.decode('utf-8', 'replace')


def text(s):
    s = re.sub(r'<(script|style)\b.*?</\1>', ' ', s, flags=re.S | re.I)
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def day(d, m, y): return dt.date(int(y), MON[m.lower()], int(d))
def iso(d): return d.isoformat()
def as_day(s): return dt.date.fromisoformat(s)
def num(s): return int(re.sub(r'\D', '', s))
def item(D, i): return next(x for x in D['items'] if x['id'] == i)


def move(a, b): return abs(b - a) / a if a else 9


def record(x, f, t, lo, hi):
    """Adds a confirmed price to an item's history. True if the price itself changed."""
    h = x['h']; last = h[-1] if h else None
    if last and iso(t) < last['t']: return False
    if last and (last['lo'], last['hi']) == (lo, hi) and x.get('src') != 'moa': last['t'] = max(last['t'], iso(t)); return False
    if last and last['f'] == iso(f) and last['t'] == iso(t): return False
    h.append({'f': iso(f), 't': iso(t), 'lo': lo, 'hi': hi}); del h[:-40]
    return not last or (last['lo'], last['hi']) != (lo, hi)


# --- fuel: IPT's official table, confirmed by a second site -----------------
def read_ipt():
    s = get(IPT)
    m = re.search(r'Weekly Fuel Prices.{0,80}?(\d{1,2}) / (\d{1,2}) / (20\d\d)', text(s))
    if not m: raise Bad('IPT: no date on the table')
    d = dt.date(int(m[3]), int(m[2]), int(m[1])); p = {}
    for i, k in (('p95', '95Octane'), ('p98', '98Octane'), ('dsl', 'Diesel'), ('gas', 'Gas')):
        r = re.findall(r'_tr' + k + r'">.*?priceSpanWidth">\s*([\d,]+) L\.L\.', s, re.S)
        if len(r) != 1 or not re.fullmatch(r'\d,\d{3},\d{3}|\d{3},\d{3}', r[0]): raise Bad(f'IPT: {i} is not readable')
        p[i] = num(r[0])
    if not TODAY - dt.timedelta(45) <= d <= TODAY + dt.timedelta(1): raise Bad(f'IPT: strange date {d}')
    if p['p98'] < p['p95'] or p['p98'] > 1.1 * p['p95'] or any(v % 1000 for v in p.values()): raise Bad(f'IPT: the prices do not fit together {p}')
    return d, p


def near(day_, set_):
    """'24 Dec' as a date close to today."""
    d, m = set_.split(); return min((dt.date(y, MON[m.lower()], int(d)) for y in (day_.year - 1, day_.year, day_.year + 1)), key=lambda x: abs((x - day_).days))


def read_souk_fuel():
    s = get(SOUK + '/fuel'); a = s.find('official prices</h2>'); out = {}
    if a < 0: raise Bad('SoukCompare fuel: table not found')
    for name, d, p in re.findall(r'<tr><td>([^<]+)<span class="s">[^<]*?set (\d{1,2} \w{3})\w*</span></td><td class="n num">LBP ([\d,]+)', s[a:s.find('</table>', a)]):
        i = {'95 octane': 'p95', '98 octane': 'p98', 'Diesel': 'dsl', 'Gas cylinder': 'gas'}.get(name.strip())
        if i: out[i] = (near(TODAY, d), num(p))
    g = re.search(r'Private generators, (\w+) (20\d\d)</h2>(.*?)</section>', s, re.S); gen = None
    if g:
        v = dict(re.findall(r'<span>([^<]+)</span><b class="num">LBP ([\d,]+)</b>', g[3])); mz = re.search(r'average mazout price of LBP ([\d,]+)', text(g[3]))
        k = {a: num(b) for a, b in v.items()}
        try: gen = dict(month=dt.date(int(g[2]), MON[g[1].lower()], 1), low=k['Price per kWh, in towns'], a5=k['Fixed monthly fee, 5 amperes'], a10=k['Fixed monthly fee, 10 amperes'], mazout=num(mz[1]))
        except (KeyError, TypeError): gen = None
    r = re.search(r'at LBP ([\d,]+) to the dollar', text(s))
    return out, gen, num(r[1]) if r else None


_articles = None


def articles():
    """Headlines of the last two days: (site, site in Arabic, address, title, date)."""
    global _articles
    if _articles is None:
        _articles = []
        for en, ar, u in NEWS:
            try: s = get(u)
            except Bad as e: say(f'news list {en}: {e}'); continue
            for b in re.findall(r'<url>(.*?)</url>', s, re.S):
                l, t, d = (re.search(p, b, re.S) for p in (r'<loc>\s*(.*?)\s*</loc>', r'<news:title>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</news:title>', r'<news:publication_date>(20\d\d-\d\d-\d\d)'))
                if l and t and d: _articles.append((en, ar, urllib.parse.unquote(html.unescape(l[1])), html.unescape(t[1]), as_day(d[1])))
    return _articles


EASTERN = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def digits(s):
    """All whole numbers of a text, whatever separator is used (2.134.000 or 2,134,000 or 2134000)."""
    s = s.translate(EASTERN)
    out = {num(x) for x in re.findall(r'\d{1,3}(?:[.,٬،]\d{3})+(?!\d)', s)}
    return out | {int(x) for x in re.findall(r'(?<![\d.,])\d{5,8}(?![\d.,]\d)', s)} | {num(x) for x in re.findall(r'(?<!\d)\d{4}[.,]000(?!\d)', s)}


def confirm(words, since, values):
    """The first news article since a date that contains these numbers: (which were found, article)."""
    best = (set(), None)
    for a in [a for a in articles() if a[4] >= since and re.search(words, a[3])][:5]:
        try: got = digits(text(get(a[2])))
        except Bad as e: say(f'news: {e}'); continue
        hit = {v for v in values if v in got}
        if len(hit) > len(best[0]): best = (hit, a)
        if len(hit) == len(set(values)): break
    return best


def fuel(D, S):
    d, p = read_ipt(); old = {i: item(D, i)['h'][-1] for i in p}
    if all(old[i]['lo'] == p[i] and iso(d) <= old[i]['t'] for i in p): return f'no newer list than {d}'
    if iso(d) < max(h['t'] for h in old.values()): raise Bad(f'IPT still shows the list of {d}')
    changed = {i: v for i, v in p.items() if v != old[i]['lo']}
    try: souk = read_souk_fuel()[0]
    except Bad as e: souk = {}; say(e)
    seen, art = confirm('محروق|بنزين|مازوت', d - dt.timedelta(1), changed.values()) if changed else (set(), None)
    took, wait, why = [], [], {}
    for i, v in p.items():
        o = old[i]['lo']
        by_news, by_souk = v in seen, i in souk and souk[i][1] == v
        limit = .35 if by_news else .10
        if v == o or ((by_news or by_souk) and move(o, v) <= limit): took.append(i); why[i] = 'news' if by_news else 'SoukCompare'
        else: wait.append(i)
    before = {i: old[i]['lo'] for i in p}
    for i in took: record(item(D, i), d, d, p[i], p[i])
    diff = {i: p[i] - before[i] for i in took if p[i] != before[i]}
    if diff and not wait: fuel_news(D, d, diff, art)
    if took: D['sources']['fuel'] |= {'en': 'Official price list, published by IPT', 'ar': 'التسعيرة الرسمية، عن IPT', 'url': IPT}
    if wait: raise Bad(f'waiting for a second source for {", ".join(f"{i} {p[i]:,}" for i in wait)}' + (f' (updated {", ".join(took)})' if took else ''))
    return f'list of {d}: {len(diff)} prices changed ' + str({i: why[i] for i in diff})


def put_news(D, n):
    """Newest first, one line per topic and day, nothing older than three weeks unless too few are left."""
    N = [x for x in D['news'] if not (x['id'] == n['id'] and x['d'] == n['d'])] + [n]
    N.sort(key=lambda x: x['d'], reverse=True)
    new = [x for x in N if as_day(x['d']) >= TODAY - dt.timedelta(21)]
    D['news'] = (new if len(new) >= 3 else N[:3])[:6]


def fuel_news(D, d, diff, art):
    en, ar = [], []
    w = {'p95': ('gasoline', 'البنزين'), 'dsl': ('mazout', 'المازوت'), 'gas': ('the gas cylinder', 'جرّة الغاز')}
    for i, (e, a) in w.items():
        if i in diff:
            n = f'{abs(diff[i]):,}'; up = diff[i] > 0
            en.append(f'{"raised" if up else "cut"} {e} by {n} LBP'); ar.append(f'{"رفع" if up else "نزّل"} {a} {n} ليرة')
    if not en: return
    E = en[0] if len(en) == 1 else ', '.join(en[:-1]) + ' and ' + en[-1]
    A = ' و'.join(ar)
    t = {'d': iso(d), 'id': max((i for i in w if i in diff), key=lambda i: abs(diff[i])), 'en': f'The {d.day} {MEN[d.month]} price list {E}.',
         'ar': f'جدول {d.day} {MAR[d.month]} {A}.', 'name': art[0] if art else 'IPT', 'url': art[2] if art else IPT}
    if art: t['name_ar'] = art[1]
    put_news(D, t)


# --- generators: the ministry's monthly tariff ------------------------------
def gen(D, S):
    _, g, rate = read_souk_fuel()
    if rate and rate != D['rate']: S['alerts']['rate'] = f'The dollar rate may have changed: SoukCompare now uses {rate:,} LBP, the app uses {D["rate"]:,}.'
    else: S['alerts'].pop('rate', None)
    if not g: raise Bad('the generator tariff is not readable')
    if iso(g['month']) <= D['gen']['month']: return f'no newer tariff than {D["gen"]["month"][:7]}'
    o = D['gen']; step = g['a10'] - g['a5']
    if g['month'] > TODAY or not 10000 < g['low'] < 400000 or not 50000 < step < g['a5'] * 2: raise Bad(f'strange tariff {g}')
    # the tariff follows the price of mazout, so the two must move together
    S.setdefault('gen_ratio', 50382 / 2536417); r = g['low'] / g['mazout']
    seen, art = confirm('مولد|المولّد', g['month'], [g['low']])
    ok = seen or (abs(r / S['gen_ratio'] - 1) < .04 and move(o['low'], g['low']) < .35)
    if not ok or move(o['low'], g['low']) > .6: raise Bad(f'waiting for a second source for the {g["month"]:%B} tariff, {g["low"]:,}')
    hi = round(g['low'] * 1.1); end = (g['month'].replace(day=28) + dt.timedelta(4)).replace(day=1) - dt.timedelta(1)
    D['gen'] = {'month': iso(g['month']), 'low': g['low'], 'high': hi, 'base': g['a5'], 'step': step}; S['gen_ratio'] = r
    x = item(D, 'gen'); record(x, g['month'], end, g['low'], hi)
    x['note_en'] = f'{g["low"]:,} below 700 m, {hi:,} above. A fixed fee comes on top, so check the whole bill.'
    x['note_ar'] = f'{g["low"]:,} تحت الـ700 متر و{hi:,} فوقها. وفي رسم ثابت كمان، فافحص الفاتورة كلّها.'
    D['sources']['gen'] |= {'en': f'Official tariff for {g["month"]:%B}, reported by SoukCompare', 'ar': f'تسعيرة {MAR[g["month"].month]} الرسمية، عن SoukCompare', 'url': SOUK + '/fuel'}
    return f'new tariff for {g["month"]:%B}: {g["low"]:,}'


# --- supermarkets -----------------------------------------------------------
def sizes(name):
    """Pack sizes written in a product name, in grams or milliliters."""
    k = {'kg': 1000, 'g': 1, 'gr': 1, 'grs': 1, 'l': 1000, 'lt': 1000, 'ml': 1, 'cl': 10}
    return {round(float(n.replace(',', '.')) * k[u.lower()]) for n, u in re.findall(r'(\d+(?:[.,]\d+)?) ?(kg|grs?|g|ml|cl|lt?)\b', name, re.I)}


def read_good(g, rate, days=None):
    """One product page: {shop: (price, shop's own page)}. Three figures on the page must agree for every shop."""
    s = get(g['url']); led = {}
    for j in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', s, re.S):
        try: j = json.loads(j)
        except ValueError: continue
        if isinstance(j, dict) and j.get('@type') == 'Product':
            name = j['name']
            for o in j['offers'].get('offers', []):
                if o['priceCurrency'] == 'USD': led[(o['seller']['name'], o['url'])] = round(float(o['price']), 2)
    if not led: raise Bad(f'{g["id"]}: no prices on the page')
    out = {}
    for r in re.split(r'<div class="row[^"]*"[^>]*>', s)[1:]:
        a = re.search(r'data-rp="([^"]+)"', r); c = re.search(r'Checked (\d{1,2}) (\w+) (20\d\d)', r); b = re.search(r'<b class="num">\$([\d.,]+)</b><small class="num">([\d,]+) LBP', r)
        if not (a and b and c): continue
        q = json.loads(html.unescape(a[1])); i = SHOPS.get(q['store']); p = round(float(q['price']), 2)
        if not i: continue
        if led.get((q['store'], q['url'])) != p or round(float(b[1].replace(',', '')), 2) != p or abs(num(b[2]) / (p * rate) - 1) > .02: continue
        n = html.unescape((re.search(r'<div class="nm">([^<]*)', r) or ['', ''])[1])
        if not re.search(MUST.get(g['id'], '.'), n, re.I) or (sizes(n) and sizes(name) and not sizes(n) & sizes(name)):
            say(f'shops {g["id"]}: left out {q["store"]}, it sells "{n}"'); continue
        if (TODAY - day(*c.groups())).days > 3 or day(*c.groups()) > TODAY + dt.timedelta(1): continue
        if i not in out or p < out[i][0]: out[i] = (p, q['url'])
        if days is not None: days.append(day(*c.groups()))
    return name, out


def shelf_price(url):
    """The price on Spinneys' own product page."""
    s = get(url); m = re.search(r'<meta property="product:price:amount" content="([\d.]+)"', s); c = re.search(r'product:price:currency"\s+content="(\w+)"', s)
    if not m or not c or c[1] != 'USD': raise Bad('no price on the shelf page')
    return round(float(m[1]), 2)


def hold(S, key, v, after=1):
    """A surprising price must be seen again on another day before it is used."""
    w = S['waiting'].get(key)
    if w and w['v'] == v and (TODAY - as_day(w['d'])).days >= after: S['waiting'].pop(key); return True
    if not w or w['v'] != v: S['waiting'][key] = {'v': v, 'd': iso(TODAY)}
    return False


def shops(D, S):
    if S.get('shops_day') == iso(TODAY): return 'already checked today'
    P = D['shops']; new, links, first = {}, {}, S.setdefault('good_names', {})
    for g in P['goods']:
        try: name, got = read_good(g, D['rate'])
        except (Bad, KeyError, ValueError, TypeError) as e: say(f'shops {g["id"]}: {e}'); continue
        if first.setdefault(g['id'], name) != name or SIZE.get(g['id']) not in sizes(name): say(f'shops {g["id"]}: the page is now about "{name}"'); continue
        new[g['id']] = {i: p for i, (p, _) in got.items()}; links[g['id']] = got.get('spi', (0, ''))[1]
    if len(new) < len(P['goods']) * .6: raise Bad(f'only {len(new)} of {len(P["goods"])} products could be read')
    # test the collected prices against Spinneys' own shelves
    same, off = 0, []
    for i, u in links.items():
        if not u.startswith(SPI + '/'): continue
        try: v = shelf_price(u)
        except (Bad, ValueError) as e: continue
        if abs(v - new[i]['spi']) < .011: same += 1
        else: off.append(f'{i} {new[i]["spi"]}/{v}'); new[i]['spi'] = v
    if len(off) > max(2, same): raise Bad(f'the collected prices do not match the shelves: {off}')
    held, seen = [], P.setdefault('seen', {})
    for g in P['goods']:
        if g['id'] not in new: continue
        old, got, out = g['p'], new[g['id']], {}
        mid = statistics.median(got.values()) if got else 0
        for i, p in got.items():
            k = f'{g["id"]}/{i}'
            if not .5 <= p / mid <= 2: held.append(f'{k} {p} (others about {mid})'); continue                  # another size or a typing mistake
            if i in old and move(old[i], p) > .3 and not hold(S, k, p): held.append(f'{k} {old[i]}→{p}'); continue
            S['waiting'].pop(k, None); out[i] = p
        for i, p in old.items():                                                                              # shops this program cannot read keep their price for 3 days
            if i not in out and i not in got and i in seen and (TODAY - as_day(seen[i])).days <= 3: out[i] = p
        if len(out) >= 4: g['p'] = dict(sorted(out.items(), key=lambda x: x[1]))
    P['d'] = iso(TODAY)
    if len(new) == len(P['goods']): S['shops_day'] = iso(TODAY)          # collected once a night, so one good reading a day is enough
    live = {i for g in P['goods'] for i in g['p']}
    for s in P['stores']:
        if s['id'] in live: s.pop('wait', None)
        else: s['wait'] = 1
    if held: say('shops, held back:', '; '.join(held))
    return f'{sum(len(v) for v in new.values())} prices, {same} of {same + len(off)} matched Spinneys\' own shelves'


def basket(D, S):
    s = get(SOUK + '/basket-index'); m = re.search(r'On (\d{1,2}) (\w+) (20\d\d) the 20-item', text(s))
    if not m: raise Bad('no date on the basket page')
    d = day(*m.groups()); v = {}
    if not 0 <= (TODAY - d).days <= 2: raise Bad(f'the basket is from {d}')
    for n, k, p in re.findall(r'<tr[^>]*><td>([^<]+)(?:<span[^>]*>[^<]*</span>)?</td><td class="n num">(\d+) / 20</td><td class="n num">\$([\d.]+)</td>', s):
        if k == '20' and n.strip() in SHOPS: v[SHOPS[n.strip()]] = round(float(p), 2)
    q = re.search(r'basket cost \$([\d.]+) at .{2,40}? and \$([\d.]+) at', text(s))
    if not q or not v or (round(float(q[1]), 2), round(float(q[2]), 2)) != (min(v.values()), max(v.values())): raise Bad('the basket table and its text do not agree')
    x = D['shops']['index']
    if len(v) < 3: raise Bad(f'only {len(v)} full baskets')
    jump = [i for i in v if i in x['v'] and move(x['v'][i], v[i]) > .12]
    if jump and not all([hold(S, 'basket/' + i, v[i]) for i in jump]): raise Bad(f'the basket moved a lot at {jump}, checking again tomorrow')
    v = dict(sorted(v.items(), key=lambda q: q[1])); lo, hi = min(v.values()), max(v.values()); D['shops']['index'] = {'d': iso(d), 'v': v}
    b = item(D, 'basket'); h = {'f': iso(d), 't': iso(d), 'lo': lo, 'hi': lo}
    b['h'] = [q for q in b['h'] if q['t'] < iso(d)][-39:] + [h]
    n = next(q for q in D['shops']['stores'] if q['id'] == next(iter(v)))
    WE, WA = {3: 'three', 4: 'four', 5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine'}, {3: 'بتلات', 4: 'بأربع', 5: 'بخمس', 6: 'بست', 7: 'بسبع', 8: 'بتمن', 9: 'بتسع'}
    c = len(v); b['note_en'] = f'The same 20 items at {WE.get(c, c)} supermarkets. {n["en"]} was cheapest, ${hi - lo:.2f} below the dearest.'
    b['note_ar'] = f'نفس الـ20 غرض {WA.get(c, f"بـ{c}")} سوبرماركات. {n["ar"]} كان الأرخص، بفرق {hi - lo:.2f}$ عن الأغلى.'
    return f'{c} full baskets, cheapest ${lo}'


def loose(D, S):
    """Fresh food by the kilo, from Spinneys' own pages."""
    got = {}
    for u in FRESH_PAGES:
        s = re.sub(r'\s+', ' ', get(u))
        for p in re.split(r'<li[^>]*class="[^"]*product-item\b', s)[1:]:
            m = re.search(r'data-prod-id="(\d+)" data-prod-name="([^"]*)" data-prod-price="([\d.]+)"', p); w = re.search(r'weight_number">\s*1\s*</span>\s*KG', p); a = re.search(r'data-price-amount="([\d.]+)" data-price-type="finalPrice"', p)
            if m and w and a and float(m[3]) == float(a[1]): got[int(m[1])] = (html.unescape(m[2]).strip(), round(float(a[1]), 2))
    if len(got) < 25: raise Bad(f'only {len(got)} fresh products on the Spinneys pages')
    F = D['shops']['fresh']; e = next((x for x in F if x['s'] == 'spi'), None); old = e['p'] if e else {}; out, held = {}, []
    for i, (n, name) in LOOSE.items():
        if n not in got or got[n][0] != name: continue
        p = got[n][1]; h = item(D, i)['h'][-1]; mid = (h['lo'] + h['hi']) / 2 / D['rate']; k = 'spi/' + i
        if not .2 <= p / mid <= 5: held.append(f'{i} {p}'); continue
        if i in old and move(old[i], p) > .6 and not hold(S, k, p): held.append(f'{i} {old[i]}→{p}'); continue
        S['waiting'].pop(k, None); out[i] = p
    if len(out) < 8: raise Bad(f'only {len(out)} fresh prices could be confirmed')
    D['shops']['fresh'] = [{'s': 'spi', 'd': iso(TODAY), 'url': FRESH_PAGES[1], 'p': out}] + [x for x in F if x['s'] != 'spi' and (TODAY - as_day(x['d'])).days <= 7]
    if held: say('Spinneys fresh, held back:', '; '.join(held))
    return f'{len(out)} prices by the kilo'


# --- fruit, vegetables, meat, eggs: the ministry's weekly bulletin ----------
def period(t):
    """'من 21 إلى 23 كانون أول 2026' or 'من 30 تشرين الثاني إلى 2 كانون الأول' as two dates."""
    t = re.sub(r'\s+', ' ', t.translate(EASTERN)); M = '|'.join(p for p, _ in AMON)
    m = re.search(rf'من (\d{{1,2}})(?: ({M}))?(?: (20\d\d))? (?:إلى|الى|لغاية|حتى|و) (\d{{1,2}}) ({M})(?: (20\d\d))?', t)
    if not m: raise Bad(f'no dates in "{t[-90:]}"')
    mon = lambda s: next(n for p, n in AMON if re.fullmatch(p, s))
    m2 = mon(m[5]); m1 = mon(m[2]) if m[2] else m2
    y = int(m[6]) if m[6] else min((TODAY.year - 1, TODAY.year), key=lambda y: abs((dt.date(y, m2, int(m[4])) - TODAY).days))
    a, b = dt.date(y - (m1 > m2), m1, int(m[1])), dt.date(y, m2, int(m[4]))
    if not 0 <= (b - a).days <= 10: raise Bad(f'strange dates {a} to {b}')
    return a, b


def bulletin(D, S):
    import cv2, numpy as np
    from bulletin import read
    s = get(MOA + '/Media/News'); found = []
    for u, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', s, re.S):
        t = text(t)
        if re.search('متوسط [أا]سعار', t):
            try: found.append((*period(t), urllib.parse.urljoin(MOA, html.unescape(u))))
            except Bad as e: say('bulletin:', e)
    last = max(as_day(h['t']) for x in D['items'] if x.get('src') == 'moa' and x['h'] for h in x['h'][-1:])
    if not found: return f'no newer bulletin than {last}'
    a, b, url = max(found)
    if b > TODAY + dt.timedelta(1): raise Bad(f'a bulletin from the future: {b}')
    if b <= last and S.get('bulletin_done') != 'partly': return f'no newer bulletin than {last}'
    if b < last: return f'no newer bulletin than {last}'
    s = get(url); pics = []
    for q in re.findall(r'(?:src|href)="([^"]+\.(?:jpe?g|png))[^"]*"', s, re.I):
        q = urllib.parse.urljoin(MOA, html.unescape(q))
        if 'getattachment' in q and q.split('/')[-1] not in [p.split('/')[-1] for p in pics]: pics.append(q)
    if not pics: raise Bad('the bulletin has no pictures')
    got, errs = {}, []
    for q in pics[:8]:
        try:
            im = cv2.imdecode(np.frombuffer(get(q, True), np.uint8), cv2.IMREAD_COLOR)
            r, skip = read(im)
        except (Bad, ValueError, cv2.error, AttributeError) as e: errs.append(f'{q.split("/")[-1]}: {e}'); continue
        for x in skip: say('bulletin, left out:', x)
        for i, v in r.items(): got.setdefault(i, []).append(v)
    if errs: say('bulletin pictures:', '; '.join(errs))
    items = {x['id']: x for x in D['items'] if x.get('src') == 'moa'}
    good, big, same = {}, [], 0
    for i, v in got.items():
        if i not in items or any(x != v[0] for x in v): continue
        lo, hi = v[0]['r']; h = [q for q in items[i]['h'] if q['t'] < iso(a)]
        if h:
            o = h[-1]; r = (lo + hi) / (o['lo'] + o['hi']); same += (lo, hi) == (o['lo'], o['hi'])
            if not .3 <= r <= 3.2: big.append(f'{i} {o["lo"]:,}–{o["hi"]:,} → {lo:,}–{hi:,}'); continue
        good[i] = (lo, hi)
    if big: say('bulletin, too big a jump to trust:', '; '.join(big))
    if len(good) < 12: raise Bad(f'only {len(good)} prices could be confirmed in the bulletin of {b}')
    if same > .8 * len(good): raise Bad(f'the bulletin of {b} repeats last week\'s numbers, so it is probably the old pictures')
    before = {i: next((q for q in items[i]['h'][::-1] if q['t'] < iso(a)), None) for i in good}
    for i, (lo, hi) in good.items(): record(items[i], a, b, lo, hi)
    D['sources']['moa']['url'] = url; S['bulletin_done'] = 'partly' if errs else 'yes'
    if b > last: bulletin_news(D, a, b, good, before, url)
    return f'bulletin of {a} to {b}: {len(good)} prices'


NOUN = {'eggs': ('a carton of eggs', 'كرتونة البيض', 'ت'), 'milk': ('a liter of milk', 'ليتر الحليب', '')}


def bulletin_news(D, a, b, good, before, url):
    """One line about the everyday item that rose most and the one that fell most."""
    M = []
    for i, (lo, hi) in good.items():
        x = item(D, i); o = before[i]
        if x.get('e') and x['unit'] in ('kg', 'carton', 'liter') and o and (a - as_day(o['t'])).days <= 9: M.append(((lo + hi) / (o['lo'] + o['hi']) - 1, i, lo, hi, o))
    if not M: return
    M.sort(); up, dn = M[-1], M[0]; E, A = [], []
    span = lambda lo, hi: (f'{lo:,} LBP', f'{lo:,} ليرة') if lo == hi else (f'between {lo:,} and {hi:,} LBP', f'بين {lo:,} و{hi:,} ليرة')
    for q, good_ in ((up, up[0] > .05), (dn, dn[0] < -.05)):
        if not good_: continue
        r, i, lo, hi, o = q; x = item(D, i); en, ar = span(lo, hi)
        n = NOUN.get(i, (f'a kilo of {x["en"][0].lower() + x["en"][1:]}', f'كيلو {x["ar"]}', ''))
        E.append(f'{n[0]} went {"up" if r > 0 else "down"} {abs(r) * 100:.0f}% to {en}'); A.append(f'{n[1]} {"طلع" if r > 0 else "نزل"}{n[2]} {abs(r) * 100:.0f}% وصار{n[2]} {ar}')
    if not E: return
    w = f'{a.day} to {b.day} {MEN[b.month]}' if a.month == b.month else f'{a.day} {MEN[a.month]} to {b.day} {MEN[b.month]}'
    wa = f'{a.day} لـ{b.day} {MAR[b.month]}' if a.month == b.month else f'{a.day} {MAR[a.month]} لـ{b.day} {MAR[b.month]}'
    put_news(D, {'d': iso(b), 'id': (up if up[0] > -dn[0] else dn)[1], 'en': f'In the ministry\'s list for {w}, ' + ', and '.join(E) + '.', 'ar': f'بنشرة الوزارة من {wa}، ' + '، و'.join(A) + '.',
                 'name': 'Ministry of Agriculture', 'name_ar': 'وزارة الزراعة', 'url': url})


# --- bread: the same white bag, sold at the official price in many supermarkets
LOAF = {'bread': ('/p/47372-wooden-bakery-pita-white-bread-big-800g', 800), 'bread-small': ('/p/50091-wooden-bakery-pita-white-medium-400g', 400)}
SAME_EN, SAME_AR = r'\s*(No newer decision found on|The same price in \d+ supermarkets on)[^.]*\.', r'\s*(ما لقينا قرار أجدد|نفس السعر ب\d+ سوبرماركت)[^.]*\.'


def loaf(D, S):
    if S.get('loaf_day') == iso(TODAY): return 'already checked today'
    said, wait = [], []
    for i, (u, size) in LOAF.items():
        days = []; name, got = read_good({'id': i, 'url': SOUK + u}, D['rate'], days); x = item(D, i); o = x['h'][-1]
        if size not in sizes(name) or not re.search(MUST[i], name, re.I): raise Bad(f'the bread page is now about "{name}"')
        P = [round(p * D['rate'] / 1000) * 1000 for p, _ in got.values()]
        v = max(set(P), key=P.count) if P else 0; n = P.count(v)
        if n < 3 or n * 2 < len(P): raise Bad(f'{name}: the shops do not agree {sorted(P)}')
        d = min(max(days), TODAY); en, ar = f'{d.day} {MEN[d.month]}', f'{d.day} {MAR[d.month]}'         # the day the shops were looked at
        if v == o['hi']:
            o['t'] = max(o['t'], iso(d)); S['waiting'].pop('loaf/' + i, None)
            x['note_en'] = re.sub(SAME_EN, '', x.get('note_en', '')).strip() + f' The same price in {n} supermarkets on {en}.'
            x['note_ar'] = re.sub(SAME_AR, '', x.get('note_ar', '')).strip() + f' نفس السعر ب{n} سوبرماركت ب{ar}.'
        elif move(o['hi'], v) > .4 or not hold(S, 'loaf/' + i, v): wait.append(f'{x["en"]} {o["hi"]:,} → {v:,}'); continue
        else:                                       # seen on two days in at least three shops
            x['h'].append({'f': iso(TODAY), 't': iso(TODAY), 'lo': v, 'hi': v}); del x['h'][:-40]
            x['note_en'] = f'The price in {n} supermarkets on {en}. It was {o["hi"]:,} in shops. The bakery price is not in yet.'
            x['note_ar'] = f'السعر ب{n} سوبرماركت ب{ar}. كان {o["hi"]:,} بالدكّان. سعر الفرن لسّا ما وصلنا.'
            S['alerts']['bread'] = f'{x["en"]} went from {o["hi"]:,} to {v:,} LBP in {n} supermarkets. The app already shows it. Add the bakery price too.'
        for k in ('note_en', 'note_ar'): x[k] = x[k].strip()
        said.append(f'{x["en"]} {v:,} in {n} of {len(P)} shops')
    if wait: raise Bad('waiting to see it again tomorrow: ' + ', '.join(wait) + (f' (updated {", ".join(said)})' if said else ''))
    S['loaf_day'] = iso(TODAY)
    return ', '.join(said)


# --- bread and wood in the news: a person must read the decision, so only raise the alarm
def bread(D, S):
    k = S.setdefault('bread_seen', [])
    for a in articles():
        if re.search(r'(سعر|تسعير|وزن).{0,25}(الخبز|ربط[ةه])|ربط[ةه] الخبز', a[3]) and re.search(r'لبنان|الاقتصاد|الأفران|البساط', a[3] + ' ' + a[2]) and a[2] not in k:
            k.append(a[2]); S['alerts']['bread'] = f'The bread price may have changed. {a[0]}: "{a[3]}" {a[2]}'
        if re.search('حطب', a[3]) and re.search('سعر|أسعار|طن', a[3]) and a[2] not in k:
            k.append(a[2]); S['alerts']['wood'] = f'The price of firewood may have changed. {a[0]}: "{a[3]}" {a[2]}'
    del k[:-60]
    return 'a new article to check' if 'bread' in S['alerts'] else 'nothing new about bread'


# --- rents: what homes advertised now ask, area by area ----------------------
def rents(D, S):
    import rents as R
    old = D.setdefault('rents', {'d': '2026-01-01', 'homes': 0, 'areas': []})
    if (TODAY - as_day(old['d'])).days < 3 and old['homes'] and S.get('rent_rule') == R.RULE: return f'checked on {old["d"]}, every 3 days is enough'
    s = get('https://www.isoldrealestate.com/real-estate/sitemap-listings-en.xml')
    when = dict(re.findall(r'<loc>[^<]*/property/(\d+)-[^<]*</loc><lastmod>([\d-]{10})', s)); limit = iso(TODAY - dt.timedelta(365)); L = []
    for name, first, more, read in (('iSOLD', R.ISOLD, '?page=%d', R.read_isold), ('S-Gestion', R.SG, '?i=%d&sortby=newest', R.read_sg)):
        got = {}
        for n in range(1, 41):
            page = read(get(first + (more % n if n > 1 else ''))); fresh = [x for x in page if x[0] not in got]
            if not fresh: break
            got |= {x[0]: x for x in fresh}
        if len(got) < 60: raise Bad(f'only {len(got)} homes found at {name}')
        L += got.values(); S.setdefault('homes', {})[name] = len(got)
    L = [x for x in L if x[0][0] != 'i' or when.get(x[0][1:], '') >= limit]          # advertised or renewed in the last year
    A, G, homes, unknown = R.work_out(L)
    if unknown: say('rents, places not on the list:', ', '.join(unknown))
    if homes < .6 * old['homes'] or homes < 200: raise Bad(f'only {homes} homes, it was {old["homes"]}')
    was, out, held = {a['id']: a for a in old['areas']}, [], []
    jump = [i for i, a in was.items() if i in A and move(a['a'][1], A[i]['a'][1]) > .4]
    if len(jump) > max(2, len(was) / 4): raise Bad(f'rents moved a lot in {len(jump)} areas at once, so a site probably changed how it writes prices')
    for i, en, ar, reg, lat, lng, k in R.AREAS:
        w = was.get(i)
        if i in A and (not w or move(w['a'][1], A[i]['a'][1]) <= .4 or hold(S, 'rent/' + i, A[i]['a'][1])): out.append({'id': i, 'en': en, 'ar': ar, 'r': reg, 'lat': lat, 'lng': lng, 'k': k, 'd': iso(TODAY), **A[i]})
        elif w and (TODAY - as_day(w['d'])).days <= 45: out.append(w); held.append(i)
    S['rent_rule'] = R.RULE
    if held: say('rents, kept from before:', ', '.join(held))
    D['rents'] = {'d': iso(TODAY), 'homes': homes, 'src': [{'name': 'iSOLD', 'url': R.ISOLD}, {'name': 'S-Gestion', 'url': R.SG}], 'areas': out, 'regions': G, 'said': old.get('said') or R.SAID}
    if 'm' in G and '3' in G['m']['b']:
        q = G['m']['b']['3']; x = item(D, 'rent-b')
        if move(sum((x['h'][-1]['lo'], x['h'][-1]['hi'])) / 2, (q[0] + q[2]) / 2) < .6 or x['h'][-1]['t'] < '2026-12-25': record(x, TODAY, TODAY, q[0], q[2])
        x['note_en'] = f'The middle half of {q[3]} homes advertised in Baabda and Metn. Every area is different, so look up yours.'
        x['note_ar'] = f'النص الوسطاني من {q[3]} بيت معروض ببعبدا والمتن. كل منطقة غير، فشوف منطقتك.'
    return f'{homes} homes in {len(out)} areas'


# --- the last gate ----------------------------------------------------------
def check(new, old):
    """Refuses the whole file if anything at all looks wrong."""
    E = []; ids = [x['id'] for x in new['items']]
    if set(new) != set(old) | {'rents'} and set(new) != set(old): E.append('sections changed')
    if ids != [x['id'] for x in old['items']]: E.append('the list of items changed')
    if new['rate'] != old['rate'] or new['wage'] != old['wage']: E.append('rate or wage changed')
    if new['updated'] <= old['updated']: E.append('not newer')
    O = {x['id']: x for x in old['items']}
    for x in new['items']:
        o = O[x['id']]
        for k in ('s', 'g', 'e', 'unit', 'src', 'en', 'ar', 'k', 'cur', 'max'):
            if x.get(k) != o.get(k): E.append(f'{x["id"]}: {k} changed')
        if len(x['h']) < min(len(o['h']), 39): E.append(f'{x["id"]}: history lost')
        p = ''
        for h in x['h']:
            if set(h) != {'f', 't', 'lo', 'hi'} or not 0 < h['lo'] <= h['hi'] or h['f'] > h['t'] or h['f'] < p: E.append(f'{x["id"]}: broken entry {h}'); break
            if as_day(h['t']) > TODAY + dt.timedelta(1) and x['id'] != 'gen': E.append(f'{x["id"]}: a price from the future'); break
            p = h['f']
        if x['h'] and o['h'] and not .28 <= x['h'][-1]['lo'] / o['h'][-1]['lo'] <= 3.5: E.append(f'{x["id"]}: jumped {o["h"][-1]["lo"]} → {x["h"][-1]["lo"]}')
    A, B = new['shops'], old['shops']
    if A['branches'] != B['branches'] or [g['id'] for g in A['goods']] != [g['id'] for g in B['goods']] or [s['id'] for s in A['stores']] != [s['id'] for s in B['stores']]: E.append('shops changed')
    known = {s['id'] for s in A['stores']}
    for g in A['goods']:
        v = list(g['p'].values())
        if len(v) < 4 or not set(g['p']) <= known or min(v) <= 0 or max(v) > 4 * min(v): E.append(f'{g["id"]}: strange shop prices')
    for f in A['fresh']:
        if f['s'] not in known or not set(f['p']) <= set(ids) or min(f['p'].values()) <= 0 or max(f['p'].values()) > 100: E.append(f'fresh prices of {f["s"]} look wrong')
    if len(A['index']['v']) < 3 or max(A['index']['v'].values()) > 2 * min(A['index']['v'].values()): E.append('basket looks wrong')
    for n in new['news']:
        if not all(n.get(k) for k in ('d', 'id', 'en', 'ar', 'name', 'url')) or n['id'] not in ids or not n['url'].startswith('https://') or n['d'] > iso(TODAY): E.append(f'news line looks wrong: {n.get("en")}')
    if not new['news']: E.append('no news left')
    if 'rents' in old and 'rents' not in new: E.append('rents lost')
    if 'rents' in new:
        N = new['rents']
        if len(N['areas']) < max(8, .6 * len(old.get('rents', {}).get('areas', []))): E.append('too few rent areas')
        for a in N['areas']:
            if any(not 100 <= v[0] <= v[1] <= v[2] <= 15000 for v in [a['a'], *a['b'].values()]) or a['n'] < 5 or a['d'] > iso(TODAY): E.append(f'rents in {a["id"]} look wrong')
        for a in N['said']:
            if not 100 <= a['lo'] <= a['hi'] <= 15000 or not a['url'].startswith('https://') or a['d'] > iso(TODAY): E.append(f'reported rent in {a["id"]} looks wrong')
    if new['gen']['low'] != item(new, 'gen')['h'][-1]['lo']: E.append('generator prices do not match')
    if not 30_000 < len(json.dumps(new, ensure_ascii=False)) < 400_000: E.append('strange file size')
    return E


JOBS = [('fuel', fuel, 'Fuel, mazout and gas', 3), ('gen', gen, 'Generator tariff', 3), ('shops', shops, 'Supermarket prices', 2), ('basket', basket, 'The big basket', 3),
        ('loose', loose, 'Fresh food at Spinneys', 3), ('bulletin', bulletin, "The ministry's weekly food prices", 3), ('rents', rents, 'Rents by area', 6), ('loaf', loaf, 'Bread in supermarkets', 4), ('bread', bread, 'Bread and wood news', 7)]


def main():
    old = json.load(open(FILE, encoding='utf-8')); D = copy.deepcopy(old)
    S = json.load(open(STATE, encoding='utf-8')) if os.path.exists(STATE) else {}
    for k in ('ok', 'waiting', 'alerts', 'problem'): S.setdefault(k, {})
    D['shops'].setdefault('seen', {}); S['waiting'] = {k: v for k, v in S['waiting'].items() if (TODAY - as_day(v['d'])).days <= 10}
    done = 0
    for key, job, title, days in JOBS:
        keep, ks = copy.deepcopy(D), copy.deepcopy(S)
        try: r = job(D, S); S['ok'][key] = iso(TODAY); S['problem'].pop(key, None); done += 1; say(f'✔ {title}: {r}')
        except Bad as e:
            if 'updated' not in str(e): D = keep
            S['problem'][key] = str(e)[:300]; say(f'✘ {title}: {e}. Kept the last confirmed prices.')
        except Exception as e:                                                                               # never let one broken page stop the others
            D, S = keep, ks; S['problem'][key] = f'{type(e).__name__}: {e}'[:300]; say(f'✘ {title}: {type(e).__name__} {e}. Kept the last confirmed prices.')
        S['ok'].setdefault(key, iso(TODAY))
        late = (TODAY - as_day(S['ok'][key])).days
        if late >= days: S['alerts'][key] = f'{title} could not be checked for {late} days. {S["problem"].get(key, "")}'
        elif key != 'bread': S['alerts'].pop(key, None)
    last = max(as_day(x['h'][-1]['t']) for x in D['items'] if x.get('src') == 'moa' and x['h'])
    if (TODAY - last).days > 14: S['alerts']['moa_old'] = f'The ministry has published no new food bulletin since {last}.'
    else: S['alerts'].pop('moa_old', None)
    if done >= 3:                                                                                            # "checked today" must be true
        D['updated'] = NOW.isoformat(); bad = check(D, old)
        if bad: say('✘ The new file was refused:', '; '.join(bad[:12])); S['alerts']['gate'] = 'A new price file was refused by the last check: ' + '; '.join(bad[:5])
        else:
            S['alerts'].pop('gate', None)
            json.dump(D, open(FILE + '.new', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':')); json.load(open(FILE + '.new', encoding='utf-8')); os.replace(FILE + '.new', FILE)
            say('Saved.')
    else: say('✘ Too little could be checked, so nothing was saved.')
    S['run'] = NOW.isoformat(); json.dump(S, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'): open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8').write('\n'.join('- ' + r for r in report) + '\n')


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); main()
