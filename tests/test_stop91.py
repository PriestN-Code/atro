"""stop91：匯入辨識止血包的後端測試（需要 ffmpeg；對時段需要 numpy／scipy＝App 的 venv）。
python -I -X utf8 tests/test_stop91.py            （全部，約 1 分鐘）
python -I -X utf8 tests/test_stop91.py -k Suggest （只跑某一組）

Suggest：desktop/fixtures/stop91_fixture.sh 的陷阱資料夾 → 關鍵字不誤判、不支援／壞檔進 unsupported（不進 rows）、
         --files 只掃拖進來的檔（建議、建專案 media.only、短片素材庫 list_files）、短片素材庫照 media_map 排除「不使用」。
SyncFail：對不上也不停（77-甲）：結束碼 0、後備位置寫進 project.json、待確認列在 podcast.sync_unsure／步驟紀錄；四種決定（手動偏移／忽略／時間碼／位置是對的）照做後從清單拿掉；
         收音（automix 來源）對不上＝不混進去、手動偏移照寫；攝影機對不上＝先排一個位置標 guess、忽略＝自動化不用、手動偏移照寫；主混音對不上＝逐字稿不自動開始。"""
import json, os, shutil, subprocess, sys, tempfile, unittest, hashlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree
import common as C
PY = sys.executable; FF = C.load_tools().get('ffmpeg', 'ffmpeg'); SR = 48000
NP = os.path.join(ROOT, 'core', 'new_project.py')


def run(args, ok=True, **kw):
    r = subprocess.run([PY, '-I', '-X', 'utf8'] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT, **kw)
    if ok: assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def last_json(out): return json.loads(out.strip().splitlines()[-1])


def md5(p):
    with open(p, 'rb') as f: return hashlib.md5(f.read()).hexdigest()


