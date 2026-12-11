import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import engine
import formtools
import radial_menu
import runner
import subtitles

SRT = '1\n00:00:01,000 --> 00:00:03,000\n<i>Olá, mundo</i>\n\n2\n00:00:02,500 --> 00:00:04,000\nSegunda fala\n'


class SubtitleCoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def file(self, name, text, encoding='utf-8'):
        path = self.dir / name
        path.write_bytes(text.encode(encoding))
        return path

    def convert(self, target, paths, **options):
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        out = runner.run_job({'target': target, 'paths': [str(p) for p in paths], 'output': str(self.dir), **options})
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths], 'o original mudou')
        return [Path(p) for p in out]

    def test_srt_vtt_roundtrip_keeps_times_and_text(self):
        vtt = self.convert(formtools.SUB_CONVERT, [self.file('a.srt', SRT)], sub_format='vtt')[0]
        self.assertTrue(vtt.read_text('utf-8').startswith('WEBVTT\n\n00:00:01.000 --> 00:00:03.000'))
        srt = self.convert(formtools.SUB_CONVERT, [vtt], sub_format='srt')[0]
        self.assertEqual(subtitles.load(srt)[0], subtitles.load(self.dir / 'a.srt')[0])

    def test_text_output_drops_markup(self):
        out = self.convert(formtools.SUB_CONVERT, [self.file('a.srt', SRT)], sub_format='txt')[0]
        self.assertEqual(out.read_text('utf-8'), 'Olá, mundo\n\nSegunda fala\n')

    def test_vtt_with_settings_note_and_short_times(self):
        text = 'WEBVTT\n\nNOTE comentário\n\nid-1\n00:01.500 --> 00:02.000 align:start\nOi\n'
        self.assertEqual(subtitles.load(self.file('b.vtt', text))[0], [[1500, 2000, 'Oi']])

    def test_ass_dialogue_with_commas_and_overrides(self):
        text = ('[Script Info]\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'
                'Dialogue: 0,0:00:01.50,0:00:02.00,Default,,0,0,0,,{\\i1}Um, dois\\Ntrês\n')
        cues, notes = subtitles.load(self.file('c.ass', text))
        self.assertEqual(cues, [[1500, 2000, 'Um, dois\ntrês']])
        self.assertTrue(notes)

    def test_legacy_encodings(self):
        for encoding in ('cp1252', 'utf-16'):
            self.assertIn('Olá', subtitles.load(self.file(f'{encoding}.srt', SRT, encoding))[0][0][2])

    def test_sync_shift_and_fps(self):
        source = self.file('a.srt', SRT)
        out = self.convert(formtools.SUB_SYNC, [source], sub_shift_ms=-3000)[0]
        self.assertEqual(subtitles.load(out)[0], [[0, 1000, 'Segunda fala']])
        out = self.convert(formtools.SUB_SYNC, [source], sub_fps='24-25')[0]
        self.assertEqual(subtitles.load(out)[0][0][:2], [960, 2880])

    def test_fix_orders_trims_and_strips(self):
        text = '00:00:05,000 --> 00:00:06,000\nB\n\n00:00:01,000 --> 00:00:05,500\n<b>A</b>\n\n00:00:07,000 --> 00:00:07,000\nzero\n'
        out = self.convert(formtools.SUB_FIX, [self.file('d.srt', text)], sub_tags='strip')[0]
        self.assertEqual(subtitles.load(out)[0], [[1000, 5000, 'A'], [5000, 6000, 'B']])

    def test_join_in_sequence_and_split(self):
        a = self.file('a.srt', SRT)
        joined = self.convert(formtools.SUB_JOIN, [a, a], sub_gap_ms=1000)[0]
        self.assertEqual(subtitles.load(joined)[0][2][0], 4000 + 1000 + 1000)
        parts = self.convert(formtools.SUB_SPLIT, [a], sub_split_s=2)
        self.assertEqual([p.name for p in parts], ['a-parte1.srt', 'a-parte2.srt'])
        self.assertEqual(subtitles.load(parts[1])[0][0][:2], [0, 1000])

    def test_check_reports_overlap(self):
        out = self.convert(formtools.SUB_CHECK, [self.file('a.srt', SRT)])[0]
        self.assertIn('sobrepõe a anterior', out.read_text('utf-8'))

    def test_never_overwrites(self):
        a = self.file('a.srt', SRT)
        names = {self.convert(formtools.SUB_CONVERT, [a], sub_format='vtt')[0].name for _ in range(2)}
        self.assertEqual(len(names), 2)

    def test_hostile_input_creates_nothing(self):
        bad = {'vazio.srt': '', 'semtempo.srt': 'só texto\n', 'minuto.srt': '00:99:00,000 --> 00:99:01,000\nx\n',
               'nulo.srt': 'a\x00b', 'grande.srt': 'x' * (subtitles.MAX_BYTES + 1)}
        for name, text in bad.items():
            with self.subTest(name):
                path = self.file(name, text)
                before = set(self.dir.iterdir())
                with self.assertRaises(ValueError):
                    self.convert(formtools.SUB_CONVERT, [path])
                self.assertEqual(before, set(self.dir.iterdir()))

    def test_invalid_options_are_refused(self):
        a = self.file('a.srt', SRT)
        for target, options in ((formtools.SUB_CONVERT, {'sub_format': 'exe'}), (formtools.SUB_SYNC, {'sub_shift_ms': 10**9}),
                                (formtools.SUB_JOIN, {})):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.convert(target, [a], **options)


