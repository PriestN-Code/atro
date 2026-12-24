# -*- coding: utf-8 -*-
"""col1（2026-11-29）調色第一期：參數表一致、舊專案輸出不變、LUT 讀檔、監視器 vs 輸出 ΔE00。
計畫 內部計畫文件 §4、§5。

執行：python -I tests/test_color_grade.py              （靜態檢查＋numpy；要 venv 的 numpy）
對拍（Mac，要 mpv＋ffmpeg，會開小視窗）：EDITDESK_COLOR_MPV=1 python -I tests/test_color_grade.py
  合成色卡（SDR 709＋HLG／PQ）＋小安夾具一格人像（有夾具才跑）→ ①mpv 掛 desktop/reel/kgrot.glsl（＋LUT 產生檔）截圖 ②reel_text.color_filter 輸出再用 mpv 截圖 → 每塊 ΔE00。
  門檻：每組平均 <1、最大 <3（計畫 §4.8）。"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import reel_text as RT  # noqa: E402
import hdr_lut  # noqa: E402

CP = json.load(open(os.path.join(ROOT, 'core', 'color_params.json'), encoding='utf-8'))
NODE = 'node'


class Params(unittest.TestCase):
    def test_table(self):
        ks = set(CP['params']); grp = [k for g in CP['groups'].values() for k in g]
        self.assertEqual(sorted(grp), sorted(ks), '每個參數都要在一個組裡（右欄靠 groups 排）')
        self.assertEqual(set(RT.OPT_KEYS) | {'brightness', 'contrast', 'saturation'}, ks)   # color2：暈影（VIG_KEYS）
        for k, v in CP['params'].items(): self.assertTrue(v['range'][0] <= v['def'] <= v['range'][1], k)
        self.assertEqual(CP['groups']['basic'], ['brightness', 'contrast', 'saturation', 'temp'], '簡易只露 4 條（作者 11/29 §6-6）')

    def test_tracks(self):
        """拉桿軌道漸層（colui）：每個參數都指到 tracks 裡有的軌道；顏色只用 #rrggbb／#rrggbbaa、每層至少兩個；band 在 0～1 而且由上到下"""
        import re
        T = {k: v for k, v in CP['tracks'].items() if not k.startswith('_')}
        for k, v in CP['params'].items(): self.assertIn(v.get('track'), T, k)
        self.assertEqual(set(v['track'] for v in CP['params'].values()), set(T), '沒人用的軌道不要留')
        for name, layers in T.items():
            self.assertTrue(isinstance(layers, list) and layers, name)
            for l in layers:
                self.assertGreaterEqual(len(l['stops']), 2, name)
                for c in l['stops']: self.assertRegex(c, r'^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$', name)
                b = l.get('band', [0, 1]); self.assertTrue(0 <= b[0] < b[1] <= 1, name)

    def test_narrow_ranges(self):
        """範圍統一＝介面窄範圍（作者 11/29 §6-4）：亮度 ±0.3、對比 0.7～1.5、飽和 0～2；reel_edit 驗證、norm_color 夾值都用這組"""
        self.assertEqual(CP['params']['brightness']['range'], [-0.3, 0.3]); self.assertEqual(CP['params']['contrast']['range'], [0.7, 1.5]); self.assertEqual(CP['params']['saturation']['range'], [0, 2])
        import reel_edit
        for k, v in CP['params'].items(): self.assertEqual(reel_edit.COLOR_RANGE[k][:2], tuple(v['range']), k)
        n = RT.norm_color({'preset': 'none', 'brightness': 0.9, 'contrast': 1.9, 'saturation': 2.8, 'temp': 5})
        self.assertEqual((n['brightness'], n['contrast'], n['saturation'], n['temp']), (0.3, 1.5, 2.0, 1.0))

    def test_plugin_whitelist(self):
        """外掛白名單 clip.color.* 的範圍與預設＝參數表（外掛白名單核對）"""
        PP = json.load(open(os.path.join(ROOT, 'desktop', 'plugin_params.json'), encoding='utf-8'))
        got = {p['path'][len('clip.color.'):]: p for p in PP['params'] if p['path'].startswith('clip.color.') and p['type'] == 'number'}
        self.assertEqual(set(got), set(CP['params']))
        for k, v in CP['params'].items():
            self.assertEqual(got[k]['range'], v['range'], k); self.assertEqual(got[k]['default'], v['def'], k); self.assertTrue(got[k]['live'], k)
        self.assertEqual(PP['lists']['color.presets'], CP['presets'])
        js = open(os.path.join(ROOT, 'desktop', 'plugin_panel.js'), encoding='utf-8').read()
        m = re.search(r'const COL_DEF = (\{.*?\});', js); d = json.loads(re.sub(r'(\w+):', r'"\1":', m.group(1)))
        self.assertEqual(d, {k: v['def'] for k, v in CP['params'].items()})

    def test_locales(self):
        for f in ('zh-TW', 'en', 'ja'):
            L = json.load(open(os.path.join(ROOT, 'locales', f + '.json'), encoding='utf-8'))
            for k in RT.OPT_KEYS: self.assertIn('reel.insp.color.p.' + k, L, f); self.assertIn('plugin.param.clip.color.' + k, L, f)
            for g in ('basic', 'light', 'tone', 'look', 'log'): self.assertIn('reel.insp.color.grp.' + g, L, f)

    def test_kn_js_parity(self):
        """監視器 knVals（intcol 起在 tlshared.js TLSHARED.KC）＝reel_text.kn_vals（同一組係數、同式）"""
        js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
        a = js.index('    function knVals(c) {'); b = js.index('\n    }\n', a) + 6
        cases = [{'temp': 0.5}, {'tint': -0.7, 'exposure': 1.3}, {'whites': 0.4, 'blacks': -0.2, 'shadows': 0.6, 'highlights': -0.9, 'vibrance': 0.3}, {'temp': -1, 'tint': 1, 'exposure': -2}]
        src = 'const COLP=(%s);const KN_KEYS=%s;%s;console.log(JSON.stringify(%s.map(knVals)));' % (json.dumps(CP), json.dumps(list(RT.NEW_KEYS)), js[a:b], json.dumps(cases))
        try: out = subprocess.run([NODE, '-e', src], capture_output=True, text=True, timeout=30)
        except FileNotFoundError: self.skipTest('沒有 node')
        got = json.loads(out.stdout)
        for c, g in zip(cases, got):
            w = RT.kn_vals(dict({'preset': 'none'}, **c))
            for k in w: self.assertAlmostEqual(w[k], g[k], 9, (c, k))


