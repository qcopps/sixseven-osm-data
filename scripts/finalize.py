#!/usr/bin/env python3
"""Off-database port of osm_import.load_dep / process_city.

Reads <code>_poi.csv, <code>_addr.csv and <code>_roads.json, infers street, house number and
postcode exactly as the SQL pipeline did, drops duplicates, and writes final/<code>.tsv:
one line per place to insert (osm_id, kind, name, street, hn, pc, city, country, lat, lng).
The database then only inserts these rows (ON CONFLICT DO NOTHING); nothing heavy runs there.

Usage: finalize.py DATA_DIR OUT_DIR code [code ...]
"""
import json, math, re, sys, os
from collections import defaultdict
import numpy as np
from scipy.spatial import cKDTree

KINDS = {'bakery', 'ice_cream', 'wine_shop', 'market', 'music_venue', 'nightclub', 'theatre', 'cinema',
         'park', 'beach', 'ski_resort', 'stadium', 'airport', 'hotel', 'museum', 'nature_reserve'}
BARS = {'bar', 'pub', 'cafe', 'restaurant', 'biergarten', 'nightclub'}

COUNTRY = {
    'kkenya': ('Kenya', r'^\d{5}$'), 'kkenyaov': ('Kenya', r'^\d{5}$'), 'kldn': ('United Kingdom', r'^[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}$'),
    'kmil': ('Italia', r'^\d{5}$'), 'krom': ('Italia', r'^\d{5}$'), 'kbru': ('Belgique', r'^\d{4}$'),
    'chski': ('Suisse', r'^\d{4}$'), 'kchski': ('Suisse', r'^\d{4}$'), 'atski': ('Österreich', r'^\d{4}$'),
    'katski': ('Österreich', r'^\d{4}$'), 'cmy': ('Italia', r'^\d{5}$'), 'kcmy': ('Italia', r'^\d{5}$'),
    'ctn': ('Italia', r'^\d{5}$'), 'kctn': ('Italia', r'^\d{5}$'), 'kvie': ('Österreich', r'^\d{4}$'),
    'kams': ('Nederland', r'^\d{4}\s?[A-Z]{2}$'), 'kber': ('Deutschland', r'^\d{5}$'), 'kprg': ('Česko', r'^\d{3}\s?\d{2}$'),
    'klis': ('Portugal', r'^\d{4}-\d{3}$'), 'kcph': ('Danmark', r'^\d{4}$'), 'kdub': ('Ireland', r'^[A-Z0-9]{3}\s?[A-Z0-9]{4}$'),
    'kath': ('Ελλάδα', r'^\d{3}\s?\d{2}$'), 'kbud': ('Magyarország', r'^\d{4}$'), 'kwaw': ('Polska', r'^\d{2}-\d{3}$'),
    'ksto': ('Sverige', r'^\d{3}\s?\d{2}$'), 'kosl': ('Norge', r'^\d{4}$'), 'khel': ('Suomi', r'^\d{5}$'),
    'kdxb': ('United Arab Emirates', r'^\d{99}$'),
}


def meta(code):
    if code in COUNTRY:
        return COUNTRY[code]
    if code.startswith('kfr'):
        return ('France', r'^\d{5}$')
    if code.startswith('es') or code.startswith('kes'):
        return ('España', r'^\d{5}$')
    raise SystemExit(f'unknown code {code}')


A = re.ASCII


def uq(t):
    if t is None:
        return None
    if len(t) >= 2 and t.startswith('"') and t.endswith('"'):
        t = t[1:-1].replace('""', '"')
    t = t.strip()
    return t or None


RE_HN_BAD = re.compile(r'^\s*(s/?n|km|unit|flat|suite)', re.I | A)
RE_HN_OK = re.compile(r'^\d+(\s?[A-Za-z]|-\d+|/\d+[A-Za-z]?)?$', A)
RE_HN_HEAD = re.compile(r'^\d+[A-Za-z]?(?:-\d+)?', A)


def clean_hn(t):
    if t is None or RE_HN_BAD.search(t):
        return None
    if RE_HN_OK.match(t) and len(t) <= 20:
        return t
    m = RE_HN_HEAD.match(t)
    return m.group(0) if m and m.group(0) else None


