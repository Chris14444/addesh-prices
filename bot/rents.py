"""Rents by area, worked out from the homes two agencies advertise now.

For each area and size the app shows the middle half of the asking prices, so one
very cheap or very expensive home changes nothing. Fewer than 5 homes: no figure."""
import html, re, statistics

ISOLD = 'https://www.isoldrealestate.com/real-estate/lebanon/apartments-for-rent'
SG = 'https://www.s-gestion.realestate/en/OurProperties/rent/apartment/lebanon'
NEED = 5
RULE = 2                       # raise this when the way of counting changes, so the figures are worked out again

# id, English, Arabic, region, latitude, longitude, names the agencies use
AREAS = [
 ('achrafieh', 'Achrafieh', 'الأشرفية', 'b', 33.888, 35.520, 'achrafieh|sioufi|sassine|geitawi|mono|zahret el ihsan|nasra|sodeco|sursock|rmeil|mar mitr|fasouh|hotel dieu|alroum|caracas ach'),
 ('gemmayzeh', 'Gemmayzeh and Mar Mikhael', 'الجمّيزة ومار مخايل', 'b', 33.896, 35.517, 'gemmayzeh|gemmayze|mar mkhayel|mar mikhael'),
 ('downtown', 'Downtown and Saifi', 'وسط بيروت والصيفي', 'b', 33.897, 35.505, 'down town|downtown|saifi|solidere'),
 ('hamra', 'Hamra and Ras Beirut', 'الحمرا وراس بيروت', 'b', 33.897, 35.481, 'hamra|ras beirut|ras beyrouth|ain al mraiseh|ain mraisseh|koraytem|koreitem|manara|clemenceau|caracas|bliss|sanayeh|raouche'),
 ('verdun', 'Verdun, Mar Elias and Ramlet el Bayda', 'فردان ومار الياس والرملة البيضا', 'b', 33.881, 35.484, 'verdun|tallet el khayat|tallet khayat|ramlet el bayda|ramlet baida|mar elias|msaytbeh|ain al tineh|burj abi haidar|jnah|ras el nabeh'),
 ('badaro', 'Badaro', 'بدارو', 'b', 33.873, 35.517, 'badaro|sami el solh'),
 ('furn', 'Furn el Chebbak, Ain el Remmaneh and Hadath', 'فرن الشباك وعين الرمانة والحدت', 'm', 33.866, 35.522, 'furn el chebbak|furn chebbak|ain el remmaneh|ain remmane|hadath|chiyah'),
 ('hazmieh', 'Hazmieh, Baabda and Yarzeh', 'الحازمية وبعبدا واليرزة', 'm', 33.850, 35.542, 'hazmieh|baabda town|yarzeh|yarze|faiyadiyeh|mar takla|new mar takla,|jamhour|louaizeh|brazilia'),
 ('sinelfil', 'Sin el Fil, Dekwaneh and Jdeideh', 'سن الفيل والدكوانة والجديدة', 'm', 33.878, 35.545, 'sin el fil|horsh tabet|horch tabet|dekwaneh|jdaide|bauchrieh|sabtieh|new rawda|jisr el bacha|bourj hammoud|dora'),
 ('mansourieh', 'Mansourieh, Monteverde and Ain Saadeh', 'المنصورية ومونتيفردي وعين سعادة', 'm', 33.862, 35.572, 'mansourieh|monteverde|ain saadeh|tilal ain saade|fanar|beit mery|roumieh'),
 ('antelias', 'Antelias, Jal el Dib and Zalka', 'أنطلياس وجل الديب والزلقا', 'm', 33.908, 35.586, 'antelias|jal el dib|zalka|bsalim|biaqout|elissar'),
 ('rabieh', 'Rabieh, Naccache and Dbayeh', 'الرابية والنقّاش وضبيه', 'm', 33.925, 35.590, 'rabieh|naccache|dbayeh|awkar|mtayleb|bayada'),
 ('cornet', 'Cornet Chahwan, Beit el Chaar and Rabweh', 'قرنة شهوان وبيت الشعار والربوة', 'm', 33.921, 35.633, 'cornet chahwan|kornet chehwan|beit el chaar|rabweh|raboue|dik el mehdi|dick el mehdi|mazraat yachouh|qornet el hamra|beit misk|bikfaya|bharsaf|mar chaaya'),
 ('broummana', 'Broummana and Baabdat', 'برمانا وبعبدات', 'm', 33.883, 35.630, 'broummana|broumana|baabdat|kennebet baabdat|jouret al ballout|dahr el sawan|dahr el souwan|douar|zaraaoun'),
 ('zouk', 'Zouk Mosbeh and Zouk Mikael', 'ذوق مصبح وذوق مكايل', 'k', 33.957, 35.612, 'zouk mikael|zouk mosbeh|adonis|jeita'),
 ('jounieh', 'Jounieh, Kaslik and Sahel Alma', 'جونية والكسليك وساحل علما', 'k', 33.981, 35.627, 'jounieh|kaslik|sarba|haret sakher|ghadir|sahel alma|daroun - harissa'),
 ('adma', 'Adma, Kfarhbab and Tabarja', 'أدما وكفرحباب وطبرجا', 'k', 34.020, 35.640, 'adma w dafnah|adma|kfar hbab|kfarhabab|tabarja|bouar|safra|ghazir'),
 ('kesmount', 'Ajaltoun, Faraya and the Keserwan mountains', 'عجلتون وفاريا وجرد كسروان', 'k', 34.000, 35.730, 'aachqout|ajaltoun|faraya|faitroun|hrajel|faqra|kfardebian|sehayleh|ballouneh'),
 ('jbeil', 'Jbeil, Blat and Halat', 'جبيل وبلاط وحالات', 'j', 34.120, 35.650, 'jbeil town|jbeil|blat|halat|aamchit|hosrayel'),
 ('batroun', 'Batroun', 'البترون', 'n', 34.255, 35.658, 'batroun town|batroun|kfar abida'),
 ('zahle', 'Zahle', 'زحلة', 'z', 33.846, 35.902, 'zahle town|zahle|ksara'),
 ('aley', 'Aley, Aramoun and Bchamoun', 'عاليه وعرمون وبشامون', 'm', 33.806, 35.600, 'aley|aley town|aramoun|bchamoun|bhamdoun|choueifat|khaldeh|sawfar|blaybel'),
]
NAME = {n.strip(): a[0] for a in AREAS for n in a[6].split('|')}

