from pathlib import Path
import sys
import unittest

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
for folder in (ROOT,ROOT/'core'):
    sys.path.insert(0,str(folder))
import studio_edit as st
import peggy_v2 as v2
import portrait
import peggy_words

class Audio:
    floor=-44
    def __init__(self,db=-70):
        self.db=db
    def dbs(self,a,b):
        return np.full(8,self.db,dtype=float)

def words(*lines):
    out=[]
    for t,s in lines:
        for i,w in enumerate(s.split()):
            out.append(dict(word=' '+w,start=t+i*.31,end=t+i*.31+.27,confidence=.98,energy=2))
    return out

class EditTests(unittest.TestCase):
    def setUp(self):
        self.text=words((.1,"I want to read you the synopsis."),(3.2,"We were only children."),
                  (5.3,"When someone leaves without a word, your whole world feels different."),
                  (9.4,"I struggled with feelings of abandonment."),
                  (12.2,"My family helped me through grief."),(16.2,"I learned to find peace."))
    def decide(self,source=None,db=-70,avoid=(),end=600):
        return v2.choose(source or self.text,Audio(db),0,end,'When someone leaves without a word','auto',avoid,0)
    def test_guarded_promotion_moves_once(self):
        h,p=self.decide()
        self.assertIsNotNone(h)
        spans=[(h['a'],h['b'])]+st.subtract([(0,600)],h['a'],h['b'])
        new=st.time_words(self.text,spans)
        self.assertEqual(st.length(spans),600)
        self.assertEqual(st.join(new[:h['words']]),h['line'])
        self.assertCountEqual([w['word'] for w in self.text],[w['word'] for w in new])
        self.assertEqual(p['decision'],'stronger_opener')
    def test_no_cuts_on_active_audio(self):
        self.assertIsNone(self.decide(db=-14)[0])
        self.assertIsNone(v2.seam(Audio(),3.,3.04))
    def test_no_spoiler_or_filtered_move(self):
        self.assertIsNone(self.decide(avoid=[(5.4,6.2)])[0])
        self.assertIsNone(self.decide(end=340)[0])
    def test_cant_orphan_answer(self):
        self.text[10]['word']=' children?'
        self.assertIsNone(self.decide()[0])
    def test_reject_unaligned(self):
        for w in self.text:w['confidence']=.05
        self.assertIsNone(self.decide()[0])
    def test_full_phrases_and_budget(self):
        a=words((.3,'Is it sitting down?'),(2.3,'Focus on the next step, not the whole staircase.'),(6.8,'I learned that lesson.'),(9.,'We finally made it.'))
        trim=lambda end:v2.trim_warmup(a,Audio(),0,end,1830,'One step at a time','auto',())
        self.assertEqual(trim(1840),0)
        self.assertGreater(trim(2250),0)
    def test_cues_and_caption_frame(self):
        c=portrait.timed_cues(self.text,19,[(4.,8.)],compact=True)
        self.assertEqual([x['text'] for r in c for x in r['words']],[w['word'].strip() for w in self.text])
        self.assertTrue(all(1<=len(r['words'])<=4 and r['slot']=='single' for r in c))
        self.assertTrue(all(a['end']<=b['start'] for a,b in zip(c,c[1:])))
        renderer=peggy_words.SpokenTitles(540,960,c,ROOT/'core/fonts/Montserrat-ExtraBold.ttf',.655)
        image=np.zeros((960,540,3),np.uint8)
        a=renderer.draw(image.copy(),.22)
        b=renderer.draw(image.copy(),.53)
        self.assertTrue(np.any(a!=b))
        self.assertTrue(a[540:720].any())
        self.assertFalse(a[:500].any())
        self.assertFalse(renderer.draw(image.copy(),20).any())
    def test_research_signals(self):
        a=v2.structure('The first week was hard. But I tried again. That is what I learned.')
        self.assertTrue(a['turn'] and a['finish'])
        self.assertEqual(v2.profile('He told a funny joke and everyone laughed.'),'comedy')
        self.assertEqual(v2.profile('I had a disagreement.',requested='debate'),'debate')

if __name__=='__main__':unittest.main()
