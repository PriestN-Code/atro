# -*- coding: utf-8 -*-
"""U4（2026-11-28，decisions D4）：HDR 成片＝轉 SDR、偏自然；監視器預設顯示同一條轉換（所見即所得）。
「自然」曲線＝libplacebo（mpv gpu-next）的 spline 色調映射、固定峰值（不做動態峰值偵測）、perceptual 色域映射、BT.1886 目標、不吃 Dolby Vision／HDR10+ 動態中繼資料。
輸出（core/hdr_lut.py → reel_render／export_mp4）用的 3D LUT core/luts/hdr_{hlg,pq}_natural.cube 就是從 mpv 用同一組選項烘出來的，所以監視器跟輸出是同一套算法。
監視器的選項在 desktop/main.js（MON_TM_OPTS＋monHdrSet 的 target-trc），這裡做靜態檢查確保兩邊沒有走鐘。

執行：python -I tests/test_hdr_natural.py
重烘 LUT（換 mpv／libplacebo 版本、改選項時；Mac，要 mpv、會開一個小視窗約 5 秒）：python -I tests/test_hdr_natural.py --bake
對拍（要 mpv＋ffmpeg、會開小視窗）：EDITDESK_HDR_MPV=1 python -I tests/test_hdr_natural.py
  合成 HLG／PQ 色卡 → ①mpv 用監視器選項截圖 ②hdr_lut 輸出再用 mpv 截圖（SDR＝原值）→ 每塊 ΔE00。"""
import array, json, math, os, re, socket, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import hdr_lut  # noqa: E402

N = 33
# 監視器（main.js MON_TM_OPTS）＝烘 LUT 用的同一組；target-trc 在 main.js 是「HDR 節目＋色調映射」才設 bt.1886
MPV_OPTS = ['--tone-mapping=spline', '--hdr-compute-peak=no', '--hdr-contrast-recovery=0', '--gamut-mapping-mode=perceptual',
            '--vf=format:dolbyvision=no:hdr10plus=no', '--target-trc=bt.1886']
TRC = {'hlg': 'arib-std-b67', 'pq': 'smpte2084'}


def tool(name):
    try:
        prof = json.load(open(os.path.join(ROOT, 'tools.json'), encoding='utf-8'))['profiles']['mac' if sys.platform == 'darwin' else 'windows']
        p = prof.get(name) or name
    except Exception: p = name
    return os.path.expanduser(p)


FF, MPV = tool('ffmpeg'), tool('mpv')


def have(exe):
    try: return subprocess.run([exe, '--version' if 'mpv' in os.path.basename(exe) else '-version'], capture_output=True, timeout=20).returncode == 0
    except Exception: return False


# ---------- 合成片 ----------
def write_rgb16(path, w, h, px, trc, extra_vf=''):
    """px：w*h 個 (r,g,b) 0~1 → gbrp16le FFV1（BT.2020、指定 transfer、full range RGB）"""
    G, B, R = array.array('H'), array.array('H'), array.array('H')
    for r, g, b in px:
        R.append(int(round(r * 65535))); G.append(int(round(g * 65535))); B.append(int(round(b * 65535)))
    if sys.byteorder != 'little':
        for a in (G, B, R): a.byteswap()
    raw = G.tobytes() + B.tobytes() + R.tobytes()
    subprocess.run([FF, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gbrp16le', '-s', '%dx%d' % (w, h), '-r', '1', '-i', '-',
                    '-vf', 'loop=loop=3:size=1:start=0,setparams=color_primaries=bt2020:color_trc=%s:colorspace=gbr:range=pc%s' % (trc, extra_vf),
                    '-c:v', 'ffv1', '-level', '3', '-color_primaries', 'bt2020', '-color_trc', trc, '-colorspace', 'rgb', '-color_range', 'pc', path], input=raw, check=True)