RE_COMMA_HN = re.compile(r',\s*(\d+[A-Za-z]?)\s*(?:,|$)', A)
RE_KM = re.compile(r'\bkm\b', re.I)
RE_LEAD_HN = re.compile(r'^(\d+[A-Za-z]?)\s+', A)
RE_LEAD_HN_TEST = re.compile(r'^\d+[A-Za-z]?\s+\S', A)
RE_PC5 = re.compile(r'^\d{5}$', A)


def low(s):
    return s.lower() if s is not None else None


def load(data, code):
    kinds_mode = code.startswith('k')
    allowed = KINDS if kinds_mode else BARS
    types = ('node', 'way', 'relation', 'overture')   # Overture venues too (Kenya places to stay, kkenyaov)
    country, pc_re_s = meta(code)
    pc_re = re.compile(pc_re_s)
    v, seen = [], set()
    commune = None
    with open(os.path.join(data, f'{code}_poi.csv'), encoding='utf-8') as fh:
        next(fh, None)
        for line in fh:
            line = line.rstrip('\n')
            if not line:
                continue
            f = line.split('\t')
            f += [''] * (13 - len(f))
            if f[0] == 'relation' and f[8] == '':
                commune = f
                continue
            if f[0] not in types or f[8] not in allowed or f[2] == '' or f[4] == '':
                continue
            oid = f[0] + '/' + f[1]
            if oid in seen:
                continue
            name = uq(f[4])
            if name is None:
                continue
            seen.add(oid)
            c_name = uq(commune[4]) if commune else None
            c_pcs = None
            if commune:
                raw = (uq(commune[6]) or '').replace(' ', '')
                c_pcs = raw.split(';') if raw else None
            v.append(dict(osm_id=oid, lat=float(f[2]), lng=float(f[3]), amenity=f[8], name=name,
                          hn=uq(f[9]), pc=uq(f[10]), street=uq(f[11]), place=uq(f[12]), c_name=c_name, c_pcs=c_pcs))
    if not v:
        return v, [], None, (country, pc_re)
    lat0 = sum(x['lat'] for x in v) / len(v)
    K = 111320 * math.cos(math.radians(lat0))
    Y = 111132.954 - 559.822 * math.cos(math.radians(2 * lat0)) + 1.175 * math.cos(math.radians(4 * lat0))
    for x in v:
        st = x['street']
        if st is not None and ',' in st and not RE_KM.search(st):
            m = RE_COMMA_HN.search(st)
            x['hn'] = x['hn'] if x['hn'] is not None else (m.group(1) if m else None)
            x['street'] = st.split(',', 1)[0].strip()
        st = x['street']
        if st is not None and RE_LEAD_HN_TEST.match(st):
            m = RE_LEAD_HN.match(st)
            x['hn'] = x['hn'] if x['hn'] is not None else (m.group(1) if m else None)
            x['street'] = RE_LEAD_HN.sub('', st, count=1)
        if x['street'] == '':
            x['street'] = None
        x['hn'] = clean_hn(x['hn'])
        x['pc'] = x['pc'].strip() if x['pc'] is not None and pc_re.search(x['pc'].strip()) else None
        x['x'], x['y'] = x['lng'] * K, x['lat'] * Y
        if len(x['name']) > 60:
            x['name'] = x['name'][:59].strip() + '…'
        if x['c_pcs'] is not None:
            x['c_pcs'] = [p for p in x['c_pcs'] if RE_PC5.match(p)] or None
    a = []
    with open(os.path.join(data, f'{code}_addr.csv'), encoding='utf-8') as fh:
        for line in fh:
            line = line.rstrip('\n')
            if not line:
                continue
            f = line.split('\t')
            f += [''] * (6 - len(f))
            if not re.match(r'^-?\d', f[0]) or f[2] == '':
                continue
            try:
                lat, lng = float(f[0]), float(f[1])
            except ValueError:
                continue
            hn, st, pc = uq(f[2]), uq(f[3]), uq(f[4])
            if st is not None and RE_LEAD_HN_TEST.match(st):
                m = RE_LEAD_HN.match(st)
                hn = hn if hn is not None else (m.group(1) if m else None)
                st = RE_LEAD_HN.sub('', st, count=1)
            hn = clean_hn(hn)
            pc = pc.strip() if pc is not None and pc_re.search(pc.strip()) else None
            st = st.split(',', 1)[0].strip() if st is not None else None
            a.append((lng * K, lat * Y, hn, st or None, pc))
    with open(os.path.join(data, f'{code}_roads.json'), encoding='utf-8') as fh:
        roads = json.load(fh)
    segs = []
    for e in roads.get('elements', []):
        if e.get('type') != 'way':
            continue
        g = e.get('geometry') or []
        if len(g) < 2:
            continue
        tags = e.get('tags') or {}
        nm = tags.get('name')
        nm = nm.strip() if isinstance(nm, str) else None
        hw = tags.get('highway')
        for i in range(len(g) - 1):
            p, q = g[i], g[i + 1]
            if p is None or q is None:
                continue
            segs.append((p['lon'] * K, p['lat'] * Y, q['lon'] * K, q['lat'] * Y, nm, hw))
    return v, a, segs, (country, pc_re)


