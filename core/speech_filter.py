"""English speech filter. All times are seconds on the edited timeline."""
from pathlib import Path
import csv
import json
import math
import re
import unicodedata
import wave
import numpy as np

HZ = 880
BAD = re.compile(
    r"(?:(?:mother|motha|cluster|dumb|what)?f(?:[uv]c|\*+c?|u\*+)k(?:s|ers?|ing|in|ed|ery|wit|head|up|face|stick|ings)?"
    r"|(?:bull|horse|chicken|bat|ape|dip|dog|holy|jack|pieceof)?sh(?:i|\*+)t(?:s|ty|ted|ting|tingly|head|heads|show|storm|bag|hole|less|load|face|faced)?"
    r"|(?:sonofa)?bitch(?:es|y|ing|in|ed)?|bastards?|damn(?:s|it|ed|ing)?"
    r"|(?:jack|dumb|smart|bad|kick|fat|loud|grown|half|broke|weird)?ass(?:es|holes?|hats?|wipes?)?"
    r"|arse(?:holes?)?|crap(?:py|s)?|piss(?:ed|ing|es|off)?|cunts?|twats?|whores?|sluts?"
    r"|dick(?:s|heads?|face|less|wad)|douche(?:bags?)?|puss(?:y|ies)|cocksuckers?|wankers?|pricks?"
    r"|fagg?ots?|nigg(?:as?|ers?)|retard(?:ed|s)?|f\*+k?(?:in|ing|ed|er|ers|s)?|s\*+t?|b\*+ch)"
)
RELIGION = 'Cảm thán / lời thề'
SWEAR = 'Từ tục'
CUSTOM = 'Từ bổ sung'
EXTRA = Path(__file__).resolve().parents[1]/'tu-loc.txt'

def token(s):
    s = unicodedata.normalize('NFKC',s).lower().replace('’',"'").strip()
    s = re.sub(r"[^a-z0-9*']+",'',s).strip("'")
    return s.removesuffix("'s").replace("'",'')

def rules(words, extra=None):
    if extra is None:
        extra = EXTRA.read_text('utf-8-sig').splitlines() if EXTRA.is_file() else []
    custom = [x.strip() for x in extra if not x.strip().startswith('#') and x.strip()]
    phrases=[(x[0]=='!',list(map(token,x.lstrip('!').split()))) for x in custom]
    keys = [token(w) for w in words]
    result = {}
    for i,x in enumerate(keys):
        prev = keys[i-1] if i else ''
        nxt = keys[i+1] if i+1<len(keys) else ''
        before = keys[max(0,i-2):i]
        positive=prev in ('love','loves','thank','praise','worship','trust','follow','believe','in','through','bless','lord','savior','serve','honor','glorify','worshipping')
        if x in ('christ','god','jesus') and prev=='for' and nxt=='sake':
            result[i]=RELIGION
        elif x in ('god','jesus','christ') and prev in ('hate','curse','damn','fuck','screw') and not positive:
            result[i]=RELIGION
            result[i-1]=SWEAR
            if x=='jesus' and nxt=='christ':result[i+1]=RELIGION
        elif x in ('god','jesus','christ','jesuschrist') and positive and not BAD.fullmatch(nxt):
            continue
        elif BAD.fullmatch(x) or (x=='dick' and prev in ('a','his','your','my','the','suck','that')):
            result[i] = SWEAR
        elif x in ('goddamn','goddammit','goddamnit','goddamned','goddam','goddamnedest','jesuschrist','jesusfuckingchrist'):
            result[i] = RELIGION
        elif x=='hell' and (prev in ('the','as','like','bloody','holy','to') or nxt in ('yeah','no','yes')):
            if before not in (['going','to'],['went','to']): result[i]=SWEAR
        elif x=='god' and nxt not in ('bless','blessed','blesses','willing','is','has','gave','says','loves','help','forgive','knows','will'):
            if (nxt.startswith('damn') or prev in ('oh','o','dear') or before==['swear','to']
                or (prev=='my' and (before==['oh','my'] or re.search('[!?,.]',words[i])))
                or (re.search(r'[!,]',words[i]) and prev not in ('of','to','in','about','with','thank','for','by','from'))):
                result[i]=RELIGION
        elif x=='jesus':
            nearby=keys[i+1:i+5]
            if nearby and BAD.fullmatch(nxt):
                result[i]=RELIGION
                if 'christ' in nearby:result[i+1+nearby.index('christ')]=RELIGION
            elif nxt=='christ' and prev not in ('about','in','by','of','from','follow','following','through','with','lord','savior','to','for','on','called','named') and (
                    prev in ('oh','like','wow') or re.search('[!,]',words[i+1]) or
                    (words[i+1].endswith('.') and (not i or re.search('[.?!]',words[i-1])))):
                result[i]=result[i+1]=RELIGION
            elif prev=='oh' or words[i].endswith('!'): result[i]=RELIGION
        if x in ('mother','motha','bull') and BAD.fullmatch(nxt) and nxt.startswith(('fuck','shit')):
            result[i]=SWEAR
    for allow,phrase in sorted(phrases,key=lambda x:x[0]):
        if not phrase or not all(phrase):continue
        for i,x in enumerate(keys):
            if x!=phrase[0] or keys[i:i+len(phrase)]!=phrase:continue
            for j in range(i,i+len(phrase)):
                if allow:result.pop(j,None)
                else:result[j]=CUSTOM
    return result

