# -*- coding: utf-8 -*-
"""color2（2026-11-30）暈影：監視器＋成片＋交棒三處同一個式子（core/color_params.json vig）。
  1. 參數表／寫回規則：vignette 在色彩組、非 0 才寫、舊專案濾鏡字串不變（暈影不進 cube／eq）
  2. reel_text.vig_alpha＝測試裡獨立寫的參考式子（逐像素）
  3. monitor.js kvStr（node 抽函式）＝同一組係數
  4. 成片：reel_render 有暈影 vs 沒暈影的同一個專案 → 每個像素＝參考式子（疊黑／疊白）
  5. 交棒：Premiere V1 正上方一軌、FCPXML lane 1，用的 PNG 跟成片同一張；沒暈影的專案沒有這一軌、疊加／字幕軌位置不變
  6. （EDITDESK_COLOR_MPV=1，Mac）mpv 掛 kgrot.glsl 截圖 vs 成片同一條 ffmpeg 濾鏡 → 平均差 <1.5 階
執行：~/venvs/editdesk/bin/python -I tests/test_color_vignette.py"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import reel_text as RT  # noqa: E402
import test_reel_v2_render as R  # noqa: E402

CP = json.load(open(os.path.join(ROOT, 'core', 'color_params.json'), encoding='utf-8'))
V = CP['vig']


def ref_alpha(a, W, H):
    """參考式子（照 color_params.json vig 的說明逐字寫，不呼叫 reel_text）。"""
    import numpy as np
    out = np.zeros((H, W))
    for y in range(H):
        for x in range(W):
            u = (x + 0.5) / W * 2 - 1; v = (y + 0.5) / H * 2 - 1; r = ((u * u + v * v) / 2) ** 0.5
            t = min(1.0, max(0.0, (r - V['in']) / (V['out'] - V['in']))); m = t * t * (3 - 2 * t)
            out[y, x] = int(255 * (V['dark'] * -a if a < 0 else V['light'] * a) * m + 0.5)
    return out


class Table(unittest.TestCase):
    def test_param_and_group(self):
        self.assertEqual(CP['params']['vignette']['range'], [-1, 1]); self.assertEqual(CP['params']['vignette']['def'], 0)
        self.assertEqual(CP['groups']['tone'][-1], 'vignette', '放在色彩組最後（計畫 §3.2）')
        self.assertNotIn('vignette', RT.NEW_KEYS, '暈影不是顏色轉換，不進 cube'); self.assertIn('vignette', RT.OPT_KEYS)
        self.assertNotIn('vig', json.dumps(CP['coef']), '係數不放 coef（coef 進 cube 簽章）')

    def test_filter_unchanged_by_vignette(self):
        for c in ({'preset': 'warm'}, {'preset': 'none', 'brightness': 0.1}, {'preset': 'none', 'temp': 0.4}):
            self.assertEqual(RT.color_filter(dict(c, vignette=-0.5)), RT.color_filter(c), c)
        self.assertEqual(RT.color_filter({'preset': 'none', 'vignette': 0.5}), '', '只有暈影＝沒有調色濾鏡')
        self.assertIsNotNone(RT.norm_color({'vignette': 0.5})); self.assertIsNone(RT.norm_color({'vignette': 0.00001}))
        self.assertEqual(RT.vig_amount({'vignette': 0.5, 'on': False}), 0.0, '調色關掉＝暈影也關')

    def test_reel_edit_keeps(self):
        import reel_edit
        x = {'id': 's1', 'media': 'm1', 'in_s': 0, 'out_s': 1, 'color': {'preset': 'none', 'vignette': -1.7}}; w = []
        reel_edit._clean_r7(x, 's1', 10.0, w); self.assertEqual(x['color']['vignette'], -1.0); self.assertTrue(w)
        x = {'id': 's1', 'media': 'm1', 'in_s': 0, 'out_s': 1, 'color': {'preset': 'warm', 'brightness': 0, 'contrast': 1, 'saturation': 1}}; w = []
        reel_edit._clean_r7(x, 's1', 10.0, w); self.assertNotIn('vignette', x['color'], '舊專案存檔不多欄位')

    def test_alpha_formula(self):
        import numpy as np
        for a, (W, H) in ((-0.8, (27, 48)), (0.6, (36, 64)), (-1, (9, 16)), (0.2, (16, 9))):
            got = RT.vig_alpha(a, W, H); exp = ref_alpha(a, W, H)
            self.assertEqual(got.shape, (H, W)); self.assertTrue(np.array_equal(got, exp), (a, W, H, np.abs(got.astype(int) - exp).max()))
            self.assertEqual(int(got[H // 2, W // 2]), 0, '中心不變')

    def test_png(self):
        import numpy as np
        from PIL import Image
        d = tempfile.mkdtemp(prefix='vig_')
        try:
            p = RT.vignette_png({'vignette': -0.5}, 54, 96, d); im = np.asarray(Image.open(p))
            self.assertEqual(im.shape, (96, 54, 4)); self.assertTrue((im[:, :, :3] == 0).all(), '負＝黑'); self.assertTrue(np.array_equal(im[:, :, 3], RT.vig_alpha(-0.5, 54, 96)))
            q = RT.vignette_png({'vignette': 0.5}, 54, 96, d); self.assertTrue((np.asarray(Image.open(q))[:, :, :3] == 255).all(), '正＝白')
            self.assertEqual(RT.vignette_png({'vignette': -0.5}, 54, 96, d), p, '同參數同一張（快取）')
            self.assertIsNone(RT.vignette_png({'preset': 'warm'}, 54, 96, d))
        finally: shutil.rmtree(d, ignore_errors=True)

    def test_js_kvstr(self):
        """監視器 kvStr（intcol 起在 tlshared.js TLSHARED.KC）＝同一組係數（kv_k＝帶正負號的不透明度上限）"""
        js = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
        a = js.index('    function kvStr(c) {'); b = js.index('\n    }\n', a) + 6
        cases = [{'vignette': -0.8}, {'vignette': 0.6}, {'vignette': 0}, None]
        src = 'const COLP=(%s);%s;console.log(JSON.stringify(%s.map(kvStr)));' % (json.dumps(CP), js[a:b], json.dumps(cases))
        try: out = subprocess.run(['node', '-e', src], capture_output=True, text=True, timeout=30)
        except FileNotFoundError: self.skipTest('沒有 node')
        got = json.loads(out.stdout)
        self.assertEqual(got[2:], ['', ''])
        for c, g in zip(cases[:2], got[:2]):
            kv = dict(x.split('=') for x in g.strip(',').split(','))
            a_ = c['vignette']; self.assertAlmostEqual(float(kv['kv_k']), -V['dark'] * -a_ if a_ < 0 else V['light'] * a_, 6)
            self.assertEqual((float(kv['kv_in']), float(kv['kv_out'])), (V['in'], V['out']))

    def test_glsl_has_formula(self):
        """kgrot.glsl 的暈影在旋轉 pass、量化成 8 位元（＝PNG alpha）、分割比對左半不畫"""
        g = open(os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), encoding='utf-8').read()
        k = g[g.index('vec4 kvAt('):g.index('vec4 hook()', g.index('vec4 kvAt('))]
        self.assertIn('floor(255.0 * abs(kv_k) * t * t * (3.0 - 2.0 * t) + 0.5) / 255.0', k)
        self.assertIn('sqrt(dot(uv, uv) * 0.5)', k); self.assertIn('kv_sc', k)
        self.assertLess(g.index('//!DESC kacha color'), g.index('vec4 kvAt('), '暈影在調色 pass 之後（旋轉 pass）')


def _vig_project(tmp, media, vig):
    d = os.path.join(tmp, 'p_%s' % ('none' if vig is None else '%+g_%+g' % vig))
    c1 = {'color': {'preset': 'none', 'vignette': vig[0]}} if vig else {}
    c2 = {'color': {'preset': 'none', 'vignette': vig[1]}} if vig else {}
    st = [R.clip(1, 'ma', 0.0, 1.0, **c1), R.clip(2, 'mb', 0.0, 1.0, **c2)]
    R.make_project(d, media, st, None); return d


@unittest.skipUnless(R.HAS, '需要 ffmpeg、numpy、Pillow')
class RenderAndHandoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='vigr_'); cls.media = R.make_media(cls.tmp)
        cls.d0 = _vig_project(cls.tmp, cls.media, None); cls.d1 = _vig_project(cls.tmp, cls.media, (-0.8, 0.6))
        env = {'EDITDESK_REEL_ENC': 'cpu'}
        cls.j0, _ = R.render(cls.d0, env=env); cls.j1, cls.log1 = R.render(cls.d1, env=env)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def out(self, j): return j.get('file') or j.get('out') or [f for f in j.get('files', []) if f.endswith('.mp4')][0]

    def test_render_matches_formula(self):
        import numpy as np
        f0 = R.frames(self.out(self.j0), [12, 45]); f1 = R.frames(self.out(self.j1), [12, 45])
        self.assertIn('暈影：2 段', self.log1)
        for k, a in ((0, -0.8), (1, 0.6)):
            al = RT.vig_alpha(a, 1080, 1920)[:, :, None] / 255.0; b = f0[k].astype(float)
            exp = b * (1 - al) if a < 0 else b + (255 - b) * al
            d = np.abs(f1[k].astype(float) - exp)
            self.assertLess(d.mean(), 1.5, (a, d.mean())); self.assertLess(np.percentile(d, 99.9), 6, (a, np.percentile(d, 99.9)))
            self.assertLess(np.abs(f1[k][960, 540].astype(float) - f0[k][960, 540]).max(), 2, '中心不變')
            self.assertGreater(np.abs(f1[k][10, 10].astype(float) - f0[k][10, 10]).max(), 20, '角落有變')

    def xml(self, d):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1]); self.assertTrue(j.get('ok'), r.stdout[-800:])
        return [f for f in j['files'] if f.endswith('_premiere.xml')][0], [f for f in j['files'] if f.endswith('.fcpxml')][0], j

    def test_handoff_track(self):
        pr, fc, j = self.xml(self.d1)
        vt = ET.parse(pr).getroot().findall('./sequence/media/video/track')
        self.assertEqual(len(vt), 2, 'V1＋暈影一軌')
        ci = vt[1].findall('clipitem'); self.assertEqual([c.get('id') for c in ci], ['vig-1', 'vig-2'])
        v1 = vt[0].findall('clipitem')
        for a, b in zip(ci, v1): self.assertEqual((a.find('start').text, a.find('end').text), (b.find('start').text, b.find('end').text), '跟 V1 片段同起訖')
        capd = os.path.join(self.d1, 'exports', 'p_-0.8_+0.6_reel_captions')
        for c, a in zip(ci, (-0.8, 0.6)):
            png = RT.vignette_png({'vignette': a}, 1080, 1920, capd)
            self.assertTrue(c.find('.//pathurl').text.endswith(os.path.basename(png)), '交棒用的 PNG＝成片同一個式子、同一張')
        root = ET.parse(fc).getroot(); vids = [v for v in root.iter('video') if v.get('lane') == '1']
        self.assertEqual(len(vids), 2); self.assertTrue(all(v.get('name') for v in vids))
        self.assertFalse(any('調色帶不過去' in w for w in j.get('warnings', [])), j.get('warnings'))

    def test_handoff_old_project_unchanged(self):
        pr, fc, j = self.xml(self.d0)
        s = open(pr, encoding='utf-8').read() + open(fc, encoding='utf-8').read(); self.assertNotIn('id="vig-', s); self.assertIsNone(re.search(r'vig_[0-9a-f]{12}\.png', s))
        self.assertEqual(len(ET.parse(pr).getroot().findall('./sequence/media/video/track')), 1)


@unittest.skipUnless(os.environ.get('EDITDESK_COLOR_MPV') == '1' and sys.platform == 'darwin' and R.HAS, 'EDITDESK_COLOR_MPV=1 才跑（Mac，要 mpv，會開小視窗）')
class MonitorVsOutput(unittest.TestCase):
    def test_mpv_vs_ffmpeg(self):
        import numpy as np, test_hdr_natural as T
        from PIL import Image
        d = tempfile.mkdtemp(prefix='vigm_')
        try:
            src = os.path.join(d, 's.mp4'); W, H = 270, 480
            subprocess.run([T.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x8a7060:s=%dx%d:d=1' % (W, H), '-frames:v', '1', '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p',
                            '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', src], check=True)
            for a in (-1.0, -0.4, 0.7):
                c = {'preset': 'none', 'vignette': a}; png = RT.vignette_png(c, W, H, d); out = os.path.join(d, 'o.mp4')
                subprocess.run([T.FF, '-v', 'error', '-y', '-i', src, '-i', png, '-filter_complex', '[1:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[vgm];[0:v:0][vgm]overlay=x=0:y=0:format=yuv420:eof_action=repeat,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv',
                                '-frames:v', '1', '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', out], check=True)   # ＝reel_render 的暈影濾鏡
                k = (-V['dark'] * -a if a < 0 else V['light'] * a)
                mon = np.asarray(Image.open(T.mpv_shot(src, os.path.join(d, 'm.png'), ['--geometry=320x320+1500+40', '--glsl-shaders=' + os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), '--glsl-shader-opts=kv_k=%.6f,kv_in=%s,kv_out=%s' % (k, V['in'], V['out'])])).convert('RGB')).astype(float)
                ov = np.asarray(Image.open(T.mpv_shot(out, os.path.join(d, 'oo.png'), ['--geometry=320x320+1500+40'])).convert('RGB')).astype(float)
                df = np.abs(mon - ov); print('vignette %+g：平均 %.2f、99%% %.2f 階' % (a, df.mean(), np.percentile(df, 99)))
                self.assertLess(df.mean(), 1.5, a); self.assertLess(np.percentile(df, 99), 4, a)
        finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