EXCL_BEST = {'service', 'bridleway', 'track', 'motorway', 'footway', 'cycleway', 'path'}
CLS0 = {'primary', 'secondary', 'tertiary', 'primary_link', 'secondary_link', 'tertiary_link', 'busway', 'trunk'}
CLS1 = {'residential', 'living_street', 'pedestrian', 'unclassified'}


class Segs:
    def __init__(self, segs, cell=200.0):
        self.cell = cell
        if not segs:
            self.n = 0
            return
        arr = np.array([(s[0], s[1], s[2], s[3]) for s in segs], dtype=np.float64)
        self.x1, self.y1, self.x2, self.y2 = arr.T
        self.name = [s[4] for s in segs]
        self.hw = [s[5] for s in segs]
        self.cls = np.array([0 if h in CLS0 else 1 if h in CLS1 else 2 for h in self.hw])
        self.best_ok = np.array([h is not None and h not in EXCL_BEST for h in self.hw])
        self.any_ok = np.array([h is not None and h != 'motorway' for h in self.hw])
        self.bx0, self.bx1 = np.minimum(self.x1, self.x2), np.maximum(self.x1, self.x2)
        self.by0, self.by1 = np.minimum(self.y1, self.y2), np.maximum(self.y1, self.y2)
        self.n = len(segs)
        grid = defaultdict(list)
        c = cell
        for i in range(self.n):
            for gx in range(int(math.floor(self.bx0[i] / c)), int(math.floor(self.bx1[i] / c)) + 1):
                for gy in range(int(math.floor(self.by0[i] / c)), int(math.floor(self.by1[i] / c)) + 1):
                    grid[(gx, gy)].append(i)
        self.grid = grid

    def cand(self, x, y, r):
        if not self.n:
            return np.array([], dtype=int)
        c = self.cell
        ids = set()
        for gx in range(int(math.floor((x - r) / c)), int(math.floor((x + r) / c)) + 1):
            for gy in range(int(math.floor((y - r) / c)), int(math.floor((y + r) / c)) + 1):
                ids.update(self.grid.get((gx, gy), ()))
        if not ids:
            return np.array([], dtype=int)
        idx = np.fromiter(ids, dtype=int)
        ok = (self.bx0[idx] <= x + r) & (self.bx1[idx] >= x - r) & (self.by0[idx] <= y + r) & (self.by1[idx] >= y - r)
        return idx[ok]

    def dist(self, idx, x, y):
        dx, dy = self.x2[idx] - self.x1[idx], self.y2[idx] - self.y1[idx]
        den = dx * dx + dy * dy
        with np.errstate(invalid='ignore', divide='ignore'):
            t = np.where(den > 0, ((x - self.x1[idx]) * dx + (y - self.y1[idx]) * dy) / np.where(den > 0, den, 1), 0)
        t = np.clip(t, 0, 1)
        return np.sqrt((x - (self.x1[idx] + t * dx)) ** 2 + (y - (self.y1[idx] + t * dy)) ** 2)

    def best_road(self, x, y, r=100.0):
        idx = self.cand(x, y, r)
        idx = idx[self.best_ok[idx]] if len(idx) else idx
        if not len(idx):
            return None
        d = self.dist(idx, x, y)
        keep = d <= r
        idx, d = idx[keep], d[keep]
        if not len(idx):
            return None
        groups = {}
        for i, dd in zip(idx.tolist(), d.tolist()):
            nm = self.name[i]
            g = groups.get(nm)
            c = int(self.cls[i])
            if g is None:
                groups[nm] = [dd, c]
            else:
                g[0] = min(g[0], dd)
                g[1] = min(g[1], c)
        return min(groups.items(), key=lambda kv: kv[1][0] + 10 * kv[1][1])[0]

    def any_road(self, x, y, r=100.0):
        idx = self.cand(x, y, r)
        idx = idx[self.any_ok[idx]] if len(idx) else idx
        if not len(idx):
            return None
        d = self.dist(idx, x, y)
        return self.name[int(idx[int(np.argmin(d))])]


