"""77-g2（2026-12-23）：相機自動分檔（錄久了自動切成下一個檔、中間沒停）的接點，匯出不可以閃 1 格黑或別台畫面。
python -I -X utf8 tests/test_cam_split.py            （SPLIT_CORE=<別版的 core> 可拿舊版來比）
素材：一支連續的影片，每格畫面把「哪一台、第幾格」編成黑白格子，用 ffmpeg -c copy 切成兩個檔。
真的跑：套用剪輯 → FCPXML 單／多機位、Premiere XML、OTIO、整支 MP4，逐格讀出「這一格放的是哪個檔的第幾格」跟對時結果比。"""
import os, shutil, subprocess, sys, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
from urllib.parse import unquote
import xml.etree.ElementTree as ET
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('SPLIT_CORE') or os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
import common as C
import handoff_check as H
T = C.load_tools(); FF = T.get('ffmpeg', 'ffmpeg'); FP = T.get('ffprobe', 'ffprobe')
Q = F(24000, 1001); N, CUT = 240, 137                    # 每台 240 格（約 10 秒）；第 137 格切檔


def frame(cam, i):
    """64×36 灰階一格：16 個方塊＝2 位元機位＋14 位元格號（全黑＝沒有畫面）"""
    v = cam << 14 | i; rows = []
    for r in (0, 1): rows.append(b''.join((b'\xeb' if v >> (15 - r * 8 - c) & 1 else b'\x10') * 8 for c in range(8)) * 18)
    return b''.join(rows)


def ident(raw):
    v = 0
    for r in (0, 1):
        for c in range(8): v = v << 1 | (raw[(r * 18 + 9) * 64 + c * 8 + 4] > 125)
    return v >> 14, v & 0x3fff


