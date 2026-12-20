"""One output clock for Studio. All source cuts are kept on the pre-tempo clock."""
from pathlib import Path
from functools import lru_cache
import csv
import math
import re
import subprocess as sp
import wave
import numpy as np

FPS=30
SR=48000
STEP=SR//FPS

def _points(spans):
    pos=0
    for a,b in spans:
        yield pos,a,b
        pos+=b-a

def _boundaries(plan,words,audio,total):
    """Prefer a breath at a sentence edge. No audio is removed at a rate change."""
    cuts=[0]
    spans=list(_points(plan['spans']))
    protected=max(3.,plan['opening_seconds'])
    windows=plan['speech_filter']['ranges']
    candidates=[]
    for w,nxt in zip(words,words[1:]):
        if w['end']<protected:continue
        lo=round(w['end']*FPS)
        hi=round(nxt['start']*FPS)
        if hi<lo:continue
        change=w['section']!=nxt['section']
        a=spans[nxt['section']][0] if change else (lo+hi)//2
        if any(r['start']-.21<a/FPS<r['end']+.21 for r in windows):continue
        complete=bool(re.search(r'[.?!…][”"’)]*$',w['word']))
        if change:
            quality=4.3
        else:
            _,src,_=spans[w['section']]
            base=spans[w['section']][0]
            center=(src+a-base)/FPS
            margin=min(.17,(hi-lo)/60+.035)
            frame,level=audio.edge(center,-margin,margin)
            a+=frame-round(center*FPS)
            quality=1.8*complete+.55*w['word'].endswith((',',':'))+min(.85,(hi-lo)/8)
            quality+=min(1.45,max(-.75,(audio.loud-level-4)/13))
        if a/FPS<protected or any(r['start']-.16<a/FPS<r['end']+.16 for r in windows):continue
        candidates.append((a,quality))
    for quarter in (1,2,3):
        target=total*quarter/4
        radius=total*.09
        pool=[(val-2.4*abs(a-target)/radius,a) for a,val in candidates
              if abs(a-target)<=radius and a-cuts[-1]>=.12*total and total-a>=.12*total]
        if pool:cuts.append(max(pool)[1])
    return cuts+[total]

def _parts(plan,words,audio,enabled,minimum):
    total=sum(b-a for a,b in plan['spans'])
    cuts=_boundaries(plan,words,audio,total) if {'pace','reframe'} & enabled else [0,total]
    count=len(cuts)-1
    rows=[]
    for idx,(a,b) in enumerate(zip(cuts,cuts[1:])):
        ws=[w for w in words if a<=(w['start']+w['end'])*FPS/2<b]
        # Very short words should have less influence than long stressed ones.
        weighted=sum(.68+.32*min(2,len(w['word'].strip())/5) for w in ws)
        rate=weighted*FPS/(b-a)
        stress=sum(w.get('energy',-20)>1.2 for w in ws)/max(1,len(ws))
        chars=sum(len(w['word'].strip())+1 for w in ws)
        peak=max((sum(len(x['word'].strip())+1 for x in ws if w['start']<=x['start']<w['start']+3)/3
                  for w in ws),default=0)
        rows.append(dict(start=a,end=b,words=len(ws),wps=round(len(ws)*FPS/(b-a),2),
                         cps=round(chars*FPS/(b-a),2),peak_cps=round(peak,2),
                         weight=rate+.52*stress+.48*(idx==0)+.58*(idx==count-1)))
    order=sorted(range(count),key=lambda i:rows[i]['weight'])
    rates={1:[1.],2:[1.03,1.01],3:[1.04,1.02,1.01],4:[1.05,1.04,1.02,1.01]}[count]
    for i,r in zip(order,rates):
        row=rows[i]
        row.pop('weight')
        if 'pace' not in enabled or row['wps']>=4 or not row['words'] or row['cps']>=18 or row['peak_cps']>25:r=1.
        elif row['wps']>=3.6 or row['peak_cps']>21:r=min(1.01,r)
        elif row['cps']>=15:r=min(1.02,r)
        if i==0 and plan['cold_open']=='move':
            floor=1.5 if plan['opening_decision']=='manual' else plan['opening_profile']['minimum']
            r=min(r,max(1.,plan['opening_seconds']/floor))
        if plan.get('peggy_version')==2:
            tone=plan['editorial']['kind']
            if i in (0,count-1) or tone=='comedy':r=1.
            elif tone in ('emotion','story'):r=min(1.01,r)
            else:r=min(1.03,r)
        row['target_rate']=round(r,5)
        size=row['end']-row['start']
        row['save']=max(0,size-math.ceil(size/r-1e-7))
    # Fill the remaining duration budget proportionally. The floor is a hard
    # constraint even when the silence editor has already used the whole budget.
    wanted=sum(row['save'] for row in rows)
    budget=max(0,total-minimum)
    ratio=min(1.,budget/wanted) if wanted else 1.
    offset=0
    for i,row in enumerate(rows):
        size=row['end']-row['start']
        keep=size-math.floor(row.pop('save')*ratio)
        if keep==size-1 and size>220:keep=size
        z=0.
        if 'reframe' in enabled and count>1:
            if i==0:z=.025
            elif i==count-1:z=.005
            elif i==order[0]:z=0.
            else:z=.016 if i==2 else .008
        if plan.get('peggy_version')==2 and z:
            z=min(z, .012 if plan['editorial']['kind'] in ('emotion','story') else .018)
        row.update(out_start=offset,out_end=offset+keep,rate=round(size/keep,6),crop=z)
        offset+=keep
    return rows