class Suggest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='stop91_'); cls.D = os.path.join(cls.tmp, 'media')
        subprocess.run(['bash', os.path.join(ROOT, 'desktop', 'fixtures', 'stop91_fixture.sh'), cls.D], check=True, capture_output=True, env=dict(os.environ, FFMPEG=FF))
        cls.sg = last_json(run([NP, '--suggest', '--media', cls.D, '--mode', 'talk']).stdout)
        cls.by = {r['name']: r for r in cls.sg['rows']}

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def test_keywords_not_misjudged(self):
        B = self.by
        for n in ('Microphone 1.wav', 'SoundDevices_001.wav', 'iPad.wav'): self.assertEqual(B[n]['role'], 'speaker', '%s：%s' % (n, B[n]['reason']))   # 非麥克風關鍵字不誤判
        for n in ('A001_4K.mov', 'cam_right.mp4', 'night.mp4', 'finalist_interview.mp4'): self.assertIn(B[n]['role'], ('wide', 'close'), '%s：%s' % (n, B[n]['reason']))   # 4K／final／gh 不誤判
        self.assertNotIn('檔名含全景', B['A001_4K.mov']['reason']); self.assertNotIn('全景關鍵字', ' '.join(r['reason'] for r in self.sg['rows'] if r['role'] == 'wide'))
        self.assertEqual(B['output_final.mp4']['role'], 'unused'); self.assertEqual(B['intro.mp4']['role'], 'intro')

    def test_exclusions_are_visible(self):
        """被排除的判斷信心都 < excl_conf（0.9）→ 視窗標黃；有人聲的 USB 軌降到 0.5"""
        self.assertEqual(self.sg['excl_conf'], 0.9)
        usb = self.by['USB 1 Chat.wav']; self.assertEqual(usb['role'], 'unused'); self.assertAlmostEqual(usb['conf'], 0.5); self.assertIn('錄到聲音', usb['reason'])
        out = self.by['output_final.mp4']; self.assertLess(out['conf'], self.sg['excl_conf'])
        self.assertTrue([r for r in self.sg['rows'] if r['role'] == 'unused' and r['conf'] < self.sg['excl_conf']])

    def test_unsupported_listed(self):
        names = {u['name']: u for u in self.sg['unsupported']}
        self.assertEqual(set(names), {'shot.braw', 'clip.r3d', '360.insv', 'old.avi', 'broken.mp4'})
        for u in names.values(): self.assertTrue(u['what'] and u['hint'] and u['path'] and u['rel'])
        self.assertIn('ProRes', names['shot.braw']['hint']); self.assertIn('Insta360', names['360.insv']['what']); self.assertEqual(names['broken.mp4']['what'], '讀不到')
        self.assertFalse([r for r in self.sg['rows'] if r['name'] in names])            # 不進列表＝不能勾選

    def test_reel_mode_unsupported_and_only(self):
        sg = last_json(run([NP, '--suggest', '--media', self.D, '--mode', 'reel']).stdout)
        self.assertIn('shot.braw', {u['name'] for u in sg['unsupported']})
        self.assertNotIn('broken.mp4', {r['name'] for r in sg['rows']})

    def files_json(self, rels):
        f = os.path.join(self.tmp, 'files_%d.json' % len(os.listdir(self.tmp))); json.dump(rels, open(f, 'w', encoding='utf-8')); return f

    def test_files_only_suggest(self):
        f = self.files_json(['cam_right.mp4', 'Microphone 1.wav', 'shot.braw'])
        sg = last_json(run([NP, '--suggest', '--media', self.D, '--mode', 'talk', '--files', f]).stdout)
        self.assertEqual(sorted(r['name'] for r in sg['rows']), ['Microphone 1.wav', 'cam_right.mp4'])
        self.assertEqual([u['name'] for u in sg['unsupported']], ['shot.braw']); self.assertEqual(sg['only'], ['Microphone 1.wav', 'cam_right.mp4', 'shot.braw'] and sorted(['cam_right.mp4', 'Microphone 1.wav', 'shot.braw']))

    def make_project(self, rels, mode, items):
        f = self.files_json(rels); a = os.path.join(self.tmp, 'assign_%s_%d.json' % (mode, len(os.listdir(self.tmp)))); json.dump({'items': items, 'only': rels}, open(a, 'w', encoding='utf-8'))
        out = os.path.join(self.tmp, 'proj_%s_%d' % (mode, len(os.listdir(self.tmp)))); os.makedirs(out)
        j = last_json(run([NP, '--media', self.D, '--mode', mode, '--assign', a, '--files', f, '--dir', out]).stdout); return j['project'], j

    def test_files_only_talk_project(self):
        rels = ['cam_right.mp4', 'Microphone 1.wav']
        items = [{'rel': 'cam_right.mp4', 'role': 'wide', 'speaker': '', 'channel': None}, {'rel': 'Microphone 1.wav', 'role': 'speaker', 'speaker': '小明', 'channel': None}]
        p, j = self.make_project(rels, 'talk', items); spec = json.load(open(os.path.join(p, 'project.json'), encoding='utf-8'))
        self.assertEqual(sorted(spec['media']['only']), sorted(rels)); self.assertEqual(spec['podcast']['wide']['camera'], 'cam_right.mp4'); self.assertEqual([s['name'] for s in spec['podcast']['speakers']], ['小明'])
        # 重新掃描（沒給 --files）也只認那幾個檔：資料夾裡新增的檔不會出現在「確認之後新增」提醒裡
        shutil.copy(os.path.join(self.D, 'night.mp4'), os.path.join(self.D, 'night_new.mp4'))
        try:
            r = last_json(run([NP, '--project', p, '--rescan']).stdout); self.assertFalse([n for n in r['notes'] if 'night_new' in n], r['notes'])
            sg = last_json(run([NP, '--suggest', '--project', p]).stdout); self.assertEqual(sorted(r_['name'] for r_ in sg['rows']), ['Microphone 1.wav', 'cam_right.mp4'])
        finally: os.remove(os.path.join(self.D, 'night_new.mp4'))

    def test_reel_library_only_and_unused(self):
        import reel_data
        rels = ['cam_right.mp4', 'night.mp4', 'A001_4K.mov']
        items = [{'rel': 'cam_right.mp4', 'role': 'use', 'speaker': '', 'channel': None}, {'rel': 'night.mp4', 'role': 'unused', 'speaker': '', 'channel': None}, {'rel': 'A001_4K.mov', 'role': 'use', 'speaker': '', 'channel': None}]
        p, j = self.make_project(rels, 'reel', items); spec = C.load_spec(p)
        self.assertEqual(sorted(spec['media']['files']), ['A001_4K.mov', 'cam_right.mp4'])      # 「不使用」不收
        got = sorted(r for r, _a, _k in reel_data.list_files(spec)[0]); self.assertEqual(got, ['A001_4K.mov', 'cam_right.mp4'])   # 素材庫：只有拖進來的檔、再扣掉「不使用」（資料夾裡其他檔不列）
        # L9：整個資料夾匯入（沒有 only）＋確認視窗標不使用 → 素材庫照排除
        items2 = [{'rel': n, 'role': 'unused' if n in ('night.mp4', 'output_final.mp4') else 'use', 'speaker': '', 'channel': None} for n in sorted(os.listdir(self.D)) if n.endswith(('.mp4', '.mov'))]
        a = os.path.join(self.tmp, 'assign_full.json'); json.dump({'items': items2}, open(a, 'w', encoding='utf-8')); out = os.path.join(self.tmp, 'proj_full'); os.makedirs(out)
        p2 = last_json(run([NP, '--media', self.D, '--mode', 'reel', '--assign', a, '--dir', out]).stdout)['project']
        got2 = {r for r, _a, _k in reel_data.list_files(C.load_spec(p2))[0]}
        self.assertNotIn('night.mp4', got2); self.assertNotIn('output_final.mp4', got2); self.assertIn('cam_right.mp4', got2)
        self.assertNotIn('shot.braw', got2)                                                  # 不支援的檔本來就不在素材庫


