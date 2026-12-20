"""Editorial choices for English conversation, with 30 fps source boundaries.

The profile windows are working hypotheses, not audience retention estimates.
Only complete, supported sentences can be moved. No synthetic reactions or audio.
"""
import math
import re
from collections import Counter

import numpy as np

import editor
import headlines as hd
import speech_filter
import studio_edit as st

WINDOWS = {'shock':(2,4),'debate':(2,4),'advice':(3,6),
           'emotion':(4,7),'story':(4,8),'comedy':(2,5)}
TURN = re.compile(r"\b(?:but|until|yet|instead|unless|except|never|however|actually|even though|turns out|ended up|realized|only then|the problem|doesn.t mean|what if|at first|rather than|finally)\b",re.I)
TELL = re.compile(r"\b(?:the reason|the truth|the hardest|the only|the first|the last|the weirdest|what happens|you can.t|doesn.t mean|if you|when (?:you|someone|i)|what if|you.re not|no one|nobody|everybody|afraid|lost|abandon\w*|died|cry|cried|broke|alone|marriage|love|hurt|wrong|money|price|quit|mistake|secret|fear|scared|confuse|imagine|honest|admit|enough|unfair|lie|lying)\b",re.I)
FILL = re.compile(r"^(?:oh|okay|ok|yeah|right|yes|no|well|sure|wow|uh|um|hmm|absolutely|exactly|all right|thank you|of course|i know|i mean|you know|that's right|that's true|that's it)[.?!, ]*$",re.I)
DEPEND = re.compile(r"^(?:and|but|or|so|because|like|which|then|yet|also|yeah|okay|yes|no|what about|of course|you know|i mean|he|she|his|her|they|them|these|those|it|its|that's|that|this|therefore|as i said|as you|my answer)\b",re.I)
TRAIL = re.compile(r"^(?:that.s (?:why|what|how)|this (?:is|was)|so (?:that|it)|it (?:means|was)|yes|no|exactly|he|she|they|but (?:he|she|it)|which|because|as you|you just|in other words|and then|and so|the (?:first|second|other)|what you just)\b",re.I)
SOFT = re.compile(r"^(?:what (?:do you|are we) (?:think|mean|talking)|how (?:was|is|did) (?:that|it)|can (?:i|we) (?:just|go|talk)|do you think (?:it|that)|i (?:think|guess|don't know)|let me|tell (?:me|us)|can you (?:just|talk)|i want to (?:talk|ask)|where do we start|what was (?:it|that))\b",re.I)
END = re.compile(r"(?:that's why|in the end|lesson|answer is|the solution|in conclusion|long story short|finally|what i learned|what happened next was)\b",re.I)
CONFLICT = re.compile(r"\b(?:disagree|shouldn.t|unfair|objection|controvers\w*|against|argument|debat\w*|you said|you.re wrong|either|versus|double standard|prove)\b",re.I)
HEART = re.compile(r"\b(?:parents?|family|loved|grief|griev\w*|divorce|abandon\w*|breakup|anxiet\w*|griev\w*|relationship|broken|life partner|loss|childhood|lonely|afraid|sadness|marriage|feelings?|tears|hurt|heal\w*|vulnerable|disappear\w*|dating|fear)\b",re.I)
GUIDE = re.compile(r"\b(?:research|experiments?|science|example|studies|study|brains?|techniqu\w*|body|muscles?|practice|habits?|physic\w*|psycholog\w*|meditation|learn|framework|advice|strategy|exercise|how to|training|breath\w*|how (?:do|can|should) (?:i|we|you))\b",re.I)
JOKE = re.compile(r"\b(?:joke|funniest|funny|laugh\w*|ridiculous|prank|punchline|comedy|hilarious|absurd|embarrass\w*|roast\w*|hysteric\w*|impression)\b",re.I)
SHOCK = re.compile(r"\b(?:shocked|arrested|fired|never told|terrifying|nightmare|worst|secret|first time ever|bankrupt|flatlining)\b",re.I)
NARRATE = re.compile(r"\b(?:i remember|i was|my first|we were|i had|we had|years? (?:old|ago)|one day|when i|my dad|my mom|my mum|my mother|my father|as a child|growing up)\b",re.I)

