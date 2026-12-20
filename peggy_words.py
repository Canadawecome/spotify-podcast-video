"""Word-timed, single-line captions. Rasterize once per word, never per frame."""
from bisect import bisect_right
from functools import lru_cache
import unicodedata
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import cv2 as cv

@lru_cache(maxsize=50)
def _font(filename,size):
    return ImageFont.truetype(filename,size)

class SpokenTitles:
    def __init__(self,width,height,cues,font,lane):
        self.w,self.h=width,height
        self.font=str(font)
        self.cues=cues
        self.starts=[c['start'] for c in cues]
        self.y=round(height*lane)
        self.current=None
        self.tiles={}

    def layout(self,idx):
        cue=self.cues[idx]
        words=cue['words']
        self.tokens=[unicodedata.normalize('NFC',w['text']).upper() for w in words]
        self.times=[w['start'] for w in words]
        scale=self.w/1080
        self.sw=max(1,round(6*scale))
        size=max(8,round(80*scale))
        for _ in range(5):
            font=_font(self.font,size)
            widths=[font.getlength(s) for s in self.tokens]
            space=font.getlength(' ')
            full=sum(widths)+space*(len(widths)-1)
            if full<=.80*self.w or size<=8:break
            size=max(8,int(size*.79*self.w/full))
        self.fontobj=font
        self.xs=[]
        x=self.sw*3
        for length in widths:
            self.xs.append(round(x))
            x+=length+space
        self.bw=min(self.w,int(full+7*self.sw))
        self.bh=min(self.h,int(size*1.6+6*self.sw))
        self.x=max(0,(self.w-self.bw)//2)
        self.top=max(0,min(self.y-self.bh//2,self.h-self.bh))
        self.current=idx
        self.tiles.clear()

    def bitmap(self,active):
        if active not in self.tiles:
            mask=Image.new('RGBA',(self.bw,self.bh))
            draw=ImageDraw.Draw(mask)
            for n,(token,x) in enumerate(zip(self.tokens,self.xs)):
                ink='#FFDF55' if n==active else '#FFFFFF'
                draw.text((x,self.bh//2),token,font=self.fontobj,anchor='lm',fill=ink,
                          stroke_width=self.sw,stroke_fill=(11,15,22,238))
            rgba=np.asarray(mask)
            rgb=cv.cvtColor(rgba,cv.COLOR_RGBA2BGR)
            alpha=rgba[:,:,3].copy()
            a=cv.cvtColor(alpha,cv.COLOR_GRAY2BGR)
            front=cv.multiply(rgb,a,scale=1/255.)
            shade=cv.GaussianBlur(alpha,(0,0),self.sw*.7)
            back=cv.subtract(255-np.maximum(alpha,shade//2),0)
            self.tiles[active]=front,cv.cvtColor(back,cv.COLOR_GRAY2BGR)
        return self.tiles[active]

    def draw(self,frame,t):
        i=bisect_right(self.starts,t)-1
        if i<0 or t>=self.cues[i]['end']:return frame
        if i!=self.current:self.layout(i)
        n=max(0,bisect_right(self.times,t)-1)
        ink,background=self.bitmap(n)
        roi=frame[self.top:self.top+self.bh,self.x:self.x+self.bw]
        cv.add(cv.multiply(roi,background,scale=1/255.),ink,dst=roi)
        return frame
