#!/usr/bin/env python3
"""Lists for the six-seven « choses » albums, from Wikidata (CC0): prizes, sagas, directors, a genre.
Writes data/things/albums/<key>.tsv : qid, sitelinks, fr label, en label, year, creator (one line per item, in album order).
"""
import json, os, sys, time, urllib.parse, urllib.request

EP = 'https://query.wikidata.org/sparql'
UA = 'sixseven-things/1.0 (https://github.com/qcopps/sixseven-osm-data; album lists)'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data/things/albums'


def run(q, tries=4):
    data = urllib.parse.urlencode({'query': q, 'format': 'json'}).encode()
    for i in range(tries):
        try:
            req = urllib.request.Request(EP, data=data, headers={'User-Agent': UA, 'Accept': 'application/sparql-results+json'})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)['results']['bindings']
        except Exception as e:
            print('  retry', i + 1, e, flush=True)
            time.sleep(20 * (i + 1))
    print('  FAILED', flush=True)
    return []


def v(b, k):
    return b[k]['value'] if k in b else ''


LABELS = '''OPTIONAL { ?item rdfs:label ?fr0 FILTER(lang(?fr0) = "fr") }
  OPTIONAL { ?item rdfs:label ?en0 FILTER(lang(?en0) = "en") }
  OPTIONAL { ?item wikibase:sitelinks ?sl0 }'''

# prize -> work. The prize is sometimes on the author, with « for work » (P1686) as qualifier.
PRIZE = '''SELECT ?item (MAX(?sl0) AS ?sl) (SAMPLE(?fr0) AS ?fr) (SAMPLE(?en0) AS ?en) (MIN(?y0) AS ?y) (SAMPLE(?cr0) AS ?cr) WHERE {
  ?award rdfs:label "%s"@fr .
  ?x p:P166 ?st . ?st ps:P166 ?award .
  OPTIONAL { ?st pq:P585 ?t } OPTIONAL { ?st pq:P1686 ?work }
  BIND(COALESCE(?work, ?x) AS ?item)
  FILTER NOT EXISTS { ?item wdt:P31 wd:Q5 }
  OPTIONAL { ?item wdt:P577 ?d }
  BIND(YEAR(COALESCE(?t, ?d)) AS ?y0)
  OPTIONAL { ?item %s ?c . ?c rdfs:label ?cr0 FILTER(lang(?cr0) = "fr") }
  %s
} GROUP BY ?item ORDER BY ?y'''

SAGA = '''SELECT ?item (MAX(?sl0) AS ?sl) (SAMPLE(?fr0) AS ?fr) (SAMPLE(?en0) AS ?en) (MIN(YEAR(?d)) AS ?y) (SAMPLE(?cr0) AS ?cr) WHERE {
  ?item wdt:P31 ?cls . VALUES ?cls { wd:Q11424 wd:Q24869 wd:Q202866 }
  ?item wdt:P179 ?s . ?s rdfs:label ?sname FILTER(lang(?sname) = "en" && CONTAINS(LCASE(?sname), "%s"))
  OPTIONAL { ?item wdt:P577 ?d }
  OPTIONAL { ?item wdt:P57 ?c . ?c rdfs:label ?cr0 FILTER(lang(?cr0) = "fr") }
  %s
} GROUP BY ?item ORDER BY ?y'''

DIRECTOR = '''SELECT ?item (MAX(?sl0) AS ?sl) (SAMPLE(?fr0) AS ?fr) (SAMPLE(?en0) AS ?en) (MIN(YEAR(?d)) AS ?y) (SAMPLE(?cr0) AS ?cr) WHERE {
  ?dir rdfs:label "%s"@fr ; wdt:P31 wd:Q5 .
  ?item wdt:P57 ?dir ; wdt:P31 ?cls . VALUES ?cls { wd:Q11424 wd:Q24869 wd:Q202866 }
  OPTIONAL { ?item wdt:P577 ?d }
  ?dir rdfs:label ?cr0 FILTER(lang(?cr0) = "fr")
  %s
} GROUP BY ?item ORDER BY ?y'''

