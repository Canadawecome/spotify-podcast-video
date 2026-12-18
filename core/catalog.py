"""Desktop codes are labels. First-wave selections follow the original source IDs."""
import csv
import hashlib
import json
from pathlib import Path
import re
import tempfile

ROOT=Path(__file__).resolve().parents[1]
DESKTOP=Path.home()/'Desktop'/'Podcast Shorts - Headline'
ALL_CHANNELS=[f'K{i:02}' for i in range(17,56) if i not in {25,45,54}]
policy_file=ROOT/'channel_policy.json'
if (ROOT/'catalog-36.json').exists() and not policy_file.is_file():
    raise ValueError('Khôi phục channel_policy.json trước khi dùng kho riêng.')
POLICY=(json.loads(policy_file.read_text('utf-8-sig')) if policy_file.is_file()
        else {'retired': [], 'shows': {}, 'episodes': []})
RETIRED=frozenset(POLICY['retired'])
if not RETIRED.issubset(ALL_CHANNELS):
    raise ValueError('Có mã kênh chưa biết trong channel_policy.json.')
CHANNELS=[c for c in ALL_CHANNELS if c not in RETIRED]


def blocked(show='',episode='',title=''):
    return (show.removeprefix('spotify:show:') in POLICY['shows'] or
            episode in POLICY['episodes'] or
            any(title.strip().casefold()==s.casefold() for s in POLICY['shows'].values()))


def signature(path):
    with path.open('rb') as stream:
        h=hashlib.sha256(stream.read(128*1024))
        stream.seek(max(0,path.stat().st_size-131072))
        h.update(stream.read())
        return h.hexdigest()[:20]


class Catalog:
    def __init__(self, root=ROOT, desktop=DESKTOP):
        self.root=root
        self.desktop=desktop
        self.state=root/'lich-dang.json'
        if not (root/'catalog-36.json').is_file() or not self.state.is_file():
            raise ValueError('Chưa có thư viện riêng. Hãy dùng link tập hoặc MP4 có SRT.')
        index=(root/'catalog-36.json').read_bytes()
        self.digest=hashlib.sha256(index).hexdigest()
        self.saved=self.state.read_bytes()
        try:
            records=json.loads(index)
            status=json.loads(self.saved)
            if status['catalog']!=self.digest:
                raise ValueError('Lịch đăng không khớp danh mục. Kiểm tra lại hai file JSON cùng phiên bản.')
            self.rows={r['clip']:r for r in records}
            self.by_old={r['original']:r for r in records}
            self.by_id={r['source_id']:r for r in records}
            self.by_finished={r['desktop_id']:r for r in records}
            self.posted=set(status['posted'])
            expected={c+'-'+str(i) for c in ALL_CHANNELS for i in range(1,7)}
            if (set(self.rows)!=expected or any(len(x)!=216 for x in
                    (records,self.by_old,self.by_id,self.by_finished)) or
                    len(self.posted)!=len(status['posted']) or self.posted-set(self.by_id)):
                raise ValueError('Danh mục hoặc lịch đăng bị thiếu, trùng hoặc sai mã nguồn.')
            for channel in ALL_CHANNELS:
                group=self.group(channel)
                if [r['position'] for r in group]!=list(range(1,7)):
                    raise ValueError('Sai thứ tự A–Z của '+channel)
                for r in group:
                    f=r['filename']
                    if (Path(f).name!=f or not f.lower().endswith('.mp4') or
                            not re.fullmatch(r'K\d\d-[1-6]',r['original']) or r['original'][3:]!=r['clip'][3:]):
                        raise ValueError('Sai tên hoặc mã nguồn ở '+r['clip'])
            # Preserve retired identities in the private ledger, including on save.
            self.archived={k:r for k,r in self.rows.items() if k[:3] in RETIRED}
            retired_ids={r['source_id'] for r in self.archived.values()}
            self.archived_posted=self.posted & retired_ids
            self.posted-=retired_ids
            self.rows={k:r for k,r in self.rows.items() if k[:3] in CHANNELS}
            self.by_id={r['source_id']:r for r in self.rows.values()}
            self.by_old={r['original']:r for r in self.rows.values()}
        except (KeyError,TypeError,AttributeError,json.JSONDecodeError) as exc:
            raise ValueError('Không đọc được catalog-36.json hoặc lich-dang.json.') from exc
        table=desktop/'Ten video.csv'
        if table.is_file():
            with table.open(encoding='utf-8-sig',newline='') as fh:
                rows=list(csv.reader(fh))[1:]
            current={(r[0],r[1],r[5].replace('\\','/')) for r in rows if len(r)>=6 and r[1] not in RETIRED}
            if any(len(r)<6 for r in rows) or sum(r[1] not in RETIRED for r in rows)!=len(self.rows) or current!={(r['original'],r['clip'][:3],r['clip'][:3]+'/'+r['filename']) for r in self.rows.values()}:
                raise ValueError('Mã trên Desktop đã thay đổi. Kiểm tra Ten video.csv trước khi dùng lại danh mục này.')

    def group(self,channel):
        return sorted((r for k,r in self.rows.items() if k[:3]==channel),key=lambda r:r['position'])

    def save(self,posted):
        if posted-set(self.by_id):raise ValueError('Có mã nguồn ngoài danh mục.')
        if self.state.read_bytes()!=self.saved:
            raise ValueError('Lịch đã đổi trong cửa sổ khác. Mở lại để tránh ghi đè.')
        blob=json.dumps(dict(catalog=self.digest,posted=sorted(posted|self.archived_posted)),indent=2).encode('utf8')
        if self.posted==posted:return
        from datetime import datetime
        backup=self.root/'Lich su'
        backup.mkdir(exist_ok=True)
        (backup/datetime.now().strftime('lich-%Y%m%d-%H%M%S-%f.json')).write_bytes(self.saved)
        with tempfile.NamedTemporaryFile(dir=self.root,delete=False) as f:
            f.write(blob)
        Path(f.name).replace(self.state)
        self.saved=blob
        self.posted=set(posted)

    def select(self,only,review=False,available=None):
        """Expand ALL or channel IDs to pending clips. Explicit posted IDs fail closed."""
        keys=list(dict.fromkeys(s.strip().upper() for s in (only or 'ALL').split(',') if s.strip()))
        selected={}
        for key in keys:
            if key=='ALL':group=list(self.rows.values())
            elif key in CHANNELS:group=self.group(key)
            elif key in self.rows:group=[self.rows[key]]
            else:raise ValueError('Mã Desktop không hoạt động hoặc không tồn tại: '+key)
            for r in group:
                code=r['clip']
                if available is not None and code not in available:
                    if key in self.rows:raise ValueError('Không tìm thấy đúng nguồn cho '+key)
                    continue
                if r['source_id'] in self.posted and not review:
                    if key in self.rows:raise ValueError(key+' đã đăng. Mở Quan ly dang.cmd nếu cần sửa lịch.')
                    continue
                selected[code]=r
        if not selected:raise ValueError('Không còn clip chưa đăng trong lựa chọn này.')
        return selected

    def entries(self,rows):
        """Translate old exports only by verified identity. No implicit numeric fallback."""
        result={}
        for code,row in rows.items():
            sid=row.get('source_id','')
            if sid:
                r=self.by_id.get(sid)
                if not r:continue
                if code not in (r['original'],r['clip']):
                    raise ValueError('Mã và nguồn không khớp trong CSV: '+code)
                code=r['clip']
            if code not in self.rows:continue
            if code in result:raise ValueError('Trùng mã trong bảng headline: '+code)
            result[code]=dict(row,clip=code)
        return result