def movie(path, cam, n=N, q=Q, freq=300):
    p = subprocess.Popen([FF, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '64x36', '-r', '%d/%d' % (q.numerator, q.denominator), '-i', 'pipe:0', '-f', 'lavfi', '-i', 'sine=f=%d:r=48000:d=%.6f' % (freq, n / q),
                          '-c:v', 'libx264', '-g', '1', '-bf', '0', '-qp', '10', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-video_track_timescale', str(q.numerator), path], stdin=subprocess.PIPE)
    for i in range(n): p.stdin.write(frame(cam, i))
    p.stdin.close(); assert p.wait() == 0


def split(src, a, b, at, q=Q):
    """相機自動分檔：同一段錄影無損切成兩個檔（聲音照封包切，所以兩個檔的聲音長度跟畫面差一點，跟真的相機一樣）"""
    pat = a + '.%d.mp4'
    subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-i', src, '-map', '0', '-c', 'copy', '-f', 'segment', '-segment_frames', str(at), '-reset_timestamps', '1', pat], check=True)
    os.replace(pat % 0, a); os.replace(pat % 1, b)


def vframes(f):
    return int(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.split()[0].strip(','))


def tsec(s): return F(s.rstrip('s')) if s else F(0)


# ---- 讀匯出檔：{時間軸格: (檔名, 素材第幾格)}（只看啟用的影像）----
def read_pr(f):
    root = ET.parse(f).getroot(); name = {x.get('id'): os.path.basename(unquote(x.findtext('pathurl'))) for x in root.iter('file') if x.findtext('pathurl')}; out = {}
    for c in root.findall('.//sequence/media/video/track/clipitem'):
        if c.findtext('enabled') == 'FALSE': continue
        for i in range(int(c.findtext('end')) - int(c.findtext('start'))): out[int(c.findtext('start')) + i] = (name[c.find('file').get('id')], F(int(c.findtext('in')) + i))
    return out


def _fcp_assets(root, seq):
    fm = {x.get('id'): x for x in root.iter('format')}
    return {a.get('id'): (os.path.basename(unquote(a.find('media-rep').get('src'))), tsec(a.get('start')), 1 / tsec(fm[a.get('format')].get('frameDuration')) if a.get('format') else seq) for a in root.iter('asset')}


def _fcp_put(out, A, c, t0, seq):
    f, st, q = A[c.get('ref')]
    for i in range(int(tsec(c.get('duration')) * seq)): out[t0 + i] = (f, (tsec(c.get('start')) - st + F(i) / seq) * q)


def read_fcp(f, seq=Q):
    root = ET.parse(f).getroot(); A = _fcp_assets(root, seq); out = {}
    for c in root.findall('.//gap/asset-clip'):
        if int(c.get('lane')) > 0 and c.get('enabled', '1') == '1': _fcp_put(out, A, c, int(tsec(c.get('offset')) * seq), seq)
    return out


def read_mc(f, seq=Q):
    root = ET.parse(f).getroot(); A = _fcp_assets(root, seq); ang = {}
    for g in root.iter('mc-angle'):
        ang[g.get('angleID')] = {}
        for c in g.findall('asset-clip'): _fcp_put(ang[g.get('angleID')], A, c, int(tsec(c.get('offset')) * seq), seq)
    out = {}
    for c in root.iter('mc-clip'):
        a = next((ang[s.get('angleID')] for s in c.findall('mc-source') if s.get('srcEnable') in ('video', 'all')), {})
        for i in range(int(tsec(c.get('duration')) * seq)):
            if int(tsec(c.get('start')) * seq) + i in a: out[int(tsec(c.get('offset')) * seq) + i] = a[int(tsec(c.get('start')) * seq) + i]
    return out


def read_otio(f):
    out = {}
    for t in C.load_json(f)['tracks']['children']:
        if t['kind'] != 'Video': continue
        pos = 0
        for c in t['children']:
            r = c['source_range']; n = int(r['duration']['value'])
            if c['OTIO_SCHEMA'] == 'Clip.2' and c['enabled']:
                q = C.fps_q(r['start_time']['rate']); d = C.fps_q(r['duration']['rate'])
                for i in range(n): out[pos + i] = (os.path.basename(unquote(c['media_references']['DEFAULT_MEDIA']['target_url'])), F(int(r['start_time']['value'])) + F(i) / d * q)
            pos += n
    return out


def read_mp4(f):
    raw = subprocess.run([FF, '-nostdin', '-v', 'error', '-i', f, '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '64x36', 'pipe:1'], capture_output=True, check=True).stdout
    return [ident(raw[k:k + 2304]) for k in range(0, len(raw), 2304)]


class CamSplit(unittest.TestCase):
    ctx = {}

    @classmethod
    def setUpClass(cls):
        cls.D = tempfile.mkdtemp(prefix='csplit_'); M = cls.M = os.path.join(cls.D, 'media'); os.makedirs(M); J = lambda f: os.path.join(M, f)
        movie(J('W.mp4'), 1); movie(J('B.mp4'), 2, freq=500); split(J('W.mp4'), J('W1.mp4'), J('W2.mp4'), CUT)
        q30 = F(30000, 1001); movie(J('V.mp4'), 1, 300, q30); split(J('V.mp4'), J('V1.mp4'), J('V2.mp4'), 171, q30)
        cls.NF = {f: vframes(J(f)) for f in ('W1.mp4', 'W2.mp4', 'V1.mp4', 'V2.mp4')}
        assert (cls.NF['W1.mp4'], cls.NF['W2.mp4'], cls.NF['V1.mp4'], cls.NF['V2.mp4']) == (CUT, N - CUT, 171, 129), cls.NF
        subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=220:r=48000:d=9', '-c:a', 'pcm_s16le', J('mix.wav')], check=True)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.D, True)

    def run_core(self, p, name, *a, **env):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, name), '--project', p] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG='py', EDITDESK_REEL_ENC='cpu', **env))
        self.assertEqual(r.returncode, 0, name + '\n' + r.stdout[-1500:] + r.stderr[-1500:]); return r.stdout

    def project(self, name, x, gap_s=0.0, other=True, shots=None, ppm=0.0, base=0.0, pair=('W1.mp4', 'W2.mp4'), n1=CUT, q=Q, total=200):
        """x＝接點離下一條格線幾格（0～1）；gap_s＝對時量到的縫（真的相機是 0，量測與聲音封包會差一點）；shots＝[(機位檔, 格數)]"""
        p = os.path.join(self.D, name); os.makedirs(os.path.join(p, 'speaker_switch'))
        k = 1 + ppm * 1e-6; S = base + float((F(100) + F(str(x))) / Q)               # 接點的錄音機秒：第 100 格之後 x 格
        o1 = float(F(n1) / q) - S * k; o2 = -(S + gap_s) * k
        s = C.load_json(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json')); s.pop('intro', None)
        s['media']['dir'] = self.M; s['output'].update(width=64, height=36, fps_num=24000, fps_den=1001)
        s['deliver'] = {'project': {'targets': ['fcp', 'premiere', 'otio'], 'sequence_name': 'x', 'markers': False}}
        s['podcast'] = {'speakers': [{'name': '甲', 'camera': 'B.mp4', 'camera_offset_s': round(-base + 0.3, 4)}] if other else [], 'wide': {'camera': pair[0], 'offset_s': round(o1, 4), 'drift_ppm': ppm}, 'start_s': base,
                        'cameras': [{'file': pair[1], 'offset_s': round(o2, 4), 'drift_ppm': ppm, 'role': 'more', 'of': pair[0]}]}
        s['podcast']['main_audio'] = {'file': os.path.join(self.M, 'mix.wav'), 'offset_s': -base}
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False)
        cl = [{'id': i + 1, 'source': f, 'in_s': 0.0, 'frames': n, 'speaker': None, 'camera': 'wide' if f == pair[0] else '甲', 'reason': 't'} for i, (f, n) in enumerate(shots or [(pair[0], total)])]
        C.save_json(os.path.join(p, 'speaker_switch', 'cutlist.json'), {'version': 1, 'label': 't', 'start_s': base, 'clips': cl, 'markers': []}, ensure_ascii=False)
        self.run_core(p, 'apply_cuts.py')
        ctx = {'off': {pair[0]: (round(o1, 4), ppm), pair[1]: (round(o2, 4), ppm), 'B.mp4': (round(-base + 0.3, 4), 0.0)}, 'base': base, 'pair': pair, 'q': {pair[0]: q, pair[1]: q, 'B.mp4': Q}}
        self.ctx[p] = ctx; return p

    def clips(self, p): return C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['clips']

    def exports(self, p, mc=True):
        final = os.path.join(p, 'speaker_switch', 'cutlist_final.json'); ex = os.path.join(p, 'exports')
        self.run_core(p, 'export_fcpxml.py'); self.run_core(p, 'export_pr_stack.py', '--cutlist', final); self.run_core(p, 'export_otio.py', '--cutlist', final); self.run_core(p, 'export_fcpxml.py', '--multicam')
        for f in ('x.fcpxml', 'x_multicam.fcpxml', 'premiere_stack.xml'):
            rep = (H.check_premiere if f.endswith('.xml') else H.check_fcpxml)(os.path.join(ex, f)); self.assertFalse([i['msg'] for i in rep.issues if i['level'] == 'error'], f)
        return {'premiere': read_pr(os.path.join(ex, 'premiere_stack.xml')), 'fcpxml': read_fcp(os.path.join(ex, 'x.fcpxml')), 'multicam': read_mc(os.path.join(ex, 'x_multicam.fcpxml')), 'otio': read_otio(os.path.join(ex, 'x.otio'))}

    def check(self, p, tag, got, want, mc=False):
        """got＝{時間軸格: (檔, 素材格)}；want＝每一格該是哪一台（'W'／'B'）。畫面跟對時結果差不到半格（素材格）；接點縫裡重複的那幾格例外（只能是前一個檔的最後幾格）。"""
        X = self.ctx[p]; f1 = X['pair'][0]
        for i, cam in enumerate(want):
            self.assertIn(i, got, '%s：第 %d 格沒有畫面（閃黑）' % (tag, i)); f, k = got[i]
            self.assertEqual('B' if f == 'B.mp4' else 'W', cam, '%s：第 %d 格是別台的畫面 %s' % (tag, i, f))
            o, ppm = X['off'][f]; t = X['base'] + float(F(i) / Q); r = float(X['q'][f] / Q); v = (t + C.off_at(o, ppm, t)) * float(X['q'][f])      # r＝時間軸一格是幾個素材格；v＝對時結果（素材格，有小數）
            if '／premiere' in tag: k = k * F(X['q'][f]) / Q                                                                             # 這份 XML 的入點以序列格計
            k = float(k)
            if f == f1 and v > self.NF[f] - (1.5 if r != 1 else 0.5) * r - 0.03:                                                                              # 兩個檔之間的縫（或檔尾不足一個時間軸格）：重複前一個檔最後幾格
                self.assertTrue(self.NF[f] - 5 * r <= k < self.NF[f], '%s：第 %d 格用到檔尾之後 %.2f' % (tag, i, k)); continue
            tol = 0.51 * r + (0.5 if r != 1 else 0) + (0.5 if mc else 0)                                                                  # 多機位：角度與片段各取整一次
            self.assertLess(abs(k - v), tol, '%s：第 %d 格 %s 放第 %.2f 格，對時結果是 %.2f' % (tag, i, f, k, v))

    def cases(self, jobs):
        """[(名稱, all_ok 的參數)] 平行跑；回 {名稱: 剪輯清單}"""
        def go(j):
            try: return j[0], self.all_ok(j[0], **j[1])[1], None
            except AssertionError as e: return j[0], None, str(e)[:400]
        with ThreadPoolExecutor(6) as ex: res = list(ex.map(go, jobs))
        bad = [(n, e) for n, _, e in res if e]; self.assertFalse(bad, '%d／%d 種狀況不對：\n' % (len(bad), len(res)) + '\n'.join('%s：%s' % b for b in bad))
        return {n: c for n, c, _ in res}

    def all_ok(self, name, want=None, **kw):
        p = self.project(name, **kw); cl = self.clips(p); n = sum(c['frames'] for c in cl); want = want or 'W' * n
        self.assertFalse([c for c in cl if not c.get('source')], '清單裡有黑畫面'); self.assertGreaterEqual(min(c['in_s'] for c in cl), 0)
        for tag, got in self.exports(p).items(): self.check(p, name + '／' + tag, got, want, tag == 'multicam')
        return p, cl

    # ---- 接點落在格線之間的各種位置 ----
    def test_every_phase(self):
        """接點離格線 0～0.95 格、只有一台相機：清單兩段、沒有黑畫面；四種交棒每一格都是那一台、跟對時結果差不到半格"""
        for n, cl in self.cases([('ph%s' % x, dict(x=x, other=False)) for x in (0, 0.3, 0.5, 0.55, 0.9)]).items(): self.assertEqual([c['source'] for c in cl], ['W1.mp4', 'W2.mp4'], n)

    def test_measured_gap_or_overlap(self):
        """對時量到兩個檔之間差 20 毫秒／重疊 15 毫秒：一樣不閃；縫裡那格重複前一個檔的最後一格，後面的畫面不移動"""
        self.cases([('gap%s_%s' % (x, g), dict(x=x, gap_s=g)) for x, g in ((0.1, 0.02), (0.4, 0.02), (0.9, 0.02), (0.1, 0.045), (0.6, 0.045), (0.4, -0.015), (0.6, -0.015))])

    def test_other_camera_never_flashes(self):
        """有別台可以補的時候，以前接點那一格換成別台"""
        p, cl = self.all_ok('multi', x=0.4, want='B' * 60 + 'W' * 90 + 'B' * 50, shots=[('B.mp4', 60), ('W1.mp4', 90), ('B.mp4', 50)])
        self.assertEqual([c['source'] for c in cl], ['B.mp4', 'W1.mp4', 'W2.mp4', 'B.mp4'])

    def test_shot_starts_or_ends_on_seam(self):
        """鏡頭剛好在接點那一格切進來／切出去"""
        self.cases([('edge%s_%s_%d_%d' % (x, g, a, n), dict(x=x, gap_s=g, want='B' * a + 'W' * n + 'B' * (200 - a - n), shots=[('B.mp4', a), ('W1.mp4', n), ('B.mp4', 200 - a - n)]))
                    for x, g, an in ((0.4, 0.0, ((100, 60), (101, 60), (40, 60), (40, 61))), (0.7, 0.045, ((101, 60), (102, 60), (40, 61), (40, 62)))) for a, n in an])

    def test_mixed_rate(self):
        """29.97 的相機放在 23.976 的時間軸"""
        self.cases([('r%s_%s' % (x, g), dict(x=x, gap_s=g, pair=('V1.mp4', 'V2.mp4'), n1=171, q=F(30000, 1001))) for x, g in ((0.1, 0.0), (0.35, 0.0), (0.6, 0.0), (0.85, 0.0), (0.35, 0.02), (0.6, 0.02))])

    def test_clock_drift(self):
        """相機時鐘有漂移、已經錄了一小時：續錄檔的開頭要照漂移換算（以前用 −offset，差 3 格多）"""
        self.cases([('dr%s_%s' % (ppm, x), dict(x=x, ppm=ppm, base=3600.0, other=False)) for ppm in (40.0, -60.0) for x in (0.3, 0.7)])

    def test_mp4(self):
        """整支 MP4：每一格讀出來的機位與格號（連續錄影的第幾格）都接得上，沒有黑格、沒有別台"""
        for x, g in ((0.4, 0.0), (0.6, 0.0), (0.4, 0.045)):
            with self.subTest(x=x, g=g):
                p = self.project('mp4_%s_%s' % (x, g), x, g, shots=[('B.mp4', 60), ('W1.mp4', 90), ('B.mp4', 50)]); out = os.path.join(p, 'o.mp4'); self.run_core(p, 'export_mp4.py', '--out', out)
                got = read_mp4(out); self.assertEqual(len(got), 200); self.assertEqual([c for c, _ in got], [2] * 60 + [1] * 90 + [2] * 50)
                ks = [k for c, k in got if c == 1]; st = [b - a for a, b in zip(ks, ks[1:])]; self.assertTrue(all(0 <= s <= 2 for s in st), st); self.assertLessEqual(sum(s != 1 for s in st), 3, st)

    def test_real_stop_unchanged(self):
        """真的停錄（差 1 秒）：空檔照舊換別台，不可以拿前一個檔的畫面來補"""
        p = self.project('stop', 0.4, 1.0, shots=[('W1.mp4', 200)]); self.assertEqual([c['source'] for c in self.clips(p)], ['W1.mp4', 'B.mp4', 'W2.mp4'])
        self.assertAlmostEqual(self.clips(p)[1]['frames'], 24, delta=1.01); self.exports(p)

    def test_preview_plan(self):
        """還沒分析前的時間軸（edl_build）：接點也不閃"""
        cv = C.cam_cover({'wide': {'camera': 'a', 'offset_s': 0.0}, 'cameras': [{'file': 'b', 'offset_s': -10.02, 'role': 'more', 'of': 'a'}]}, 'a', 0.0, {'a': 10.0, 'b': 5.0}.get)
        self.assertEqual([(round(x, 3), round(y, 3), f) for x, y, f, _ in cv], [(0.0, 10.02, 'a'), (10.02, 15.02, 'b')]); fr = C.cover_frames(cv, 0.0, 25); self.assertEqual(fr[0][1], fr[1][0])


if __name__ == '__main__':
    unittest.main()
