"""Printed shop stars with symmetry checks; hidden stars stay unknown."""
import numpy as np
from .live_vision import tier_reading


def read_shop_tier(image,rect):
    reading=tier_reading(image,dict(reference_size=[1920,1080],regions=dict(tavern=rect)))
    if reading['value'] is None:return reading
    stars=reading['evidence']
    centers=np.array([[x+w/2,y+h/2] for x,y,w,h,_ in stars])
    centered=bool(abs(centers[:,0].mean()-26.5)<=5 and abs(centers[:,1].mean()-28)<=5)
    symmetric=all(any(abs(x+xx-53)<=5 and abs(y-yy)<=5 for xx,yy in centers) for x,y in centers)
    layout=True
    if len(stars)==2:layout=abs(centers[0,1]-centers[1,1])<=5 and abs(centers[0,0]-centers[1,0])>=8
    if len(stars)==4:layout=float(np.ptp(centers[:,1]))<=20
    if not centered or not symmetric or not layout:
        return dict(value=None,status='unknown',evidence=stars,reason='Asymetryczne lub przesuniete gwiazdki: mozliwa czesciowa widocznosc')
    return dict(reading,reason='Biezace symetryczne gwiazdki obiektu; wymaga potwierdzenia w kolejnej klatce')
