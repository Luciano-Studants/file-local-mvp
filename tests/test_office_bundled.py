import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import office


class BundledLibreOfficeTests(unittest.TestCase):
    def make_tree(self, root: Path) -> Path:
        program = root / 'libreoffice' / 'program'
        program.mkdir(parents=True)
        name = 'soffice.exe' if sys.platform == 'win32' else 'soffice'
        exe = program / name
        exe.write_bytes(b'')
        return exe

    def test_bundled_copy_wins_over_the_system_one(self):
        with tempfile.TemporaryDirectory() as raw:
            exe = self.make_tree(Path(raw).resolve())
            with mock.patch.object(sys, '_MEIPASS', raw, create=True), \
                 mock.patch('office.shutil.which', return_value='/usr/bin/soffice'):
                self.assertEqual(office.bundled_soffice(), str(exe))
                self.assertEqual(office.find_soffice(), str(exe))

    def test_without_bundle_falls_back_to_the_system(self):
        with tempfile.TemporaryDirectory() as raw, \
             mock.patch.object(sys, '_MEIPASS', raw, create=True), \
             mock.patch('office.bundled_soffice', return_value=None), \
             mock.patch('office.shutil.which', return_value='/usr/bin/soffice'):
            self.assertEqual(office.find_soffice(), '/usr/bin/soffice')

    def test_empty_folder_is_not_a_bundle(self):
        with tempfile.TemporaryDirectory() as raw, mock.patch.object(sys, '_MEIPASS', raw, create=True):
            self.assertNotEqual(office.bundled_soffice(), str(Path(raw) / 'libreoffice' / 'program' / 'soffice.exe'))


if __name__ == '__main__':
    unittest.main()
