# -*- coding: utf-8 -*-
"""磨皮 BETA（0.5.87，core/skin.py＋core/skin.tmpl.glsl）單元測試：設定換算（舊專案沒有 skin＝關）、預設組、shader 產生（PARAM、貼圖大小、
逐片段參數位置）、旋轉座標換算、臉方向（直拍）、One-Euro、聯集橢圓、numpy 版恆等（強度 0）與「只動臉、臉外逐位元不變」、輸出疊回的位置（旋轉）。
執行：App 的 venv python（要 numpy／scipy）：python -I tests/test_skin.py"""
import math, os, struct, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import skin  # noqa: E402

try:
    import numpy as np
except Exception:   # pragma: no cover
    np = None


def fake_track(W=640, H=360, face=(320, 180, 60, 80, 0.0), excl=()):
    return {'ok': True, 'w': W, 'h': H, 'rot': 0, 'engine': 'test', 'key': 'k',
            'skin': {'cb': -0.04, 'cr': 0.06, 'rcb': 0.05, 'rcr': 0.05},
            'faces': [{'fw': 140.0, 'iod': 50.0, 'face': list(face), 'excl': [list(e) for e in excl], 'moving': False}]}


class Params(unittest.TestCase):
    def test_off_and_old(self):
        self.assertIsNone(skin.clip_params(None))                       # 舊專案沒有 skin 欄位＝關
        self.assertIsNone(skin.clip_params({'on': False, 'preset': 'strong'}))
        self.assertFalse(skin.skin_on({'id': 's1'}))

    def test_presets(self):
        m = skin.clip_params({'on': True})                               # 沒指定＝中
        self.assertAlmostEqual(m['amount'], 0.65); self.assertEqual(m['blemish'], 0.0)   # 修瑕疵預設關（會修掉痣）
        b = skin.clip_params({'on': True, 'preset': 'blem'})
        self.assertGreater(b['blemish'], 0); self.assertEqual(b['d_fine'], 0)
        l = skin.clip_params({'on': True, 'preset': 'light', 'blemish': True})
        self.assertAlmostEqual(l['blemish'], skin.BLEM_ON)              # 輕本身沒有瑕疵量 → 打開時用 BLEM_ON
        c = skin.clip_params({'on': True, 'preset': 'strong', 'amount': 30, 'sharp': 50, 'adv': {'fine': 10, 'thr': 100, 'lat': 50}})
        self.assertAlmostEqual(c['amount'], 0.30); self.assertAlmostEqual(c['enh_sharp'], 0.5); self.assertAlmostEqual(c['d_fine'], 0.10)
        self.assertAlmostEqual(c['d_thr'], 1.0); self.assertAlmostEqual(c['skin_lat'], 0.5); self.assertAlmostEqual(c['d_med'], skin.PRESETS['strong']['d_med'])