class Pts:
    """Points with payload; nearest within a square box (Chebyshev), ordered by Euclidean distance."""

    def __init__(self, items):
        self.items = items
        self.tree = cKDTree(np.array([(i[0], i[1]) for i in items])) if items else None

    def near(self, x, y, box, circle=None, pred=None, k=16):
        if self.tree is None:
            return None, None
        lim = box * math.sqrt(2) + 1e-9 if circle is None else min(circle, box * math.sqrt(2)) + 1e-9
        n = len(self.items)
        kk = min(k, n)
        while True:
            d, ii = self.tree.query((x, y), k=kk, distance_upper_bound=lim)
            if kk == 1:
                d, ii = [d], [ii]
            for dd, i in zip(d, ii):
                if i >= n or not math.isfinite(dd):
                    return None, None
                it = self.items[i]
                if abs(it[0] - x) > box or abs(it[1] - y) > box:
                    continue
                if circle is not None and dd > circle:
                    continue
                if pred is None or pred(it):
                    return it, dd
            if kk >= n:
                return None, None
            kk = min(n, kk * 4)

    def ball(self, x, y, r):
        if self.tree is None:
            return []
        return [(self.items[i], math.hypot(self.items[i][0] - x, self.items[i][1] - y)) for i in self.tree.query_ball_point((x, y), r)]


