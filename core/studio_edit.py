"""Word-aligned editing for the horizontal podcast source. Times are in seconds.
Edits share 30 fps cut points, with exactly 1600 stereo samples per frame.
"""
import csv
import difflib
import json
import math
import re
import subprocess as sp
import wave
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np
import headlines as hd

ROOT=Path(__file__).resolve().parents[1]
FPS=30
SR=48000
SPF=SR//FPS
FEATURES=('cold','zoom','silence','dynamic','ending','score','pace','reframe','speaker')
EMOTION=set("""love hate loved terrified fear afraid worst painful excited funny cried crying laugh laughs laughed sad lonely heart happy scared betrayal embarrassed devastated abandoned abandonment ashamed devastation shock shocked anxious worried angry regret uncomfortable disbelief dream dreams incredible wonderful amazing excited betrayed hurt hurting horrible tears miss hope desperate insecure rejection heartbreak trauma heartbreak anxiety nervous broken horrible killed died death furious alone pain shame afraid devastated stunned crazy hilarious proud screamed surprise stress surprised wrong failing failed problem nightmare vulnerable regret doubt addiction addicted lost devastated depressed""".split())
TENSION=set("""never nobody no can't won't couldn't shouldn't wouldn't don't actually secret problem mistake truth lie lies instead refused disagree wrong always nobody nothing everyone lied impossible anyone ever nobody forced failure fired fault only hate truth quit ruined lost banned afraid shocked risk rejected rejected regret stopped devastating fear unacceptable against fake unfair yet finally blamed doubt biggest weird still left until suddenly changed unexpected almost exactly nobody brutally bad nobody afraid ashamed first last best worst""".split())
DEBATE=set("""should shouldn't agree disagree wrong right truth lie lying fair unfair guilty fault blame choose rather better worse best worst controversial debate relationship love marriage dating partner boundaries relationship honest disagree money AI ai anyone everyone breakup cheating religion political selfish argument toxic responsibility risk impossible""".lower().split())
FILLERS={'um','uh','uhh','uhm','umm','erm','er','ummm','hmm','ahh'}
FOCUS=set('dating dates kiss chemistry attraction attracted height rejection repulsed values betrayal settle sparks character risk heartbreak addicted addiction surprised forgiven parent divorce childhood career childhood friendship family friends believe secret ashamed scared chance dream worth truth lying lonely together success proud loved terrified'.split())
GENERIC=set("""was were there's that's great very think thought feel know it's thing couldn't would should could thing people happened well just like literally sort really mean right doing okay how why never what which going have time much when been very all want wanna this those being first little going only said always then gonna actually everything more maybe came make sure I'm you've you're didn't don't really about with kinda look that because could something kind his from then other still where were know stuff would little part them every things way there that will even always there happen word into does ever here other absolutely haven't remember also someone some now them would""".lower().split())|hd.STOP|FILLERS
END_RE=re.compile(r'[.!?…]["”\x27)]*$')
LEAD_RE=re.compile(r"^(?:and|or|but|so|then|well|yeah|right|like|because|that|this|which|it|i mean|you know|yes|no yeah|okay|also|actually|uh|um)\b",re.I)
CLOSE_RE=re.compile(r"\b(?:realized|turns out|lesson|that's why|finally|ended up|learned|never again|still|that's how|changed|the answer|figured out|after all|now i|looking back|because|anymore)\b",re.I)
NUM=re.compile(r'\b(?:\d[\d.,]*|one word|first time|years? old|million|billion|hundred|the only)\b',re.I)
NAMED=re.compile(r'\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})+\b')
def norm(s):
    return re.sub(r"[^\w']","",s.lower().replace('’',"'"))
def words_of(line):
    return [x for x in (norm(w) for w in line.split()) if x]
def join(ws):
    return ' '.join(w['word'].strip() for w in ws).strip()
def full(w):
    return bool(END_RE.search(w.strip()))
def keyset(line):
    return set(words_of(line))
def clean_end(line):
    return full(line) and not line.rstrip('”"').endswith(('?','...','…')) and not hd.END.search(line.rstrip(' .!"”'))
def numbers(x):
    return bool(NUM.search(x))
def strong_question(t):
    return '?' in t and bool(re.search(r"\b(?:who|why|which|what|when|how|would|should|could|don't you|did you|can you|do you|have you|is it|are you)\b",t,re.I))
def impact(line):
    """Score one potential opening sound bite. No engagement data."""
    keys=keyset(line)
    s=3.6*strong_question(line)+2.3*numbers(line)+2*bool(NAMED.search(line))
    s+=min(5,len(keys&TENSION)*2.3)+min(4,len(keys&EMOTION)*2.6)
    s+=min(2,len(keys-GENERIC)*.57)+1.2*('!' in line)
    s+=1.8*bool(re.search(r"\b(?:no one|first time|my life|in my life|my (?:mom|dad|brother|sister)|behind|found out|got fired|broke up|one word)\b",line,re.I))
    s-=2.8*bool(LEAD_RE.search(line))
    if re.search(r"\b(?:you know|i mean|i think|kind of|sort of|um|uh)\b",line,re.I):s-=3
    if hd.AD.search(line) or len(keys-GENERIC)<1:s-=8
    return s
def score(text,opening='',ending=''):
    parts=re.split(r'(?<=[.?!])\s+',text)
    first=opening or parts[0]
    last=ending or parts[-1]
    tokens=keyset(text)
    em=sorted(EMOTION & tokens)
    de=sorted(DEBATE & tokens)
    # Only the opening words count. Long later questions must not inflate the hook.
    lead=' '.join(first.split()[:9])
    curiosity=round(min(35,max(0,6+2.25*impact(lead)+5*(4<=len(first.split())<=10)-5*(len(first.split())>16))))
    emotion=min(25,5*len(em)+3*bool(set(em)&keyset(first))+2*('!' in text))
    discussion=min(20,3*len(de)+5*strong_question(text)+3*bool(re.search(r"\b(?:but|versus|instead|except|however)\b",text,re.I)))
    close=min(20,7*clean_end(last)+5*bool(CLOSE_RE.search(text[-170:]))+4*numbers(text)+4*bool(NAMED.search(text) or hd.DETAIL.search(text)))
    return dict(total=int(curiosity+emotion+discussion+close),hook=int(curiosity),emotion=int(emotion),
                discussion=int(discussion),story=int(close),emotion_words=em,discussion_words=de)