class Glsl(unittest.TestCase):
    def test_build(self):
        tr = fake_track()
        v1 = skin.row_values(skin.clip_params({'on': True, 'preset': 'medium'}), tr)
        v2 = skin.row_values(skin.clip_params({'on': True, 'preset': 'blem'}), tr)
        t = skin.build_glsl([(v1, tr), None, (v2, tr)])
        self.assertNotIn('//@', t)
        self.assertIn('//!SIZE 12 12', t)                                # 3 列 × 4 張臉
        self.assertEqual(t.count('//!HOOK MAIN'), 12)                    # 瑕疵 2＋低頻 2＋勻化 2＋G2 2＋G3 2＋合成 2 變體
        self.assertEqual(t.count('//!SAVE SKL_CROP'), 1); self.assertEqual(t.count('//!BIND SKL_CROP'), 12)   # fix871：可見範圍 pass＋12 個 MAIN pass 都綁
        self.assertGreaterEqual(t.count('pos = skPos(pos);'), 3 * 12)   # regionMask／roi／faceRegion（COMMON 內嵌在 12 個 pass；範本檔頭註解裡的「//@COMMON」字樣也會被展開一份，所以實際是 39，不要寫死）
        self.assertIn('//!HOOK LUMA\n//!HOOK RGB\n//!HOOK XYZ\n', t)
        self.assertRegex(t, r'//!PARAM sk_row\n(//!.*\n)*-1\n')
        self.assertRegex(t, r'//!PARAM blemish\n(//!.*\n)*1\.0\n')      # 有片段開瑕疵 → 建瑕疵 pass
        for k in ('amount', 'sigma', 'd_fine', 'skin_cb'): self.assertNotRegex(t, r'//!PARAM %s\n' % k)   # 逐片段參數在貼圖
        hx = t.split('//!FILTER NEAREST\n')[1].split('\n')[0]
        self.assertEqual(len(hx), 12 * 12 * 4 * 4 * 2)
        f = struct.unpack('<%df' % (len(hx) // 8), bytes.fromhex(hx))
        at = lambda col, row, c: f[(row * 12 + col) * 4 + c]
        for k, (col, ro, c) in skin.ROWP.items():
            self.assertAlmostEqual(at(col, 0 * 4 + ro, c), float(v1.get(k, 0)), places=4, msg=k)
            self.assertAlmostEqual(at(col, 2 * 4 + ro, c), float(v2.get(k, 0)), places=4, msg=k)
        self.assertEqual(at(11, 4, 3), 0.0)                              # 中間沒開的列：on＝0
        self.assertAlmostEqual(at(0, 0, 0), 320.0); self.assertAlmostEqual(at(1, 0, 1), 640.0)   # 臉中心、參考寬

    def test_no_face(self):
        self.assertIsNone(skin.row_values(skin.clip_params({'on': True}), {'faces': []}))


class Geometry(unittest.TestCase):
    def test_to_tex(self):
        W, H = 1920, 1080                                               # 貼圖（未旋轉）
        for rot in (0, 90, 180, 270):
            xt, yt = 500.0, 300.0
            # 貼圖 → 顯示（順時針 rot）
            if rot == 90: xd, yd, dw, dh = H - yt, xt, H, W
            elif rot == 270: xd, yd, dw, dh = yt, W - xt, H, W
            elif rot == 180: xd, yd, dw, dh = W - xt, H - yt, W, H
            else: xd, yd, dw, dh = xt, yt, W, H
            e = skin.to_tex([xd, yd, 40, 60, 0.2], rot, dw, dh)
            self.assertAlmostEqual(e[0], xt); self.assertAlmostEqual(e[1], yt)

    def test_face_up(self):
        # YuNet 5 點：直立臉、躺著的臉（順轉 90）→ 臉橢圓中心都在眼睛下方（往嘴的方向），角度差 90°
        def lm(pts, W, H): return {'box': [0.3, 0.3, 0.7, 0.7], 'score': 0.9, 'lm': [v / (W if i % 2 == 0 else H) for p in pts for i, v in enumerate(p)]}
        up = [[90, 100], [150, 100], [120, 130], [100, 160], [140, 160]]   # 右眼、左眼、鼻、嘴角×2
        g0 = skin.geom_yunet(lm(up, 400, 400), 400, 400)
        side = [[400 - y, x] for x, y in up]                            # 順轉 90：xd = H − y、yd = x
        g1 = skin.geom_yunet(lm(side, 400, 400), 400, 400)
        self.assertGreater(g0['face'][1], g0['eye'][1])                 # 直立：中心在眼睛下方
        self.assertLess(g1['face'][0], g1['eye'][0])                    # 躺著（臉朝左下）：中心往嘴那邊（x 變小）
        d = (g1['face'][4] - g0['face'][4]) % (2 * math.pi)
        self.assertAlmostEqual(d, math.pi / 2, places=3)

    def test_one_euro_union(self):
        ts = [i * 0.125 for i in range(40)]
        self.assertTrue(all(abs(v - 5) < 1e-9 for v in skin.one_euro(ts, [5.0] * 40)))
        st = skin.one_euro(ts, [0.0] * 10 + [10.0] * 30)
        self.assertLess(st[10], 10.0); self.assertGreater(st[-1], 9.9)
        es = [[100 + 30 * k, 200, 40, 60, 0.0] for k in range(5)]
        u = skin.union_ell(es, 0.0)
        for cx, cy, rx, ry, a in es:
            for k in range(16):
                th = k * math.pi / 8; x, y = cx + rx * math.cos(th), cy + ry * math.sin(th)
                self.assertLessEqual(math.hypot((x - u[0]) / u[2], (y - u[1]) / u[3]), 1.0001)


@unittest.skipIf(np is None, 'numpy 沒有')
class Numpy(unittest.TestCase):
    def img(self):
        rng = np.random.default_rng(1)
        H, W = 360, 640
        base = np.zeros((H, W, 3), np.float32); base[...] = (0.82, 0.62, 0.52)   # 膚色
        base[:, :200] = (0.2, 0.5, 0.3)                                         # 左邊綠色背景
        return np.clip(base + rng.normal(0, 0.03, base.shape).astype(np.float32), 0, 1)

    def test_identity_at_zero(self):
        tr = fake_track(); I = self.img()
        P = skin.clip_params({'on': True, 'preset': 'medium', 'amount': 0, 'sharp': 0})
        v = skin.row_values(P, tr); x, y, w, h = skin.roi_rect(tr, v, 640, 360)
        o, _m = skin.process_roi(np.ascontiguousarray(I[y:y + h, x:x + w]), x, y, v, tr, full=True)
        self.assertLess(float(np.abs(o - I[y:y + h, x:x + w]).max()), 1e-5)

    def test_smooth_only_face(self):
        tr = fake_track(); I = self.img()
        v = skin.row_values(skin.clip_params({'on': True, 'preset': 'strong'}), tr); x, y, w, h = skin.roi_rect(tr, v, 640, 360)
        R = np.ascontiguousarray(I[y:y + h, x:x + w])
        o, _m = skin.process_roi(R, x, y, v, tr, full=True)
        yy, xx = np.mgrid[0:h, 0:w]; d = np.hypot((xx + x + 0.5 - 320) / 60, (yy + y + 0.5 - 180) / 80)
        inner, outer = d < 0.6, d > 1.05   # 遮罩在 1/2 解析度算、雙線性放大：邊界外溢 1 格（GLSL 同）
        tv = lambda a: float(np.abs(np.diff(a, axis=1))[inner[:, 1:]].mean())   # 臉內水平相鄰差（雜訊量）
        self.assertLess(tv(o), 0.6 * tv(R))                              # 臉內雜訊明顯變少
        self.assertEqual(float(np.abs(o - R)[outer].max()), 0.0)        # 臉橢圓外不變

    def test_overlay_rot(self):
        inf = {'w': 1920, 'h': 1080, 'rot': 90, 'pix_fmt': 'yuv420p', 'color_space': 'bt709', 'color_range': 'tv'}
        j = skin.SegJob.__new__(skin.SegJob)
        j.inf, j.x, j.y, j.w, j.h, j.fmt, j.mat = inf, 500, 300, 200, 260, 'yuv420', ('bt709', 'tv')
        f = j.filt('0:v:0', 1, 'v')
        self.assertIn('transpose=clock', f); self.assertIn('overlay=x=%d:y=%d:format=yuv420' % (1080 - (300 + 260), 500), f)
        j.inf = dict(inf, rot=270); f = j.filt('0:v:0', 1, 'v')
        self.assertIn('transpose=cclock', f); self.assertIn('overlay=x=%d:y=%d' % (300, 1920 - (500 + 200)), f)
        j.inf = dict(inf, rot=90, pix_fmt='yuv422p10le'); j.fmt = 'yuv422p10'
        self.assertIn('format=yuv444p10', j.filt('0:v:0', 1, 'v'))      # 4:2:2 轉向後用 4:4:4 疊


class Guard(unittest.TestCase):
    """fix871：任何 HOOKED 大小，只要 pass 會執行（WHEN ≠ 0），輸出寬高四捨五入後都 ≥ 1。
    libplacebo hook_hook：out_w = roundf(WIDTH)；get_fbo 斷言 w && h（0 ＝整個 App 閃退）。規則照 libplacebo custom_mpv.c eval_shexpr。"""
    @staticmethod
    def rpn(expr, env):
        st = []
        for tk in expr.split():
            if tk == '!': st.append(float(not st.pop())); continue
            if tk in ('+', '-', '*', '/', '%', '>', '<', '='):
                b, a = st.pop(), st.pop()
                if tk == '+': r = a + b
                elif tk == '-': r = a - b
                elif tk == '*': r = a * b
                elif tk == '/': r = a / b
                elif tk == '%': r = math.fmod(a, b)
                elif tk == '>': r = float(a > b)
                elif tk == '<': r = float(a < b)
                else: r = float(abs(a - b) <= 1e-6 * max(a, b))
                st.append(r); continue
            try: st.append(float(tk))
            except ValueError: st.append(float(env[tk]))
        assert len(st) == 1, expr
        return st[0]

    def passes(self):
        import re
        tr = fake_track()
        v = skin.row_values(skin.clip_params({'on': True, 'preset': 'blem'}), tr)
        t = skin.build_glsl([(v, tr)])
        out = []
        for m in re.finditer(r'(?://!HOOK .*\n)+(?://!.*\n)*', t):
            h = m.group(0); g = lambda k: (re.search(r'//!%s (.*)\n' % k, h) or [None, None])[1]
            out.append({'main': '//!HOOK MAIN\n' in h, 'when': g('WHEN'), 'w': g('WIDTH'), 'h': g('HEIGHT')})
        return out

    def test_size_never_zero(self):
        P = self.passes()
        self.assertEqual(sum(1 for p in P if p['main']), 12)
        rnd = lambda x: int(math.floor(x + 0.5))                       # C 的 roundf（正數）
        sizes = list(range(1, 41)) + [270, 540, 1080, 2160, 3840]
        for p in P:
            if p['main']: self.assertIsNotNone(p['when'])             # MAIN 的每個 pass 都要有 WHEN（＝都帶防呆）
            if not p['w'] and not p['h']: continue
            for lowres in (1, 2, 3, 4):
                for blem in (0.0, 1.0):
                    for w in sizes:
                        for hh in (1, 3, 15, 16, 2160):
                            for W, H in ((w, hh), (hh, w)):
                                env = {'HOOKED.w': W, 'HOOKED.h': H, 'sk_row': 0, 'blemish': blem, 'lowres': lowres}
                                if p['when'] and not self.rpn(p['when'], env): continue
                                msg = '%s / %s @ %dx%d lowres %d' % (p['w'], p['h'], W, H, lowres)
                                if p['w']: self.assertGreaterEqual(rnd(self.rpn(p['w'], env)), 1, msg)
                                if p['h']: self.assertGreaterEqual(rnd(self.rpn(p['h'], env)), 1, msg)

    def test_row_off_skips_all(self):
        for p in self.passes():
            if p['main']: self.assertEqual(self.rpn(p['when'], {'HOOKED.w': 2160, 'HOOKED.h': 3840, 'sk_row': -1, 'blemish': 1.0, 'lowres': 2}), 0.0)


class OutTags(unittest.TestCase):
    """fix871：HLG／BT.2020 屬性的影格過 reel_render 的 CSET 之後，編出來的位元流（不是容器）要是 709。"""
    def test_bitstream_709(self):
        import ast, shutil, subprocess, tempfile
        FF, FP = shutil.which('ffmpeg'), shutil.which('ffprobe')
        if not FF or not FP: self.skipTest('沒有 ffmpeg')
        src = open(os.path.join(ROOT, 'core', 'reel_render.py'), encoding='utf-8').read()
        cset = None
        for n in ast.parse(src).body:
            if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'CSET': cset = ast.literal_eval(n.value)
        self.assertTrue(cset and cset.startswith('setparams='))
        self.assertGreaterEqual(src.count('CSET'), 4)                    # 定義＋每段兩處＋溶接重新編碼
        with tempfile.TemporaryDirectory() as d:
            mov, raw = os.path.join(d, 'a.mov'), os.path.join(d, 'a.h264')
            vf = 'format=yuv420p,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc,' + cset
            r = subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=30:d=0.2', '-vf', vf, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                                '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv', '-f', 'mov', mov], capture_output=True, text=True)
            if r.returncode != 0: self.skipTest('ffmpeg 沒有 libx264：' + r.stderr[-120:])
            subprocess.run([FF, '-v', 'error', '-y', '-i', mov, '-c:v', 'copy', '-an', '-f', 'h264', raw], check=True)   # 抽出裸位元流：ffprobe 讀到的就是 VUI，不是容器的 colr
            p = subprocess.run([FP, '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=color_space,color_transfer,color_primaries', '-of', 'csv=p=0', raw], capture_output=True, text=True)
            self.assertEqual(p.stdout.strip().rstrip(','), 'bt709,bt709,bt709')


if __name__ == '__main__':
    unittest.main(verbosity=1)
