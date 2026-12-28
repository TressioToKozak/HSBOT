"""Semantic BG scene evidence, independent of screenshot identity or hero skin."""
import re
from concurrent.futures import ThreadPoolExecutor
import cv2
import numpy as np
import pytesseract
from .dynamic_slots import shop_positions
from .live_vision import tier_reading
from .pixel_cache import PixelCache


class SceneReader:
    def __init__(self):
        self.ocr_cache = PixelCache(48)

    def read(self,frame,reference=None):
        result=dict(value=None,status='unknown',reason='Brak zgodnych dowodow sceny',evidence={})
        if abs(frame.shape[1]/frame.shape[0]-16/9)>.03:return result
        image=cv2.resize(frame,(1920,1080))
        def text(rect):
            x,y,w,h,*mode=rect;crop=image[y:y+h,x:x+w]
            if mode and mode[0]=='white':crop=255-cv2.inRange(cv2.cvtColor(crop,cv2.COLOR_BGR2HSV),(0,0,190),(179,115,255))
            query=cv2.resize(crop,None,fx=3,fy=3)
            options=(pytesseract.pytesseract.tesseract_cmd, 'pol', '--psm 7')
            try:
                return self.ocr_cache.read(query, options, lambda: pytesseract.image_to_string(
                    query,lang='pol',config='--psm 7',timeout=4).casefold().strip())
            except RuntimeError:return ''
        with ThreadPoolExecutor(max_workers=3) as pool:
            hero,modal,right=list(pool.map(text,[(785,110,360,55),(780,130,440,60,'white'),(1495,477,120,48)]))
        header=hero+' '+modal
        evidence=dict(header=header,right=right)
        result['evidence']=evidence
        # A result needs two independently positioned semantic labels, not victory art.
        panel=image[705:760,825:1130]
        purple=float((cv2.inRange(cv2.cvtColor(panel,cv2.COLOR_BGR2HSV),(125,70,40),(170,255,255))>0).mean())
        if purple>.20:
            with ThreadPoolExecutor(max_workers=2) as pool:
                placement,label=list(pool.map(text,[(790,620,350,85),(850,713,230,40)]))
            match=re.search(r'(?<!\d)([1-8])\s*[.,:]?\s*miejsce',placement)
            evidence.update(placement_text=placement,result_label=label)
            if match and 'klasyfik' in label:
                return dict(result,value='game_over',status='observed',placement=int(match[1]),reason='Miejsce 1..8 oraz etykieta klasyfikacji na panelu wyniku')
        if 'wybierz' in header:
            if 'bohater' in header:
                plates=[cv2.cvtColor(image[572:666,x+10:x+260],cv2.COLOR_BGR2GRAY) for x in (322,666,1010,1354)]
                visible=all(float(p.mean())>40 and float(p.std())>20 for p in plates)
                evidence['four_visible_option_plates']=visible
                if visible:return dict(result,value='hero_selection',status='observed',reason='Naglowek bohatera i cztery widoczne tabliczki')
            # Any other explicit choice must block ordinary shopping, even if its timer is visible.
            return dict(result,value='selection',status='observed',reason='Jawny naglowek wyboru; nie jest to zwykly sklep')
        if 'walcz' in right or 'combat' in right:
            return dict(result,value='combat',status='observed',reason='Napis walki w skalibrowanym obszarze fazy')
        mask=cv2.inRange(cv2.cvtColor(image[250:750,350:1530],cv2.COLOR_BGR2HSV),(35,100,140),(85,255,255))
        mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((9,9),np.uint8))
        large=[s for s in cv2.connectedComponentsWithStats(mask)[2][1:] if 140<s[2]<450 and s[3]>260 and s[4]>500]
        evidence['large_option_frames']=len(large)
        if len(large)>=2:
            from .choice_slots import choice_slots
            options=choice_slots(image)
            # Animated coins obscure the first word; never use fuzzy OCR alone.
            choice_title=text((730,130,470,65)) if len(options)==3 else ''
            evidence.update(choice_title=choice_title,three_choice_geometry=len(options)==3)
            if len(options)==3 and re.search(r'\bjedno\b',choice_title):
                return dict(result,value='selection',status='observed',reason='Slowo jedno w naglowku i trzy niezalezne ramki wyboru')
            return dict(result,reason='Duze karty wyboru zaslaniaja sklep; naglowek nieodczytany')
        tier=tier_reading(image,dict(reference_size=[1920,1080],regions=dict(tavern=[856,198,53,53])))
        # The purple refresh/freeze faces exist independently of affordability.
        purple_controls=[]
        for x,y,w,h in ((1070,155,105,110),(1198,145,81,100)):
            patch=cv2.cvtColor(image[y:y+h,x:x+w],cv2.COLOR_BGR2HSV)
            purple_controls.append(float((cv2.inRange(patch,(125,65,45),(170,255,255))>0).mean()))
        badges=shop_positions(image)['boxes']
        evidence.update(tavern_stars=tier['value'],purple_controls=purple_controls,shop_badges=len(badges))
        timer='sek' in right
        if tier['value'] is not None and min(purple_controls)>.10 and (timer or badges):
            return dict(result,value='shopping',status='observed',reason='Odznaka karczmy, widoczne przyciski sklepu oraz licznik lub odznaki oferty')
        if reference is not None:
            return dict(result,value=reference,status='observed',reason='Istniejacy wzorzec sceny bez sprzecznego naglowka')
        return result
