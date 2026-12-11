import datetime as dt
import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import formtools
import runner
import spreadsheets

ROWS = [['código', 'valor', 'ok', 'data', 'nota'], ['007', 1.5, True, dt.datetime(2026, 1, 2), 'a  b\nc'], ['x', -3, False, None, '=SOMA(A1)']]


class SpreadsheetTests(unittest.TestCase):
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

    def rows(self, path, sheet=0):
        return spreadsheets.load(path)[0][sheet][1]

    def test_xlsx_and_ods_keep_types_and_never_create_formulas(self):
        for kind, writer in (('xlsx', spreadsheets.write_xlsx), ('ods', spreadsheets.write_ods)):
            with self.subTest(kind):
                path = self.dir / f'a.{kind}'
                writer([('Dados', ROWS)], path)
                got = self.rows(path)
                self.assertEqual(got[1][:3], ['007', 1.5, True])
                self.assertEqual(spreadsheets.as_text(got[1][3]), '2026-01-02')
                self.assertEqual(got[1][4], 'a  b\nc')
                self.assertEqual(got[2][4], '=SOMA(A1)')
                with zipfile.ZipFile(path) as bundle:
                    self.assertNotIn(b'<f>', b''.join(bundle.read(n) for n in bundle.namelist()))

    def test_csv_keeps_leading_zeros_and_detects_delimiter(self):
        source = self.file('a.csv', 'cod;nome\n007;"a;b"\n', 'cp1252')
        out = self.job(formtools.SHEET_CONVERT, [source], sheet_format='xlsx')[0]
        self.assertEqual(self.rows(out), [['cod', 'nome'], ['007', 'a;b']])

    def test_csv_output_neutralizes_formulas_and_uses_comma_decimals(self):
        path = self.dir / 'a.xlsx'
        spreadsheets.write_xlsx([('S', [['=1+1', '-5', '-cmd', 1.5, -2]])], path)
        out = self.job(formtools.SHEET_CONVERT, [path], sheet_format='csv')[0]
        self.assertEqual(out.read_text('utf-8-sig').strip(), "'=1+1;-5;'-cmd;1,5;-2")
        self.assertTrue(runner.take_notes())

    def test_every_sheet_becomes_a_csv_and_json_uses_headers(self):
        path = self.dir / 'm.xlsx'
        spreadsheets.write_xlsx([('Um', [['a'], [1]]), ('Dois', [['b'], [2]])], path)
        names = [p.name for p in self.job(formtools.SHEET_CONVERT, [path], sheet_format='csv')]
        self.assertEqual(names, ['m-convertida-Um.csv', 'm-convertida-Dois.csv'])
        data = json.loads(self.job(formtools.SHEET_CONVERT, [path], sheet_format='json')[0].read_text('utf-8'))
        self.assertEqual(data, {'Um': [{'a': 1}], 'Dois': [{'b': 2}]})

    def test_join_stacked_and_as_sheets(self):
        a, b = self.file('a.csv', 'n,v\n1,2\n'), self.file('b.csv', 'n,v\n3,4\n')
        stacked = self.job(formtools.SHEET_JOIN, [a, b], sheet_join='stack')[0]
        self.assertEqual(self.rows(stacked), [['n', 'v'], ['1', '2'], ['3', '4']])
        tabs = self.job(formtools.SHEET_JOIN, [a, b])[0]
        self.assertEqual([n for n, _r in spreadsheets.load(tabs)[0]], ['a', 'b'])

    def test_clean(self):
        source = self.file('s.csv', 'n;;v\n  um   dois ;;1\n;;\n um dois;;1\n')
        out = self.job(formtools.SHEET_CLEAN, [source], sheet_dup='yes')[0]
        self.assertEqual(out.read_text('utf-8-sig'), 'n;v\num dois;1\n')

    def test_info(self):
        out = self.job(formtools.SHEET_INFO, [self.file('a.tsv', 'a\tb\n1\t2\n')])[0]
        self.assertIn('2 linha(s) × 2 coluna(s)', out.read_text('utf-8'))

    def test_huge_ods_repeats_and_broken_files_are_refused(self):
        bomb = self.dir / 'b.ods'
        ns = 'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
        with zipfile.ZipFile(bomb, 'w') as bundle:
            bundle.writestr('content.xml', f'<office:document-content {ns}><table:table table:name="a"><table:table-row table:number-rows-repeated="2000000"><table:table-cell table:number-columns-repeated="1000"><text:p>x</text:p></table:table-cell></table:table-row></table:table></office:document-content>')
        for path in (bomb, self.file('q.xlsx', 'lixo'), self.file('v.csv', '\n\n'), self.file('n.csv', 'a\x00b')):
            with self.subTest(path.name):
                before = set(self.dir.iterdir())
                with self.assertRaises(ValueError):
                    self.job(formtools.SHEET_CONVERT, [path])
                self.assertEqual(before, set(self.dir.iterdir()))


if __name__ == '__main__':
    unittest.main()
