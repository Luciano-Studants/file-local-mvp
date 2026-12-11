import hashlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from defusedxml.ElementTree import fromstring

import documents
import epub
import formtools
import runner

MD = '# Um\n\nTexto **forte** & <sinais>  \nquebra\n\n- a\n    - b\n\n# Dois\n\nfim\n'


class EpubTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.md = self.dir / 'livro.md'
        self.md.write_text(MD, encoding='utf-8')

    def job(self, target, paths, **options):
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        out = runner.run_job({'target': target, 'paths': [str(p) for p in paths], 'output': str(self.dir), **options})
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths], 'o original mudou')
        return [Path(p) for p in out]

    def book(self):
        return self.job(formtools.DOC_CONVERT, [self.md], doc_format='epub')[0]

    def test_created_epub_is_well_formed_and_reads_back(self):
        path = self.book()
        with zipfile.ZipFile(path) as bundle:
            self.assertEqual(bundle.namelist()[0], 'mimetype')
            self.assertEqual(bundle.getinfo('mimetype').compress_type, zipfile.ZIP_STORED)
            for name in bundle.namelist()[1:]:
                fromstring(bundle.read(name).replace(b'<!DOCTYPE html>', b''))
            self.assertIn('OEBPS/cap2.xhtml', bundle.namelist())
        text = self.job(formtools.EPUB_CONVERT, [path], epub_format='txt')[0].read_text('utf-8')
        for expected in ('Um', 'forte', '<sinais>', 'Dois', 'fim'):
            self.assertIn(expected, text)
        report = self.job(formtools.EPUB_INFO, [path])[0].read_text('utf-8')
        self.assertIn('nenhum problema', report)

    def test_metadata_is_changed_only_in_the_copy(self):
        out = self.job(formtools.EPUB_META, [self.book()], epub_title='Novo & <título>', epub_author='Autora')[0]
        report = self.job(formtools.EPUB_INFO, [out])[0].read_text('utf-8')
        self.assertIn('Título: Novo & <título>', report)
        self.assertIn('Autor: Autora', report)
        with self.assertRaises(ValueError):
            self.job(formtools.EPUB_META, [out])

    def test_cover(self):
        path = self.book()
        with self.assertRaises(ValueError):
            self.job(formtools.EPUB_COVER, [path])
        with zipfile.ZipFile(path) as bundle:
            parts = {n: bundle.read(n) for n in bundle.namelist()}
        parts['OEBPS/content.opf'] = parts['OEBPS/content.opf'].replace(b'<manifest>', b'<manifest><item id="k" href="k.png" media-type="image/png" properties="cover-image"/>')
        parts['OEBPS/k.png'] = b'imagem'
        covered = self.dir / 'capa.epub'
        with zipfile.ZipFile(covered, 'w') as bundle:
            for name, data in parts.items():
                bundle.writestr(name, data)
        self.assertEqual(self.job(formtools.EPUB_COVER, [covered])[0].read_bytes(), b'imagem')

    def test_drm_and_escaping_paths_are_refused(self):
        drm = self.book()
        with zipfile.ZipFile(drm, 'a') as bundle:
            bundle.writestr('META-INF/encryption.xml', '<e xmlns:x="http://www.w3.org/2001/04/xmlenc#"><x:EncryptionMethod Algorithm="aes"/></e>')
        outside = self.dir / 'f.epub'
        with zipfile.ZipFile(outside, 'w') as bundle:
            bundle.writestr('META-INF/container.xml', '<c xmlns="u"><rootfile full-path="../../x.opf"/></c>')
        for path in (drm, outside):
            with self.subTest(path.name):
                before = set(self.dir.iterdir())
                with self.assertRaises(ValueError):
                    self.job(formtools.EPUB_CONVERT, [path])
                self.assertEqual(before, set(self.dir.iterdir()))


if __name__ == '__main__':
    unittest.main()
