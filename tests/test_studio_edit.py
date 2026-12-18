"""Offline regression tests. Run python -m unittest discover -s tests."""
import sys
from pathlib import Path
import tempfile
import unittest
import wave
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'core'))
import studio_edit as studio
import subtitles
import speech_filter
import pacing

class Clip:
    loud=-18.
    def edge(self,t,*args):return round(30*t),-50.
    def breath(self,t,after,limit):return round((t+(.15 if after else -.05))*30)

def fake_words(sentences):
    words=[]
    for t,d,line in sentences:
        split=line.split()
        for n,s in enumerate(split):
            words.append(dict(word=' '+s,start=t+d*n/len(split),end=t+d*(n+1)/len(split),
                              confidence=.94,section=0,section_end=75.,energy=0.))
    return words

def case():
    return fake_words([(0,3,'There was some other stuff going on.'),
                       (10,3,'Why did the joke fail on stage?'),
                       (13.22,5,'Everybody had heard my joke at the rehearsal already.'),
                       (21,4,'Several comedians took the train back to Chicago.'),
                       (54,4,'The last thing we saw was the station.')])

def prepare(seconds=75):
    total=int(seconds*30)
    ws=fake_words([(i,1.85,'Seven amazing plays in the league.')for i in range(0,int(seconds)-2,2)])
    for w in ws:w['section_end']=seconds
    plan=dict(spans=[(90,90+total)],cold_open='original',seconds=seconds,opening_seconds=3.,
              zoom_candidates=[dict(peak=40.)],speech_filter=dict(ranges=[dict(start=26.,end=26.5)]))
    pick=dict(clip='test',seconds=4.,headline='Sports',studio=plan)
    return pick,ws

class Openings(unittest.TestCase):
    def test_pair(self):
        ws=case()
        o,meta=studio.choose_opening(ws,Clip(),0,1800,context='The joke on stage',style='comedy')
        self.assertEqual(meta['kind'],'comedy')
        self.assertTrue(o and 6<=(o['b']-o['a'])/30<=10)
        self.assertIn('rehearsal',o['line'])
        span=(o['a'],o['b'])
        spans=[span]+studio.subtract([(0,1800)],*span)
        out=studio.time_words(ws,spans)
        self.assertEqual(studio.length(spans),1800)
        self.assertCountEqual([w['word']for w in ws],[w['word']for w in out])
        self.assertEqual(out[0]['word'],' Why')
    def test_no_cut_without_alignment(self):
        ws=case()
        for w in ws:w.pop('confidence')
        self.assertIsNone(studio.choose_opening(ws,Clip(),0,1800,context='The joke on stage')[0])
        with self.assertRaises(ValueError):
            studio.choose_opening(ws,Clip(),0,1800,forced='Why did the joke fail on stage?')
    def test_no_cut_over_bleep(self):
        self.assertIsNone(studio.choose_opening(case(),Clip(),0,1800,context='The joke on stage',
            style='comedy',avoid=[(14,14.5)])[0])
    def test_respect_strong_opening(self):
        ws=case()
        ws[0]['word']=' Why'
        ws[6]['word']=' now?'
        self.assertEqual(studio.choose_opening(ws,Clip(),0,1800,context='The joke on stage')[1]['decision'],'strong_original')

class Clock(unittest.TestCase):
    def test_srt_boundary_after_lending_time(self):
        tokens=[dict(start=a,end=b,word=k,section=0,section_end=2.5)
                for a,b,k in [(0.,.012,'Wow!'),(.13,1.3,'Here.'),(1.375999,2.42,'Sure.')]]
        groups=subtitles._studio_blocks(tokens,2.5,5,1.4)
        self.assertEqual(len(groups),3)
        self.assertEqual(groups[1][-1]['end'],groups[2][0]['start'])

    def test_floor(self):
        for length in [32,33,61,61.2,75,88]:
            pick,words=prepare(length)
            duration=pacing.schedule(pick,words,Clip(),set(studio.FEATURES),length<60)
            rows=pick['studio']['pacing']
            self.assertEqual(len(rows),4)
            self.assertGreaterEqual(duration,32 if length<60 else 61)
            self.assertLessEqual(duration,length)
            self.assertTrue(all(1<=r['rate']<=1.05 for r in rows))
            self.assertAlmostEqual(pacing.frame_at(rows,0),0)
            self.assertAlmostEqual(pacing.frame_at(rows,round(length*30)),round(duration*30))
            self.assertEqual(pick['studio']['speech_filter']['ranges'][0]['start'],pacing.seconds_at(rows,26.))
            self.assertEqual(pick['studio']['headline_seconds'],pacing.seconds_at(rows,4.))
            self.assertEqual(pick['studio']['zoom_candidates'][0]['peak'],pacing.seconds_at(rows,40.))
            self.assertTrue(all(w['start']<w['end']<=duration+.0001 for w in words))
            self.assertTrue(all(i['end']<=j['start'] for i,j in zip(words,words[1:])))
    def test_off_and_face_guard(self):
        pick,words=prepare()
        self.assertEqual(pacing.schedule(pick,words,Clip(),set()),75)
        rows=pick['studio']['pacing']
        self.assertEqual(pacing.crop_at(rows,2,[(300,200,64)]),1)
        pick,words=prepare()
        pacing.schedule(pick,words,Clip(),set(studio.FEATURES))
        rows=pick['studio']['pacing']
        for points in [[],[(80,5,90)],[(55,166,151)],[(90,135,61),(415,160,64)]]:
            self.assertEqual(pacing.crop_at(rows,2,points),1.)
        self.assertGreater(pacing.crop_at(rows,2,[(320,180,75)]),1.)
        self.assertTrue(all(abs(pacing.crop_at(rows,t/30,[(320,180,75)])-
                              pacing.crop_at(rows,(t-1)/30,[(320,180,75)]))<.002 for t in range(1,2100)))
    def test_pcm_length_pitch_and_sync(self):
        sr=48000
        tone=(4400*np.sin(2*np.pi*320*np.arange(12*sr)/sr)).astype('<i2')
        rates=[1.01,1.02,1.04,1.05]
        rows=[]
        x=0
        for i,rate in enumerate(rates):
            count=round(90/rate)
            rows.append(dict(start=i*90,end=i*90+90,out_start=x,out_end=x+count,rate=90/count))
            x+=count
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as d:
            path=Path(d)/'tempo.wav'
            with wave.open(str(path),'wb') as f:
                f.setparams((2,2,sr,0,'NONE','not compressed'))
                f.writeframes(np.repeat(tone,2).tobytes())
            pacing.retime_wav(path,rows)
            mark=pacing.seconds_at(rows,10.)
            speech_filter.filter_wav(path,[dict(start=mark,end=mark+.35,reason='test',review=False)])
            with wave.open(str(path),'rb') as f:
                self.assertEqual(f.getnframes(),x*1600)
                out=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2)
            for t,frequency in [(1,320),(4,320),(7,320),(10.5,320),(mark+.02,880)]:
                offset=round(t*sr)
                data=out[offset:offset+sr//4,0]
                self.assertAlmostEqual(4*np.argmax(abs(np.fft.rfft(data))),frequency,delta=4)

if __name__=='__main__':unittest.main()
