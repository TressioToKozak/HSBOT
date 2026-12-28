import hashlib
import html
import json
import re
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DEFAULT_STORE=ROOT/'bg_data'
PRIMARY='https://hsbg.cards'


def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def plain(value):
    return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>','',value or ''))).strip()


def normalize(records):
    """The input must be the public BG-only endpoint, never an unfiltered HS dump.

    Source current pool includes generated tokens; it does NOT imply purchasability.
    API `id` is kept separate from an explicit DBF ID.
    """
    variants=[]
    seen=set()
    for row in records:
        if not isinstance(row.get('id'),int) or not row.get('cardType') or not row.get('name'):
            raise ValueError('Invalid hsbg.cards record')
        if row['id'] in seen: raise ValueError('Duplicate hsbg.cards ID')
        seen.add(row['id'])
        for variant in ('normal','golden'):
            if variant=='golden' and not (row.get('imageGold') or row.get('dbfIdGold')): continue
            gold=variant=='golden'
            variants.append(dict(
                key=f"hsbg:{row['id']}:{variant}", hsbg_id=row['id'],variant=variant,
                external_id=row.get('externalId') if not gold else None,
                dbf_id=row.get('dbfIdGold') if gold else row.get('dbfId'),
                name=row['name'].strip(),kind=row['cardType'],
                text=plain(row.get('textGold' if gold else 'text')),
                attack=row.get('attackGold' if gold else 'attack'),
                health=row.get('healthGold' if gold else 'health'),
                tier=row.get('tier'),cost=row.get('manaCost'),armor=row.get('armor'),
                tribes=row.get('minionTypes',[]),categories=row.get('categories',[]),
                duos_only=row.get('isDuosOnly'),solos_only=row.get('isSolosOnly'),
                parent_id=row.get('parentId'),child_ids=row.get('childIds',[]),
                source_pool='current',source_pool_flag=row.get('pool'),purchasable=None,
                is_skin=row.get('isHeroSkin'),is_timewarped=row.get('isTimewarped'),
                variant_identity='visual_only_unresolved' if gold and not row.get('dbfIdGold') else 'game_card',
                source_updated_at=row.get('updatedAt'),
                image_url=row.get('imageGold' if gold else 'image'),
                provenance='hsbg.cards/api/v1/cards?pool=current',
            ))
    return variants


def map_simulator(variants, engine, runtime_lookup=None):
    by_id={r['id']:(i+1,r) for i,r in enumerate(engine['cards'])}
    by_dbf={}
    for i,row in enumerate(engine['cards']): by_dbf.setdefault(row.get('dbf'),[]).append((i+1,row))
    for variant in variants:
        external=by_id.get(variant['external_id'])
        dbf=by_dbf.get(variant['dbf_id'],[]) if variant['dbf_id'] is not None else []
        if external and dbf and (len(dbf)!=1 or dbf[0][1]['id']!=external[1]['id']):
            variant['simulator']=dict(status='id_conflict',card_id=None,embedding_index=None)
            continue
        if external and variant['dbf_id'] is not None and external[1].get('dbf')!=variant['dbf_id']:
            variant['simulator']=dict(status='id_conflict',card_id=None,embedding_index=None)
            continue
        match=external or (dbf[0] if len(dbf)==1 else None)
        if not match:
            variant['simulator']=dict(status='not_in_simulator',card_id=None,embedding_index=None)
            continue
        index,row=match
        differences={}
        for remote,local in [('attack','atk'),('health','hp'),('tier','tier'),('text','text')]:
            a,b=variant.get(remote),row.get(local)
            if a is not None and (plain(a) if remote=='text' else a)!=(plain(b) if remote=='text' else b):
                differences[remote]=dict(current=a,simulator=b)
        runtime_ok=False
        if runtime_lookup is not None:
            try: runtime_ok=runtime_lookup(index)[0]==row['id']
            except (IndexError,ValueError,TypeError): pass
        variant['simulator']=dict(status='mapped_with_differences' if differences else 'mapped_metadata_match',
                                  card_id=row['id'],source_embedding_index=index,
                                  embedding_index=index if runtime_ok else None,
                                  runtime_index_verified=runtime_ok,differences=differences,
                                  behavior_compatibility='unverified')


def verify_official(variants, official):
    """Only records with explicit BG metadata qualify as Blizzard verification."""
    by_id={r['id']:r for r in official if isinstance(r.get('battlegrounds'),dict)}
    for variant in variants:
        # Normal hsbg numeric ID and Blizzard DBF ID are separate namespaces.
        # A matching name is also required before treating the numeric join as evidence.
        row=by_id.get(variant['hsbg_id'])
        if not row or plain(row.get('name')).casefold()!=plain(variant['name']).casefold():
            variant['official_verification']=dict(status='not_found_or_identity_unverified')
            continue
        diffs={};compared=[]
        bg=row['battlegrounds']
        if variant['variant']=='normal':
            for field in ('attack','health','armor'):
                if variant.get(field) is not None and row.get(field) is not None: compared.append(field)
                if variant.get(field) is not None and row.get(field) is not None and variant[field]!=row[field]:
                    diffs[field]=dict(hsbg=variant[field],blizzard=row[field])
            if bg.get('tier') is not None and variant['tier']!=bg['tier']:
                diffs['tier']=dict(hsbg=variant['tier'],blizzard=bg['tier'])
            if bg.get('tier') is not None: compared.append('tier')
        variant['official_verification']=dict(status='identity_match',differences=diffs,
                                               compared_fields=compared,base_fields_agree=bool(compared) and not diffs,
                                               live_stats_verified=False,
                                               source='https://hearthstone.blizzard.com/en-us/battlegrounds/')
        # Crop art is an auxiliary visual asset, not a source of live stat values.
        if variant['variant']=='normal' and row.get('cropImage'):
            variant['art_url']=row['cropImage']


def compare_catalogs(old, new):
    a={r['key']:r for r in old};b={r['key']:r for r in new}
    fields=('name','text','attack','health','tier','cost','armor','image_url','external_id','dbf_id','duos_only','solos_only')
    return dict(added=sorted(b.keys()-a.keys()),removed=sorted(a.keys()-b.keys()),
                changed={k:{f:dict(before=a[k].get(f),after=b[k].get(f)) for f in fields if a[k].get(f)!=b[k].get(f)}
                         for k in sorted(a.keys()&b.keys()) if any(a[k].get(f)!=b[k].get(f) for f in fields)})


def latest_snapshot(store=DEFAULT_STORE):
    complete=[]
    for path in (Path(store)/'snapshots').glob('*/manifest.json'):
        try:
            manifest=json.loads(path.read_text(encoding='utf-8'))
            if manifest.get('complete') and (path.parent/'catalog.json').is_file(): complete.append(path.parent)
        except (OSError,ValueError): continue
    return sorted(complete)[-1] if complete else None
