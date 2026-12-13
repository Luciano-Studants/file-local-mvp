"""A versão do app (engine.VERSION) acompanha o cabeçalho mais recente do RELEASE.md e o README."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import VERSION


class VersionTests(unittest.TestCase):
    def test_release_and_readme_match_engine(self):
        for name in ('RELEASE.md', 'README.md'):
            first = (ROOT / name).read_text(encoding='utf-8-sig').splitlines()[0]
            found = re.search(r'\d+\.\d+\.\d+(?:-[\w-]+)?', first)
            self.assertIsNotNone(found, name)
            self.assertEqual(found.group(0), VERSION, name)


if __name__ == '__main__':
    unittest.main()
