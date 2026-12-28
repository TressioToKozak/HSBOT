import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import cv2

from hsbg_catalog.core import normalize,map_simulator,verify_official,compare_catalogs,latest_snapshot
from hsbg_catalog.sync import primary_records,save_json,download_asset,parse_tavern_articles


def row(**kwargs):
    return dict(id=10,name='BG test',cardType='minion',externalId='BG_TEST',dbfId=10,
                attack=1,health=4,attackGold=2,healthGold=8,tier=1,pool=True,
                image='/normal.webp',imageGold='/gold.webp',dbfIdGold=11,**kwargs)


class CatalogTests(unittest.TestCase):
    def test_variants_and_current_not_purchasable(self):
        cards=normalize([row()])
        self.assertEqual(len(cards),2)
        self.assertEqual(cards[1]['dbf_id'],11)
        self.assertEqual(cards[1]['attack'],2)
        self.assertIsNone(cards[0]['purchasable'])
        self.assertEqual(cards[0]['hsbg_id'],10)

    def test_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError): normalize([row(),row()])

    def test_mapping_and_runtime_index(self):
        cards=normalize([row()])
        engine={'cards':[dict(id='BG_TEST',dbf=10,atk=5,hp=4,tier=1,text=''),dict(id='BG_TEST_G',dbf=11,atk=2,hp=8,tier=1,text='')]}
        map_simulator(cards,engine,lambda index: ('BG_TEST' if index==1 else 'BG_TEST_G',))
        self.assertEqual(cards[0]['simulator']['status'],'mapped_with_differences')
        self.assertEqual(cards[1]['simulator']['embedding_index'],2)
        map_simulator(cards,engine,lambda index: ('WRONG_BUILD',))
        self.assertIsNone(cards[0]['simulator']['embedding_index'])

    def test_unknown_and_conflicting_ids_never_mapped(self):
        cards=normalize([row()])
        map_simulator(cards,{'cards':[]})
        self.assertEqual(cards[0]['simulator']['status'],'not_in_simulator')
        map_simulator(cards,{'cards':[dict(id='BG_TEST',dbf=22)]})
        self.assertEqual(cards[0]['simulator']['status'],'id_conflict')

    def test_blizzard_requires_bg_metadata_and_name(self):
        cards=normalize([row()])
        verify_official(cards,[dict(id=10,name='BG test',attack=1)])
        self.assertNotEqual(cards[0]['official_verification']['status'],'identity_match')
        verify_official(cards,[dict(id=10,name='BG test',attack=2,battlegrounds={'tier':1})])
        self.assertIn('attack',cards[0]['official_verification']['differences'])
        self.assertNotIn('attack',cards[1]['official_verification']['differences'])

    def test_patch_diff(self):
        old=normalize([row()]);new=normalize([row()]);new[0]['attack']=7
        diff=compare_catalogs(old,new)
        self.assertIn('attack',diff['changed'][old[0]['key']])
        self.assertEqual(len(compare_catalogs(old,[])['removed']),2)

    def test_tavern_article_id_and_stats(self):
        text='''<article class="card"><img src="https://art.hearthstonejson.com/v1/256x/BG20_100.jpg">
        <a class="card-title" href="/minions/razorfen">Razorfen Geomancer</a>
        <span class="badge badge--tier tier-1">Tier 1</span><span class="badge badge--stats">2 / 1</span></article>'''
        cards=parse_tavern_articles(text)
        self.assertEqual(cards[0]['external_id'],'BG20_100')
        self.assertEqual((cards[0]['attack'],cards[0]['health'],cards[0]['tier']),(2,1,1))

    def test_pagination_validated(self):
        class Fake:
            def json(self,url):
                return {'data':[row()],'pagination':{'total':2,'nextOffset':None}},{}
        with self.assertRaises(ValueError): primary_records(Fake())

    def test_immutable_snapshot_and_incomplete_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'snapshots'/'20260101';path.mkdir(parents=True)
            save_json(path/'catalog.json',{'cards':[]})
            self.assertIsNone(latest_snapshot(tmp))
            save_json(path/'manifest.json',{'complete':True})
            self.assertEqual(latest_snapshot(tmp),path)
            with self.assertRaises(FileExistsError): save_json(path/'catalog.json',{})

    def test_index_reuse_for_identical_new_snapshot(self):
        from hsbg_catalog.vision import latest_index,source_signature
        with tempfile.TemporaryDirectory() as tmp:
            snapshots=[]
            for date in ('20260101','20260102'):
                path=Path(tmp)/'snapshots'/date;path.mkdir(parents=True)
                save_json(path/'catalog.json',{'cards':[]})
                save_json(path/'assets.json',[])
                save_json(path/'manifest.json',{'complete':True})
                snapshots.append(path)
            older=Path(tmp)/'vision_indexes'/'z';older.mkdir(parents=True)
            newer=Path(tmp)/'vision_indexes'/'a';newer.mkdir(parents=True)
            for path,created in [(older,'2026-01-01'),(newer,'2026-01-02')]:
                save_json(path/'manifest.json',dict(complete=True,snapshot=str(snapshots[0]),
                    source_signature=source_signature(snapshots[0]),created_at=created))
            self.assertEqual(latest_index(tmp),newer)

    def test_assets_validated_cached_and_preserved(self):
        image=np.full((40,40,3),127,np.uint8)
        raw=cv2.imencode('.png',image)[1].tobytes()
        class Fake:
            calls=0
            def get(self,url):
                self.calls+=1
                return raw,{},url
        with tempfile.TemporaryDirectory() as tmp:
            client=Fake()
            a=download_asset(client,tmp,'test','render','https://hsbg.cards/test.png')
            b=download_asset(client,tmp,'test','render','https://hsbg.cards/test.png')
            self.assertEqual(client.calls,1)
            self.assertEqual(a['sha256'],b['sha256'])
            self.assertTrue(b['cached'])
            self.assertEqual((Path(tmp)/a['path']).read_bytes(),raw)
            self.assertEqual(download_asset(client,tmp,'test','render','https://example.org/standard.png')['status'],'untrusted_image_host')


if __name__=='__main__': unittest.main()