def read_rgb8(png):
    r = subprocess.run([FF, '-v', 'error', '-i', png, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True)
    w, h = png_size(png); return w, h, r.stdout


def png_size(p):
    with open(p, 'rb') as f: d = f.read(24)
    return int.from_bytes(d[16:20], 'big'), int.from_bytes(d[20:24], 'big')


def mpv_shot(clip, out, extra=()):
    """mpv（gpu-next）原尺寸截圖：screenshot video＋不標色彩空間＝跟畫面同一條色彩轉換（色調映射後的 SDR）。"""
    sock = os.path.join(tempfile.gettempdir(), 'u4hdr_%d.sock' % os.getpid())
    try: os.remove(sock)
    except OSError: pass
    p = subprocess.Popen([MPV, '--no-config', '--vo=gpu-next', '--pause', '--start=0', '--keep-open=yes', '--geometry=320x320+0+0', '--really-quiet',
                          '--input-ipc-server=' + sock, '--dither-depth=no', '--screenshot-tag-colorspace=no', '--screenshot-format=png'] + list(extra) + [clip])
    try:
        for _ in range(100):
            if os.path.exists(sock): break
            time.sleep(0.1)
        s = socket.socket(socket.AF_UNIX); s.connect(sock); f = s.makefile('r')
        def cmd(c, rid):
            s.sendall((json.dumps({'command': c, 'request_id': rid}) + '\n').encode())
            while True:
                j = json.loads(f.readline())
                if j.get('request_id') == rid: return j
        for i in range(60):                                          # 等第一格出來
            if cmd(['get_property', 'video-params'], 100 + i).get('error') == 'success': break
            time.sleep(0.1)
        time.sleep(0.5)
        r = cmd(['screenshot-to-file', out, 'video'], 1)
        if r.get('error') != 'success': raise RuntimeError('mpv screenshot：%s' % r)
        cmd(['quit'], 2)
    finally:
        try: p.wait(10)
        except Exception: p.kill()
    return out


# ---------- 烘 LUT ----------
def bake(kind, out, n=N):
    tc = int(math.ceil(math.sqrt(n))); W = H = tc * n
    g = [i / (n - 1) for i in range(n)]
    px = [(0.0, 0.0, 0.0)] * (W * H)
    for b in range(n):
        ty, tx = divmod(b, tc)
        for gi in range(n):
            row = (ty * n + gi) * W + tx * n
            for ri in range(n): px[row + ri] = (g[ri], g[gi], g[b])
    d = tempfile.mkdtemp(prefix='u4bake_')
    clip, png = os.path.join(d, 'grid.mkv'), os.path.join(d, 'grid.png')
    write_rgb16(clip, W, H, px, TRC[kind])
    extra = MPV_OPTS + (['--vf-append=format:max-luma=1000'] if kind == 'pq' else [])   # PQ 沒標中繼資料的時候 libplacebo 當 10000 nits；烘成 1000 nits 母帶（多數 HDR10 片）
    mpv_shot(clip, png, extra)
    w, h, raw = read_rgb8(png)
    assert (w, h) == (W, H), (w, h, W, H)
    lines = []
    for b in range(n):
        ty, tx = divmod(b, tc)
        for gi in range(n):
            o = ((ty * n + gi) * W + tx * n) * 3
            for ri in range(n):
                k = o + ri * 3; lines.append('%.4f %.4f %.4f' % (raw[k] / 255, raw[k + 1] / 255, raw[k + 2] / 255))
    ver = subprocess.run([MPV, '--version'], capture_output=True, text=True).stdout.splitlines()
    tmp = out + '.tmp'
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write('# U4 natural HDR->SDR (%s, BT.2020 -> BT.709 BT.1886). Baked from %s / %s\n# mpv options: %s\n' % (kind.upper(), ver[0].split(' Copyright')[0] if ver else 'mpv', next((x for x in ver if 'libplacebo' in x), ''), ' '.join(extra)))
        f.write('TITLE "%s natural v%d"\nLUT_3D_SIZE %d\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n' % (kind, hdr_lut.VER, n))
        f.write('\n'.join(lines) + '\n')
    os.replace(tmp, out)
    return out


# ---------- 色差 ----------
def lab(c):
    c = [x / 255 for x in c]; c = [x / 12.92 if x <= 0.04045 else ((x + .055) / 1.055) ** 2.4 for x in c]
    M = [[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]]
    X = [sum(M[i][j] * c[j] for j in range(3)) / w for i, w in enumerate((.95047, 1, 1.08883))]
    f = [x ** (1 / 3) if x > (6 / 29) ** 3 else x / (3 * (6 / 29) ** 2) + 4 / 29 for x in X]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


def de00(p, q):
    (L1, a1, b1), (L2, a2, b2) = lab(p), lab(q)
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2); Cm = (C1 + C2) / 2; G = .5 * (1 - math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = a1 * (1 + G), a2 * (1 + G); C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1, h2 = math.degrees(math.atan2(b1, a1p)) % 360, math.degrees(math.atan2(b2, a2p)) % 360
    dL, dC, dh = L2 - L1, C2p - C1p, h2 - h1
    if C1p * C2p == 0: dh = 0
    elif dh > 180: dh -= 360
    elif dh < -180: dh += 360
    dH = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2)); Lm, Cmp = (L1 + L2) / 2, (C1p + C2p) / 2
    hm = (h1 + h2) / 2 if C1p * C2p == 0 or abs(h1 - h2) <= 180 else ((h1 + h2 + 360) / 2 if h1 + h2 < 360 else (h1 + h2 - 360) / 2)
    T = 1 - .17 * math.cos(math.radians(hm - 30)) + .24 * math.cos(math.radians(2 * hm)) + .32 * math.cos(math.radians(3 * hm + 6)) - .2 * math.cos(math.radians(4 * hm - 63))
    SL = 1 + .015 * (Lm - 50) ** 2 / math.sqrt(20 + (Lm - 50) ** 2); SC, SH = 1 + .045 * Cmp, 1 + .015 * Cmp * T
    RT = -2 * math.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7)) * math.sin(math.radians(60 * math.exp(-((hm - 275) / 25) ** 2)))
    return math.sqrt((dL / SL) ** 2 + (dC / SC) ** 2 + (dH / SH) ** 2 + RT * (dC / SC) * (dH / SH))