def mask(s, mark='***'):
    return re.sub(r"[\w*](?:.*[\w*])?",lambda _:mark,s,count=1)

def clean_text(text, mark='***'):
    ws = re.findall(r'\S+',text)
    hit = rules(ws)
    ix=iter(range(len(ws)))
    return re.sub(r'\S+',lambda m:mask(m[0],mark) if next(ix) in hit else m[0],text)

def remap(hits,spans):
    result=[]
    offset=0
    for a,b in spans:
        for st,en,x,conf in hits:
            if a <= (st+en)*15 < b and en>st:
                result.append(dict(word=x,start=max(0,st-a/30)+offset/30,
                                   end=min(b/30,en)-a/30+offset/30,confidence=conf))
        offset+=b-a
    return result

def merge(rows,duration):
    out=[]
    for row in sorted(rows,key=lambda r:r['start']):
        a=max(0,round(row['start'],4))
        b=min(duration,round(row['end'],4))
        if b<=a:raise ValueError('Mốc bíp nằm ngoài clip')
        if out and a<=out[-1]['end']+.045:
            x=out[-1]
            x['end']=max(x['end'],b)
            x['review']=x['review'] or row['review']
            if row['reason'] not in x['reason']: x['reason']+=' + '+row['reason']
        else:out.append(dict(start=a,end=b,reason=row['reason'],review=row['review']))
    return out

def plan(ws,duration,mode='beep',asr=()):
    if mode not in ('beep','mute','off'): raise ValueError(mode)
    filtered=[dict(w) for w in ws]
    if mode=='off':return filtered,[]
    hits=rules([w['word'] for w in ws])
    other=rules([w['word'] for w in asr])
    rows=[]
    used=set()
    for i,reason in hits.items():
        w=ws[i]
        a,b=w['start'],w['end']
        if not 0<=a<b<=duration+.005:raise ValueError('Sai thời gian lời thoại')
        matches=[j for j in other if j not in used and abs(asr[j]['start']-a)<.38 and
                 token(asr[j]['word'])==token(w['word']) and 0<asr[j]['end']-asr[j]['start']<1.1]
        if matches:
            j=min(matches,key=lambda j:abs(asr[j]['start']-a))
            used.add(j)
            v=asr[j]
            a,b=min(a,v['start']),max(b,v['end'])
        filtered[i]['word']=mask(w['word'])
        rows.append(dict(start=a-.075,end=max(a+.135,b)+.085,reason=reason,
                         review=b-a>.8 or b-a<.12 or (bool(asr) and not matches)))
    for j,reason in other.items():
        v=asr[j]
        a,b=v['start'],v['end']
        if j in used or b<=a or v.get('confidence',0)<.65 or b-a>1.1:continue
        # Secondary transcript can catch a missed word or a homophone.
        if any(r['start']<=a and r['end']>=b for r in rows):continue
        rows.append(dict(start=a-.075,end=b+.085,reason=reason+' (nhận dạng)',review=True))
        for i,w in enumerate(ws):
            if min(w['end'],b)-max(w['start'],a)>.55*(w['end']-w['start']):
                filtered[i]['word']=mask(w['word'])
    return filtered,merge(rows,duration)

