"""Local Spotify video podcast to captioned vertical clips."""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import html
import json
import math
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core"))
import clip_selection
import headlines as hd
import studio_edit as studio
from studio_models import face_path
from portrait import compose, Finish, timed_cues
import speech_filter
import pacing
import subtitles
import editor
import history
import insights
import speakers
import quality
import review
from catalog import Catalog,CHANNELS,RETIRED,blocked
from download import episode_info, fetch, save_subtitles
import cv2
import numpy as np

BASE = "https://open.spotify.com/episode/"
cv2.setNumThreads(3)


def eligible(code):
    try:
        _, title, manifest, content = episode_info(BASE + code)
        if content["end_time_millis"] >= 1800000 and manifest.get("subtitle_language_codes"):
            return code, title, round(content["end_time_millis"]/60000)
    except (ValueError, KeyError, TypeError):
        return None


def acquire(source, folder, number):
    if not source.startswith("https://"):
        path = Path(source).expanduser().resolve()
        if not path.is_file() or path.suffix.lower() != ".mp4":
            raise ValueError("Cần link kênh, tập Spotify hoặc file MP4.")
        return path
    show = re.fullmatch(r"https://open\.spotify\.com/(?:intl-[\w-]+/)?show/(\w{22})/?(?:[?#].*)?", source)
    if show:
        if blocked(show=show[1]):raise ValueError('Podcast này đã bị loại khỏi Studio.')
        page = fetch("https://open.spotify.com/show/" + show[1]).decode()
        ids = list(dict.fromkeys(re.findall(r"/episode/([a-zA-Z0-9]{22})", page)))[:25]
        if number is None:
            print("Đang tìm các tập có video và phụ đề...", flush=True)
            with ThreadPoolExecutor(5) as pool:
                menu = [row for row in pool.map(eligible, ids) if row]
            if not menu:
                raise ValueError("Không tìm thấy video công khai có phụ đề.")
            for index, (_, title, minutes) in enumerate(menu, 1):
                print(f"{index:2}. {title} ({minutes} phút)")
            choice = int(input("Chọn số tập [1]: ") or 1)
            if not 1 <= choice <= len(menu):
                raise ValueError("Số tập không hợp lệ.")
            ids = [menu[choice-1][0]]
            number = 1
    else:
        ids = [episode_info(source)[0]]
        number = 1
    found = 0
    for code in ids:
        url = BASE + code
        try:
            _, title, manifest, content = episode_info(url)
        except (ValueError, KeyError):
            continue
        if show and content["end_time_millis"] < 1800000:
            continue
        if not manifest.get("subtitle_language_codes"):
            continue
        found += 1
        if found != number:
            continue
        print(title, flush=True)
        cache = folder / "Nguon"
        cache.mkdir(exist_ok=True, parents=True)
        path = cache / (code + ".mp4")
        if not path.exists():
            sp.run([sys.executable, ROOT / "download.py", url, "-o", path, "-j", "12"], check=True)
        elif not list(cache.glob(code + "*.srt")):
            save_subtitles(manifest, path)
        return path
    raise ValueError("Không tìm thấy tập phù hợp có video và phụ đề. Hãy thử link tập khác.")


def stamp(value):
    h, m, s, ms = map(int, re.split("[:,.]", value))
    return h*3600 + m*60 + s + ms/1000


def transcript(path):
    files = sorted((f for f in path.parent.iterdir() if f.is_file() and
        f.name.casefold().startswith(path.stem.casefold()+".") and f.suffix.lower()==".srt"
        and (f.stem==path.stem or re.fullmatch(r"[a-zA-Z0-9_-]+", f.stem[len(path.stem)+1:]))),
        key=lambda f: (not f.name.endswith((".en-us.srt", ".en.srt")), len(f.name)))
    if not files:
        raise ValueError("Thiếu file SRT cùng tên video.")
    result = []
    for block in re.split(r"\n\s*\n", files[0].read_text(encoding="utf-8-sig")):
        m = re.search(r"([\d:,\.]+) --> ([\d:,\.]+).*?\n(.+)", block, re.S)
        if not m:
            continue
        start, end = map(stamp, m.group(1, 2))
        tokens = html.unescape(re.sub("<[^>]+>", "", m[3])).split()
        weights = [max(3, len(w)**.75) + (1 if w.endswith((".", "?", ",")) else 0) for w in tokens]
        t = start
        for token, weight in zip(tokens, weights):
            stop = t + weight * (end - start) / sum(weights)
            result.append(dict(word=" " + token, start=t, end=stop))
            t = stop
    if not result:
        raise ValueError("Không đọc được phụ đề.")
    return result


def rank(words, count, topic, short=False):
    lower,upper,ideal = (32,58,46) if short else (61,88.50,75)
    lines = []
    first = 0
    for i, word in enumerate(words):
        if re.search(r'[?!.]["”]?$' ,word["word"]) or i == len(words)-1:
            line = words[first:i+1]
            lines.append(dict(start=line[0]["start"], end=line[-1]["end"],
                              text="".join(w["word"] for w in line).strip()))
            first = i+1
    windows = clip_selection.build_transcript_windows({"segments": lines}, words[-1]["end"], 90, 20)
    if topic:
        windows = [w for w in windows if topic.casefold() in w["text"].casefold()]
    choices = []
    for n, line in enumerate(lines):
        a = line["start"]
        if not any(w["start"]-upper <= a <= w["end"] for w in windows):
            continue
        if (words[-1]["end"]>240 and a < min(95,words[-1]["end"]*.04)) or a > words[-1]["end"]-lower:
            continue
        text = ""
        for j in range(n, min(n+85, len(lines))):
            last = lines[j]
            length = last["end"]-a
            if length > upper or (j>n and last["start"]-lines[j-1]["end"] > 3):
                break
            text += " " + last["text"]
            if length < lower or last["text"].endswith("?") or len(text.split()) < (55 if short else 85):
                continue
            if hd.END.search(last["text"].rstrip('."!')) or hd.AD.search(text):
                continue
            if re.search(r"sponsor|promo code|amazon|dot com|subscribe|ad break|brought to you|percent off|our partners|executive producer|back after|shop now|use code|free trial|\.com\b", text, re.I):
                continue
            if topic and topic.casefold() not in text.casefold():
                continue
            opener = line["text"].lstrip(' –—-')
            if hd.END.search(opener.rstrip('!?."”')) or re.search(r'\b(?:in a private|a little bit of|out of)$',hd.key(opener)):
                continue
            score = 5 - abs(length-ideal)/10
            if 4 <= len(opener.split()) <= 13 and len(opener) <= 68:
                score += 2
            if len(opener.split()) > 26 or re.search(r"\b(?:uh|um|you know|i mean)\b",opener[:17],re.I):
                score -= 2
            if re.search(r"\b(?:realized|finally|learned|because|turns out|instead|until|that's why)\b",text[-216:],re.I):
                score += 2
            if re.match(r"^(what|why|when|how|did you|do you|have you|is there|tell me|i remember|i never|the first)", opener, re.I):
                score += 4
            if opener.endswith("?") and len(opener.split()) >= 5:
                score += 4
            if re.match(r"^(and|but|yeah|right|so|it|that|well|okay|like|you know)\b", opener, re.I):
                score -= 4
            if len(opener.split()) < 5 or len(last["text"].split()) < 5:
                score -= 4
            score += min(5, len(set(re.findall(r"\b(?:never|first|love|fear|afraid|remember|story|changed|life|realized|learned|mistake|funny|honest|why|actually|crazy|surprised|scared|imagine|believe|failure|secret|dream|best|worst|truth)\b", text.lower()))))
            score += min(3, len(set(re.findall(r"(?<![.?!])\s([A-Z][a-z]{3,})", text)))/3)
            score -= max(0, text.count("?")-2)
            if j+1 < len(lines):
                score += min(2, (lines[j+1]["start"]-last["end"])*3)
            choices.append(dict(start=round(a,3), end=round(last["end"],3),
                                predicted_score=round(score,2), text=text.strip()))
    picks = clip_selection.dedupe_overlapping(choices, ratio=.001)
    print(len(windows), "cụm lời thoại,", len(picks), "đoạn khác nhau", flush=True)
    return sorted(picks, key=lambda x: -x["predicted_score"])[:count]