def shortlist(picks,count):
    for p in picks:
        rating=score(p['text'])
        p['selection_score']=rating['total']
        p['editor_rank']=round(p['predicted_score']+rating['total']*.23,2)
    ordered=sorted(picks,key=lambda x:-x['editor_rank'])
    return ordered[:count]

class Audio:
    def __init__(self,video,start,end):
        self.base=max(0,math.floor((start-2)*FPS))
        data=sp.check_output(['ffmpeg','-v','error','-nostdin','-ss',str(self.base/FPS),'-i',str(video),
             '-t',str(end+2-self.base/FPS),'-vn','-ac','2','-ar',str(SR),'-f','s16le','-'])
        self.pcm=np.frombuffer(data,np.int16).reshape(-1,2)
        self.last=self.base+len(self.pcm)//SPF
        # Maximum channel energy so one quiet mic never hides the other speaker.
        window=SR//100
        signals=self.pcm[:len(self.pcm)//window*window].reshape(-1,window,2).astype(np.float32)/32768
        if len(signals)<60:raise ValueError('Không đủ âm thanh để dựng clip.')
        self.db=10*np.log10(np.maximum(1e-10,np.mean(signals**2,axis=1).max(axis=1)))
        self.loud=float(np.percentile(self.db,85))
        self.floor=float(min(-35,max(-56,self.loud-23)))
    def dbs(self,a,b):
        i=max(0,round(100*(a-self.base/FPS)))
        return self.db[i:max(i+1,round(100*(b-self.base/FPS)))]
    def strength(self,a,b):
        val=self.dbs(a,b)
        return float(np.percentile(val,72)) if len(val) else -100.
    def edge(self,t,lo=-.115,hi=.115):
        best=None
        for n in range(max(self.base,math.ceil((t+lo)*FPS)),min(self.last,math.floor((t+hi)*FPS))+1):
            pos=n/FPS
            strength=self.strength(pos-.022,pos+.022)
            val=max(strength,self.floor-9)+abs(t-pos)*38
            if best is None or val<best[0]:best=(val,n,strength)
        return best[1:] if best else (round(t*FPS),0.)
    def gaps(self):
        quiet=self.db<self.floor
        # Ignore isolated ticks within a pause, never bridge sustained speech.
        quiet=np.convolve(quiet.astype(float),np.ones(7),mode='same')>=6
        pairs=np.flatnonzero(np.diff(np.r_[False,quiet,False].astype(int))).reshape(-1,2)
        return [(self.base/FPS+a/100,self.base/FPS+b/100) for a,b in pairs if b-a>=76]
    def breath(self,t,after,limit):
        # A plosive or sibilant can follow an instant of silence. Require a
        # sustained quiet window and keep a handle after the aligned word.
        if after:
            lo=t+.105;hi=min(t+.46,limit-.026);aim=t+.21
        else:
            lo=max(t-.28,limit+.065);hi=t-.026;aim=t-.07
        hits=[]
        for n in range(max(self.base,math.ceil(lo*FPS)),min(self.last,math.floor(hi*FPS))+1):
            x=n/FPS
            segment=self.dbs(x-.04,x+.052)
            if len(segment)<8:continue
            loudest=float(segment.max())
            if loudest>self.floor+5 or np.median(segment)>self.floor+1:continue
            hits.append((abs(x-aim)+max(0,loudest-self.floor+1)*.009,n))
        return min(hits)[1] if hits else None
    def write(self,path,spans):
        with wave.open(str(path),'wb') as f:
            f.setparams((2,2,SR,0,'NONE','not compressed'))
            for a,b in spans:
                frames=self.pcm[(a-self.base)*SPF:(b-self.base)*SPF].copy()
                assert len(frames)==(b-a)*SPF
                n=min(336,len(frames)//4)
                if n:
                    ramp=np.sin(np.linspace(0,math.pi/2,n))[:,None]**2
                    frames[:n]=(frames[:n]*ramp).round().astype(np.int16)
                    frames[-n:]=(frames[-n:]*ramp[::-1]).round().astype(np.int16)
                f.writeframes(frames.tobytes())
@lru_cache(maxsize=1)
def local_model():
    root=Path.home()/'.cache'/'huggingface'/'hub'
    for size in ['base','small','tiny']:
        for data in sorted((root/('models--Systran--faster-whisper-'+size)/'snapshots').glob('*/model.bin')):
            if not all((data.parent/p).is_file() for p in ['tokenizer.json','config.json']):continue
            try:
                from faster_whisper import WhisperModel
                return WhisperModel(str(data.parent),device='cpu',compute_type='int8',cpu_threads=6,local_files_only=True)
            except (OSError,ImportError,RuntimeError,ValueError):continue
    return None
def speech(audio):
    model=local_model()
    if model is None:return []
    # 3:1 filtered downsampling for word alignment and cross-checking the captions.
    x=audio.pcm.astype(np.float32).mean(axis=1)/32768
    signal=np.convolve(x,np.array([1,2,3,4,3,2,1],np.float32)/16,mode='same')[::3].copy()
    segs,_=model.transcribe(signal,language='en',beam_size=1,word_timestamps=True,
        vad_filter=False,condition_on_previous_text=False)
    return [[w.start+audio.base/FPS,w.end+audio.base/FPS,w.word,w.probability] for seg in segs for w in seg.words or []]
def align(ws,wh):
    """Anchor source words to ASR hits and interpolate only between ordered anchors."""
    if not wh:return 0.
    a=[norm(w['word']) for w in ws]
    b=[norm(w[2]) for w in wh]
    match=difflib.SequenceMatcher(None,a,b,autojunk=False)
    anchors={}
    for i,j,n in match.get_matching_blocks():
        for u in range(n):
            word=ws[i+u]
            st,en,_,p=wh[j+u]
            # A recognizer can stretch a word across several seconds of missing
            # speech. Do not drag it and every subsequent token to the far end.
            if a[i+u] and 0<en-st<=1.5 and abs(st-word['start'])<1.7 and (n>=2 or (p>.83 and len(a[i+u])>3)):
                anchors[i+u]=(max(float(st),float(en)-.95),float(en),float(p))
    rate=len(anchors)/max(1,len(ws))
    if rate<.45:return 0.
    for i,(a,b,p) in anchors.items():
        ws[i].update(start=a,end=b,aligned=True,confidence=p)
    indices=[-1]+list(anchors)+[len(ws)]
    for i,j in zip(indices,indices[1:]):
        if j<=i+1:continue
        left=ws[i]['end'] if i>=0 else ws[0]['start']
        right=ws[j]['start'] if j<len(ws) else ws[-1]['end']
        if right-left<.025*(j-i-1) or right-left>1.25*(j-i-1):
            # Missing words can be transcript stutters. Keep them adjacent to the gap.
            if i<0:left=max(0,right-.14*(j-i-1))
            elif j==len(ws):right=left+.15*(j-i-1)
            elif right-left<.025*(j-i-1):
                continue
        step=(right-left)/(j-i-1)
        for t in range(i+1,j):ws[t].update(start=left+step*(t-i-1),end=left+step*(t-i))
    return round(rate,3)


def repair_pause_anchors(ws,hits,audio):
    """Rescue isolated words whose SRT interpolation straddled a genuine pause."""
    if not hits:return
    gaps=audio.gaps()
    for i,w in enumerate(ws[1:-1],1):
        if w.get('aligned') or w['end']-w['start']<1.1:continue
        left,right=ws[i-1],ws[i+1]
        if not (left.get('aligned') and right.get('aligned')):continue
        options=[(float(a),float(b),float(p)) for a,b,text,p in hits
                 if p>=.72 and norm(text)==norm(w['word']) and 0<b-a<1.
                 and left['end']-.03<=a and b<=right['start']+.03 and abs(w['end']-b)<.2]
        if len(options)!=1:continue
        a,b,p=options[0]
        for lo,hi in gaps:
            if lo<left['end']-.08 or hi-lo<.9 or not a-.12<=hi<=b-.035:continue
            if audio.dbs(lo+.10,hi-.1).max()>audio.floor+3:continue
            start=max(a,float(hi)-.05)
            end=min(b,right['start'])
            if end-start>=.06:
                w.update(start=start,end=end,aligned=True,confidence=p)
            break


def tidy(ws):
    # Preserve ordering even if the recognizer merged a stutter into one word.
    for i in range(1,len(ws)):
        left,right=ws[i-1],ws[i]
        if right['start']<left['end']:
            boundary=max(left['start']+.01,min(left['end'],right['start']))
            left['end']=boundary
            right['start']=boundary
        right['end']=max(right['end'],right['start']+.01)
def sentences(ws):
    start=0
    for i,w in enumerate(ws):
        if full(w['word']) or i==len(ws)-1:
            yield start,i+1
            start=i+1
HOOK_BANDS={
    'shock':(2,4,'Phát ngôn bất ngờ'),
    'debate':(3,5,'Tranh luận'),
    'advice':(3,6,'Kiến thức, lời khuyên'),
    'emotion':(5,7,'Tâm lý, tình cảm'),
    'story':(5,8,'Chuyện cá nhân'),
    'comedy':(6,10,'Hài, tình huống'),
}

def hook_style(line,context='',requested='auto'):
    if requested!='auto':return requested
    s=line.lower().replace('’',"'")
    subject=(s+' '+context.lower()).strip()
    if re.search(r"\b(?:joke|funniest|funny|laugh|hilarious|prank|absurd|ridiculous|comedy|comedian|like an otter|popcorn|punchline)\b",subject):
        return 'comedy'
    if re.search(r"\b(?:fired|arrested|shocked|nobody|never told|terrified|worst|scariest|secret|killed|ruined|nightmare)\b",s):
        return 'shock'
    if re.search(r"\b(?:versus|better|worse|disagree|right or wrong|wrong|hate|actually|instead of|rather than)\b",s) or ('?' in s and re.search(r'\b(?:or|not|against|vs)\b',s)):
        return 'debate'
    if re.search(r"\b(?:how (?:can|to|do|should)|best way|advice|tips?|phrases|ways to|mistakes?|study|research|you should|you need|what do you do)\b",s):
        return 'advice'
    if re.search(r"\b(?:love|regret|girlfriend|boyfriend|dating|date|dates|life partner|miss someone|marriage|honeymoon|heart|relationships?|breakup|anxiety|divorce|insecure|grief|therapy|lonely|confidence|attachment)\b",subject):
        return 'emotion'
    if re.search(r"\b(?:i was|i had|i remember|i used|when i|my first|we were|as a child|my life|growing up|my mom|my mother|my dad|once|one day)\b",s):
        return 'story'
    if '?' in line:
        if re.search(r'\b(?:what was|memories|first time|remember|your impression)\b',s):return 'story'
        return 'debate' if re.match(r"^(?:is|was|why|do you think|would|who|did)\b",s) else 'advice'
    return 'story' if len(line.split())>=14 else 'shock'

def opener_value(line):
    # Evaluate the first beat separately so a long explanation cannot earn
    # the lead just by accumulating more keywords.
    first=' '.join(line.split()[:9])
    tail=' '.join(line.split()[:21])
    return round(max(0,min(35,6+1.6*impact(first)+.65*impact(tail)
                 +3*strong_question(line.split('?')[0]+'?' if '?' in line else '')
                 +3*bool(re.search(r'\b(?:but|instead|until|except|never|not|actually)\b',tail,re.I))
                 +2*bool(4<=len(line.split())<=13))),2)

def duet(first,second,style):
    if not second or second.endswith(('...','…')):return False
    if first.rstrip('”"').endswith('?'):
        return not second.endswith('?') and 2<=len(second.split())<=12
    if style in ('story','comedy','emotion'):
        return bool(re.match(r"^(?:but|then|until|and then|except|suddenly|so i|that's when)\b",second,re.I))
    return False

def initial(ws,context,requested,start):
    groups=list(sentences(ws))
    _,j=groups[0]
    line=join(ws[:j])
    kind=hook_style(line,context,requested)
    lo,hi,_=HOOK_BANDS[kind]
    if len(groups)>1 and ws[j-1]['end']-start/FPS<lo:
        n=groups[1][1]
        response=join(ws[j:n])
        if (ws[n-1]['end']-start/FPS<=hi and ws[j]['start']-ws[j-1]['end']<=.75
                and duet(line,response,kind)):
            j=n
            line=join(ws[:j])
    return line,j,kind

def choose_opening(ws,audio,start,end,forced='',context='',style='auto',avoid=(),bonus=0):
    import speech_filter
    opts=[]
    current,n,original_kind=initial(ws,context,style,start)
    generic=bool(re.match(r"^(?:what does (?:it|that) feel like|how did (?:it|that) (?:go|feel)|what (?:was|is) (?:it|that) like|how about that|what do you mean)\b",current,re.I))
    baseline=max(0,opener_value(current)-(5 if generic else 0))
    groups=list(sentences(ws))
    details=dict(kind=original_kind,first_words=n,original_value=baseline,
                 decision='keep_original',eligible=0)
    if forced and not words_of(forced):raise ValueError('Cần nhập nguyên văn câu mở.')
    strong=not generic and (strong_question(current) or baseline>=17 or impact(current)>=6) and ws[n-1]['end']-start/FPS<=10
    details.update(original=current,feedback=bonus)
    stems={x.rstrip('s') for x in keyset(context)-GENERIC if len(x)>3}
    recurring=Counter(norm(w['word']) for w in ws)
    themes={x for x,num in recurring.items() if num>=3 and x in (FOCUS|EMOTION|DEBATE) and len(x)>=4}
    for pos,(i,j) in enumerate(groups):
        if i<2 and not (forced and i==0):continue
        first=join(ws[i:j])
        kind=hook_style(first,context,style)
        lo_s,hi_s,_=HOOK_BANDS[kind]
        for group_count in (1,2):
            if pos+group_count>len(groups):continue
            k=groups[pos+group_count-1][1]
            if k>=len(ws) or not 3<=k-i<=48:continue
            line=join(ws[i:k])
            keys=words_of(line)
            if forced and keys!=words_of(forced):continue
            if not full(line) or hd.AD.search(line) or line.endswith(('...','…')):continue
            if group_count==2:
                if ws[j]['start']-ws[j-1]['end']>.82:continue
                if not forced and not duet(first,join(ws[j:k]),kind):continue
            left,right=ws[i]['start'],ws[k-1]['end']
            if i==0 and forced:
                if right-start/FPS<=10:
                    details.update(kind=kind,first_words=k,decision='manual_original')
                    return None,details
                continue
            if left<start/FPS+3 or right>end/FPS-3 or right-left>10:continue
            if min(ws[i].get('confidence',0),ws[k-1].get('confidence',0))<.50:continue
            if sum(w.get('confidence',0) for w in ws[i:k])/(k-i)<.71:continue
            if not forced:
                # Keep the resolution and its setup together in the last 30%.
                if right>(start+.70*(end-start))/FPS or first[:1].islower():continue
                if LEAD_RE.search(first) or hd.END.search(line.rstrip(' .?!"')):continue
                if re.match(r'^(?:with|on|in|at|of|to|from|no|yes|what about|he|she|they|these|those|his|her|eventually|however)\b',first,re.I):continue
                if re.search(r"\b(?:you know|i mean|i think|kind of|sort of|talk about that|what do you think|he said|she said|turns out|the answer is|that's why|in the end)\b",line,re.I):continue
                if len(set(keys))<4 or any(a==b for a,b in zip(keys,keys[1:])):continue
                if not stems.intersection(t.rstrip('s') for t in keys) and not themes.intersection(keys):continue
                if speech_filter.rules([w['word'] for w in ws[i:k]]):continue
                if any(left<y and right>x for x,y in avoid):continue
                if re.search(r'\b(?:the like|like the like|i had no so|the uh|um|uh)\b',line,re.I):continue
                # Avoid orphaning an answer. A follow-up that rephrases a
                # previous question may move only if that question remains.
                prev_q=ws[i-1]['word'].rstrip('”" ').endswith('?')
                if prev_q or line.rstrip('”" ').endswith('?'):
                    previous=join(ws[groups[pos-1][0]:i])
                    if not (prev_q and line.rstrip('”" ').endswith('?') and
                            len((keyset(previous)&keyset(line))-GENERIC)>=1):continue
                following=join(ws[k:k+9])
                if re.search(r'\b(?:that energy|that feeling|that idea|as you said|as i said|what you just|what i just|in that case)\b',following,re.I):continue
                if LEAD_RE.search(following) or re.match(r"^(?:he|she|they|his|her|yes|no|exactly|absolutely|that's|which|it's|its|these|those)\b",following,re.I):continue
                if max((ws[z]['start']-ws[z-1]['end'] for z in range(i+1,k)),default=0)>.85:continue
            a=audio.breath(left,False,ws[i-1]['end'])
            b=audio.breath(right,True,ws[k]['start'])
            if a is None or b is None:continue
            duration=(b-a)/FPS
            if not 1.5<=duration<=10:continue
            value=opener_value(line)
            # Prefer the profile band. A complete, strong thought may land
            # slightly earlier, especially when a speaker repeats a question.
            lower=lo_s
            if style=='auto' and value>=19:
                lower=max(2,lo_s-1)
                if strong_question(line) and len(keys)<=10:lower=2
            if not forced and not lower<=duration<=hi_s:continue
            if not forced and value<12:continue
            opts.append(dict(line=line,a=a,b=b,kind=kind,score=value,words=k-i,minimum=lower,
                             merit=value-.45*abs(duration-(lo_s+hi_s)/2)))
    details['eligible']=len(opts)
    details['alternatives']=[dict(line=o['line'],at=round(o['a']/FPS,3),seconds=round((o['b']-o['a'])/FPS,3),value=o['score'])
                             for o in sorted(opts,key=lambda c:-c['merit'])[:2]]
    if not forced and strong:
        details['decision']='strong_original'
        return None,details
    chosen=max(opts,key=lambda c:c['merit'],default=None)
    if not chosen:
        if forced:
            raise ValueError('Cần 1–2 câu liên tiếp khớp nguyên văn, tối đa 10 giây, có mốc từ và khoảng thở đủ an toàn để chuyển.')
        return None,details
    if not forced and chosen['score']+bonus<baseline+2:
        details['decision']='insufficient_gain'
        return None,details
    details.update(kind=chosen['kind'],first_words=chosen['words'],chosen_value=chosen['score'],minimum=chosen['minimum'],
                   decision='manual' if forced else 'stronger_opener')
    return chosen,details

def strongest(ws,audio,start,end,forced='',context=''):
    return choose_opening(ws,audio,start,end,forced,context)[0]
def subtract(spans,a,b):
    result=[]
    for i,j in spans:
        if i>=b or j<=a:result.append((i,j));continue
        if i<a:result.append((i,a))
        if b<j:result.append((b,j))
    return result
def length(spans):return sum(b-a for a,b in spans)
def time_words(ws,spans):
    out=[];time=0
    for idx,(a,b) in enumerate(spans):
        for w in ws:
            middle=(w['start']+w['end'])*FPS/2
            if not a<=middle<b:continue
            st=(time+max(a,w['start']*FPS)-a)/FPS
            en=(time+min(b,w['end']*FPS)-a)/FPS
            # tidy() may leave 10 ms tokens. Subtraction near a large timestamp
            # can make that 9.999... ms. Keep every positive overlap and let
            # the per-section allocator below make it visible.
            if en<=st:continue
            out.append(dict(word=' '+w['word'].strip(),start=round(st,4),end=round(en,4),section=idx,
                            energy=round(w['energy'],1)))
        time+=b-a
    # Bound the karaoke animation even for recognizer tokens lasting <1 frame.
    # Borrow from neighbours inside the same source cut, never across cuts.
    for section,(a,b) in enumerate(spans):
        group=[w for w in out if w['section']==section]
        if not group:continue
        left=length(spans[:section])/FPS
        right=left+(b-a)/FPS
        unit=min(.067,(right-left)/len(group))
        for i,w in enumerate(group):
            maxend=right-unit*(len(group)-1-i)
            st=min(maxend-unit,max(left,w['start']))
            en=min(maxend,max(st+unit,w['end']))
            w.update(start=round(st,4),end=round(en,4),section_end=right)
            left=en
    return out
def keywords(ws,headline):
    tokens=[norm(w['word']) for w in ws]
    seen=Counter(tokens);weights={}
    focus=keyset(headline)-GENERIC
    for i,w in enumerate(ws):
        t=tokens[i]
        if (len(t)<3 and not t.isdigit()) or t in FILLERS or (t in GENERIC and t not in FOCUS|EMOTION):continue
        if t in {"don't","can't","wouldn't","won't","actually","until","first","last","always","ever","everyone","only","instead","anything","anyone","nobody","nothing"}:continue
        val=(t in EMOTION)*4+(t in TENSION)*2.4+(t in DEBATE)*1.4+numbers(t)*3
        if t not in GENERIC:
            val+=2.6*(t in focus)+1.3*(len(t)>6)+1.8*(w['word'].strip()[0].isupper() and i and not full(ws[i-1]['word']))
            val+=.7*min(2,seen[t]-1)+min(2,max(0,w['energy']/4))
        val+=2.7*(t in FOCUS)
        if val>=2.55:weights[t]=max(weights.get(t,0),val)
    return sorted(weights,key=lambda t:-weights[t])[:min(10,max(4,len(ws)//19))]
def emphasis(ws,focus,duration):
    events=[]
    for w in ws:
        k=norm(w['word'])
        peak=(w['start']+w['end'])/2
        if peak<4 or peak>duration-1.4 or k not in focus or len(k)<3:continue
        # Look for vocal emphasis relative to surrounding speech, not just volume.
        nearby=[x['energy'] for x in ws if .15<abs(x['start']-peak)<2 and x['energy']>-20]
        lift=w['energy']-float(np.median(nearby)) if nearby else 0
        val=2.4*(k in EMOTION)+1.4*(k in FOCUS)+.7*(k in TENSION)+1.2+.52*min(5,lift)
        if val<2.65 or w['energy']< -6 or lift<.3:continue
        events.append((val,peak,k))
    result=[]
    for val,t,k in sorted(events,reverse=True):
        if any(abs(e['peak']-t)<9 or e['word']==k for e in result):continue
        result.append(dict(peak=round(t,3),word=k,amount=round(min(.065,.035+.0045*val),4)))
        if len(result)>=min(5,math.ceil(duration/18)):break
    return sorted(result,key=lambda e:e['peak'])
def timeline(ws,audio,pick,enabled,short=False,fixed=False,forced='',style='auto',avoid=(),recognition=()):
    use_v2=pick.get('peggy_version')==2
    if use_v2:
        import peggy_v2
        tone=peggy_v2.profile(join(ws),pick.get('headline',''),style)
    lower,upper=(32*FPS,59*FPS-2) if short else (61*FPS,89*FPS-2)
    pad=0 if fixed else .12
    a=max(audio.base,round((pick['start']-pad)*FPS))
    b=min(audio.last,round((pick['end']+(0 if fixed else .22))*FPS))
    if not fixed and 'ending' in enabled:
        left=audio.breath(ws[0]['start'],False,ws[0]['start']-.35)
        right=audio.breath(ws[-1]['end'],True,ws[-1]['end']+.5)
        if left is not None and abs(a-left)<FPS and lower<=b-left<=upper:
            a=left
        if right is not None and abs(b-right)<FPS and lower<=right-a<=upper:
            b=right
    if not lower<=b-a<=upper:
        raise ValueError(f"Đoạn {pick['clip']} dài {(b-a)/FPS:.2f}s, ngoài giới hạn. Hãy kiểm tra nguồn.")
    base_duration=(b-a)/FPS
    # A transcript cut can start in the last syllable of the previous line.
    # Do not splice that syllable onto the end of a moved cold open.
    lead_trim=0
    if 'silence' in enabled and ws[0].get('confidence',0)>=.85:
        # Remove the silent handle before the first utterance. The short
        # handle can otherwise show a few frames of the preceding camera.
        onset=ws[0]['start']
        safe=math.floor((onset-.065)*FPS)
        if 2<=safe-a<=12 and b-safe>=lower and np.max(audio.dbs(a/FPS,safe/FPS+.03))<audio.floor:
            lead_trim=safe-a
            a=safe
    if 'cold' in enabled and ws[0].get('confidence',0)>=.75:
        onset=ws[0]['start']
        prev=[z for x,z,w,c in recognition if c>=.5 and x<onset-.025 and
              a/FPS+.01<z<=onset+.012 and norm(w)!=norm(ws[0]['word'])]
        if prev and .028<onset-a/FPS<.34 and onset-max(prev)<.14:
            new_start=min(round(onset*FPS),math.floor((onset+.007)*FPS))
            if a<new_start and b-new_start>=lower:
                lead_trim+=new_start-a
                a=new_start
    if use_v2 and 'cold' in enabled and not forced:
        ws_trim=[w for w in ws if a/FPS<=(w['start']+w['end'])/2<b/FPS]
        new_start=peggy_v2.trim_warmup(ws_trim,audio,a,b,lower,pick.get('headline',''),style,avoid)
        warmup=new_start-a
        lead_trim+=warmup
        a=new_start
    else:
        warmup=0
    import editor
    ending='kept'
    ending_review=''
    if 'ending' in enabled:
        candidates=[]
        for i,j in sentences(ws):
            line=join(ws[i:j])
            if not clean_end(line) or (j-i<4 and not editor.PAYOFF.search(line)):continue
            t=ws[j-1]['end']
            if not 0<=b/FPS-t<20:continue
            tail=join(ws[j:])
            change=editor.pivot(line,tail,join(ws[:j])) if tail else False
            if change:
                ending_review='Đổi chủ đề sau %.1fs. '%(t-a/FPS)+('Thiếu thời lượng nếu cắt tại đây.' if t-a/FPS<lower/FPS else 'Kiểm tra khoảng ngắt.')
            if b/FPS-t>=7 and not change:continue
            bonus=3*bool(CLOSE_RE.search(line))+1.5*bool(keyset(line)&EMOTION)
            bonus+=min(2,(ws[j]['start']-t)*4) if j<len(ws) else 2.8
            if tail:
                low=bool(keyset(tail)) and keyset(tail)<=FILLERS|set("thank thanks you right anyway okay so yeah yes exactly totally sure all well i mean absolutely wow mmhmm cool ha".split())
                question=tail.endswith('?') and len(tail.split())<=11 and not re.search(r'[.!]\s',tail)
                promo=bool(re.match(r"^(?:this episode is sponsored|we'll be right back|subscribe to|follow us|use code|thanks for listening)\b",tail,re.I))
                if not low and not promo and not question and not change:continue
                if use_v2 and not (promo or change):
                    if tone=='comedy' and (low or question):continue
                    if question and (tone=='debate' or len(tail.split())>7):continue
                    if editor.PAYOFF.search(line) or CLOSE_RE.search(line):bonus+=2.5
                if change:bonus+=9
                bonus+=4*low+3*tail.endswith('?')+5*bool(hd.AD.search(tail))
            cap=min(b/FPS+.026,ws[j]['start'] if j<len(ws) else t+.48)
            p=audio.breath(t,True,cap)
            if p is None or p-a<lower or p>b:continue
            candidates.append((bonus-.12*(b/FPS-t),p,line,change))
        if candidates:
            _,stop,_,changed=max(candidates)
            if b-stop>2:
                b=stop
                ending='topic' if changed else 'sentence'
                if changed:ending_review=''
    pool=[w for w in ws if a/FPS<=(w['start']+w['end'])/2<b/FPS]
    if not pool:raise ValueError('Thiếu mốc lời thoại trong đoạn đã chọn.')
    if use_v2 and 'cold' in enabled and not forced:
        hook,opening=peggy_v2.required(pool,audio,a,b,pick.get('headline',''),style,avoid,pick.get('opening_bonus',0))
    elif 'cold' in enabled:
        hook,opening=choose_opening(pool,audio,a,b,forced,pick.get('headline','')+' '+pick.get('video_title',''),style,avoid,pick.get('opening_bonus',0))
    else:
        hook=None
        opening=dict(kind='off',decision='off',first_words=next(sentences(pool))[1])
    if use_v2:
        if not hook or not (a<hook['a']<hook['b']<b and 2*FPS<=hook['b']-hook['a']<=10*FPS):
            raise ValueError('Peggy V2 cần Cold Open 2–10 giây lấy từ phía sau. Hãy chọn đoạn khác.')
        import speech_filter
        if (speech_filter.rules(hook['line'].split()) or
                any(hook['a']/FPS<y and hook['b']/FPS>x for x,y in avoid)):
            raise ValueError('Cold Open trùng mốc lọc âm. Hãy chọn câu khác.')
    decision=opening['decision']
    kind=opening['kind']
    if kind!='off':
        lo,hi,label=HOOK_BANDS[kind]
        if use_v2 and not forced:lo,hi=peggy_v2.WINDOWS[kind]
        opening.update(target=[lo,hi],label=label)
    bound=pool[opening['first_words']-1]['end']
    cuts=[]
    if 'silence' in enabled:
        for s,e in audio.gaps():
            s=max(a/FPS,s);e=min(b/FPS,e)
            if e-s<.76:continue
            x,y=math.ceil((s+.21)*FPS),math.floor((e-.21)*FPS)
            if x-a<6 or b-y<6 or y-x<6:continue
            if any(x/FPS<=(w['start']+w['end'])/2<y/FPS for w in pool):continue
            if audio.dbs(x/FPS-.04,y/FPS+.04).max()>audio.floor+3:continue
            cuts.append((x,y,'pause'))
        for i,w in enumerate(pool[1:-1],1):
            if 'fillers' not in enabled:break
            key=norm(w['word'])
            repeat=(key in {'i','the','so','you','it','we','a','and','to','but','my'} and key==norm(pool[i+1]['word']))
            if not (key in FILLERS or repeat) or not w.get('aligned') or w.get('confidence',0)<.60:continue
            if not .08<=w['end']-w['start']<=.80:continue
            x,d0=audio.edge(w['start'],-.09,.02)
            y,d1=audio.edge(w['end'],-.02,.09)
            if x/FPS<pool[i-1]['end']-.015 or y/FPS>pool[i+1]['start']+.015:continue
            if max(d0,d1)<=audio.floor+6 and y-x>=4:
                cuts.append((x,y,'repeat' if repeat else 'filler'))
    spans=[(a,b)];removed=[]
    for x,y,reason in sorted(cuts,key=lambda c:c[0]-c[1]):
        if hook and x<hook['b']+12 and y>hook['a']-12:continue
        if not hook and 'cold' in enabled and x/FPS<min(bound,a/FPS+10):continue
        if not any(i+8<=x<y<=j-8 for i,j in spans):continue
        trial=subtract(spans,x,y)
        if length(trial)<lower or len(trial)>11:continue
        spans=trial
        removed.append(dict(source_start=round(x/FPS,3),source_end=round(y/FPS,3),reason=reason))
    mode='original' if 'cold' in enabled else 'off'
    opening_spans=1
    if hook:
        start=(hook['a'],hook['b'])
        lead=[start]
        tail=subtract(spans,*start)
        if use_v2:
            # Tighten only verified silence inside the teaser. Its source is
            # removed in full from the body, including the dropped pauses.
            for x,y,reason in sorted(cuts,key=lambda c:c[0]-c[1]):
                if reason!='pause' or not any(i+9<=x<y<=j-9 for i,j in lead):continue
                if y-x<10 or length(lead)+length(tail)-(y-x)<lower:continue
                if length(lead)-(y-x)<2*FPS or len(lead)>=3:continue
                if any(w['start']<y/FPS and w['end']>x/FPS for w in pool):continue
                lead=subtract(lead,x,y)
                removed.append(dict(source_start=x/FPS,source_end=y/FPS,reason='pause'))
        opening_spans=len(lead)
        spans=lead+tail
        mode='move'
    assert lower<=length(spans)<=upper
    edited=time_words(pool,spans)
    if all(r['reason']=='pause' for r in removed) and len(edited)!=len(pool):
        raise ValueError("Thiếu từ khi ghép phụ đề "+pick['clip']+". Dừng để kiểm tra mốc nguồn.")
    if len(edited)<5:raise ValueError('Không đủ từ để dựng phụ đề.')
    groups=[join(edited[i:j]) for i,j in sentences(edited)]
    duration=length(spans)/FPS
    intro=hook['line'] if mode=='move' else join(edited[:opening['first_words']])
    opening_time=length(spans[:opening_spans])/FPS if hook else max(0,bound-a/FPS)
    if use_v2:
        if join([w for w in edited if w['section']<opening_spans])!=intro:
            raise ValueError('Lời mở không khớp đoạn nguồn. Hãy kiểm tra mốc cắt.')
        opening.update(source_frames=list(start),sections=opening_spans,required=True)
    if mode=='off' or opening_time>10:opening_time=0
    keys=keywords(edited,pick.get('headline',''))
    result=dict(source_seconds=round(base_duration,3),seconds=round(duration,3),
        fps=FPS,spans=spans,removed=removed,trim=ending,lead_trim_frames=lead_trim,
        cold_open=mode,opening=intro,opening_decision=decision,opening_seconds=round(opening_time,4),opening_profile=opening,
        closing=groups[-1],ending_review=ending_review,keywords=keys if 'dynamic' in enabled else [],
        zoom_candidates=emphasis(edited,keys,duration) if 'zoom' in enabled else [],
        score=score(join(edited),intro,groups[-1]) if 'score' in enabled else None)
    if use_v2:
        result['peggy_version']=2
        result['warmup_frames']=warmup
        if warmup and mode=='original':result['opening_decision']='trim_intro'
        result['editorial']=peggy_v2.structure(join(edited),pick.get('headline',''))
        result['editorial']['kind']=kind if kind!='off' else tone
        limit=2 if tone in ('emotion','comedy','story') else 3
        events=sorted(result['zoom_candidates'],key=lambda row:-row['amount'])[:limit]
        for event in events:
            event['amount']=min(event['amount'],.035 if tone in ('emotion','story') else .045)
        result['zoom_candidates']=sorted(events,key=lambda row:row['peak'])
    return result,edited


def get_source(code,root):
    d=root/code
    listing=hd.load_csv(ROOT/'headlines-240.csv')
    if code not in listing or not re.fullmatch(r'K\d\d-[1-6]',code):raise ValueError('Mã không có trong bảng 240 clip.')
    video=(d/'source.mp4').resolve()
    if not all((d/f).is_file() for f in ['plan.json','info.json','words.json','lines.json','source.mp4']):
        raise ValueError('Thiếu nguồn dựng của '+code+' trong '+str(d)+'. Dùng --library-root để chọn thư mục Nine gốc.')
    def read(name):return json.loads((d/(name+'.json')).read_text(encoding='utf8'))
    plan=read('plan')
    start=plan['start']-read('info')['offset']
    if plan['k']!=code or start<-.05:raise ValueError('Mốc nguồn không khớp '+code)
    ws=[]
    for a,b,text in read('lines'):
        tokens=text.split()
        for i,token in enumerate(tokens):
            if not norm(token):continue
            ws.append(dict(word=' '+token,start=start+a+(b-a)*i/len(tokens),end=start+a+(b-a)*(i+1)/len(tokens)))
    entry=listing[code]
    pick=dict(clip=code,start=start,end=start+plan['dur'],text=join(ws),source_id=entry['source_id'])
    return video,ws,pick,read('words')
def prepare(video,words,pick,enabled,short=False,cached=None,forced='',use_asr=True,recognition=None,style='auto'):
    audio=Audio(video,pick['start'],pick['end'])
    ws=[dict(w) for w in words if w['end']>pick['start']+.001 and w['start']<pick['end']-.001 and norm(w['word'])]
    if not ws:raise ValueError('Thiếu các mốc từ.')
    hits=cached if cached is not None else (speech(audio) if use_asr else [])
    if recognition is not None:recognition.extend(hits)
    ratio=align(ws,hits)
    tidy(ws)
    repair_pause_anchors(ws,hits,audio)
    for w in ws:
        w['energy']=audio.strength(w['start'],w['end'])-audio.loud
    import speech_filter
    avoid=[(hits[i][0],hits[i][1]) for i in speech_filter.rules([w[2] for w in hits])]
    if pick.get('original_clip'):
        reviewed=ROOT/'moc-duyet.json'
        if reviewed.is_file():
            avoid.extend((r['start'],r['end']) for r in json.loads(reviewed.read_text('utf-8-sig')).get(pick['source_id'],[]))
    import history
    avoid.extend((r['start'],r['end']) for r in history.corrections(pick))
    plan,edited=timeline(ws,audio,pick,enabled,short,cached is not None and not pick.get('auto_bounds'),forced,style,avoid,hits)
    plan.update(aligned=ratio,timing=('cached' if cached is not None else 'whisper') if ratio else 'srt',
                features=sorted(enabled))
    pick['studio']=plan
    return audio,edited


def audit_cues(pick,edited,blocks):
    plan=pick['studio']
    spans=sorted(plan['spans'])
    if any(b>c for (_,b),(c,_) in zip(spans,spans[1:])):
        raise ValueError('Lặp hình tại điểm nối '+pick['clip'])
    if not blocks or join(edited)!=join([w for block in blocks for w in block]):
        raise ValueError('Phụ đề thiếu từ hoặc sai thứ tự ở '+pick['clip'])
    previous=0
    durations=[]
    for group in blocks:
        start,end=group[0]['start'],group[-1]['end']
        starts=[w['start'] for w in group]+[end]
        if (start<previous or end>plan['seconds']+.001 or
                any(round(x*100)>=round(y*100) for x,y in zip(starts,starts[1:]))):
            raise ValueError('Mốc phụ đề không hợp lệ ở '+pick['clip'])
        previous=end
        durations.append(end-start)
    # Literal term overlap is a review aid, not a semantic match or a view prediction.
    def stem(s):
        return re.sub(r"(?:'s|s)$",'',norm(s))
    cues={stem(x) for x in keyset(pick['headline'])-GENERIC if len(x)>=4 or x in ('ai','cgi') or x.isdigit()}
    hit=next((w for w in edited if stem(w['word']) in cues),None)
    notes=[]
    if plan['aligned']<.8:notes.append('Nghe lại phụ đề')
    if min(durations)<.25:notes.append('Cụm chữ dưới 0,25 giây')
    if plan['cold_open']=='move':notes.append('Xem điểm nối câu mở')
    if not clean_end(plan['closing']):notes.append('Nghe câu kết')
    if cues and (not hit or hit['start']>10):
        notes.append('Đối chiếu headline với lời mở')
    plan.update(first_three_seconds=join([w for w in edited if w['start']<3]),
                headline_word=hit['word'].strip() if hit else '',
                headline_time=round(hit['start'],3) if hit else None,
                cues=len(blocks),min_cue_ms=round(1000*min(durations)),review=notes)
def zooms(plan,scenes):
    times=sorted(scenes)
    events=[]
    for peak in plan['zoom_candidates']:
        t=peak['peak']
        i=max(j for j,frame in enumerate(times) if frame<=t*FPS)
        points=scenes[times[i]]
        if len(points)!=1 or not 35<points[0][2]<145:continue
        a=max(times[i]/FPS,t-.82)
        b=min(times[i+1]/FPS if i+1<len(times) else plan['seconds'],t+1.16)
        if t-a<.34 or b-t<.38:continue
        events.append(dict(**peak,start=round(a,3),end=round(b,3)))
    plan['zooms']=events
    return events
def zoom_at(t,events):
    for e in events:
        if e['start']<t<e['end']:
            peak=e['peak']
            v=(t-e['start'])/(peak-e['start']) if t<peak else (e['end']-t)/(e['end']-peak)
            return 1+e['amount']*v*v*(3-2*v)
    return 1.
def reports(batch,picks):
    path=batch/'Diem va nhip cat.csv'
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        wr=csv.writer(stream)
        wr.writerow(['Mã','Tên video','Tổng /100','Mở đầu /35','Cảm xúc /25','Thảo luận /20','Câu chuyện /20','Kiểu mở','Câu mở','Giây mở','Câu chốt','Giây sau dựng','Lần rút ngắn','Zoom đã dựng','Từ nhấn','Mốc từ','File','Mã nguồn cũ','Vị trí A–Z','Trạng thái','Lời 3 giây đầu','Headline','Từ trùng','Giây trùng đầu','Cụm ngắn nhất (ms)','Cần xem lại'])
        for p in picks:
            if 'studio' not in p:continue
            e=p['studio'];r=e['score'] or {}
            notes=list(e.get('review',[]))
            if p.get('layout',{}).get('check_position'):notes.append('Vị trí headline')
            wr.writerow([p['clip'],p['video_title'],*[r.get(k,'') for k in ['total','hook','emotion','discussion','story']],e['cold_open'],e['opening'],e['opening_seconds'],e['closing'],e['seconds'],len(e['removed']),len(e['zooms']) if 'zooms' in e else '',', '.join(e['keywords']),e['timing'],p.get('output',''),
                         p.get('original_clip',''),p.get('desktop_order',''),('Đã đăng' if p['posted'] else 'Chưa đăng') if 'posted' in p else '',
                         e['first_three_seconds'],p['headline'],e['headline_word'],e['headline_time'],e['min_cue_ms'],' · '.join(notes)])
