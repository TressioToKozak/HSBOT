"""Download public Battlegrounds data into immutable, auditable snapshots."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime,timezone
import hashlib
import html
import json
from pathlib import Path
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import cv2
import numpy as np

from .core import (ROOT,DEFAULT_STORE,PRIMARY,canonical,digest,normalize,map_simulator,
                   verify_official,compare_catalogs,latest_snapshot)


class Client:
    def __init__(self):
        self.lock=threading.Lock()
        self.last_api=0

    def get(self,url):
        for attempt in range(3):
            if '/api/v1/' in url:
                with self.lock:
                    time.sleep(max(0,.55-(time.monotonic()-self.last_api)))
                    self.last_api=time.monotonic()
            try:
                request=urllib.request.Request(url,headers={'User-Agent':'AutoTavern-Battlegrounds-Observer/0.2','Accept':'*/*'})
                with urllib.request.urlopen(request,timeout=25) as response:
                    return response.read(),dict(response.headers),response.geturl()
            except urllib.error.HTTPError as exc:
                if exc.code not in (429,500,502,503,504) or attempt==2: raise
                delay=max(1,float(exc.headers.get('Retry-After',2**attempt)))
                deadline=time.monotonic()+delay
                while time.monotonic()<deadline: time.sleep(max(0,min(30,deadline-time.monotonic())))
            except (OSError,TimeoutError):
                if attempt==2: raise
                time.sleep(2**attempt)

    def json(self,url):
        raw,headers,final=self.get(url)
        return json.loads(raw),headers


def primary_records(client):
    records=[];pages=[];offset=0;total=None
    while True:
        url=PRIMARY+'/api/v1/cards?'+urllib.parse.urlencode(dict(pool='current',limit=200,offset=offset))
        payload,headers=client.json(url)
        rows=payload['data'];pagination=payload['pagination']
        expected=int(pagination['total'])
        if total is not None and total!=expected: raise ValueError('Primary pool changed during pagination; retry update')
        total=expected
        pages.append(dict(url=url,headers=headers,payload=payload))
        records.extend(rows)
        if len(records)>=total: break
        next_offset=pagination.get('nextOffset',offset+len(rows))
        if not rows or next_offset is None or next_offset<=offset: raise ValueError('Incomplete primary pagination')
        offset=next_offset
    if len(records)!=total or len({r['id'] for r in records})!=total: raise ValueError('Incomplete/duplicated primary data')
    return records,pages


def official_records(client):
    records=[];pages=[];page=1
    while True:
        url='https://hearthstone.blizzard.com/en-us/api/cards?'+urllib.parse.urlencode(
            dict(gameMode='battlegrounds',pageSize=450,locale='en_US',page=page))
        payload,headers=client.json(url)
        rows=payload['cards']
        if any(not isinstance(row.get('battlegrounds'),dict) for row in rows):
            raise ValueError('Official response contains non-Battlegrounds cards')
        records.extend(rows);pages.append(dict(url=url,headers=headers,payload=payload))
        if page>=payload['pageCount']: break
        page+=1
    if len({r['id'] for r in records})!=payload['cardCount']: raise ValueError('Incomplete official pagination')
    return records,pages


def parse_tavern_articles(text):
    records=[]
    for article in re.findall(r'<article\b[^>]*class="card\b[^"]*"[^>]*>(.*?)</article>',text,re.S):
        name=re.search(r'<a[^>]*class="card-title"[^>]*>(.*?)</a>',article,re.S)
        external=re.search(r'art\.hearthstonejson\.com/v\d+/[^/]+/([^/.]+)\.(?:jpg|png|webp)',article)
        stats=re.search(r'class="badge badge--stats"[^>]*>\s*(\d+)\s*/\s*(\d+)',article)
        tier=re.search(r'class="badge badge--tier[^>]*>Tier (\d+)',article)
        if name:
            records.append(dict(name=html.unescape(re.sub('<[^>]+>','',name.group(1))).strip(),
                                external_id=external.group(1) if external else None,
                                attack=int(stats.group(1)) if stats else None,
                                health=int(stats.group(2)) if stats else None,
                                tier=int(tier.group(1)) if tier else None))
    return records


def tavern_verification(client, variants):
    result={}
    for category,kind in [('minions','minion'),('heroes','hero'),('spells','spell')]:
        url='https://taverntier.com/'+category
        raw,headers,_=client.get(url)
        text=raw.decode('utf-8')
        # Parse all canonical detail links, not just JSON-LD (which is limited to 100).
        slugs=set(re.findall(r'href="/'+category+r'/([^"/?#]+)"',text))
        listing=[]
        for script in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',text,re.S):
            try:
                data=json.loads(html.unescape(script))
                if data.get('@type')=='ItemList': listing.append(data)
            except (ValueError,AttributeError): pass
        # Name comparison is a coverage check, not an ID/stat identity proof.
        names={r['name'].strip().casefold() for data in listing for r in data.get('itemListElement',[]) if r.get('name')}
        primary={r['name'].casefold() for r in variants if r['kind']==kind and r['variant']=='normal'}
        articles=parse_tavern_articles(text)
        by_external={r['external_id']:r for r in variants if r['variant']=='normal' and r['external_id']}
        comparisons=[]
        for item in articles:
            match=by_external.get(item['external_id']) if item['external_id'] else None
            differences={f:dict(hsbg=match[f],taverntier=item[f]) for f in ('attack','health','tier')
                         if match and item[f] is not None and match.get(f) is not None and item[f]!=match[f]}
            comparisons.append(dict(**item,status='external_id_match' if match else 'not_in_primary_or_no_id',
                                    differences=differences))
        result[category]=dict(url=url,detail_links=len(slugs),jsonld_count=max((r.get('numberOfItems',0) for r in listing),default=0),
                              jsonld_names_available=len(names),names_in_primary=len(names&primary),
                              names_not_in_primary=sorted(names-primary),
                              parsed_articles=len(articles),comparisons=comparisons,
                              external_id_matches=sum(r['status']=='external_id_match' for r in comparisons),
                              stat_conflicts=sum(bool(r['differences']) for r in comparisons),
                              limitation='JSON-LD name list may be truncated. Article IDs derived from BG listing image URLs; pool discrepancies retained.',
                              sha256=hashlib.sha256(raw).hexdigest(),headers=headers)
    return result


def save_json(path,value):
    with Path(path).open('x',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)


def download_asset(client,store,key,role,url):
    if url.startswith('/'): url=urllib.parse.urljoin(PRIMARY,url)
    parsed=urllib.parse.urlparse(url)
    if parsed.scheme!='https' or parsed.hostname not in {
        'hsbg.cards','d15f34w2p8l1cc.cloudfront.net','d2q63o9r0h0ohi.cloudfront.net'}:
        return dict(key=key,role=role,url=url,status='untrusted_image_host')
    # URL cache is append-only; changed URLs are fetched to new content hashes.
    cache_dir=Path(store)/'url_cache'/hashlib.sha256(url.encode()).hexdigest()
    cached_files=sorted(cache_dir.glob('*.json'))
    if cached_files:
        record=json.loads(cached_files[-1].read_text(encoding='utf-8'))
        path=Path(store)/record['path']
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(record['fetched_at'])).total_seconds()
        if age<3600 and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==record['sha256']:
            return dict(record,key=key,role=role,cached=True)
    try:
        raw,headers,final=client.get(url)
        decoded=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if decoded is None or min(decoded.shape[:2])<32: raise ValueError('Invalid image payload')
        if headers.get('X-Image-Fallback'):
            return dict(key=key,role=role,url=url,status='source_fallback_rejected')
        sha=hashlib.sha256(raw).hexdigest()
        # Keep bytes unchanged; extension is informational. OpenCV decodes by signature.
        suffix='.webp' if raw[:4]==b'RIFF' else '.png' if raw[:8]==b'\x89PNG\r\n\x1a\n' else '.img'
        path=Path(store)/'assets'/sha[:2]/(sha+suffix)
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with path.open('xb') as f: f.write(raw)
        except FileExistsError:
            if hashlib.sha256(path.read_bytes()).hexdigest()!=sha: raise ValueError('Asset hash conflict')
        record=dict(url=url,final_url=final,path=path.relative_to(store).as_posix(),sha256=sha,
                    width=decoded.shape[1],height=decoded.shape[0],status='ok',
                    fetched_at=datetime.now(timezone.utc).isoformat())
        cache_dir.mkdir(parents=True,exist_ok=True)
        save_json(cache_dir/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+uuid.uuid4().hex[:8]+'.json'),record)
        return dict(record,key=key,role=role,cached=False)
    except Exception as exc:
        return dict(key=key,role=role,url=url,status='failed',error=str(exc))


def synchronize(store=DEFAULT_STORE,images=True,workers=4):
    store=Path(store)
    client=Client()
    previous=latest_snapshot(store)
    old=json.loads((previous/'catalog.json').read_text(encoding='utf-8'))['cards'] if previous else []
    rows,pages=primary_records(client)
    print(f'Primary BG records: {len(rows)}',flush=True)
    variants=normalize(rows)
    engine=json.loads((ROOT/'crates/taverngym/data/cards.json').read_text(encoding='utf-8'))
    try:
        import taverngym
        lookup=taverngym.card_info
    except ImportError: lookup=None
    map_simulator(variants,engine,lookup)
    verification={};official_pages=[]
    try:
        official,official_pages=official_records(client)
        verify_official(variants,official)
        verification['blizzard']=dict(status='ok',count=len(official),url='https://hearthstone.blizzard.com/en-us/battlegrounds/')
    except Exception as exc: verification['blizzard']=dict(status='failed',error=str(exc))
    try: verification['taverntier']=tavern_verification(client,variants)
    except Exception as exc: verification['taverntier']=dict(status='failed',error=str(exc))
    fingerprint=digest(rows)
    snapshot=store/'snapshots'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'_'+fingerprint[:12])
    snapshot.mkdir(parents=True,exist_ok=False)
    save_json(snapshot/'primary_raw.json',pages)
    save_json(snapshot/'official_raw.json',official_pages)
    save_json(snapshot/'verification.json',verification)
    save_json(snapshot/'changes.json',compare_catalogs(old,variants))
    jobs=[]
    for card in variants:
        if card.get('image_url'): jobs.append((card['key'],'render',card['image_url']))
        if card.get('art_url'): jobs.append((card['key'],'art',card['art_url']))
    assets=[]
    if images:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures=[executor.submit(download_asset,client,store,*job) for job in jobs]
            for future in as_completed(futures):
                assets.append(future.result())
                if len(assets)%100==0: print(f'Images: {len(assets)}/{len(jobs)}',flush=True)
    # Detect golden URLs accidentally serving a normal image, without pretending a variant match.
    normal={a['key'].replace(':normal',':golden'):a.get('sha256') for a in assets if a['key'].endswith(':normal') and a['role']=='render' and a['status']=='ok'}
    for asset in assets:
        if asset['key'].endswith(':golden') and asset['role']=='render' and asset.get('sha256') and normal.get(asset['key'])==asset['sha256']:
            asset['status']='identical_to_normal_unverified'
    from collections import Counter
    summary=dict(primary_records=len(rows),variants=len(variants),
                 normal_types=dict(Counter(r['kind'] for r in variants if r['variant']=='normal')),
                 mapping=dict(Counter(r['simulator']['status'] for r in variants)),
                 runtime_indices_verified=sum(bool(r['simulator'].get('runtime_index_verified')) for r in variants),
                 assets=dict(Counter(a['status'] for a in assets)),assets_requested=len(jobs))
    summary['unique_asset_files']=len({a['sha256'] for a in assets if a.get('sha256')})
    summary['assets_from_cache']=sum(bool(a.get('cached')) for a in assets)
    save_json(snapshot/'assets.json',assets)
    save_json(snapshot/'catalog.json',dict(schema_version=1,scope='battlegrounds_only',cards=variants))
    # Manifest is the commit marker. Incomplete interrupted snapshots never become latest.
    save_json(snapshot/'manifest.json',dict(complete=True,fetched_at=datetime.now(timezone.utc).isoformat(),
              fingerprint=fingerprint,upstream_patch=None,upstream_patch_status='not_exposed_by_list_endpoint',
              simulator_meta=engine['meta'],simulator_source_sha256=hashlib.sha256((ROOT/'crates/taverngym/data/cards.json').read_bytes()).hexdigest(),
              summary=summary,verification=verification,images_requested=images))
    print(json.dumps(dict(snapshot=str(snapshot),**summary),ensure_ascii=False),flush=True)
    return snapshot
