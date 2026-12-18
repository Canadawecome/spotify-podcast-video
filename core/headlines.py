"""Transcript-grounded hooks and face-aware opening cards. No remote services."""
import csv
if __package__:
    from .catalog import signature
else:
    from catalog import signature
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

CORE = Path(__file__).resolve().parent
FONT = CORE / "fonts" / "Montserrat-ExtraBold.ttf"
STOP = set("the a to in of for i if we you on and this that my he she they it but from at really is was do there what how why are have been one be with would were as like had out about just me did your an so don't very can not that's it's".split())
LEAD = re.compile(r"^(?:(?:so|i mean|yeah|okay|and|but)[, ]+|(?:yes|no|right|well|like|you know),\s+)+", re.I)
AD = re.compile(r'\b(?:ad break|discount|sponsor\w*|subscribe|use code|this episode|free trial|next week|thanks for|brought to you|presented by|follow us|promo code|link in|percent off)\b|\.com\b', re.I)
END = re.compile(r"\b(?:of|a|the|an|and|but|because|or|as|that|like|i|he|she|they|we|is|to|was|in|with|for|it's|if|at|from|when|where|my|your|their|his|her|our|so|this is)$", re.I)
QUESTION = re.compile(r"^(what|why|when|who|where|which|how|does|did|do|is|are|would|can|could|should|have|was|will|has|wouldn't|isn't|if)\b",re.I)
DETAIL = re.compile(r"\b(?:years? old|year-old|award|oscar|mom|mother|dad|father|brother|sister|family|job|friends?|home|school|money|child|career|marriage|girlfriend|boyfriend|audition|married|divorce|million|hollywood|stage|relationship|wedding|wrote|restaurant|movie|sleep|anxiety)\b",re.I)
CONFLICT = re.compile(r"\b(?:never|lied|failed|lost|alone|regret|left behind|blamed|afraid|scared|broke|banned|quit|hurt|fired|surprised|ashamed|wrong|shocked|killed|secret|hate|died|refused|impossible|mistake)\b",re.I)


def clean(value):
    return ' '.join(str(value or '').split()).strip()


def key(text):
    return ' '.join(re.findall(r"[\w']+",text.lower().replace('’',"'")))


def suggestions(text, used=()):
    """Prefer a compact question or setup, keeping the speaker's wording."""
    choices = {}
    pool = re.split(r'(?<=[.!?])\s+', clean(text))
    for i, line in enumerate(pool):
        line = LEAD.sub('', line.lstrip(' –—-')).strip(' “"”')
        if not line or AD.search(line):
            continue
        fragments = [line]
        if len(line)>28:
            fragments.extend(re.findall(r"(?:^|[,;]\s+)((?:[\w'’]+)\s+(?:was|got|had|wanted|asked|found|said|thought|felt|knew|used|went|never|always|didn't|don't|can't)\b[^,;.!?]{5,49})(?=[,;.!?]|$)",line,re.I))
            fragments.extend(re.split(r'[;—]|,\s+(?=(?:but|because|and|so|then|which)\s)',line))
            q = re.search(r'\b(?:(?:why|how|what|who) (?:is|do|did|was|are|can|could|does|would|made)|would you|is it|do you|have you)\s[^?]{10,49}\?',line,re.I)
            if q:
                fragments.append(q[0])
        for raw in fragments:
            x = LEAD.sub('',raw).strip(' .,"“”–-')
            kw = key(x)
            if not 3<=len(kw.split())<=11 or not 10<=len(x)<=51 or kw in used or END.search(x.rstrip('?!')):
                continue
            if re.search(r"(?:^| )([\w']+) \1(?: |$)",kw) or re.match(r"^(?:it|that|there|this|something|he|she|they|then|because|which|also|um|uh|yeah|or|them)\b",kw):
                continue
            if re.search(r"(?:\b(?:not|than|never|really|very|nice|even|more|very|just|such|quite|always|private)|n't)$",kw):
                continue
            if re.search(r"\b(?:you know|i mean|here's the thing|haven't understand|i think that|not even that)\b",kw) or re.match(r'^(?:like|right|ok|i like \d)\b',kw):
                continue
            if len([s for s in kw.split() if len(s)>5])!=len(set(s for s in kw.split() if len(s)>5)):
                continue
            main = set(kw.split()) - STOP
            if not main or kw in ('what do you think','what do you mean','what was it like','how does that feel'):
                continue
            score = 4*(x.endswith('?') and bool(QUESTION.match(x)))+1.5*(i<5)+1*(raw==line)
            score += min(3,len(main)*.65)+1.2*bool(re.search(r'\d|\b[A-Z][a-z]{3,}',x[1:]))
            score += 1.2*bool(re.search(r'\b(first|best|never|secret|love|fear|worst|story|wrong|imagine|risk|weird|changed|most|scared|mistake|strange|important)\b',kw))
            score += 3*bool(DETAIL.search(kw))+4*bool(CONFLICT.search(kw))
            score += 2*bool(re.search(r"\b(?:\d+|first time|years? old)\b",kw))
            if not DETAIL.search(kw) and re.search(r"\b(?:what do you think|for you|that|this|it|here|there)\b",kw):
                score-=2
            score -= abs(30-len(x))*.04+.12*i+1.7*bool(re.match(r'^(?:I |My |We )',x))
            if not x.endswith('?') and QUESTION.match(x) and raw!=line:
                continue
            label = x[0].upper()+x[1:]
            if kw not in choices or score>choices[kw][0]:
                choices[kw]=(score,label)
    return [s for _,s in sorted(choices.values(),reverse=True)]


