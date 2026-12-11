import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import formtools
import mediatools
import radial_menu
import runner
import video

FFMPEG = mediatools.find_tool('ffmpeg')


@unittest.skipUnless(FFMPEG and mediatools.find_tool('ffprobe'), 'FFmpeg/ffprobe não instalados')
class VideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_dir = tempfile.TemporaryDirectory()
        cls.source = Path(cls.source_dir.name) / 'clipe ção.mp4'
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=duration=6:size=320x240:rate=25', '-f', 'lavfi', '-i', 'sine=duration=6',
                        '-c:v', 'mpeg4', '-g', '25', '-c:a', 'aac', '-shortest', str(cls.source)], check=True, timeout=90, stdin=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):
        cls.source_dir.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def job(self, target, source=None, **options):
        source = source or self.source
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        out = runner.run_job({'target': target, 'paths': [str(source)], 'output': str(self.dir), **options}, timeout=300)
        self.assertEqual(before, hashlib.sha256(source.read_bytes()).hexdigest(), 'o original mudou')
        return [Path(p) for p in out]

    def test_remux_and_reencode(self):
        for options, codec in (({'video_format': 'copy-mkv'}, 'mpeg4'), ({'video_format': 'mpeg4', 'video_height': '480', 'video_rotate': '90'}, 'mpeg4'),
                               ({'video_format': 'webm'}, 'vp9')):
            with self.subTest(**options):
                info = video.probe(self.job(formtools.VIDEO_CONVERT, **options)[0])
                self.assertEqual(info['video']['codec_name'], codec)
                self.assertEqual(len(info['audio']), 1)
                self.assertAlmostEqual(info['duration'], 6, delta=0.5)
                if options.get('video_rotate'):
                    self.assertEqual((info['video']['width'], info['video']['height']), (240, 320))
        with self.assertRaises(ValueError):
            self.job(formtools.VIDEO_CONVERT, video_format='copy-mp4', video_rotate='90')

    def test_cut_and_split(self):
        for precision in ('copy', 'exact'):
            [out] = self.job(formtools.VIDEO_CUT, video_start=2, video_end=4, video_cut=precision)
            self.assertAlmostEqual(video.probe(out)['duration'], 2, delta=1.1)
        parts = self.job(formtools.VIDEO_CUT, video_mode='parts', video_part=2, video_cut='exact')
        self.assertEqual(len(parts), 3)
        for bad in ({'video_start': 5, 'video_end': 3}, {}, {'video_start': 100}, {'video_mode': 'parts', 'video_part': 60}):
            with self.subTest(**bad), self.assertRaises(ValueError):
                self.job(formtools.VIDEO_CUT, **bad)

    def test_audio_frame_gif_speed_info(self):
        for action in ('mp3', 'm4a', 'wav'):
            [out] = self.job(formtools.VIDEO_AUDIO, video_audio=action)
            self.assertEqual(out.suffix, '.' + action)
            self.assertAlmostEqual(video.probe(out)['duration'], 6, delta=0.5)
        [silent] = self.job(formtools.VIDEO_AUDIO, video_audio='remove')
        self.assertEqual(video.probe(silent)['audio'], [])
        from PIL import Image
        for kind in ('png', 'jpg'):
            [frame] = self.job(formtools.VIDEO_FRAME, video_time=3, video_image=kind)
            with Image.open(frame) as image:
                self.assertEqual(image.size, (320, 240))
        [gif] = self.job(formtools.VIDEO_GIF, video_start=1, video_length=2, video_width='320')
        with Image.open(gif) as image:
            self.assertEqual((image.format, image.is_animated, image.n_frames), ('GIF', True, 20))
        for speed, expected in (('2', 3), ('4', 1.5), ('0.5', 12)):
            [fast] = self.job(formtools.VIDEO_SPEED, video_speed=speed)
            self.assertAlmostEqual(video.probe(fast)['duration'], expected, delta=0.6)
        self.assertIn('320×240', self.job(formtools.VIDEO_INFO)[0].read_text('utf-8'))

    def test_hostile_inputs_create_nothing(self):
        junk = self.dir / 'lixo.mp4'
        junk.write_bytes(b'nada' * 100)
        playlist = self.dir / 'lista.mp4'
        playlist.write_text(f"#EXTM3U\n#EXTINF:1,\n{self.source}\n#EXT-X-ENDLIST\n")
        for path in (junk, playlist):
            before = set(self.dir.iterdir())
            with self.assertRaises(ValueError):
                self.job(formtools.VIDEO_CONVERT, path)
            self.assertEqual(before, set(self.dir.iterdir()))

    def test_wheel(self):
        labels = [a.label for a in radial_menu.actions_for_file(Path('a.mp4'))]
        self.assertEqual(len(labels), 8)


if __name__ == '__main__':
    unittest.main()