class OldProjects(unittest.TestCase):
    OLD = [{'preset': 'warm', 'brightness': 0, 'contrast': 1, 'saturation': 1}, {'preset': 'film', 'brightness': 0.1, 'contrast': 1.2, 'saturation': 0.9},
           {'preset': 'vivid', 'brightness': -0.05, 'contrast': 1, 'saturation': 1}, {'preset': 'bw', 'brightness': 0, 'contrast': 1.3, 'saturation': 1},
           {'preset': 'none', 'brightness': 0.2, 'contrast': 0.8, 'saturation': 1.6}, {'preset': 'cool'}]

    def test_filter_bytes_unchanged(self):
        """沒動過新欄位＝濾鏡字串跟改版前一字不差（舊專案輸出位元組不變）"""
        self.assertEqual(RT.color_filter(self.OLD[0]), 'scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp,colorbalance=rs=0.05:rm=0.05:rh=0.03:bs=-0.05:bm=-0.05:bh=-0.03,scale=out_color_matrix=bt709:out_range=tv:in_range=pc,format=yuv420p,eq=contrast=1.0000:saturation=1.0800:brightness=0.0000,format=yuv420p')
        self.assertEqual(RT.color_filter(self.OLD[4]), 'eq=brightness=0.2000:contrast=0.8000:saturation=1.6000,format=yuv420p')
        for c in self.OLD: self.assertNotIn('lut3d', RT.color_filter(c), c)
        self.assertEqual(RT.color_filter(None), ''); self.assertEqual(RT.color_filter({'preset': 'none', 'brightness': 0, 'contrast': 1, 'saturation': 1}), '')

    def test_validate_keeps_shape(self):
        """reel_edit 驗證：舊 color 不多出新欄位；新欄位 0 不寫；on 只有 false 才寫"""
        import reel_edit
        def run(c):
            x = {'id': 's1', 'media': 'm1', 'in_s': 0, 'out_s': 1, 'color': c}; w = []
            reel_edit._clean_r7(x, 's1', 10.0, w); return x['color'], w
        c, w = run(dict(self.OLD[1])); self.assertEqual(set(c), {'preset', 'brightness', 'contrast', 'saturation'})
        c, w = run({'preset': 'none', 'brightness': 0, 'contrast': 1, 'saturation': 1, 'temp': 0.4, 'tint': 0, 'on': True, 'look': {'lut': '../x/teal.cube', 'mix': 1.5}})
        self.assertEqual(c.get('temp'), 0.4); self.assertNotIn('tint', c); self.assertNotIn('on', c); self.assertEqual(c['look'], {'lut': 'teal.cube', 'mix': 1.0}); self.assertTrue(w)
        c, w = run({'preset': 'warm', 'on': False}); self.assertIs(c.get('on'), False)

    def test_on_false(self):
        self.assertEqual(RT.color_filter({'preset': 'warm', 'temp': 0.5, 'on': False}), '')
        self.assertIsNone(RT.norm_color({'preset': 'film', 'on': False}))

    def test_settings_media_log(self):
        import reel_data
        o = reel_data.clean_settings({}, []); self.assertNotIn('media_log', o, '沒設 Log 還原＝settings 不多欄位')
        o = reel_data.clean_settings({'media_log': {'m1': {'lut': 'a/b/slog3.cube'}, 'm2': {'lut': ''}, 'm3': 'x'}}, [])
        self.assertEqual(o['media_log'], {'m1': {'lut': 'slog3.cube', 'on': True}})


class Math(unittest.TestCase):
    def test_identity_and_monotone(self):
        import numpy as np
        g = hdr_lut.grid(17)
        for k in RT.NEW_KEYS:
            for v in (-1, -0.5, 0.5, 1):
                c = RT.norm_color({'preset': 'none', k: v * (2 if k == 'exposure' else 1)}); p = RT.kn_apply(g, RT.kn_vals(c))
                self.assertTrue(np.isfinite(p).all() and p.min() >= 0 and p.max() <= 1, (k, v))
                gray = np.linspace(0, 1, 101)[:, None].repeat(3, 1); y = RT.kn_apply(gray, RT.kn_vals(c)) @ np.array(RT.Y709)
                self.assertTrue((np.diff(y) >= -1e-9).all(), '灰階要單調：%s=%g' % (k, v))
        self.assertIsNone(RT.kn_vals(RT.norm_color({'preset': 'warm'})))

    def test_temp_calibration(self):
        """係數校準（color_params coef 註解）：temp +100 → R/B 線性比約 1.45（≈D65 白在 5000K 左右光源下的樣子）；亮度不變；highlights／shadows ±100 中心點 ±0.105"""
        import numpy as np
        v = RT.kn_vals(RT.norm_color({'preset': 'none', 'temp': 1})); w = RT.kn_apply(np.array([[0.5, 0.5, 0.5]]), v)[0]
        lin = hdr_lut.bt709_inv_oetf(w); self.assertTrue(1.35 < lin[0] / lin[2] < 1.6, lin[0] / lin[2])
        self.assertAlmostEqual(float(np.array([v['gr'], v['gg'], v['gb']]) @ np.array(RT.Y709)), 1.0, 9)
        f = lambda c, v: float((RT.kn_apply(np.array([[v] * 3]), RT.kn_vals(RT.norm_color(dict({'preset': 'none'}, **c)))) @ np.array(RT.Y709))[0])
        y = [f({'shadows': 1}, 0.25), f({'highlights': -1}, 0.75)]
        self.assertAlmostEqual(y[0] - 0.25, 0.105, 2); self.assertAlmostEqual(y[1] - 0.75, -0.105, 2)

    def test_cube_cache_and_old_part(self):
        """新欄位＝一顆 cube（33³；有 LUT＝65³），同參數同檔名；舊段在 cube 裡的定點仿算＝kgrot.glsl"""
        import numpy as np
        d = tempfile.mkdtemp(prefix='col1_')
        c = {'preset': 'film', 'brightness': 0.05, 'contrast': 1.2, 'saturation': 1.1, 'temp': 0.3}
        f1 = RT.color_filter(c, cdir=d); f2 = RT.color_filter(dict(c), cdir=d)
        self.assertEqual(f1, f2); self.assertIn('lut3d=', f1); self.assertEqual(f1.count('lut3d'), 1)
        p = re.search(r"file='([^']+)'", f1).group(1).replace('\\:', ':'); L = hdr_lut.read_lut(p); self.assertEqual(L['n'], CP['lut']['new_size'])   # .replace：ffmpeg 濾鏡跳脫（Windows 磁碟機代號 C\:）還原成真路徑
        x = np.array([[0.2, 0.5, 0.8], [0.9, 0.1, 0.4]]); want = RT.color_chain(x, RT.norm_color(c))
        self.assertLess(np.abs(hdr_lut.lut_sample(L, x) - want).max(), 2.5 / 255)