def propose(text, used=()):
    options = suggestions(text,used)
    if not options:
        # A real excerpt is a safer fallback than a fabricated promise.
        for line in re.split(r'(?<=[.!?])\s+|[,;—]', clean(text)):
            line=LEAD.sub('',line.lstrip(' –—-')).strip(' .–-')
            if AD.search(line) or len(line.split())<3:
                continue
            kw=key(line)
            if re.search(r"(?:^| )([\w']+) \1(?: |$)|\b(?:in a private|of the|to the|because|this is)$",kw):
                continue
            if len([s for s in kw.split() if len(s)>5])!=len(set(s for s in kw.split() if len(s)>5)):
                continue
            part=[]
            for token in line.split():
                if len(' '.join(part+[token]))>43:
                    break
                part.append(token)
            while part and END.search(part[-1]):
                part.pop()
            if len(part)>2:
                excerpt=' '.join(part)
                if key(excerpt) not in used:
                    return excerpt[0].upper()+excerpt[1:]+('…' if excerpt!=line else ''),'','excerpt'
        return '','','review'
    alt=next((s for s in options[1:] if key(s) not in key(options[0]) and key(options[0]) not in key(s)), '')
    return options[0],alt,'transcript'


@lru_cache(maxsize=80)
def font(px):
    return ImageFont.truetype(str(FONT),px)


@lru_cache(maxsize=900)
def typeset(text):
    text=clean(text)
    if not text or len(text)>80:
        raise ValueError('Headline cần 1–80 ký tự. Hãy rút gọn để đọc được trên điện thoại.')
    words=text.split()
    variants=[(text,)] if len(text)<23 else []
    variants += [(' '.join(words[:i]),' '.join(words[i:])) for i in range(1,len(words))]
    for px in range(76,39,-2):
        f=font(px)
        fits=[]
        for lines in variants:
            sizes=[f.getlength(s) for s in lines]
            if max(sizes)>806:
                continue
            cost=(max(sizes)-min(sizes)) + (100 if len(lines)==2 and END.search(lines[0]) else 0)
            if len(lines)==1:
                cost=-1
            fits.append((cost,lines))
        if fits:
            return px,min(fits)[1]
    raise ValueError('Headline quá rộng. Hãy rút gọn còn khoảng 6–9 từ.')


def duration_for(text, seconds=None):
    if seconds is not None:
        if not 1.5<=seconds<=7:
            raise ValueError('Chọn thời gian headline từ 1.5 đến 7 giây.')
        return float(seconds)
    return round(min(4.8,max(2.6,.85+.34*len(text.split()))),2)


def card(text, compact=False):
    px,lines=typeset(text)
    if compact:
        px=round(px*.84)
    f=font(px)
    step=int(px*1.09)
    width=int(max(f.getlength(x) for x in lines)+70)//2*2
    height=(step*len(lines)+32)//2*2
    im=Image.new('RGBA',(width,height))
    draw=ImageDraw.Draw(im)
    draw.rounded_rectangle((0,0,width-1,height-1),radius=24,fill=(12,16,24,238))
    for j,s in enumerate(lines):
        box=f.getbbox(s)
        y=16+j*step+(step-(box[3]-box[1]))//2-box[1]
        color='#ffdb53' if j==len(lines)-1 else 'white'
        draw.text(((width-f.getlength(s))/2,y),s,font=f,fill=color)
    return im


