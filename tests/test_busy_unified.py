# -*- coding: utf-8 -*-
"""int77c（2026-12-23）：「檔案被鎖」只有一套（common.swap_in／put_file／made_file／alt_names），原本三個分支各做一套的情境都走它：
① 接好的相機聲音 ② 講話者分軌／總混音對齊檔 ③ 監視器開著（准許改名）＝同一個檔名換上新檔；另外自動混音、接起來的錄音、代理檔。
每個情境都驗：備用檔名同一種寫法（.alt<N>）、所有讀取端拿到同一支、放開後回到正式檔名而且備用檔（連同旁邊的紀錄）收乾淨。
python3 -X utf8 tests/test_busy_unified.py（要 numpy、ffmpeg；素材全合成）"""
import contextlib, io, os, re, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C, reel_audio as RA  # noqa: E402
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402
from test_busy_swap import Held, tone  # noqa: E402
from test_cam_join import video, FIELD  # noqa: E402

LEFT = re.compile(r'\.old$|\.tmp\.wav$|\.work\.wav$|\.alt\d')


def held_all(p, n=0):
    """正式檔與前 n 個備用檔都被「不准改名」的程式開著"""
    return Held(C.alt_names(p)[:n + 1], rename_ok=False)


class Unified(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='busyu_'); self.addCleanup(shutil.rmtree, self.d, True); self.p = os.path.join(self.d, 'proj'); os.makedirs(os.path.join(self.p, 'talk'))
        self.q = contextlib.redirect_stdout(io.StringIO()); self.out = self.q.__enter__(); self.addCleanup(self.q.__exit__, None, None, None)

    def left(self, *sub): return sorted(f for f in os.listdir(os.path.join(self.p, *sub)) if LEFT.search(f))

    def test_names_are_one_scheme(self):
        self.assertEqual([os.path.basename(x) for x in C.alt_names('/a/C1.cam.wav')[:3]], ['C1.cam.wav', 'C1.cam.alt1.wav', 'C1.cam.alt2.wav'])
        for f in ('common.py', 'automix.py', 'reel_audio.py', 'make_proxies.py', 'av_sync.py'):                       # 沒有人自己再做一套
            if pubtree.missing('core/' + f): continue
            s = open(os.path.join(ROOT, 'core', f), encoding='utf-8').read()
            self.assertEqual(len(re.findall(r'^def (?:swap_in|put_file|made_file|alt_names)\(', s, re.M)), 4 if f == 'common.py' else 0, f)
            self.assertFalse(re.search(r'aligned_put|aligned_find|alt_clean|_spots\(', s), f)

    def test_joined_camera_audio(self):
        md = os.path.join(self.d, 'media'); os.makedirs(md); log = []
        for i in range(2): video(os.path.join(md, 'C%d.mp4' % (i + 1)), [FIELD[:len(FIELD) // 2]], 10 * i, 10 * i + 8, 10 * i)
        spec = {'media': {'dir': md}, 'mode': '訪談', 'podcast': {'speakers': [], 'wide': {'camera': 'C1.mp4', 'offset_s': 0.0}, 'main_audio': {'file': os.path.join(md, 'C1.mp4')},
                'cameras': [{'file': 'C2.mp4', 'role': 'more', 'of': 'C1.mp4', 'offset_s': None}]}}
        join = lambda: (C.cam_join(spec, self.p, log.append), spec['podcast']['cam_joins'][0])[1]
        a = join()['file']; self.assertEqual(os.path.basename(a), 'C1.cam.wav')
        video(os.path.join(md, 'C2.mp4'), [FIELD[:len(FIELD) // 2]], 10, 16, 10)
        with held_all(a):
            j = join(); self.assertEqual(os.path.basename(j['file']), 'C1.cam.alt1.wav', log[-3:]); self.assertEqual(j['parts'], ['C1.mp4', 'C2.mp4'])
            self.assertEqual(spec['podcast']['main_audio']['file'], j['file']); self.assertEqual(C.main_audio_src(spec), j['file'])           # 讀取端拿到的就是備用的那支
            self.assertTrue(os.path.exists(j['file'] + '.json')); m = os.path.getmtime(j['file']); self.assertEqual(join()['file'], j['file']); self.assertEqual(os.path.getmtime(j['file']), m)      # 沒變＝沿用
        self.assertTrue(any(C.msg('cm.busyAlt') % ('C1.cam.wav', 'C1.cam.alt1.wav') == x for x in log), log)
        video(os.path.join(md, 'C2.mp4'), [FIELD[:len(FIELD) // 2]], 10, 17, 10)
        self.assertEqual(join()['file'], a); self.assertEqual(self.left('audio'), [])                                                  # 備用檔連同 .src／.json 一起收掉
        video(os.path.join(md, 'C2.mp4'), [FIELD[:len(FIELD) // 2]], 10, 15, 10)
        with Held([a]): self.assertEqual(join()['file'], a)                                                                             # 監視器開著（准許改名）：檔名不變
        self.assertEqual(self.left('audio'), [])

    def test_speaker_stem_and_main(self):
        src = os.path.join(self.d, 'A.wav'); tone(src, 2.0)
        def spec(off): return {'podcast': {'speakers': [{'name': '來賓 1', 'audio': {'file': src, 'offset_s': off}}], 'main_audio': {'file': src, 'offset_s': off}}}
        def files(off):
            s = spec(off); return C.spk_audio(s, self.p, s['podcast']['speakers'][0])['file'], C.main_audio(s, self.p), C.spk_stems(s, self.p)[0]['file']
        a = files(-0.5); self.assertFalse(any('.alt' in x for x in a))
        with Held(a): self.assertEqual(files(-0.9), a)                                                                                  # 監視器開著：同一個檔名
        with Held([y for x in a for y in C.alt_names(x)[:2]], rename_ok=False):                                                       # 正式檔一直不放
            b = files(-1.3); self.assertTrue(all('.alt1.' in x for x in b), b); self.assertEqual(files(-1.3), b)
            self.assertEqual(C.am_sources(spec(-1.3), self.p)[0][1]['file'], b[0]); self.assertEqual(C.spk_stems(spec(-1.3), self.p, make=False)[0]['file'], b[2])      # 其他讀取端也是同一支
        self.assertEqual(files(-1.7), a); self.assertEqual(self.left('talk') + self.left(C.REEL_DIRS['tmp']), [])
        with Held(C.alt_names(a[0]), rename_ok=False), self.assertRaises(OSError) as e:                                              # 全部被佔用：白話、不留暫存；正式檔還是上一份
            t = os.path.join(self.p, 't.tmp.wav'); tone(t); [tone(x) for x in C.alt_names(a[0])[1:]]; C.put_file(t, a[0], 'x')
        self.assertIn(os.path.basename(a[0]), str(e.exception)); self.assertNotIsInstance(e.exception, PermissionError); self.assertFalse(os.path.exists(t)); self.assertTrue(C.made_file(a[0], open(a[0] + '.src', encoding='utf-8').read()))

    def test_spare_still_in_use_is_kept_with_its_signature(self):
        a = os.path.join(self.p, 'talk', 'x.wav'); alt = C.alt_names(a)[1]
        def put(sig): t = a + '.t'; tone(t); return C.put_file(t, a, sig)
        put('1')
        with held_all(a): self.assertEqual(put('2'), alt)
        rm = os.remove
        def busy(p, *k):
            if os.path.abspath(p) == os.path.abspath(alt): raise PermissionError(13, '使用中', p)
            return rm(p, *k)
        os.remove = busy
        try: self.assertEqual(put('3'), a)
        finally: os.remove = rm
        self.assertEqual(C.made_file(a, '2'), alt); self.assertEqual(put('4'), a); self.assertEqual(self.left('talk'), [])              # 下一次重產才收

    def test_joined_recorder_files(self):
        ps = [os.path.join(self.d, 'R%d.wav' % i) for i in (1, 2)]; [tone(p) for p in ps]; to = os.path.join(self.p, 'audio', 'R1.wav')
        self.assertEqual(C.rec_join(ps, to, [0.0]), to)
        with held_all(to):
            b = C.rec_join(ps, to, [0.5]); self.assertEqual(b, C.alt_names(to)[1]); self.assertEqual(C.rec_join(ps, to, [0.5]), b)
        self.assertEqual(C.rec_join(ps, to, [1.0]), to); self.assertEqual(self.left('audio'), [])
        s = open(os.path.join(ROOT, 'core', 'cam_override.py'), encoding='utf-8').read(); m = re.search(r"to = re\.sub\((r'[^']+'), '', j\['file'\]\)", s)
        self.assertEqual(re.sub(eval(m[1]), '', b), to)                                                                               # 接在後面：以正式檔名為準，不會變成 .alt1.alt1

    def test_automix(self):
        fs = [os.path.join(self.d, n) for n in ('A.wav', 'B.wav')]; [tone(f, 2.0, 900 * (i + 1)) for i, f in enumerate(fs)]
        spec = {'mode': '訪談', 'media': {'dir': self.d}, 'podcast': {'wide': {'camera': 'W.mp4', 'offset_s': 0.0}, 'speakers': [{'name': n, 'audio': {'file': f}} for n, f in zip('AB', fs)], 'main_audio': {'file': '', 'auto': 1}}, 'audio': {'target_lufs': -16}}
        ff = C.load_tools().get('ffmpeg', 'ffmpeg'); C.save_json(os.path.join(self.p, 'project.json'), spec)
        def mix(lufs):
            spec['audio']['target_lufs'] = lufs; pp = C.am_prepare(spec, self.p, ff)
            if pp['cached']: return pp['out']
            tone(pp['work'], 2.0); return C.am_put(pp, {'metrics': {}})
        a = mix(-16); self.assertEqual(os.path.basename(a), 'main_aligned.wav'); self.assertNotIn('file', C.load_json(os.path.join(self.p, 'talk', 'automix.json')))
        with held_all(a):
            b = mix(-14); self.assertEqual(os.path.basename(b), 'main_aligned.alt1.wav'); self.assertEqual(mix(-14), b); self.assertEqual(C.am_file(self.p), b)
            self.assertTrue(C.automix_on(spec)); self.assertEqual(RA.main_mix(spec, self.p)['file'], b)                                             # 監視器／短片拿到的也是新的那支
        self.assertEqual(mix(-15), a); self.assertEqual(C.am_file(self.p), a); self.assertEqual(self.left('talk'), [])

    def test_proxy_swap(self):
        s = open(os.path.join(ROOT, 'core', 'make_proxies.py'), encoding='utf-8').read(); self.assertIn('common.swap_in(tmp, out)', s); self.assertNotIn('os.remove(grid)', s)
        a, t = os.path.join(self.d, 'p.mp4'), os.path.join(self.d, 'p.part.mp4'); w = lambda f, x: open(f, 'w').write(x)
        w(a, 'old'); w(t, 'new')
        with Held([a]): C.swap_in(t, a)
        self.assertEqual(open(a).read(), 'new'); w(t, 'newer')
        with Held([a], rename_ok=False), self.assertRaises(PermissionError): C.swap_in(t, a)                                          # 代理檔名固定（介面照檔名找）：換不掉就留 .part 下次再做
        self.assertEqual((open(a).read(), open(t).read()), ('new', 'newer'))


if __name__ == '__main__': unittest.main(verbosity=1)