def profile(text, context='', requested='auto'):
    if requested in WINDOWS:
        return requested
    s=(context+' '+text).lower().replace('’',"'")
    signals=[(len(set(m.lower() for m in rx.findall(s))),k) for rx,k in
             ((CONFLICT,'debate'),(JOKE,'comedy'),(HEART,'emotion'),(GUIDE,'advice'),(NARRATE,'story'),(SHOCK,'shock'))]
    if re.search(r"\b(?:how (?:do|can|should) (?:i|we|you)|advice|how to)\b",s) and (GUIDE.search(s) or 'habit' in s):
        if not HEART.search(s) or 'habit' in s:return 'advice'
    score,k=max(signals,key=lambda t:t[0])
    if score:
        return k
    return st.hook_style(text[:110],context)

def value(line, focus, kind):
    """Do not reward a question unless it contains a premise."""
    words=st.words_of(line)
    terms=editor.terms(line)
    if not words or FILL.match(line) or hd.AD.search(line):return -12.
    anchor=min(3,len(terms & focus))
    detail=bool(st.numbers(line) or hd.DETAIL.search(line))
    score=(1.7*anchor+min(4,len(terms))+3*bool(TURN.search(line))+3*bool(TELL.search(line))
          +2*detail+1.8*bool(4<=len(words)<=16)
          +2*bool('?' in line and len(terms)>=3)
          -6*bool(SOFT.search(line))-5*bool(DEPEND.search(line))
          -4*bool(re.search(r'\b(?:it|that|they|him|this|he|she|those)\b',line,re.I) and not anchor and len(terms)<=2)
          -4*bool(len(words)<4 or len(words)>28))
    rx={'comedy':JOKE,'advice':GUIDE,'debate':CONFLICT,'emotion':HEART,'story':NARRATE,'shock':SHOCK}
    if re.match(r"^(?:the first question|i want to read|unfortunately,? i|is it (?:sitting|calling)|i wasn't|who is this|how are you|this is the story)\b",line,re.I):
        score-=6
    if re.match(r"^(?:how do you|why does|how can you|what would|how would)\b",line,re.I) and len(terms)>=2:
        score+=3
    if re.search(r"\b(?:even though|not|against|after|instead|never|without)\b",line,re.I):score+=2
    return round(score+2.5*bool(rx[kind].search(line)),2)

def structure(text, context=''):
    lines=[s.strip() for s in re.split(r'(?<=[.?!])\s+',text.strip()) if s.strip()]
    if not lines:return dict(kind='story',adjustment=-5,turn=False,finish=False)
    k=profile(text,context)
    n=len(lines)
    mid=' '.join(lines[1:max(2,n-1)])
    turn=bool(TURN.search(mid) or (k=='comedy' and JOKE.search(mid)))
    bottom=' '.join(lines[-2:])
    first=editor.terms(' '.join(lines[:2]))
    finish=bool(st.clean_end(lines[-1]) and
        (first.intersection(editor.terms(bottom)) or editor.PAYOFF.search(bottom) or
         (k=='comedy' and (JOKE.search(bottom) or '!' in bottom))))
    adjustment=3*turn+4*finish-4*bool(SOFT.search(lines[0]) or FILL.match(lines[0]))-4*bool(hd.AD.search(bottom))
    return dict(kind=k,adjustment=adjustment,turn=turn,finish=finish)

def seam(audio,left,right,before=True):
    """Search a quiet inter-word valley. Never cut through an aligned word."""
    if right-left<.078:return None
    candidates=[]
    for frame in range(math.ceil((left+.038)*30),math.floor((right-.032)*30)+1):
        t=frame/30
        db=audio.dbs(t-.032,t+.032)
        if len(db)<5 or max(db)>audio.floor+9 or np.median(db)>audio.floor+4:continue
        target=right-.095 if before else left+.14
        candidates.append((abs(t-target)+.005*max(0,float(max(db))-audio.floor),frame))
    return min(candidates)[1] if candidates else None

