# -*- coding: utf-8 -*-
"""H2 訪談〔交給影片剪輯〕→「正片」子專案（common.family_handoff；knowledge/設計_專案與子專案_2026-12-04.md §4.2）。
夾具：test_family 的訪談母專案，換成「主混音＝單聲道雜訊、主混音自己有偏移 0.3 秒」、camA 有一個續錄檔 camA2.mp4（podcast.cameras role more）、
剪輯清單 5 段（前 3 段聲音連續、中間剪掉 1 秒、後 2 段連續）。
  1. 交棒：輸出規格照訪談（1280×720／30）、片段數、入出點 6 位小數、續錄段帶過去
  2. 出片：每一段聲音在主混音上的位置差 < 1 毫秒；聲音連續的接點沒有微淡化（不掉音量）、真的剪掉的接點才有
  3. 交棒檔：主混音片段照聲音連續的段落併成一個（Premiere XML／FCPXML），入點用沒收格線的錄音機秒
  4. 重交：備份後蓋掉（完整 專案檔/ 備份可還原）、另開一個；auto 模式已經交過＝報錯要人選；確認框資料
  5. 從正片挑句子（主混音自己有偏移）：挑到的就是那幾個字的位置（F3 讀碼疑慮）
  6. 原音分批處理（H2b voice_prerender）跟一張圖做完逐樣本相同
執行：~/venvs/editdesk/bin/python -I tests/test_tofree.py（要 ffmpeg、numpy、Pillow）"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest, wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common as C
from test_family import HAS, core, last, make_media, make_parent, rj, sh, tree, wj
if HAS:
    import numpy as np
    from test_family import FF
    import reel_audio as RA

SR = 48000
MOFF = 0.3                                   # 主混音時間＝錄音機時間＋0.3
CLIPS = [  # (來源, 素材偏移, 錄音機起, 錄音機迄)
    ('camA.mp4', 1.0, 0.5, 3.0), ('wide.mp4', 0.5, 3.0, 5.0), ('camA2.mp4', -5.0, 5.0, 6.0),
    ('camB.mp4', 0.75, 7.0, 9.0), ('camA.mp4', 1.0, 9.0, 10.5)]


def build(d, media):
    make_parent(d, media)
    sh([FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=0x804020:s=640x360:r=30:d=6', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(media, 'camA2.mp4')])
    x = (np.random.RandomState(11).standard_normal(13 * SR) * 3000).astype(np.int16)
    with wave.open(os.path.join(media, 'MIX.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(x.tobytes())
    spec = rj(d, 'project.json')
    spec['podcast']['main_audio'] = {'file': os.path.join(media, 'MIX.wav').replace('\\', '/'), 'offset_s': MOFF}
    spec['podcast']['cameras'] = [{'file': 'camA2.mp4', 'role': 'more', 'of': 'camA.mp4', 'offset_s': -5.0}]
    ya = (np.random.RandomState(21).standard_normal(13 * SR) * 2000).astype(np.int16)        # 甲的收音：單聲道、比錄音機晚 0.2 秒開始（offset_s）
    with wave.open(os.path.join(media, 'A.wav'), 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(ya.tobytes())
    yb = (np.random.RandomState(22).standard_normal((13 * SR, 2)) * 2000).astype(np.int16)    # 乙的收音：立體聲檔的右聲道
    with wave.open(os.path.join(media, 'B.wav'), 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(yb.tobytes())
    spec['podcast']['speakers'][0]['audio'] = {'file': os.path.join(media, 'A.wav').replace('\\', '/'), 'offset_s': 0.2}
    spec['podcast']['speakers'][1]['audio'] = {'file': os.path.join(media, 'B.wav').replace('\\', '/'), 'channel': 1}
    wj(spec, d, 'project.json')
    clips = [{'id': i, 'source': f, 'in_s': round(r0 + off, 4), 'src_s': r0, 'frames': int(round((r1 - r0) * 30)), 'camera': f[:4]} for i, (f, off, r0, r1) in enumerate(CLIPS, 1)]
    wj({'version': 1, 'start_s': 0.5, 'clips': clips, 'markers': [{'t': 1.0}], 'audio_pieces': [{'src_s': 0.5, 'frames': 165}, {'src_s': 7.0, 'frames': 105}]},
       d, 'speaker_switch', 'cutlist_final.json')
    S = lambda who, a, b, t: {'s': a, 'e': b, 't': t, 'speaker': who, 'w': [[round(a + k * (b - a) / len(t), 3), round(a + (k + 1) * (b - a) / len(t), 3), ch] for k, ch in enumerate(t)]}
    wj([S('甲', 1.0, 2.0, '第一句話'), S('甲', 9.2, 10.0, '最後一句')], d, 'talk', 'transcript_甲.json'); wj([S('乙', 7.2, 8.4, '中間這句')], d, 'talk', 'transcript_乙.json')
    return x.astype(float), ya.astype(float), yb[:, 1].astype(float)


def pcm(path):
    raw = subprocess.run([FF, '-v', 'error', '-i', path, '-map', '0:a:0', '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(float)


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='handoff_'))
        cls.media = os.path.join(cls.tmp, '素材'); make_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_交棒訪談'); cls.mix, cls.ya, cls.yb = build(cls.root, cls.media)
        cls.res = last(core('new_project.py', '--family-handoff', '--project', cls.root))
        cls.child = os.path.normpath(cls.res['project'])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def story(self, p=None): return rj(p or self.child, '專案檔', 'story.json')['story']

    def test_1_handoff(self):
        self.assertEqual(os.path.basename(self.child), '正片')
        pj = rj(self.child, 'project.json'); o = pj['output']
        self.assertEqual((o['width'], o['height'], o['fps_num'], o.get('fps_den', 1)), (1280, 720, 30, 1))
        st = self.story()
        self.assertEqual([s['source'] for s in st], [c[0] for c in CLIPS])
        for s, (f, off, r0, r1) in zip(st, CLIPS):
            self.assertAlmostEqual(s['in_s'], r0 + off, places=6); self.assertAlmostEqual(s['out_s'] - s['in_s'], r1 - r0, places=6)
        self.assertEqual(pj['parent']['from'], 'talk'); self.assertNotIn('range', pj['parent'])
        self.assertEqual(C.family_list(self.root)['members'][0]['main'], True)
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs'))
        self.assertEqual(len(d['story']), 5)

    def test_2_render_audio(self):
        wj({'audio': {'loudnorm': False}}, self.child, '專案檔', 'settings.json')
        r = last(core('reel_render.py', '--project', self.child, env={'EDITDESK_REEL_ENC': 'cpu'}))
        self.assertTrue(r['ok'], r)
        out = pcm(r['file']); at = 0.0
        ref = np.concatenate([self.mix[int(round((r0 + MOFF) * SR)):int(round((r1 + MOFF) * SR))] for _, _, r0, r1 in CLIPS])
        for f, off, r0, r1 in CLIPS:                                    # 每段中間取 0.3 秒，在主混音上 ±50 ms 找
            L, pad = int(0.3 * SR), SR // 20; i = int(round((at + (r1 - r0) / 2) * SR)) - L // 2
            j = int(round((r0 + MOFF + (r1 - r0) / 2) * SR)) - L // 2
            lag = int(np.argmax(np.correlate(self.mix[j - pad:j + L + pad], out[i:i + L], 'valid'))) - pad
            self.assertLess(abs(lag) / SR, 0.001, '%s 差 %.2f ms' % (f, lag / SR * 1000))
            at += r1 - r0
        def ratio(t, h):
            a, b = int(round((t - h) * SR)), int(round((t + h) * SR))
            return float(np.sqrt(np.mean(out[a:b] ** 2)) / np.sqrt(np.mean(ref[a:b] ** 2)))
        def dip(t): return ratio(t, 0.005) / ratio(t, 0.1)               # 接點前後 ±5 ms 的能量，跟前後 ±100 ms 比（單聲道升立體聲再降回來的 -3 dB 不算）
        for t in (2.5, 4.5, 7.5):                                       # 機位切換、聲音連續：不掉
            self.assertGreater(dip(t), 0.9, '連續接點 %.1f 秒掉音量 %.2f' % (t, dip(t)))
        self.assertLess(dip(5.5), 0.85, '剪掉的接點應有微淡化')          # 真的剪掉：照舊兩邊 8 ms 微淡化

    def test_3_xml_merged(self):
        r = last(core('reel_xml.py', '--project', self.child))
        self.assertTrue(r['ok'], r)
        ex = os.path.join(self.child, 'exports')
        pr = open([os.path.join(ex, f) for f in os.listdir(ex) if f.endswith('_premiere.xml')][0], encoding='utf-8').read()
        mm = re.findall(r'<clipitem id="mm1-\d+">.*?<start>(\d+)</start><end>(\d+)</end><in>(\d+)</in><out>(\d+)</out>', pr)
        self.assertEqual(len(mm), 2, mm)                                # 兩段連續聲音＝兩個主混音片段
        self.assertEqual([(int(a), int(b), int(i), int(o)) for a, b, i, o in mm], [(0, 165, 24, 189), (165, 270, 219, 324)])
        fc = open([os.path.join(ex, f) for f in os.listdir(ex) if f.endswith('.fcpxml')][0], encoding='utf-8').read()
        lanes = re.findall(r'<asset-clip [^>]*lane="-1"[^>]*start="([^"]+)" duration="([^"]+)"', fc)
        self.assertEqual(len(lanes), 2, lanes)
        ids = [C.spk_id(x) for x in C.load_spec(self.root)['podcast']['speakers']]       # H2c：每位講話者一條（停用＝預設靜音），跟主混音同樣併段；錄音機秒＝主混音秒 − 0.3
        sk = re.findall(r'<clipitem id="sk(\d)-\d+"><name>([^<]+)</name><enabled>(\w+)</enabled>.*?<start>(\d+)</start><end>(\d+)</end><in>(\d+)</in><out>(\d+)</out>', pr)
        self.assertEqual([(int(q), nm, en) for q, nm, en, *_ in sk], [(1, '甲', 'FALSE'), (1, '甲', 'FALSE'), (2, '乙', 'FALSE'), (2, '乙', 'FALSE')])
        self.assertEqual([tuple(int(v) for v in x[3:]) for x in sk[:2]], [(0, 165, 15, 180), (165, 270, 210, 315)])
        self.assertEqual(len(re.findall(r'lane="-2"[^>]*enabled="0" audioRole="dialogue\.甲"', fc)), 2)
        self.assertEqual(len(re.findall(r'lane="-3"[^>]*enabled="0" audioRole="dialogue\.乙"', fc)), 2)

    def test_4_rehandoff(self):
        hand = C.family_create(self.root, name='手動橫式', source='talk')     # 自己從選單新增的子專案不算交棒，重交不會蓋到它
        info = last(core('new_project.py', '--family-handoff', '--info', '--project', self.root)); shutil.rmtree(hand['project'])
        self.assertEqual((info['clips'], info['markers'], info['width'], info['changed']), (5, 1, 1280, False))
        self.assertEqual([t['folder'] for t in info['targets']], ['正片'])
        r = core('new_project.py', '--family-handoff', '--project', self.root, ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn('正片', last(r)['error'])
        cf = os.path.join(self.child, '專案檔')
        wj({'cards': [{'id': 'c1', 'text': '片頭'}]}, cf, 'cards.json'); wj({'music': []}, cf, 'music.json')
        doc = rj(cf, 'story.json'); doc['story'] = doc['story'][:2]; wj(doc, cf, 'story.json')
        fin = rj(self.root, 'speaker_switch', 'cutlist_final.json'); fin['clips'] = fin['clips'][:4]; wj(fin, self.root, 'speaker_switch', 'cutlist_final.json')
        self.assertTrue(C.family_handoff_info(self.root)['changed'])     # 訪談交出去之後又改
        before = tree(cf)
        r = last(core('new_project.py', '--family-handoff', '--mode', 'replace', '--project', self.root))
        self.assertTrue(r['replaced']); self.assertEqual(os.path.normpath(r['project']), self.child)
        self.assertEqual(len(self.story()), 4); self.assertFalse(os.path.exists(os.path.join(cf, 'cards.json')))
        bk = os.path.join(self.child, '.autosave', r['backup'])
        self.assertTrue(r['backup'].endswith('_m'))
        self.assertEqual(tree(os.path.join(bk, '專案檔')), before)     # 完整的 專案檔/（字卡、音樂都在）
        self.assertTrue(os.path.exists(os.path.join(bk, 'project.json')))
        self.assertFalse(C.family_handoff_info(self.root)['changed'])
        n = last(core('new_project.py', '--family-handoff', '--mode', 'new', '--project', self.root))
        self.assertEqual(n['folder'], '正片 2'); self.assertEqual(len(self.story()), 4)
        shutil.rmtree(n['project'])
        self.restore_cutlist()
        last(core('new_project.py', '--family-handoff', '--mode', 'replace', '--project', self.root))

    def restore_cutlist(self):
        clips = [{'id': i, 'source': f, 'in_s': round(r0 + off, 4), 'src_s': r0, 'frames': int(round((r1 - r0) * 30)), 'camera': f[:4]} for i, (f, off, r0, r1) in enumerate(CLIPS, 1)]
        doc = rj(self.root, 'speaker_switch', 'cutlist_final.json'); doc['clips'] = clips; wj(doc, self.root, 'speaker_switch', 'cutlist_final.json')

    def test_5_pick_from_main_cut(self):
        w = [[a, b, '乙'] for a, b, _ in rj(self.root, 'talk', 'transcript_乙.json')[0]['w']]
        r = C.family_create(self.root, name='金句', picks=w)
        try:
            self.assertEqual(r['from'], '正片')
            pj = rj(r['project'], 'project.json'); lo, hi = pj['parent']['range'][0]
            self.assertAlmostEqual(lo, 7.2 - 0.12, delta=0.002); self.assertAlmostEqual(hi, 8.4 + 0.2, delta=0.002)
            s = self.story(r['project'])[0]
            self.assertEqual(s['source'], 'camB.mp4'); self.assertAlmostEqual(s['in_s'], 7.08 + 0.75, delta=6e-4)
        finally: shutil.rmtree(r['project'], ignore_errors=True)

    def test_6_prerender_equal(self):
        td = tempfile.mkdtemp(dir=self.tmp)
        src = os.path.join(td, 'src.wav'); n = 3 * SR
        y = (np.random.RandomState(3).standard_normal((n, 2)) * 4000).astype(np.int16)
        with wave.open(src, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(y.tobytes())
        story = [{'id': 's%d' % k, 'in_s': 0, 'out_s': 0.25, 'gain_db': (k % 3) - 1, 'fade_in': 0.05 if k == 4 else 0} for k in range(12)]
        story[6]['audio_fx'] = {'on': True}
        bounds = [(k * 0.25, (k + 1) * 0.25) for k in range(12)]; joins = {3, 9}
        vf, used = RA._voice_chain(story, bounds, n, SR, 0, 'o', joins)
        one = os.path.join(td, 'one.wav')
        sh([FF, '-v', 'error', '-y', '-i', src, '-filter_complex', vf, '-map', '[o]', '-c:a', 'pcm_f32le', one])
        two = RA.voice_prerender(FF, src, story, bounds, 3.0, SR, os.path.join(td, 'two.wav'), joins, batch=4)
        self.assertTrue(two)
        a = np.frombuffer(open(one, 'rb').read()[-n * 8:], np.float32); b = np.frombuffer(open(two, 'rb').read()[-n * 8:], np.float32)
        self.assertEqual(len(RA._voice_parts(story, bounds, n, SR, joins)), 10)
        self.assertLess(float(np.max(np.abs(a - b))), 1e-6)
        self.assertIsNone(RA.voice_prerender(FF, src, story, bounds, 3.0, SR, os.path.join(td, 'x.wav'), joins, batch=40))

    def test_7_voice_wav_batched(self):
        spec = C.load_spec(self.child); mm = RA.main_mix(spec, self.child)
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs')); media = {m['id']: m for m in d['media']}
        st = self.story(); tot = sum(s['out_s'] - s['in_s'] for s in st); td = tempfile.mkdtemp(dir=self.tmp)
        tools = C.load_tools(); ff, fp = tools['ffmpeg'], tools.get('ffprobe', 'ffprobe'); w = {}
        for k, bt in (('one', 40), ('two', 2)):
            info = {}; f = os.path.join(td, k + '.wav')
            self.assertIsNone(RA._voice_wav(st, media, tot, 30.0, SR, ff, fp, f, mm=mm, batch=bt, info=info))
            self.assertEqual(info['joins'], {1, 2, 4}); w[k] = pcm(f)
        self.assertEqual(len(w['one']), len(w['two'])); self.assertLess(float(np.max(np.abs(w['one'] - w['two']))), 1.0)
        r = RA.loudness(st, None, {'audio': {'loudnorm': False}}, list(media.values()), tot, proj=self.child, spec=spec)
        self.assertTrue(r['ok'], r)

    def test_8_speaker_stems(self):
        spec = C.load_spec(self.root); ids = [C.spk_id(x) for x in spec['podcast']['speakers']]
        self.assertEqual(sorted(self.res['stems']), sorted(ids))                     # 交棒時產好了
        for i in ids: self.assertTrue(os.path.exists(os.path.join(self.root, 'talk', i + '.wav')))
        spec['podcast']['speakers'][0]['name'] = '甲改名'; self.assertEqual(C.spk_id(spec['podcast']['speakers'][0]), ids[0])   # 改名不影響代號
        cf = os.path.join(self.child, '專案檔')
        wj({'audio': {'loudnorm': False}, 'tracks': {'main': {'mute': True}, 'spk:' + ids[0]: {'mute': False}, 'spk:' + ids[1]: {'mute': False, 'gain_db': -6}}}, cf, 'settings.json')
        try:
            r = last(core('reel_render.py', '--project', self.child, env={'EDITDESK_REEL_ENC': 'cpu'}))
            self.assertTrue(r['ok'], r); out = pcm(r['file']); at = 0.0
            a_ = self.ya[int(0.2 * SR):]                                               # 甲：錄音機秒 t ＝ 檔案秒 t+0.2
            for f, off, r0, r1 in CLIPS:                                               # 每段中間 0.3 秒：成片≈(甲＋乙·0.5)/2（單聲道升降），找甲、乙各自的位置
                L, pad = int(0.3 * SR), SR // 20; i = int(round((at + (r1 - r0) / 2) * SR)) - L // 2; j = int(round((r0 + (r1 - r0) / 2) * SR)) - L // 2
                for ref, nm in ((a_, '甲'), (self.yb, '乙')):
                    c = np.correlate(ref[j - pad:j + L + pad], out[i:i + L], 'valid'); lag = int(np.argmax(c)) - pad
                    self.assertLess(abs(lag) / SR, 0.001, '%s %s 差 %.2f ms' % (f, nm, lag / SR * 1000))
                at += r1 - r0
            X = np.stack([a_[int(1.5 * SR):int(2.5 * SR)], self.yb[int(1.5 * SR):int(2.5 * SR)]], 1)   # 成片第 1～2 秒＝錄音機 1.5～2.5 秒：拆成 甲×ka＋乙×kb
            ka, kb = np.linalg.lstsq(X, out[SR:2 * SR], rcond=None)[0]
            self.assertGreater(ka, 0.8); self.assertAlmostEqual(kb / ka, 10 ** (-6 / 20), delta=0.01)   # 乙的軌道音量 -6 dB
            lo = RA.loudness(self.story(), None, rj(cf, 'settings.json'), list({m['id']: m for m in last(core('reel_data.py', '--project', self.child, '--no-thumbs'))['media']}.values()),
                             9.0, proj=self.child, spec=C.load_spec(self.child))
            self.assertTrue(lo['ok'], lo)
        finally: os.remove(os.path.join(cf, 'settings.json'))

    def test_9_bwf_main_mix_fcpxml(self):
        """主混音 WAV 帶 BWF 時間戳（示範專案，2026-12-10 fcpmc）：正片 FCPXML 的主混音素材起點＝時間戳、每個片段 start 都往後移同樣的量；
        同一份聲音沒有時間戳時＝跟以前一樣（起點 0）。主混音沒偏移時交棒檔直接指原檔（不會產對齊檔、時間戳不會被洗掉）。"""
        from fractions import Fraction
        pj = os.path.join(self.child, 'project.json'); keep = rj(pj)            # 正片自己的 project.json（交棒時從母專案抄過來）
        plain = os.path.join(self.media, 'MIX_plain.wav'); bwf = os.path.join(self.media, 'MIX_bwf.wav')
        sh([FF, '-y', '-v', 'error', '-i', os.path.join(self.media, 'MIX.wav'), '-c:a', 'pcm_s16le', plain])
        sh([FF, '-y', '-v', 'error', '-i', os.path.join(self.media, 'MIX.wav'), '-c:a', 'pcm_s16le', '-write_bext', '1', '-metadata', 'time_reference=228681', bwf])
        tr = Fraction(228681, SR)
        def run(f):
            spec = rj(pj); spec['podcast']['main_audio'] = {'file': f, 'offset_s': 0.0}; wj(spec, pj)
            self.assertTrue(last(core('reel_xml.py', '--project', self.child))['ok'])
            ex = os.path.join(self.child, 'exports'); fc = open([os.path.join(ex, n) for n in os.listdir(ex) if n.endswith('.fcpxml')][0], encoding='utf-8').read()
            st = re.search(r'<asset id="[^"]+" name="%s" uid="[^"]+" start="([^"]+)"' % os.path.splitext(os.path.basename(f))[0], fc).group(1)
            return C.sec_q(st), [C.sec_q(x) for x in re.findall(r'<asset-clip [^>]*lane="-1"[^>]*start="([^"]+)"', fc)]
        try:
            a0, c0 = run(plain); a1, c1 = run(bwf)
        finally:
            wj(keep, pj)
        self.assertEqual((a0, a1), (0, tr))
        self.assertTrue(c0 and len(c0) == len(c1)); self.assertEqual([y - x for x, y in zip(c0, c1)], [tr] * len(c0))


if __name__ == '__main__':
    unittest.main(verbosity=2)