class Luts(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='col1lut_')

    def w(self, n, txt):
        p = os.path.join(self.d, n); open(p, 'w', encoding='utf-8').write(txt); return p

    def test_cube3d_1d_3dl(self):
        import numpy as np
        g = hdr_lut.grid(5); hdr_lut.save_cube(os.path.join(self.d, 'id.cube'), g, 5)
        L = hdr_lut.read_lut(os.path.join(self.d, 'id.cube')); x = np.random.RandomState(1).rand(50, 3)
        self.assertLess(np.abs(hdr_lut.lut_sample(L, x) - x).max(), 1e-6)
        one = self.w('g.cube', 'LUT_1D_SIZE 3\n0 0 0\n0.25 0.25 0.25\n1 1 1\n'); L1 = hdr_lut.read_lut(one); self.assertEqual(L1['kind'], '1d')
        self.assertAlmostEqual(float(hdr_lut.lut_sample(L1, np.array([[0.5, 0.5, 0.5]]))[0, 0]), 0.25, 2)
        rows = ['0 512 1023'] + ['%d %d %d' % (r * 2047, gg * 2047, b * 2047) for r in range(3) for gg in range(3) for b in range(3)]   # .3dl：B 變最快、12 位元
        L3 = hdr_lut.read_lut(self.w('a.3dl', '\n'.join(rows) + '\n')); self.assertEqual(L3['n'], 3)
        self.assertLess(np.abs(hdr_lut.lut_sample(L3, x) - x).max(), 2e-3)
        dm = self.w('dm.cube', 'LUT_3D_SIZE 2\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 2 2 2\n' + '\n'.join('%g %g %g' % (r, gg, b) for b in (0, 1) for gg in (0, 1) for r in (0, 1)) + '\n')
        self.assertAlmostEqual(float(hdr_lut.lut_sample(hdr_lut.read_lut(dm), np.array([[1.0, 1.0, 1.0]]))[0, 0]), 0.5, 6)

    def test_bad_files(self):
        for txt, msg in (('hello', 'LUT_3D_SIZE'), ('LUT_3D_SIZE 3\n0 0 0\n', '27'), ('LUT_3D_SIZE 200\n', '2～129'), ('LUT_3D_SIZE 2\nDOMAIN_MIN 1 1 1\nDOMAIN_MAX 0 0 0\n', '輸入範圍'), ('LUT_3D_SIZE 2\n' + '1 2 x\n' * 8, '三個數字')):
            r = hdr_lut.lut_check(self.w('bad.cube', txt)); self.assertFalse(r['ok']); self.assertIn(msg, r['error'])
        self.assertEqual(hdr_lut.lut_guess('Sony_SLog3_to_709.cube'), 'log'); self.assertEqual(hdr_lut.lut_guess('Teal_Orange.cube'), 'look')

    def test_detect_log_sidecar(self):
        v = os.path.join(self.d, 'C0001.MP4'); open(v, 'wb').write(b'\0' * 100)
        open(os.path.join(self.d, 'C0001M01.XML'), 'w').write('<NonRealTimeMeta><AcquisitionRecord><Group name="CameraUnitMetadataSet"><Item name="CaptureGammaEquation" value="s-log3-cine"/></Group></AcquisitionRecord></NonRealTimeMeta>')
        self.assertEqual(hdr_lut.detect_log(v), 'S-Log3')
        w = os.path.join(self.d, 'b.mp4'); open(w, 'wb').write(b'xx<Item name="CaptureGammaEquation" value="s-log2"/>yy'); self.assertEqual(hdr_lut.detect_log(w), 'S-Log2')
        z = os.path.join(self.d, 'c.mp4'); open(z, 'wb').write(b'plain'); self.assertEqual(hdr_lut.detect_log(z), '')

    def test_bom_cube(self):
        """colorfix 🟡6：記事本存的 UTF-8 BOM .cube 要能讀（.3dl 同一段）"""
        g = hdr_lut.grid(2); hdr_lut.save_cube(os.path.join(self.d, 'n.cube'), g, 2)
        raw = open(os.path.join(self.d, 'n.cube'), 'rb').read(); b = os.path.join(self.d, 'bom.cube'); open(b, 'wb').write(b'\xef\xbb\xbf# made in notepad\n' + raw)
        self.assertTrue(hdr_lut.lut_check(b)['ok']); self.assertEqual(hdr_lut.read_lut(b)['n'], 2)

    def test_detect_log_ignores_free_text(self):
        """colorfix 🟡5：標題／備註寫 vlog 不算 Log 片；真的 gamma 標籤（handler_name 等）照認"""
        ff = shutil.which('ffmpeg'); fp = shutil.which('ffprobe')
        if not ff or not fp: self.skipTest('沒有 ffmpeg')
        def mk(n, **md):
            o = os.path.join(self.d, n); a = [ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x64:d=0.2:r=10']
            for k, v in md.items(): a += ['-metadata:s:v:0' if k == 'handler_name' else '-metadata', '%s=%s' % (k, v)]
            subprocess.run(a + [o], check=True); return o
        self.assertEqual(hdr_lut.detect_log(mk('t.mp4', title='週末 vlog 第3集', comment='dlog clog'), ffprobe=fp), '')
        self.assertEqual(hdr_lut.detect_log(mk('g.mp4', handler_name='S-Log3'), ffprobe=fp), 'S-Log3')

    def test_glsl_generate(self):
        hdr_lut.save_cube(os.path.join(self.d, 'l.cube'), hdr_lut.grid(9), 9)
        out = hdr_lut.color_glsl(os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), {'log': [os.path.join(self.d, 'l.cube')], 'look': []}, os.path.join(self.d, 'k.glsl'), 9)
        t = open(out, encoding='utf-8').read()
        self.assertIn('//!TEXTURE kl_log\n//!SIZE 9 9 9\n//!FORMAT rgba16', t); self.assertIn('//!TEXTURE kl_look\n//!SIZE 2 2 2', t)
        self.assertIn('//!BIND kl_log', t); self.assertNotIn('//@KL', t); self.assertIn('ext = !ext;', t); self.assertNotIn('kacha rotate', t)
        body = open(os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), encoding='utf-8').read()
        self.assertLess(body.index('kacha color'), body.index('kacha rotate'), '調色 pass 要排在旋轉前（OUTPUT 同階段照檔案順序）')
        self.assertEqual(len(re.findall(r'//!HOOK MAIN', body)), 0, '調色不在 MAIN（HDR 色調映射之前）')
        ok = re.findall(r'//!PARAM \w+\n//!TYPE \w+\n[-0-9.]+\n(?=//!)', body)   # PARAM 值後面不能接註解（libplacebo 當成資料）
        self.assertEqual(len(ok), body.count('//!PARAM'))


