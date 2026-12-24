"""clog：使用者 Log 曲線庫（core/hdr_lut.py curves_*／curve_clean／media_meta）。
執行：~/venvs/editdesk/bin/python -I tests/test_log_curves.py（要 numpy；ffprobe 有就多測一項真檔 metadata）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'core'))
import hdr_lut as H  # noqa: E402

LOG = os.path.join(HERE, 'fixtures', 'col1_log.cube')
CLI = [sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'hdr_lut.py')]


class Curves(unittest.TestCase):
    def setUp(self):
        self.lib = tempfile.mkdtemp(prefix='clog_'); shutil.copy(LOG, self.lib)
    def tearDown(self): shutil.rmtree(self.lib, ignore_errors=True)
    def mk(self, **kw):
        c = {'name': 'Canon C-Log3', 'lut': 'col1_log.cube', 'match': {'make': 'canon', 'gamma': 'c-log3'}}; c.update(kw); return c

    def test_roundtrip(self):
        c = H.curves_save(self.lib, self.mk()); self.assertTrue(c['id'])
        self.assertEqual(H.curves_load(self.lib), [c])
        c2 = H.curves_save(self.lib, dict(c, name='改名'))                      # 同 id＝更新，不是新增
        self.assertEqual([x['name'] for x in H.curves_load(self.lib)], ['改名']); self.assertEqual(c2['id'], c['id'])
        self.assertEqual(H.curves_del(self.lib, c['id']), 1); self.assertEqual(H.curves_load(self.lib), [])
        self.assertEqual(H.curves_del(self.lib, 'nope'), 0)

    def test_bad_input(self):
        for bad, frag in ((self.mk(name=' '), '名稱'), (self.mk(lut='x.txt'), 'LUT'), (self.mk(match={}), '條件'), (self.mk(match={'make': ' '}), '條件'),
                          (self.mk(lut='missing.cube'), '不在庫裡')):
            with self.assertRaises(H.LutError) as e: H.curves_save(self.lib, bad)
            self.assertIn(frag, str(e.exception))
        open(os.path.join(self.lib, 'bad.cube'), 'w').write('LUT_3D_SIZE 2\n0 0 0\n')   # 壞 LUT：格數對不上
        with self.assertRaises(H.LutError): H.curves_save(self.lib, self.mk(lut='bad.cube'))
        with self.assertRaises(H.LutError): H.curves_save(self.lib, 'x')
        self.assertEqual(H.curves_load(self.lib), [])

    def test_lut_path_is_basename(self):
        c = H.curves_save(self.lib, self.mk(lut='../../etc/' + 'col1_log.cube')); self.assertEqual(c['lut'], 'col1_log.cube')

    def test_broken_store_is_empty(self):
        open(H.curves_path(self.lib), 'w').write('{壞'); self.assertEqual(H.curves_load(self.lib), [])
        open(H.curves_path(self.lib), 'w').write(json.dumps({'curves': [{'name': '', 'lut': 'a.cube'}, 5]})); self.assertEqual(H.curves_load(self.lib), [])

    def test_match(self):
        a = H.curves_save(self.lib, self.mk())
        b = H.curves_save(self.lib, self.mk(name='檔名', match={'name': 'A00*.mp4'}))
        c = H.curves_save(self.lib, self.mk(name='型號', match={'make': 'Canon', 'model': 'R5', 'gamma': 'log3'}))
        cs = H.curves_load(self.lib)
        m = {'make': 'Canon', 'model': 'EOS R5 C', 'gamma': ['bt2020', 'Canon Log 3', 'C-Log3'], 'name': 'A001_0001.MP4'}
        self.assertEqual([x['id'] for x in H.curves_match(m, cs)], [c['id'], a['id'], b['id']])   # 條件多的排前
        self.assertEqual([x['id'] for x in H.curves_match(dict(m, make='Sony', name='x.mov'), cs)], [])
        self.assertEqual([x['id'] for x in H.curves_match(dict(m, gamma=[]), cs)], [b['id']])      # 缺 Gamma＝不符合要 Gamma 的
        self.assertEqual(H.curves_match({}, cs), [])                                               # 空 metadata 不會誤中
        self.assertEqual(H.curves_match(m, [{'id': 'z', 'name': 'n', 'lut': 'a.cube', 'match': {}}]), [])   # 沒條件的不比對

    def test_cli(self):
        r = lambda *a: json.loads(subprocess.run(CLI + list(a), capture_output=True).stdout.decode().strip().splitlines()[-1])
        s = r('--curve-op', 'save', '--lib', self.lib, '--json', json.dumps(self.mk(), ensure_ascii=False)); self.assertTrue(s['ok'])
        self.assertEqual(len(r('--curve-op', 'list', '--lib', self.lib)['curves']), 1)
        self.assertFalse(r('--curve-op', 'save', '--lib', self.lib, '--json', '{"name":"x"}')['ok'])
        self.assertEqual(r('--curve-op', 'del', '--lib', self.lib, '--id', s['curve']['id'])['n'], 1)

    # ---- clogfix（rev_clog 審查）----
    def _put(self, text, enc='utf-8'):
        with open(H.curves_path(self.lib), 'wb') as f: f.write(text.encode(enc))
    def _two(self):
        return json.dumps({'v': 1, 'future': {'x': 1}, 'curves': [
            {'id': 'a1', 'name': 'A', 'lut': 'col1_log.cube', 'match': {'make': 'x'}, 'extra': 7},
            {'id': 'b2', 'name': 'B', 'lut': 'col1_log.cube', 'match': {'make': 'y'}}]}, ensure_ascii=False)

    def test_r1_bom_is_readable_and_save_keeps_old(self):
        self._put('\ufeff' + self._two(), 'utf-8')                         # 記事本存的 BOM
        self.assertEqual([c['name'] for c in H.curves_load(self.lib)], ['A', 'B'])
        H.curves_save(self.lib, self.mk(name='C'))
        self.assertEqual(sorted(c['name'] for c in H.curves_load(self.lib)), ['A', 'B', 'C'])

    def test_r1_broken_store_is_quarantined_not_wiped(self):
        bad = self._two().replace(']}', ',]}')                              # 多一個逗號
        self._put(bad); self.assertEqual(H.curves_load(self.lib), [])        # 偵測用：寬鬆
        c = H.curves_save(self.lib, self.mk(name='D'))
        self.assertEqual(c['bad'], 'curves.json.bad'); self.assertEqual(open(os.path.join(self.lib, 'curves.json.bad'), encoding='utf-8').read(), bad)   # 原檔原樣保留
        self.assertEqual([x['name'] for x in H.curves_load(self.lib)], ['D'])
        self._put('{再壞'); c2 = H.curves_save(self.lib, self.mk(name='E'))   # 第二次壞：不蓋掉第一份 .bad
        self.assertNotEqual(c2['bad'], 'curves.json.bad'); self.assertEqual(open(os.path.join(self.lib, 'curves.json.bad'), encoding='utf-8').read(), bad)

    def test_r1_del_on_broken_store_touches_nothing(self):
        self._put('{壞'); self.assertEqual(H.curves_del(self.lib, 'a1'), 0)
        self.assertEqual(open(H.curves_path(self.lib), encoding='utf-8').read(), '{壞'); self.assertFalse(os.path.exists(os.path.join(self.lib, 'curves.json.bad')))
        self._put(json.dumps(['not', 'a', 'dict'])); self.assertEqual(H.curves_del(self.lib, 'a1'), 0)   # 格式不對也一樣

    def test_r1_unknown_fields_survive(self):
        self._put(self._two()); H.curves_save(self.lib, dict(H.curves_load(self.lib)[0], name='A2')); H.curves_del(self.lib, 'b2')
        j = json.load(open(H.curves_path(self.lib), encoding='utf-8'))
        self.assertEqual(j['future'], {'x': 1}); self.assertEqual(j['curves'][0]['extra'], 7); self.assertEqual([c['name'] for c in j['curves']], ['A2'])

    def test_g1_no_id_curves_get_stable_distinct_ids(self):
        self._put(json.dumps({'curves': [{'name': 'P', 'lut': 'col1_log.cube', 'match': {'make': 'p'}}, {'name': 'Q', 'lut': 'col1_log.cube', 'match': {'make': 'q'}}]}))
        a = H.curves_load(self.lib); self.assertEqual(len({c['id'] for c in a}), 2); self.assertTrue(all(c['id'] for c in a)); self.assertEqual(a, H.curves_load(self.lib))
        H.curves_save(self.lib, dict(a[0], name='P2'))                      # 編輯＝改那一條，不多出複本
        self.assertEqual(sorted(c['name'] for c in H.curves_load(self.lib)), ['P2', 'Q'])
        self.assertEqual(H.curves_del(self.lib, a[1]['id']), 1); self.assertEqual([c['name'] for c in H.curves_load(self.lib)], ['P2'])   # 刪一條不會整批刪

    def test_g2_brackets_in_name_pattern_are_literal(self):
        cs = [H.curve_clean(self.mk(match={'name': 'Clip[1]'}))]
        self.assertEqual(len(H.curves_match({'name': 'Clip[1].mp4'}, cs)), 1); self.assertEqual(H.curves_match({'name': 'Clip1.mp4'}, cs), [])
        cs = [H.curve_clean(self.mk(match={'name': 'A[1]*.mov'}))]; self.assertEqual(len(H.curves_match({'name': 'a[1]_x.MOV'}, cs)), 1)

    def test_y4_error_codes(self):
        for bad, code in ((self.mk(name=' '), 'no_name'), (self.mk(lut='x.txt'), 'no_lut'), (self.mk(match={}), 'no_cond'), (self.mk(lut='missing.cube'), 'not_in_lib'), ('x', 'no_data')):
            with self.assertRaises(H.CurveError) as e: H.curves_save(self.lib, bad)
            self.assertEqual(e.exception.code, code)
        open(os.path.join(self.lib, 'bad.cube'), 'w').write('LUT_3D_SIZE 2\n0 0 0\n')
        with self.assertRaises(H.CurveError) as e: H.curves_save(self.lib, self.mk(lut='bad.cube'))
        self.assertEqual(e.exception.code, 'lut_bad')
        r = lambda *a: json.loads(subprocess.run(CLI + list(a), capture_output=True).stdout.decode().strip().splitlines()[-1])
        j = r('--curve-op', 'save', '--lib', self.lib, '--json', '{"name":"x"}'); self.assertEqual((j['ok'], j['code']), (False, 'no_lut'))
        j = r('--curve-op', 'save', '--lib', self.lib, '--json', json.dumps(self.mk(lut='missing.cube'))); self.assertEqual((j['code'], j['arg']), ('not_in_lib', 'missing.cube'))

    def test_media_meta_real_file(self):
        ff = shutil.which('ffprobe') or '/opt/homebrew/bin/ffprobe'
        if not (os.path.exists(ff) and shutil.which('ffmpeg')): self.skipTest('沒有 ffmpeg')
        f = os.path.join(self.lib, 'A001_t.mov')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=gray:s=64x64:d=0.2:r=10', '-c:v', 'libx264', '-x264-params', 'colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc',
                        '-metadata', 'make=Canon', '-metadata', 'model=EOS R5', '-y', f], check=True)
        m = H.media_meta(f, ff)
        self.assertEqual((m['make'], m['model']), ('Canon', 'EOS R5')); self.assertIn('arib-std-b67', m['gamma']); self.assertEqual(m['name'], 'A001_t.mov')
        H.curves_save(self.lib, self.mk(name='h', match={'make': 'canon', 'gamma': 'arib'}))
        self.assertEqual(len(H.curves_match(m, H.curves_load(self.lib))), 1)


if __name__ == '__main__': unittest.main()
