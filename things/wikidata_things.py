#!/usr/bin/env python3
"""Titles for the six-seven « choses » catalogue, from Wikidata (CC0).

One SPARQL query per family; writes data/things/raw/<family>.tsv with one line per item:
qid, sitelinks, fr label, en label, original title, year, creator, fr aliases (|), short name, country qid.
Also writes data/things/raw/classes.tsv (the label of every class used, to check the ids)
and data/things/raw/genders.tsv (French noun -> grammatical gender, for « un / une »).
"""
import json, os, sys, time, urllib.parse, urllib.request

EP = 'https://query.wikidata.org/sparql'
UA = 'sixseven-things/1.0 (https://github.com/qcopps/sixseven-osm-data; catalogue import)'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data/things/raw'

# family -> (classes, min sitelinks, limit, creator property path, date property, extra)
FAM = {
    'film': (['Q11424', 'Q24869', 'Q202866'], 15, 10000, 'wdt:P57', 'wdt:P577'),
    'serie': (['Q5398426', 'Q1259759', 'Q581714', 'Q117467246', 'Q63952888', 'Q526877'], 10, 4000, 'wdt:P170|wdt:P57', 'wdt:P580'),
    'livre': (['Q7725634', 'Q8261', 'Q47461344', 'Q571', 'Q1667921'], 12, 6000, 'wdt:P50', 'wdt:P577'),
    'bd': (['Q14406742', 'Q725377', 'Q21198342', 'Q1760610', 'Q8274', 'Q867335'], 5, 3000, 'wdt:P50|wdt:P170', 'wdt:P577'),
    'album': (['Q482994', 'Q208569', 'Q209939'], 10, 4000, 'wdt:P175', 'wdt:P577'),
    'jeu_societe': (['Q131436', 'Q142714', 'Q1643932'], 6, 1500, 'wdt:P287|wdt:P50', 'wdt:P577'),
    'jeu_video': (['Q7889'], 20, 5000, 'wdt:P178', 'wdt:P577'),
    'spectacle': (['Q2743', 'Q1344', 'Q25379', 'Q1371849'], 10, 2000, 'wdt:P86', None),
    'festival': (['Q868557', 'Q220505', 'Q132241'], 5, 2000, None, 'wdt:P571'),
    'club': (['Q476028', 'Q6979593', 'Q13393265', 'Q4498974', 'Q14752149', 'Q17156793'], 8, 5000, None, 'wdt:P571'),
}
# artists: bands and people whose occupation is music
ART_BANDS = ['Q215380', 'Q5741069', 'Q9212979', 'Q2088357']
ART_JOBS = ['Q177220', 'Q2252262', 'Q639669', 'Q130857', 'Q488205', 'Q36834', 'Q753110']
# dishes and drinks: instance or subclass of these
PLAT = ['Q746549', 'Q182940', 'Q477248', 'Q28803', 'Q41415', 'Q9266', 'Q13276', 'Q10943', 'Q178', 'Q6663', 'Q177']
BOISSON = ['Q134768', 'Q154', 'Q147538', 'Q8486', 'Q6097', 'Q44', 'Q282', 'Q178780']


