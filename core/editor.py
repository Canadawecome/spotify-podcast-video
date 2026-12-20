"""Editorial criteria for English conversation. All scores are heuristics."""
import re
from collections import Counter
import headlines as hd
import speech_filter
import studio_edit as studio

PIVOT=re.compile(r"^(?:(?:ok(?:ay)?|so|well|and)[, ]+)?(?:by the way|on another note|one more thing|new topic|switching gears|moving on|let's (?:talk|move)|next question|before we go|speaking of|what about|can i ask|i want to ask|unrelated|back to|up next)\b",re.I)
PAYOFF=re.compile(r"\b(?:realized|turns out|that's (?:why|it|how|what)|finally|never again|learned|instead|it turns out|after all|because|then you|you stop|ended up|in the end|was right|was wrong|that's the point|the difference)\b",re.I)
def terms(t):
    return {s.rstrip('s') for s in studio.keyset(t)-studio.GENERIC-{'yeah','okay','sure','exactly','honestly','here\'s'} if len(s)>3 or s.isdigit()}
def pivot(line,tail,prior):
    if not tail:return False
    if PIVOT.match(tail):return True
    before=terms(prior)
    after=terms(' '.join(tail.split()[:16]))
    return bool(PAYOFF.search(line) and len(before)>7 and len(after)>=4 and not after&before
                and re.match(r"(?:this|hey|wait|anyway|next|wow|look|can we)\b",tail,re.I))
def hits(text):
    loc=sorted(speech_filter.rules(text.split()))
    return sum(i==0 or x>loc[i-1]+1 for i,x in enumerate(loc))
def evaluate(text,opening='',ending='',bleeps=None):
    parts=re.split(r'(?<=[.?!])\s+',text.strip())
    first=opening or parts[0]
    last=ending or parts[-1]
    raw=studio.score(text,first,last)
    n=hits(text) if bleeps is None else bleeps
    shifts=[i for i in range(max(1,len(parts)-24),len(parts)) if len(' '.join(parts[i:]).split())<80 and
            pivot(parts[i-1],' '.join(parts[i:]),' '.join(parts[:i]))]
    words=text.split()
    body=terms(' '.join(words[len(words)//4:]))
    arc=min(6,2*len(terms(' '.join(words[:max(14,len(words)//4)]))&body))
    detail=bool(studio.numbers(text) or hd.DETAIL.search(text) or studio.NAMED.search(text))
    payoff=bool(PAYOFF.search(text[-230:]) or terms(' '.join(words[-16:]))&terms(' '.join(words[:40])))
    story=arc+3*detail+5*studio.clean_end(last)+6*payoff
    risk=min(42,7*n+(10 if n>=3 else 0))+12*bool(shifts)+6*(not studio.clean_end(last))
    score=sum(raw[x] for x in ('hook','emotion','discussion'))+story-risk
    raw.update(total=max(0,min(100,score)),story=story,penalty=risk,coherence=arc,
               payoff=payoff,shift=bool(shifts),bleeps=n,version=2)
    return raw

def select(candidates,count,feedback,channel,topic='',safe=True,rescore=True,version=1):
    pool=[];rejected=0
    for p in candidates:
        text=p['text']
        n=hits(text)
        if safe and n>=3:
            rejected+=1
            continue
        rating=evaluate(text,bleeps=n)
        kind=studio.hook_style(re.split(r'(?<=[.?!])\s+',text)[0],text[:125])
        bonus=feedback.bonus(channel,'style',kind)+feedback.bonus(channel,'topic',topic.casefold())
        p.update(selection_score=rating['total'],selection_detail=rating,analytics_bonus=bonus)
        p['editor_rank']=round(p['predicted_score']+(.34*rating['total']+bonus if rescore else 0),2)
        if version==2 and rescore:
            import peggy_v2
            arc=peggy_v2.structure(text,topic)
            p['selection_detail']['structure']=arc
            p['editor_rank']=round(p['editor_rank']+arc['adjustment'],2)
        pool.append(p)
    print(f'Loại {rejected} ứng viên có từ 3 cụm cần lọc. Còn {len(pool)}.',flush=True)
    return sorted(pool,key=lambda p:(p['selection_detail']['shift'], -p['editor_rank']))[:count]

def headlines(text,used,feedback,channel):
    """Promote concrete words that appear early and recur in the payoff."""
    base=hd.suggestions(text,used)
    tokens=text.split()
    lead=terms(' '.join(tokens[:30]))
    end=terms(' '.join(tokens[-45:]))
    recurring=Counter(w.rstrip('s') for w in studio.words_of(text))
    result=[]
    for i,t in enumerate(base):
        k=terms(t)
        if not k or speech_filter.rules(t.split()):continue
        if not k&lead and not k&end:continue
        if t.endswith('?') and not terms(' '.join(tokens[15:]))&k:continue
        if re.search(r'\b(?:it|this|that|there|those|him|them)\s*[?!.]?$',t,re.I) and len(k)<2:continue
        points=4/(i+1)+2.4*min(2,len(k&lead))+1.7*min(2,len(k&end))
        points+=sum(min(2,recurring[x]-1) for x in k)*.55
        points+=feedback.bonus(channel,'headline','question' if t.endswith('?') else 'statement')
        result.append((points,t))
    if not result:return hd.propose(text,used)
    ordered=[t for _,t in sorted(result,reverse=True)]
    title=ordered[0]
    alt=next((t for t in ordered[1:] if t.endswith('?')!=title.endswith('?')), ordered[1] if len(ordered)>1 else '')
    return title,alt,'story'

def review(p,ws,blocks):
    plan=p['studio']
    spans=plan['speech_filter']['ranges']
    keys=terms(p['headline'])
    evidence=[round(w['start'],2) for w in ws if studio.norm(w['word']).rstrip('s') in keys]
    plan['headline_matches']=evidence
    if plan['score'] is not None:
        plan['score']=evaluate(studio.join(ws),plan['opening'],plan['closing'],len(spans))
        if plan['score']['shift']:plan['review'].append('Đề tài đổi gần cuối, nghe lại câu chốt')
    if plan.get('ending_review'):plan['review'].append(plan['ending_review'])
    cps=[len(studio.join(g))/max(.001,g[-1]['end']-g[0]['start']) for g in blocks]
    fast=sum(v>20 for v in cps)
    plan['reading']=dict(groups=len(cps),over20=fast,over25=sum(v>25 for v in cps),percent=round(100*fast/len(cps),1))
    if fast>.4*len(cps):plan['review'].append('Nhiều chữ nhanh, kiểm tra trên điện thoại')
    if len(spans)>=3:plan['review'].append('Nên đổi đoạn vì có nhiều mốc lọc')
    if any(speech_filter.RELIGION in r['reason'] for r in spans):plan['review'].append('Nghe lại ngữ cảnh tôn giáo')
    plan['hold']=len(spans)>=3
