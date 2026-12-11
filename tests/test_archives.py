import hashlib
import io
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import archives
import formtools
import radial_menu
import runner


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def make_zip(self, name, entries):
        path = self.dir / name
        with zipfile.ZipFile(path, 'w') as bundle:
            for member, data in entries:
                bundle.writestr(member, data)
        return path

    def make_tar(self, name, entries, extra=()):
        path = self.dir / name
        with tarfile.open(path, 'w:gz') as bundle:
            for member, data in entries:
                info = tarfile.TarInfo(member)
                info.size = len(data)
                bundle.addfile(info, io.BytesIO(data))
            for info in extra:
                bundle.addfile(info)
        return path

    def job(self, target, paths, **options):
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        out = runner.run_job({'target': target, 'paths': [str(p) for p in paths], 'output': str(self.dir), **options})
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths], 'o original mudou')
        return [Path(p) for p in out]

    def refused(self, path, target=formtools.ARC_EXTRACT):
        before = set(self.dir.rglob('*'))
        with self.assertRaises(ValueError):
            self.job(target, [path])
        self.assertEqual(before, set(self.dir.rglob('*')), 'ficou resto no disco')

    def test_pack_and_extract_roundtrip(self):
        (self.dir / 'sub').mkdir()
        files = [self.dir / 'ação.txt', self.dir / 'sub' / 'ação.txt']
        for number, path in enumerate(files):
            path.write_text(f'conteúdo {number}', encoding='utf-8')
        for format_ in ('zip', 'tar.gz'):
            with self.subTest(format_):
                packed = self.job(formtools.ARC_PACK, files, arc_format=format_)[0]
                self.assertTrue(packed.name.endswith('.' + format_))
                folder = self.job(formtools.ARC_EXTRACT, [packed])[0]
                self.assertTrue(folder.is_dir())
                self.assertEqual(sorted(p.name for p in folder.iterdir()), ['ação-2.txt', 'ação.txt'])
                self.assertEqual((folder / 'ação-2.txt').read_text('utf-8'), 'conteúdo 1')

    def test_extract_keeps_folders_and_never_reuses_a_folder(self):
        path = self.make_zip('a.zip', [('p/q/r.txt', b'x'), ('vazia/', b'')])
        first, second = (self.job(formtools.ARC_EXTRACT, [path])[0] for _ in range(2))
        self.assertEqual([first.name, second.name], ['a-extraido', 'a-extraido-2'])
        self.assertEqual((second / 'p' / 'q' / 'r.txt').read_bytes(), b'x')
        self.assertTrue((first / 'vazia').is_dir())
        self.assertFalse([p for p in self.dir.iterdir() if p.name.startswith('.arquivo-local')])

    def test_dangerous_names_refuse_the_whole_archive(self):
        for number, name in enumerate(('../fora.txt', '/etc/passwd', 'C:\\x.txt', 'a/../../b', 'CON.txt', 'x.txt:oculto', 'fim. ')):
            with self.subTest(name):
                self.refused(self.make_zip(f'z{number}.zip', [('ok.txt', b'1'), (name, b'2')]))
                self.refused(self.make_tar(f't{number}.tar.gz', [('ok.txt', b'1'), (name, b'2')]))

    def test_conflicting_names_are_refused(self):
        self.refused(self.make_zip('c.zip', [('A.txt', b'1'), ('a.txt', b'2')]))
        self.refused(self.make_zip('d.zip', [('a', b'1'), ('a/b', b'2')]))

    def test_links_are_skipped_not_followed(self):
        link = tarfile.TarInfo('atalho')
        link.type, link.linkname = tarfile.SYMTYPE, '/etc/passwd'
        path = self.make_tar('l.tar.gz', [('ok.txt', b'1')], [link])
        folder = self.job(formtools.ARC_EXTRACT, [path])[0]
        self.assertEqual([p.name for p in folder.iterdir()], ['ok.txt'])
        self.assertTrue(runner.take_notes())

    def test_bomb_and_too_many_members_are_refused(self):
        path = self.make_zip('b.zip', [('grande', b'0' * 5000)])
        out = self.dir / 'prova'
        out.mkdir()
        with mock.patch.object(archives, 'MAX_EXPANDED', 1000), self.assertRaises(archives.ArchiveError):
            archives.walk(path, out)
        with mock.patch.object(archives, 'MAX_MEMBERS', 1), self.assertRaises(archives.ArchiveError):
            archives.walk(self.make_zip('m.zip', [('1', b''), ('2', b'')]))

    def test_encrypted_and_corrupt_are_refused(self):
        path = self.make_zip('e.zip', [('s.txt', b'segredo')])
        data = bytearray(path.read_bytes())
        data[data.index(b'PK\x01\x02') + 8] |= 1
        path.write_bytes(bytes(data))
        self.refused(path)
        broken = self.dir / 'q.zip'
        broken.write_bytes(b'PK\x03\x04 lixo')
        self.refused(broken)
        cut = self.make_tar('t.tar.gz', [('a', b'x' * 10000)])
        cut.write_bytes(cut.read_bytes()[:40])
        self.refused(cut, formtools.ARC_TEST)

    def test_list_and_test_reports(self):
        path = self.make_zip('r.zip', [('um.txt', b'abc')])
        listing = self.job(formtools.ARC_LIST, [path])[0]
        self.assertIn('um.txt', listing.read_text('utf-8'))
        self.assertIn('sem erro', self.job(formtools.ARC_TEST, [path])[0].read_text('utf-8'))

    def test_single_gzip(self):
        import gzip
        path = self.dir / 'notas.txt.gz'
        path.write_bytes(gzip.compress(b'oi'))
        folder = self.job(formtools.ARC_EXTRACT, [path])[0]
        self.assertEqual((folder / 'notas.txt').read_bytes(), b'oi')

    def test_wheel_offers_compression_for_unknown_files(self):
        self.assertEqual(radial_menu.actions_for_file(Path('x.dat'))[0].label, 'Compactar')
        self.assertIn('Extrair', [a.label for a in radial_menu.actions_for_file(Path('x.zip'))])


if __name__ == '__main__':
    unittest.main()