class FormWiringTests(unittest.TestCase):
    def test_every_form_tool_is_registered_everywhere(self):
        import icons
        for tool in formtools.TOOLS:
            with self.subTest(tool.target):
                self.assertIn(tool.target, engine.OPERATIONS)
                self.assertLessEqual(len(tool.label), 13)
                self.assertIn(tool.icon, icons.ICON_SHAPES)
                self.assertTrue(engine.loss_report([], tool.target, {}))
        for category in formtools.CATEGORY_SUFFIXES:
            self.assertLessEqual(len(formtools.category_tools(category)), 7)

    def test_form_modules_are_packaged(self):
        package = (Path(__file__).resolve().parents[1] / 'package.py').read_text('utf-8')
        for module in {tool.module for tool in formtools.TOOLS}:
            self.assertIn(f"'--hidden-import', '{module}'", package)

    def test_wheel_offers_the_tools_of_the_file_type(self):
        labels = [action.label for action in radial_menu.actions_for_file(Path('x.srt'))]
        self.assertIn('Converter', labels)
        self.assertNotIn('Unir', labels)
        self.assertLessEqual(len(labels), 8)

    def test_panel_shows_fields_and_queues_the_job(self):
        from PySide6.QtWidgets import QApplication
        import workspace_panel
        from tray_app import JobController
        QApplication.instance() or QApplication([])
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'a.srt'
        path.write_text(SRT, encoding='utf-8')
        with mock.patch.object(JobController, '_start_next'):
            controller = JobController()
            panel = workspace_panel.FeaturePanel(controller)
            self.addCleanup(panel.deleteLater)
            panel.set_files([str(path)])
            for tool in formtools.category_tools('subtitles'):
                panel.select_tool(tool.target)
                self.assertEqual(set(panel.form_options.values()), {field.key for field in tool.fields})
            panel.select_tool(formtools.SUB_SYNC)
            panel.form_options.inputs['sub_shift_ms'].setValue(500)
            with mock.patch.object(controller, 'start_job', return_value=True) as start:
                panel.run_selected()
            self.assertEqual(start.call_args.args[1], formtools.SUB_SYNC)
            self.assertEqual(start.call_args.args[2]['sub_shift_ms'], 500)


if __name__ == '__main__':
    unittest.main()