def choose(ws,audio,start,end,context,requested,avoid,bonus):
    text=st.join(ws);kind=profile(text,context,requested)
    lo,hi=WINDOWS[kind]
    groups=list(st.sentences(ws))
    first=groups[0][1]
    if len(groups)>1 and ws[first-1]['end']-start/30<lo:
        nxt=groups[1][1]
        if (ws[nxt-1]['end']-start/30<=hi and ws[first]['start']-ws[first-1]['end']<.66
                and (st.duet(st.join(ws[:first]),st.join(ws[first:nxt]),kind) or first<=3)):
            first=nxt
    original=st.join(ws[:first])
    terms=Counter(t for i,j in groups for t in editor.terms(st.join(ws[i:j])))
    focus=editor.terms(context)|{w for w,c in terms.items() if c>=2}
    baseline=value(original,focus,kind)
    if ws[first-1]['end']-start/30>hi+1:baseline-=2.5
    opts=[]
    details=dict(kind=kind,first_words=first,original=original,original_value=baseline,feedback=bonus,
                 decision='keep_original',eligible=0,alternatives=[],profile_version=2)
    for pos,(i,j) in enumerate(groups[1:-2],1):
        left=ws[i]['start']
        if left>start/30+.68*(end-start)/30:break
        if left<start/30+2:continue
        prev=st.join(ws[groups[pos-1][0]:i])
        for length in (1,2):
            k=groups[pos+length-1][1]
            if k>=len(ws) or k-i<4 or k-i>29:continue
            line=st.join(ws[i:k]); right=ws[k-1]['end']
            if right>(start+.70*(end-start))/30:continue
            if length==2 and not st.duet(st.join(ws[i:j]),st.join(ws[j:k]),kind):continue
            if not st.full(line) or line.endswith(('...','…')) or line[0].islower():continue
            if hd.AD.search(line) or hd.END.search(line.rstrip(' .?!"')) or END.search(line):continue
            if SOFT.match(line) or DEPEND.match(line) or re.search(r'\b(?:as i|you know|i mean|um|uh|what you said)\b',line,re.I):continue
            if re.search(r'\b(\w+)\b[, ]+\1\b',line,re.I) or not editor.terms(line):continue
            following=st.join(ws[k:k+10])
            reformulation=(prev.rstrip('"”').endswith('?') and line.rstrip('"”').endswith('?') and
                (bool(editor.terms(prev)&editor.terms(line)) or
                 (prev.lower().startswith('how ') and line.lower().startswith('how ') and len(prev.split())<=7)))
            if TRAIL.search(following) and not (reformulation and re.match(r"^(?:this|that) is a (?:good|great|fair) question",following,re.I)):continue
            if prev.rstrip('"”').endswith('?') and not reformulation:continue
            if line.rstrip('"”').endswith('?') and length==1 and not reformulation:continue
            if not editor.terms(line)&focus and not (TELL.search(line) and TURN.search(line)):continue
            if min(ws[i].get('confidence',0),ws[k-1].get('confidence',0))<.47:continue
            prob=sum(w.get('confidence',0) for w in ws[i:k])/(k-i)
            if prob<.70 or max(ws[n]['start']-ws[n-1]['end'] for n in range(i+1,k))>.83:continue
            if speech_filter.rules([w['word'] for w in ws[i:k]]):continue
            a=seam(audio,ws[i-1]['end'],left);b=seam(audio,right,ws[k]['start'],False)
            if a is None or b is None or a<=start+40 or b>=end-90:continue
            if left-a/30>.26 or b/30-right>.43:continue
            if any(a/30-.12<y and b/30+.12>x for x,y in avoid):continue
            seconds=(b-a)/30
            minimum=max(2.,lo-.75)
            if not minimum<=seconds<=hi+.22:continue
            val=value(line,focus,kind)
            merit=val+.6*prob-.4*abs(seconds-(lo+hi)/2)
            opts.append(dict(line=line,a=a,b=b,kind=kind,score=val,words=k-i,minimum=minimum,merit=merit))
    opts.sort(key=lambda x:-x['merit'])
    details['eligible']=len(opts)
    details['alternatives']=[dict(line=o['line'],at=round(o['a']/30,3),seconds=round((o['b']-o['a'])/30,3),value=o['score']) for o in opts[:3]]
    winner=opts[0] if opts else None
    if not winner or winner['score']<8.0 or winner['merit']+min(2,bonus)<baseline+2.25:
        if baseline>=11:details['decision']='strong_original'
        elif winner:details['decision']='insufficient_gain'
        return None,details
    details.update(decision='stronger_opener',first_words=winner['words'],chosen_value=winner['score'],minimum=winner['minimum'])
    return winner,details

class NoColdOpen(ValueError):
    """No safe reordering. Try a different excerpt rather than duplicating audio."""