class Colorfix(unittest.TestCase):
    """colorfix（rev_color1 🟡2／🟢9／🟢11）"""
    def setUp(self): self.d = tempfile.mkdtemp(prefix='cfix_'); self.w0 = list(RT.WARN)

    def tearDown(self): RT.WARN[:] = self.w0; RT.LUT_LIB = None; RT.CUBE_FORMULA = 1

    def test_cube_failure_warns(self):
        """🟡2：cube 做不出來＝WARN 有明確警告（reel_render 的 warnings 帶出去），不只 print"""
        orig = hdr_lut.save_cube
        def boom(*a, **k): raise OSError('disk full')
        hdr_lut.save_cube = boom
        try: f = RT.color_filter({'temp': 0.8, 'exposure': 1}, proj=self.d, cdir=self.d)
        finally: hdr_lut.save_cube = orig
        self.assertEqual(f, 'format=yuv420p'); self.assertTrue(any('沒套上' in w and 'disk full' in w for w in RT.WARN), RT.WARN)

    def test_cube_signature_formula(self):
        """🟢11：公式版本=1 簽章同舊（舊專案 cube 檔名不變）；bump 之後換檔名"""
        c = RT.norm_color({'temp': 0.5}); p1 = RT.color_cube(c, proj=self.d, cdir=self.d)
        self.assertEqual(p1, RT.color_cube(c, proj=self.d, cdir=self.d))
        h = __import__('hashlib').sha1(json.dumps([RT.color_params()['ver'], RT.color_params()['coef'], c, None, None, RT.color_params()['lut']['new_size']], sort_keys=True).encode()).hexdigest()[:16]
        self.assertTrue(p1.endswith('col_%s.cube' % h), p1)
        RT.CUBE_FORMULA = 2; p2 = RT.color_cube(c, proj=self.d, cdir=self.d); self.assertNotEqual(p1, p2)

    def test_lut_lib_fallback(self):
        """🟢9：縮圖用 LUT_LIB 從庫讀（不複製進專案）；沒設＝只看專案"""
        lib = os.path.join(self.d, 'lib'); os.makedirs(lib); hdr_lut.save_cube(os.path.join(lib, 'x.cube'), hdr_lut.grid(2), 2)
        proj = os.path.join(self.d, 'proj'); os.makedirs(proj)
        self.assertIsNone(RT.lut_file('x.cube', proj)); RT.LUT_LIB = lib
        self.assertEqual(RT.lut_file('x.cube', proj), os.path.join(lib, 'x.cube')); self.assertFalse(os.path.exists(RT.lut_dir(proj)))


