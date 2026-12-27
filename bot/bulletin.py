"""Reads the Ministry of Agriculture's weekly price pictures.

Every number is read three separate ways. A price is used only when at least two
ways give the same number and none gives a different one, and only when the whole
row makes sense (wholesale against retail, good quality against medium)."""
import os, re, subprocess, tempfile
import cv2, numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
NUM = re.compile(r'^\d{1,3}(?:,\d{3})+$|^\d{5,7}$')


def lines(img):
    """Positions of the table's ruled lines."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = g.shape
    # a ruled line is darker than what is just above and just below it
    d = g.astype(np.int16)
    up, dn = np.roll(d, 3, 0), np.roll(d, -3, 0)
    hz = ((up - d > 14) & (dn - d > 14)).astype(np.uint8)
    lf, rt = np.roll(d, 3, 1), np.roll(d, -3, 1)
    vt = ((lf - d > 25) & (rt - d > 25)).astype(np.uint8)
    hz = cv2.morphologyEx(cv2.dilate(hz, np.ones((1, 9), np.uint8)), cv2.MORPH_OPEN, np.ones((1, W // 9), np.uint8))
    vt = cv2.morphologyEx(cv2.dilate(vt, np.ones((9, 1), np.uint8)), cv2.MORPH_OPEN, np.ones((H // 16, 1), np.uint8))
    return hz, vt


def groups(on, gap=3):
    out = []
    for i in np.flatnonzero(on):
        if out and i - out[-1][-1] <= gap: out[-1].append(i)
        else: out.append([i])
    return [int(round(np.mean(o))) for o in out]


def grid(img):
    """Rows and columns of the table: (ys, xs)."""
    H, W = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.int16)
    hz, _ = lines(img)
    ys = groups(hz.sum(1) > W * .3)
    if len(ys) < 5: raise ValueError('no table found')
    d = (np.roll(g, 3, 1) - g > 18) & (np.roll(g, -3, 1) - g > 18)
    d = d | np.roll(d, 1, 1) | np.roll(d, -1, 1)
    cov = d[ys[0]:ys[-1]].mean(0)
    for need in (.72, .6, .4):
        xs = groups(cov > need)
        if len(xs) == 6: return ys, xs
    if len(xs) == 4: return ys, xs
    raise ValueError(f'{len(xs)} column lines, expected 6 or 4')


def cell(img, y0, y1, x0, x1):
    """One table cell, without the ruled lines around it."""
    return cv2.cvtColor(img[y0 + 2:y1 - 1, x0 + 2:x1], cv2.COLOR_BGR2GRAY)


def trim(c, gap=9):
    """Keeps the number at the right edge of a cell; drops the drawing that can poke in from the left."""
    ink = np.flatnonzero((c.min(0) < 150))
    if not len(ink): return c[:, :0]
    left = ink[-1]
    for x in ink[::-1]:
        if left - x > gap: break
        left = x
    return c[:, max(0, left - 3):]


def tess(im, lang, psm, digits=False):
    ok, b = cv2.imencode('.png', im)
    cmd = ['tesseract', 'stdin', 'stdout', '-l', lang, '--psm', str(psm), '--dpi', '300']
    if digits: cmd += ['-c', 'tessedit_char_whitelist=0123456789,']
    r = subprocess.run(cmd, input=b.tobytes(), capture_output=True, timeout=60, env={**os.environ, 'OMP_THREAD_LIMIT': '1'})
    return r.stdout.decode('utf-8', 'replace').strip()


def big(c, k, pad=12):
    c = cv2.resize(c, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    c = cv2.normalize(c, None, 0, 255, cv2.NORM_MINMAX)
    return cv2.copyMakeBorder(c, pad, pad, pad * 2, pad * 2, cv2.BORDER_CONSTANT, value=255)


def number(s):
    s = re.sub(r'\s+', '', s).strip(',')
    return int(s.replace(',', '')) if NUM.match(s) else None


# --- third way: compare each digit with pictures of known digits -------------
A = 16                         # one digit is this wide once a cell is brought to the standard size
TOP, HIGH = 2, 22              # the digit window inside the ",00" anchor


def ink(c, u):
    """A cell brought to the standard size, ink light on black. u = width of one digit in the picture."""
    c = cv2.normalize(c, None, 0, 255, cv2.NORM_MINMAX)
    return cv2.copyMakeBorder(255 - cv2.resize(c, None, fx=A / u, fy=A / u, interpolation=cv2.INTER_CUBIC), 8, 8, A * 6, 8, cv2.BORDER_CONSTANT, value=0)


def anchor(q, T):
    """Finds ",00" in a cell: (score, x, y). Every price in the bulletin ends in ,000."""
    if q.shape[0] < T.shape[0] or q.shape[1] < T.shape[1]: return 0, 0, 0
    m = cv2.matchTemplate(q, T, cv2.TM_CCOEFF_NORMED)
    _, v, _, (x, y) = cv2.minMaxLoc(m)
    return v, x, y


_d = np.load(os.path.join(HERE, 'digits.npz'))
T, DIG = _d['T'], list(zip(_d['ch'].tolist(), _d['im']))


def scale(cells):
    """Width of one printed digit in this picture."""
    cells = [c for c in cells if c.shape[1] > 20][:28]          # some of these are headings: judge by the best ones
    if len(cells) < 6: raise ValueError('too few numbers')
    k = max(4, len(cells) // 2)
    return max((float(np.mean(sorted(anchor(ink(c, u), T)[0] for c in cells)[-k:])), u) for u in np.arange(5, 11.5, .1))


def match(c, u):
    """Reads a number by comparing it with the known digits. Returns (number or None, how sure)."""
    q = ink(c, u); v, x, y = anchor(q, T)
    if v < .85: return None, 0
    H = T.shape[0]; out, sure, i = '', 1.0, 0
    while True:
        if i and i % 3 == 0:                       # a comma may stand here
            if q[y:y + H, max(0, x - A):x].max() < 90 and q[y:y + H, max(0, x - A - A // 2):x - A // 2].max() < 90: break
            x -= A // 2
        x -= A
        if x < 2: break
        if q[y + 3:y + H - 8, x + 3:x + A - 3].max() < 90: break   # empty: the number starts here
        w = q[max(0, y - 1):y + H + 1, max(0, x - 4):x + A + 4]
        sc, at = {}, {}
        for ch, m in DIG:
            r = cv2.matchTemplate(w, m, cv2.TM_CCOEFF_NORMED); _, v, _, (dx, _) = cv2.minMaxLoc(r)
            if v > sc.get(ch, -1): sc[ch], at[ch] = float(v), dx
        o = sorted(sc.values()); b = max(sc, key=sc.get)
        if o[-1] < .8: return None, 0
        x = max(0, x - 4) + at[b]                  # neighbouring ones are printed closer together
        out = b + out; sure = min(sure, o[-1] - o[-2]); i += 1
        if i > 4: return None, 0
    return (int(out) * 1000, sure) if out and out[0] != '0' else (None, 0)


# --- which product is this row? ---------------------------------------------
NH, NW = 44, 340


def label(img, y0, y1, x0, x1, u):
    """The product's printed name at a standard size, against the right edge."""
    c = trim(cell(img, y0, y1, x0, x1 - 1), 16)
    if c.shape[1] < 6: return None
    q = ink(c, u)[8:-8]
    on = q > 90
    ys, xs = np.flatnonzero(on.any(1)), np.flatnonzero(on.any(0))
    if len(xs) < 8: return None
    q = q[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
    if q.shape[0] > NH or q.shape[1] > NW: return None
    out = np.zeros((NH, NW), np.uint8); out[(NH - q.shape[0]) // 2:][:q.shape[0], NW - q.shape[1]:] = q
    return out


def same(a, b):
    """How alike two printed names are, 0 to 1."""
    p = cv2.copyMakeBorder(a, 3, 3, 4, 4, cv2.BORDER_CONSTANT, value=0)
    return float(cv2.matchTemplate(p, b, cv2.TM_CCORR_NORMED).max())


_n = np.load(os.path.join(HERE, 'names.npz'))
NAMES = list(zip(_n['id'].tolist(), _n['im']))


def product(lb):
    """(id, how alike, how much better than the next product). Names starting with x- are known but not used."""
    sc = {}
    for i, m in NAMES: sc[i] = max(sc.get(i, 0), same(lb, m))
    o = sorted(sc, key=sc.get)[::-1]
    return o[0], sc[o[0]], sc[o[0]] - sc[o[1]]


def agree(c, u):
    """One number, read in different ways. None unless two ways agree and nothing disagrees."""
    a, _ = match(c, u)
    got = [a] if a is not None else []
    for k, psm in ((6, 7), (4, 7), (5, 8), (8, 13)):
        v = number(tess(big(c, k), 'eng', psm, True))
        if v is not None and v % 1000 == 0 and v >= 1000: got.append(v)
        if len(set(got)) > 1: return None
        if len(got) >= 2: return got[0]
    return None


def read(img):
    """All rows of one picture: ({id: {'w': (medium, good), 'r': (medium, good)}}, [reasons for skipped rows])."""
    ys, xs = grid(img)
    rows = list(zip(ys, ys[1:])); med = int(np.median([b - a for a, b in rows]))
    rows = [(b - med, b) if b - a > 1.6 * med else (a, b) for a, b in rows]
    cells = [[trim(cell(img, *r, a, b)) for a, b in zip(xs[:-2], xs[1:-1])] for r in rows]
    sure, u = scale([c for r in cells for c in r])
    if sure < .85: raise ValueError(f'the digits do not look as usual ({sure:.2f})')
    out, skip = {}, []
    for r, c in zip(rows, cells):
        if sum(q.shape[1] > 20 and match(q, u)[0] is not None for q in c) == 0: continue     # a heading
        lb = label(img, *r, xs[-2], xs[-1], u)
        if lb is None: skip.append(f'row at {r[0]}: no name'); continue
        i, s, m = product(lb)
        if s < .9 or m < .07: skip.append(f'row at {r[0]}: unknown name (closest {i} {s:.2f}/{m:.2f})'); continue
        if i.startswith('x-'): continue
        v = [agree(q, u) if q.shape[1] > 20 else None for q in c]
        if None in v: skip.append(f'{i}: number not certain {v}'); continue
        if i in out: skip.append(f'{i}: appears twice'); out[i] = None; continue
        out[i] = dict(r=(v[0], v[1]), w=(v[2], v[3])) if len(v) == 4 else dict(r=(v[0], v[0]), w=(v[1], v[1]))
    good = {}
    for i, v in out.items():
        if v is None: continue
        (a, b), (c, d) = v['r'], v['w']
        if a > b or c > d or b > 3 * a or d > 3 * c: skip.append(f'{i}: medium and good do not fit {v}')
        elif not .85 <= a / c <= 3 or not .85 <= b / d <= 3: skip.append(f'{i}: shop and wholesale do not fit {v}')
        else: good[i] = v
    # if the ministry ever swaps the columns, most rows would look wrong: then trust nothing
    if out and len(good) < .7 * len(out): raise ValueError(f'only {len(good)} of {len(out)} rows make sense')
    return good, skip
