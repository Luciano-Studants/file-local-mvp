import ast
import base64
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import updater

KEY = Ed25519PrivateKey.generate()
PUBLIC = base64.b64encode(KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
INSTALLER = b'instalador-de-mentira' * 100
NAME = 'Arquivo-Local-1.0.0-Setup.exe'


def make_release(tag='v1.0.0', tamper=False, version=None):
    manifest = json.dumps({'version': version or tag.lstrip('v'), 'assets': {NAME: {'sha256': hashlib.sha256(INSTALLER).hexdigest(), 'size': len(INSTALLER)}}}).encode()
    signature = base64.b64encode(KEY.sign(manifest))
    if tamper:
        manifest = manifest.replace(b'1.0.0', b'1.0.1')
    base = 'https://github.com/Luciano-Studants/file-local-mvp/releases/download/' + tag + '/'
    release = {'tag_name': tag, 'html_url': 'https://github.com/x', 'body': 'Notas', 'draft': False, 'prerelease': False,
               'assets': [{'name': n, 'browser_download_url': base + n} for n in (NAME, 'manifest.json', 'manifest.json.sig')]}
    files = {updater.RELEASES_URL: json.dumps(release).encode(), base + 'manifest.json': manifest, base + 'manifest.json.sig': signature}
    return lambda url, **kwargs: files[url]


class VersionTests(unittest.TestCase):
    def test_order(self):
        self.assertTrue(updater.is_newer('v1.0.0', '0.9.61-phase2-dev'))
        self.assertTrue(updater.is_newer('0.9.62', '0.9.61-phase2-dev'))
        self.assertTrue(updater.is_newer('1.0.0', '1.0.0-rc1'))
        self.assertFalse(updater.is_newer('0.9.61', '0.9.61'))
        self.assertFalse(updater.is_newer('0.9.60', '0.9.61-phase2-dev'))
        with self.assertRaises(updater.UpdateError):
            updater.version_key('abc')


class CheckTests(unittest.TestCase):
    def test_valid_signed_release_is_accepted(self):
        info = updater.check('0.9.61-phase2-dev', make_release(), PUBLIC)
        self.assertEqual((info.version, info.installer_name, info.installer_size), ('1.0.0', NAME, len(INSTALLER)))

    def test_up_to_date_returns_none(self):
        self.assertIsNone(updater.check('1.0.0', make_release(), PUBLIC))

    def test_tampered_manifest_is_rejected(self):
        with self.assertRaisesRegex(updater.UpdateError, 'assinatura'):
            updater.check('0.9.61', make_release(tamper=True), PUBLIC)

    def test_signature_from_another_key_is_rejected(self):
        other = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        with self.assertRaisesRegex(updater.UpdateError, 'assinatura'):
            updater.check('0.9.61', make_release(), other)

    def test_manifest_of_another_version_is_rejected(self):
        with self.assertRaisesRegex(updater.UpdateError, 'versão'):
            updater.check('0.9.61', make_release(version='0.9.0'), PUBLIC)

    def test_release_without_signature_is_rejected(self):
        files = make_release()
        original = json.loads(files(updater.RELEASES_URL))
        original['assets'] = [a for a in original['assets'] if not a['name'].endswith('.sig')]
        with self.assertRaisesRegex(updater.UpdateError, 'manifesto assinado'):
            updater.check('0.9.61', lambda url, **kw: json.dumps(original).encode() if url == updater.RELEASES_URL else files(url), PUBLIC)

    def test_prerelease_and_draft_are_ignored(self):
        files = make_release()
        release = json.loads(files(updater.RELEASES_URL))
        release['prerelease'] = True
        self.assertIsNone(updater.check('0.9.61', lambda url, **kw: json.dumps(release).encode(), PUBLIC))

    def test_unconfigured_build_does_not_touch_the_network(self):
        called = []
        with mock.patch.object(updater, 'UPDATE_PUBLIC_KEY', ''), self.assertRaises(updater.UpdateError):
            updater.check('0.9.61', lambda *a, **k: called.append(1))
        self.assertEqual(called, [])


class NetworkRulesTests(unittest.TestCase):
    def test_only_https_github_hosts(self):
        for url in ('http://github.com/x', 'https://evil.example/x', 'https://github.com.evil.example/x', 'file:///etc/passwd', 'ftp://github.com/x'):
            with self.subTest(url=url), self.assertRaises(updater.UpdateError):
                updater.fetch(url)
        updater._check_url('https://objects.githubusercontent.com/a')


class StateTests(unittest.TestCase):
    def test_interval_and_switch(self):
        with mock.patch.object(updater, 'UPDATE_PUBLIC_KEY', PUBLIC):
            self.assertTrue(updater.due({}, now=1_000_000))
            self.assertFalse(updater.due({'last_check': 1_000_000 - 3 * 86400}, now=1_000_000))
            self.assertTrue(updater.due({'last_check': 1_000_000 - 4 * 86400}, now=1_000_000))
            self.assertFalse(updater.due({'enabled': False}, now=1_000_000))
        with mock.patch.object(updater, 'UPDATE_PUBLIC_KEY', ''):
            self.assertFalse(updater.due({}, now=1_000_000))

    def test_state_round_trip_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(updater.load_state(folder), {})
            updater.save_state(folder, {'enabled': False, 'last_check': 5})
            self.assertEqual(updater.load_state(folder), {'enabled': False, 'last_check': 5})
            (Path(folder) / 'atualizacao.json').write_text('{quebrado')
            self.assertEqual(updater.load_state(folder), {})


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class DownloadTests(unittest.TestCase):
    def info(self, **changes):
        base = dict(version='1.0.0', notes='', page_url='', installer_name=NAME, installer_sha256=hashlib.sha256(INSTALLER).hexdigest(),
                    installer_size=len(INSTALLER), installer_url='https://github.com/Luciano-Studants/file-local-mvp/releases/download/v1.0.0/' + NAME)
        base.update(changes)
        return updater.UpdateInfo(**base)

    def run_download(self, payload, **changes):
        opener = mock.Mock()
        opener.open.return_value = FakeResponse(payload)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(updater.urllib.request, 'build_opener', return_value=opener):
            try:
                return updater.download(self.info(**changes), folder).read_bytes()
            finally:
                self.leftovers = list(Path(folder).glob('*.parte'))

    def test_good_download_is_saved(self):
        self.assertEqual(self.run_download(INSTALLER), INSTALLER)
        self.assertEqual(self.leftovers, [])

    def test_wrong_content_is_discarded(self):
        with self.assertRaisesRegex(updater.UpdateError, 'não confere'):
            self.run_download(b'x' * len(INSTALLER))
        self.assertEqual(self.leftovers, [])

    def test_bigger_than_announced_is_discarded(self):
        with self.assertRaisesRegex(updater.UpdateError, 'maior'):
            self.run_download(INSTALLER + b'extra')
        self.assertEqual(self.leftovers, [])


class IsolationTests(unittest.TestCase):
    def test_only_updater_imports_network_modules(self):
        banned = {'socket', 'ssl', 'http', 'requests', 'ftplib', 'smtplib', 'urllib.request', 'urllib.error', 'xmlrpc'}
        found = []
        for path in Path(__file__).resolve().parents[1].glob('*.py'):
            if path.name == 'updater.py':
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ''] if isinstance(node, ast.ImportFrom) else []
                found += [f'{path.name}: {name}' for name in names if name in banned or name.split('.')[0] in {'socket', 'ssl', 'http', 'requests'}]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