def run(q, tries=4):
    data = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(EP, data=data, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:  # timeouts and 429: wait and retry
            print('  retry', i + 1, e, flush=True)
            time.sleep(20 * (i + 1))
    raise SystemExit('query failed')


def v(b, k):
    return b[k]['value'] if k in b else ''


def qid(u):
    return u.rsplit('/', 1)[-1]


SELECT = '''SELECT ?item (MAX(?sl0) AS ?sl) (SAMPLE(?fr0) AS ?fr) (SAMPLE(?en0) AS ?en) (SAMPLE(?orig0) AS ?orig) (MIN(?d0) AS ?d)
  (SAMPLE(?cr0) AS ?cr) (GROUP_CONCAT(DISTINCT ?al0; separator="|") AS ?al) (SAMPLE(?sh0) AS ?sh) (SAMPLE(?co0) AS ?co) WHERE {
  %s
  ?item wikibase:sitelinks ?sl0 . FILTER(?sl0 >= %d)
  OPTIONAL { ?item rdfs:label ?fr0 FILTER(lang(?fr0) = "fr") }
  OPTIONAL { ?item rdfs:label ?en0 FILTER(lang(?en0) = "en") }
  OPTIONAL { ?item wdt:P1476 ?orig0 }
  %s
  %s
  OPTIONAL { ?item skos:altLabel ?al0 FILTER(lang(?al0) = "fr") }
  OPTIONAL { ?item wdt:P1813 ?sh0 }
  OPTIONAL { ?item wdt:P17 ?co0 }
} GROUP BY ?item ORDER BY DESC(?sl) LIMIT %d'''


def creator_clause(path):
    if not path:
        return ''
    return 'OPTIONAL { ?item %s ?c0 . ?c0 rdfs:label ?cr0 FILTER(lang(?cr0) IN ("fr", "en")) }' % path


def date_clause(path):
    return 'OPTIONAL { ?item %s ?d0 }' % path if path else ''


def write(fam, rows):
    with open(os.path.join(OUT, f'{fam}.tsv'), 'w', encoding='utf-8') as fh:
        for b in rows:
            vals = [qid(v(b, 'item')), v(b, 'sl'), v(b, 'fr'), v(b, 'en'), v(b, 'orig'), v(b, 'd')[:4].lstrip('+'), v(b, 'cr'), v(b, 'al'), v(b, 'sh'), qid(v(b, 'co')) if v(b, 'co') else '']
            fh.write('\t'.join(x.replace('\t', ' ').replace('\n', ' ') for x in vals) + '\n')
    print(fam, len(rows), flush=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    # 1. labels of every class, to check the ids
    allc = sorted({c for f in FAM.values() for c in f[0]} | set(ART_BANDS) | set(ART_JOBS) | set(PLAT) | set(BOISSON))
    rows = run('SELECT ?c ?l WHERE { VALUES ?c { %s } OPTIONAL { ?c rdfs:label ?l FILTER(lang(?l) = "en") } }' % ' '.join('wd:' + c for c in allc))
    with open(os.path.join(OUT, 'classes.tsv'), 'w', encoding='utf-8') as fh:
        for b in rows:
            fh.write(qid(v(b, 'c')) + '\t' + v(b, 'l') + '\n')
    only = set(sys.argv[2:])
    for fam, (classes, minsl, limit, cr, dt) in FAM.items():
        if only and fam not in only:
            continue
        where = '?item wdt:P31 ?cls . VALUES ?cls { %s }' % ' '.join('wd:' + c for c in classes)
        write(fam, run(SELECT % (where, minsl, creator_clause(cr), date_clause(dt), limit)))
        time.sleep(5)
    if not only or 'club' in only:
        rugby = run(SELECT % ('?item wdt:P641 wd:Q5849 ; wdt:P31/wdt:P279* wd:Q847017 .', 8, '', date_clause('wdt:P571'), 800))
        write('club_rugby', rugby)
        time.sleep(5)
    if not only or 'artiste' in only:
        bands = run(SELECT % ('?item wdt:P31 ?cls . VALUES ?cls { %s }' % ' '.join('wd:' + c for c in ART_BANDS), 25, '', date_clause('wdt:P571'), 3000))
        time.sleep(5)
        # performers: a music occupation AND a record label (keeps out Goethe, Luther, Pelé…)
        people = run(SELECT % ('?item wdt:P31 wd:Q5 ; wdt:P106 ?job ; wdt:P264 ?lab . VALUES ?job { %s }' % ' '.join('wd:' + c for c in ART_JOBS), 30, '', '', 4000))
        time.sleep(5)
        # classical composers (concerts of their works)
        people += run(SELECT % ('?item wdt:P31 wd:Q5 ; wdt:P106 wd:Q36834 ; wdt:P136 ?g . VALUES ?g { wd:Q9730 wd:Q1344 wd:Q207338 }', 60, '', '', 400))
        seen, both = set(), []
        for b in sorted(bands + people, key=lambda b: -int(v(b, 'sl') or 0)):
            if v(b, 'item') not in seen:
                seen.add(v(b, 'item'))
                both.append(b)
        write('artiste', both)
        time.sleep(5)
    for fam, classes, minsl, limit in (('plat', PLAT, 8, 3000), ('boisson', BOISSON, 6, 2000)):
        if only and fam not in only:
            continue
        where = '?item (wdt:P31|wdt:P279) ?cls . VALUES ?cls { %s } FILTER NOT EXISTS { ?item wdt:P31 wd:Q5 }' % ' '.join('wd:' + c for c in classes)
        rows = run(SELECT % (where, minsl, '', '', limit))
        write(fam, rows)
        time.sleep(5)
    # 2. French nouns and their gender (for « un / une ») : the first word of every dish and drink
    words = set()
    for fam in ('plat', 'boisson'):
        p = os.path.join(OUT, f'{fam}.tsv')
        if os.path.exists(p):
            for line in open(p, encoding='utf-8'):
                f = line.rstrip('\n').split('\t')
                if f[2]:
                    words.add(f[2].split(' ')[0].split('-')[0].lower())
    words = sorted(w for w in words if w.isalpha())
    out = []
    for i in range(0, len(words), 300):
        chunk = words[i:i + 300]
        q = '''SELECT ?lemma ?g WHERE { VALUES ?lemma { %s } ?l dct:language wd:Q150 ; wikibase:lexicalCategory wd:Q1084 ; wikibase:lemma ?lemma ; wdt:P5185 ?g . }''' % ' '.join(json.dumps(w) + '@fr' for w in chunk)
        out += [(v(b, 'lemma'), qid(v(b, 'g'))) for b in run(q)]
        time.sleep(3)
    with open(os.path.join(OUT, 'genders.tsv'), 'w', encoding='utf-8') as fh:
        for w, g in out:
            fh.write(f'{w}\t{g}\n')
    print('genders', len(out))


if __name__ == '__main__':
    main()