def boundary(audio, left, right, before):
    """Whisper often assigns the same timestamp to both sides of a pause.
    Refine that estimate using an actual quiet valley between the word centres.
    """
    lo,hi=left['end'],right['start']
    p=seam(audio,lo,hi,before)
    if p is not None:
        return p,True
    low=max((left['start']+lo)/2+.025,lo-.14,hi-.29 if before else lo-.14)
    high=min((hi+right['end'])/2-.025,hi+.14,lo+.32 if not before else hi+.14)
    target=hi-.07 if before else lo+.10
    valleys=[]
    for frame in range(math.ceil(low*30),math.floor(high*30)+1):
        t=frame/30
        db=audio.dbs(t-.021,t+.021)
        if len(db)<4 or max(db)>audio.floor+12 or np.median(db)>audio.floor+7:continue
        valleys.append((abs(t-target)+.006*max(0,float(max(db))-audio.floor),frame))
    return (min(valleys)[1],False) if valleys else (None,False)


def required(ws,audio,start,end,context,requested,avoid,bonus):
    """Prefer the original V2 shortlist, then widen the duration and topic
    match. Never turn the first line or a copy of it into a fake teaser.
    """
    winner,details=choose(ws,audio,start,end,context,requested,avoid,bonus)
    if winner and st.words_of(winner['line'])!=st.words_of(details['original']):
        return winner,details
    groups=list(st.sentences(ws))
    kind=details['kind']
    lo,hi=WINDOWS[kind]
    freq=Counter(t for i,j in groups for t in editor.terms(st.join(ws[i:j])))
    focus=editor.terms(context)|{w for w,c in freq.items() if c>=2}
    transcript_only=not any('confidence' in w for w in ws)
    opts=[]
    for pos,(i,j) in enumerate(groups[1:-1],1):
        if ws[i]['start']<start/30+1.6:continue
        previous=st.join(ws[groups[pos-1][0]:i])
        first=st.join(ws[i:j])
        if previous.rstrip('”"').endswith('?') and not first.rstrip('”"').endswith('?'):continue
        if first[0].islower() or re.match(r"^(?:talk about\.|especially if |was |were |has |had |am |is |have )",first,re.I):continue
        for n in (1,2):
            if pos+n>=len(groups):continue
            k=groups[pos+n-1][1]
            if not 4<=k-i<=39:continue
            line=st.join(ws[i:k])
            question=first.rstrip('”"').endswith('?')
            quoted=bool(re.search(r"\b(?:asked|says?|said|(?:they|people) were like|everybody's like)\b",first,re.I))
            if n==2:
                second=st.join(ws[j:k])
                if FILL.fullmatch(first) or ws[j]['start']-ws[j-1]['end']>1.1:continue
                if not question and not (editor.terms(first)&editor.terms(second) or
                       re.match(r"^(?:but|instead|until|except|suddenly|that's when|he|she|they|it|this|that|and then)\b",second,re.I)):
                    continue
            if (line.rstrip('”"').endswith('?') and not quoted) or not st.full(line) or line.endswith(('...','…')):continue
            if st.words_of(first)==st.words_of(st.join(ws[:groups[0][1]])):continue
            if hd.AD.search(line) or hd.END.search(line.rstrip(' .?!"')) or END.search(line):continue
            if FILL.match(line) or SOFT.match(line) or not editor.terms(line):continue
            if re.match(r'^(?:because|which|until then|as you said|your question|yeah|okay|um|uh|and then)\b',line,re.I) and not quoted:continue
            if re.search(r'\b(?:what you said|um|uh|subscribe|promo code)\b',line,re.I):continue
            if speech_filter.rules([w['word'] for w in ws[i:k]]):continue
            if not 1.5<=ws[k-1]['end']-ws[i]['start']<=10.2:continue
            if max(ws[z]['start']-ws[z-1]['end'] for z in range(i+1,k))>1.55:continue
            prob=sum(w.get('confidence',0) for w in ws[i:k])/(k-i)
            if not transcript_only and (prob<.52 or not all(any(w.get('confidence',0)>=.5 for w in part)
                                  for part in (ws[i:i+2],ws[k-2:k]))):continue
            a,clean_in=boundary(audio,ws[i-1],ws[i],True)
            b,clean_out=boundary(audio,ws[k-1],ws[k],False)
            if a is None or b is None or a<=start+40 or b>=end-90:continue
            if transcript_only and not (clean_in and clean_out):continue
            if b>start+.9*(end-start) or not 60<=b-a<=300:continue
            if any(a/30-.12<y and b/30+.12>x for x,y in avoid):continue
            if ws[i]['start']-a/30>.34 or b/30-ws[k-1]['end']>.45:continue
            seconds=(b-a)/30
            following=st.join(ws[k:k+10])
            if re.match(r'^(?:what you just|as you said|that.s why|exactly[.!]|in other words)\b',following,re.I):continue
            score=value(line,focus,kind)+.65*st.impact(line)
            if quoted and question:score+=4
            if st.numbers(line) or st.NAMED.search(line):score+=2
            if re.match(r"^(?:and|but|so) ",line,re.I) and len(editor.terms(line))>=3:score+=1
            if n==2 and question:score+=1.5
            if re.search(r"\b(\w+),?\s+\1\b",line,re.I):score-=3
            if score<3.5:continue
            merit=(score+prob+1.1*(clean_in+clean_out)-.55*abs(seconds-(lo+hi)/2)
                 -2*(n==2 and not st.duet(first,st.join(ws[j:k]),kind))
                 -2*bool(TRAIL.search(following))-2.5*(b>start+.7*(end-start))
                 -3*bool(re.search(r'\b(?:i mean|you know|kind of|like like)\b',line,re.I)))
            opts.append(dict(line=line,a=a,b=b,kind=kind,score=round(score,2),words=k-i,
                             minimum=2.,merit=merit,clean_edges=int(clean_in)+int(clean_out)))
    if not opts:
        raise NoColdOpen('Không có Cold Open trọn câu 2–10 giây với điểm ngắt an toàn. Cần chọn đoạn khác.')
    opts.sort(key=lambda x:-x['merit'])
    winner=opts[0]
    details.update(decision='required_opener',first_words=winner['words'],minimum=2.,
                   chosen_value=winner['score'],eligible=len(opts),clean_edges=winner['clean_edges'],
                   alternatives=[dict(line=o['line'],at=round(o['a']/30,3),
                                 seconds=round((o['b']-o['a'])/30,3),value=o['score']) for o in opts[:3]])
    return winner,details


