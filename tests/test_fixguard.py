# -*- coding: utf-8 -*-
"""fixguard：①測試模式／受保護路徑不在素材旁寫 .xmp（也不 embed）②ffprobe 重複輸出（'24000/1001\\n\\n24000/1001'）取第一個非空行。
執行：python -I tests/test_fixguard.py"""
import ast, json, os, stat, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
_APP = tempfile.mkdtemp(prefix='fgapp_')
os.environ['EDITDESK_APPDIR'] = _APP
os.environ['EDITDESK_HABITS_DIR'] = _APP
import xmp_sidecar as X  # noqa: E402

UPD = {'tags': (1, {'people': [], 'scene': [{'label': 'x'}]})}


def mk(d, name='a.mp4'):
    p = os.path.join(d, name); open(p, 'wb').write(b'0' * 4096); return p


def proj(d):
    p = os.path.join(d, 'proj'); os.makedirs(os.path.join(p, 'reel'), exist_ok=True)
    json.dump({'media': {'dir': d}, 'mode': 'reel'}, open(os.path.join(p, 'project.json'), 'w')); return p


class Guard(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='fg_'); X._FP_MEMO.clear()
        self.saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith('EDITDESK_') and k not in ('EDITDESK_APPDIR', 'EDITDESK_HABITS_DIR')}

    def tearDown(self):
        for k in [k for k in os.environ if k.startswith('EDITDESK_') and k not in ('EDITDESK_APPDIR', 'EDITDESK_HABITS_DIR')]: del os.environ[k]
        os.environ.update(self.saved)

    def test_normal_writes_side(self):                      # 正式使用者行為不變
        m = mk(self.d); r = X.put(m, proj(self.d), UPD)
        self.assertEqual(r, m + '.xmp'); self.assertTrue(os.path.exists(m + '.xmp'))

    def test_test_mode_goes_to_cache(self):
        for k, v in (('EDITDESK_CUTTEST', '1'), ('EDITDESK_UITEST', '1'), ('EDITDESK_HOME', self.d), ('EDITDESK_REELTEST', 'x')):
            os.environ[k] = v
            self.assertTrue(X.test_mode(), k)
            d = tempfile.mkdtemp(dir=self.d); m = mk(d); X._FP_MEMO.clear()
            r = X.put(m, proj(d), UPD)
            self.assertTrue(r and r != m + '.xmp' and os.path.exists(r), k)
            self.assertFalse(os.path.exists(m + '.xmp'), k)
            del os.environ[k]

    def test_protected_dirs_refused_and_logged(self):
        for top in ('kacha_fixtures', 'test_media'):
            d = os.path.join(self.d, top, 'sub'); os.makedirs(d); m = mk(d)
            lg = os.path.join(self.d, 'g.log'); os.environ['EDITDESK_XMP_GUARD_LOG'] = lg
            self.assertTrue(X.protected(m))
            r = X.put(m, proj(self.d), UPD)
            self.assertFalse(os.path.exists(m + '.xmp'), top)
            self.assertTrue(r and os.path.exists(r))
            self.assertIn(m, open(lg, encoding='utf-8').read())
            self.assertEqual(X.embed(m, proj(self.d))['why'], 'guard')
            self.assertFalse([f for f in os.listdir(d) if f.endswith('.xmp') or '.kacha' in f])

    def test_not_protected(self):
        self.assertFalse(X.protected(os.path.join(self.d, 'media', 'a.mp4')))


class FirstLine(unittest.TestCase):
    def _load(self, fname):
        src = open(os.path.join(ROOT, 'core', fname), encoding='utf-8').read()
        tree = ast.parse(src)
        fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('first_line', 'probe', 'info')]
        sh = os.path.join(tempfile.mkdtemp(prefix='fp_'), 'ffprobe')
        if os.name == 'nt':                                                  # Windows 跑不了 #!/bin/sh：用 .bat 叫 python 假腳本
            py = sh + '_fake.py'
            open(py, 'w').write('import sys\na = " ".join(sys.argv[1:])\nsys.stdout.write("24000/1001\\n\\n24000/1001\\n" if "r_frame_rate" in a else "2\\n\\n2\\n" if "channels" in a else "1.5\\n" if "duration" in a else "")\n')
            sh += '.bat'; open(sh, 'w').write('@"%s" "%s" %%*\r\n' % (sys.executable, py))
        else:
            open(sh, 'w').write('#!/bin/sh\ncase "$*" in *r_frame_rate*) printf "24000/1001\\n\\n24000/1001\\n";; *channels*) printf "2\\n\\n2\\n";; *duration*) printf "1.5\\n";; *) printf "";; esac\n')
            os.chmod(sh, 0o755)
        g = {'subprocess': subprocess, 'os': os, 'FP': sh, 'NUM': 30, 'DEN': 1, 'common': None}
        exec(compile(ast.Module(fns, []), fname, 'exec'), g)
        return g

    def test_otio_info(self):
        g = self._load('export_otio.py'); p = tempfile.mktemp()
        open(p, 'w').write('x')
        self.assertEqual(g['info'](p)[:2], (24000, 1001))

    def test_first_line(self):
        g = self._load('export_otio.py'); f = g['first_line']
        self.assertEqual(f('24000/1001\n\n24000/1001\n'), '24000/1001'); self.assertEqual(f('\n\n'), ''); self.assertEqual(f('1920,1080'), '1920,1080')

    def test_pr_stack_probe(self):
        src = open(os.path.join(ROOT, 'core', 'export_pr_stack.py'), encoding='utf-8').read()
        self.assertIn('return first_line(out)', src)


if __name__ == '__main__':
    unittest.main()
