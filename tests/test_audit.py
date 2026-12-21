import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from dz_nif_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Algeria NIF', 'Algerian NIF', 'DZ NIF', 'dz.nif', "Numero d'Identification Fiscale in Algeria", "Algerian Numero d'Identification Fiscale", 'Algerian tax number', 'Algeria tax identification number'):
            with self.subTest(subject=subject):
                self.assertEqual(claims('We validate ' + subject), (True, False))
                self.assertEqual(claims(subject + ' is verified'), (True, False))
                self.assertEqual(claims('We do not check ' + subject), (False, True))
        for text in ('We validate NIF', "We check Numero d'Identification Fiscale"):
            self.assertEqual(claims(text), (False, False))
        self.assertEqual(claims(prose('```\nvalidate Algeria NIF\n```\n~~~\ncheck DZ NIF\n~~~')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.dz.nif\nstdnum.dz.nif.validate(x)', 'import stdnum.dz.nif as c\nc.is_valid(x)', 'from stdnum.dz import nif as c\nc.validate(x)', 'from stdnum.dz.nif import validate as v\nv(x)', 'validate_dz_nif(x)', 'is_valid_algerian_nif(x)', 'check_algeria_nif(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('validate_nif(x)', 'from stdnum.dz.nif import validate\nvalidate = other\nvalidate(x)', 'from stdnum.dz import nif as c\nc = other\nc.validate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)
        for module in ('stdnum.fr.nif', 'stdnum.es.nif', 'stdnum.do.rnc', 'stdnum.do.cedula', 'stdnum.do.ncf'):
            for source in (f'import {module}\n{module}.validate(x)', f'import {module} as c\nc.is_valid(x)', f'from {module} import validate as validate_dz_nif\nvalidate_dz_nif(x)'):
                self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Algeria NIF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.dz.nif import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'dz_nif_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-dz-nif-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Algeria NIF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.dz.nif import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-dz-nif-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'README.md').write_text('We check Algeria NIF.\n')
            self.assertFalse(audit(root)['findings'])
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run(cmd[:-1] + [str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'dz_nif_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))
        for args in (['audit', str(ROOT)], [str(ROOT)]):
            result = subprocess.run([sys.executable, '-m', 'dz_nif_validation_claim_audit'] + args, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        import pkgutil
        import stdnum.dz
        from stdnum.dz import nif
        self.assertEqual({m.name for m in pkgutil.iter_modules(stdnum.dz.__path__)}, {'nif'})
        for name in ('compact', 'validate', 'is_valid', 'format'):
            self.assertTrue(callable(getattr(nif, name)))
        for name in ('calc_check_digit', 'calc_check_digits', 'checksum', 'info', 'split', 'mask', 'get_type'):
            self.assertFalse(hasattr(nif, name))

    def test_values(self):
        from stdnum.dz import nif
        for value in ('416001000000007', '408 020 000 150 039', '41201600000606600001', '000 216 001 808 337 13010', '0' * 15, '0' * 20, '  416001000000007  '):
            with self.subTest(value=value):
                self.assertEqual(nif.validate(value), nif.compact(value))
                self.assertEqual(nif.format(value), nif.compact(value))
                self.assertTrue(nif.is_valid(value))
        for value in (' 12-34. 56 ', 'not valid'):
            self.assertEqual(nif.compact(value), value.strip().replace(' ', ''))
            self.assertEqual(nif.format(value), nif.compact(value))

    def test_errors(self):
        from stdnum.dz import nif
        from stdnum.exceptions import InvalidFormat, InvalidLength
        for error, values in ((InvalidLength, ('', '12345', '1' * 14, '1' * 16, '1' * 19, '1' * 21, '416001-000000007', '416001.000000007', 'A' * 14)), (InvalidFormat, ('41600100000000A', 'X1600100000000V'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(error):
                        nif.validate(value)
                    self.assertFalse(nif.is_valid(value))
