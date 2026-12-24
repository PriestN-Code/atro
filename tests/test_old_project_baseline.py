# -*- coding: utf-8 -*-
"""G2（fabrev 任務 4）：舊專案的交棒 XML 與輸出 MP4，現在的程式要跟 11/28 最後一版（2fd0000）一模一樣。
做法：git archive 2fd0000 的 core／locales／tools.json 到暫存資料夾 → 同一個專案資料夾先用舊版、再用現在的版本各跑一次
reel_xml --format both 與 reel_render（同一路徑＝字幕 PNG 檔名雜湊相同，不必正規化）→ 比：XML 逐位元組、成片解碼後的影像 md5、聲音 md5。
沒有 N 卡／VideoToolbox（libx264，或 EDITDESK_REEL_ENC=cpu）：libx264 多執行緒碼率模式輸出本來就不固定 → 影像改比格數＋最差格 PSNR＋整格平均偏差門檻（winfix69）。
夾具＝只用 11/28 以前就有的欄位：V1 兩段（舊 color warm、速度 1.5、溶接、gain／淡入淡出、開聲音）＋兩個 V2 疊加（一個旋轉＋淡入淡出）＋字幕。
這條紅了＝改到舊專案的輸出：是刻意的就在內部決定紀錄寫明並把 BASE 往後移，不是就修。
執行：python -I -X utf8 tests/test_old_project_baseline.py（要 git、ffmpeg、numpy、Pillow；不是 git 工作目錄或沒有那個提交就跳過）"""
import hashlib, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests')); sys.path.insert(0, os.path.join(ROOT, 'core'))
BASE = '2fd0000'
try:
    import test_reel_v2_render as R
    HAS = R.HAS and subprocess.run(['git', '-C', ROOT, 'cat-file', '-t', BASE], capture_output=True, text=True).stdout.strip() == 'commit'
except Exception:
    HAS = False


def old_xfade_ffmpeg(ff):
    """FFmpeg < 6.1（2023-06-02 e62824835d 之前）的 xfade 有聲音時會提早跳到後一段（gotchas s3win2）：舊版 2fd0000 在這種 ffmpeg 下溶接本來就壞，
    現在的版本（拆聲音／影像）是對的＝比不出「有沒有改到舊專案」。Windows PATH 上 AutoPod 附的 2023-04 版就是；版本認不出來＝當新版照跑。"""
    import re
    try: v = subprocess.run([ff, '-hide_banner', '-version'], capture_output=True, text=True, timeout=30).stdout.split('\n')[0]
    except Exception: return ''
    m = re.search(r'version n?(\d+)\.(\d+)', v); d = re.search(r'version (\d{4})-(\d{2})-(\d{2})-git', v)
    if (m and (int(m.group(1)), int(m.group(2))) < (6, 1)) or (d and d.group(1) + d.group(2) + d.group(3) < '20230602'): return v
    return ''