def trim_warmup(ws,audio,a,b,minimum,context,style,avoid):
    """A vague lead can be dropped only at a quiet boundary before a complete thought."""
    groups=list(st.sentences(ws))
    if len(groups)<4:return a
    first=st.join(ws[:groups[0][1]])
    preface=bool(re.match(r"^(?:i (?:just )?want to read|let me read|we're back|welcome back|let's get started|before we start)\b",first,re.I))
    weak=preface or FILL.match(first) or SOFT.match(first) or re.match(r"^(?:is it \w+ing |what were we |what about that|how about that|all right[, ])",first,re.I)
    if not weak:return a
    focus=editor.terms(context)
    kind=profile(st.join(ws),context,style)
    options=[]
    for i,j in groups[1:5]:
        line=st.join(ws[i:j])
        if ws[i]['start']-a/30>9:break
        if any(ws[i]['start']>x and a/30<y for x,y in avoid):break
        if not st.full(line) or not 3<=j-i<=40 or hd.AD.search(line) or SOFT.search(line):continue
        if DEPEND.match(line) and not (preface and line.lower().startswith('this is the story')):continue
        if speech_filter.rules([w['word'] for w in ws[i:j]]):continue
        polite=preface and st.norm(ws[i-1]['word'])=='please' and ws[i]['start']-ws[i-1]['end']>.26
        if ws[i].get('confidence',0)<.60 or (not polite and ws[i-1].get('confidence',0)<.5):continue
        old=st.join(ws[:i])
        if not preface and not ((TELL.search(line) or re.match(r'^(?:focus on|start with|ask yourself|remember)\b',line,re.I)) and focus&editor.terms(line)):continue
        if not preface and re.search(r'\b(?:before|after|unless|not|never|except|lied|said|because)\b',old,re.I):continue
        if preface and i>groups[0][1] and not FILL.match(st.join(ws[groups[0][1]:i])) and st.join(ws[groups[0][1]:i]).lower()!='please.':continue
        cut=seam(audio,ws[i-1]['end'],ws[i]['start'])
        if cut is None or ws[i]['start']-cut/30>.22 or b-cut<minimum+2:continue
        gain=value(line,focus,kind)-value(first,focus,kind)
        if preface or gain>=4:options.append((gain,cut))
    return max(options)[1] if options else a