def pipe_frames(video, start, duration, width, height, fps):
    rate=f"fps={fps}:start_time=0:round=up" if fps==5 else f"fps={fps}"
    cmd = ["ffmpeg", "-loglevel", "error", "-nostdin", "-ss", str(start), "-i", str(video),
           "-t", str(duration), "-an", "-vf", f"{rate},scale={width}:{height}",
           "-pix_fmt", "bgr24", "-f", "rawvideo", "-"]
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        size = width*height*3
        while True:
            raw = proc.stdout.read(size)
            if len(raw) != size:
                break
            yield np.frombuffer(raw, np.uint8).reshape(height, width, 3)
        if proc.wait():
            raise RuntimeError("Video decode failed")


def layouts(video, start, duration, audio=None, tracked=None):
    iw,ih,_=probe(video)
    if abs(iw/ih-9/16)<.003:return {0:[]}
    width=round(360*iw/ih)
    if not 96<=width<=1800:raise ValueError('Tỷ lệ video chưa hỗ trợ.')
    detector = cv2.FaceDetectorYN.create(str(face_path()), "", (width,360), .78)
    track=speakers.Track(audio,start) if audio is not None else None
    scenes = []
    prev = None
    first=last=None
    def finish_scene():
        if scenes and getattr(audio,'prefer_single',False):
            scenes[-1][1]=speakers.foreground_faces(scenes[-1][1],first,last)
    for i, frame in enumerate(pipe_frames(video, start, duration, width, 360, 30)):
        tiny = cv2.resize(frame, (64,36))
        if prev is None or cv2.absdiff(tiny, prev).mean() > 19:
            finish_scene()
            scenes.append([i, []])
            first=frame
        last=frame
        prev = tiny
        if i % (3 if track else 8) and i != scenes[-1][0]:
            continue
        faces = detector.detect(frame)[1]
        points = [] if faces is None else sorted(
            [(x+w/2, y+h/2, w) for x,y,w,h,*_ in faces if 16 < w < 205 and x>0 and x+w<width],
            key=lambda f:-f[2])
        if len(points)>1 and abs(points[0][0]-points[1][0])>140 and points[1][2]>.48*points[0][2]:
            scenes[-1][1].append(sorted(points[:2]))
            if track:
                pair=[min(faces,key=lambda f:abs(f[0]+f[2]/2-x)+abs(f[2]-size)) for x,_,size in sorted(points[:2])]
                track.see(scenes[-1][0],i,frame,pair)
        elif points:
            scenes[-1][1].append(points[:1])
    finish_scene()
    result = {}
    for index, detections in scenes:
        if detections:
            mode = collections.Counter(map(len,detections)).most_common(1)[0][0]
            result[index] = np.median([d for d in detections if len(d)==mode],axis=0).tolist()
        else:
            result[index] = []
    if track and result:
        moves=track.apply(result,i+1,prefer_single=getattr(audio,'prefer_single',False))
        if tracked is not None:tracked.extend(moves)
    return {i:[[float(x)*640/width,float(y),float(fw)] for x,y,fw in pts]
            for i,pts in sorted(result.items())}


