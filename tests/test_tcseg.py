"""一、素材帶時間碼（或章節）、剪成多段時輸出 MP4：以前最後校對沒過（結束碼 1），或整支影像比聲音晚 1 格而沒人發現。
根因：段檔從要的那一格往前半格開始讀，第一格落在 1 格左右；多出來的時間碼軌／章節軌從 0 開始，串接時那段就不歸零。
二、片頭檔的聲音比畫面長：以前片頭多算一兩格，輸出失敗；交棒檔後面整段晚一兩格（class Intro）。
看法：素材每一格亮度都不同 → 輸出的第 k 格要在 k÷fps 秒、畫面要是清單指定的那一格。
python -I -X utf8 tests/test_tcseg.py        要 ffmpeg。TCSEG_CORE＝別份 core：拿舊程式重現（舊版應該紅）"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from fractions import Fraction as Fr
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); CORE = os.environ.get('TCSEG_CORE') or os.path.join(ROOT, 'core'); sys.path.insert(0, CORE)
import common
T = common.load_tools(); FF = T.get('ffmpeg', 'ffmpeg'); FP = T.get('ffprobe', 'ffprobe'); NW = {'creationflags': 0x08000000} if os.name == 'nt' else {}
ENCS = subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, **NW).stdout
SRC = {'x264': ['-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '8', '-bf', '2'], 'hevc': ['-c:v', 'libx265', '-preset', 'ultrafast', '-x265-params', 'log-level=error:qp=8', '-tag:v', 'hvc1'], 'prores': ['-c:v', 'prores_ks', '-profile:v', '1']}
LINES = ['一一一一', '二二二二', '三三三三', '四四四四', '五五五五']


def sh(*c):
    r = subprocess.run(list(c), capture_output=True, **NW)
    if r.returncode: raise AssertionError(r.stderr.decode('utf-8', 'replace')[-800:])
    return r.stdout


def lum(k): return (14 + k * 37 % 190) * 255 / 219                                     # 第 k 格的亮度：相鄰差很多，差 1 格一定看得出來（影片 16～235 → 灰階 0～255）


class Base(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='tcseg_')
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def cam(self, name, fps, dur=24, enc='x264', tc=False, ch=False, audio=True, alen=None):
        p = os.path.join(self.d, name); a = [FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', "color=c=black:s=128x72:r=%s:d=%s,format=yuv420p,geq=lum='30+mod(N*37,190)':cb=128:cr=128" % (fps, dur)]
        if audio: a += ['-f', 'lavfi', '-i', 'sine=f=440:r=48000:d=%s' % (alen or dur)]
        if ch:
            f = os.path.join(self.d, 'ch.txt'); open(f, 'w').write(';FFMETADATA1\n' + ''.join('[CHAPTER]\nTIMEBASE=1/1\nSTART=%d\nEND=%d\ntitle=c%d\n' % (k, k + 8, k) for k in (0, 8, 16))); a += ['-f', 'ffmetadata', '-i', f, '-map', '0:v'] + (['-map', '1:a'] if audio else []) + ['-map_chapters', '2' if audio else '1']
        sh(*a, *SRC[enc], *(['-timecode', '10:00:00:00'] if tc else []), '-c:a', 'aac', p); return p

    def tags(self, f): return subprocess.run([FP, '-v', 'error', '-show_entries', 'stream=codec_tag_string', '-of', 'csv=p=0', f], capture_output=True, text=True, **NW).stdout.split()

    def frames(self, f):
        """[(第幾格的時間, 左上角亮度)]：時間讀封包（不套用任何補正），亮度逐格解碼"""
        t = sorted(float(x.split(',')[0]) for x in subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', f], capture_output=True, text=True, **NW).stdout.split())
        y = sh(FF, '-v', 'error', '-i', f, '-map', '0:v:0', '-vf', 'crop=32:16:0:0,scale=1:1:flags=area,format=gray', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'); self.assertEqual(len(t), len(y)); return list(zip(t, y))

    def proj(self, fps, cams, clips, codec=None, intro=None, subs=False):
        """cams＝機位檔名；clips＝[(第幾台或 None＝黑畫面, 從素材第幾格, 幾格)]；回專案夾"""
        p = os.path.join(self.d, 'p'); n, d = (int(x) for x in (fps + '/1').split('/')[:2]); q = Fr(n, d); [os.makedirs(os.path.join(p, x)) for x in ('talk', 'speaker_switch', 'captions', 'exports')]
        w = lambda f, o: json.dump(o, open(os.path.join(p, f), 'w', encoding='utf-8'), ensure_ascii=False)
        spec = {'name': 't', 'mode': 'PODCAST', 'language': 'zh', 'media': {'dir': self.d}, 'output': {'width': 128, 'height': 72, 'fps_num': n, 'fps_den': d}, 'deliver': {'project': {'intro_file': intro}} if intro else {},
                'podcast': {'start_s': 0.0, 'speakers': [{'name': 'AB'[i], 'camera': c, 'camera_offset_s': 0.0} for i, c in enumerate(cams)], 'main_audio': {'file': os.path.join(self.d, cams[0]), 'offset_s': 0.0}}}
        if codec: spec['export'] = {'codec': codec}
        w('project.json', spec); C = []; A = []
        for i, (k, a, m) in enumerate(clips):
            s = round(float(a / q), 4); C.append({'id': i + 1, 'source': cams[k] if k is not None else None, 'camera': 'AB'[k] if k is not None else 'blank', 'speaker': None, 'in_s': s if k is not None else 0.0, 'src_s': s, 'frames': m, 'reason': 'x'}); A.append({'src_s': s, 'frames': m})
        w('speaker_switch/cutlist_final.json', {'version': 1, 'start_s': 0.0, 'markers': [], 'clips': C, 'audio_pieces': A})
        if subs: w('talk/transcript_A.json', [{'s': 1 + 5 * k, 'e': 2 + 5 * k, 't': t, 'w': [[1 + 5 * k + .25 * j, 1.25 + 5 * k + .25 * j, c] for j, c in enumerate(t)]} for k, t in enumerate(LINES)]); self.core('caption_build.py', p, '--srt', '--timeline')
        return p

    def core(self, s, p, *a, env=None):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, s), '--project', p, *a], capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, **dict({'EDITDESK_REEL_ENC': 'cpu'}, **(env or {}))), **NW)
        self.assertEqual(r.returncode, 0, r.stdout[-700:] + r.stderr[-700:]); return r.stdout

    def export(self, p, ext='mp4', env=None, args=()): o = os.path.join(self.d, 'o.' + ext); self.log = self.core('export_mp4.py', p, '--out', o, *args, env=env); return o

    def check(self, o, fps, clips, lead=0, tol=8):
        q = Fr(fps); L = self.frames(o); W = [None] * lead + [lum(a + i) if k is not None else 0 for k, a, m in clips for i in range(m)]; self.assertEqual(len(L), len(W))
        late = [(i, round((t - float(i / q)) * float(q), 2)) for i, (t, _) in enumerate(L) if abs(t - float(i / q)) * float(q) > .1]; self.assertEqual(late[:3], [], '時間偏掉的格（第幾格, 偏幾格），共 %d 格' % len(late))
        bad = [(i, y, w) for i, ((_, y), w) in enumerate(zip(L, W)) if w is not None and abs(y - w) > tol]; self.assertEqual(bad[:3], [], '畫面不是清單那一格，共 %d 格' % len(bad))
        self.assertNotIn('tmcd', self.tags(o)); c = common.ts_check(o, (q.numerator, q.denominator), FP, len(W)); self.assertTrue(c['ok'], c); self.assertNotIn('無損修正', self.log); return L


HEAD = [(0, 0, 60), (0, 200, 45), (0, 401, 37)]                            # 第一段從素材開頭：以前第二段起跳 1 格 → 校對沒過
MID = [(0, 90, 60), (0, 200, 45), (0, 401, 37)]                            # 每段都從中間：以前整支一起晚 1 格，校對還說正常


class Export(Base):
    def one(self, fps, ext='mp4', enc='x264', clips=(HEAD, MID), **k):
        if SRC[enc][1] not in ENCS: self.skipTest('沒有 ' + SRC[enc][1])
        c = 'a.' + ext; self.cam(c, fps, enc=enc, **k)
        for i, C in enumerate(clips):
            with self.subTest(fps=fps, ext=ext, enc=enc, clips=i): shutil.rmtree(os.path.join(self.d, 'p'), ignore_errors=True); self.check(self.export(self.proj(fps, [c], C)), fps, C)

    def test_mp4_x264_30(self): self.one('30', tc=True)
    def test_mov_prores_24(self): self.one('24', 'mov', 'prores', tc=True)
    def test_mp4_hevc_2997(self): self.one('30000/1001', 'mp4', 'hevc', tc=True)
    def test_mov_x264_5994(self): self.one('60000/1001', 'mov', tc=True)
    def test_chapters(self): self.one('30', clips=(HEAD,), ch=True)                     # 章節也會多一條軌
    def test_no_timecode(self): self.one('30')

    def test_prores_output(self):
        self.cam('a.mov', '24', enc='prores', tc=True); self.check(self.export(self.proj('24', ['a.mov'], HEAD, codec='ProRes 422 HQ（MOV）'), 'mov'), '24', HEAD)

    @unittest.skipUnless(sys.platform == 'darwin' and 'h264_videotoolbox' in ENCS, 'Mac 硬體編碼')
    def test_mac_hardware_encoder(self):
        self.cam('a.mp4', '30', tc=True)
        for codec in ('H.264（MP4）', 'H.265／HEVC（MP4）'):
            with self.subTest(codec=codec): shutil.rmtree(os.path.join(self.d, 'p'), ignore_errors=True); self.check(self.export(self.proj('30', ['a.mp4'], HEAD, codec=codec), env={'EDITDESK_REEL_ENC': ''}), '30', HEAD, tol=12)

    def test_mixed_intro_black_two_cams_subtitles(self):
        """一台有時間碼、一台沒有＋帶時間碼的片頭＋黑畫面＋有的段燒字幕、有的沒有"""
        self.cam('a.mp4', '30', tc=True, ch=True); self.cam('b.mp4', '30'); self.cam('i.mov', '30', 2, tc=True); C = [(0, 0, 60), (1, 75, 40), (None, 0, 25), (0, 170, 60), (1, 230, 41), (0, 300, 50), (0, 377, 30)]
        o = self.export(self.proj('30', ['a.mp4', 'b.mp4'], C, intro=os.path.join(self.d, 'i.mov'), subs=True)); L = self.check(o, '30', C, lead=60); self.assertEqual([y for _, y in L[:60] if y][:3], [y for _, y in L[:3]]); self.assertTrue(all(abs(y - lum(i)) <= 8 for i, (_, y) in enumerate(L[:60])))

    def test_old_segments_are_not_reused(self):
        """舊版留下的中繼段（輸出失敗就會留著）：更新後要重做，不能接著用"""
        self.cam('a.mp4', '30', tc=True); p = self.proj('30', ['a.mp4'], HEAD); self.export(p, args=('--limit', '99')); g = os.path.join(p, 'exports', '_mp4_segs'); S = [f for f in os.listdir(g) if f.startswith('seg')]; self.assertEqual(len(S), 3)
        for f in S: open(os.path.join(g, f), 'wb').write(b'old')
        open(os.path.join(g, 'settings.txt'), 'w').write('0' * 8); self.check(self.export(p), '30', HEAD)

    def test_segment_has_only_video(self):
        self.cam('a.mp4', '30', tc=True, ch=True); p = self.proj('30', ['a.mp4'], HEAD); self.export(p, args=('--limit', '99')); g = os.path.join(p, 'exports', '_mp4_segs')
        for f in os.listdir(g):
            if f.startswith('seg'): self.assertEqual(self.tags(os.path.join(g, f)), ['avc1'], f)

    def test_render_preview(self):
        self.cam('a.mp4', '30', tc=True); p = self.proj('30', ['a.mp4'], []); json.dump({'clips': [{'id': i + 1, 'source': 'a.mp4', 'in_s': 1.0123 + 2.6 * i, 'frames': 20} for i in range(6)]}, open(os.path.join(p, 'cutlist.json'), 'w'))
        self.core('render_preview.py', p, '--height', '72'); t = [x for x, _ in self.frames(os.path.join(p, 'preview.mp4'))]; self.assertLess(max(abs(x * 30 - i) for i, x in enumerate(t)), 0.1)


class Intro(Base):
    """片頭幾格：看畫面那條軌；輸出的影片、Premiere XML、FCPXML（兩種）、OTIO 的片頭與後面第一段都要是同一格"""
    C = [(0, 90, 40), (0, 200, 30)]

    def handoff(self, p, fps):
        """{交棒檔: (片頭幾格, 正片第一段從第幾格開始, 主混音從第幾格開始)}"""
        import xml.etree.ElementTree as ET
        q = Fr(fps); E = os.path.join(p, 'exports'); shutil.rmtree(E, ignore_errors=True); cl = os.path.join(p, 'speaker_switch', 'cutlist_final.json'); [self.core(s, p, '--cutlist', cl, *a) for s, *a in (('export_pr_stack.py',), ('export_fcpxml.py',), ('export_fcpxml.py', '--multicam'), ('export_otio.py',))]; O = {}
        for a, _, F in os.walk(E):
            for f in F:
                P = os.path.join(a, f)
                if f.endswith('.xml'):
                    S = ET.parse(P).getroot().find('.//sequence'); g = lambda k: [(int(c.find('start').text), int(c.find('end').text), c.get('id') or '') for c in S.findall('media/%s/track/clipitem' % k)]; v, A = g('video'), g('audio')
                    O[f] = (next(e for s, e, i in v if 'intro' in i), min(s for s, e, i in v if 'intro' not in i), min(s for s, e, i in A if 'intro' not in i))
                elif f.endswith('.fcpxml'):
                    n = lambda x: round(Fr(x.rstrip('s')) * q); R = ET.parse(P).getroot(); N = {x.get('id'): x.get('name') for x in R.iter('asset')}; K = [c for c in R.find('.//project/sequence/spine').iter() if c.tag in ('asset-clip', 'mc-clip')]
                    i = next(c for c in K if N.get(c.get('ref')) == 'i'); o = [c for c in K if c is not i]; st = lambda au: min(n(c.get('offset')) for c in o if c.tag == 'mc-clip' or (int(c.get('lane')) < 0) == au); O[f] = (n(i.get('duration')), st(False), st(True))
                elif f.endswith('.otio'):
                    r = []
                    for t in json.load(open(P, encoding='utf-8'))['tracks']['children']:
                        pos = 0
                        for c in t['children']:
                            d = round(c['source_range']['duration']['value'] / c['source_range']['duration']['rate'] * float(q))
                            if c['OTIO_SCHEMA'] == 'Clip.2': r.append((t['kind'], c['name'] == 'i', pos, pos + d))
                            pos += d
                    O[f] = (max(e for k, i, s, e in r if i), min(s for k, i, s, e in r if not i and k == 'Video'), min(s for k, i, s, e in r if not i and k == 'Audio'))
        self.assertEqual(len(O), 4, O); return O

    def one(self, want, fps='30', name='i.mp4', dur=3, alen=None, ifps='30', sound=True, handoff=True, **k):
        with self.subTest(want=want, fps=fps, name=name, alen=alen, ifps=ifps, sound=sound, **k):
            shutil.rmtree(os.path.join(self.d, 'p'), ignore_errors=True); i = self.cam('i.mp4', ifps, dur, alen=alen, **k)
            if name != 'i.mp4': i = os.path.join(self.d, name); sh(FF, '-v', 'error', '-y', '-i', os.path.join(self.d, 'i.mp4'), '-c', 'copy', i)
            p = self.proj(fps, ['a.mp4'], self.C, intro=i); f = os.path.join(p, 'project.json'); j = json.load(open(f, encoding='utf-8')); j['deliver']['project']['intro_with_audio'] = sound; json.dump(j, open(f, 'w', encoding='utf-8'))
            o = self.export(p); L = self.check(o, fps, self.C, lead=want)
            if Fr(ifps) == Fr(fps): self.assertTrue(all(abs(y - lum(n)) <= 8 for n, (_, y) in enumerate(L[:want])), '片頭畫面')
            if not sound or k.get('audio') is False:                    # 片頭沒聲音：主混音要剛好從片頭結束那一格開始
                a = sh(FF, '-v', 'error', '-i', o, '-map', '0:a', '-ac', '1', '-ar', '48000', '-f', 's16le', '-'); s = memoryview(a).cast('h'); self.assertAlmostEqual(next(n for n, x in enumerate(s) if abs(x) > 800) / 48000, float(want / Fr(fps)), delta=.012)
            if handoff: self.assertEqual(set(self.handoff(p, fps).values()), {(want, want, want)})

    def test_sound_longer_than_picture(self):
        self.cam('a.mp4', '30'); [self.one(90, alen=a) for a in ('3.02', '3.06', '3.4')]; self.one(90, alen='3.06', sound=False); self.one(90, alen='3.06', tc=True)

    def test_sound_not_longer(self):
        self.cam('a.mp4', '30'); self.one(90); self.one(90, alen='2.9'); self.one(90, audio=False)

    def test_no_track_duration(self):
        self.cam('a.mp4', '30'); self.one(90, name='i.mkv', alen='3.06'); self.one(90, name='i.mkv', audio=False)

    def test_sound_shorter_or_late(self):
        """片頭的聲音比畫面短、或晚開始：主混音要剛好從片頭結束的地方開始（以前短多少就早多少，而且顯示校對正常）"""
        self.cam('a.mp4', '30'); v = os.path.join(self.d, 'v.mp4'); sh(FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=red:s=128x72:r=30:d=3', *SRC['x264'], v)
        for i, (late, dur) in enumerate(((0, 3), (0, 2.5), (0, 2.9), (0, 3.1), (.5, 2.5), (.5, 1.5))):
            with self.subTest(晚開始=late, 聲音幾秒=dur):
                f = os.path.join(self.d, 'i%d.mp4' % i); shutil.rmtree(os.path.join(self.d, 'p'), True)
                sh(FF, '-v', 'error', '-y', '-i', v, '-itsoffset', str(late), '-f', 'lavfi', '-i', "aevalsrc='0.02*sin(2*PI*1000*t)':s=48000:d=%s" % dur, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', f)
                o = self.export(self.proj('30', ['a.mp4'], self.C, intro=f)); pcm = memoryview(sh(FF, '-v', 'error', '-i', o, '-map', '0:a:0', '-ac', '1', '-ar', '48000', '-f', 's16le', '-')).cast('h')
                loud = next(k for k, x in enumerate(pcm) if abs(x) > 1500) / 48000; self.assertLess(abs(loud - 3.0), .01, '主混音應該從 3.0 秒開始'); soft = next(k for k, x in enumerate(pcm) if abs(x) > 200) / 48000; self.assertLess(abs(soft - late), .03, '片頭自己的聲音也要在原本的時間')

    def test_other_frame_rates(self):
        """片頭幀率跟專案不同；最後兩個剛好落在半格"""
        self.cam('a.mp4', '30'); self.one(90, ifps='25', alen='3.06'); self.one(90, ifps='24000/1001', alen='3.06'); self.one(90, ifps='60', alen='3.06')
        self.cam('a.mp4', '24000/1001'); self.one(72, fps='24000/1001', ifps='30', alen='3.06', tc=True)
        self.cam('a.mp4', '25'); [self.one(n, fps='25', ifps='50', dur=d, alen='3.3') for n, d in ((76, '3.02'), (76, '3.06'))]


class Check(Base):
    """輸出後校對：影像整條晚要抓得到、能無損修好；正常的檔不誤報"""
    def mux(self, late, aud, bf='2', fps='30'):
        v = os.path.join(self.d, 'v.mp4'); a = os.path.join(self.d, 'a.' + ('m4a' if aud == 'aac' else 'wav')); ext = 'mov' if aud == 'pcm_s16le' else 'mp4'; o = os.path.join(self.d, 'o%s.%s' % (late, ext)); n = round(4 * Fr(fps))
        sh(FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', "color=c=black:s=128x72:r=%s,format=yuv420p,geq=lum='30+mod(N*37,190)':cb=128:cr=128" % fps, '-frames:v', str(n), '-c:v', 'libx264', '-preset', 'ultrafast', '-bf', bf, v); s = '%.6f' % float(late / Fr(fps))
        if not aud: sh(FF, '-v', 'error', '-y', '-itsoffset', s, '-i', v, '-c', 'copy', o); return o, n
        sh(FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=r=48000:d=4', '-c:a', aud, a); sh(FF, '-v', 'error', '-y', '-itsoffset', s, '-i', v, '-i', a, '-map', '0:v', '-map', '1:a', '-c', 'copy', o); return o, n

    def test_late_video_is_caught_and_fixed(self):
        md = lambda f: sh(FF, '-v', 'error', '-i', f, '-map', '0:v', '-fps_mode', 'passthrough', '-f', 'framehash', '-hash', 'md5', '-').decode().split('\n')
        for fps in ('30', '24000/1001'):
            for aud in ('aac', 'pcm_s16le'):
                for bf in ('0', '2'):
                    for late in (0, 1, 3):
                        with self.subTest(fps=fps, aud=aud, bf=bf, late=late):
                            o, n = self.mux(late, aud, bf, fps); q = Fr(fps); q = (q.numerator, q.denominator); c = common.ts_check(o, q, FP, n); self.assertEqual(c['ok'], late == 0, c); self.assertAlmostEqual(c['start'], late, delta=.05)
                            if late:
                                pic = [l.split(',')[-1] for l in md(o) if l and l[0] != '#']; r = common.ts_fix(o, q, FF, FP, n); self.assertTrue(r['fixed'] and r['ok'], r); self.assertAlmostEqual(self.frames(o)[0][0], 0, delta=.002); self.assertEqual([l.split(',')[-1] for l in md(o) if l and l[0] != '#'], pic)


if __name__ == '__main__': unittest.main(verbosity=1)