# ---------- 對拍（mpv） ----------
@unittest.skipUnless(os.environ.get('EDITDESK_COLOR_MPV') == '1' and sys.platform == 'darwin', 'EDITDESK_COLOR_MPV=1 才跑（Mac，要 mpv，會開小視窗）')
class MonitorVsOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_hdr_natural as T
        cls.T = T; cls.d = tempfile.mkdtemp(prefix='col1mpv_'); d = cls.d
        T.chart(os.path.join(d, 'c.mkv'), 'hlg')
        cls.sdr = os.path.join(d, 'sdr.mp4')
        subprocess.run([T.FF, '-v', 'error', '-y', '-i', os.path.join(d, 'c.mkv'), '-frames:v', '1', '-vf', 'setparams=color_trc=bt709:color_primaries=bt709,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264', '-qp', '0', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', cls.sdr], check=True)
        cls.proj = os.path.join(d, 'proj'); ld = os.path.join(cls.proj, '專案檔', 'luts'); os.makedirs(ld)
        import shutil
        for f in ('col1_look.cube', 'col1_log.cube'): shutil.copy(os.path.join(ROOT, 'tests', 'fixtures', f), ld)
        cls.glsl = hdr_lut.color_glsl(os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), {'log': [os.path.join(ld, 'col1_log.cube')], 'look': [os.path.join(ld, 'col1_look.cube')]}, os.path.join(d, 'kcol.glsl'), CP['lut']['mon_size'])
        cls.rep = []

    @classmethod
    def tearDownClass(cls):
        print('\n'.join(cls.rep))

    def kstr(self, c, lg, lk, hx=0):
        n = RT.norm_color(c); s = 'kc_on=1,kc_hx=%d' % hx
        if RT.kc_old_on(n):
            R = RT.KC_RGB.get(n['preset'], (0,) * 7); _, pc, ps, pb, _ = RT._CP.get(n['preset'], ('', 1.0, 1.0, 0.0, 0)); st = []
            if n['preset'] != 'bw' and (abs(pc - 1) > 1e-6 or abs(ps - 1) > 1e-6 or abs(pb) > 1e-6): st.append(RT.kc_stage(pc, pb, ps))
            if abs(n['brightness']) > 1e-4 or abs(n['contrast'] - 1) > 1e-4 or abs(n['saturation'] - 1) > 1e-4: st.append(RT.kc_stage(n['contrast'], n['brightness'], n['saturation']))
            while len(st) < 2: st.append([4096, 0, 4096, 0])
            s += ',kc_ol=1,kc_rs=%s,kc_rm=%s,kc_rh=%s,kc_bs=%s,kc_bm=%s,kc_bh=%s,kc_cv=%s,kc_bw=%d' % (tuple(R) + (1 if n['preset'] == 'bw' else 0,))
            for i, x in enumerate(st): s += ',kc_cy%d=%d,kc_by%d=%d,kc_cc%d=%d,kc_bc%d=%d' % (i + 1, x[0], i + 1, x[1], i + 1, x[2], i + 1, x[3])
        else: s += ',kc_ol=0'
        v = RT.kn_vals(n)
        if v: s += ',kn_on=1,' + ','.join('kn_%s=%.6f' % (k, v[k]) for k in ('gr', 'gg', 'gb', 'lo', 'hi', 'sh', 'hl', 'vb'))
        if lg >= 0 or lk >= 0: s += ',kl_ext=1,kl_lg=%d,kl_lk=%d,kl_mx=%.4f' % (lg, lk, ((n or {}).get('look') or {}).get('mix', 1))
        return s

    def pair(self, src, c, log=None, extra=(), name=''):
        T = self.T; c = dict({'preset': 'none', 'brightness': 0, 'contrast': 1, 'saturation': 1}, **c)
        out = os.path.join(self.d, 'o.mp4'); f = RT.color_filter(c, log=log, proj=self.proj); info = T.TRC.get(name.split(':')[0])
        pre = (hdr_lut.lut_filter(info, 'bt2020', 'bt2020', 'pc') + ',') if info else ''
        subprocess.run([T.FF, '-v', 'error', '-y', '-i', src, '-frames:v', '1', '-vf', pre + (f + ',' if f else '') + 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', out], check=True)
        lut = bool(log) or 'look' in c
        sh = (self.glsl + ':' if lut else '') + os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl')
        mon = T.patch_vals(T.mpv_shot(src, os.path.join(self.d, 'm.png'), list(extra) + ['--glsl-shaders=' + sh, '--glsl-shader-opts=' + self.kstr(c, 0 if log else -1, 0 if 'look' in c else -1)]))
        ov = T.patch_vals(T.mpv_shot(out, os.path.join(self.d, 'oo.png')))
        de = [T.de00(mon[n], ov[n]) for n, _ in T.PATCHES]; m, mx = sum(de) / len(de), max(de)
        self.rep.append('%-34s ΔE00 平均 %.2f 最大 %.2f' % (name or json.dumps(c)[:34], m, mx)); return m, mx

    def test_sdr_each_param(self):
        for k in RT.NEW_KEYS + ('brightness', 'contrast', 'saturation'):
            P = CP['params'][k]
            for f in (-1, -0.5, 0.5, 1):
                v = P['def'] + f * ((P['range'][1] - P['def']) if f > 0 else (P['def'] - P['range'][0]))
                m, mx = self.pair(self.sdr, {k: v}, name='%s %+g' % (k, v)); self.assertLess(m, 1.0, (k, v)); self.assertLess(mx, 3.0, (k, v))

    def test_sdr_combos_and_luts(self):
        for c, lg in (({'preset': 'warm', 'temp': 0.5, 'contrast': 1.3}, None), ({'preset': 'film', 'exposure': 0.6, 'shadows': 0.5, 'vibrance': 0.4}, None), ({'preset': 'bw', 'temp': 0.4}, None),
                      ({}, 'col1_log.cube'), ({'look': {'lut': 'col1_look.cube', 'mix': 0.6}}, None), ({'preset': 'vivid', 'tint': -0.3, 'look': {'lut': 'col1_look.cube', 'mix': 1}}, 'col1_log.cube')):
            m, mx = self.pair(self.sdr, c, log=lg, name=('log+' if lg else '') + json.dumps(c, ensure_ascii=False)[:28]); self.assertLess(m, 1.0, c); self.assertLess(mx, 3.0, c)

    def test_hdr_after_tonemap(self):
        """HDR 片段：調色在色調映射後（kgrot OUTPUT）＝輸出「先轉 709 再調色」"""
        T = self.T
        for kind in ('hlg', 'pq'):
            src = os.path.join(self.d, kind + '.mkv'); T.chart(src, kind); ex = T.MPV_OPTS + (['--vf-append=format:max-luma=1000'] if kind == 'pq' else [])
            for c in ({'contrast': 1.5}, {'saturation': 1.5}, {'temp': 0.6, 'exposure': 0.4}):
                m, mx = self.pair(src, c, extra=ex, name=kind + ':' + json.dumps(c)); self.assertLess(m, 1.0, (kind, c)); self.assertLess(mx, 3.0, (kind, c))

    def test_portrait(self):
        """人像一格（小安夾具 FX3；沒有夾具就跳過）：縮成 8×4 色塊再放大（每塊 32px 純色），量的是調色算式，不是 4:2:0 色度在邊緣的插值差"""
        import kacha; fx = kacha.FIX
        vids = sorted(os.path.join(r, f) for r, _, fs in os.walk(fx) for f in fs if f.upper().endswith('.MP4') and 'FX3' in f.upper() and 'proxy' not in r.lower())[:1]   # clip8：夾具自帶原檔（media/）後，照說明挑 FX3 人像機（舊夾具沒原檔時這裡實際挑到的是 preview 裡的預覽檔）
        if not vids: self.skipTest('沒有小安夾具')
        src = os.path.join(self.d, 'face.mp4')
        subprocess.run([self.T.FF, '-v', 'error', '-y', '-ss', '5', '-i', vids[0], '-frames:v', '1', '-vf', 'crop=ih:ih,scale=8:4:flags=area,scale=256:128:flags=neighbor,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264', '-qp', '0', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', src], check=True)
        for c in ({'temp': 0.5, 'vibrance': 0.5}, {'exposure': -0.5, 'shadows': 0.6, 'highlights': -0.5}, {'preset': 'warm', 'whites': 0.4, 'look': {'lut': 'col1_look.cube', 'mix': 0.7}}):
            m, mx = self.pair(src, c, name='portrait ' + json.dumps(c)[:22]); self.assertLess(m, 1.0, c); self.assertLess(mx, 3.0, c)


class OverlayLogHint(unittest.TestCase):
    def test_hint(self):
        """fabrev B2：疊加片段右欄（buildOv）在素材開著 Log 還原時提示「疊加軌不套 Log 還原」；三語都有這個鍵"""
        js = open(os.path.join(ROOT, 'desktop', 'reel', 'inspector.js'), encoding='utf-8').read()
        a = js.index('function buildOv('); b = js.index("reel.ov.insp.pos", a)
        self.assertRegex(js[a:b], r"media_log\[x\.media\][^\n]*L0\.on !== false[^\n]*reel\.ov\.insp\.noLog")
        for f in ('zh-TW', 'en', 'ja'): self.assertIn('reel.ov.insp.noLog', json.load(open(os.path.join(ROOT, 'locales', f + '.json'), encoding='utf-8')), f)

class CardZoomOrder(unittest.TestCase):
    """cardcol（fabrev B1）：卡片（frame v2）／縮小（zoom<1）的背景＝先調色再模糊壓暗 0.4（＝監視器 kgrot：調色 pass 在背景 pass 之前）。
    灰底素材整支跑 reel_render --preview，量背景角落的 Y，對「監視器公式」＝dim(cf(Y)) 差 ≤2；舊順序 cf(dim(Y)) 要差得開（證明這條測得出來）。"""
    C = {'brightness': 0.05, 'contrast': 1.3}

    @classmethod
    def setUpClass(cls):
        try:
            import common; cls.FF = common.load_tools()['ffmpeg']
        except Exception: cls.FF = shutil.which('ffmpeg')
        if not cls.FF: raise unittest.SkipTest('沒有 ffmpeg')
        cls.d = tempfile.mkdtemp(prefix='cardcol_')
        cls.src = os.path.join(cls.d, 'g.mp4')
        subprocess.run([cls.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x8a8a8a:s=1280x720:d=1.5:r=30', '-vf', 'format=yuv420p', '-c:v', 'libx264', '-qp', '0', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', cls.src], check=True)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def y_of(self, path, vf=''):
        r = subprocess.run([self.FF, '-v', 'error', '-i', path, '-frames:v', '1', '-vf', (vf + ',' if vf else '') + 'crop=16:16:8:8,format=gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
        return sum(r) / float(len(r))

    def render(self, name, seg_extra):
        d = os.path.join(self.d, name); os.makedirs(os.path.join(d, 'reel'), exist_ok=True)
        json.dump({'name': name, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(d, 'project.json'), 'w'))
        seg = dict({'id': 's1', 'media': 'm1', 'in_s': 0.0, 'out_s': 1.0, 'speed': 1.0, 'mute': True, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1.0}, 'caption': '', 'color': self.C}, **seg_extra)
        json.dump({'version': 1, 'fps': 30, 'story': [seg], 'media': [{'id': 'm1', 'rel': 'g.mp4', 'abs': self.src, 'kind': 'video'}]}, open(os.path.join(d, 'reel', 'story.json'), 'w'))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', d, '--preview'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
        return self.y_of(os.path.join(d, 'preview', 'reel_preview.mp4'))

    def expect(self):
        cf = RT.color_filter(self.C); y0 = self.y_of(self.src); yc = self.y_of(self.src, cf)
        dim = lambda y: y * 0.4                                         # y_of 量的是 format=gray（全範圍）：limited 的 16+(Y-16)×0.4＝全範圍 ×0.4
        old = self.y_of(self.src, "lutyuv=y='16+(val-16)*0.4':u='128+(val-128)*0.4':v='128+(val-128)*0.4'," + cf)
        self.assertGreater(abs(dim(yc) - old), 4, '兩種順序要分得開（測試才有意義）y0=%.1f' % y0)
        return dim(yc)

    def test_zoom_small_bg(self):
        want = self.expect(); got = self.render('zs', {'crop': {'cx': .5, 'cy': .5, 'zoom': 0.6}})
        self.assertLessEqual(abs(got - want), 2, '縮小背景 Y 輸出 %.1f vs 監視器 %.1f' % (got, want))

    def test_card_bg(self):
        want = self.expect(); got = self.render('card', {'frame': {'on': True, 'v': 2, 'x': 0, 'y': 0, 'w': 1, 'h': 1, 'width': 0.7, 'cy': 0.5, 'radius': 36}})
        self.assertLessEqual(abs(got - want), 2, '卡片背景 Y 輸出 %.1f vs 監視器 %.1f' % (got, want))



class CamColors(unittest.TestCase):
    """intcol（訪談調色一期）資料：podcast.cam_colors[主檔] 存取（cam_override --set-color）、續錄檔跟主檔、全部預設＝刪整筆、
    清理規則 reel_text.color_clean＝TLSHARED.colorClean（對拍）、common.cam_color 讀法、沒設調色＝project.json 不多欄位。"""
    def _proj(self, extra=None):
        d = tempfile.mkdtemp(prefix='camcol_'); self.addCleanup(shutil.rmtree, d, True)
        P = {'name': 't', 'podcast': {'cameras': [{'file': 'A.MP4', 'offset': 0}, {'file': 'B.MP4', 'offset': 0}, {'file': 'A2.MP4', 'role': 'more', 'of': 'A.MP4'}]}}
        if extra: P['podcast'].update(extra)
        json.dump(P, open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1); return d

    def _set(self, d, a):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'cam_override.py'), '--project', d, '--set-color', json.dumps(a)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr); return json.loads(r.stdout.strip().splitlines()[-1])

    def _pj(self, d): return json.load(open(os.path.join(d, 'project.json'), encoding='utf-8'))

    def test_set_clear(self):
        import common
        d = self._proj(); b0 = open(os.path.join(d, 'project.json'), 'rb').read()
        r = self._set(d, {'file': 'A2.MP4', 'color': {'preset': 'none', 'temp': 0.3, 'contrast': 1.2}})   # 續錄檔 → 存在主檔
        self.assertTrue(r['ok']); cc = self._pj(d)['podcast']['cam_colors']
        self.assertEqual(list(cc), ['A.MP4']); self.assertEqual(cc['A.MP4'], {'preset': 'none', 'brightness': 0, 'contrast': 1.2, 'saturation': 1, 'temp': 0.3})
        self._set(d, {'file': 'A.MP4', 'log': {'lut': 'sub/slog3.cube', 'on': True}})   # 只改 log：調色留著；LUT 只留檔名
        pc = self._pj(d)['podcast']; self.assertEqual(pc['cam_colors']['A.MP4']['log'], {'lut': 'slog3.cube', 'on': True}); self.assertEqual(pc['cam_colors']['A.MP4']['temp'], 0.3)
        c, lg = common.cam_color(pc, 'A2.MP4'); self.assertEqual(lg, 'slog3.cube'); self.assertNotIn('log', c); self.assertEqual(c['temp'], 0.3)
        self.assertEqual(common.cam_color(pc, 'B.MP4'), (None, None))
        self._set(d, {'items': [{'file': 'A.MP4', 'log': {'lut': 'slog3.cube', 'on': False}}, {'file': 'B.MP4', 'color': {'preset': 'warm'}}]})   # 一次寫多台；log 關著＝回 None
        pc = self._pj(d)['podcast']; self.assertEqual(common.cam_color(pc, 'A.MP4')[1], None); self.assertEqual(pc['cam_colors']['B.MP4']['preset'], 'warm')
        self._set(d, {'items': [{'file': 'A.MP4', 'color': None, 'log': None}, {'file': 'B.MP4', 'color': {'preset': 'none', 'brightness': 0, 'contrast': 1, 'saturation': 1}}]})   # 全部預設＝刪掉
        self.assertNotIn('cam_colors', self._pj(d)['podcast'], '全部清掉＝沒有 cam_colors 欄位')
        self.assertEqual(json.loads(open(os.path.join(d, 'project.json'), 'rb').read()), json.loads(b0), '清回原樣＝內容同舊專案')
        self._set(d, {'file': 'A.MP4', 'color': {'preset': 'none', 'exposure': 0.5, 'on': False}})   # 關掉＝數值留著、on:false
        self.assertEqual(self._pj(d)['podcast']['cam_colors']['A.MP4'], {'preset': 'none', 'brightness': 0, 'contrast': 1, 'saturation': 1, 'exposure': 0.5, 'on': False})

    def test_clean_js_parity(self):
        """reel_text.color_clean＝tlshared.js colorClean（隨機 300 組）"""
        import random
        rnd = random.Random(11); P = ['none', 'warm', 'cool', 'vivid', 'bw', 'film', 'zz']; K = ['brightness', 'contrast', 'saturation'] + list(RT.OPT_KEYS); cases = []
        for _ in range(300):
            c = {'preset': rnd.choice(P)}
            for k in K:
                if rnd.random() < 0.4: c[k] = round(rnd.uniform(-2.5, 2.5), rnd.choice([1, 3, 5]))
            if rnd.random() < 0.2: c['look'] = {'lut': 'a.cube', 'mix': round(rnd.uniform(-0.2, 1.3), 4)}
            if rnd.random() < 0.15: c['on'] = False
            cases.append(c)
        js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read(); a = js.index('  let COLP = null;'); b = js.index('  /* ---------- intcol（2026-11-30）：調色 → kgrot')
        src = js[a:b] + '\nCOLP=%s;console.log(JSON.stringify(%s.map(colorClean)));' % (json.dumps(CP), json.dumps(cases))
        try: out = subprocess.run([NODE, '-e', src], capture_output=True, text=True, timeout=30)
        except FileNotFoundError: self.skipTest('沒有 node')
        self.assertEqual(out.returncode, 0, out.stderr); got = json.loads(out.stdout)
        for c, g in zip(cases, got):
            w = RT.color_clean(c)
            self.assertEqual(w is None, g is None, c)
            if w is None: continue
            self.assertEqual(set(w), set(g), c)
            for k in w:
                if isinstance(w[k], float) or isinstance(g[k], (int, float)) and not isinstance(g[k], bool): self.assertAlmostEqual(float(w[k]), float(g[k]), 3, (c, k))
                elif k == 'look': self.assertEqual(w[k]['lut'], g[k]['lut']); self.assertAlmostEqual(w[k]['mix'], g[k]['mix'], 3)
                else: self.assertEqual(w[k], g[k], (c, k))


class TalkMp4Color(unittest.TestCase):
    """intcol S6：訪談 MP4 接機位調色（export_mp4 cam_vf＝reel_text.color_filter，接在縮放／HDR LUT 之後）。小安夾具（APFS cp -c）前 2 段、180p：
    ①沒調色＝段名與舊版一字不差（第二次輸出整段沿用）②第 2 段那台調黑白 → 只有那段重編、輸出那段彩度≈0、第 1 段照舊有顏色
    ③非 MP4（ProRes）的濾鏡走 10-bit（color_filter pix）。顏色本身＝監視器：同一支 color_filter／kgrot 由 MonitorVsOutput 對拍。"""
    import kacha; FIX = kacha.FIX

    @classmethod
    def setUpClass(cls):
        if not os.path.isdir(cls.FIX) or sys.platform != 'darwin': raise unittest.SkipTest('沒有小安夾具（Mac）')
        try:
            import common; cls.FF = common.load_tools()['ffmpeg']
        except Exception: cls.FF = shutil.which('ffmpeg')
        cls.d = tempfile.mkdtemp(prefix='talkcol_'); cls.P = os.path.join(cls.d, 'p')
        subprocess.run(['cp', '-c', '-R', cls.FIX, cls.P], check=True)
        shutil.rmtree(os.path.join(cls.P, 'exports'), ignore_errors=True)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def _exp(self, out):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', self.P, '--limit', '2', '--height', '180', '--out', os.path.join(self.d, out)], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); return sorted(os.listdir(os.path.join(self.P, 'exports', '_mp4_segs')))

    def _sat(self, f, t):
        raw = subprocess.run([self.FF, '-v', 'error', '-ss', '%.3f' % t, '-i', os.path.join(self.d, f), '-frames:v', '1', '-vf', 'scale=64:36,format=rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        px = [raw[i:i + 3] for i in range(0, len(raw) - 2, 3)]; return sum(max(p) - min(p) for p in px) / max(1, len(px))

    def test_mp4(self):
        import common, json as J
        pj = os.path.join(self.P, 'project.json'); cl = J.load(open(os.path.join(self.P, 'speaker_switch', 'cutlist_final.json'), encoding='utf-8'))['clips'][:2]
        self.assertNotEqual(cl[0]['source'], cl[1]['source'])
        s0 = self._exp('a.mp4'); segs0 = [x for x in s0 if x.startswith('seg')]
        s1 = self._exp('a2.mp4'); self.assertEqual(s0, s1, '沒調色：第二次輸出段名一樣（沿用）')
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'cam_override.py'), '--project', self.P, '--set-color', J.dumps({'file': cl[1]['source'], 'color': {'preset': 'bw'}})], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        s2 = [x for x in self._exp('b.mp4') if x.startswith('seg')]
        self.assertIn(segs0[0], s2, '第 1 段（沒調色那台）段名不變＝沿用')
        new = [x for x in s2 if x not in segs0]; self.assertEqual(len(new), 1, s2); self.assertTrue(new[0].startswith('seg%04d_' % cl[1]['id']), new)
        fps = 24000 / 1001; t1 = cl[0]['frames'] / fps / 2; t2 = cl[0]['frames'] / fps + cl[1]['frames'] / fps / 2
        a1, a2, b1, b2 = self._sat('a.mp4', t1), self._sat('a.mp4', t2), self._sat('b.mp4', t1), self._sat('b.mp4', t2)
        self.assertGreater(a2, 4, '沒調色時第 2 段有顏色（%.1f）' % a2); self.assertLess(b2, 1.5, '第 2 段那台調黑白 → 輸出彩度≈0（%.1f）' % b2); self.assertAlmostEqual(a1, b1, delta=0.6)

    def test_zz_handoff_luts(self):
        """S7 交棒：每台有調色的機位一顆 .cube（＝MP4 輸出那顆）＋套用說明；清掉調色＝資料夾不見（目標只放 OTIO：不產 XML、不會自動開 Final Cut）"""
        import common, json as J, reel_text
        pj = os.path.join(self.P, 'project.json'); P = J.load(open(pj, encoding='utf-8')); P.setdefault('deliver', {}).setdefault('project', {})['targets'] = ['otio']; P['podcast'].pop('cam_colors', None); J.dump(P, open(pj, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        ld = reel_text.lut_dir(self.P); os.makedirs(ld, exist_ok=True); shutil.copyfile(os.path.join(ROOT, 'tests', 'fixtures', 'col1_log.cube'), os.path.join(ld, 'col1_log.cube'))
        pc = P['podcast']; srcs = [pc['wide']['camera']] + [g['source'] for g in common.cam_groups(pc)][:1]
        cs = lambda a: subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'cam_override.py'), '--project', self.P, '--set-color', J.dumps(a)], capture_output=True, text=True)
        cs({'items': [{'file': srcs[0], 'color': {'preset': 'none', 'temp': 0.4, 'vignette': -0.3}, 'log': None}, {'file': srcs[1], 'color': {'preset': 'warm'}, 'log': {'lut': 'col1_log.cube', 'on': True}}]})
        run = lambda: subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_handoff.py'), '--project', self.P], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        r = run(); d = os.path.join(self.P, 'exports', 'p_luts'); self.assertTrue(os.path.isdir(d), r.stdout[-800:] + r.stderr[-800:])
        cubes = sorted(x for x in os.listdir(d) if x.endswith('.cube')); self.assertEqual(len(cubes), 2, cubes); txt = open(os.path.join(d, '套用說明.txt'), encoding='utf-8').read()
        self.assertIn('全景', txt); self.assertIn('含 Log 還原', txt); self.assertIn('暈影', txt); self.assertIn('Premiere', txt); self.assertIn('Final Cut', txt)
        pc = J.load(open(pj, encoding='utf-8'))['podcast']; c, lg = common.cam_color(pc, srcs[1])
        want = reel_text.color_cube(reel_text.grade_only(reel_text.norm_color(c)), lg, self.P)
        got = [x for x in cubes if x != '全景.cube'][0]; self.assertEqual(open(want, 'rb').read(), open(os.path.join(d, got), 'rb').read(), 'cube＝MP4 輸出那顆')
        self.assertIn('機位調色', r.stdout)
        cs({'items': [{'file': x, 'color': None, 'log': None} for x in srcs]}); run(); self.assertFalse(os.path.isdir(d), '清掉調色＝不產 LUT 資料夾')

    def test_pix(self):
        self.assertEqual(RT.color_filter({'preset': 'warm'}), RT.color_filter({'preset': 'warm'}, pix='yuv420p'), '預設參數＝舊字串')
        f = RT.color_filter({'preset': 'warm'}, proj=self.P, pix='yuv422p10le'); self.assertIn('lut3d=', f); self.assertTrue(f.endswith('format=yuv422p10le'), f)

if __name__ == '__main__':
    unittest.main()
