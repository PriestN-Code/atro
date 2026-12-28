"""-77（2026-12-23）：時間軸不可以比總混音長。結構同客戶案：沒有獨立錄音機，總混音＝全景機的聲音（停錄又續錄，接成一條），
講話者分軌＝另一台相機的聲音（也有續錄檔、比全景機晚停）→ 以前時間軸跟著分軌變長，Premiere／多機位 FCPXML 指到總混音檔尾之後，被交棒檢查擋下。
反過來，一台相機先停 → 以前時間軸跟著最早停的分軌結束，後面整段丟掉；現在長度＝總混音，早停的人之後當作沒講話。
python -I -X utf8 tests/test_timeline_len.py       （LEN_CORE=<別版的 core> 可拿舊版來比：該紅）
真的跑：切機位 → 套用剪輯 → 三種交棒 → 交棒檢查。素材用 ffmpeg 現做；有 atro-alg 就連 Rust 引擎一起跑。"""
import ast, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('LEN_CORE') or os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
import common as C
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402
import handoff_check as H
FF = C.load_tools().get('ffmpeg', 'ffmpeg'); FPS = 24000 / 1001
HAS_RUST = bool(C.alg_bin())


def ff(*a): subprocess.run([FF, '-nostdin', '-v', 'error', '-y'] + list(a), check=True)
def video(p, d): ff('-f', 'lavfi', '-i', 'testsrc=s=64x36:r=24000/1001:d=%g' % d, '-f', 'lavfi', '-i', 'sine=f=300:r=48000:d=%g' % d, '-ac', '2', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', p)
def talk(p, d): ff('-f', 'lavfi', '-i', "aevalsrc='0.3*sin(2*PI*220*t)*lt(mod(t,7),5)':s=48000:d=%g" % d, '-c:a', 'pcm_s16le', p)      # 講 5 秒停 2 秒，一直到檔尾都有聲音


class TimelineLen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = tempfile.mkdtemp(prefix='tlen_'); M = cls.M = os.path.join(cls.D, 'media'); os.makedirs(M)
        video(os.path.join(M, 'A1.mp4'), 14); video(os.path.join(M, 'A2.mp4'), 20.4)       # 全景：0～14、16～36.4
        video(os.path.join(M, 'B1.mp4'), 12); video(os.path.join(M, 'B2.mp4'), 17.4)       # B 機：5～17、21～38.4（比全景晚停 2 秒）
        talk(os.path.join(M, 'mix.wav'), 36.4); talk(os.path.join(M, 'b.wav'), 33.4); talk(os.path.join(M, 'b_short.wav'), 12); talk(os.path.join(M, 'c.wav'), 36.4)
        video(os.path.join(M, 'C1.mp4'), 36.6); video(os.path.join(M, 'S.mp4'), 20)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.D, True)

    def project(self, name, audio='b.wav', start=0.0):
        p = os.path.join(self.D, name); os.makedirs(p); J = lambda f: os.path.join(self.M, f)
        s = C.load_json(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json'))
        s['media']['dir'] = self.M; s['output'].update(width=64, height=36, fps_num=24000, fps_den=1001); s.pop('intro', None)
        s['deliver'] = {'project': {'targets': ['fcp', 'premiere'], 'sequence_name': 'x', 'markers': True}}
        sp = {'name': '甲', 'camera': 'B1.mp4', 'camera_offset_s': -5.0}
        if audio: sp['audio'] = {'file': J(audio), 'offset_s': -5.0}
        s['podcast'] = {'speakers': [sp], 'wide': {'camera': 'A1.mp4', 'offset_s': max(0.0, -start)}, 'start_s': start, 'switch': {'engine': 'rules'},
                        'main_audio': {'file': J('mix.wav'), 'offset_s': 0.0},
                        'cameras': [{'file': 'A2.mp4', 'offset_s': -16.0, 'role': 'more', 'of': 'A1.mp4'}, {'file': 'B2.mp4', 'offset_s': -21.0, 'role': 'more', 'of': 'B1.mp4'}]}
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False); return p

    def core(self, p, name, *a, alg='py'):
        if pubtree.missing('core/' + name): self.skipTest('公開樹沒有 core/%s（匯出時排除）' % name)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, name), '--project', p] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG=alg))
        self.assertEqual(r.returncode, 0, name + '\n' + r.stdout[-1500:] + r.stderr[-1500:]); return r.stdout

    def frames(self, p, f='cutlist.json'): return sum(c['frames'] for c in C.load_json(os.path.join(p, 'speaker_switch', f))['clips'])

    def handoff(self, p):
        self.core(p, 'apply_cuts.py'); final = os.path.join(p, 'speaker_switch', 'cutlist_final.json')
        self.core(p, 'export_fcpxml.py'); self.core(p, 'export_fcpxml.py', '--multicam'); self.core(p, 'export_pr_stack.py', '--cutlist', final)
        ex = os.path.join(p, 'exports'); fs = [os.path.join(ex, x) for x in sorted(os.listdir(ex)) if x.endswith(('.xml', '.fcpxml'))]
        self.assertEqual(len(fs), 3, fs)
        for f in fs:
            rep = (H.check_premiere if f.endswith('.xml') else H.check_fcpxml)(f)
            errs = [i['msg'] for i in rep.issues if i['level'] == 'error']
            self.assertFalse(errs, '%s：%s' % (os.path.basename(f), errs))

    def run_long(self, name, alg):
        p = self.project(name); out = self.core(p, 'speaker_switch.py', '--no-cache', alg=alg); n = self.frames(p); lim = int(36.4 * FPS)
        self.assertLessEqual(n, lim); self.assertGreaterEqual(n, lim - 2, '總混音範圍內的內容不可以少')
        self.assertIn('分軌比總混音長 2.0 秒', out); self.handoff(p)

    def test_track_longer_than_mix(self): self.run_long('long', 'py')

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_track_longer_than_mix_rust(self): self.run_long('long_rs', 'rust')

    def test_camera_started_first(self):
        """全景機比總混音早 1.5 秒開機（時間軸從那裡開始）：長度＝1.5 秒＋總混音"""
        p = self.project('early', start=-1.5); self.core(p, 'speaker_switch.py', '--no-cache'); n = self.frames(p); lim = round(1.5 * FPS) + int(36.4 * FPS)
        self.assertLessEqual(n, lim); self.assertGreaterEqual(n, lim - 2); self.handoff(p)

    def edit(self, p, fn):
        f = os.path.join(p, 'project.json'); d = C.load_json(f); fn(d['podcast']); C.save_json(f, d, ensure_ascii=False)

    def full(self, p, alg):
        out = self.core(p, 'speaker_switch.py', '--no-cache', alg=alg); n = self.frames(p); lim = int(36.4 * FPS)
        self.assertLessEqual(n, lim); self.assertGreaterEqual(n, lim - 2, '總混音還有內容，時間軸不可以提早結束')
        rep = C.load_json(os.path.join(p, 'speaker_switch', 'report.json')); self.assertEqual(rep['total_frames'], n); self.handoff(p)
        self.assertGreaterEqual(self.frames(p, 'cutlist_final.json'), lim - 2); return out

    def run_one_stops(self, name, alg):
        """乙的相機＋收音一路錄到底、甲的相機 17 秒就停：後面照常切到乙，不算甲在講話"""
        p = self.project(name, audio='b_short.wav')
        def f(pc):
            pc['cameras'] = pc['cameras'][:1]
            pc['speakers'].append({'name': '乙', 'camera': 'C1.mp4', 'camera_offset_s': 0.0, 'audio': {'file': os.path.join(self.M, 'c.wav')}})
        self.edit(p, f); out = self.full(p, alg); self.assertIn('「甲」的分軌早停 19.4 秒', out); self.assertNotIn('「乙」', out)
        tl = C.load_json(os.path.join(p, 'speaker_switch', 'timeline.json'))
        self.assertFalse([x for x in tl if x['speaker'] in ('甲', 'overlap') and x['end_s'] > 17.6], tl)
        self.assertTrue([x for x in tl if x['speaker'] == '乙' and x['start_s'] > 20], tl)

    def run_all_stop(self, name, alg):
        """兩台相機 20 秒左右都停了、總混音到 36.4 秒：畫面黑，時間軸和聲音照常到底"""
        p = self.project(name, audio='b_short.wav')
        def f(pc): pc['cameras'] = []; pc['wide'] = {'camera': 'S.mp4', 'offset_s': 0.0}
        self.edit(p, f); self.full(p, alg)
        self.assertEqual(C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['clips'][-1]['camera'], 'blank')

    def test_one_track_stops_early(self): self.run_one_stops('stop', 'py')
    def test_all_cameras_stop_early(self): self.run_all_stop('allstop', 'py')

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_one_track_stops_early_rust(self): self.run_one_stops('stop_rs', 'rust')

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_all_cameras_stop_early_rust(self): self.run_all_stop('allstop_rs', 'rust')

    def test_no_mix_uses_longest_track(self):
        """沒有總混音：以最長的分軌為準"""
        p = self.project('nomix', audio='b_short.wav')
        def f(pc): pc.pop('main_audio'); pc['speakers'].append({'name': '乙', 'camera': 'C1.mp4', 'camera_offset_s': 0.0, 'audio': {'file': os.path.join(self.M, 'c.wav')}})
        self.edit(p, f); self.core(p, 'speaker_switch.py', '--no-cache'); self.assertLessEqual(abs(self.frames(p) - round(36.4 * FPS)), 1)

    def test_tail_keeps_threshold(self):
        """補的尾端不可以改變前面的講話門檻（補 -120 會讓底噪變成在講話）"""
        v = dict(C.VAD_DEFAULTS); x = ([-52.0] * 100 + [-20.0] * 100) * 5; lb, th = C.label_frames([x], v)
        lb2, th2 = C.label_frames([C.quiet_tail(x, 4000, v)], v)
        self.assertEqual(th, th2); self.assertEqual(lb, lb2[:1000]); self.assertFalse([1 for l in lb2[1010:] if l is not None])

    def test_transcript_regions_reach_mix_end(self):
        """只辨識有人講話的區段：一軌早停、分軌全停之後，總混音的內容照樣要送辨識"""
        src = open(os.path.join(CORE, 'talk_transcribe_mix.py'), encoding='utf-8').read(); T = ast.parse(src).body
        keep = [n for n in T if isinstance(n, ast.FunctionDef) and n.name == 'speech_regions' or 'quiet_tail' in (ast.get_source_segment(src, n) or '') and not isinstance(n, ast.FunctionDef) or isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'LV_END']
        talkv = ([-60.0] * 100 + [-20.0] * 100)
        g = {'common': C, 'spec': {}, 'names': ['甲', '乙'], 'LV': {'甲': talkv * 3, '乙': [-60.0] * 1500 + talkv * 5}, 'ST': C.FRAME_S, 'a0': 0.0, 'cfg': {'speech_pad_s': 0.3, 'speech_merge_s': 1.0}}
        exec(compile(ast.Module(keep, []), 'x', 'exec'), g); r = g['speech_regions'](60.0)
        hit = lambda t: any(a <= t <= b for a, b in r)
        self.assertTrue(hit(3)); self.assertFalse(hit(20)); self.assertTrue(hit(49), r); self.assertTrue(hit(58), r)

    def test_no_tracks_start_after_zero(self):
        """沒有分軌、起點設在 6 秒：單一機位也只到總混音結尾"""
        p = self.project('single', audio=None, start=6.0); self.core(p, 'speaker_switch.py')
        self.assertEqual(self.frames(p), int(30.4 * FPS))


if __name__ == '__main__': unittest.main(verbosity=1)
