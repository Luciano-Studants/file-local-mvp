import errno
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import movefiles
from types import SimpleNamespace

from PySide6.QtWidgets import QFileDialog, QMessageBox

from tray_app import TrayApplication


class MoveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.origin, self.target = self.root / 'de', self.root / 'para'
        self.origin.mkdir()
        self.target.mkdir()
        self.file = self.origin / 'a.txt'
        self.file.write_bytes(b'conteudo')

    def test_moves_and_never_overwrites(self):
        (self.target / 'a.txt').write_bytes(b'outro')
        [moved] = movefiles.move([str(self.file)], str(self.target))
        self.assertEqual(Path(moved).name, 'a-2.txt')
        self.assertEqual(Path(moved).read_bytes(), b'conteudo')
        self.assertEqual((self.target / 'a.txt').read_bytes(), b'outro')
        self.assertFalse(self.file.exists())

    def test_across_volumes_copies_checks_and_deletes(self):
        error = OSError(errno.EXDEV, 'outro disco')
        with mock.patch.object(os, 'rename', side_effect=error), mock.patch.object(os, 'link', side_effect=error):
            [moved] = movefiles.move([str(self.file)], str(self.target))
        self.assertEqual(Path(moved).read_bytes(), b'conteudo')
        self.assertFalse(self.file.exists())

    def test_failed_copy_keeps_the_original_and_leaves_nothing(self):
        error = OSError(errno.EXDEV, 'outro disco')
        with mock.patch.object(os, 'rename', side_effect=error), mock.patch.object(os, 'link', side_effect=error), \
                mock.patch.object(movefiles, '_digest', side_effect=[b'1', b'2']), self.assertRaises(movefiles.MoveError):
            movefiles.move([str(self.file)], str(self.target))
        self.assertTrue(self.file.exists())
        self.assertEqual(list(self.target.iterdir()), [])

    def test_everything_is_checked_before_the_first_move(self):
        for paths, destination in (([self.file, self.origin / 'nao-existe'], self.target), ([self.file, self.origin], self.target),
                                   ([self.file], self.origin), ([self.file], self.root / 'x'), ([], self.target)):
            with self.subTest(paths=paths, destination=destination), self.assertRaises(movefiles.MoveError):
                movefiles.move([str(p) for p in paths], str(destination))
            self.assertTrue(self.file.exists())
            self.assertEqual(list(self.target.iterdir()), [])

    def test_nothing_moves_without_confirmation(self):
        app = SimpleNamespace(move_done=mock.Mock(), controller=mock.Mock())
        with mock.patch.object(QFileDialog, 'getExistingDirectory', return_value=str(self.target)), \
                mock.patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No), \
                mock.patch.object(movefiles, 'move') as move:
            TrayApplication.move_selection(app, [str(self.file)])
        move.assert_not_called()


if __name__ == '__main__':
    unittest.main()
