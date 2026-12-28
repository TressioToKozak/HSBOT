"""Conservative OCR: ambiguous readings stay unknown, with raw evidence retained."""
import re
import os
import shutil
from collections import Counter
from pathlib import Path

import cv2
import pytesseract
from .pixel_cache import PixelCache


def unknown(reason):
    return dict(value=None, status="unknown", reason=reason, evidence=[])


class NumberReader:
    def __init__(self, tesseract=None):
        # Respect an explicit path, then PATH, then the original Windows install.
        requested = tesseract or os.environ.get("TESSERACT_CMD")
        if requested:
            resolved = shutil.which(str(requested))
            if resolved is None and Path(requested).is_file():
                resolved = str(Path(requested))
        else:
            resolved = shutil.which("tesseract")
            legacy = Path(r"D:\Tesseract\tesseract.exe")
            if resolved is None and legacy.is_file():
                resolved = str(legacy)
        if resolved is None:
            raise FileNotFoundError(requested or "tesseract executable (install it or set TESSERACT_CMD)")
        pytesseract.pytesseract.tesseract_cmd = resolved
        self.ocr_cache = PixelCache()

    def _ocr_data(self, image, config):
        options = (pytesseract.pytesseract.tesseract_cmd, config)
        return self.ocr_cache.read(image, options, lambda: pytesseract.image_to_data(
            image, config=config, output_type=pytesseract.Output.DICT, timeout=3))

    def read(self, image, maximum=100, fraction=False, reject_abbreviations=False):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)[1]
        readings = []
        pattern = r"\d{1,3}/\d{1,3}" if fraction else r"\d{1,3}"
        for variant in (gray, binary):
            for psm in (7, 8):
                whitelist='0123456789/kKmM.,' if reject_abbreviations else '0123456789/'
                data = self._ocr_data(variant, (
                    f"--psm {psm} -c tessedit_char_whitelist={whitelist}"
                ))
                tokens = [(t.strip(), float(c)) for t, c in zip(data['text'], data['conf']) if t.strip()]
                text = ''.join(t for t, _ in tokens)
                confidence = min((c for _, c in tokens), default=-1)
                valid = bool(re.fullmatch(pattern, text))
                values = [int(v) for v in text.split('/')] if valid else []
                valid = valid and all(0 <= v <= maximum for v in values)
                readings.append(dict(text=text, confidence=confidence, valid=valid, psm=psm))
        votes = Counter(r['text'] for r in readings if r['valid'] and r['confidence'] >= 35)
        if not votes or votes.most_common(1)[0][1] < 2 or len(votes) != 1:
            result = unknown("Brak zgodnych odczytow OCR")
        else:
            text = votes.most_common(1)[0][0]
            result = dict(value=[int(x) for x in text.split('/')] if fraction else int(text),
                          status="observed", reason="Zgodne warianty OCR; wymaga walidacji na nowych klatkach")
        result['evidence'] = readings
        return result

    def read_control(self,image,maximum=100):
        """Read a control cost after isolating central digit components.

        Ornamental coin edges must not become extra digits. OCR thresholds and
        disagreement checks remain those of read_white.
        """
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
        mask=cv2.inRange(hsv,(0,0,190),(179,105,255))
        mask=cv2.bitwise_or(mask,cv2.inRange(hsv,(35,100,150),(85,255,255)))
        height,width=mask.shape
        parts=[s for s in cv2.connectedComponentsWithStats(mask)[2][1:]
               if s[0]>0 and s[1]>0 and s[0]+s[2]<width and s[1]+s[3]<height
               and 2<=s[2]<=s[3] and s[3]>=8 and s[4]>=8
               and .15*width<s[0]+s[2]/2<.85*width]
        if not parts:return self.read_white(image,maximum=maximum)
        tallest=max(s[3] for s in parts);parts=[s for s in parts if s[3]>=.65*tallest]
        x=min(s[0] for s in parts);y=min(s[1] for s in parts)
        right=max(s[0]+s[2] for s in parts);bottom=max(s[1]+s[3] for s in parts)
        glyphs=cv2.cvtColor(mask[y:bottom,x:right],cv2.COLOR_GRAY2BGR)
        result=self.read_white(glyphs,maximum=maximum)
        result['evidence'].append(dict(method='control_digit_components',bbox=list(map(int,(x,y,right-x,bottom-y)))))
        if result.get('value') is None:
            votes={e['text'] for e in result['evidence'] if e.get('valid') and e.get('confidence',-1)>=35}
            if len(votes)<=1:
                wide=self.read_white(image,maximum=maximum)
                if wide.get('value') is not None and (not votes or str(wide['value']) in votes):
                    wide['evidence']+=result['evidence']+[dict(method='full_control_fallback_no_conflicting_votes')]
                    return wide
        return result

    def read_white(self,image,maximum=100,fraction=False):
        """HUD white glyphs only; decorated backgrounds are not digit evidence."""
        hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
        mask=cv2.inRange(hsv,(0,0,190),(179,105,255))
        n,labels,stats,_=cv2.connectedComponentsWithStats(mask)
        clean=mask.copy();clean[:]=0
        for i in range(1,n):
            x,y,w,h,area=stats[i]
            if h>=6 and area>=8: clean[labels==i]=255
        mask=clean
        glyphs=cv2.resize(mask,None,fx=5,fy=5,interpolation=cv2.INTER_LINEAR)
        glyphs=cv2.copyMakeBorder(255-glyphs,20,20,20,20,cv2.BORDER_CONSTANT,value=255)
        pattern=r'\d{1,3}/\d{1,3}' if fraction else r'\d{1,3}'
        evidence=[]
        for psm in (6,7,8):
            data=self._ocr_data(glyphs,f'--psm {psm} -c tessedit_char_whitelist=0123456789/')
            pairs=[(t.strip(),float(c)) for t,c in zip(data['text'],data['conf']) if t.strip()]
            text=''.join(t for t,_ in pairs);confidence=min((c for _,c in pairs),default=-1)
            valid=bool(re.fullmatch(pattern,text))
            valid=valid and all(0<=int(v)<=maximum for v in text.split('/'))
            evidence.append(dict(text=text,confidence=confidence,valid=valid,psm=psm,method='white_glyphs'))
        votes=[e['text'] for e in evidence if e['valid'] and e['confidence']>=35]
        result=unknown('Biale cyfry: brak dwoch zgodnych odczytow')
        if len(votes)>=2 and len(set(votes))==1:
            result=dict(value=[int(v) for v in votes[0].split('/')] if fraction else int(votes[0]),status='observed',reason='Dwa zgodne odczyty bialych cyfr HUD')
        result['evidence']=evidence
        return result
