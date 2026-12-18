"""Master stereo voice and verify the decoded delivery file, including AAC delay."""
import json
import math
import re
import subprocess as sp
import wave
import numpy as np
import speech_filter

NORMAL='loudnorm=I=-17:TP=-2.2:LRA=11:print_format=json'

def scan(path,video=False):
    cmd=['ffmpeg','-nostdin','-v','info','-nostats','-hide_banner','-xerror','-i',str(path)]
    if video:cmd+=['-vf','scale=270:480,blackdetect=d=0.38:pix_th=0.10,freezedetect=n=-54dB:d=1.8']
    else:cmd+=['-vn']
    cmd+=['-af','silencedetect=n=-52dB:d=1.35,'+NORMAL,'-f','null','-']
    r=sp.run(cmd,stdout=sp.DEVNULL,stderr=sp.PIPE)
    log=r.stderr.decode('utf8','replace')
    found=re.findall(r'\{\s*"input_i".*?\}',log,re.S)
    if r.returncode or not found:raise ValueError('Không đo được âm lượng hoặc giải mã lỗi. '+log[-350:])
    profile=json.loads(found[-1])
    profile={k:float(v) for k,v in profile.items() if k!='normalization_type'}
    if not all(math.isfinite(profile[k]) for k in ('input_i','input_tp','input_lra','input_thresh','target_offset')):
        raise ValueError('Âm thanh trống hoặc không đo được độ lớn.')
    events={}
    for k,pattern in [('black',r'black_start:\s*([\d.]+)'),('freeze',r'freeze_start:\s*([\d.]+)'),('silence',r'silence_start:\s*([\d.]+)')]:
        events[k]=[float(x) for x in re.findall(pattern,log)]
    return profile,events

def master(path,plan):
    src,_=scan(path)
    with wave.open(str(path),'rb') as f:n=f.getnframes()
    if n!=plan['frames']*1600:raise ValueError('Độ dài bản phối chưa khớp video.')
    spec=NORMAL+(':measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}'
                 ':measured_thresh={input_thresh}:offset={target_offset}:linear=true').format(**src)
    spec+=f',aresample=48000,apad=whole_len={n},atrim=end_sample={n}'
    tmp=path.with_name('master.wav')
    sp.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-af',spec,'-ar','48000','-ac','2','-c:a','pcm_s16le',str(tmp)],check=True)
    tmp.replace(path)
    filt=plan['speech_filter']
    speech_filter.filter_wav(path,filt['ranges'],filt['mode'])
    plan['audio_master']=dict(input_lufs=src['input_i'],input_peak=src['input_tp'],target=-17.)

def sync(mp4,wav):
    # Correlate the decoded voice with the timed PCM at three points.
    with wave.open(str(wav),'rb') as f:
        ref=np.frombuffer(f.readframes(f.getnframes()),'<i2').reshape(-1,2).mean(axis=1)[::6]
    raw=sp.check_output(['ffmpeg','-nostdin','-v','error','-i',str(mp4),'-vn','-ar','48000','-ac','2','-f','s16le','-'])
    out=np.frombuffer(raw,'<i2').reshape(-1,2).mean(axis=1)[::6]
    offsets=[]
    for p in (.06,.5,.94):
        a=round(len(ref)*p)
        win=ref[a:a+10000]
        if np.std(win)<15:continue
        other=out[a-1200:a+len(win)+1200]
        if len(other)<len(win):continue
        pos=int(np.argmax(np.correlate(other,win,'valid')))-1200
        offsets.append(round(pos/8,2))
    return offsets

def verify(path,wav,plan):
    src,events=scan(path,True)
    post=src['input_i']
    peak=src['input_tp']
    # One bounded correction of audio only. Preserve the encoded frames.
    if not -18<=post<=-16 or peak>-1:
        adjust=max(-4,min(4,-17-post))
        fixed=path.with_name('corrected.mp4')
        sp.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-i',str(wav),
                '-map','0:v','-map','1:a','-c:v','copy','-af',
                f'volume={adjust:.3f}dB,alimiter=limit=0.765:attack=5:release=90:level=false:latency=true',
                '-ar','48000','-c:a','aac','-b:a','192k','-movflags','+faststart',str(fixed)],check=True)
        fixed.replace(path)
        src,events=scan(path,True)
        post,peak=src['input_i'],src['input_tp']
    offsets=sync(path,wav)
    notes=[]
    if not -18<=post<=-16 or peak>-1:notes.append('Đo lại mức âm sau AAC')
    if events['black']:notes.append('Có đoạn tối')
    if events['freeze']:notes.append('Có đoạn hình đứng')
    if events['silence']:notes.append('Có đoạn mất tiếng hoặc khoảng lặng dài')
    if not offsets or max(map(abs,offsets))>40:notes.append('Kiểm tra đồng bộ với bản phối')
    plan['qc']=dict(lufs=post,dbtp=peak,offset_ms=offsets,**events,issues=notes,status='review' if notes else 'pass')
    plan['review'].extend(notes)
    if not offsets or max(map(abs,offsets))>80 or peak>=0 or not -20<=post<=-14:
        raise ValueError('Bản xuất không đạt kiểm tra tiếng hoặc đồng bộ. '+str(plan['qc']))