def locate(text,seconds,frames,split_ranges=()):
    """Pick one position across the opening. Reserve the subtitle lanes."""
    from studio_models import face_path
    det=cv2.FaceDetectorYN.create(str(face_path()),'',(360,640),.60)
    boxes=[]
    split=any(a<seconds and b>.16 for a,b in split_ranges)
    lead=.16 if any(a<.16 and 0<b<=.16 for a,b in split_ranges) else 0
    for t,frame in frames:
        h,w=frame.shape[:2]
        small=cv2.resize(frame,(360,640),interpolation=cv2.INTER_AREA) if (w,h)!=(360,640) else frame
        found=det.detect(small)[1]
        rects=[] if found is None else [(int(y*3),int((y+fh)*3)) for x,y,fw,fh,*land in found
                                         if fw>19 and fh>=23 and (y<320 or land[-1]>.80)]
        pair=any(y>985 for y,_ in rects) and any(y<820 for y,_ in rects)
        if t<.16 and pair:
            lead=.16
            continue
        if pair:
            split=True
        boxes.extend(rects)
    # Leave the top UI, right-hand action rail and lower caption lane clear.
    high=818 if split else 1144
    candidates=[]
    for compact in [False,True]:
        im=card(text,compact)
        for y in range(124,high-im.height+1,8):
            overlap=sum(max(0,min(y+im.height,b+26)-max(y,a-26))for a,b in boxes)
            # If no full gap exists, protect eyes and mouths, then favour the lower chin.
            critical=sum(max(0,min(y+im.height,b-(b-a)*.12)-max(y,a+(b-a)*.17))for a,b in boxes)
            cost=critical*40+overlap+int(compact)*14+abs(y-220)/100+max(0,172-y)*.28
            candidates.append((cost,compact,y,overlap,im))
    _,_,y,overlap,im=min(candidates,key=lambda c:c[0])
    return im,dict(x=(512-im.width//2)//2*2,y=y,width=im.width,height=im.height,
                   split=split,show_at=lead,face_samples=len(boxes),check_position=bool(overlap or not boxes))


def overlay_filter(meta,seconds):
    # Render local text into an alpha PNG, never into an FFmpeg expression.
    # A finite sequence with eof_action=pass leaves the rest of the clip alone.
    fade=max(0,seconds-.20)
    return (f"[1:v]format=rgba,fade=t=out:st={fade:.3f}:d=0.20:alpha=1[hd];"
            f"[base][hd]overlay=x={meta['x']}:y={meta['y']}:eof_action=pass:"
            f"enable='between(t,{meta.get('show_at',0)},{seconds:.3f})':format=yuv420,format=yuv420p[outv]")


def picture_input(seconds):
    return ['-loop','1','-framerate','30','-t',f'{seconds+.06:.3f}','-i','headline.png']


def file_stem(title,used,limit=100):
    """Build a readable Windows filename while leaving the display title alone."""
    if limit<18:
        raise ValueError('Đường dẫn quá dài. Chọn thư mục lưu ngắn hơn.')
    title=clean(re.sub(r'[\x00-\x1f<>:"/\\|?*]+',' ',title)).strip(' .')
    if not title:
        raise ValueError('Tên video cần có chữ hoặc số.')
    if len(title)>limit:
        title=title[:limit+1].rsplit(' ',1)[0][:limit].rstrip(' .')
    if title.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'{p}{i}' for p in ('COM','LPT') for i in range(1,10))}:
        title='_'+title[:limit-1]
    name=title
    i=1
    while name.casefold() in used:
        i+=1
        extra=f' ({i})'
        name=title[:limit-len(extra)].rstrip(' .')+extra
    used.add(name.casefold())
    return name


def save_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['clip','headline','alternative','seconds','source_id','video_title'])
        w.writeheader()
        w.writerows({k:r.get(k,'') for k in w.fieldnames} for r in rows)


def load_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        raw=f.read()
    delimiter=';' if raw.partition('\n')[0].count(';')>raw.partition('\n')[0].count(',') else ','
    records=csv.DictReader(raw.splitlines(),delimiter=delimiter)
    if not {'clip','headline'}.issubset(records.fieldnames or []):
        raise ValueError('CSV phải có cột clip và headline.')
    result={}
    for row in records:
        k=clean(row['clip'])
        if not k:
            continue
        if k in result:
            raise ValueError('Mã bị lặp trong CSV: '+k)
        result[k]={col:clean(v) for col,v in row.items() if col}
    return result