# Areas no readable agency covers. Published figures with their own date, added by a person.
SAID = [
 dict(id='tripoli', en='Tripoli', ar='طرابلس', r='n', lat=34.436, lng=35.836, lo=550, mid=750, hi=1000, n=35, d='2026-12-01', name='REVERA Realty', url='https://www.reverarealty.com/property-prices/',
      note_en='What REVERA Realty says apartments it lists in Tripoli usually ask.', note_ar='هيك مكتب REVERA Realty بيقول إنو الشقق عندو بطرابلس عادةً بتطلب.'),
 dict(id='koura', en='Koura', ar='الكورة', r='n', lat=34.310, lng=35.810, lo=500, mid=650, hi=800, n=9, d='2026-12-01', name='REVERA Realty', url='https://www.reverarealty.com/property-prices/',
      note_en='What REVERA Realty says apartments it lists in Koura usually ask.', note_ar='هيك مكتب REVERA Realty بيقول إنو الشقق عندو بالكورة عادةً بتطلب.'),
 dict(id='saida', en='Saida', ar='صيدا', r='s', lat=33.563, lng=35.376, lo=700, hi=1000, d='2026-11-23', name='IMLebanon', url='https://www.imlebanon.org/2026/11/23/nabatieh-saida/',
      note_en='Reported in the news, not worked out from many homes. Agents said $700 to $800 in May. By November some reached $1,000, and furnished ones $1,500 to $1,700.',
      note_ar='أرقام من الأخبار، مش معدّل بيوت كتير. بأيار الوسطا قالوا بين 700 و800$. وبتشرين الثاني في شقق وصلت لـ1,000$، والمفروشة بين 1,500 و1,700$.'),
 dict(id='dahieh', en='Southern suburbs of Beirut', ar='الضاحية الجنوبية', r='m', lat=33.850, lng=35.505, lo=550, hi=1000, d='2026-07-21', name='Al Modon', name_ar='المدن', url='https://www.almodon.com/economy/2026/07/21/%D8%A7%D9%84%D8%A5%D9%8A%D8%AC%D8%A7%D8%B1%D8%A7%D8%AA-%D9%81%D9%8A-%D8%A7%D9%84%D8%B6%D8%A7%D8%AD%D9%8A%D8%A9-%D8%A7%D9%84%D8%AC%D9%86%D9%88%D8%A8%D9%8A%D8%A9-%D8%AA%D8%B1%D8%AA%D9%81%D8%B9-%D8%B1%D8%BA%D9%85-%D8%A7%D9%84%D9%85%D8%AE%D8%A7%D8%B7%D8%B1-%D8%A7%D9%84%D8%A3%D9%85%D9%86%D9%8A%D8%A9',
      note_en='Reported in the news in July. An agent said $550 to $600 is common, and $800 to over $1,000 in newer buildings near Hadath and Ain el Remmaneh.',
      note_ar='أرقام من الأخبار بتموز. وسيط قال إنو 550 لـ600$ عادي، ومن 800 لفوق 1,000$ بالبنايات الجديدة صوب الحدت وعين الرمانة.'),
]