# 色卡：灰階 0～100%（11 塊）＋R/G/B/C/M/Y 75%／100%＋膚色 3 塊（HDR 訊號值）
PATCHES = [('gray%03d' % (i * 10), (i / 10,) * 3) for i in range(11)] + \
          [('%s%d' % (n, int(l * 100)), tuple(l * k for k in c)) for l in (.75, 1.0) for n, c in (('R', (1, 0, 0)), ('G', (0, 1, 0)), ('B', (0, 0, 1)), ('C', (0, 1, 1)), ('M', (1, 0, 1)), ('Y', (1, 1, 0)))] + \
          [('skin_l', (.62, .52, .45)), ('skin_m', (.55, .43, .36)), ('skin_d', (.42, .32, .26))]
PS = 32


def chart(path, kind):
    cols = 8; rows = (len(PATCHES) + cols - 1) // cols; W, H = cols * PS, rows * PS
    px = [(0.0, 0.0, 0.0)] * (W * H)
    for k, (_, c) in enumerate(PATCHES):
        ty, tx = divmod(k, cols)
        for y in range(ty * PS, (ty + 1) * PS):
            for x in range(tx * PS, (tx + 1) * PS): px[y * W + x] = c
    write_rgb16(path, W, H, px, TRC[kind]); return W, H


def patch_vals(png):
    w, h, raw = read_rgb8(png); cols = 8; out = {}
    for k, (n, _) in enumerate(PATCHES):
        ty, tx = divmod(k, cols); y, x = ty * PS + PS // 2, tx * PS + PS // 2; o = (y * w + x) * 3
        out[n] = tuple(raw[o:o + 3])
    return out