GENRE = '''SELECT ?item (MAX(?sl0) AS ?sl) (SAMPLE(?fr0) AS ?fr) (SAMPLE(?en0) AS ?en) (MIN(YEAR(?d)) AS ?y) (SAMPLE(?cr0) AS ?cr) WHERE {
  ?g rdfs:label "%s"@fr .
  ?item wdt:P136 ?g ; wdt:P31 wd:Q11424 .
  OPTIONAL { ?item wdt:P577 ?d }
  OPTIONAL { ?item wdt:P57 ?c . ?c rdfs:label ?cr0 FILTER(lang(?cr0) = "fr") }
  %s
} GROUP BY ?item ORDER BY DESC(?sl) LIMIT %d'''

JOBS = [
    ('goncourt', PRIZE % ('prix Goncourt', 'wdt:P50', LABELS)),
    ('renaudot', PRIZE % ('prix Renaudot', 'wdt:P50', LABELS)),
    ('palme-or', PRIZE % ("Palme d'or", 'wdt:P57', LABELS)),
    ('oscar-film', PRIZE % ('Oscar du meilleur film', 'wdt:P57', LABELS)),
    ('cesar-film', PRIZE % ('César du meilleur film', 'wdt:P57', LABELS)),
    ('saga-james-bond', SAGA % ('james bond', LABELS)),
    ('saga-star-wars', SAGA % ('star wars', LABELS)),
    ('saga-harry-potter', SAGA % ('harry potter', LABELS)),
    ('saga-seigneur-anneaux', SAGA % ('lord of the rings', LABELS)),
    ('saga-hunger-games', SAGA % ('hunger games', LABELS)),
    ('saga-mission-impossible', SAGA % ('mission: impossible', LABELS)),
    ('saga-rocky', SAGA % ('rocky', LABELS)),
    ('saga-indiana-jones', SAGA % ('indiana jones', LABELS)),
    ('saga-marvel', SAGA % ('marvel cinematic universe', LABELS)),
    ('saga-fast-furious', SAGA % ('fast & furious', LABELS)),
    ('saga-pirates-caraibes', SAGA % ('pirates of the caribbean', LABELS)),
    ('saga-toy-story', SAGA % ('toy story', LABELS)),
    ('real-scorsese', DIRECTOR % ('Martin Scorsese', LABELS)),
    ('real-tarantino', DIRECTOR % ('Quentin Tarantino', LABELS)),
    ('real-kubrick', DIRECTOR % ('Stanley Kubrick', LABELS)),
    ('real-nolan', DIRECTOR % ('Christopher Nolan', LABELS)),
    ('real-truffaut', DIRECTOR % ('François Truffaut', LABELS)),
    ('real-miyazaki', DIRECTOR % ('Hayao Miyazaki', LABELS)),
    ('real-spielberg', DIRECTOR % ('Steven Spielberg', LABELS)),
    ('real-coppola', DIRECTOR % ('Francis Ford Coppola', LABELS)),
    ('real-wes-anderson', DIRECTOR % ('Wes Anderson', LABELS)),
    ('real-villeneuve', DIRECTOR % ('Denis Villeneuve', LABELS)),
    ('genre-gangsters', GENRE % ('film de gangsters', LABELS, 30)),
    ('genre-western', GENRE % ('western', LABELS, 30)),
    ('genre-sf', GENRE % ('film de science-fiction', LABELS, 40)),
    ('genre-horreur', GENRE % ("film d'horreur", LABELS, 30)),
    ('genre-animation', GENRE % ("film d'animation", LABELS, 40)),
    ('genre-noel', GENRE % ('film de Noël', LABELS, 25)),
    ('genre-casse', GENRE % ('film de casse', LABELS, 25)),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    only = set(sys.argv[2:])
    for key, q in JOBS:
        if only and key not in only:
            continue
        rows = run(q)
        with open(os.path.join(OUT, f'{key}.tsv'), 'w', encoding='utf-8') as fh:
            for b in rows:
                if not v(b, 'item'):
                    continue
                vals = [v(b, 'item').rsplit('/', 1)[-1], v(b, 'sl'), v(b, 'fr'), v(b, 'en'), v(b, 'y'), v(b, 'cr')]
                fh.write('\t'.join(x.replace('\t', ' ').replace('\n', ' ') for x in vals) + '\n')
        print(key, len(rows), flush=True)
        time.sleep(4)


if __name__ == '__main__':
    main()
