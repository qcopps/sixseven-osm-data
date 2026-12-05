#!/usr/bin/env python3
"""A few titles asked for by hand (albums) that the big lists missed, looked up on Wikidata (CC0) by their English
label and year. Writes data/things/final/picks.tsv straight in the final format (q, family, title, original, year,
creator, notoriety, aliases, short, article, photo) for osm_import.things_tick.
"""
import json, os, sys, time, urllib.parse, urllib.request

EP = 'https://query.wikidata.org/sparql'
UA = 'sixseven-things/1.0 (https://github.com/qcopps/sixseven-osm-data; titles picked by hand)'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data/things/final/picks.tsv'

# (English label, year, family)
PICKS = [
    ('Kill Bill: Volume 1', 2003, 'film'),
    ('The Castle of Cagliostro', 1979, 'film'), ('Nausicaä of the Valley of the Wind', 1984, 'film'),
    ('Castle in the Sky', 1986, 'film'), ('My Neighbor Totoro', 1988, 'film'), ("Kiki's Delivery Service", 1989, 'film'),
    ('Porco Rosso', 1992, 'film'), ('Princess Mononoke', 1997, 'film'), ('Spirited Away', 2001, 'film'),
    ("Howl's Moving Castle", 2004, 'film'), ('Ponyo', 2008, 'film'), ('The Wind Rises', 2013, 'film'),
    ('The Boy and the Heron', 2023, 'film'),
]


def run(q, tries=4):
    data = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(EP, data=data, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:
            print('  retry', i + 1, e, flush=True)
            time.sleep(15 * (i + 1))
    return []


def v(b, k):
    return b[k]['value'] if k in b else ''


def clean(s):
    return ' '.join((s or '').replace('\t', ' ').split())


def main():
    rows = []
    for en, year, fam in PICKS:
        q = '''SELECT ?item ?sl ?fr ?orig ?dirL (GROUP_CONCAT(DISTINCT ?alias; separator="|") AS ?aliases) WHERE {
  ?item rdfs:label %s ; wdt:P577 ?d ; wikibase:sitelinks ?sl .
  FILTER(YEAR(?d) >= %d && YEAR(?d) <= %d)
  ?item wdt:P31/wdt:P279* wd:Q11424 .
  OPTIONAL { ?item rdfs:label ?fr FILTER(lang(?fr) = "fr") }
  OPTIONAL { ?item wdt:P1476 ?orig }
  OPTIONAL { ?item wdt:P57 ?dir . ?dir rdfs:label ?dirL FILTER(lang(?dirL) = "fr") }
  OPTIONAL { ?item skos:altLabel ?alias FILTER(lang(?alias) = "fr") }
} GROUP BY ?item ?sl ?fr ?orig ?dirL ORDER BY DESC(?sl) LIMIT 1''' % (json.dumps(en) + '@en', year - 1, year + 1)
        got = run(q)
        if not got:
            print('missing:', en, year, flush=True)
            continue
        b = got[0]
        qid = v(b, 'item').rsplit('/', 1)[-1]
        title = clean(v(b, 'fr')) or en
        orig = clean(v(b, 'orig'))
        aliases = '|'.join(a for a in (clean(x) for x in v(b, 'aliases').split('|')) if a and a != title)[:500]
        rows.append('\t'.join([qid, fam, title, '' if orig == title else orig, str(year), clean(v(b, 'dirL')), v(b, 'sl') or '0', aliases, '', '', 'f']))
        print('ok', en, '->', qid, title, flush=True)
        time.sleep(2)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(rows) + ('\n' if rows else ''))
    print(len(rows), 'of', len(PICKS), flush=True)


if __name__ == '__main__':
    main()