def read_isold(s):
    """[(listing number, area, bedrooms, square meters, dollars a month)] from one results page."""
    out = []
    for h, c in re.findall(r'<a class="card" href="([^"]+)">(.*?)</a>', s, re.S):
        p = re.search(r'class="pr">\$([\d,]+) / month<', c); m = re.search(r'class="mt">([^<]+)<', c); t = re.search(r'class="ti">([^<]+)<', c)
        if not (p and m and t) or 'partment' not in t[1] or 'for rent' not in t[1]: continue
        q = html.unescape(m[1]).split(' · '); b = re.search(r'(\d+) bedroom', m[1]); a = re.search(r'([\d,]+) m²', html.unescape(m[1]))
        out.append(('i' + re.search(r'/(\d+)-', h)[1], q[0].rsplit(', ', 1)[0].strip().lower(), int(b[1]) if b else None, num(a), num(p)))
    return out


def read_sg(s):
    out = []
    for c in re.split(r'<div class="cell-sm-6 cell-lg-4">', s)[1:]:
        h = re.search(r'/en/PropertyDetails/(\d+)/Apartment-Rent', c); a = re.search(r'property-card-type"><p>([^<]*)', c); b = re.search(r'bedroomIcon[^>]*>\s*<p[^>]*>\s*(\d+)', c)
        m = re.search(r'areaIcon[^>]*>\s*<p[^>]*>\s*([\d,]+)', c); p = re.search(r'property-card-price">\s*([\d,]+)\s*USD/(Year|Month)<', c)
        if h and a and p: out.append(('s' + h[1], html.unescape(a[1]).strip().lower(), int(b[1]) if b else None, num(m), num(p) / (12 if p[2] == 'Year' else 1)))
    return out


def num(m): return int(m[1].replace(',', '')) if m else None


def tidy(v):
    """Rounds to a number people say: 10 dollars below 1,000 and 50 above."""
    s = 10 if v < 1000 else 50
    return int(round(v / s) * s)


def quart(v):
    v = sorted(v); q = statistics.quantiles(v, n=4, method='inclusive')
    return tidy(q[0]), tidy(q[1]), tidy(q[2])


def work_out(L):
    """{area: {'n': homes, 'a': [low, middle, high], 'b': {'2': [low, middle, high, homes]}, 'm2': dollars per square meter}} and region figures."""
    good = {}
    for i, a, b, m, p in L:
        if not 150 <= p <= 12000 or (m and not (25 <= m <= 900 and 1.2 <= p / m <= 45)): continue         # a typing mistake or a yearly price
        good[i] = (NAME.get(a), b, m, p)
    def figures(rows):
        o = {'n': len(rows), 'a': list(quart([p for _, _, p in rows]))}
        k = {}
        for n in (1, 2, 3, 4):
            v = [p for b, _, p in rows if b == n or (n == 4 and b and b > 4)]
            if len(v) >= NEED: k[str(n)] = [*quart(v), len(v)]
        o['b'] = k; r = [p / m for _, m, p in rows if m]
        if len(r) >= NEED: o['m2'] = round(statistics.median(r), 1)
        return o
    out, reg = {}, {}
    R = {a[0]: a[3] for a in AREAS}; by, br = {}, {}
    for a, b, m, p in good.values():
        if a: by.setdefault(a, []).append((b, m, p)); br.setdefault(R[a], []).append((b, m, p))
    for a, v in by.items():
        if len(v) >= NEED: out[a] = figures(v)
    for r, v in br.items():
        if len(v) >= 12: reg[r] = figures(v)
    unknown = sorted({a for i, a, *_ in L if a not in NAME})
    return out, reg, len(good), unknown
