#!/usr/bin/env python3
"""Turns data/things/raw/<family>.tsv (Wikidata) into data/things/final/<family>.tsv for the things table:
wikidata_id, family, title, original_title, year, creator, notoriety, aliases (|), short_name, article, photo.

Usage: finalize_things.py RAW_DIR OUT_DIR
"""
import os, re, sys, unicodedata

ORDER = ['film', 'serie', 'livre', 'bd', 'album', 'artiste', 'club', 'jeu_societe', 'jeu_video', 'plat', 'boisson', 'spectacle', 'festival']
FR_ONLY = {'plat', 'boisson'}
MASC, FEM = 'Q499327', 'Q1775415'
CATEGORIES = {'restauration rapide', 'dessert', 'pâtisserie', 'plat', 'mets', 'aliment', 'nourriture', 'boisson', 'boisson alcoolisée', 'cocktail avec alcool', 'boisson non alcoolisée', 'soda', 'repas'}
FEST = re.compile(r'fest|mostra|biennale|berlinale|carnaval|rock|jazz|solidays|coachella|glastonbury|tomorrowland|lollapalooza|primavera|s[oó]nar|burning man|eurock|francofolies|charrues|bourges|roskilde|sziget|woodstock|wacken|pal[eé]o|montreux|we love green|hellfest|main square|garorock|cannes|sundance|venise|venice|toronto|awakenings|dekmantel|ultra music|electric|weekend|open.?air|music', re.I)


def norm(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def clean(s, n):
    s = re.sub(r'\s+', ' ', (s or '').replace('\t', ' ')).strip()
    return s[:n].strip()


def main():
    raw, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    genders = {}
    gp = os.path.join(raw, 'genders.tsv')
    if os.path.exists(gp):
        for line in open(gp, encoding='utf-8'):
            w, g = line.rstrip('\n').split('\t')
            genders.setdefault(w.lower(), set()).add(g)
    seen = set()
    for fam in ORDER:
        p = os.path.join(raw, f'{fam}.tsv')
        if not os.path.exists(p):
            print(fam, 'missing')
            continue
        rows, skipped = [], 0
        for line in open(p, encoding='utf-8'):
            f = line.rstrip('\n').split('\t')
            f += [''] * (10 - len(f))
            q, sl, fr, en, orig, year, cr, al, sh, co = f[:10]
            if not q.startswith('Q') or q in seen:
                skipped += 1
                continue
            # Some famous titles came back without any label (Pulp Fiction, Alien…): their original title stands in.
            title = fr or ('' if fam in FR_ONLY else (en or orig))
            title = clean(title, 120)
            if not title or re.fullmatch(r'Q\d+', title) or len(title) > 100:
                skipped += 1
                continue
            if fam in FR_ONLY and (re.search(r'\d', title) or len(title) > 50 or title.lower().startswith(('cuisine', 'liste')) or title.lower() in CATEGORIES):
                skipped += 1
                continue
            if fam == 'festival' and not FEST.search(title + ' ' + en):
                skipped += 1
                continue
            seen.add(q)
            original = ''
            for cand in (orig, en):
                if cand and norm(cand) != norm(title):
                    original = clean(cand, 200)
                    break
            y = year if re.fullmatch(r'\d{4}', year or '') and 1000 <= int(year) <= 2030 else ''
            aliases = []
            for a in (al.split('|') if al else []) + ([en] if en and norm(en) != norm(title) and en != original else []):
                a = clean(a, 80)
                if a and norm(a) != norm(title) and a not in aliases:
                    aliases.append(a)
            aliases = aliases[:6]
            short, article = '', ''
            if fam == 'club':
                shorts = [s for s in (sh.split('|') if sh else []) if 1 < len(s) <= 12]
                short = min(shorts, key=len) if shorts else ''
                if title.lower().startswith(('équipe', 'equipe')):
                    article = "l'"
                elif co == 'Q142':
                    article = "l'" if re.match(r'^[aeiouyàâäéèêëîïôöùûüœh]', title, re.I) else 'le'
            if fam in FR_ONLY:
                w = title.split(' ')[0].split('-')[0].lower()
                g = genders.get(w, set())
                if FEM in g and MASC not in g:
                    article = 'une'
                elif MASC in g:
                    article = 'un'
                elif w.endswith(('s', 'x')) and len(w) > 3:
                    article = 'des'
                elif w.endswith('e') and not w.endswith(('age', 'isme', 'ème', 'ède', 'one', 'ome', 'ste', 'ère', 'ble', 'tre', 'ice')):
                    article = 'une'
                else:
                    article = 'un'
            photo = 't' if fam in FR_ONLY else 'f'
            rows.append([q, fam, title, original, y, clean(cr, 120), sl or '0', '|'.join(a.replace('|', ' ') for a in aliases), short, article, photo])
        with open(os.path.join(out, f'{fam}.tsv'), 'w', encoding='utf-8') as fh:
            for r in rows:
                fh.write('\t'.join(x.replace('\\', ' ') for x in r) + '\n')
        print(fam, len(rows), 'kept', skipped, 'skipped')


if __name__ == '__main__':
    main()
