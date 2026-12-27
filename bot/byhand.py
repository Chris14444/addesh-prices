"""Puts a price typed into the "Change a price" form into the app. Only the owner's form is used."""
import copy, datetime as dt, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U

ITEMS = {'Bread, medium bag (LBP)': 'bread', 'Bread, small bag (LBP)': 'bread-small', 'Firewood, oak ($ a ton)': 'wod', 'Firewood, walnut or almond ($ a ton)': 'wod2',
         'Gas cylinder (LBP)': 'gas', 'Mazout, 20 liters (LBP)': 'dsl', 'Gasoline 95, 20 liters (LBP)': 'p95', 'Gasoline 98, 20 liters (LBP)': 'p98'}
RENT = {'Rent in Tripoli ($ a month)': 'tripoli', 'Rent in Koura ($ a month)': 'koura', 'Rent in Saida ($ a month)': 'saida', 'Rent in the southern suburbs ($ a month)': 'dahieh'}


def parts(body):
    """The answers of a GitHub form: {question: answer}."""
    out = {}
    for b in re.split(r'^### ', body.replace('\r', ''), flags=re.M)[1:]:
        q, _, a = b.partition('\n'); a = a.strip(); out[q.strip()] = '' if a == '_No response_' else a
    return out


def money(s):
    s = s.translate(U.EASTERN).replace('$', '').replace('LBP', '').strip()
    if not s: return None
    if re.fullmatch(r'\d{1,3}([.,٬ ]\d{3})+', s): return int(re.sub(r'\D', '', s))
    if re.fullmatch(r'\d+([.,]\d{1,2})?', s): v = float(s.replace(',', '.')); return int(v) if v == int(v) else v
    raise U.Bad(f'I can\'t read "{s[:40]}" as a price. Write only the number, like 95000')


def apply(D, body):
    a = parts(body); what = a.get('Which price?', ''); lo = money(a.get('Price', '')); hi = money(a.get('Highest price, if there are two', '')) or lo
    if lo is None: raise U.Bad('the price is empty')
    if hi < lo: lo, hi = hi, lo
    t = a.get('Date of this price', '').translate(U.EASTERN).strip(); d = U.TODAY
    if t:
        m = re.fullmatch(r'(\d{1,2})[/.\- ](\d{1,2})[/.\- ](20\d\d)', t)
        try: d = dt.date(int(m[3]), int(m[2]), int(m[1]))
        except (TypeError, ValueError): raise U.Bad(f'I can\'t read the date "{t[:30]}". Write it like 27/12/2026')
    if not U.TODAY - dt.timedelta(200) <= d <= U.TODAY: raise U.Bad(f'the date {d:%d/%m/%Y} is in the future or too old')
    src = a.get('Where did you see it?', '').strip(); sure = '[x]' in a.get('Is it a big change?', '').lower()
    link = re.search(r'https://[^\s<>"\')]+', src); name = re.sub(r'https?://\S+|<[^>]*>|[<>]', '', src).strip(' -,:\n')[:60]
    if not src: raise U.Bad('write where the price is from')
    if what in ITEMS:
        x = U.item(D, ITEMS[what]); o = x['h'][-1] if x['h'] else None; r = (lo + hi) / (o['lo'] + o['hi']) if o else 1
        late = x['src'] == 'bread' and o and U.iso(d) <= o['t'] and (U.TODAY - d).days <= 21                                             # bread is checked every day, so a decision can be a few days older than the last check
        if late and U.iso(d) < o['f'] and hi != o['hi']: raise U.Bad(f'the app already has a newer price, from {U.as_day(o["f"]):%d/%m/%Y}')
        if not late and o and U.iso(d) < o['t']: raise U.Bad(f'the app already has a newer price, from {U.as_day(o["t"]):%d/%m/%Y}')
        if not .3 <= r <= 3.2: raise U.Bad(f'{lo:,} is too far from the last price, {o["lo"]:,}. Check the zeros')
        if not .75 <= r <= 1.35 and not sure: raise U.Bad(f'{lo:,} is a big change from {o["lo"]:,}. If it is right, send the form again and tick the last box')
        was = (o['lo'], o['hi']) if o else None
        if late and (U.iso(d) <= o['f'] or hi == o['hi']): o['lo'], o['hi'] = lo, hi                         # completes the price that was already seen in shops
        else:
            if late: o['t'] = U.iso(d)
            U.record(x, d, d, lo, hi)
        for k in ('note_en', 'note_ar'):                         # the old note talks about the old price
            if x['src'] in ('bread', 'wood') and was != (lo, hi): x.pop(k, None)
        if x['src'] in ('bread', 'wood') and link: D['sources'][x['src']] |= {'en': name or 'Price added by Addesh', 'ar': name or 'سعر زادو أدّيش', 'url': link[0]}
        n = x['en']
    elif what in RENT:
        x = next(q for q in D['rents']['said'] if q['id'] == RENT[what]); r = (lo + hi) / (x['lo'] + x['hi'])
        if not link: raise U.Bad('for rent, add the link of the page where you saw it')
        if not .6 <= r <= 1.7 and not sure: raise U.Bad(f'${lo:,} to ${hi:,} is a big change from ${x["lo"]:,} to ${x["hi"]:,}. If it is right, send the form again and tick the last box')
        for k in ('mid', 'n', 'name_ar'): x.pop(k, None)
        x |= {'lo': lo, 'hi': hi, 'd': U.iso(d), 'name': name or 'Reported price', 'url': link[0], 'note_en': 'A reported price, not worked out from many homes.', 'note_ar': 'سعر من مصدر واحد، مش معدّل بيوت كتير.'}
        n = f'Rent in {x["en"]}'
    else: raise U.Bad('choose which price to change')
    return f'{n}: {lo:,}' + (f' to {hi:,}' if hi != lo else '') + f', dated {d:%d/%m/%Y}'


def main():
    old = json.load(open(U.FILE, encoding='utf-8')); D = copy.deepcopy(old)
    try:
        r = apply(D, os.environ.get('BODY', '')); D['updated'] = U.NOW.isoformat(); bad = U.check(D, old)
        if bad: raise U.Bad('the last safety check refused it: ' + '; '.join(bad[:4]))
        json.dump(D, open(U.FILE, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
        msg = f'Done. {r}.\n\nThe app shows it within a few minutes, or the next time it is opened.'
    except U.Bad as e: msg = f'I did not change anything: {e}.'
    except Exception as e: msg = f'I did not change anything, something in the form could not be read ({type(e).__name__}).'
    print(msg); open(os.environ.get('REPLY', '/tmp/reply.txt'), 'w', encoding='utf-8').write(msg)


if __name__ == '__main__': main()
