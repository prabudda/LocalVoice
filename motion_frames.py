"""Fill short gaps between neural frames using motion-compensated interpolation."""
import time
import numpy as np
import cv2

class Smooth:
    def __init__(self):
        self.flow=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST)
        self.flow.setFinestScale(1)
        self.grid=np.indices((358,358),dtype=np.float32)[::-1].transpose(1,2,0).copy()
        self.last=None

    def emit(self,send,active,epoch,start,index,frame):
        n=index*2
        prev=self.last
        self.last=(epoch,n,frame)
        if prev and prev[0]==epoch and 1<n-prev[1]<=6:
            _,j,first=prev
            def gray(im):
                return cv2.resize(cv2.cvtColor(im,cv2.COLOR_RGB2GRAY),(179,179),interpolation=cv2.INTER_AREA)
            a,b=gray(first),gray(frame)
            def motion(x,y):
                field=self.flow.calc(x,y,None)
                return cv2.resize(field,(358,358))*2
            forward=motion(a,b)
            backward=motion(b,a)
            for k in range(j+1,n):
                if not active():return
                if start+k/50<time.monotonic()-.014:continue
                t=(k-j)/(n-j)
                def shift(im,offset):
                    return cv2.remap(im,self.grid-offset,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
                left=shift(first,forward*t)
                right=shift(frame,backward*(1-t))
                send(epoch,k,cv2.addWeighted(left,1-t,right,t,0))
        if active():send(epoch,n,frame)

