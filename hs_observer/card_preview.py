"""Enlarged card previews are evidence, never proof of a hand slot or legality."""
import cv2
import numpy as np


def preview_boxes(image):
    if image.shape[:2] != (1080, 1920):
        image = cv2.resize(image, (1920, 1080))
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (125, 70, 55), (175, 255, 255))
    mask[:180] = 0
    mask[900:] = 0
    mask[:, :400] = 0
    mask[:, 1500:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = []
    for x, y, w, h, area in stats[1:]:
        if not (y > 181 and 50 <= w <= 115 and 55 <= h <= 135 and area > 1000 and .5 <= w/h <= 1.5):
            continue
        # A preview badge is much larger than a normal in-row tier marker.
        left, top = max(0, int(x-15)), max(0, int(y-15))
        right, bottom = min(1920, int(x+w*4.3)), min(1080, int(y+w*6.5))
        if (bottom-top)/(right-left) < 1.3:
            continue  # A clipped spell glow is not a full-size preview frame.
        boxes.append([left, top, right-left, bottom-top])
    return boxes


def inspect_previews(frame, verifier, *, boxes=None):
    image = frame if frame.shape[:2] == (1080, 1920) else cv2.resize(frame, (1920, 1080))
    previews = []
    for box in preview_boxes(image) if boxes is None else boxes:
        x, y, w, h = box
        row, evidence = verifier.recognize(image[y:y+h, x:x+w])
        if row is None or row['kind'] not in ('minion', 'spell', 'tavern_spell'):
            continue
        if not evidence or evidence[0]['coverage'] < .12:
            continue  # A small underlying shop card inside a broad crop is not a preview.
        previews.append(dict(bbox=box, family_id=row['external_id'] if row else None,
            name=row['name'] if row else None, status='uncertain',
            source='enlarged_card_artwork', evidence=evidence[:2],
            origin_zone=None, slot=None, exact_variant=None, executable=False,
            reason='Preview does not establish ownership, hand index, or action legality'))
    return previews


def floating_boxes(image):
    """Propose search rectangles using badge geometry only."""
    mask=cv2.inRange(cv2.cvtColor(image,cv2.COLOR_BGR2HSV),(125,70,55),(175,255,255))
    mask[:360]=0;mask[925:]=0;mask[:,:420]=0;mask[:,1500:]=0
    mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(mask)
    boxes=[]
    for x,y,w,h,area in stats[1:]:
        if not (360<y<900 and 20<=w<=60 and 25<=h<=60 and area>200):continue
        cx=x+w/2;left=max(0,round(cx-75));top=max(0,int(y-8))
        boxes.append([left,top,150,min(210,1080-top)])
    return boxes


def inspect_floating_cards(frame, verifier, *, boxes=None, shop_boxes=None):
    """Small tier-badged cards outside the shop; origin/hand index stay unknown."""
    image=frame if frame.shape[:2]==(1080,1920) else cv2.resize(frame,(1920,1080))
    from .dynamic_slots import shop_positions
    results=[]
    for left,top,width,height in floating_boxes(image) if boxes is None else boxes:
        crop=image[top:top+height,left:left+width]
        row,evidence=verifier.recognize(crop)
        if row is None or row['kind'] not in ('minion','spell','tavern_spell'):continue
        if not evidence or evidence[0]['coverage']<.12:continue
        ax,ay,aw,ah=evidence[0]['matched_art_bbox']
        art=[left+ax,top+ay,aw,ah]
        if shop_boxes is None:
            shop_boxes=shop_positions(image)['boxes']
        if any(rx<=art[0] and ry<=art[1] and art[0]+aw<=rx+rw and art[1]+ah<=ry+rh
               for rx,ry,rw,rh in shop_boxes):
            continue  # In-row shop artwork is not evidence of an outside-slot card.
        if 520<=art[0] and art[0]+aw<=1200 and 925<=art[1] and art[1]+ah<=1080:
            continue  # Search crop may reach resting hand art below its badge.
        if 520<=top+ay and top+ay+ah<=650:
            continue  # Artwork wholly inside the resting board row proves no motion.
        results.append(dict(bbox=[left+ax,top+ay,aw,ah],search_bbox=[left,top,150,crop.shape[0]],name=row['name'],family_id=row['external_id'],
            status='uncertain',source='floating_card_artwork',origin_zone=None,slot=None,
            exact_variant=None,executable=False,evidence=evidence[:2],
            reason='Moving/hovered card outside resting slots; ownership and hand index unknown'))
    # Overlapping searches of one artwork are hypotheses, not additional objects.
    from .dynamic_slots import overlap
    unique=[]
    for candidate in sorted(results,key=lambda r:r['evidence'][0]['inliers'],reverse=True):
        if any(c['family_id']==candidate['family_id'] and overlap(c['bbox'],candidate['bbox'])>.25 for c in unique):continue
        unique.append(candidate)
    return unique