class Shipped(unittest.TestCase):
    def test_cubes(self):
        for kind in ('hlg', 'pq'):
            p = hdr_lut.cube_path(kind)
            self.assertTrue(os.path.isfile(p), p)
            self.assertTrue(p.startswith(os.path.join(ROOT, 'core', 'luts')), p)
            txt = open(p, encoding='ascii').read().splitlines()
            self.assertIn('LUT_3D_SIZE %d' % N, txt)
            rows = [list(map(float, l.split())) for l in txt if re.match(r'^[0-9.]+ [0-9.]+ [0-9.]+$', l)]
            self.assertEqual(len(rows), N ** 3)
            self.assertTrue(all(0 <= v <= 1 for r in rows for v in r))
            gray = [rows[i * N * N + i * N + i] for i in range(N)]       # R=G=B 對角線：中性、單調、黑→黑、白→白
            self.assertTrue(all(max(r) - min(r) <= 2 / 255 for r in gray), gray)
            self.assertTrue(all(gray[i + 1][1] >= gray[i][1] for i in range(N - 1)))
            self.assertLessEqual(gray[0][1], 1 / 255); self.assertGreaterEqual(gray[-1][1], 250 / 255)

    def test_hlg_natural_midtones(self):
        """自然＝HLG 中間調接近「HLG 訊號直接當 SDR 看」（HLG 的向下相容設計）：50% 訊號落在 SDR 40～50%，不像舊版暗部壓爛（10%→6）"""
        p = hdr_lut.cube_path('hlg'); rows = [list(map(float, l.split())) for l in open(p, encoding='ascii') if re.match(r'^[0-9.]+ [0-9.]+ [0-9.]+$', l)]
        def gray(v):
            i = v * (N - 1); a = int(i); f = i - a; b = min(a + 1, N - 1)
            ga, gb = rows[a * N * N + a * N + a][1], rows[b * N * N + b * N + b][1]; return ga + (gb - ga) * f
        self.assertGreater(gray(.5), .40); self.assertLess(gray(.5), .52)
        self.assertGreater(gray(.1), .06)

    def test_filter_uses_shipped(self):
        f = hdr_lut.lut_filter('arib-std-b67', 'bt2020', 'bt2020', 'tv')
        self.assertIn('hdr_hlg_natural.cube', f); self.assertIn('lut3d=', f)
        self.assertIn('hdr_pq_natural.cube', hdr_lut.lut_filter('smpte2084', 'bt2020'))
        self.assertIsNone(hdr_lut.lut_filter('bt709', 'bt709'))

    def test_monitor_opts_match(self):
        """main.js 監視器選項＝烘 LUT 的選項（改一邊就要改另一邊，並重烘）"""
        js = open(os.path.join(ROOT, 'desktop', 'main.js'), encoding='utf-8').read()
        m = re.search(r'const MON_TM_OPTS = (\[.*?\]);', js); self.assertTrue(m, 'main.js 找不到 MON_TM_OPTS')
        opts = json.loads(m.group(1).replace("'", '"'))
        want = [o[2:].split('=', 1) for o in MPV_OPTS if not o.startswith(('--vf', '--target-trc'))]
        self.assertEqual(sorted(opts), sorted(want))
        for k in ("'@hdrmeta:format=dolbyvision=no:hdr10plus=no'", "'target-trc'", "'bt.1886'", 'monHdrVfSet(false)'): self.assertTrue(k in js, 'main.js 少了 ' + k)

    def test_outputs_use_lut(self):
        rr = open(os.path.join(ROOT, 'core', 'reel_render.py'), encoding='utf-8').read()
        em = open(os.path.join(ROOT, 'core', 'export_mp4.py'), encoding='utf-8').read()
        self.assertTrue('hdr_lut.lut_filter' in rr, 'reel_render 沒用 hdr_lut'); self.assertTrue('hdr_lut.lut_filter' in em, 'export_mp4 沒用 hdr_lut（訪談輸出 HDR 沒轉 SDR）')
        self.assertLess(rr.index('if hdr and hdr_lut'), rr.index('if hdr and has_zscale()'))     # 有 LUT 就用 LUT（Windows 也一樣），zscale 只剩沒有 LUT 時的退路


@unittest.skipUnless(os.environ.get('EDITDESK_HDR_MPV') == '1' and sys.platform == 'darwin', 'EDITDESK_HDR_MPV=1 才跑（Mac，要 mpv，會開小視窗）')
class MonitorVsOutput(unittest.TestCase):
    def test_chart(self):
        self.assertTrue(have(MPV) and have(FF))
        d = tempfile.mkdtemp(prefix='u4hdr_'); rep = {}
        for kind in ('hlg', 'pq'):
            src, out = os.path.join(d, kind + '.mkv'), os.path.join(d, kind + '_out.mp4')
            chart(src, kind)
            mon = patch_vals(mpv_shot(src, os.path.join(d, kind + '_mon.png'), MPV_OPTS + (['--vf-append=format:max-luma=1000'] if kind == 'pq' else [])))
            lf = hdr_lut.lut_filter(TRC[kind], 'bt2020', 'bt2020', 'pc')
            subprocess.run([FF, '-v', 'error', '-y', '-i', src, '-frames:v', '1', '-vf', lf + ',setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv',
                            '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv444p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', out], check=True)
            outv = patch_vals(mpv_shot(out, os.path.join(d, kind + '_outshot.png')))
            de = {n: de00(mon[n], outv[n]) for n, _ in PATCHES}
            rep[kind] = {'mean': sum(de.values()) / len(de), 'max': max(de.values()), 'mon': mon, 'out': outv}
            print('%s 監視器 vs 輸出 ΔE00 平均 %.2f 最大 %.2f' % (kind, rep[kind]['mean'], rep[kind]['max']))
            for n, _ in PATCHES: print('  %-8s 監視器 %-13s 輸出 %-13s ΔE %.2f' % (n, '%d,%d,%d' % mon[n], '%d,%d,%d' % outv[n], de[n]))
            self.assertLess(rep[kind]['mean'], 1.0); self.assertLess(rep[kind]['max'], 2.3)


if __name__ == '__main__':
    if '--bake' in sys.argv:
        os.makedirs(os.path.join(ROOT, 'core', 'luts'), exist_ok=True)
        for k in ('hlg', 'pq'): print(bake(k, os.path.join(ROOT, 'core', 'luts', 'hdr_%s_natural.cube' % k)))
        sys.exit(0)
    unittest.main()