def reviewed(pick,ws,rows,duration):
    # Manual cues belong to source time. Remap again for every change of edit.
    config=EXTRA.with_name('moc-duyet.json')
    import history
    fixes=history.corrections(pick)
    if pick.get('original_clip') and config.is_file():
        fixes=json.loads(config.read_text('utf-8-sig')).get(pick.get('source_id'),[])
    if not fixes:return rows
    spans=pick['studio']['spans']
    offset=0
    for a,b in spans:
        for fix in fixes:
            start=max(a/30,fix['start'])
            end=min(b/30,fix['end'])
            if end<=start:continue
            start+=(offset-a)/30
            end+=(offset-a)/30
            if fix.get('mask') and ws:
                w=max(ws,key=lambda w:min(w['end'],end)-max(w['start'],start))
                if min(w['end'],end)>max(w['start'],start):
                    w['word']=mask(w['word'])
            rows.append(dict(start=start,end=end,reason='Đã nghe lại',review=False))
        offset+=b-a
    return merge(rows,duration)

def filter_wav(path,rows,mode='beep'):
    """Replace, never mix, both channels. Fade original only OUTSIDE each interval."""
    if mode=='off' or not rows:return
    if mode not in ('beep','mute'):raise ValueError(mode)
    with wave.open(str(path),'rb') as f:
        p=f.getparams()
        if p.sampwidth!=2 or p.comptype!='NONE':raise ValueError('Cần PCM 16 bit')
        data=np.frombuffer(f.readframes(p.nframes),dtype='<i2').copy().reshape(-1,p.nchannels)
    sr=p.framerate
    for r in merge(rows,len(data)/sr):
        a,b=round(sr*r['start']),round(sr*r['end'])
        if b<=a:raise ValueError('Mốc bíp quá ngắn')
        for side in (data[max(0,a-round(.007*sr)):a][::-1],data[b:b+round(.007*sr)]):
            if len(side):side[:]=np.rint(side*np.sin(np.linspace(0,math.pi/2,len(side)))[:,None]**2)
        data[a:b]=0
        if mode=='beep':
            n=min(b-a,round(.42*sr))
            # Match the local speech envelope with a modest, bounded tone.
            near=np.vstack((data[max(0,a-sr):a],data[b:b+sr])).astype(np.float32)
            size=sr//40
            rms=np.sqrt(np.mean(near[:len(near)//size*size].reshape(-1,size,p.nchannels)**2,axis=(1,2))) if len(near)>=size else []
            amplitude=float(np.clip(np.percentile(rms,70)*.93,1550,4300)) if len(rms) else 2600
            wave1=amplitude*np.sin(2*math.pi*HZ*np.arange(n)/sr)
            ramp=np.sin(np.linspace(0,math.pi/2,min(round(.009*sr),n//2)))**2
            if len(ramp):
                wave1[:len(ramp)]*=ramp
                wave1[-len(ramp):]*=ramp[::-1]
            data[a:a+n]=np.rint(wave1)[:,None]
    with wave.open(str(path),'wb') as f:
        f.setparams(p)
        f.writeframes(data.tobytes())

def report(path,picks):
    with open(path,'w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['Clip','Tệp','Chế độ','Từ giây','Đến giây','Lý do','Nghe lại'])
        for pick in picks:
            part=pick.get('studio',{}).get('speech_filter',{})
            for r in part.get('ranges',[]):
                writer.writerow([pick['clip'],pick['filename'],part['mode'],r['start'],r['end'],r['reason'],'Có' if r['review'] else ''])
