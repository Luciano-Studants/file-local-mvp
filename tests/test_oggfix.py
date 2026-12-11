import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import oggfix
from test_audiotags import FFMPEG, audio_hash, make_source


@unittest.skipUnless(FFMPEG, 'FFmpeg não encontrado')
class EndTrimTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def test_crc_matches_what_ffmpeg_wrote(self):
        offset, page = oggfix.last_page(make_source(self.dir, 'ogg'))
        self.assertEqual(oggfix.page_crc(page), int.from_bytes(page[22:26], 'little'))

    def test_restores_the_original_length(self):
        source = make_source(self.dir, 'ogg')
        copy = self.dir / 'copia.ogg'
        copy.write_bytes(source.read_bytes())
        offset, page = oggfix.last_page(copy)
        longer = int.from_bytes(page[6:14], 'little') + 440                  # o que o FFmpeg 9.1 faz
        page = page[:6] + longer.to_bytes(8, 'little') + page[14:]
        page = page[:22] + oggfix.page_crc(page).to_bytes(4, 'little') + page[26:]
        copy.write_bytes(copy.read_bytes()[:offset] + page)
        self.assertTrue(oggfix.restore_end_trim(source, copy))
        self.assertEqual(copy.read_bytes(), source.read_bytes())
        self.assertEqual(audio_hash(copy), audio_hash(source))
        self.assertFalse(oggfix.restore_end_trim(source, copy))

    def test_ignores_files_that_are_not_ogg(self):
        junk = self.dir / 'x.ogg'
        junk.write_bytes(b'OggS lixo')
        self.assertIsNone(oggfix.last_page(junk))
        self.assertFalse(oggfix.restore_end_trim(junk, junk))


if __name__ == '__main__':
    unittest.main()
