#!/usr/bin/env python3
"""Dishes and drinks everyone orders in France, looked up on Wikidata by their French name (CC0).
For each name, keeps the item with that exact French label (or alias) that has the most sitelinks.
Writes data/things/raw/curated_<family>.tsv in the same format as wikidata_things.py.
"""
import json, os, sys, time, urllib.parse, urllib.request

EP = 'https://query.wikidata.org/sparql'
UA = 'sixseven-things/1.0 (https://github.com/qcopps/sixseven-osm-data; curated dishes and drinks)'
OUT = sys.argv[1] if len(sys.argv) > 1 else 'data/things/raw'

PLATS = ['flan pâtissier', 'flan', 'sushi', 'pizza', 'croque-monsieur', 'croque-madame', 'steak frites', 'steak tartare', 'raclette', 'fondue savoyarde',
         'tartiflette', 'bœuf bourguignon', 'macaron', 'crème brûlée', 'pain au chocolat', 'quiche lorraine', 'bao', 'pad thaï', 'paella', 'tiramisu',
         'cheesecake', 'choucroute', 'cassoulet', 'bouillabaisse', 'aligot', 'blanquette de veau', 'coq au vin', 'gratin dauphinois', 'hachis parmentier',
         'magret de canard', 'confit de canard', 'escargots de Bourgogne', 'huître', 'sole meunière', 'salade niçoise', "soupe à l'oignon", 'galette de sarrasin',
         'kouign-amann', 'canelé', 'madeleine', 'chouquette', 'religieuse', 'opéra', 'saint-honoré', 'fraisier', 'tarte au citron meringuée', 'profiterole',
         'île flottante', 'mousse au chocolat', 'fondant au chocolat', 'brownie', 'doughnut', 'bagel', 'bánh mì', 'nachos', 'ceviche', 'gyoza', 'dim sum',
         'frites', 'fish and chips', 'club sandwich', 'jambon-beurre', 'œufs Bénédicte', 'tacos', 'pâtes à la carbonara', 'burger', 'crêpe Suzette',
         'clafoutis', 'far breton', 'baguette', 'mont-blanc', 'charlotte', 'tarte tropézienne', 'pizza napolitaine', 'pizza quatre fromages', 'poulet rôti',
         'bœuf Wellington', 'tajine', 'couscous', 'carpaccio', 'burrata', 'guacamole', 'houmous', 'onigiri', 'tempura', 'donburi', 'bibimbap', 'gnocchi',
         'pâtes au pesto', 'spaghetti bolognaise', 'osso buco', 'vitello tonnato', 'focaccia', 'arancini', 'panna cotta', 'cannolo', 'gelato']
BOISSONS = ['spritz', 'Aperol Spritz', 'gin tonic', 'champagne', 'expresso', 'cappuccino', 'café crème', 'café au lait', 'latte', 'thé', 'chocolat chaud',
            'limonade', 'Coca-Cola', 'Orangina', 'kir', 'kir royal', 'rhum arrangé', 'whisky', 'vodka', 'gin', 'tequila', 'cidre', 'sangria', 'piña colada',
            'Cosmopolitan', 'Old fashioned', 'Moscow mule', 'Espresso martini', 'daïquiri', 'caïpirinha', 'dry martini', 'Manhattan', 'Hugo spritz',
            'India pale ale', 'bière blanche', 'Guinness', 'pastis', 'Lillet', 'calvados', 'cognac', 'armagnac', 'chartreuse', 'génépi', 'limoncello',
            'sake', 'rhum', 'mezcal', 'pisco sour', 'Mai Tai', 'Long Island iced tea', 'mimosa', 'Bellini', 'Americano', 'Paloma', 'Tom Collins',
            'Whisky sour', 'Sex on the beach', 'smoothie', 'milk-shake', 'kombucha', 'matcha', 'chaï', 'jus d’orange', 'diabolo menthe', 'Perrier']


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
    return []


def v(b, k):
    return b[k]['value'] if k in b else ''


def fetch(names):
    out = {}
    for i in range(0, len(names), 40):
        chunk = names[i:i + 40]
        q = '''SELECT ?name ?item ?sl ?fr ?en WHERE {
  VALUES ?name { %s }
  { ?item rdfs:label ?name } UNION { ?item skos:altLabel ?name }
  ?item wikibase:sitelinks ?sl .
  FILTER NOT EXISTS { ?item wdt:P31 wd:Q5 } FILTER NOT EXISTS { ?item wdt:P31 wd:Q4167410 }
  FILTER NOT EXISTS { ?item wdt:P31 wd:Q4830453 } FILTER NOT EXISTS { ?item wdt:P31 wd:Q486972 }
  OPTIONAL { ?item rdfs:label ?fr FILTER(lang(?fr) = "fr") }
  OPTIONAL { ?item rdfs:label ?en FILTER(lang(?en) = "en") }
}''' % ' '.join(json.dumps(n) + '@fr' for n in chunk)
        for b in run(q):
            n = v(b, 'name')
            sl = int(v(b, 'sl') or 0)
            if n not in out or sl > out[n][1]:
                out[n] = (v(b, 'item').rsplit('/', 1)[-1], sl, v(b, 'fr'), v(b, 'en'))
        time.sleep(3)
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    for fam, names in (('plat', PLATS), ('boisson', BOISSONS)):
        got = fetch(names)
        with open(os.path.join(OUT, f'curated_{fam}.tsv'), 'w', encoding='utf-8') as fh:
            for n in names:
                if n in got:
                    q, sl, fr, en = got[n]
                    # the French name asked for is the title (« flan pâtissier » rather than an odd label)
                    fh.write('\t'.join([q, str(sl), fr or n, en, '', '', '', '', '', '']) + '\n')
        print(fam, len(got), 'of', len(names), 'missing:', [n for n in names if n not in got], flush=True)


if __name__ == '__main__':
    main()
