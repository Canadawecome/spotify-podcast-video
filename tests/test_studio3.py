import sys
from pathlib import Path
import tempfile
import unittest
import json
import wave
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import shorts as sh
from shorts import history,insights,speakers,editor,speech_filter,quality,subtitles

class Editorial(unittest.TestCase):
    def test_filter(self):
        for line in ('I love Jesus Christ!','God bless you.','I thank God!','We pray to Jesus Christ.'):
            self.assertEqual(speech_filter.clean_text(line),line)
        for line in ("For Christ’s sake!", "For God's sake!", "f***ing", "Oh my God!",'Fuck Jesus Christ!'):
            self.assertIn('***',speech_filter.clean_text(line))
        self.assertEqual(speech_filter.rules(['for','Christ’s','sake!'],['!for christ sake']),{})
        self.assertEqual(len(speech_filter.rules(['one','two','three'],['two three'])),2)

    def test_safe_default(self):
        picks=[dict(predicted_score=100,text='What the fuck is that? Oh shit. That was a damn mistake.'),
               dict(predicted_score=10,text='Why did you start? I learned something amazing.')]
        good=editor.select(picks,1,insights.Feedback([]),'K27')
        self.assertEqual(good[0]['predicted_score'],10)
        self.assertGreater(editor.evaluate(picks[0]['text'])['penalty'],25)

    def test_payoff(self):
        prior='A conversation in Paris about percentages and expectations convinced friends that effort mattered.'
        self.assertTrue(editor.pivot('And he was right.','This gray hair makes your eyes look really blue.',prior))
        self.assertTrue(editor.pivot('We ended there.',"By the way, who made dinner?",prior))
        self.assertFalse(editor.pivot('It was wrong.',"Here's what I suggest you do with those differences.",prior))

    def test_readable(self):
        ws=[dict(start=i*.15,end=(i+1)*.15,word=w,section=0,section_end=2.) for i,w in enumerate('The conversation you already had in your head'.split())]
        groups=subtitles._studio_blocks(ws,2.,17,1.4)
        self.assertEqual(sh.studio.join(ws),sh.studio.join(sum(groups,[])))
        self.assertTrue(all(l[-1]['end']<=r[0]['start'] for l,r in zip(groups,groups[1:])))
        self.assertTrue(all(len(subtitles._lines(g,[w['word'] for w in g],'\n').splitlines())<=2 for g in groups))

class Speaker(unittest.TestCase):
    def test_conservative(self):
        self.assertEqual(speakers.decide([(True,9,1)]*12),0)
        self.assertIsNone(speakers.decide([(False,1,9)]*12))
        self.assertIsNone(speakers.decide([(True,7,6)]*12))
        self.assertIsNone(speakers.decide([(True,3,12)]*4))
    def test_stable(self):
        t=speakers.Track(None,0)
        t.by_scene[0]=[(n,True,1,10) for n in range(3,90,3)]
        pair=[[124,160,70],[482,154,70]]
        result={0:pair}
        self.assertEqual(t.apply(result,90),[0])
        self.assertEqual(result[0],[pair[1]])

class Library(unittest.TestCase):
    def test_dedupe(self):
        words=' '.join('detail'+str(i) for i in range(65))
        a=dict(episode='abc',start=0,end=80,prints=set(history.fingerprints(words)))
        self.assertEqual(history.overlaps(a,dict(a,start=60,end=140,prints=set())),'time')
        self.assertEqual(history.overlaps(a,dict(a,start=61,end=141,prints=set())),'')
        self.assertEqual(history.overlaps(a,dict(a,episode='def',start=500,end=580)),'text')
    def test_storage(self):
        with tempfile.TemporaryDirectory() as td:
            ledger=history.Ledger(Path(td))
            text=' '.join('evidence'+str(i) for i in range(66))
            item=dict(episode='dummy',source_id='test',clip='test',start=10,end=84,video_title='Example',headline='Example title',text=text,studio=dict(cold_open='original',seconds=74,opening_profile=dict(kind='story')))
            self.assertFalse(ledger.recent())
            ledger.commit(item)
            self.assertIn('test',ledger.recent())
            self.assertFalse(ledger.eligible([dict(item)],'dummy','','')[0])
            with self.assertRaises(ValueError):ledger.commit(item)
    def test_index(self):
        if not (sh.ROOT/'sources.json').exists():
            self.assertEqual(history.source_rows(),[])
            return
        catalog=sh.Catalog()
        self.assertEqual(set(catalog.by_id),set(history.sources()['segments']))
        for sid,row in history.sources()['segments'].items():
            self.assertEqual(catalog.by_id[sid]['clip'],row['clip'])
            self.assertNotIn(row['channel'],sh.RETIRED)

class Metrics(unittest.TestCase):
    def test_thresholds(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'metrics.csv'
            records=[dict(source_id=str(n),channel='K27',views=100+n,seconds=70,avg_watch_s=32 if n<3 else 18,
                       completion_pct=36 if n<3 else 15,age_hours=24,headline='Test',opening='move' if n<3 else 'original')
                       for n in range(6)]
            insights.write_template(path,records)
            data=insights.read(path)
            self.assertEqual(insights.Feedback(data[:5]).bonus('K27','opening','move'),0)
            feedback=insights.Feedback(data)
            self.assertGreater(feedback.bonus('K27','opening','move'),0)
            self.assertEqual(feedback.bonus('K26','opening','move'),0)
            data[0]['age']=168
            self.assertEqual(insights.Feedback(data).bonus('K27','opening','move'),0)

class Audio(unittest.TestCase):
    def test_normalize_and_mute(self):
        with tempfile.TemporaryDirectory() as td:
            wav=Path(td)/'mix.wav'
            samples=48000*4
            x=(800*np.sin(np.arange(samples)*2*np.pi*333/48000)).astype('<i2')
            with wave.open(str(wav),'wb') as f:
                f.setparams((2,2,48000,0,'NONE','not compressed'))
                f.writeframes(np.repeat(x,2).tobytes())
            plan=dict(frames=120,speech_filter=dict(mode='mute',ranges=[dict(start=2,end=2.24,reason='test',review=False)]))
            quality.master(wav,plan)
            with wave.open(str(wav),'rb') as f:
                self.assertEqual(f.getnframes(),samples)
                values=np.frombuffer(f.readframes(samples),'<i2').reshape(-1,2)
            self.assertFalse(values[96000:107520].any())
            self.assertGreater(values.max(),x.max())
            measured,_=quality.scan(wav)
            self.assertTrue(-18<measured['input_i']<-16)

if __name__=='__main__':unittest.main()
