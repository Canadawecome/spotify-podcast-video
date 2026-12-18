"""Self-contained local batch review. Only relative media URLs are emitted."""
import csv
from html import escape as esc
from urllib.parse import quote

def write(batch,picks):
    cards=[]
    data=[]
    for p in picks:
        plan=p.get('studio',{})
        qc=plan.get('qc',{})
        score=plan.get('score') or {}
        flags=plan.get('review',[])[:]
        if p.get('layout',{}).get('check_position'):flags.append('Kiểm tra vị trí headline')
        if p.get('error'):flags.append(p['error'])
        speech=plan.get('speech_filter',{}).get('ranges',[])
        status={'error':'Lỗi','hold':'Chờ duyệt','exported':'Đã xuất','sample':'Bản thử','preview':'Xem trước'}.get(p.get('status'),'Đang chờ')
        row=[p['clip'],p.get('channel',''),status,p['video_title'],score.get('total',''),score.get('penalty',''),
             qc.get('status',''),qc.get('lufs',''),qc.get('dbtp',''),str(qc.get('offset_ms',[])),plan.get('reading',{}).get('percent',''),
             len(speech),len(plan.get('speaker_focus',[])),str(qc.get('black',[])),str(qc.get('freeze',[])),str(qc.get('silence',[])),
             ' · '.join(flags),p.get('output','')]
        data.append(row)
        summary=plan.get('opening_profile',{})
        video=''
        if p.get('output'):
            video='<video controls preload="none" src="'+quote(p['output'])+'"></video>'
        def jump(t,label):
            return f'<button data-time="{max(0,t):.3f}">{esc(label)}</button>' if video else esc(label)+' '
        timeline=' '.join(jump(r['start']-1.5,f"{r['reason']} · {r['start']:.2f}s") for r in speech)
        for key,label in [('black','Tối'),('freeze','Đứng hình'),('silence','Lặng')]:
            timeline+=' '.join(jump(t-.7,f'{label} · {t:.2f}s') for t in qc.get(key,[]))
        options=''.join(f'<li>{esc(x["line"])} · {x["seconds"]}s</li>' for x in summary.get('alternatives',[]))
        measures=f"{qc.get('lufs','–')} LUFS · {qc.get('dbtp','–')} dBTP · {row[10]}% cụm chữ nhanh"
        cards.append(f"""<article data-warn="{int(bool(flags))}" data-hold="{int(plan.get('hold',False))}">{video}<div><small>{esc(p['clip'])} · {status} · {score.get('total','–')}/100 · {plan.get('seconds','–')}s</small>
<h2>{esc(p['video_title'])}</h2><b>{esc(p['headline'])}</b>
<p>{esc(measures)} · {len(speech)} mốc lọc · {row[12]} lần chọn người nói</p>
<p>Mở đầu · {esc(plan.get('opening',''))}</p><p>Kết · {esc(plan.get('closing',''))}</p>
<p class="risk">{esc(row[-2])}</p>{timeline}
<details><summary>Xem phương án khác</summary><p>Headline · {esc(p.get('suggested_headline') or p.get('alternative') or 'Chưa có')}</p>
<p>Mở gốc · {esc(summary.get('original',''))}</p><ul>{options or '<li>Không có thêm câu mở đủ điều kiện.</li>'}</ul></details></div></article>""")
    with (batch/'Kiem tra.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['Clip','Kênh','Trạng thái','Tên','Điểm','Trừ','QC','LUFS','dBTP','Lệch PCM sau AAC (ms)','% trên 20 ký tự/s','Bíp','Cận người nói','Tối (s)','Đứng (s)','Lặng (s)','Duyệt','MP4'])
        w.writerows(data)
    page="""<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Studio · Duyệt clip</title>
<style>body{font:16px/1.45 Segoe UI,Arial,sans-serif;background:#f0f5f3;color:#143333;max-width:1040px;margin:3% auto;padding:12px}
article{display:flex;gap:24px;background:white;margin:18px 0;padding:22px;border-radius:18px;align-items:flex-start}
h2{margin:6px 0 16px;line-height:1.2}video{width:225px;max-width:100%;border-radius:10px;background:#142929;aspect-ratio:9/16}small,b,summary{color:#006856}
.risk{color:#9f4119}button,input{padding:10px;margin:3px;border:1px solid #c1d7ce;border-radius:7px;background:white;color:#14594a;font:inherit}
button,summary{cursor:pointer}article[hidden]{display:none}@media(max-width:675px){article{flex-direction:column}video{margin:auto}}</style>
<h1>Studio · Duyệt clip</h1><p>Chọn mốc để nghe từ 1,5 giây trước tiếng bíp. Điểm biên tập dùng để chọn đoạn, chưa dự báo lượt xem.</p>
<input placeholder="Tìm mã hoặc tiêu đề" id="term"><label><input id="warn" type="checkbox">Chỉ xem cảnh báo</label>
<label><input id="hold" type="checkbox">Từ 3 mốc lọc</label> <b id="count"></b>
""" + ''.join(cards)+"""
<script>
const q=document.getElementById('term'),w=document.getElementById('warn'),h=document.getElementById('hold');
function show(){
let count=0;
for(const a of document.querySelectorAll('article')){
a.hidden=(h.checked&&a.dataset.hold==='0')||(w.checked&&a.dataset.warn==='0')||!a.textContent.toLowerCase().includes(q.value.toLowerCase());
if(!a.hidden)count++;
}
document.getElementById('count').textContent=count+' clip';
}
q.oninput=w.onchange=h.onchange=show;show();
for(const b of document.querySelectorAll('button'))b.onclick=()=>{
const v=b.closest('article').querySelector('video');document.querySelectorAll('video').forEach(x=>x.pause());v.currentTime=Number(b.dataset.time);v.play()};
</script></html>"""
    (batch/'Kiem tra.html').write_text(page,encoding='utf8')