def process(v, a, segs, country):
    S = Segs(segs)
    a_st = Pts([p for p in a if p[3] is not None])
    a_hn = Pts([p for p in a if p[2] is not None])
    by_street_hn, by_street_pc = defaultdict(list), defaultdict(list)
    for p in a:
        if p[3] is not None and p[2] is not None:
            by_street_hn[p[3]].append(p)
        if p[3] is not None and p[4] is not None:
            by_street_pc[p[3]].append(p)
    by_street_hn = {k: Pts(val) for k, val in by_street_hn.items()}
    by_street_pc = {k: Pts(val) for k, val in by_street_pc.items()}
    a_pc = Pts([p for p in a if p[4] is not None])
    for m in v:
        m.update(street_final=None, street_src=None, hn_final=None, hn_src=None, pc_final=None, pc_src=None, skip=None)
    # 1. street
    for m in v:
        if m['street'] is not None:
            m['street_final'], m['street_src'], m['hn_final'] = m['street'], 'osm', m['hn']
            m['hn_src'] = 'osm' if m['hn'] is not None else None
    for m in v:
        if m['street_final'] is None and m['place'] is not None:
            m['street_final'], m['street_src'], m['hn_final'] = m['place'], 'osm_place', m['hn']
    todo = [m for m in v if m['street_final'] is None]
    res = [(m, a_st.near(m['x'], m['y'], 25, circle=25)[0]) for m in todo]
    for m, it in res:
        if it is not None:
            m['street_final'], m['street_src'] = it[3], 'addr'
    todo = [m for m in v if m['street_final'] is None]
    res = [(m, S.best_road(m['x'], m['y'], 100)) for m in todo]
    for m, nm in res:
        if nm is not None:
            m['street_final'], m['street_src'] = nm, 'road'
    todo = [m for m in v if m['street_final'] is None]
    res = [(m, S.any_road(m['x'], m['y'], 100)) for m in todo]
    for m, nm in res:
        if nm is not None:
            m['street_final'], m['street_src'] = nm, 'road_any'
    todo = [m for m in v if m['street_final'] is None]
    nb = Pts([(o['x'], o['y'], o['street_final']) for o in v if o['street_src'] in ('osm', 'addr')])
    res = [(m, nb.near(m['x'], m['y'], 50, circle=50)[0]) for m in todo]
    for m, it in res:
        if it is not None:
            m['street_final'], m['street_src'] = it[2], 'neighbour'
    todo = [m for m in v if m['street_final'] is None]
    res = [(m, a_st.near(m['x'], m['y'], 1500)[0]) for m in todo]
    for m, it in res:
        if it is not None:
            m['street_final'], m['street_src'] = it[3], 'addr_far'
    for m in v:
        if m['street_final'] is None and m['c_name'] is not None:
            m['street_final'], m['street_src'] = m['c_name'], 'commune'
    # 2. number
    x_rows = []
    for m in v:
        if m['street_final'] is None:
            continue
        t = by_street_hn.get(m['street_final'])
        if t is None:
            continue
        mh = m['hn']
        it, d = t.near(m['x'], m['y'], 8, circle=8, pred=(None if mh is None else (lambda p, mx=m['x'], my=m['y']: math.hypot(p[0] - mx, p[1] - my) > 1)))
        if it is None:
            continue
        lim = max(d * 1.5, d + 3)
        clash = any(o[2] != it[2] and abs(o[0] - m['x']) <= 20 and abs(o[1] - m['y']) <= 20 and od <= lim for o, od in a_hn.ball(m['x'], m['y'], 20 * math.sqrt(2)))
        if clash:
            continue
        x_rows.append((m, mh, m['hn_final'], it[2]))
    checked = [(g, t) for m, t, hf, g in x_rows if t is not None and hf is not None]
    hn_n = len(checked)
    hn_ok = round(100.0 * sum(g.lower() == t.lower() for g, t in checked) / hn_n, 1) if hn_n else None
    hn_on = hn_n < 30 or (hn_ok is not None and hn_ok >= 75)
    if hn_on:
        for m, t, hf, g in x_rows:
            if m['hn_final'] is None:
                m['hn_final'], m['hn_src'] = g, 'addr'
    # 3. postcode
    for m in v:
        if m['pc'] is not None and (m['c_pcs'] is None or m['pc'] in m['c_pcs']):
            m['pc_final'], m['pc_src'] = m['pc'], 'osm'

    def pc_ok(m):
        return (lambda p: m['c_pcs'] is None or p[4] in m['c_pcs'])

    res = []
    for m in v:
        if m['pc_final'] is None and m['street_final'] is not None:
            t = by_street_pc.get(m['street_final'])
            if t is not None:
                res.append((m, t.near(m['x'], m['y'], 50, pred=pc_ok(m))[0]))
    for m, it in res:
        if it is not None:
            m['pc_final'], m['pc_src'] = it[4], 'addr_street'
    for m in v:
        if m['pc_final'] is None and m['c_pcs'] is not None and len(m['c_pcs']) == 1:
            m['pc_final'], m['pc_src'] = m['c_pcs'][0], 'commune'
    res = [(m, a_pc.near(m['x'], m['y'], 300, pred=pc_ok(m))[0]) for m in v if m['pc_final'] is None]
    for m, it in res:
        if it is not None:
            m['pc_final'], m['pc_src'] = it[4], 'addr_near'
    known = [o for o in v if o['pc_src'] in ('osm', 'addr_street', 'commune', 'addr_near')]
    kv = Pts([(o['x'], o['y'], None, None, o['pc_final']) for o in known])
    res = []
    for m in v:
        if m['pc_final'] is None and kv.tree is not None:
            res.append((m, kv.near(m['x'], m['y'], 1e12, pred=pc_ok(m), k=8)[0]))
    for m, it in res:
        if it is not None:
            m['pc_final'], m['pc_src'] = it[4], 'nearby_venue'
    for m in v:
        if m['pc_final'] is None and m['c_pcs'] is not None:
            m['pc_final'], m['pc_src'] = m['c_pcs'][0], 'commune_first'
    # 4. skips and duplicates
    for m in v:
        if m['street_final'] is None:
            m['skip'] = 'no_street'
        elif m['c_name'] is None:
            m['skip'] = 'no_town'
    rank = {'pub': 0, 'bar': 0, 'nightclub': 1, 'biergarten': 1, 'cafe': 2}
    groups = defaultdict(list)
    for m in v:
        if m['skip'] is None:
            groups[(m['name'].strip().lower(), m['street_final'].strip().lower(), (m['hn_final'] or '').lower(), m['c_name'].lower())].append(m)
    for g in groups.values():
        g.sort(key=lambda m: (rank.get(m['amenity'], 3), m['street_src'] != 'osm', m['hn_final'] is None, m['osm_id']))
        for m in g[1:]:
            m['skip'] = 'duplicate'
    return dict(hn_n=hn_n, hn_ok=hn_ok, hn_on=hn_on)


