"""Episode coordinates and transcript fingerprints shared by Studio imports."""
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from functools import lru_cache
from catalog import ROOT, signature, blocked

def tokens(text):
    return re.findall(r"[a-z0-9]+",text.casefold().replace("’","").replace("'",""))

def digest(text):
    return hashlib.sha256(" ".join(tokens(text)).encode()).hexdigest()[:24]

def fingerprints(text):
    words=tokens(text)
    return sorted({hashlib.blake2s(' '.join(words[i:i+7]).encode(),digest_size=8).hexdigest()
                   for i in range(len(words)-6)})

def share(a,b):
    n=min(a['end']-a['start'],b['end']-b['start'])
    return max(0,min(a['end'],b['end'])-max(a['start'],b['start']))/n if n>0 else 0.

@lru_cache(maxsize=1)
def sources():
    if not (ROOT/'sources.json').is_file():
        if (ROOT/'catalog-36.json').exists():
            raise ValueError('Thiếu chỉ mục nguồn của kho riêng. Khôi phục sources.json để tránh trùng clip.')
        return dict(version=1,segments={},transcripts={},fixes={})
    obj=json.loads((ROOT/'sources.json').read_text('utf8'))
    if not obj.get('segments') or obj.get('version')!=1:
        raise ValueError('Thiếu chỉ mục nguồn Studio.')
    return obj

def identify(video,ws,supplied=None):
    index=sources()
    sub=digest(' '.join(w['word'].strip() for w in ws))
    known=index['transcripts'].get(sub)
    if supplied and known and known!=supplied:raise ValueError('Mã tập không khớp phụ đề trong kho.')
    identity=supplied or known or (video.stem if re.fullmatch('[A-Za-z0-9]{22}',video.stem) else 'local-'+sub)
    if blocked(episode=identity):raise ValueError('Tập này đã được loại khỏi Studio.')
    return identity,sub,signature(video)

def source_rows():
    return list(sources()['segments'].values())

def corrections(pick):
    """Manual Nine cue offsets, transferred to complete episodes on reimport."""
    if pick.get('original_clip') or not pick.get('episode'):return []
    return [m for m in sources()['fixes'].get(pick['episode'],[])
            if m['start']<pick['end'] and m['end']>pick['start']]

def overlaps(a,b):
    if a['episode']==b['episode'] or any(a.get(k) and a[k]==b.get(k) for k in ('sub','file_id')):
        if share(a,b)>=.25:return 'time'
    x,y=a['prints'],b['prints']
    if min(len(x),len(y))>=12 and len(x & y)>=max(12,.35*min(len(x),len(y))):return 'text'
    return ''

class Ledger:
    def __init__(self,root=ROOT):
        self.path=root/'studio-history.sqlite'
    def db(self):
        db=sqlite3.connect(self.path,timeout=30)
        db.execute('CREATE TABLE IF NOT EXISTS exports(id TEXT PRIMARY KEY, payload TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)')
        return db
    def records(self):
        if not self.path.exists():return []
        with closing(self.db()) as db:return [json.loads(v[0]) for v in db.execute('SELECT payload FROM exports')]
    def recent(self):
        return {r['id'] for r in self.records() if r.get('status')=='exported'}
    @staticmethod
    def row(p):
        item=dict(id=p['source_id'],clip=p['clip'],channel=p.get('channel',''),episode=p['episode'],
                  file_id=p.get('file_id'),sub=p.get('sub'),start=p['start'],end=p['end'],
                  prints=fingerprints(p['text']))
        if p.get('original_clip'):
            ref=sources()['segments'][p['source_id']]
            item.update(start=ref['start'],end=ref['end'])
        return item
    def eligible(self,picks,episode,sub,file_id):
        old=source_rows()+self.records()
        old=[dict(r,prints=set(r['prints'])) for r in old]
        keep=[]; reasons={'time':0,'text':0}
        for p in picks:
            p.update(episode=episode,sub=sub,file_id=file_id)
            item=dict(p,prints=set(fingerprints(p['text'])))
            reason=next((why for r in old if (why:=overlaps(item,r))),None)
            if reason:
                reasons[reason]+=1
                continue
            old.append(item)
            keep.append(p)
        return keep,reasons
    def commit(self,p):
        row=self.row(p)
        row.update(status='exported',title=p['video_title'],headline=p['headline'],topic=p.get('topic',''),
                   opening=p['studio']['cold_open'],style=p['studio']['opening_profile']['kind'],
                   seconds=p['studio']['seconds'])
        with closing(self.db()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not p.get('original_clip'):
                a=dict(row,prints=set(row['prints']))
                for payload, in db.execute('SELECT payload FROM exports'):
                    r=json.loads(payload)
                    if overlaps(a,dict(r,prints=set(r['prints']))):
                        raise ValueError('Đã có bản xuất trong lúc dựng, kiểm tra lịch trước khi dùng.')
            db.execute('INSERT OR REPLACE INTO exports(id,payload) VALUES(?,?)',
                       (row['id'],json.dumps(row,ensure_ascii=False)))
