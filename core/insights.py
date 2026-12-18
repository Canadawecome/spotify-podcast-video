"""User-supplied per-post metrics. Never connects to TikTok or modifies publishing status."""
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path
from catalog import CHANNELS

FIELDS='source_id clip channel episode headline opening style topic seconds posted_at post_url age_hours views avg_watch_s completion_pct hold3_pct shares comments'.split()
def example(p):
    plan=p.get('studio',{})
    return dict(source_id=p['source_id'],clip=p['clip'],channel=p.get('channel',''),episode=p.get('episode',''),
                headline=p['headline'],opening=plan.get('cold_open',''),style=plan.get('opening_profile',{}).get('kind',''),
                topic=p.get('topic') or '',seconds=plan.get('seconds',''))

def write_template(path,rows):
    if path.exists():return
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=FIELDS,extrasaction='ignore')
        w.writeheader()
        for row in rows:w.writerow(row)

def groups(row):
    return [('opening',row.get('opening')),('style',row.get('style')),
            ('headline','question' if row['headline'].rstrip().endswith('?') else 'statement' if row['headline'] else ''),
            ('topic',(row.get('topic') or '').strip().casefold())]

def read(path):
    if not path.is_file():return []
    out={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        head=f.readline()
        f.seek(0)
        rows=csv.DictReader(f,delimiter=';' if head.count(';')>head.count(',') else ',')
        if set(FIELDS)-set(rows.fieldnames or []):raise ValueError('Thiếu cột trong CSV thống kê. Hãy dùng mẫu Studio.')
        for i,row in enumerate(rows,2):
            if not row['views'] or not row['views'].strip():continue
            try:
                def number(k,limit=None):
                    x=float(row[k].strip().replace(',','.'))
                    if not math.isfinite(x) or x<0 or (limit and x>limit):raise ValueError(k)
                    return x
                channel=row['channel'].strip().upper()
                if channel not in CHANNELS:raise ValueError('channel')
                seconds=number('seconds')
                views=number('views')
                age=number('age_hours')
                if not views or not seconds or not row['source_id'] or age not in (24,168):raise ValueError('age_hours, seconds, views, source_id')
                metrics={'watch':number('avg_watch_s')/seconds,'finish':number('completion_pct',100)/100}
                for key in ('hold3_pct','shares','comments'):
                    if row[key].strip():metrics[key]=number(key,100)/100 if key=='hold3_pct' else number(key)*1000/views
                ident=(channel,row['source_id'],int(age))
                if ident in out:raise ValueError('trùng nguồn và tuổi bài')
                out[ident]=dict(row,channel=channel,age=int(age),metrics=metrics)
            except (AttributeError,TypeError,ValueError) as ex:
                raise ValueError(f'Dòng {i} trong {path.name} chưa hợp lệ ({ex})') from ex
    return list(out.values())

class Feedback:
    def __init__(self,rows):
        self.rows=rows
        self.table=[]
        self.weights={}
        groupset=defaultdict(list)
        for r in rows:groupset[r['channel'],r['age']].append(r)
        for (channel,age),samples in sorted(groupset.items()):
            for field,value in sorted({g for row in samples for g in groups(row) if g[1]}):
                own=[s for s in samples if (field,value) in groups(s)]
                rest=[s for s in samples if (field,value) not in groups(s) and dict(groups(s)).get(field)]
                def median(group,k):
                    vals=[s['metrics'][k] for s in group if k in s['metrics']]
                    return statistics.median(vals) if vals else None
                delta=0.
                if min(len(own),len(rest))>=3:
                    delta=sum(w*(median(own,k)-median(rest,k)) for k,w in [('watch',.6),('finish',.4)])
                    self.weights[channel,age,field,value]=round(max(-2,min(2,delta*12)),2)
                self.table.append([channel,age,field,value,len(own),len(rest),
                    *[round(x,4) if (x:=median(own,k)) is not None else ''
                      for k in ('watch','finish','hold3_pct','shares','comments')],
                    self.weights.get((channel,age,field,value),'')])
    def bonus(self,channel,field,value):
        for age in (168,24):
            key=(channel,age,field,value)
            if key in self.weights:return self.weights[key]
        return 0.
    def report(self,path):
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f)
            w.writerow(['Kênh','Tuổi bài (h)','Yếu tố','Nhóm','Số bài','Bài so sánh','Xem / độ dài','Xem hết (0–1)',
                        'Giữ 3s (0–1)','Chia sẻ / 1000','Bình luận / 1000','Điểm thử'])
            w.writerows(self.table)