DXB = {'دبي': 'Dubai', 'ديرة': 'Dubai', 'الشارقة': 'Sharjah', 'عجمان': 'Ajman', 'الغدير': 'Al Ghadeer', 'غنتوت': 'Ghantoot',
       'الليسيلي': 'Al Lisaili', 'لهباب': 'Lahbab', 'قريطيسه': 'Qurayteesah', 'قطاة': 'Qatah', 'نزوى': 'Nazwa'}


def ke_fix(v):
    """Kenya: the file's « communes » are wards (« 3A », « Siana »). Town = nearest town of the existing
    Kenyan places within 40 km, else the ward; no ward as street; postcodes only from real addresses."""
    towns = []
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ke_towns.txt'), encoding='utf-8') as fh:
        for part in fh.read().strip().split(';'):
            n, la, lo, c = part.split('|')
            towns.append((n, float(la), float(lo), int(c)))
    K = 111320.0
    pts = cKDTree(np.array([(lo * K * math.cos(math.radians(la)), la * K) for _, la, lo, _ in towns]))
    for m in v:
        # the nearest town, a big one counting as closer (Nairobi over a suburb's shopping centre)
        ds, ii = pts.query((m['lng'] * K * math.cos(math.radians(m['lat'])), m['lat'] * K), k=8, distance_upper_bound=40000)
        best = min(((d / (1 + math.log10(towns[i][3])), i) for d, i in zip(ds, ii) if math.isfinite(d)), default=None)
        if best is not None:
            m['c_name'] = towns[best[1]][0]
        if m['street_src'] == 'commune':
            m['street_final'] = ''
        if m['pc_src'] not in ('osm', 'addr_street', 'addr_near'):
            m['pc_final'] = None


def clean_out(s):
    return '' if s is None else re.sub(r'[\t\r\n\\]', ' ', s).strip()


def main():
    data, out, codes = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(out, exist_ok=True)
    for code in codes:
        v, a, segs, (country, _) = load(data, code)
        stats = process(v, a, segs, country) if v else {}
        if code in ('kkenya', 'kkenyaov'):
            ke_fix(v)
        for m in v:
            if code == 'kldn':
                m['c_name'] = 'London'  # as every London place already in the app
            elif code == 'kdxb' and m['c_name'] in DXB:
                m['c_name'] = DXB[m['c_name']]
            elif code == 'kbru' and m['c_name'] and ' - ' in m['c_name']:
                m['c_name'] = m['c_name'].split(' - ', 1)[0].strip()  # « Ixelles - Elsene » -> « Ixelles »
        kinds_mode = code.startswith('k')
        rows = []
        for m in v:
            if m['skip']:
                continue
            kind = m['amenity'] if kinds_mode else ('bar' if m['amenity'] in ('biergarten', 'nightclub') else m['amenity'])
            street = m['street_final'].strip()[:80].strip()
            hn = (m['hn_final'] or '').strip()[:20].strip()
            rows.append('\t'.join([m['osm_id'], kind, clean_out(m['name']), clean_out(street), clean_out(hn), clean_out(m['pc_final']),
                                   clean_out(m['c_name']), country, f"{m['lat']:.7f}", f"{m['lng']:.7f}"]))
        with open(os.path.join(out, f'{code}.tsv'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(rows) + ('\n' if rows else ''))
        cnt = defaultdict(int)
        for m in v:
            cnt['street:' + str(m['street_src'])] += 1
            cnt['skip:' + str(m['skip'])] += 1
            if not m['skip']:
                cnt['kind:' + m['amenity']] += 1
                cnt['pc:' + str(m['pc_src'])] += 1
        rep = dict(code=code, venues=len(v), rows=len(rows), addr=len(a), segs=len(segs or []), **stats, **dict(sorted(cnt.items())))
        with open(os.path.join(out, f'{code}.report.json'), 'w', encoding='utf-8') as fh:
            json.dump(rep, fh, ensure_ascii=False)
        print(json.dumps(rep, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
