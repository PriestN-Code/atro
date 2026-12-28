"""-77（2026-12-23 全面再檢查，時間軸與交棒）：有任何一台有畫面，就不可以是黑畫面；不管素材多亂，流程不可以卡住。
結構同客戶案：幾台相機各自中途重開（續錄檔）、錄音機一直錄；另含「沒有講者分軌」、相機比錄音機晚開、刪除接點自動換機位、
手動把接點拖過機位檔尾、清單裡的片段超出素材、帶旋轉資訊的素材、全部機位同時停錄。
python -I -X utf8 tests/test_timeline_cover.py       （COVER_CORE=<別版的 core> 可拿舊版來比：除了標「防呆」「不變」的幾項，每一項都該紅）
真的跑：切機位 → 套用剪輯 → 三種交棒 → 交棒檢查／整支 MP4。素材用 ffmpeg 現做；有 atro-alg 就連 Rust 引擎一起跑。
時間（錄音機秒）：全景 A1 0～20、A2 26～60；甲 B1 13～33、B2 35～62；乙 C1 6～42、C2 45.5～58。甲講 0～18、30～38、50～60；乙講 18～30、38～50。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('COVER_CORE') or os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
import common as C
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402
import handoff_check as H
T = C.load_tools(); FF = T.get('ffmpeg', 'ffmpeg'); FP = T.get('ffprobe', 'ffprobe'); FPS = 24000 / 1001
HAS_RUST = bool(C.alg_bin())
MORE3 = [{'file': 'A2.mp4', 'offset_s': -26.0, 'role': 'more', 'of': 'A1.mp4'}, {'file': 'B2.mp4', 'offset_s': -35.0, 'role': 'more', 'of': 'B1.mp4'}, {'file': 'C2.mp4', 'offset_s': -45.5, 'role': 'more', 'of': 'C1.mp4'}]


def ff(*a): subprocess.run([FF, '-nostdin', '-v', 'error', '-y'] + list(a), check=True)


class Cover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = tempfile.mkdtemp(prefix='tcover_'); M = cls.M = os.path.join(cls.D, 'media'); os.makedirs(M); J = cls.J = staticmethod(lambda f: os.path.join(M, f))
        for n, d in (('A1', 20), ('A2', 34), ('B1', 20), ('B2', 27), ('C1', 36), ('C2', 12.5), ('W60', 60), ('W50', 50), ('B60', 60), ('C60', 60), ('B30', 30), ('Bg2', 34), ('Cg1', 20), ('Cg2', 34)):
            ff('-f', 'lavfi', '-i', 'testsrc=s=64x36:r=24000/1001:d=%g' % d, '-f', 'lavfi', '-i', 'sine=f=300:r=48000:d=%g' % d, '-ac', '2', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', J(n + '.mp4'))
        ff('-display_rotation', '90', '-i', J('C60.mp4'), '-c', 'copy', J('Crot.mp4'))                    # 手機直拍：像素是橫的＋旋轉資訊
        for n, e in (('mix', '0.3*sin(2*PI*220*t)'), ('jia', '0.3*sin(2*PI*220*t)*(lt(t,18)+between(t,30,38)+gte(t,50))+0.0005*sin(2*PI*50*t)'),
                     ('yi', '0.3*sin(2*PI*330*t)*(between(t,18,30)+between(t,38,50))+0.0005*sin(2*PI*50*t)'), ('silent', '0')):
            ff('-f', 'lavfi', '-i', "aevalsrc='%s':s=48000:d=60" % e, '-c:a', 'pcm_s16le', J(n + '.wav'))
        cls.L = {f: float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', J(f)], capture_output=True, text=True).stdout.split()[0].strip(',')) for f in os.listdir(M) if f.endswith('.mp4')}

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.D, True)

    # ---- 工具 ----
    def pod(self, a='B1.mp4', ao=-13.0, b='C1.mp4', bo=-6.0, wide='A1.mp4', wo=0.0, more=MORE3, tracks=('jia.wav', 'yi.wav'), **kw):
        sp = [{'name': '甲', 'camera': a, 'camera_offset_s': ao}] + ([{'name': '乙', 'camera': b, 'camera_offset_s': bo}] if b else [])
        for s, t in zip(sp, tracks or ()): s['audio'] = {'file': self.J(t)}
        return dict({'speakers': sp, 'wide': {'camera': wide, 'offset_s': wo}, 'start_s': 0.0, 'switch': {'engine': 'rules'}, 'main_audio': {'file': self.J('mix.wav'), 'offset_s': 0.0}, 'cameras': list(more)}, **kw)

    def project(self, name, pod, targets=('fcp', 'premiere')):
        p = os.path.join(self.D, name); os.makedirs(p)
        s = C.load_json(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json'))
        s['media']['dir'] = self.M; s['output'].update(width=64, height=36, fps_num=24000, fps_den=1001); s.pop('intro', None)
        s['deliver'] = {'project': {'targets': list(targets), 'sequence_name': 'x', 'markers': True}}; s['podcast'] = pod
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False); return p

    def run_core(self, p, name, *a, alg='py'):
        if pubtree.missing('core/' + name): self.skipTest('公開樹沒有 core/%s（匯出時排除）' % name)
        return subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, name), '--project', p] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG=alg))

    def core(self, p, name, *a, alg='py'):
        r = self.run_core(p, name, *a, alg=alg); self.assertEqual(r.returncode, 0, name + '\n' + r.stdout[-1500:] + r.stderr[-1500:]); return r.stdout

    def clips(self, p, f='cutlist_final.json'): return C.load_json(os.path.join(p, 'speaker_switch', f))['clips']

    def cut(self, p, alg='py', cuts=()):
        """切機位 → （刪除）→ 套用剪輯；回最後的片段"""
        self.core(p, 'speaker_switch.py', '--no-cache', alg=alg)
        if cuts:
            os.makedirs(os.path.join(p, 'talk'), exist_ok=True)
            C.save_json(os.path.join(p, 'talk', 'cut_plan.json'), [{'src_a': a, 'src_b': b, 'action': 'remove'} for a, b in cuts], ensure_ascii=False)
        self.core(p, 'apply_cuts.py'); return self.clips(p)

    def black(self, cl): return sum(c['frames'] for c in cl if not c.get('source')) / FPS

    def spans(self, cl):
        """[(時間軸起秒, 止秒, 片段)]"""
        out, t = [], 0
        for c in cl: out.append((t / FPS, (t + c['frames']) / FPS, c)); t += c['frames']
        return out

    def at(self, cl, t): return next(c for a, b, c in self.spans(cl) if a <= t < b)

    def in_file(self, cl):
        for c in cl:
            if not c.get('source'): continue
            self.assertGreaterEqual(c['in_s'], 0, c)
            self.assertLessEqual(c['in_s'] + c['frames'] / FPS, self.L[c['source']] + 0.5 / FPS, '片段超出素材結尾：%s' % c)

    def handoff(self, p):
        final = os.path.join(p, 'speaker_switch', 'cutlist_final.json')
        self.core(p, 'export_fcpxml.py'); self.core(p, 'export_fcpxml.py', '--multicam'); self.core(p, 'export_pr_stack.py', '--cutlist', final)
        ex = os.path.join(p, 'exports'); fs = [os.path.join(ex, x) for x in sorted(os.listdir(ex)) if x.endswith(('.xml', '.fcpxml'))]
        self.assertEqual(len(fs), 3, fs)
        for f in fs:
            rep = (H.check_premiere if f.endswith('.xml') else H.check_fcpxml)(f)
            errs = [i['msg'] for i in rep.issues if i['level'] == 'error']
            self.assertFalse(errs, '%s：%s' % (os.path.basename(f), errs))

    # ---- 1. 幾台各自重開：別台有畫面就不是黑畫面 ----
    def run_restart(self, name, alg):
        p = self.project(name, self.pod()); cl = self.cut(p, alg)
        self.assertEqual(sum(c['frames'] for c in cl), int(60 * FPS), '時間軸長度＝總混音')
        self.assertLess(self.black(cl), 0.1, '每一刻都至少有一台在錄，不該有黑畫面：%s' % [(round(a, 2), round(b, 2)) for a, b, c in self.spans(cl) if not c.get('source')])
        self.assertEqual(self.at(cl, 43.5)['source'], 'A2.mp4', '乙的相機 42～45.5 秒沒在錄：用全景的續錄檔')
        self.in_file(cl); self.handoff(p)

    def test_restart_no_black(self): self.run_restart('restart', 'py')

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_restart_no_black_rust(self): self.run_restart('restart_rs', 'rust')

    def test_no_wide_black_only_before_first_camera(self):
        """沒有全景、兩台特寫各自重開：0～6 秒都還沒開機＝黑畫面；之後每一刻都有一台在錄"""
        p = self.project('nowide', self.pod(wide='', more=MORE3[1:])); cl = self.cut(p)
        bl = [(a, b) for a, b, c in self.spans(cl) if not c.get('source')]
        self.assertEqual(len(bl), 1, bl); self.assertLess(bl[0][0], 0.01); self.assertAlmostEqual(bl[0][1], 6.0, delta=0.1)
        self.assertEqual(self.at(cl, 9.0)['source'], 'C1.mp4'); self.assertEqual(self.at(cl, 43.5)['source'], 'B2.mp4')
        self.in_file(cl); self.handoff(p)

    def test_all_cameras_stopped_is_black_and_noted(self):
        """三台同時停錄 20～26 秒、錄音機沒停：那 6 秒是黑畫面、聲音照常、長度不變；交棒檢查提醒有黑畫面（不擋）"""
        more = [{'file': 'A2.mp4', 'offset_s': -26.0, 'role': 'more', 'of': 'A1.mp4'}, {'file': 'Bg2.mp4', 'offset_s': -26.0, 'role': 'more', 'of': 'B1.mp4'}, {'file': 'Cg2.mp4', 'offset_s': -26.0, 'role': 'more', 'of': 'Cg1.mp4'}]
        p = self.project('allstop', self.pod(ao=0.0, b='Cg1.mp4', bo=0.0, more=more)); cl = self.cut(p)
        self.assertEqual(sum(c['frames'] for c in cl), int(60 * FPS)); self.assertAlmostEqual(self.black(cl), 6.0, delta=0.15)
        self.assertEqual(sum(a['frames'] for a in C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['audio_pieces']), int(60 * FPS))
        self.in_file(cl); self.handoff(p)
        r = self.run_core(p, 'handoff_check.py', '--json'); res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertTrue(res['ok'], res['summary'])
        note = [k for k in res.get('notes_k') or [] if k['k'] == 'blank']
        self.assertEqual(len(note), 1, res.get('notes')); self.assertEqual(note[0]['a']['n'], 1); self.assertAlmostEqual(float(note[0]['a']['s']), 6.0, delta=0.15)
        for lang in ('zh-TW', 'en', 'ja'): self.assertIn('{s}', C.load_json(os.path.join(ROOT, 'locales', lang + '.json'))['export.hc.note.blank'])

    def test_no_black_no_note(self):
        """沒有黑畫面的專案：交棒檢查不多提醒"""
        p = self.project('plain', self.pod(a='B60.mp4', ao=0.0, b='C60.mp4', bo=0.0, wide='W60.mp4', more=())); cl = self.cut(p); self.assertEqual(self.black(cl), 0); self.handoff(p)
        res = json.loads(self.run_core(p, 'handoff_check.py', '--json').stdout.strip().splitlines()[-1])
        self.assertFalse([k for k in res.get('notes_k') or [] if k['k'] == 'blank'])

    def test_unplaced_continuation_not_used(self):
        """續錄檔的位置還沒量到（offset_s 空值）：不知道它對到哪裡，不可以拿來補畫面（防呆；補位邏輯改寫後加的）"""
        p = self.project('unplaced', self.pod(b=None, more=[{'file': 'A2.mp4', 'offset_s': None, 'role': 'more', 'of': 'A1.mp4'}], tracks=('jia.wav',))); cl = self.cut(p)
        self.assertNotIn('A2.mp4', {c['source'] for c in cl}); self.assertEqual(sum(c['frames'] for c in cl), int(60 * FPS))
        self.assertIsNone(self.at(cl, 40.0)['source'], '33 秒之後沒有任何一台有畫面（A1 0～20、B1 13～33）'); self.in_file(cl)

    # ---- 2. 補位優先全景（全景在續錄檔上也算）----
    def run_wide_first(self, name, alg):
        p = self.project(name, self.pod(tracks=('jia.wav', 'silent.wav'))); self.core(p, 'speaker_switch.py', '--no-cache', alg=alg)
        c = self.at(self.clips(p, 'cutlist.json'), 34.0)                  # 甲在講、甲的相機 33～35 秒沒在錄
        self.assertEqual((c['camera'], c['source']), ('wide', 'A2.mp4'), '該補全景（續錄檔），不是沒在講話的乙：%s' % c)

    def test_fallback_prefers_wide_continuation(self): self.run_wide_first('widefirst', 'py')

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_fallback_prefers_wide_continuation_rust(self): self.run_wide_first('widefirst_rs', 'rust')

    def run_file_split(self, name, tracks):
        """全景機自動分檔（C1 0～36.036、A2 從 36.0 接上，兩檔重疊不到 1 格）：接點前後都是全景，中間不可以冒出 1 格別台的畫面
        （防呆：補位邏輯改寫時，同一個檔被切開的小段單獨算檔尾，會多切掉 1 格換別台）。36.0 秒＝第 863.14 格：77-g2 起接點取最近的格（以前無條件進位成 864）"""
        pod = self.pod(a='B60.mp4', ao=0.0, b='C60.mp4', bo=0.0, wide='C1.mp4', more=[{'file': 'A2.mp4', 'offset_s': -36.0, 'role': 'more', 'of': 'C1.mp4'}], tracks=tracks)
        cl = self.cut(self.project(name, pod)); self.assertEqual(self.black(cl), 0); self.in_file(cl)
        self.assertEqual([(c['source'], c['frames']) for a, b, c in self.spans(cl) if b > 35 and a < 37], [('C1.mp4', 863), ('A2.mp4', 575)], [(round(a, 3), c['source'], c['frames']) for a, b, c in self.spans(cl)])

    def test_file_split_no_flash(self): self.run_file_split('split', ('silent.wav', 'silent.wav'))

    def test_file_split_no_flash_single(self): self.run_file_split('split1', None)

    # ---- 3. 沒有講者分軌：單一機位的清單一定產得出來 ----
    def test_single_camera_started_late(self):
        """沒有分軌、全景比錄音機晚 5 秒開、50 秒長：以前不產生清單，下一步套用剪輯直接壞掉"""
        p = self.project('single', self.pod(wide='W50.mp4', wo=-5.0, b=None, more=(), tracks=()))
        out = self.core(p, 'speaker_switch.py', '--no-cache'); self.assertNotIn('無法產生', out)
        f = os.path.join(p, 'speaker_switch', 'cutlist.json'); self.assertTrue(os.path.exists(f), '切機位沒產生清單')
        rd = lambda: C.load_json(f); b0 = (rd(), os.path.getmtime(f)); self.core(p, 'speaker_switch.py', '--no-cache'); self.assertEqual((rd(), os.path.getmtime(f)), b0, '重跑結果要相同、檔案不重寫')
        self.core(p, 'apply_cuts.py'); cl = self.clips(p); sp = self.spans(cl)
        self.assertEqual(sum(c['frames'] for c in cl), int(60 * FPS))
        self.assertIsNone(sp[0][2]['source']); self.assertAlmostEqual(sp[0][1], 5.0, delta=0.1)         # 0～5 秒沒有任何一台有畫面
        self.assertEqual(self.at(cl, 10.0)['source'], 'W50.mp4'); self.assertEqual(self.at(cl, 20.0)['source'], 'W50.mp4')
        self.in_file(cl); self.handoff(p)

    @unittest.skipUnless(HAS_RUST, '沒有 atro-alg')
    def test_single_camera_started_late_rust(self):
        p = self.project('single_rs', self.pod(wide='W50.mp4', wo=-5.0, b=None, more=(), tracks=()))
        self.core(p, 'speaker_switch.py', '--no-cache', alg='rust'); self.core(p, 'apply_cuts.py'); self.assertEqual(self.at(self.clips(p), 10.0)['source'], 'W50.mp4')

    def test_single_camera_plain_same_as_engine(self):
        """沒有分軌、全景從頭錄到尾：清單就是引擎原本寫的那一段（一般專案不變）"""
        p = self.project('single_plain', self.pod(a='B60.mp4', ao=0.0, b=None, wide='W60.mp4', more=(), tracks=()))
        out = self.core(p, 'speaker_switch.py', '--no-cache'); cl = C.load_json(os.path.join(p, 'speaker_switch', 'cutlist.json'))
        self.assertEqual(cl['clips'], [{'id': 1, 'source': 'W60.mp4', 'in_s': 0.0, 'frames': int(60 * FPS), 'speaker': None, 'camera': 'wide', 'reason': 'no_tracks'}])
        self.assertEqual((cl['label'], cl['start_s'], cl['markers']), ('speaker_switch 略過（沒有分軌）：單一機位', 0.0, [])); self.assertIn('已產生單一機位 cutlist：W60.mp4', out)

    def test_single_camera_replaces_stale_cutlist(self):
        """先有分軌跑過一次，之後變成沒有分軌、全景又晚開：不可以默默沿用上一次的清單"""
        p = self.project('stale', self.pod(a='B60.mp4', ao=0.0, b='C60.mp4', bo=0.0, wide='W60.mp4', more=())); self.core(p, 'speaker_switch.py', '--no-cache')
        s = C.load_json(os.path.join(p, 'project.json')); s['podcast'] = self.pod(a='B60.mp4', ao=0.0, b=None, wide='W50.mp4', wo=-5.0, more=(), tracks=())
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False); self.core(p, 'speaker_switch.py', '--no-cache')
        self.assertLessEqual({c['source'] for c in self.clips(p, 'cutlist.json')}, {'B60.mp4', 'W50.mp4'}, '清單還是上一次的（用到已經不在專案裡的機位）')
        self.core(p, 'apply_cuts.py'); self.assertEqual(self.black(self.clips(p)), 0)

    def test_single_camera_late_with_drift(self):
        """沒有分軌、全景比錄音機晚 13 秒開、相機時鐘有漂移，開機那一格跟開機時間差不到 1 毫秒：
        算檔尾的函式遇到「還沒開機」會整段放行，不再看檔尾 → 片段比素材長 27 秒（20 秒的檔排了 47 秒）"""
        pod = self.pod(a='', b=None, wide='B1.mp4', wo=-(312 / FPS - 0.001), more=(), tracks=None); pod['wide']['drift_ppm'] = -200.0
        cl = self.cut(self.project('drift', pod)); self.assertEqual(sum(c['frames'] for c in cl), int(60 * FPS)); self.in_file(cl)
        self.assertEqual([bool(c.get('source')) for c in cl], [False, True, False], [(c.get('source'), c['frames']) for c in cl])
        self.assertAlmostEqual(self.black(cl), 60 * 1 - self.L['B1.mp4'], delta=0.2)

    # ---- 4. 刪除接點自動換機位    # ---- 4. 刪除接點自動換機位：要換過去的那台那段有畫面才換 ----
    def seam(self, p, cl):
        """刪除接點兩側的片段（接點＝audio_pieces 第一段的結尾）"""
        j = C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['audio_pieces'][0]['frames'] / FPS
        return self.at(cl, j - 0.05), self.at(cl, j + 0.05), j

    def test_jump_recam_target_not_started(self):
        """甲在講但甲的相機 30 秒才開（畫面是全景）；刪 5～8 秒 → 以前換成甲的特寫 4 秒＝黑畫面 4 秒"""
        p = self.project('recam1', self.pod(a='B30.mp4', ao=-30.0, b='C60.mp4', bo=0.0, wide='W60.mp4', more=())); cl = self.cut(p, cuts=[(5.0, 8.0)])
        self.assertEqual(self.black(cl), 0, '換過去的機位還沒開機，變成黑畫面'); a, b, j = self.seam(p, cl)
        self.assertEqual((a['source'], b['source'], b['reason']), ('W60.mp4', 'C60.mp4', 'jump_cut_hide')); self.in_file(cl); self.handoff(p)

    def test_jump_recam_wide_in_gap(self):
        """乙在講（乙的特寫）、全景 20～26 秒沒在錄；刪 24.5～25.5 秒 → 換全景的話前半秒沒畫面，改換另一台特寫整段 4 秒（以前半秒甲、接著全景，連切兩刀）"""
        p = self.project('recam2', self.pod(a='B60.mp4', ao=0.0, b='C60.mp4', bo=0.0, more=MORE3[:1])); cl = self.cut(p, cuts=[(24.5, 25.5)])
        self.assertEqual(self.black(cl), 0); a, b, j = self.seam(p, cl); n = next(y - x for x, y, c in self.spans(cl) if c is b)
        self.assertEqual((a['source'], b['source'], b['reason']), ('C60.mp4', 'B60.mp4', 'jump_cut_hide')); self.assertGreaterEqual(n, 3.9, '換過去的那台要撐滿 4 秒')

    def test_jump_recam_same_camera_continuation(self):
        """接點兩側都是全景的續錄檔：續錄檔跟主檔是同一台，要換成特寫（以前當成「換到全景」＝什麼都沒換，跳格也沒標記）"""
        p = self.project('recam3', self.pod(a='B60.mp4', ao=0.0, b='C60.mp4', bo=0.0, more=MORE3[:1])); self.core(p, 'speaker_switch.py', '--no-cache')
        w = next((x, y) for x, y, c in self.spans(self.clips(p, 'cutlist.json')) if c['source'] == 'A2.mp4' and y - x >= 3)       # 一段夠長的全景續錄檔鏡頭，從中間刪 1 秒
        m = (w[0] + w[1]) / 2; cl = self.cut(p, cuts=[(m - 0.5, m + 0.5)]); a, b, j = self.seam(p, cl)
        mk = [x for x in C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['markers'] if x.get('kind') == 'jump_cut']
        self.assertTrue(a['source'] != b['source'] or mk, '接點兩側同一台又沒有標記：%s｜%s' % (a, b))

    # ---- 5. 手動把接點拖過機位檔尾／清單裡的片段超出素材 ----
    def test_drag_seam_past_file_end(self):
        """拖接點讓一段變長、超出它的來源檔：要擋下（一般專案沒有 cache_durations.json，以前等於沒檢查）"""
        p = self.project('drag', self.pod()); cl = self.cut(p)
        k = next(i for i, c in enumerate(cl[:-1]) if c['source'] == 'A1.mp4' and abs(c['in_s'] + c['frames'] / FPS - self.L['A1.mp4']) < 2 / FPS)      # 全景主檔錄到尾的那一段
        r = self.run_core(p, 'timeline_edit.py', '--roll', '--clip', str(cl[k]['id']), '--delta', '24'); res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertFalse(res.get('ok'), '接點拖過了機位檔尾：%s' % res); self.assertEqual(res.get('error'), C.msg('ex.194')); self.in_file(self.clips(p))
        r = self.run_core(p, 'timeline_edit.py', '--roll', '--clip', str(cl[k]['id']), '--delta', '-12'); self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1]).get('ok'), r.stdout)      # 往回拖照常可以

    def test_mp4_clip_past_source_end(self):
        """清單裡有一段超出素材結尾 1 秒（舊專案拖出來的）：整支 MP4 照樣做完，超出的部分是黑畫面並提醒（以前做到最後才報影格數不符）"""
        p = self.project('mp4over', self.pod()); cl = self.cut(p); f = os.path.join(p, 'speaker_switch', 'cutlist_final.json'); d = C.load_json(f)
        k = next(i for i, c in enumerate(cl[:-1]) if c['source'] == 'A1.mp4' and abs(c['in_s'] + c['frames'] / FPS - self.L['A1.mp4']) < 2 / FPS)
        d['clips'][k]['frames'] += 24; d['clips'][k + 1]['frames'] -= 24; d['clips'][k + 1]['in_s'] = round(d['clips'][k + 1]['in_s'] + 24 / FPS, 4); d['clips'][k + 1]['src_s'] = round(d['clips'][k + 1]['src_s'] + 24 / FPS, 4)
        C.save_json(f, d, ensure_ascii=False, indent=1); out = os.path.join(self.D, 'over.mp4')
        r = self.run_core(p, 'export_mp4.py', '--out', out); self.assertEqual(r.returncode, 0, r.stdout[-1200:] + r.stderr[-800:])
        n = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', out], capture_output=True, text=True).stdout.split()[0].strip(',')
        self.assertEqual(int(n), int(60 * FPS)); self.assertIn('A1.mp4', [l for l in r.stdout.splitlines() if l.startswith('⚠') and '黑畫面' in l][0])

    # ---- 6. OTIO：帶旋轉資訊的素材 ----
    def test_otio_rotated_source(self):
        """手機直拍（帶旋轉資訊）的機位：OTIO 以前讀幀率就當掉，連帶整個交棒步驟算失敗"""
        p = self.project('otio', self.pod(a='B60.mp4', ao=0.0, b='Crot.mp4', bo=0.0, wide='W60.mp4', more=()), targets=('premiere', 'otio')); self.cut(p)
        r = self.run_core(p, 'export_handoff.py'); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        o = [x for x in os.listdir(os.path.join(p, 'exports')) if x.endswith('.otio')]; self.assertEqual(len(o), 1)
        self.assertEqual(C.load_json(os.path.join(p, 'exports', o[0]))['OTIO_SCHEMA'], 'Timeline.1')


if __name__ == '__main__':
    unittest.main()
