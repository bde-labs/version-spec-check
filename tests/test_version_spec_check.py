import contextlib
import io
import json
import runpy
from pathlib import Path
import subprocess
import sys
import unittest
import warnings
from unittest.mock import patch

from version_spec_check.core import evaluate, parse_version
from version_spec_check.__main__ import InputError, main, validate


def single(specifier, candidate, stated, **kw):
    return dict(id='row', specifier=specifier, candidate=candidate, stated=stated, **kw)


def listing(specifier, candidates, stated, **kw):
    return dict(id='row', specifier=specifier, candidates=candidates, stated=stated, **kw)


class VersionSpecTests(unittest.TestCase):
    def assert_clean(self, row):
        self.assertFalse([x for x in evaluate(row) if x[1] == 'error'], row)

    def test_normalize_canonical_table(self):
        table = [('1.0-alpha_1','1.0a1'),('v1.0','1.0'),('1.1RC1','1.1rc1'),('1.0-1','1.0.post1'),('1.0.POST','1.0.post0'),('00.09000','0.9000'),('1.0+FOO_bar-1','1.0+foo.bar.1'),('0!1.0','1.0'),('1.0+001','1.0+1'),('1.0a','1.0a0'),('1.0.dev','1.0.dev0'),('1.0.dev-1','1.0.dev1'),('1.0.dev_1','1.0.dev1'),('1.0.dev.1','1.0.dev1'),(' 1.0 ','1.0')]
        digits = '9' * 5000
        table.extend([(digits + '!1', digits + '!1'), ('1.' + digits, '1.' + digits), ('1a' + digits + '.post' + digits + '.dev' + digits + '+' + digits, '1a' + digits + '.post' + digits + '.dev' + digits + '+' + digits)])
        for raw, expected in table:
            with self.subTest(raw=raw): self.assertEqual(parse_version(raw).normal, expected)
        self.assert_clean(single('==' + digits, digits, True))
        self.assert_clean(dict(id='large', candidate='000' + digits, stated={'normal': digits}))

    def test_normalize_mismatch_and_invalid_version(self):
        self.assertEqual(evaluate(dict(id='x',candidate='1.0',stated={'normal':'wrong'}))[0][0], 'parse-normalize')
        for raw in ['1.0.dev-','1.0a-','1.0.post.','1.0_1','1.١','\u00a01.0','not-a-version']:
            with self.subTest(raw=raw):
                self.assertEqual(evaluate(dict(id='x',candidate=raw,stated={'normal':'x'}))[0][0], 'invalid-version')
        for row in [listing('>=1',['bad'],[]), listing('>=1',['1'],[],installed=['bad'])]:
            self.assertEqual(evaluate(row)[0][0], 'invalid-version')

    def test_version_ordering_and_local_segments(self):
        versions = ['1.0.dev0','1.0a0.dev0','1.0a0','1.0a1','1.0','1.0.post0.dev0','1.0.post0']
        keys = [parse_version(x).full_key for x in versions]
        self.assertEqual(keys, sorted(keys)); self.assertEqual(len(set(keys)), len(keys))
        self.assertLess(parse_version('1.0').full_key, parse_version('1.0+a').full_key)
        self.assertLess(parse_version('1.0+a').full_key, parse_version('1.0+1').full_key)
        self.assertGreater(parse_version('1!0.5').full_key, parse_version('2.0').full_key)

    def test_match_ops_equality_prefix_and_local(self):
        for s,c,v in [('==1.1','1.1.0',True),('==1.1.*','1.1.post1',True),('!=1.1.*','1.1.post1',False),('==1.0','1.0+local',True),('==1.0+local','1.0',False),('==0.0.*','0',True),('==0.0.*','0.1',False),('==1.0.*','1',True)]:
            with self.subTest(s=s,c=c): self.assert_clean(single(s,c,v))

    def test_match_ops_arbitrary_equality_and_info(self):
        for s,c,v in [('===1.0','1.0+downstream1',False),('===1.0','1.0.0',False),('===FOOBAR','foobar',True),('===1.0',' 1.0 ',False)]:
            result=evaluate(single(s,c,v,stated_by='packaging-25'))
            self.assertEqual([x[1] for x in result], ['info'])
        self.assertEqual(evaluate(single('===FOOBAR, >=1.0','foobar',False))[0][0], 'invalid-version')
        self.assertEqual([x[1] for x in evaluate(single('===1.0a1','1.0a1',False,policy='deny-pre'))], ['info'])
        self.assertEqual([x[0] for x in evaluate(single('===1.0a1','1.0a1',True,policy='deny-pre')) if x[1] == 'error'], ['prerelease-policy'])
        self.assertEqual([x[1] for x in evaluate(single('===FOOBAR','foobar',True,policy='deny-pre'))], ['info'])
        self.assertEqual([x[1] for x in evaluate(listing('===1.0a1',['1.0a1','1.0'],[],policy='deny-pre'))], ['info'])
        self.assertEqual([x[0] for x in evaluate(listing('===1.0a1',['1.0a1','1.0'],['1.0a1'],policy='deny-pre')) if x[1] == 'error'], ['prerelease-policy'])

    def test_prerelease_prefix_warn(self):
        for op in ['==','!=']:
            for candidate, match in [('1.0a1.post1',True),('1.0a2',False)]:
                result=evaluate(single(op+'1.0a1.*',candidate,match if op == '==' else not match))
                self.assertEqual([x[1] for x in result], ['warn'])
                self.assertEqual(result[0][4], 'Version matching' if op == '==' else 'Version exclusion')

    def test_ordered_ops_inclusive_and_exclusive(self):
        cases=[('>1.7','1.7.post1',False),('>1.7.post1','1.7.post2',True),('<1.7','1.7rc1',False),('<1.7','1.6.9',True),('>1.7','1.7+local',False),('<=1.7','1.7+local',True),('>=1.7','1.7+local',True),('<1.7.post1','1.7rc1',True),('<1.7.post1','1.7.post1.dev0',False),('>1.7a1','1.7.post1',True),('>1.7a1','1.7a1.post1',False),('>=1.0','1!0.5',True),('<2.0','1!1.0',False),('<1!1.7','1.7a1',True),('>=1!1.0','1!1.2',True)]
        for s,c,v in cases:
            with self.subTest(s=s,c=c): self.assert_clean(single(s,c,v))
        self.assertEqual(evaluate(single('>=1!1.0','1!1.2',True))[0][0], 'ordered-ops')
        self.assertEqual(evaluate(single('>=1.0','1!0.5',True)), [])

    def test_dev_release_below_prerelease_bound(self):
        # A dev release of a pre-release bound is earlier than the bound, so
        # it matches. The same-version exclusion applies only when the bound
        # is not itself a pre-release.
        for s,c,v in [('<1.0a1','1.0a1.dev0',True),('<1.0rc2','1.0rc2.dev5',True),('<1.0a1.post1','1.0a1.post1.dev0',True),('<1.0a1','1.0a1',False),('<1.0a1','1.0a2.dev0',False),('<1.7.post1','1.7.post1.dev0',False),('<1.7','1.7.dev0',False)]:
            for policy in ('allow-pre','spec-default'):
                with self.subTest(s=s,c=c,policy=policy): self.assertEqual(evaluate(single(s,c,v,policy=policy)), [])
        self.assertEqual(evaluate(listing('<1.0a1',['1.0a1.dev0','1.0a1'],['1.0a1.dev0'])), [])

    def test_compatible_release_expansion(self):
        for s,c,v in [('~=2.2','2.9',True),('~=2.2','3.0',False),('~=1.4.5','1.5',False),('~=1.4.5a4','1.4.5a5',True),('~=2.2.post3','2.2.post2',False),('~=2.2.0','2.2.1',True),('~=2.2.0','2.3',False),('~=0.0','0.1',True),('~=0.0','1.0',False),('~=1!2.2','1!2.9',True),('~=1!2.2','2.9',False)]:
            with self.subTest(s=s,c=c): self.assert_clean(single(s,c,v))

    def test_invalid_specifiers_all_branches(self):
        for spec in ['~=1','~=1a1','==1.0+local.*','>=1.0+local','<=1.0+local','>1.0+local','<1.0+local','~=1.0+local','==1.*.post1','==1.0.post1.*','==1.0.dev0.*','>=1.0.*','~=1.0.*','', '>=1.0,','===bad rhs','===a\u00a0b','^1.0']:
            with self.subTest(spec=spec): self.assertEqual(evaluate(single(spec,'1.0',False))[0][0], 'invalid-specifier')

    def test_prerelease_policy_candidate_lists(self):
        cases=[listing('>=1.0',['1.0','1.1.dev0','1.1a1'],['1.0']),listing('>=1.0',['1.1.dev0','1.1a1'],['1.1.dev0','1.1a1']),listing('>=1.0',['1.0','1.1a1'],['1.0','1.1a1'],policy='allow-pre'),listing('>=1.0',['1.1a1'],[],policy='deny-pre'),listing('<1.7.post1',['1.7rc1','1.0'],['1.0']),listing('>=1.0',['1.0','1.1a1'],['1.0','1.1a1'],installed=['1.1.0-alpha_1']),listing('>=1.0a1',['1.0','1.1a1'],['1.0','1.1a1']),listing('!=1.0a1',['1.0','1.1a1'],['1.0'])]
        for row in cases: self.assert_clean(row)

    def test_prerelease_policy_packaging_25_vs_26_drift(self):
        for by, stated, levels in [('packaging-25',False,['warn']),('packaging-26',True,['warn']),('packaging-25',True,['warn','error']),('packaging-26',False,['warn','error'])]:
            self.assertEqual([x[1] for x in evaluate(single('>=1.0','1.1.dev0',stated,stated_by=by))], levels)
        for policy, stated in [('allow-pre',True),('deny-pre',False)]:
            self.assertEqual(evaluate(single('>=1.0','1.1.dev0',stated,stated_by='packaging-25',policy=policy)), [])

    def test_stated_answer_mismatch_and_rule_attribution(self):
        cases=[(single('>1.7','1.7.post1',True),'Exclusive ordered comparison'),(single('~=1.4.5','1.5',True),'Compatible release'),(single('==1','1',False),'Version matching'),(single('!=1','1',True),'Version exclusion'),(single('===1','2',True),'Arbitrary equality'),(single('>=2','1',True),'Inclusive ordered comparison'),(single('>=1','1.1a1',False),'Handling of pre-releases'),(listing('>=1',['1','1.1a1'],['1','1.1a1']),'Handling of pre-releases'),(listing('>=1',['1','1.1a1'],['1.1a1','1'],policy='allow-pre'),'Inclusive ordered comparison'),(listing('>=1',['1','1.1a1'],['1','1.1a1','1.1a1'],policy='allow-pre'),'Inclusive ordered comparison'),(single('>=1,<2','3',True),'Exclusive ordered comparison'),(listing('>=1,<2',[],['3']),'Exclusive ordered comparison')]
        for row, rule in cases:
            self.assertEqual([x for x in evaluate(row) if x[1]=='error'][0][4],rule)

    def test_bad_input_schema_and_cli_exit_2(self):
        valid=single('>=1','1',True)
        invalid=[{}, {'rows':[], 'x':1}, {'rows':1}, {'rows':[dict(valid,unknown=1)]}, {'rows':[dict(valid,id='')]}, {'rows':[dict(valid,id='a b')]}, {'rows':[valid,valid]}, {'rows':[dict(id='x',stated=True)]}, {'rows':[dict(valid,candidates=[])]}, {'rows':[dict(id='x',candidate='1',specifier='>=1')]}, {'rows':[dict(valid,stated=1)]}, {'rows':[dict(id='x',candidate='1',stated=True)]}, {'rows':[dict(id='x',candidate='1',stated={'normal':'1'},specifier='x')]}, {'rows':[dict(id='x',candidate='1',stated={'normal':'1','x':1})]}, *[{'rows':[dict(id='x',candidate='1',stated={'normal':'1'},**{k:v})]} for k,v in [('installed',[]),('policy','allow-pre'),('stated_by','packaging-25')]], {'rows':[dict(valid,installed=[])]}, {'rows':[listing('>=1',[],[],stated_by='packaging-25')]}, {'rows':[dict(valid,policy='bad')]}, {'rows':[dict(valid,stated_by='bad')]}, {'rows':[dict(candidate='1',specifier='>=1',stated=True)]}]
        for data in invalid:
            with self.subTest(data=data):
                with self.assertRaises(InputError): validate(data)
                stdout, stderr = io.StringIO(), io.StringIO()
                with warnings.catch_warnings(), patch('pathlib.Path.read_text', return_value=json.dumps(data)), patch.object(sys, 'argv', ['version_spec_check', 'input']), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exit_result:
                    warnings.simplefilter('ignore', RuntimeWarning)
                    runpy.run_module('version_spec_check', run_name='__main__')
                self.assertEqual(exit_result.exception.code, 2)
                self.assertEqual(stdout.getvalue(), '')
                self.assertTrue(stderr.getvalue().startswith('error: '))
        validate({'rows':[]})
        for args in [[],['a','b'],['--bad'],['missing-file'],['samples']]:
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, '-B', '-m', 'version_spec_check', *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, '')
                self.assertTrue(result.stderr.startswith('error: '))
        inputs = ['[' * 2000 + ']' * 2000, '{', '{"rows":[],"rows":[]}', '{"rows": NaN}', '{"rows":[' + '9' * 5000 + ']}', UnicodeDecodeError('utf8', b'\xff', 0, 1, 'bad')]
        for content in inputs:
            read = patch('pathlib.Path.read_text', side_effect=content) if isinstance(content, Exception) else patch('pathlib.Path.read_text', return_value=content)
            stdout, stderr = io.StringIO(), io.StringIO()
            with self.subTest(content=str(content)[:40]), warnings.catch_warnings(), read, patch.object(sys, 'argv', ['version_spec_check', 'input']), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exit_result:
                warnings.simplefilter('ignore', RuntimeWarning)
                runpy.run_module('version_spec_check', run_name='__main__')
            self.assertEqual(exit_result.exception.code, 2)
            self.assertEqual(stdout.getvalue(), '')
            self.assertTrue(stderr.getvalue().startswith('error: '))
        # Use a strict UTF-8 stream, as the CLI does when stdout is piped.
        raw_output = io.BytesIO()
        output = io.TextIOWrapper(raw_output, encoding='utf-8', errors='strict', write_through=True)
        error_output = io.StringIO()
        content = json.dumps({'rows': [dict(id='surrogate', candidate='\ud800', stated={'normal': 'x'})]})
        with patch('pathlib.Path.read_text', return_value=content), contextlib.redirect_stdout(output), contextlib.redirect_stderr(error_output):
            self.assertEqual(main(['input']), 1)
        self.assertEqual(raw_output.getvalue(), b'input surrogate invalid-version error: valid-version vs \\ud800 (rule: Normalization)\n')
        self.assertEqual(error_output.getvalue(), '')
        output.detach()
        out=io.StringIO()
        with patch('pathlib.Path.read_text', return_value='{"rows":[]}'), contextlib.redirect_stdout(out): self.assertEqual(main(['input']),0)
        self.assertEqual(out.getvalue(),'')

    def test_cli_committed_samples_end_to_end(self):
        for name, code in [('clean',0),('advisories',0),('errors',1),('bad_input',2)]:
            with self.subTest(name=name):
                result=subprocess.run([sys.executable,'-B','-m','version_spec_check',f'samples/{name}.json'],capture_output=True,text=True)
                expected=Path(f'samples/{name}.stderr.expected.txt' if code==2 else f'samples/{name}.expected.txt').read_text()
                self.assertEqual(result.returncode,code)
                self.assertEqual(result.stdout, '' if code==2 else expected)
                self.assertEqual(result.stderr, expected if code==2 else '')

if __name__ == '__main__': unittest.main()