def frame_at(rows,index):
    if not rows:return index
    for r in rows:
        if index<=r['end']:
            return r['out_start']+(index-r['start'])*(r['out_end']-r['out_start'])/(r['end']-r['start'])
    return rows[-1]['out_end']

def seconds_at(rows,t):
    return round(frame_at(rows,t*FPS)/FPS,6)

def schedule(pick,words,audio,enabled,short=False,shade=0):
    """Called after transcript review, before ASS, SRT, analysis or video output."""
    plan=pick['studio']
    low,high=(32*FPS,59*FPS) if short else (61*FPS,89*FPS)
    rows=_parts(plan,words,audio,enabled,low)
    total=rows[-1]['out_end']
    if not low<=total<=high:raise ValueError('Sai thời lượng khi đổi tốc độ '+pick['clip'])
    plan.update(pacing=rows,frames=total,pre_pace_seconds=plan['seconds'],
                seconds=round(total/FPS,4),text_shade=shade)
    for w in words:
        for field in ('start','end','section_end'):
            if field in w:w[field]=seconds_at(rows,w[field])
    for r in plan['speech_filter']['ranges']:
        r['start']=seconds_at(rows,r['start'])
        r['end']=seconds_at(rows,r['end'])
    for e in plan['zoom_candidates']:e['peak']=seconds_at(rows,e['peak'])
    plan['opening_seconds']=seconds_at(rows,plan['opening_seconds'])
    if pick.get('headline') and pick.get('seconds'):
        plan['headline_source_seconds']=pick['seconds']
        plan['headline_seconds']=max(1.5,seconds_at(rows,pick['seconds']))
        if plan.get('peggy_version')==2 and not pick.get('fixed_headline_time'):
            plan['headline_seconds']=round(min(5.,max(3.,pick['seconds'])),3)
    return total/FPS

def scenes_at(rows,scenes):
    # Round half-up in the same direction as the video sampler.
    return {math.floor(frame_at(rows,i)+.5):p for i,p in sorted(scenes.items())
            if math.floor(frame_at(rows,i)+.5)<rows[-1]['out_end']}

def crop_at(rows,t,points):
    if not rows or len(points)!=1:return 1.
    x,y,size=points[0]
    if not (35<size<140 and size*.82<x<640-size*.82 and .79*size<y<360-.88*size):return 1.
    frame=t*FPS
    crop=rows[0]['crop']
    for i,row in enumerate(rows[1:],1):
        # Ease around the boundary over 1.2 s, with no jump on a static shot.
        mix=min(1.,max(0.,(frame-row['out_start']+18)/36))
        crop+=(row['crop']-rows[i-1]['crop'])*mix*mix*(3-2*mix)
    return 1+crop