def cpu_encode(ff):
    """winfix69（2026-12-07 t6 裁示）：reel_render 這台機器會走哪條編碼——照 reel_render 的 vt_ok／nv_ok（EDITDESK_REEL_ENC=cpu 強制軟編；不然試編 0.2 秒）。
    libx264 碼率模式（-b:v＋VBV）多執行緒時同一指令每次輸出不同（舊版 2fd0000 自己跑兩次也不同）→ 這條路徑改容許誤差比對；NVENC／VideoToolbox 照舊逐位元。"""
    if os.environ.get('EDITDESK_REEL_ENC') == 'cpu': return True
    enc = 'h264_videotoolbox' if sys.platform == 'darwin' else 'h264_nvenc'
    try: return subprocess.run([ff, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=1280x720:r=30:d=0.2', '-c:v', enc, '-f', 'null', '-'], capture_output=True, timeout=30).returncode != 0
    except Exception: return True


PSNR_MIN, BIAS_MAX = 40.0, 0.2   # CPU 路徑門檻（winfix69 實測）：兩次 libx264 最差格 PSNR 57.8 dB、偏差 <0.05；
# 多一塊 80px 方塊 → PSNR 32 dB；整體亮度／顏色微調（雜訊蓋過 PSNR）靠偏差抓：Y／U／V 任一平面整格平均差 >0.2 階＝改到顏色（紅色調 3%＝0.36 階）


def similarity(ff, a, b):
    """兩支成片逐格解碼（yuv420p）比：回 (最差格 PSNR〔Y〕, 最大整格平均偏差〔Y/U/V 取絕對值最大〕, 格數)；格數不同回格數 -1。"""
    import re, numpy as np
    m = re.search(r', (\d{2,5})x(\d{2,5})', subprocess.run([ff, '-hide_banner', '-i', a], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr)
    w, h = int(m.group(1)), int(m.group(2)); ys, cs = w * h, (w // 2) * (h // 2); fs = ys + 2 * cs
    pa, pb = [subprocess.Popen([ff, '-v', 'error', '-i', x, '-map', '0:v:0', '-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-'], stdout=subprocess.PIPE) for x in (a, b)]
    worst, bias, n = float('inf'), 0.0, 0
    try:
        while True:
            fa, fb = pa.stdout.read(fs), pb.stdout.read(fs)
            if len(fa) < fs or len(fb) < fs:
                if len(fa) != len(fb): n = -1
                break
            A, B = np.frombuffer(fa, np.uint8).astype(np.float32), np.frombuffer(fb, np.uint8).astype(np.float32); n += 1
            mse = float(np.mean((A[:ys] - B[:ys]) ** 2)); worst = min(worst, float('inf') if mse == 0 else 10 * np.log10(255.0 ** 2 / mse))
            for lo, hi in ((0, ys), (ys, ys + cs), (ys + cs, fs)): bias = max(bias, abs(float(np.mean(A[lo:hi] - B[lo:hi]))))
    finally:
        for x in (pa, pb): x.stdout.close(); x.kill(); x.wait()
    return worst, bias, n


def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900, **kw)
    if r.returncode != 0: raise RuntimeError(' '.join(cmd[:6]) + '\n' + r.stdout[-800:] + r.stderr[-800:])
    return r.stdout


def _rb(p):
    with open(p, 'rb') as f: return f.read()


def dec_md5(ff, mp4, what):
    a = ['-map', '0:v:0', '-f', 'rawvideo', '-pix_fmt', 'yuv420p'] if what == 'v' else ['-map', '0:a:0', '-f', 's16le', '-ac', '2', '-ar', '48000']
    raw = subprocess.run([ff, '-v', 'error', '-i', mp4] + a + ['-'], capture_output=True, timeout=300).stdout
    return hashlib.md5(raw).hexdigest(), len(raw)


@unittest.skipUnless(HAS, '需要 git（有 %s）、ffmpeg、numpy、Pillow' % BASE)
class OldProjectBaseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old = old_xfade_ffmpeg(R.FF)
        if old: raise unittest.SkipTest('ffmpeg 太舊（%s）：6.1 前 xfade 的舊 bug 讓 %s 的溶接本來就壞，比不出來；Windows 請把開發版 tools.local.json（2025 版 ffmpeg）複製到 repo 根目錄' % (old[:60], BASE))
        cls.tmp = tempfile.mkdtemp(prefix='oldbase_'); cls.old = os.path.join(cls.tmp, 'old')
        tar = os.path.join(cls.tmp, 'old.tar')
        sh(['git', '-C', ROOT, 'archive', '-o', tar, BASE, 'core', 'locales', 'tools.json', 'brand.json'])
        os.makedirs(cls.old); sh(['tar', '-xf', tar, '-C', cls.old] if os.name != 'nt' else [os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tar.exe'), '-xf', tar, '-C', cls.old])   # Windows：Git 的 tar 會把 S: 當遠端主機（gotchas）
        if os.path.exists(os.path.join(ROOT, 'tools.local.json')): shutil.copy(os.path.join(ROOT, 'tools.local.json'), cls.old)   # winred：本機工具設定（不在 git）也給舊版，否則 Windows 舊版用 PATH 上另一版 ffmpeg＝輸出不同
        for sub in ('runtime',):                                                     # 字型等執行期資源（不在 git）：複製一份給舊版，兩邊畫字一樣
            src = os.path.join(ROOT, sub, 'fonts')
            if os.path.isdir(src): shutil.copytree(src, os.path.join(cls.old, sub, 'fonts'))
        ff = R.FF; a, b = os.path.join(cls.tmp, 'a.mp4'), os.path.join(cls.tmp, 'b.mp4')
        for f, col, hz in ((a, '0x2040a0', 440), (b, '0x208040', 660)):
            sh([ff, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=1920x1080:r=30:d=4', '-f', 'lavfi', '-i', 'sine=f=%d:d=4:sample_rate=48000' % hz,
                '-vf', 'drawbox=c=%s@0.5:t=fill' % col, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', f])
        os.makedirs(os.path.join(cls.tmp, 'm')); ov = R.make_media(os.path.join(cls.tmp, 'm'))[2]
        cls.media = (a, b, ov)
        cls.d = os.path.join(cls.tmp, 'proj')
        st = [R.clip(1, 'ma', 0.0, 3.0, mute=False, gain_db=-3, fade_in=0.3, fade_out=0.2, color={'preset': 'warm'}, caption='舊專案 第一段'),
              R.clip(2, 'mb', 0.5, 3.5, mute=False, speed=1.5, trans_in={'type': 'dissolve', 'dur': 0.4}, caption='第二段')]
        lay = {'items': [R.ovitem('s1', 0.5, 1.0), R.ovitem('s2', 0.3, 1.0, id='o2', tf=dict(R.TF, rot=12), fade={'in': 0.2, 'out': 0.2})]}
        R.make_project(cls.d, cls.media, st, lay, {'captions': {'enabled': True, 'source': 'manual', 'style': {'preset': 'clean', 'pos': 'under', 'size': 1}}})
        cls.res = {}; cls.cpu = cpu_encode(ff); cls.keep = {}
        for tag, root in (('old', cls.old), ('new', ROOT)):
            for sub in ('exports', 'preview', '暫存', '_render', '_render_preview'):
                shutil.rmtree(os.path.join(cls.d, sub), ignore_errors=True)
            py = [sys.executable, '-I', '-X', 'utf8']
            sh(py + [os.path.join(root, 'core', 'reel_xml.py'), '--project', cls.d, '--format', 'both'])
            sh(py + [os.path.join(root, 'core', 'reel_render.py'), '--project', cls.d])
            ex = os.path.join(cls.d, 'exports'); r = cls.res[tag] = {}
            for fn in sorted(os.listdir(ex)):
                p = os.path.join(ex, fn)
                if fn.endswith(('.xml', '.fcpxml')): r[fn] = _rb(p)
                elif fn.endswith('.mp4'):
                    r[fn] = (dec_md5(ff, p, 'v'), dec_md5(ff, p, 'a'))
                    if cls.cpu: k = os.path.join(cls.tmp, tag + '_' + fn); shutil.copy(p, k); cls.keep[(tag, fn)] = k   # CPU 路徑：留成片給相似度比對

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_same_files(self):
        self.assertEqual(sorted(self.res['old']), sorted(self.res['new']))
        self.assertTrue(any(k.endswith('.mp4') for k in self.res['new']) and any(k.endswith('.xml') for k in self.res['new']), self.res['new'].keys())

    def test_xml_bytes(self):
        for k, v in self.res['old'].items():
            if isinstance(v, bytes): self.assertEqual(v, self.res['new'].get(k), '%s 跟 %s 不同' % (k, BASE))

    def test_render_decoded(self):
        for k, v in self.res['old'].items():
            if not isinstance(v, bytes):
                n = self.res['new'].get(k); self.assertEqual(v[1], n[1], '%s 聲音跟 %s 不同' % (k, BASE))
                if not self.cpu: self.assertEqual(v[0], n[0], '%s 影像跟 %s 不同' % (k, BASE)); continue
                self.assertEqual(v[0][1], n[0][1], '%s 影像長度（格數）跟 %s 不同' % (k, BASE))      # libx264：不要求逐位元，格數一樣＋每格夠像
                ps, bi, nf = similarity(R.FF, self.keep[('old', k)], self.keep[('new', k)])
                print('  [CPU 編碼] %s：%d 格、最差格 PSNR %.2f dB、最大平均偏差 %.3f 階（門檻 ≥%.0f dB、≤%.1f 階）' % (k, nf, ps, bi, PSNR_MIN, BIAS_MAX))
                self.assertGreater(nf, 0, '比不出格數（%d）' % nf)
                self.assertGreaterEqual(ps, PSNR_MIN, '%s 影像跟 %s 差太多（最差格 PSNR %.2f dB）' % (k, BASE, ps)); self.assertLessEqual(bi, BIAS_MAX, '%s 顏色／亮度跟 %s 不同（平均偏差 %.3f 階）' % (k, BASE, bi))


if __name__ == '__main__':
    unittest.main(verbosity=2)
