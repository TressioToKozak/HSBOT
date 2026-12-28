"""Offline development utility; no game input or learning."""
from pathlib import Path
import cv2
import numpy as np
from hs_observer.capture import read_image


def ring_score(image,x,y=589):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    gray=cv2.GaussianBlur(gray,(3,3),0)
    gx=cv2.Sobel(gray,cv2.CV_32F,1,0);gy=cv2.Sobel(gray,cv2.CV_32F,0,1)
    theta=np.linspace(0,2*np.pi,96,endpoint=False)
    best=0
    for rx in (52,57,62,67,74):
        for ry in (70,77,84,92,100):
            xx=np.round(x+rx*np.cos(theta)).astype(int);yy=np.round(y+ry*np.sin(theta)).astype(int)
            dx=gx[yy,xx];dy=gy[yy,xx]
            nx=np.cos(theta)/rx;ny=np.sin(theta)/ry
            agreement=np.abs(dx*nx+dy*ny)/(np.hypot(dx,dy)*np.hypot(nx,ny)+1e-6)
            good=(np.hypot(dx,dy)>70)&(agreement>.65)
            sides=[good[np.abs(np.cos(theta))>.75].mean(),good[np.abs(np.sin(theta))>.75].mean()]
            best=max(best,float(np.mean(good))*.5+min(sides)*.5)
    return best


def extra(image,x):
    hsv=cv2.cvtColor(image,cv2.COLOR_BGR2HSV)
    patch=hsv[535:620,x-8:x+8]
    wood=cv2.inRange(patch,(8,60,65),(28,230,255))>0
    marks=cv2.bitwise_or(cv2.inRange(hsv,(0,0,200),(179,60,255)),cv2.inRange(hsv,(40,120,120),(85,255,255)))
    return round(float(1-wood.mean()),2),[int((marks[625:665,a:b]>0).sum()) for a,b in ((x-63,x-20),(x+20,x+66))]


if __name__=='__main__':
    paths=['vision_data/hearthstone_screen.png','vision_data/live_shopping_20261101.png',
           'vision_data/live_shopping_t4_20261101.png','vision_data/live_frozen_shop_20261101.png']
    for path in paths:
        image=read_image(path)
        print(path,[(x,round(ring_score(image,x),2),extra(image,x)) for x in range(540,1381,70)])
        roi=image[925:1080,520:1200]
        mask=cv2.inRange(cv2.cvtColor(roi,cv2.COLOR_BGR2HSV),(12,70,75),(38,255,255))
        horizontal=cv2.morphologyEx(mask,cv2.MORPH_OPEN,np.ones((3,100),np.uint8));mask=cv2.subtract(mask,horizontal)
        mask=cv2.morphologyEx(mask,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
        cnts,_=cv2.findContours(mask,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        print('hand',[(cv2.boundingRect(c),round(cv2.contourArea(c))) for c in cnts if cv2.contourArea(c)>50])
        cv2.imwrite(str(Path('runs')/(Path(path).stem+'_hand_signal.png')),mask)
