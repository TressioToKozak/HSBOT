"""Read-only local image matching probe. No training or network."""
import cv2
import numpy as np
from hs_observer.capture import read_image

if __name__=='__main__':
    ref=read_image('bg_data/assets/c3/c36de41397170a5eb480e85fb606401d7d77a5c72e18c9d6872b60f286350a1d.webp')[80:330,85:440]
    sift=cv2.SIFT_create(nfeatures=1500,contrastThreshold=.012)
    kr,dr=sift.detectAndCompute(cv2.cvtColor(ref,cv2.COLOR_BGR2GRAY),None)
    for name in ['vision_data/live_shopping_t4_20261101.png','runs/live_samples_20261101_2039/0010.png','vision_data/live_frozen_shop_20261101.png']:
        raw=read_image(name)[930:1025,850:995]
        gray=cv2.resize(cv2.cvtColor(raw,cv2.COLOR_BGR2GRAY),None,fx=4,fy=4)
        kq,dq=sift.detectAndCompute(gray,None)
        matches=cv2.BFMatcher().knnMatch(dr,dq,k=2)
        good=[a for a,b in matches if a.distance<.75*b.distance]
        src=np.float32([kr[m.queryIdx].pt for m in good]);dst=np.float32([kq[m.trainIdx].pt for m in good])
        H,mask=cv2.findHomography(src,dst,cv2.RANSAC,5) if len(good)>=4 else (None,None)
        print(name,len(good),int(mask.sum()) if mask is not None else None)
