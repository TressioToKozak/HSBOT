"""Three-card BG discovery layout. Position/availability only, no inferred IDs."""
import cv2
import numpy as np


def choice_slots(image):
    if abs(image.shape[1]/image.shape[0]-16/9)>.03:return []
    image=cv2.resize(image,(1920,1080))
    mask=cv2.inRange(cv2.cvtColor(image[340:720],cv2.COLOR_BGR2HSV),(35,100,140),(85,255,255))>0
    support=mask.mean(axis=0);rows=[]
    for slot,x in enumerate((395,785,1175)):
        left=x+int(np.argmax(support[x:x+95]));right=x+285+int(np.argmax(support[x+285:x+380]))
        if min(support[left],support[right])<.45 or not 230<=right-left<=330:return []
        rows.append(dict(slot=slot,bbox=[left,300,right-left,430],left_support=float(support[left]),right_support=float(support[right])))
    return rows
