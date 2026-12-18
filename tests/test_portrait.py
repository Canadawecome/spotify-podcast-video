"""Regression checks independent of Spotify, account data and downloaded weights."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from portrait import compose, Finish, timed_cues
from studio import PortraitLayout
from peggy_doc import AUTO, LIB, MANUAL, command, stamp
import shorts


class FramingTests(unittest.TestCase):
    def test_pause_inside_a_word_interpolated_from_a_long_line(self):
        class Audio:
            floor=-41.
            def gaps(self):return [(4.30,6.20)]
            def dbs(self,a,b):return np.full(140,-60.)
        words=[dict(start=3.74,end=4.12,word=' Ask',aligned=True),
               dict(start=4.12,end=6.42,word=' How'),
               dict(start=6.42,end=6.58,word=' do',aligned=True)]
        bad=[[5.98,6.42,' How',.42]]
        shorts.studio.repair_pause_anchors(words,bad,Audio())
        self.assertEqual(words[1]['start'],4.12)
        shorts.studio.repair_pause_anchors(words,[[5.98,6.42,' How',.91]],Audio())
        self.assertAlmostEqual(words[1]['start'],6.15)
        edited=shorts.studio.time_words([dict(w,energy=1.) for w in words],[(0,136),(179,210)])
        self.assertEqual([w['word'].strip() for w in edited],['Ask','How','do'])
        self.assertGreater(edited[1]['start'],edited[0]['end'])
        self.assertLess(edited[1]['end']-edited[1]['start'],.4)

    def test_lane_changes_even_in_the_middle_of_a_caption(self):
        cues=timed_cues([dict(start=0.,end=1.,word='Hello')],1.,[(0,.4)])
        f=Finish(cues,look=False)
        image=np.zeros((1920,1080,3),np.uint8)
        for split,t,row in [(True,.3,960),(False,.6,1325)]:
            out=f.stamp(image,split,t)
            pos=np.nonzero(out.max(axis=2)>80)[0]
            self.assertGreater(pos.size,0)
            self.assertLess(abs(pos.mean()-row),80)

    def test_async_frame_order(self):
        images=[np.full((32,48,3),i,np.uint8) for i in range(8)]
        source=((i/30.,im,[],1.) for i,im in enumerate(images))
        f=Finish([],look=False)
        with patch.object(shorts,'_frames_for_grade',return_value=source):
            out=[(round(t*30),int(im[960,540,0])) for t,im in
                 shorts.edited_frames(None,[],{},[],finish=f)]
        self.assertEqual(out,[(i,i) for i in range(8)])
        self.assertEqual(f.frames,8)

    def test_single_is_not_center_crop(self):
        frame=np.zeros((360,640,3),np.uint8)
        frame[120:200,70:150,2]=255
        canvas=compose(frame,[[110,160,80]],size=(180,320))
        self.assertEqual(canvas.shape,(320,180,3))
        self.assertEqual(canvas[143,90,2],255)
        rows,cols=np.where(canvas[:,:,2]>120)
        self.assertLess(abs(int(np.ptp(rows))-int(np.ptp(cols))),3)

    def test_pair_never_stretches(self):
        im=np.zeros((360,640,3),np.uint8)
        im[:,:320,2]=240
        im[:,320:,0]=210
        img=compose(im,[[495,170,48],[130,170,48]],size=(180,320))
        self.assertGreater(img[65,90,2],220)
        self.assertGreater(img[255,90,0],200)

    def test_square_fits_with_no_detection(self):
        im=np.full((320,320,3),180,np.uint8)
        img=compose(im,[],size=(180,320))
        self.assertTrue((img[70:250]==180).all())
        self.assertTrue((img[:70]<100).all())

    def test_portrait_keeps_original_composition(self):
        im=np.random.default_rng(0).integers(0,255,size=(320,180,3),dtype=np.uint8)
        self.assertTrue(np.array_equal(im,compose(im,[[1,200,77]],size=(180,320))))

    def test_no_model_picture(self):
        f=Finish([],look=False)
        out=f.draw(np.zeros((360,640,3),np.uint8),[],0.)
        self.assertEqual(out.shape,(1920,1080,3))
        self.assertEqual(f.report()['frames'],1)

    def test_captions_respect_edits_and_seam(self):
        words=[dict(word=' '+s,start=i*.32,end=(i+1)*.32,section=int(i>=3))
               for i,s in enumerate('This is *** What happens next?'.split())]
        cues=timed_cues(words,1.92,[(0.,.7)])
        self.assertEqual(cues[0]['y'],.50)
        self.assertIn('***',' '.join(c['text'] for c in cues))
        self.assertTrue(all(0<=c['start']<c['end']<=1.92 for c in cues))
        self.assertFalse(any(c['start']<.96<c['end'] for c in cues))

    def test_explicit_manual_framing(self):
        self.assertEqual(PortraitLayout('',5,2,'fit').at(5.1),[])
        self.assertEqual(len(PortraitLayout('',5,2,'center').at(5.1)),1)


class EntryTests(unittest.TestCase):
    def test_ui_commands(self):
        url='https://open.spotify.com/episode/'+'a'*22+'?si=test'
        args,_=command(AUTO,url,'.','1','test','Headline','Peggy',True,True)
        self.assertIn(url,args)
        self.assertIn('--sample',args)
        self.assertIn('beep',args)
        with self.assertRaises(ValueError):command(AUTO,url,'.','6','','','Peggy',True,True)
        args,_=command(LIB,'K27-6','.','','','','Nhanh',True,True)
        self.assertIn('--library',args)
        self.assertIn('--no-grade',args)
        self.assertEqual(stamp('1:02:03.5'),3723.5)
        with self.assertRaises(ValueError):stamp('1:60')

    def test_brackets_in_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'file [1].mp4'
            f.with_suffix('.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nHello!\n',encoding='utf8')
            self.assertEqual(shorts.transcript(f)[0]['word'].strip(),'Hello!')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_manual_cut_has_sound_and_square_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'wide sample.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=640x360:r=12:d=2',
                            '-f','lavfi','-i','sine=frequency=310:duration=2','-c:a','aac','-c:v','libx264',str(f)],check=True)
            shorts.check_source(f)
            args,target=command(MANUAL,str(f),tmp,'0.5','1','','Nhanh',True,True)
            subprocess.run(args+['--no-subs'],cwd=Path(__file__).resolve().parents[1],check=True)
            data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(target)]))
            v,a=data['streams']
            self.assertEqual((v['width'],v['height'],int(v['nb_frames'])),(1080,1920,12))
            self.assertEqual(a['codec_type'],'audio')
            self.assertLess(abs(float(a['duration'])-1),.05)
            self.assertIn(v.get('sample_aspect_ratio','1:1'),('1:1','N/A'))


if __name__=='__main__':unittest.main()
