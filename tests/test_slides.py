import hashlib
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

import documents
import formtools
import office
import radial_menu
import runner
import slides


class SlideTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def job(self, target, paths, **options):
        before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        out = runner.run_job({'target': target, 'paths': [str(p) for p in paths], 'output': str(self.dir), **options})
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths], 'o original mudou')
        return [Path(p) for p in out]

    def deck(self):
        from pptx import Presentation
        from pptx.util import Inches
        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[1])
        slide.shapes.title.text = 'Título ção'
        slide.placeholders[1].text = 'Primeiro item'
        slide.notes_slide.notes_text_frame.text = 'Minha nota'
        picture = self.dir / 'p.png'
        Image.new('RGB', (40, 20), 'red').save(picture)
        slide.shapes.add_picture(str(picture), Inches(1), Inches(1))
        presentation.core_properties.author = 'Fulano'
        path = self.dir / 'a.pptx'
        presentation.save(path)
        return path

    def test_text_with_and_without_notes(self):
        deck = self.deck()
        text = self.job(formtools.SLIDE_CONVERT, [deck])[0].read_text('utf-8')
        for expected in ('Slide 1', 'Título ção', 'Primeiro item', 'Notas: Minha nota'):
            self.assertIn(expected, text)
        self.assertNotIn('Minha nota', self.job(formtools.SLIDE_CONVERT, [deck], slide_notes='no')[0].read_text('utf-8'))

    def test_images_info_and_clean(self):
        deck = self.deck()
        folder = self.job(formtools.SLIDE_IMAGES, [deck])[0]
        self.assertEqual([p.suffix for p in folder.iterdir()], ['.png'])
        self.assertIn('Autor: Fulano', self.job(formtools.SLIDE_INFO, [deck])[0].read_text('utf-8'))
        clean = self.job(formtools.SLIDE_CLEAN, [deck])[0]
        with zipfile.ZipFile(clean) as bundle:
            self.assertNotIn(b'Fulano', b''.join(bundle.read(n) for n in bundle.namelist()))
        self.assertEqual(slides.load(clean), slides.load(deck))

    def test_create_from_images_and_pdf(self):
        from pptx import Presentation
        image = self.dir / 'foto.jpg'
        Image.new('RGB', (300, 600), 'blue').save(image)
        pdf = self.dir / 'doc.pdf'
        documents.to_pdf([documents.block('para', [documents.run_('oi')])], pdf)
        for fit in ('fit', 'fill'):
            with self.subTest(fit):
                out = self.job(formtools.SLIDE_CREATE, [image, pdf], slide_fit=fit)[0]
                presentation = Presentation(out)
                self.assertEqual(len(presentation.slides), 2)
                for slide in presentation.slides:
                    shape = slide.shapes[0]
                    self.assertGreaterEqual(shape.left, 0)
                    self.assertLessEqual(shape.left + shape.width, presentation.slide_width + 2)
                    self.assertLessEqual(shape.top + shape.height, presentation.slide_height + 2)

    def test_odp(self):
        ns = ' '.join(f'xmlns:{p}="urn:oasis:names:tc:opendocument:xmlns:{n}:1.0"' for p, n in (('office', 'office'), ('draw', 'drawing'), ('text', 'text'), ('presentation', 'presentation')))
        path = self.dir / 'o.odp'
        with zipfile.ZipFile(path, 'w') as bundle:
            bundle.writestr('content.xml', f'<office:document-content {ns}><draw:page><text:p>Texto</text:p><presentation:notes><text:p>Nota</text:p></presentation:notes></draw:page></office:document-content>')
        self.assertEqual(slides.load(path), [{'texts': ['Texto'], 'notes': ['Nota'], 'hidden': False}])

    def test_broken_and_wrong_inputs_create_nothing(self):
        broken = self.dir / 'x.pptx'
        broken.write_bytes(b'nada')
        text = self.dir / 'x.txt'
        text.write_text('a')
        for target, path in ((formtools.SLIDE_CONVERT, broken), (formtools.SLIDE_CREATE, text)):
            before = set(self.dir.iterdir())
            with self.assertRaises(ValueError):
                self.job(target, [path])
            self.assertEqual(before, set(self.dir.iterdir()))

    def test_wheel_does_not_offer_create_for_a_deck(self):
        labels = [a.label for a in radial_menu.actions_for_file(Path('a.pptx'))]
        self.assertNotIn('Criar PPTX', labels)
        self.assertIn('PDF fiel', labels)
        self.assertLessEqual(len(radial_menu.actions_for_file(Path('a.docx'))), 8)


class FaithfulPdfTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def docx(self, extra=()):
        path = self.dir / 'a.docx'
        documents.to_docx([documents.block('para', [documents.run_('Olá layout')])], path)
        with zipfile.ZipFile(path, 'a') as bundle:
            for name, data in extra:
                bundle.writestr(name, data)
        return path

    def test_external_references_are_detected(self):
        self.assertIsNone(office.external_reference(self.docx()))
        rels = ('<Relationships xmlns="r"><Relationship Id="x" Type="http://s/image" Target="http://exemplo.org/a.png" TargetMode="External"/></Relationships>')
        self.assertTrue(office.external_reference(self.docx([('word/_rels/header1.xml.rels', rels)])))
        field = '<w:hdr xmlns:w="w"><w:r><w:instrText>INCLUDE</w:instrText></w:r><w:r><w:instrText>PICTURE "http://x"</w:instrText></w:r></w:hdr>'
        self.assertTrue(office.external_reference(self.docx([('word/header1.xml', field)])))
        odf = '<a xmlns:xlink="http://www.w3.org/1999/xlink"><image xlink:href="http://exemplo.org/x.png"/></a>'
        self.assertTrue(office.external_reference(self.docx([('content.xml', odf)])))

    def test_missing_libreoffice_gives_a_clear_message(self):
        path = self.docx()
        with mock.patch.object(office, 'find_soffice', return_value=None), self.assertRaises(office.OfficeError) as caught:
            office.run(formtools.DOC_FAITHFUL, [path], {}, self.dir)
        self.assertIn('LibreOffice', str(caught.exception))

    @unittest.skipUnless(office.find_soffice(), 'LibreOffice não instalado')
    def test_converts_with_libreoffice(self):
        from pypdf import PdfReader
        path = self.docx()
        [out] = runner.run_job({'target': formtools.DOC_FAITHFUL, 'paths': [str(path)], 'output': str(self.dir)})
        self.assertIn('Olá layout', PdfReader(out).pages[0].extract_text())
        self.assertFalse([p for p in self.dir.iterdir() if p.name.startswith('.arquivo-local')])


class ProfileCleanupTests(unittest.TestCase):
    def test_drop_profile_retries_until_the_files_are_released(self):
        import office
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder) / "perfil"
            profile.mkdir()
            (profile / "x.tmp").write_text("a")
            calls = []
            real = shutil.rmtree

            def flaky(path, ignore_errors=False):
                calls.append(1)
                if len(calls) >= 3:
                    real(path, ignore_errors=True)

            with mock.patch.object(office.shutil, "rmtree", flaky), mock.patch.object(office.time, "sleep"):
                office._drop_profile(profile)
            self.assertEqual(len(calls), 3)
            self.assertFalse(profile.exists())


if __name__ == '__main__':
    unittest.main()