def _tempo(pcm,rate):
    """WSOLA tempo only. FFmpeg keeps the sample rate and voice pitch."""
    return np.frombuffer(sp.check_output([
        'ffmpeg','-nostdin','-v','error','-f','s16le','-ar',str(SR),'-ac','2','-i','-',
        '-af',f'atempo={rate:.10f}','-f','s16le','-ar',str(SR),'-ac','2','-'],
        input=pcm.tobytes()),dtype='<i2').reshape(-1,2)

def retime_wav(path,rows):
    if all(r['rate']==1 for r in rows):return
    with wave.open(str(path),'rb') as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth())!=(SR,2,2):
            raise ValueError('Cần PCM stereo 48 kHz 16 bit.')
        raw=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2)
    if len(raw)!=rows[-1]['end']*STEP:raise ValueError('Audio nguồn sai số mẫu.')
    out=np.zeros((rows[-1]['out_end']*STEP,2),np.float32)
    fade=round(.006*SR)
    curve=np.sin(np.linspace(0,math.pi/2,2*fade))[:,None]**2
    for r in rows:
        a,b=r['start']*STEP,r['end']*STEP
        x,y=r['out_start']*STEP,r['out_end']*STEP
        ratio=(b-a)/(y-x)
        # Context handles give atempo room to finish without truncating a word.
        pad=round(.12*SR)
        lo=max(0,a-pad)
        right=raw[lo:b+pad]
        if len(right)<b+pad-lo:right=np.pad(right,((0,b+pad-lo-len(right)),(0,0)))
        chunk=_tempo(right,ratio) if b-a!=y-x else right
        left_fade=fade if x else 0
        right_fade=fade if y<len(out) else 0
        start=round((a-lo)/ratio)-left_fade
        part=chunk[start:start+y-x+left_fade+right_fade].astype(np.float32)
        if len(part)!=y-x+left_fade+right_fade:raise ValueError('Thiếu mẫu ở đoạn thay đổi nhịp.')
        if left_fade:part[:2*fade]*=curve
        if right_fade:part[-2*fade:]*=curve[::-1]
        out[x-left_fade:y+right_fade]+=part
    with wave.open(str(path),'wb') as f:
        f.setparams((2,2,SR,0,'NONE','not compressed'))
        f.writeframes(np.rint(np.clip(out,-32768,32767)).astype('<i2').tobytes())

@lru_cache(maxsize=12)
def _gradient(radius,opacity):
    weights=np.cos(np.linspace(-math.pi/2,math.pi/2,2*radius,dtype=np.float32))**2
    return (1.-weights*opacity/100)[:,None,None]

def shade_text(image,split,opacity,layout=None):
    """Optional, feathered reading bands drawn below the text, never on it."""
    bands=[(960 if split else 1440,155)]
    if layout:
        bands.append((round(layout['y']+layout['height']/2),round(layout['height']/2)+90))
    for center,radius in bands:
        top=max(0,center-radius)
        bottom=min(len(image),center+radius)
        mask=_gradient(radius,opacity)[top-center+radius:bottom-center+radius]
        region=image[top:bottom]
        region[:]=np.rint(region*mask)

def report(batch,picks):
    with open(Path(batch)/'Nhip dung.csv','w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['Mã','Dạng mở','Quyết định','Khoảng thử (s)','Giây mở','Phần','Từ giây','Đến giây',
                         'Từ / giây trước chỉnh','Tốc độ thực','Crop tối đa theo nhịp (%)','Nền chữ (%)','Thời lượng cuối (s)'])
        for pick in picks:
            p=pick.get('studio',{})
            if not p.get('pacing'):continue
            profile=p['opening_profile']
            for n,r in enumerate(p['pacing'],1):
                writer.writerow([pick['clip'],profile.get('label','Tắt'),p['opening_decision'],
                                 ' – '.join(map(str,profile.get('target',[]))),round(p['opening_seconds'],3),n,
                                 round(r['out_start']/FPS,3),round(r['out_end']/FPS,3),r['wps'],
                                 round(r['rate'],4),round(r['crop']*100,2),p['text_shade'],p['seconds']])