def frame_vertical(frame, points, zoom=1.0):
    h,w = frame.shape[:2]
    def crop(point, split):
        x,y,size = point
        height = int(min(h, max(h*.54, size*3.8*h/360))) if split else h
        width = int(height * (1.125 if split else .5625))
        left = max(0,min(w-width,round(x*w/640-width/2)))
        top = max(0,min(h-height,round(y*h/360-height*.42)))
        if not split and zoom>1.00001:
            # Subpixel crop anchored on the face. No whole-pixel stair stepping.
            xf,yf=x*w/640,y*h/360
            cw,ch=width/zoom,height/zoom
            x0=min(w-cw,max(0,xf-(xf-left)/zoom))
            y0=min(h-ch,max(0,yf-(yf-top)/zoom))
            sx,sy=cw/1080,ch/1920
            m=np.float32([[sx,0,x0+(sx-1)/2],[0,sy,y0+(sy-1)/2]])
            return cv2.warpAffine(frame,m,(1080,1920),flags=cv2.INTER_LINEAR|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE)
        return cv2.resize(frame[top:top+height,left:left+width],(1080,960 if split else 1920))
    if len(points)==2:
        return np.vstack([crop(p,True) for p in points])
    if points and points[0][2] > 35:
        return crop(points[0],False)
    back = cv2.resize(frame[:,w//3:2*w//3],(36,64))
    canvas = cv2.resize(cv2.GaussianBlur(back,(15,15),6),(1080,1920))
    canvas = cv2.convertScaleAbs(canvas,alpha=.42)
    canvas[656:1264] = cv2.resize(frame,(1080,608))
    return canvas


def render(video, words, pick, target):
    start = max(0, pick['start']-.12)
    duration = pick['end']-start+.22
    scenes = layouts(video, start, duration)
    times = list(scenes)
    split = [(i/30, j/30) for i,j in zip(times,times[1:]+[duration*30]) if len(scenes[i])==2]
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        folder = Path(td)
        (folder/"fonts").mkdir()
        shutil.copy2(hd.FONT,folder/"fonts"/hd.FONT.name)
        transcript_data = {"segments":[{"words":[w for w in words if
                           w['end']>pick['start']+.001 and w['start']<pick['end']-.001]}]}
        subtitles.generate_ass(transcript_data, start, pick['end'], str(folder/"words.ass"),
            max_chars=16, max_duration=1.5, fontsize=17, font_name="Montserrat ExtraBold",
            border_width=1, shadow=1, margin_v=63, highlight_color="#FFE568",
            split_ranges=split)
        vf = "ass=words.ass:fontsdir=fonts"
        mix = ["-map","0:v","-map","1:a:0","-vf",vf]
        if pick.get("headline"):
            seconds=pick["seconds"]
            def opening():
                indices=sorted(scenes)
                for i,fr in enumerate(pipe_frames(video,start,seconds,640,360,5)):
                    t=i/5
                    pts=scenes[max(s for s in indices if s<=t*30)]
                    yield t, frame_vertical(fr,pts)
            img,layout=hd.locate(pick["headline"],seconds,opening(),split)
            img.save(folder/"headline.png")
            pick["layout"]=layout
            graph="[0:v]"+vf+"[base];"+hd.overlay_filter(layout,seconds).replace("[1:v]","[2:v]")
            mix=[*hd.picture_input(seconds),"-filter_complex_threads","3","-filter_complex",graph,
                 "-map","[outv]","-map","1:a:0"]
        cmd = ["ffmpeg","-nostdin","-v","error","-f","rawvideo","-pix_fmt","bgr24",
               "-s","1080x1920","-r","30","-i","-","-ss",str(start),"-t",str(duration),
               "-i",str(video),*mix,
               *encoder(),"-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",
               "-metadata","title="+pick["video_title"],"-shortest","ready.mp4"]
        points = []
        with sp.Popen(cmd,stdin=sp.PIPE,cwd=folder) as process:
            for i, frame in enumerate(pipe_frames(video,start,duration,1920,1080,30)):
                points = scenes.get(i,points)
                process.stdin.write(memoryview(np.ascontiguousarray(frame_vertical(frame,points))))
            process.stdin.close()
            if process.wait():
                raise RuntimeError("FFmpeg encode failed")
        (folder/"ready.mp4").rename(target)


def edited_scenes(video, spans, audio=None, tracked=None):
    scene_map={}
    offset=0
    for a,b in spans:
        moves=[]
        shots=layouts(video,a/30,(b-a)/30,audio,moves)
        if tracked is not None:tracked.extend(offset+m for m in moves)
        if not shots:raise ValueError('Không có hình tại mốc '+str(a/30))
        for idx,pts in shots.items():
            if idx<b-a:scene_map[offset+idx]=pts
        offset+=b-a
    return scene_map


def _frames_for_grade(video,spans,scenes,events,preview,rows,finish):
    import bisect
    keys=sorted(scenes)
    current=0
    rows=rows or []
    for a,b in spans:
        if preview and pacing.frame_at(rows,current)>=preview*30:break
        n=b-a
        if preview:
            remaining=preview*30-pacing.frame_at(rows,current)
            n=min(n,max(1,math.ceil(1.05*remaining)+1))
        fps,w,h=(5,640,360) if preview else (30,1920,1080)
        if finish or preview:
            iw,ih,_=probe(video)
            factor=min((640 if preview else 1920)/max(iw,ih),1.)
            w,h=max(2,round(iw*factor)),max(2,round(ih*factor))
        step=30//fps
        emitted=0
        for i,fr in enumerate(pipe_frames(video,a/30,n/30,w,h,fps)):
            if i*step>=n:continue
            source=current+i*step
            ix=math.floor(pacing.frame_at(rows,source)+.5)
            if preview and ix>=preview*30:continue
            if not preview and math.floor(pacing.frame_at(rows,source+1)+.5)==ix:continue
            pts=scenes[keys[bisect.bisect_right(keys,ix)-1]]
            t=ix/30
            gain=min(1.065,pacing.crop_at(rows,t,pts)*studio.zoom_at(t,events))
            yield t,fr,pts,gain
            emitted+=1
        expected=math.floor(pacing.frame_at(rows,current+n)+.5)-math.floor(pacing.frame_at(rows,current)+.5)
        if not preview and emitted!=expected:
            raise ValueError(f'Thiếu khung hình ở {a/30:.2f}s ({emitted}/{expected}).')
        current+=n


def edited_frames(video,spans,scenes,events,preview=0,rows=None,shade=0,layout=None,headline_end=0,finish=None):
    import os
    source=_frames_for_grade(video,spans,scenes,events,preview,rows,finish)
    if not finish:
        for t,frame,points,gain in source:yield t,compose(frame,points,gain)
        return
    # State-dependent tracking and subtitles run in order. Only grade is parallel.
    # Bound the queue: a multi-minute clip must never accumulate in RAM.
    workers=1 if finish.sr or not finish.look else min(5,max(1,(os.cpu_count() or 2)//3))
    pending=collections.deque()
    def consume():
        t,split,job=pending.popleft()
        image=job.result()
        if shade:pacing.shade_text(image,split,shade,layout if t<headline_end else None)
        return t,finish.stamp(image,split,t)
    with ThreadPoolExecutor(workers) as pool:
        for t,fr,pts,gain in source:
            pixels=finish.prepare(fr,pts,t,gain)
            pending.append((t,len(pts)==2,pool.submit(finish.grade,*pixels)))
            if len(pending)>=workers+1:yield consume()
        while pending:yield consume()


def render_studio(video, audio, words, pick, target, args):
    plan=pick['studio']
    spans=plan['spans']
    rows=plan.get('pacing',[])
    count=plan.get('frames',studio.length(spans))
    tracked=[]
    audio.prefer_single=plan.get('peggy_version')==2
    scenes=edited_scenes(video,spans,audio if 'speaker' in plan['features'] else None,tracked)
    plan['speaker_focus']=[round(pacing.frame_at(rows,t)/30,3) for t in tracked]
    plan['split_scenes']=sum(len(s)==2 for s in scenes.values())
    if rows:scenes=pacing.scenes_at(rows,scenes)
    events=studio.zooms(plan,scenes)
    times=sorted(scenes)
    split=[(i/30,j/30)for i,j in zip(times,times[1:]+[count]) if len(scenes[i])==2]
    peggy='dynamic' in plan['features'] and args.captions in ('peggy','peggy-compact')
    compact=args.captions=='peggy-compact'
    cues=timed_cues(words,count/30,split,compact=compact) if peggy else []
    if peggy and not cues:raise ValueError('Không tạo được phụ đề Peggy.')
    if peggy:
        from peggy_plan import normalize
        actual=[w['text'] for c in cues for w in c['words']]
        expected=normalize([dict(text=w['word'],start=w['start'],end=w['end']) for w in words])
        if actual!=[w['text'] for w in expected]:
            raise ValueError('Peggy mất hoặc đổi thứ tự từ sau khi chia cụm.')
        plan['caption_max_words']=max(len(c['words']) for c in cues)
        plan['caption_style']='peggy-compact' if compact else 'peggy-original'
    finish=Finish(cues,font=args.font,span=args.span,provider=args.provider,
                  zoom='zoom' in plan['features'],look=not args.no_grade)
    print(f'9:16 · {count} khung · {len(cues)} cụm Peggy · {len(times)} cảnh',flush=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as td:
        folder=Path(td)
        (folder/'fonts').mkdir()
        shutil.copy2(hd.FONT,folder/'fonts'/hd.FONT.name)
        audio.write(folder/'mix.wav',spans)
        if rows:pacing.retime_wav(folder/'mix.wav',rows)
        quality.master(folder/'mix.wav',plan)
        data={'segments':[dict(words=words)]}
        ok=peggy or subtitles.generate_ass(data,0,count/30,str(folder/'words.ass'),
            max_chars=17,max_duration=1.4,fontsize=17,font_name='Montserrat ExtraBold',
            border_width=1,shadow=1,margin_v=63,highlight_color='#FFE568',
            accent_words=set(plan['keywords']),split_ranges=split,static='dynamic' not in plan['features'])
        if not ok:raise ValueError('Không có nội dung phụ đề.')
        vf='null' if peggy else 'ass=words.ass:fontsdir=fonts'
        mix=['-map','0:v','-map','1:a:0','-vf',vf]
        if pick['headline']:
            seconds=plan.get('headline_seconds',pick['seconds'])
            frames=edited_frames(video,spans,scenes,events,seconds,rows)
            img,layout=hd.locate(pick['headline'],seconds,frames,split)
            img.save(folder/'headline.png')
            pick['layout']=layout
            graph='[0:v]'+vf+'[base];'+hd.overlay_filter(layout,seconds).replace('[1:v]','[2:v]')
            mix=[*hd.picture_input(seconds),'-filter_complex_threads','3','-filter_complex',graph,
                '-map','[outv]','-map','1:a:0']
        cmd=['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','bgr24','-s','1080x1920',
             '-r','30','-i','-','-i','mix.wav',*mix,*encoder(),'-pix_fmt','yuv420p','-c:a','aac',
             '-b:a','192k','-ar','48000','-metadata','title='+pick['video_title'],'-movflags','+faststart','ready.mp4']
        with sp.Popen(cmd,stdin=sp.PIPE,cwd=folder) as proc:
            try:
                for _,image in edited_frames(video,spans,scenes,events,rows=rows,finish=finish,
                        shade=plan.get('text_shade',0),layout=pick.get('layout'),
                        headline_end=plan.get('headline_seconds',0)):
                    proc.stdin.write(memoryview(np.ascontiguousarray(image)))
                    if finish.frames%300==0:print(f'  {finish.frames}/{count}',flush=True)
            finally:
                proc.stdin.close()
            if proc.wait():raise RuntimeError('FFmpeg encode failed')
        quality.verify(folder/'ready.mp4',folder/'mix.wav',plan)
        plan['portrait']=finish.report()
        if not peggy:plan['portrait']['style']='ASS'
        info=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries',
             'stream=codec_type,duration,width,height,nb_frames','-of','json',str(folder/'ready.mp4')]))['streams']
        v=next(x for x in info if x['codec_type']=='video')
        a=next(x for x in info if x['codec_type']=='audio')
        if (v['width'],v['height'])!=(1080,1920) or int(v['nb_frames'])!=count or abs(float(a['duration'])-count/30)>.04 or abs(float(v['duration'])-count/30)>.04:
            raise ValueError('Sai thời lượng, hình hoặc tiếng của '+pick['clip'])
        if target.exists():raise FileExistsError(target)
        if cues:
            sidecar=target.with_suffix('.peggy.json')
            with sidecar.open('x',encoding='utf-8') as f:
                json.dump(dict(version=1,clock='edited seconds',cues=cues,split_intervals=split,
                               lanes={'split':.50,'single':.655 if compact else .69},studio=plan['portrait']),
                          f,ensure_ascii=False,indent=2)
        (folder/'ready.mp4').rename(target)


def studio_batch(jobs,args,enabled,batch):
    if args.sample and (len(jobs)!=1 or args.preview):raise ValueError('Chế độ mẫu xuất đúng một MP4.')
    picks=[j[2] for j in jobs]
    mode=getattr(args,'bleep',None) or 'beep'
    print('Lọc lời thoại tiếng Anh · '+dict(beep='bíp',mute='tắt âm từ bị lọc',off='đã tắt')[mode],flush=True)
    used=set()
    for pick in picks:
        pick['peggy_version']=getattr(args,'peggy_version',2)
        pick['fixed_headline_time']=getattr(args,'headline_seconds',None) is not None
        if mode!='off':
            for field in ('video_title','headline','alternative'):
                if pick.get(field):pick[field]=speech_filter.clean_text(pick[field],'…' if field=='video_title' else '***')
        channel=batch/pick['clip'][:3] if re.fullmatch(r'K\d\d-[1-6]',pick['clip']) else batch
        channel.mkdir(exist_ok=True)
        leaf=hd.file_stem(pick['video_title'],used,min(100,242-len(str(channel))))+'.mp4'
        pick['filename']=(channel/leaf).relative_to(batch).as_posix()
    save_picks(batch,picks)
    def process(i,video,words,pick,cached):
        print(f"{i}/{len(picks)}  {pick['clip']}   {pick['video_title']}",flush=True)
        pick['opening_bonus']=args.feedback.bonus(pick['channel'],'opening','move')
        recognition=[]
        audio,edited=studio.prepare(video,words,pick,enabled,args.short,cached,args.hook or '',
                                    not args.srt_only,recognition,getattr(args,'hook_style','auto'))
        plan=pick['studio']
        duration=studio.length(plan['spans'])/30
        asr=speech_filter.remap(recognition,plan['spans'])
        edited,ranges=speech_filter.plan(edited,duration,mode,asr)
        if mode!='off':
            ranges=speech_filter.reviewed(pick,edited,ranges,duration)
            for field in ('opening','closing'):
                plan[field]=speech_filter.clean_text(plan[field])
            plan['keywords']=[s for s in plan['keywords'] if speech_filter.clean_text(s)==s]
        plan['speech_filter']=dict(mode=mode,ranges=ranges)
        duration=pacing.schedule(pick,edited,audio,enabled,args.short,getattr(args,'text_shade',0))
        path=batch/pick['filename']
        data={'segments':[{'words':edited}]}
        blocks=subtitles._collect_word_blocks(data,0,duration,17,1.4)
        studio.audit_cues(pick,edited,blocks)
        editor.review(pick,edited,blocks)
        if mode!='off':
            if not asr or plan['aligned']<.8 or any(r['review'] for r in ranges):
                plan['review'].append('Nghe đối chiếu tiếng và phụ đề')
            print(f"   {len(ranges)} mốc lọc · "+('Có nhận dạng tiếng' if asr else 'Chỉ có phụ đề, cần nghe lại'),flush=True)
        speech_filter.report(batch/'Moc loc am.csv',picks)
        pacing.report(batch,picks)
        subtitles.generate_srt(data,0,duration,str(path.with_suffix('.srt')),17,1.4)
        rates=' · '.join(f"{r['rate']:.3f}×" for r in plan['pacing'])
        print(f"   {plan['opening_profile'].get('label','Tắt mở')} · {plan['opening_seconds']:.2f}s · {rates}",flush=True)
        pts=plan['score']['total'] if plan['score'] else '–'
        print(f"   {pts}/100 · {plan['seconds']}s · {plan['cold_open']} · {plan['opening'][:82]}",flush=True)
        save_picks(batch,picks)
        studio.reports(batch,picks)
        if args.preview:
            pick['status']='preview'
        elif plan['hold'] and not args.include_review:
            pick['status']='hold'
            print('   Giữ lại để duyệt do có nhiều mốc bíp. Xem báo cáo trước khi dùng --include-review.',flush=True)
        else:
            render_studio(video,audio,edited,pick,path,args)
            pick['output']=path.relative_to(batch).as_posix()
            pick['status']='sample' if args.sample else 'exported'
            if not args.sample:args.ledger.commit(pick)
            if pick.get('layout',{}).get('check_position'):
                print('Nên xem lại vị trí chữ ở',pick['clip'],flush=True)
    failed=[]
    for i,job in enumerate(jobs,1):
        pick=job[2]
        try:
            process(i,*job)
        except (ValueError,RuntimeError,OSError,sp.SubprocessError,cv2.error) as exc:
            pick['error']=str(exc)
            pick['status']='error'
            failed.append(pick['clip'])
            print('Lỗi',pick['clip'],str(exc),flush=True)
        finally:
            save_picks(batch,picks)
            good=[p for p in picks if 'review' in p.get('studio',{})]
            studio.reports(batch,good)
            review.write(batch,picks)
    insights.write_template(batch/'TikTok.csv',[insights.example(p) for p in picks if 'studio' in p])
    args.feedback.report(batch/'Thong ke kenh.csv')
    if failed:raise ValueError('Chưa hoàn tất '+', '.join(failed)+'. Xem '+str(batch/'Kiem tra.html'))
    print('Kết quả:',dict(collections.Counter(p.get('status') for p in picks)),flush=True)
    return batch


def library(args,enabled,parser):
    root=args.library_root.expanduser().resolve()
    if args.source or args.existing or args.short or args.classic:
        parser.error('Dùng kho gốc với chế độ Studio 61–89 giây.')
    catalog=Catalog()
    menu=not args.only
    if menu:
        print('Dựng lại từ video ngang. Không ghi đè các bản đã xuất.')
        if not root.is_dir():
            path=input('Dán đường dẫn thư mục Nine chứa nguồn ngang và mốc lời thoại: ').strip().strip('"')
            if not path:parser.error('Cần thư mục nguồn Nine.')
            root=Path(path).expanduser().resolve()
        left=catalog.select('ALL')
        first=next(iter(left))
        print(f'Có {len(left)} clip chưa đăng trên {len(CHANNELS)} kênh. Dùng mã Desktop.')
        print('Đã loại khỏi lịch dựng:',', '.join(sorted(RETIRED)))
        print('Ví dụ',first,'·',left[first]['filename'])
        args.only=input(f'Nhập mã clip, mã kênh hoặc ALL để chọn các clip còn lại [{first}]: ').strip() or first
        mode=input('1 Xem mốc / 2 Xuất mới / 3 Thử một MP4 / 4 Dựng lại cả bản đã xuất [1]: ').strip() or '1'
        if mode not in ('1','2','3','4'):parser.error('Chọn 1 đến 4.')
        args.preview=mode=='1'
        args.sample=mode=='3'
        args.rerender=mode=='4'
        if not (args.headlines or args.headline or args.no_headline or args.variant=='B' or args.smart_headline):
            choice=input('Headline [1] Giữ nguyên / 2 Bảng đợt 2 / 3 Duyệt tay / 4 Tự chọn theo câu chuyện: ').strip() or '1'
            if choice not in ('1','2','3','4'):parser.error('Chọn 1 đến 4.')
            if choice in ('2','3'):args.headlines=ROOT/'headlines-dot-2.csv'
            if choice=='3':args.edit=True
            if choice=='4':args.smart_headline=True
        if not args.preview and not args.sample and not args.include_review:
            args.include_review=input('Xuất cả clip có từ 3 mốc lọc cần duyệt? [y/N] ').strip().lower()=='y'
    ids=catalog.select(args.only,args.review_posted)
    if not args.preview and not args.sample and not args.rerender:
        done=args.ledger.recent()
        ids={k:r for k,r in ids.items() if r['source_id'] not in done}
        if not ids:parser.error('Đã xuất các clip này. Dùng --rerender để chủ động dựng bản mới.')
    rows=catalog.entries(hd.load_csv(args.headlines or ROOT/'headlines-240.csv'))
    if not (args.headline or args.no_headline) and set(ids)-set(rows):
        parser.error('Thiếu headline đúng nguồn cho '+', '.join(sorted(set(ids)-set(rows))))
    if len(ids)!=1 and (args.headline or args.title or args.hook):
        parser.error('Câu hoặc tên riêng cần chọn một mã clip.')
    used=set()
    jobs=[]
    for code,r in ids.items():
        v,ws,p,cache=studio.get_source(r['original'],root)
        if hd.signature(v)!=r['horizontal_id'] or p['source_id']!=r['source_id']:
            raise ValueError('Sai video nguồn của '+code+'. Kiểm tra kho Nine và bảng headline.')
        ref=history.sources()['segments'][r['source_id']]
        if ref['clip']!=code:raise ValueError('Sai chỉ mục tập của '+code)
        p.update(clip=code,channel=code[:3],episode=ref['episode'],original_clip=r['original'],desktop_name=r['filename'],
                 desktop_order=r['position'],posted=r['source_id'] in catalog.posted)
        set_title(p,args,rows,used,args.edit)
        jobs.append((v,ws,p,cache))
    batch=studio_batch(jobs,args,enabled,new_folder(args.output.resolve(),'Studio'))
    if menu:webbrowser.open(batch.as_uri())
    return batch


def encoder():
    ok=sp.run(["ffmpeg","-v","error","-f","lavfi","-i","color=s=1080x1920",
               "-frames:v","1","-c:v","h264_nvenc","-f","null","-"],capture_output=True).returncode==0
    if ok:
        return ["-c:v","h264_nvenc","-preset","p5","-cq","18","-b:v","0","-maxrate","10M","-bufsize","18M"]
    return ["-c:v","libx264","-preset","veryfast","-crf","18"]


def new_folder(base, name):
    from datetime import datetime
    batch=base/(name[:42]+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    batch.mkdir(parents=True)
    print(batch,flush=True)
    return batch


def save_picks(folder, picks):
    temp=folder/'segments.tmp'
    temp.write_text(json.dumps(picks,ensure_ascii=False,indent=2),'utf8')
    temp.replace(folder/'segments.json')
    hd.save_csv(folder/'headlines.csv',picks)


def set_title(pick, args, entries, used, ask=False):
    code=pick['clip']
    row=entries.get(code)
    if not args.classic and pick.get('text') and not row:
        title,other,method=editor.headlines(pick['text'],used,args.feedback,pick.get('channel',''))
    else:
        title,other,method=hd.propose(pick['text'],used)
    seconds=args.headline_seconds
    if args.no_headline:
        title,other,method='','','off'
    elif args.headline:
        title,other,method=args.headline,title,'manual'
    elif row is not None:
        if row.get('source_id') and row['source_id']!=pick['source_id']:
            raise ValueError('Nguồn đã thay đổi, cần soát lại headline cho '+code)
        title,other,method=row['headline'],row.get('alternative',''),'csv'
        if pick.get('original_clip') and not args.headlines and args.variant=='A':
            suggested,_,_=editor.headlines(pick['text'],used,args.feedback,pick['channel'])
            if suggested and hd.key(suggested)!=hd.key(title):
                pick['suggested_headline']=suggested
                if args.smart_headline:
                    title,other,method=suggested,title,'story'
        if row.get('seconds') and seconds is None and method=='csv':
            seconds=float(row['seconds'].replace(',','.'))
    elif args.headlines:
        raise ValueError('Thiếu headline trong CSV cho '+code)
    if args.variant=='B':
        if not other:
            raise ValueError('Chưa có phương án B cho '+code)
        title,other=other,title
    if ask and not args.no_headline:
        print('\n'+code+'   '+pick['text'][:170])
        print('A ·',title or '(chưa có đề xuất)')
        if other:
            print('B ·',other)
        while True:
            choice=input('Enter giữ câu trên, B đổi câu, - bỏ headline, hoặc gõ câu mới: ').strip()
            if not choice:
                break
            if choice=='-':
                title,method='','off'
                break
            if choice.upper()=='B' and not other:
                print('Chưa có câu B. Hãy giữ câu hiện tại hoặc gõ câu mới.')
                continue
            if choice.upper()=='B':
                title,other=other,title
                break
            try:
                hd.typeset(choice)
                title,other,method=choice,title,'manual'
                break
            except ValueError as exc:
                print(exc)
    title=hd.clean(title)
    caption=hd.clean(args.title or (row or {}).get('video_title')) or title
    if not caption:
        caption=hd.propose(pick['text'])[0] or ' '.join(pick['text'].split()[:10]).strip(' .–-') or code
    pick['video_title']=caption
    if title:
        hd.typeset(title)
        used.add(hd.key(title))
    pick.update(headline=title,alternative=other,method=method,
                seconds=hd.duration_for(title,seconds) if title else 0)
    if not title and method=='review' and not args.preview:
        raise ValueError('Cần nhập headline cho '+code+' hoặc chọn --no-headline.')


def overlay_existing(video, pick, target, preview):
    seconds=pick['seconds']
    if not pick['headline']:
        raise ValueError('Không có headline cho '+pick['clip'])
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        folder=Path(temp)
        def frames():
            for i,frame in enumerate(pipe_frames(video,0,seconds,360,640,5)):
                yield i/5,frame
        img,layout=hd.locate(pick['headline'],seconds,frames())
        img.save(folder/'headline.png')
        pick['layout']=layout
        if layout['check_position']:
            print('Nên xem lại vị trí chữ ở',pick['clip'],flush=True)
        graph='[0:v]setsar=1[base];'+hd.overlay_filter(layout,seconds)
        cmd=['ffmpeg','-nostdin','-hide_banner','-v','error','-threads','3','-i',str(video),
             *hd.picture_input(seconds),'-filter_complex_threads','3','-filter_complex',graph,'-map','[outv]']
        if preview:
            dest='preview.jpg'
            cmd+=['-ss','0.24','-frames:v','1','-q:v','2','-an','-update','1',dest]
        else:
            dest='ready.mp4'
            cmd+=['-map','0:a:0','-c:a','copy',*encoder(),'-pix_fmt','yuv420p',
                  '-movflags','+faststart','-map_metadata','0','-metadata','title='+pick['video_title'],dest]
        sp.run(cmd,cwd=folder,check=True)
        if not preview:
            before=probe(video)
            after=probe(folder/dest)
            if abs(after[2]-before[2])>.12 or after[:2]!=before[:2]:
                raise ValueError('Kích thước hoặc thời lượng không khớp. '+pick['clip'])
        (folder/dest).rename(target)


def check_source(video):
    info=json.loads(sp.check_output(['ffprobe','-v','error','-show_entries',
        'stream=codec_type,width,height,color_transfer,color_primaries,sample_aspect_ratio:stream_side_data=rotation',
        '-of','json',str(video)]))['streams']
    if not any(s['codec_type']=='audio' for s in info):
        raise ValueError('Cần video có lời thoại và âm thanh.')
    track=next((s for s in info if s['codec_type']=='video'),None)
    if not track or min(track.get('width',0),track.get('height',0))<64:
        raise ValueError('Nguồn không có hình video phù hợp.')
    if track.get('color_transfer') in ('smpte2084','arib-std-b67') or track.get('color_primaries')=='bt2020':
        raise ValueError('Hãy chuyển HDR về SDR trước khi dựng.')
    if track.get('sample_aspect_ratio','1:1') not in ('1:1','N/A','0:1'):
        raise ValueError('Hãy chuẩn hóa video về pixel vuông trước khi dựng.')
    if any(abs(x.get('rotation',0))%360 for x in track.get('side_data_list',[])):
        raise ValueError('Hãy áp dụng góc xoay vào video trước khi dựng.')


def probe(video):
    x=json.loads(sp.check_output(['ffprobe','-v','error','-select_streams','v:0',
         '-show_entries','stream=width,height:format=duration','-of','json',str(video)]))
    return x['streams'][0]['width'],x['streams'][0]['height'],float(x['format']['duration'])


def existing(args, out):
    src=args.existing.expanduser().resolve()
    single=src.is_file()
    if single:
        files=[src]
    elif src.is_dir():
        channels=sorted(src.glob('K[0-9][0-9]/K[0-9][0-9]-[1-6] - EN.mp4'))
        files=channels or sorted(src.glob('*.mp4'))
    else:
        raise ValueError('Không tìm thấy file hoặc thư mục MP4.')
    if not files:raise ValueError('Thư mục không có MP4 nguồn. Hãy dùng Spotify Shorts - 40x6 hoặc chế độ Studio.')
    catalog=Catalog()
    master=hd.load_csv(ROOT/'headlines-240.csv')
    known={r['source_id'] for r in master.values()}
    wanted={x.strip().upper() if re.fullmatch(r'K\d\d-\d',x.strip(),re.I) else x.strip()
            for x in args.only.split(',') if x.strip() and x.strip().upper()!='ALL'}
    by_code={}
    managed={}
    archive=False
    for f in files:
        k=f.stem.removesuffix(' - EN')
        sid=hd.signature(f)
        if sid in catalog.by_finished:
            raise ValueError('Clip đã có headline. Dùng Studio với mã '+catalog.by_finished[sid]['clip']+' để dựng từ nguồn ngang.')
        if sid in known:
            archive=True
            row=catalog.by_id.get(sid)
            if not row:continue
            code=row['clip']
            if code in managed:raise ValueError('Trùng video nguồn '+code)
            managed[code]=f
            continue
        if k in master and f.stem.endswith(' - EN'):
            raise ValueError('MP4 đã thay đổi so với kho gốc: '+f.name)
        if wanted and k not in wanted:
            continue
        if k in by_code:
            raise ValueError('Trùng tên clip '+k)
        by_code[k]=f
    if archive:
        if by_code:raise ValueError('Hãy tách MP4 bên ngoài và kho 40x6 thành hai lần xử lý.')
        if not single and src.name=='Spotify Shorts - 40x6' and len(managed)!=len(catalog.rows):
            raise ValueError('Kho 40x6 thiếu MP4 nguồn của một hoặc nhiều kênh đang dùng.')
        selected=catalog.select(args.only,args.review_posted,available=managed)
        by_code={k:managed[k] for k in selected}
    elif wanted-set(by_code) or not by_code:
        raise ValueError('Không tìm thấy clip '+', '.join(wanted-set(by_code)))
    if (args.headline or args.title) and len(by_code)!=1:
        raise ValueError('Gõ headline riêng cho một MP4 hoặc dùng CSV cho nhiều clip.')
    if args.no_headline:
        raise ValueError('Chế độ thêm chữ cần headline.')
    csv_path=args.headlines
    if not csv_path and not args.headline:
        csv_path=ROOT/'headlines-240.csv'
    entries=hd.load_csv(csv_path) if csv_path else {}
    if archive:entries=catalog.entries(entries)
    used=set()
    picks=[]
    for k,f in by_code.items():
        if k not in entries and not args.headline:
            raise ValueError('Thiếu headline cho '+k+'. Dùng --headline hoặc --headlines.')
        if f.suffix.lower()!='.mp4' or probe(f)[:2]!=(1080,1920):
            raise ValueError('Cần MP4 dọc 1080 × 1920: '+f.name)
        p=dict(clip=k,text='',source_id=hd.signature(f))
        if archive:
            r=selected[k]
            if r['source_id']!=p['source_id']:raise ValueError('Sai nguồn '+k)
            p.update(original_clip=r['original'],desktop_name=r['filename'],
                     desktop_order=r['position'],posted=r['source_id'] in catalog.posted)
        set_title(p,args,entries,used,args.edit)
        if not p['headline']:
            if p['method']=='off':
                continue
            raise ValueError('Headline trống cho '+k)
        picks.append(p)
    if not picks:
        raise ValueError('Đã bỏ qua tất cả clip. Không có file mới.')
    batch=new_folder(out,'Headline-'+args.variant)
    save_picks(batch,picks)
    used_files=set()
    for n,pick in enumerate(picks,1):
        k=pick['clip']
        channel=batch/k[:3] if re.fullmatch(r'K\d\d-\d',k) else batch
        channel.mkdir(exist_ok=True)
        stem=hd.file_stem(pick['video_title'],used_files,min(100,242-len(str(channel))))
        name=stem+('.jpg' if args.preview else '.mp4')
        print(f'{n}/{len(picks)} {k}  {pick["headline"]}',flush=True)
        overlay_existing(by_code[k],pick,channel/name,args.preview)
        pick['output']=str((channel/name).relative_to(batch))
        save_picks(batch,picks)
    return batch


def existing_menu(args):
    name='Spotify Shorts - 40x6'
    sources=[Path.home()/'Desktop'/name,ROOT.parent/name]
    default=next((p for p in sources if p.is_dir()),None)
    print('THÊM HEADLINE • Tạo bản mới, giữ nguyên MP4 cũ.')
    if default:
        print('Thư mục mặc định:',default)
    raw=input('Dán đường dẫn MP4 hoặc thư mục. Enter dùng mặc định: ').strip().strip('"')
    if not raw and not default:
        raise ValueError('Cần đường dẫn thư mục hoặc file MP4.')
    src=(Path(raw) if raw else default).expanduser().resolve()
    args.existing=src
    if not src.exists():
        raise ValueError('Không tìm thấy nguồn.')
    if src.is_dir():
        first=next(iter(Catalog().select('ALL'))) if src.name=='Spotify Shorts - 40x6' else 'ALL'
        args.only=input(f'Nhập mã Desktop hoặc ALL. Kho 40x6 sẽ bỏ qua clip đã đăng [{first}]: ').strip() or first
        if args.only.upper()=='ALL':
            args.only=''
    if src.is_file():
        args.headline=input('Nhập headline riêng hoặc Enter để dùng bảng 240 câu: ').strip() or None
    if not args.headline:
        custom=input('Đường dẫn CSV tùy chỉnh [Enter dùng headlines-240.csv]: ').strip().strip('"')
        if custom:
            args.headlines=Path(custom).expanduser()
        mode=input('Headline [1] Dùng A  /  2 Duyệt và sửa  /  3 Dùng B nếu đã có cho mọi mã: ').strip() or '1'
        if mode not in ('1','2','3'):
            raise ValueError('Chọn 1, 2 hoặc 3.')
        args.edit=mode=='2'
        args.variant='B' if mode=='3' else 'A'
    mode=input('Xuất [1] Ảnh xem trước  /  2 MP4: ').strip() or '1'
    if mode not in ('1','2'):
        raise ValueError('Chọn 1 hoặc 2.')
    args.preview=mode=='1'
    batch=existing(args,src if src.is_dir() else src.parent)
    webbrowser.open(batch.as_uri())
    return batch


def choose_with_cold_open(video,words,candidates,args,enabled,channel):
    """Test unused, non-overlapping ranked intervals until the quota is met.
    Cache speech timing locally for the final render of accepted excerpts.
    """
    from peggy_v2 import NoColdOpen
    accepted=[]
    used=set()
    for candidate in candidates:
        pick=dict(candidate)
        pick.update(clip=f'Clip-{len(accepted)+1:02}',channel=channel,topic=args.topic,
                    peggy_version=2,auto_bounds=True,
                    source_id=hd.signature(video)+'-'+str(pick['start'])+'-'+str(pick['end']))
        trial=set(used)
        set_title(pick,args,{},trial)
        pick['opening_bonus']=args.feedback.bonus(channel,'opening','move')
        hits=[]
        try:
            studio.prepare(video,words,pick,enabled,args.short,None,'',
                           not args.srt_only,hits,args.hook_style)
        except NoColdOpen as exc:
            print(f"Đổi đoạn tại {pick['start']:.1f}s · {exc}",flush=True)
            continue
        pick.pop('studio',None)
        accepted.append((video,words,pick,hits))
        used=trial
        if len(accepted)>=args.count:break
    if not accepted:
        raise ValueError('Không còn đoạn phù hợp có Cold Open an toàn. Hãy thử tập khác.')
    if len(accepted)<args.count:
        print(f'Đủ điều kiện {len(accepted)}/{args.count} đoạn có Cold Open.',flush=True)
    return accepted


def main():
    p=argparse.ArgumentParser(description='Spotify Shorts · 9:16')
    p.add_argument('source',nargs='?')
    p.add_argument('--episode',type=int,default=1)
    p.add_argument('--count',type=int)
    p.add_argument('--topic',default='')
    p.add_argument('--captions',choices=['peggy','peggy-compact','ass'],default='peggy',
                   help='Mặc định Peggy nguyên bản. peggy-compact dùng một dòng tô vàng từng từ.')
    p.add_argument('--peggy-version',type=int,choices=(1,2),default=2,help='Phiên bản dựng Studio. Mặc định là Peggy V2.')
    p.add_argument('--font',type=Path,help='Phông chữ riêng cho Peggy')
    p.add_argument('--span',action='store_true',help='Phục hồi SPAN 2×, chậm trên CPU')
    p.add_argument('--provider',choices=['auto','cuda','dml','cpu'],default='auto')
    p.add_argument('--no-grade',action='store_true',help='Giữ nguyên màu gốc')
    p.add_argument('--output',type=Path,default=ROOT/'Ket qua')
    p.add_argument('--preview',action='store_true',help='Xem trước, không xuất MP4')
    p.add_argument('--short',action='store_true',help='Giữ chế độ cũ 32–59 giây')
    p.add_argument('--existing',type=Path,help='MP4 dọc hoặc thư mục clip đã xuất')
    p.add_argument('--existing-menu',action='store_true',help='Menu thêm headline vào clip đã có')
    p.add_argument('--only',default='',help='Mã Desktop, ví dụ K32-2,K32-5 hoặc K32 hoặc ALL')
    p.add_argument('--review-posted',action='store_true',help='Chỉ khi xem trước, cho phép xem cả clip đã đăng')
    p.add_argument('--variant',choices=['A','B'],default='A')
    p.add_argument('--headline-seconds',type=float)
    p.add_argument('--title',help='Tên video riêng cho một clip, độc lập với headline')
    p.add_argument('--classic',action='store_true',help='Quay lại cách chọn và dựng cũ')
    p.add_argument('--bleep',choices=['beep','mute','off'],help='Studio lọc từ tục tiếng Anh và che chữ. Mặc định beep, mute để tắt âm từ đó, off để giữ nguyên.')
    p.add_argument('--library',action='store_true',help='Dựng từ nguồn ngang của bộ 240 clip')
    p.add_argument('--library-root',type=Path,default=ROOT.parent.parent/'work'/'Nine')
    p.add_argument('--disable',default='',help='Tắt từng tính năng, cách nhau bằng dấu phẩy: cold,zoom,silence,dynamic,ending,score,pace,reframe')
    p.add_argument('--hook',help='Chọn 1–2 câu liên tiếp nguyên văn, tối đa 10 giây nếu đủ khoảng nghỉ')
    p.add_argument('--hook-style',choices=['auto',*studio.HOOK_BANDS],default='auto',help='Dạng câu mở theo nội dung, mặc định tự chọn')
    p.add_argument('--text-shade',type=int,choices=range(4),default=0,help='Nền tối mềm quanh phụ đề và headline, độ mờ 0–3 phần trăm')
    p.add_argument('--cut-fillers',action='store_true',help='Thử bỏ âm đệm, từ lặp đã căn âm và có ranh giới rõ')
    p.add_argument('--rank-by-score',action='store_true',help='Tương thích lệnh cũ. Studio đã bật ưu tiên điểm cho tập mới.')
    p.add_argument('--channel',type=str.upper,choices=CHANNELS,help='Mã kênh của tập mới để đối chiếu số liệu')
    p.add_argument('--episode-id',help='Mã tập Spotify cho MP4 đã đổi tên')
    p.add_argument('--analytics',type=Path,default=ROOT/'TikTok.csv',help='Số liệu từ CSV điền theo mẫu')
    p.add_argument('--sample',action='store_true',help='Xuất thử một MP4, không ghi vào lịch xuất')
    p.add_argument('--rerender',action='store_true',help='Dựng lại clip đã xuất trong kho, vẫn tránh clip đã đăng')
    p.add_argument('--smart-headline',action='store_true',help='Dùng đề xuất theo nội dung thay headline có sẵn trong kho')
    p.add_argument('--include-review',action='store_true',help='Cho xuất cả các clip nhiều mốc lọc cần duyệt')
    p.add_argument('--srt-only',action='store_true',help='Bỏ qua nhận dạng tiếng nói cho tập mới')
    p.add_argument('--edit',action='store_true',help='Duyệt và sửa từng câu trước khi dựng')
    group=p.add_mutually_exclusive_group()
    group.add_argument('--headline',help='Đặt câu riêng cho một clip')
    group.add_argument('--headlines',type=Path,help='Bảng headline CSV')
    group.add_argument('--no-headline',action='store_true',help='Tắt headline')
    args=p.parse_args()
    if args.no_grade and args.span:p.error('Bỏ --no-grade trước khi bật SPAN.')
    if args.font and not args.font.is_file():p.error('Không tìm thấy phông chữ đã chọn.')
    args.ledger=history.Ledger()
    args.feedback=insights.Feedback(insights.read(args.analytics))
    if args.sample and (args.preview or args.existing or args.classic or args.existing_menu):
        p.error('--sample cần xuất MP4 từ Studio.')
    if args.rerender and not args.library:p.error('--rerender cần dùng cùng --library.')
    if args.episode_id and not re.fullmatch('[A-Za-z0-9]{22}',args.episode_id):p.error('Mã tập gồm 22 chữ cái và chữ số.')
    if args.episode_id and (not args.source or args.source.startswith('https://')):p.error('--episode-id dùng khi nhập đường dẫn MP4 trên máy.')
    if args.channel and args.library:p.error('Kho có mã kênh cố định. Dùng --only để chọn kênh.')
    if args.smart_headline and (not args.library or args.headline or args.headlines or args.no_headline or args.variant=='B'):
        p.error('--smart-headline dùng riêng với headline gốc trong kho.')
    if args.bleep in ('beep','mute') and (args.existing or args.existing_menu or args.classic):
        p.error('Lọc lời thoại và phụ đề cần Studio với nguồn ngang.')
    if args.review_posted and not (args.preview and args.only and (args.library or args.existing) and not args.existing_menu):
        p.error('--review-posted cần --preview và --only cùng với --library hoặc --existing.')
    off={x.strip().lower() for x in args.disable.split(',') if x.strip()}
    if off-set(studio.FEATURES):p.error('Tính năng không hợp lệ: '+', '.join(sorted(off-set(studio.FEATURES))))
    enabled=set(studio.FEATURES)-off
    if args.peggy_version==2 and 'cold' in off and not (args.classic or args.existing or args.existing_menu):
        p.error('Peggy V2 bắt buộc có Cold Open. Bỏ cold khỏi --disable.')
    if args.cut_fillers:
        if 'silence' in off or args.classic or args.existing:p.error('--cut-fillers cần bật lọc khoảng lặng khi dựng từ video ngang.')
        enabled.add('fillers')
    if args.rank_by_score and ('score' in off or args.classic or args.existing or args.library):
        p.error('--rank-by-score chỉ dùng cho nguồn mới có chấm điểm.')
    if (args.hook_style!='auto' or args.text_shade or args.hook) and (args.classic or args.existing or args.existing_menu):
        p.error('Chọn Studio với nguồn ngang để dùng câu mở hoặc nền chữ.')
    if args.hook_style!='auto' and 'cold' in off:p.error('Cần bật cold để chọn dạng câu mở.')
    if args.hook and (args.classic or 'cold' in off or args.existing):
        p.error('--hook cần bật Cold Open và dùng nguồn ngang.')
    if args.hook and args.srt_only and not args.library:
        p.error('Câu mở cần căn từng từ. Hãy bỏ --srt-only.')
    if args.library and (args.existing_menu or args.existing or args.source or args.classic or args.short):
        p.error('--library chỉ dùng riêng với kho gốc 61–89 giây.')
    if args.title is not None and not hd.clean(args.title):
        p.error('Tên video không được trống.')
    if args.existing_menu:
        return existing_menu(args)
    interactive=not args.source and not args.existing
    if args.headline is not None:
        if not hd.clean(args.headline):
            p.error('Headline không được trống.')
        hd.typeset(args.headline)
    if args.headline_seconds is not None:
        hd.duration_for('',args.headline_seconds)
    if args.variant=='B' and (args.headline or args.no_headline):
        p.error('Chỉ dùng B khi có câu thay thế.')
    if args.library:return library(args,enabled,p)
    if args.existing:
        if args.source:
            p.error('Chỉ chọn một nguồn video.')
        return existing(args,args.output.resolve())
    if args.only:
        p.error('--only cần đi cùng --existing hoặc --library.')
    source=args.source or input('Dán link kênh, tập Spotify hoặc đường dẫn MP4: ').strip().strip('"')
    if args.count is None:
        args.count=1 if args.headline or args.title or args.hook or args.sample else 6
    if interactive:
        args.episode=None
        if not args.classic:
            mode=input('1 Studio tự động / 2 Chỉ xem điểm và mốc cắt / 3 Dựng kiểu cũ [1]: ').strip() or '1'
            if mode not in ('1','2','3'):p.error('Chọn 1, 2 hoặc 3.')
            if mode=='2':args.preview=True
            if mode=='3':
                if args.bleep in ('beep','mute') or args.hook or args.hook_style!='auto' or args.text_shade:
                    p.error('Hãy chọn Studio để dùng lọc lời thoại, câu mở hoặc nền chữ.')
                args.classic=True
        if not (args.headline or args.title or args.hook or args.sample):
            args.count=int(input('Số clip muốn dựng [6]: ') or args.count)
        args.topic=input('Từ khóa ưu tiên (Enter để tự chọn): ').strip()
        if not args.classic and not args.channel:
            args.channel=input('Mã kênh để xem thống kê, Enter tự nhận: ').strip().upper() or None
            if args.channel and args.channel not in CHANNELS:p.error('Mã kênh không hoạt động.')
        if not (args.headline or args.headlines or args.no_headline):
            mode=input('Headline  [1] Tự động  /  2 Duyệt và sửa từng câu  /  3 Tắt: ').strip() or '1'
            if mode not in ('1','2','3'):
                p.error('Chọn 1, 2 hoặc 3.')
            args.edit=mode=='2'
            args.no_headline=mode=='3'
    if not 1<=args.count<=20 or (args.episode is not None and args.episode<1):
        p.error('Chọn 1–20 clip và số tập từ 1.')
    if (args.headline or args.title or args.hook) and args.count!=1:
        p.error('Dùng --headlines cho nhiều clip.')
    out=args.output.resolve()
    video=acquire(source,out,args.episode)
    if not args.classic:
        check_source(video)
    words=transcript(video)
    rescore=not args.classic and 'score' in enabled
    candidates=rank(words,10000 if not args.classic else args.count,args.topic,args.short)
    if not args.classic:
        episode,sub,file_id=history.identify(video,words,args.episode_id)
        candidates,reasons=args.ledger.eligible(candidates,episode,sub,file_id)
        print('Đã loại trùng theo thời gian và lời thoại:',reasons,flush=True)
        channel=args.channel or next((r['channel'] for r in history.source_rows() if r['episode']==episode),'')
    if args.hook:
        needle=' '+hd.key(args.hook)+' '
        candidates=[x for x in candidates if needle in ' '+hd.key(x['text'])+' ']
        if not candidates:p.error('Không có đoạn phù hợp chứa câu mở này.')
        if not rescore:candidates=candidates[:1]
    auto_cold=(not args.classic and args.peggy_version==2 and not
               (args.hook or args.headline or args.headlines or args.title or args.edit))
    limit=len(candidates) if auto_cold else args.count
    picks=candidates if args.classic else editor.select(candidates,limit,args.feedback,channel,
            args.topic,safe=not args.include_review and args.bleep!='off',rescore=rescore,version=args.peggy_version)
    if not picks:
        raise ValueError('Không còn đoạn đủ dài phù hợp với lịch và bộ lọc. Hãy bỏ từ khóa hoặc thử tập khác.')
    if auto_cold:
        jobs=choose_with_cold_open(video,words,picks,args,enabled,channel)
        batch=new_folder(out,video.stem)
        studio_batch(jobs,args,enabled,batch)
        if interactive:webbrowser.open(batch.as_uri())
        return batch
    if len(picks)<args.count:print(f'Đủ điều kiện {len(picks)}/{args.count} đoạn.',flush=True)
    entries=hd.load_csv(args.headlines) if args.headlines else {}
    used=set()
    for i,pick in enumerate(picks,1):
        fingerprint=hd.signature(video)+'-'+str(pick['start'])+'-'+str(pick['end'])
        pick.update(clip=f'Clip-{i:02}',source_id=fingerprint)
        if not args.classic:pick.update(channel=channel,topic=args.topic)
        set_title(pick,args,entries,used,args.edit)
    batch=new_folder(out,video.stem)
    if not args.classic:
        studio_batch([(video,words,pick,None) for pick in picks],args,enabled,batch)
        if interactive:webbrowser.open(batch.as_uri())
        return batch
    used_files=set()
    for pick in picks:
        pick['filename']=hd.file_stem(pick['video_title'],used_files,min(100,242-len(str(batch))))+'.mp4'
    save_picks(batch,picks)
    for pick in picks:
        print(pick['clip'],pick['start'],pick['headline'] or '(tắt headline)',flush=True)
        if not args.preview:
            render(video,words,pick,batch/pick['filename'])
            pick['output']=pick['filename']
            if pick.get('layout',{}).get('check_position'):
                print('Nên xem lại vị trí chữ ở',pick['clip'],flush=True)
            save_picks(batch,picks)
    if interactive:
        webbrowser.open(batch.as_uri())
    return batch


if __name__=='__main__':
    try:
        main()
    except (ValueError, OSError, RuntimeError, sp.SubprocessError, cv2.error) as exc:
        sys.exit(str(exc))
