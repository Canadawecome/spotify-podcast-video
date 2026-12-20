"""9:16 composition and Peggy finishing. All input/output buffers are BGR."""
from pathlib import Path

import cv2 as cv
import numpy as np

from peggy_camera import Camera
from peggy_look import finish_frame
from peggy_plan import plan
from peggy_titles import PeggyTitles
from studio_models import CACHE, SPAN, MODEL_SHA256, face_path, fetch

ROOT = Path(__file__).resolve().parent
OUT = (1080, 1920)


def compose(frame, points, zoom=1., size=OUT):
    """Points use a 640x360 reference. Face width is measured relative to height."""
    h, w = frame.shape[:2]
    ow, oh = size
    aspect = ow / oh

    def crop(x, y, height, panel_h):
        width = height * ow / panel_h
        left = min(max(0., x - width / 2), max(0., w - width))
        top = min(max(0., y - height * .425), max(0., h - height))
        scale = height / panel_h
        m = np.float32([[scale, 0, left + .5 * (scale - 1)],
                        [0, scale, top + .5 * (scale - 1)]])
        return cv.warpAffine(frame, m, (ow, panel_h),
                             flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP,
                             borderMode=cv.BORDER_REPLICATE)

    # Vertical sources and split screens already edited for phones keep their layout.
    if abs(w/h - aspect) < .003:
        return cv.resize(frame, size) if (w, h) != size else frame.copy()
    if w/h > aspect and len(points) == 2:
        panels = []
        for x, y, fw in sorted(points):
            ph = min(h, w/(2*aspect), max(h*.54, fw*3.85*h/360))
            panels.append(crop(x*w/640, y*h/360, ph, oh//2))
        return np.vstack(panels)
    if w/h > aspect and len(points) == 1:
        x, y, fw = points[0]
        if 25 <= fw <= 168:
            # Never zoom unnecessarily into an already tight close-up.
            z = min(max(1., zoom), 1. if fw > 135 else 1.075)
            return crop(x*w/640, y*h/360, h/z, oh)
    # Slides, establishing shots and missing detections: fit intact over a
    # dim, defocused copy. No stretching even for square or ultrawide footage.
    bg = crop(w/2, h/2, min(h, w/aspect), oh)
    bg = cv.GaussianBlur(cv.resize(bg, (36, 64)), (15, 15), 5)
    canvas = cv.resize(cv.convertScaleAbs(bg, alpha=.45), size)
    scale = min(ow/w, oh/h)
    cw, ch = max(1, round(w*scale)), max(1, round(h*scale))
    x, y = (ow-cw)//2, (oh-ch)//2
    canvas[y:y+ch, x:x+cw] = cv.resize(frame, (cw,ch), interpolation=cv.INTER_AREA)
    return canvas


def timed_cues(words, seconds, splits, *, compact=False):
    # Only post-edit, censored words come in. Start a fresh phrase at each splice.
    from itertools import groupby
    result = []
    for _, section in groupby(words, key=lambda w: w.get('section',0)):
        tokens = [dict(text=w['word'].strip(), start=w['start'], end=w['end']) for w in section]
        cues = plan(tokens, .655 if compact else .69, compact=compact)
        if compact:
            for c in cues:
                c.update(effect='word',color='#FFDF55',slot='single')
        if not cues:
            continue
        if result:
            boundary = max(result[-1]['words'][-1]['end'], cues[0]['start'])
            cues[0]['start'] = boundary
            for c in result[-2:]:
                c['end'] = min(c['end'], boundary)
        result.extend(cues)
    for i,c in enumerate(result):
        c['end'] = min(seconds,c['end'])
        # On split shots, keep consecutive lines on the seam between the panels.
        if any(a < c['end'] and b > c['start'] for a,b in splits):
            c['y'] = .50
            if c['slot']=='upper' and i+1<len(result):result[i+1]['y']=.50
            if c['slot']=='lower' and i:result[i-1]['y']=.50
    return [c for c in result if c['end'] > c['start']]


class Finish:
    """Grade the composed picture, then draw one layer of sharp native-size text."""
    def __init__(self,cues,*,font=None,span=False,provider='auto',zoom=True,look=True):
        self.look=look
        self.cues=cues
        self.frames=self.tracked=0
        self.camera=Camera(cues,face_path() if look else None,max_zoom=1.044 if zoom else 1.)
        self.sr=None
        if span:
            from peggy_span import Span2x
            self.sr=Span2x(fetch(CACHE,SPAN,MODEL_SHA256),provider=provider)
        if not font:
            font=ROOT/'fonts'/'Bestoom Bold.otf'
            if not font.is_file():
                font=ROOT/'core'/'fonts'/'Montserrat-ExtraBold.ttf'
        if cues and cues[0].get('effect')=='word':
            from peggy_words import SpokenTitles
            self.text=SpokenTitles(*OUT,cues,font,.655)
            self.split_text=SpokenTitles(*OUT,cues,font,.50)
        else:
            self.text=PeggyTitles(*OUT,[dict(c,y=.69) for c in cues],font) if cues else None
            self.split_text=PeggyTitles(*OUT,[dict(c,y=.50) for c in cues],font) if cues else None

    def prepare(self, frame, points, t, zoom=1.):
        # The native 9:16 centre of a 1920x1080 shot is only 608 px wide.
        # Work near that size for the film look, then composite text at 1080.
        size=(612,1088) if self.look and frame.shape[1]/frame.shape[0] > .57 and len(points)==1 else OUT
        if self.look and frame.shape[1]/frame.shape[0] > .57 and len(points)!=1:size=(720,1280)
        if self.sr is not None:size=(612,1088)
        image=compose(frame,points,zoom,size)
        if self.look:
            eyes,pulse,z,ax,ay=self.camera.step(image,t)
            self.tracked+=int(eyes is not None)
            if len(points)!=1 or points[0][2]>135 or zoom>1.001:z=1.
            return image,eyes,pulse,z,ax,ay
        return image,None,0,1,.5,.5

    def grade(self, image, eyes,pulse,z,ax,ay):
        if self.look:
            luma=self.sr(image) if self.sr else cv.cvtColor(image,cv.COLOR_BGR2GRAY)
            image=finish_frame(image,luma,eyes,pulse)
            if z>1.0001:
                sx,sy=OUT[0]*z/image.shape[1],OUT[1]*z/image.shape[0]
                mat=np.float32([[sx,0,(1-z)*OUT[0]*ax+(sx-1)/2],
                                [0,sy,(1-z)*OUT[1]*ay+(sy-1)/2]])
                image=cv.warpAffine(image,mat,OUT,flags=cv.INTER_CUBIC,borderMode=cv.BORDER_REPLICATE)
        if image.shape[:2]!=OUT[::-1]:
            image=cv.resize(image,OUT,interpolation=cv.INTER_CUBIC)
        return image

    def stamp(self,image,split,t):
        self.frames+=1
        painter=self.split_text if split else self.text
        return painter.draw(image,t) if painter else image

    def draw(self,frame,points,t,zoom=1.):
        image=self.grade(*self.prepare(frame,points,t,zoom))
        return self.stamp(image,len(points)==2,t)

    def report(self):
        return dict(width=OUT[0],height=OUT[1],frames=self.frames,frames_with_eyes=self.tracked,
                    span=bool(self.sr),provider=self.sr.provider if self.sr else None,
                    look=self.look, style='Peggy', phrases=len(self.cues))
