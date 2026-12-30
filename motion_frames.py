"""Fill gaps between neural keyframes with high-quality optical flow at full display FPS."""
import time
import numpy as np
import cv2

class Smooth:
    def __init__(self,fps=75):
        self.fps=max(50,min(120,int(fps)))
        self.flow=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.flow.setFinestScale(1)
        self.grid=np.indices((358,358),dtype=np.float32)[::-1].transpose(1,2,0).copy()
        self.last=None

    def emit(self,send,active,epoch,start,index,frame):
        n=round(index*self.fps/25)
        prev=self.last
        self.last=(epoch,n,frame)
        max_gap=max(8,int(self.fps*.24))
        if prev and prev[0]==epoch and 1<n-prev[1]<=max_gap:
            _,j,first=prev
            def gray(im):
                return cv2.resize(cv2.cvtColor(im,cv2.COLOR_RGB2GRAY),(179,179),interpolation=cv2.INTER_AREA)
            a,b=gray(first),gray(frame)
            def motion(x,y):
                field=self.flow.calc(x,y,None)
                return cv2.resize(field,(358,358))*2
            forward=motion(a,b)
            backward=motion(b,a)
            span=n-j
            for k in range(j+1,n):
                if not active():return
                if start+k/self.fps<time.monotonic()-.02:continue
                t=(k-j)/span
                def shift(im,offset):
                    return cv2.remap(im,self.grid-offset,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
                left=shift(first,forward*t)
                right=shift(frame,backward*(1-t))
                send(epoch,k,cv2.addWeighted(left,1-t,right,t,0))
        if active():send(epoch,n,frame)
