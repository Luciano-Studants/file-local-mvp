import hashlib
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import documents
import formtools
import runner

MD = ('# Título ção\n\nTexto com **negrito**, *itálico* e [link](https://exemplo.org/a).\n\n- um\n- dois\n\n1. primeiro\n2. segundo\n\n'
      '| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nprint(1)\n```\n\n> citação\n')


class DocumentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def file(self, name, text, encoding='utf-8'):
        path = self.dir / name
        path.write_bytes(text.encode(encoding))
        return path

    def job(self, target, paths, **options):
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        out = runner.run_job({'target': target, 'paths': [str(p) for p in paths], 'output': str(self.dir), **options})
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths], 'o original mudou')
        return [Path(p) for p in out]

    def convert(self, path, kind):
        return self.job(formtools.DOC_CONVERT, [path], doc_format=kind)[0]

    def shape(self, path):
        return [(b['type'], documents.plain(b['runs']), b['rows']) for b in documents.load(path)[0]]

    def test_markdown_survives_docx_html_and_markdown(self):
        source = self.file('a.md', MD)
        expected = self.shape(source)
        for kind in ('docx', 'html', 'md'):
            with self.subTest(kind):
                got = self.shape(self.convert(source, kind))
                if kind == 'docx':      # no DOCX o bloco de código é um parágrafo com estilo
                    got = [('code', t, r) if t == 'print(1)' else (k, t, r) for k, t, r in got]
                self.assertEqual(got, expected)

    def test_docx_is_well_formed_and_keeps_formatting(self):
        out = self.convert(self.file('a.md', MD), 'docx')
        from defusedxml.ElementTree import fromstring
        with zipfile.ZipFile(out) as bundle:
            for name in bundle.namelist():
                fromstring(bundle.read(name))
        runs = documents.load(out)[0][1]['runs']
        self.assertIn(('negrito', True, False, ''), runs)
        self.assertIn(('link', False, False, 'https://exemplo.org/a'), runs)

    def test_numbering_restarts_after_bullets(self):
        out = self.convert(self.file('n.md', '- a\n\n1. b\n2. c\n'), 'txt')
        self.assertIn('1. b\n2. c', out.read_text('utf-8'))

    def test_pdf_is_searchable_and_wraps(self):
        from pypdf import PdfReader
        source = self.file('a.txt', 'Olá ção (teste) \\ fim\n\n' + 'palavra ' * 3000 + '\n\n' + 'x' * 500)
        reader = PdfReader(self.convert(source, 'pdf'))
        self.assertGreater(len(reader.pages), 1)
        self.assertIn('Olá ção (teste) \\ fim', reader.pages[0].extract_text())

    def test_pdf_warns_about_unsupported_characters(self):
        self.convert(self.file('u.txt', 'grego: αβγ'), 'pdf')
        self.assertTrue(runner.take_notes())

    def test_html_input_ignores_scripts_and_output_is_escaped(self):
        source = self.file('p.html', '<title>t</title><script>alert(1)</script><h2>Oi</h2><p>&lt;b&gt; <a href="javascript:x">j</a></p>')
        out = self.convert(source, 'html').read_text('utf-8')
        self.assertNotIn('alert', out)
        self.assertNotIn('javascript:', out)
        self.assertIn('&lt;b&gt;', out)

    def test_odt_input(self):
        content = ('<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">'
                   '<office:body><office:text><text:h text:outline-level="2">Cabeça</text:h><text:p>a<text:s text:c="2"/>b</text:p>'
                   '<text:list><text:list-item><text:p>item</text:p></text:list-item></text:list></office:text></office:body></office:document-content>')
        path = self.dir / 'o.odt'
        with zipfile.ZipFile(path, 'w') as bundle:
            bundle.writestr('content.xml', content)
            bundle.writestr('meta.xml', '<m xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:creator>Fulano</dc:creator></m>')
            bundle.writestr('Pictures/x.png', b'png')
        self.assertEqual([t for _k, t, _r in self.shape(path)], ['Cabeça', 'a  b', 'item'])
        self.assertIn('Fulano', self.job(formtools.DOC_INFO, [path])[0].read_text('utf-8'))
        folder = self.job(formtools.DOC_IMAGES, [path])[0]
        self.assertEqual([p.name for p in folder.iterdir()], ['imagem-001.png'])
        clean = self.job(formtools.DOC_CLEAN, [path])[0]
        with zipfile.ZipFile(clean) as bundle:
            self.assertNotIn(b'Fulano', b''.join(bundle.read(n) for n in bundle.namelist()))

    def test_docx_clean_removes_author(self):
        out = self.convert(self.file('a.md', MD), 'docx')
        with zipfile.ZipFile(out, 'a') as bundle:
            bundle.writestr('docProps/core.xml', '<c><creator>Beltrano</creator></c>')
            bundle.writestr('word/comments.xml', '<w:comments xmlns:w="u"><w:comment w:author="Beltrano" w:initials="B"/></w:comments>')
        clean = self.job(formtools.DOC_CLEAN, [out])[0]
        with zipfile.ZipFile(clean) as bundle:
            self.assertNotIn(b'Beltrano', b''.join(bundle.read(n) for n in bundle.namelist()))
        self.assertEqual(self.shape(clean), self.shape(out))

    def test_join_and_encoding(self):
        a, b = self.file('a.txt', 'um'), self.file('b.md', '# dois')
        joined = self.job(formtools.DOC_JOIN, [a, b], doc_format='txt')[0]
        self.assertEqual(joined.read_text('utf-8'), 'um\n\ndois\n')
        legacy = self.file('c.txt', 'ação\nfim', 'cp1252')
        out = self.job(formtools.DOC_ENCODE, [legacy])[0]
        self.assertEqual(out.read_bytes(), 'ação\r\nfim'.encode('utf-8'))
        with self.assertRaises(ValueError):
            self.job(formtools.DOC_ENCODE, [self.file('d.txt', 'α')], doc_encoding='cp1252')

    def test_hostile_documents_create_nothing(self):
        bomb = self.dir / 'x.docx'
        with zipfile.ZipFile(bomb, 'w') as bundle:
            bundle.writestr('word/document.xml', '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
        broken = self.file('y.docx', 'não é zip')
        deep = self.dir / 'z.docx'
        with zipfile.ZipFile(deep, 'w') as bundle:
            bundle.writestr('outro.txt', 'x')
        empty = self.file('v.txt', '   \n')
        for path in (bomb, broken, deep, empty):
            with self.subTest(path.name):
                before = set(self.dir.iterdir())
                with self.assertRaises(ValueError):
                    self.convert(path, 'txt')
                self.assertEqual(before, set(self.dir.iterdir()))


if __name__ == '__main__':
    unittest.main()