# ---------------- 對時失敗 ----------------
def need_np():
    try: import numpy, scipy; return True
    except Exception: return False


@pubtree.skip_if_missing('tests/test_automix.py')      # 這組借 test_automix 當函式庫；公開樹沒有它
@unittest.skipUnless(need_np(), '需要 numpy／scipy（App 的 venv）')
class SyncFail(unittest.TestCase):
    DUR = 72.0

    @classmethod
    def setUpClass(cls):
        import test_automix as TA
        cls.TA = TA; cls.tmp = tempfile.mkdtemp(prefix='stop91s_'); cls.md = os.path.join(cls.tmp, 'media'); os.makedirs(cls.md)
        (a, _), (b, _) = TA.voice(cls.DUR, 120, 5, TA.tile(TA.SCRIPT2[0], 2)), TA.voice(cls.DUR, 210, 6, TA.tile(TA.SCRIPT2[1], 2))
        cls.a, cls.b = a, b
        TA.wav(os.path.join(cls.md, 'A.wav'), a); TA.wav(os.path.join(cls.md, 'B.wav'), b[:int((cls.DUR - 5) * SR)])               # 各自乾淨的麥（沒有彼此的漏音）：B 跟 A 的包絡不相關 → 收音對時對不上
        m, _ = TA.mics([a, b], bleed_db=-18.0); TA.wav(os.path.join(cls.md, 'A_bleed.wav'), m[0]); TA.wav(os.path.join(cls.md, 'B_bleed.wav'), m[1][:int((cls.DUR - 5) * SR)])
        TA.wav(os.path.join(cls.md, 'main.wav'), (a + b) * 0.7)                                          # 主混音＝兩人相加：跟分軌對得上
        subprocess.run([FF, '-v', 'error', '-y', '-nostdin', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=24:d=%d' % cls.DUR, '-f', 'lavfi', '-i', 'anoisesrc=d=%d:c=white:a=0.3:seed=7' % cls.DUR,
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(cls.md, 'noise_cam.mp4')], check=True, capture_output=True)   # 攝影機現場音＝白噪音：跟錄音對不上

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def project(self, name, speakers, wide='', main=None):
        TA = self.TA; p = os.path.join(self.tmp, name); os.makedirs(os.path.join(p, 'talk'), exist_ok=True)
        s = json.loads(json.dumps(TA.DEMO)); s['media'] = {'dir': self.md, 'glob': '*.mp4'}
        s['podcast'] = {'speakers': speakers, 'wide': {'camera': wide, 'offset_s': 0.0}, 'cameras': [], 'main_audio': main or {'file': '', 'auto': True, 'automix': {'strength': '標準'}}}
        s.setdefault('audio', {})['target_lufs'] = -24; s['mode'] = '訪談'
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False, indent=1); C.save_json(os.path.join(p, 'logic.json'), {'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, ensure_ascii=False, indent=1); return p

    def sync(self, p, ok=None): return run([os.path.join(ROOT, 'core', 'av_sync.py'), '--project', p, '--write'], ok=False if ok is None else ok)

    def fix(self, p, fixes):
        pj = os.path.join(p, 'project.json'); P = C.load_json(pj); P['podcast'].setdefault('sync_fix', {}).update(fixes); C.save_json(pj, P, ensure_ascii=False, indent=1)

    # ---- 收音（自動混音來源）----
    def src_project(self, name): return self.project(name, [{'name': 'A', 'audio': {'file': os.path.join(self.md, 'A.wav')}, 'camera': ''}, {'name': 'B', 'audio': {'file': os.path.join(self.md, 'B.wav')}, 'camera': ''}])

    def unsure(self, p): return C.load_json(os.path.join(p, 'project.json'))['podcast'].get('sync_unsure')

    def test_source_goes_on_then_ignore_and_offset(self):
        p = self.src_project('src1'); pj = os.path.join(p, 'project.json')
        r = self.sync(p, True); self.assertIn('⚠ 未確認對齊', r.stdout); self.assertFalse(os.path.exists(os.path.join(p, 'run_logs', 'sync.need.json')))
        u = self.unsure(p); self.assertEqual(list(u), ['src:B']); self.assertEqual((u['src:B']['why'], u['src:B']['level'], u['src:B']['confirmed']), ('no_overlap', 'none', False)); self.assertIn('B.wav', u['src:B']['file'])
        P = C.load_json(pj); self.assertEqual(P['podcast']['main_audio']['clock']['skip'], ['B']); self.assertNotIn('offset_s', P['podcast']['speakers'][1]['audio'])
        j = C.load_json(os.path.join(p, 'talk', 'automix.json')); self.assertEqual([x['speaker'] for x in j['sources']], ['A'])            # 只有 A 參與混音
        # 忽略 → 不再列待確認；一樣不混進去
        self.fix(p, {'src:B': {'mode': 'ignore'}}); r = self.sync(p, True); self.assertIn('忽略', r.stdout); self.assertIsNone(self.unsure(p)); self.assertEqual(C.load_json(pj)['podcast']['main_audio']['clock']['skip'], ['B'])
        # 手動偏移 → 照寫
        self.fix(p, {'src:B': {'mode': 'offset', 'offset_s': -1.5}}); self.sync(p, True); self.assertIsNone(self.unsure(p))
        P2 = C.load_json(pj); self.assertAlmostEqual(P2['podcast']['speakers'][1]['audio']['offset_s'], -1.5, places=3); self.assertEqual(P2['podcast']['main_audio']['clock']['skip'], [])

    def test_reliable_source_unaffected(self):
        p = self.project('src_ok', [{'name': 'A', 'audio': {'file': os.path.join(self.md, 'A_bleed.wav')}, 'camera': ''}, {'name': 'B', 'audio': {'file': os.path.join(self.md, 'B_bleed.wav')}, 'camera': ''}])
        r = self.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:]); self.assertFalse(os.path.exists(os.path.join(p, 'run_logs', 'sync.need.json')))

    # ---- 攝影機 ----
    def cam_project(self, name):
        return self.project(name, [{'name': 'A', 'audio': {'file': os.path.join(self.md, 'A.wav')}, 'camera': ''}, {'name': 'B', 'audio': {'file': os.path.join(self.md, 'B.wav')}, 'camera': ''}], wide='noise_cam.mp4', main={'file': os.path.join(self.md, 'main.wav')})

    def test_camera_goes_on_then_choices(self):
        p = self.cam_project('cam1'); pj = os.path.join(p, 'project.json'); W = lambda: C.load_json(pj)['podcast']['wide']
        self.sync(p, True); u = self.unsure(p); self.assertEqual(list(u), ['wide']); self.assertEqual((u['wide']['file'], u['wide']['why'], u['wide']['by'], u['wide']['level'], u['wide']['offset_s']), ('noise_cam.mp4', 'no_overlap', 'head', 'none', 0.0))
        self.assertEqual((W()['offset_s'], W()['sync_src']), (0.0, 'guess')); self.assertTrue(C.cam_unsure(C.load_json(pj)['podcast'], 'noise_cam.mp4')); self.assertFalse(C.cam_unsure(C.load_json(pj)['podcast'], 'x.mp4'))
        # 選「時間碼」但沒有可用的時間碼 → 還是待確認，寫明原因
        self.fix(p, {'wide': {'mode': 'tc'}}); self.sync(p, True); self.assertEqual(self.unsure(p)['wide']['why'], 'tc_unsynced')
        # 忽略 → 清單拿掉，但自動切機位仍然不用
        self.fix(p, {'wide': {'mode': 'ignore'}}); r = self.sync(p, True); self.assertIn('忽略這一軌', r.stdout); self.assertIsNone(self.unsure(p)); self.assertTrue(C.cam_unsure(C.load_json(pj)['podcast'], 'noise_cam.mp4'))
        # 位置是對的／手動偏移 → 照用、不再是猜的
        for fx, o in (({'mode': 'accept', 'offset_s': 0.0}, 0.0), ({'mode': 'offset', 'offset_s': 0.75}, 0.75)):
            self.fix(p, {'wide': fx}); self.sync(p, True); self.assertIsNone(self.unsure(p)); self.assertAlmostEqual(W()['offset_s'], o, places=3); self.assertNotIn('sync_src', W()); self.assertFalse(C.cam_unsure(C.load_json(pj)['podcast'], 'noise_cam.mp4'))
        self.assertAlmostEqual(C.load_json(pj)['podcast']['start_s'], -0.75, places=3)     # 攝影機比錄音機晚 0.75 秒開 → 時間軸 0＝錄音機…（規則：start_s＝−max(0, 偏移)）

    def test_all_ignored_stays_gone(self):   # 全部不使用：收音、攝影機、讀不了的檔一次送出，重跑兩次都不再列待確認
        open(os.path.join(self.md, 'broken.mp4'), 'wb').close()
        p = self.project('allign', [{'name': 'A', 'audio': {'file': os.path.join(self.md, 'A.wav')}, 'camera': 'broken.mp4'}, {'name': 'B', 'audio': {'file': os.path.join(self.md, 'B.wav')}, 'camera': ''}], wide='noise_cam.mp4')
        run([os.path.join(ROOT, 'core', 'run_pipeline.py'), '--project', p, '--group', 'video']); u = self.unsure(p); self.assertEqual(sorted(u), ['A', 'src:B', 'wide']); self.assertEqual(u['A']['why'], 'unreadable')
        self.request(p, {k: {'mode': 'ignore'} for k in u}); self.assertIsNone(self.unsure(p)); self.sync(p, True); self.assertIsNone(self.unsure(p))

    def test_camera_auto_tc_when_trusted(self):
        """有可信時碼（兩台聲音對得上的機位 TC 一致）→ 聲音對不上的機位自動用 TC 推的偏移，標黃請使用者看一眼（切機位照用）"""
        md = self.md; mk = lambda name, tc, src: subprocess.run([FF, '-v', 'error', '-y', '-nostdin', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=24:d=%d' % self.DUR, '-i', src, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                                                                  '-c:a', 'aac', '-shortest', '-timecode', tc, os.path.join(md, name)], check=True, capture_output=True)
        mk('tc1.mp4', '01:00:00:00', os.path.join(md, 'main.wav')); mk('tc2.mp4', '01:00:00:00', os.path.join(md, 'main.wav'))
        subprocess.run([FF, '-v', 'error', '-y', '-nostdin', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=24:d=%d' % self.DUR, '-f', 'lavfi', '-i', 'anoisesrc=d=%d:c=white:a=0.3:seed=7' % self.DUR, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-shortest', '-timecode', '01:00:03:00', os.path.join(md, 'tc_noise.mp4')], check=True, capture_output=True)
        p = self.project('camtc', [{'name': 'A', 'audio': {'file': os.path.join(md, 'A.wav')}, 'camera': 'tc1.mp4'}, {'name': 'B', 'audio': {'file': os.path.join(md, 'B.wav')}, 'camera': 'tc2.mp4'}], wide='tc_noise.mp4', main={'file': os.path.join(md, 'main.wav')})
        r = self.sync(p, True); self.assertIn('⚠ 用時碼對齊（聲音對不上）', r.stdout); self.assertFalse(os.path.exists(os.path.join(p, 'run_logs', 'sync.need.json')))
        self.assertAlmostEqual(C.load_json(os.path.join(p, 'project.json'))['podcast']['wide']['offset_s'], -3.0, places=2)
        u = self.unsure(p)['wide']; self.assertEqual((u['level'], u['by'], u['why']), ('mid', 'tc', 'no_overlap')); self.assertFalse(C.cam_unsure(C.load_json(os.path.join(p, 'project.json'))['podcast'], 'tc_noise.mp4'))
        rp = os.path.join(ROOT, 'core', 'run_pipeline.py'); run([rp, '--project', p, '--only', 'sync']); rec = C.load_json(os.path.join(p, 'run_state.json'))['steps']['sync']
        self.assertEqual(rec['state'], 'done'); self.assertTrue(rec['notice'] and '用時碼對齊' in rec['notice'][0])

    # ---- 流程（run_pipeline）：不停、待確認掛在步驟紀錄、sync_fix 請求、主混音對不上時的逐字稿 ----
    def state(self, p): return C.load_json(os.path.join(p, 'run_state.json'))

    def request(self, p, fixes):
        req = os.path.join(self.tmp, 'req_%s.json' % os.path.basename(p)); C.save_json(req, {'project': p, 'action': 'sync_fix', 'fixes': fixes}); return run([os.path.join(ROOT, 'core', 'run_pipeline.py'), '--request', req])

    def test_video_group_goes_on(self):   # 「對齊＋切機位」群組裡有對不上的：照樣跑完；決定後只重算受影響的步驟，不碰逐字稿
        p = self.src_project('pipevid'); run([os.path.join(ROOT, 'core', 'run_pipeline.py'), '--project', p, '--group', 'video']); st = self.state(p)
        self.assertEqual(st['steps']['sync']['state'], 'done'); self.assertEqual(list(st['steps']['sync']['sync_unsure']), ['src:B']); self.assertIn('cam_check', st['steps']); self.assertNotIn('need_ctx', st)
        r = self.request(p, {'src:B': {'mode': 'ignore'}, 'bad': {'mode': 'nope'}, 'x': {'mode': 'offset', 'offset_s': 'abc'}, 'wide': {'mode': 'accept'}}); self.assertIn('已記下對時決定：src:B＝ignore', r.stdout)
        st = self.state(p); self.assertEqual(st['steps']['sync']['state'], 'done', r.stdout[-800:]); self.assertNotIn('sync_unsure', st['steps']['sync']); self.assertNotIn('transcript', st['steps'])
        self.assertEqual(list(C.load_json(os.path.join(p, 'project.json'))['podcast']['sync_fix']), ['src:B'])      # 不合格的決定（含清單裡沒有的 accept）不記

    def test_main_mismatch_holds_transcript(self):
        """主混音是別場的聲音：不停、攝影機改跟各人的麥克風對；自動流程不開始逐字稿並寫原因；單獨按逐字稿不擋"""
        md = self.md; TA = self.TA; TA.wav(os.path.join(md, 'other.wav'), TA.voice(self.DUR, 160, 77, TA.tile(TA.SCRIPT2[0][::-1], 2))[0])
        subprocess.run([FF, '-v', 'error', '-y', '-nostdin', '-f', 'lavfi', '-i', 'color=c=blue:s=320x180:r=24:d=%d' % self.DUR, '-i', os.path.join(md, 'main.wav'), '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(md, 'cam_ok.mp4')], check=True, capture_output=True)
        p = self.project('mm', [{'name': n, 'audio': {'file': os.path.join(md, n + '.wav')}, 'camera': ''} for n in 'AB'], wide='cam_ok.mp4', main={'file': os.path.join(md, 'other.wav')}); rp = os.path.join(ROOT, 'core', 'run_pipeline.py')
        run([rp, '--project', p, '--group', 'analyze']); st = self.state(p)['steps']; u = st['sync']['sync_unsure']
        self.assertEqual(u['main_audio']['why'], 'main_mismatch'); self.assertNotIn('wide', u); self.assertEqual((st['transcript']['state'], st['captions']['state']), ('pending', 'pending')); self.assertIn('主混音', st['transcript']['note']); self.assertEqual(st['cam_check']['state'], 'done')
        self.assertAlmostEqual(C.load_json(os.path.join(p, 'project.json'))['podcast']['wide']['offset_s'], 0.0, delta=0.06)
        ask = lambda *a: subprocess.run([PY, '-I', '-X', 'utf8', '-c', "import sys; sys.path.insert(0, sys.argv.pop(1)); import run_pipeline as R; print('擋' if R.tx_hold({'id': 'transcript'}, [{'id': 'sync'}, {'id': 'transcript'}], {}) else '跑')", os.path.join(ROOT, 'core'), '--project', p] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
        for a, want in (((), '擋'), (('--group', 'full'), '擋'), (('--queue', 'align,transcript'), '擋'), (('--only', 'transcript'), '跑')): r = ask(*a); self.assertEqual(r.stdout.strip().splitlines()[-1:], [want], (a, r.stderr[-600:]))
        self.request(p, {'main_audio': {'mode': 'ignore'}}); self.assertNotIn('sync_unsure', self.state(p)['steps']['sync'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
