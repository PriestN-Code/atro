# -*- coding: utf-8 -*-
"""77fix6（2026-12-24，客戶）：逐字稿分字算底噪時不看「沒在錄」的純靜音（−120）。舊專案升級後時間軸起點前移，晚開錄的分軌開頭多一段純靜音，
超過一成時底噪變成 −120、門檻掉到 −62，沒人用的麥收到的環境聲被當成在講話，句子分錯人。（切機位不改，留 -78。）
python -I -X utf8 tests/test_silence_floor.py       （SYNC_CORE=<別版的 core> 可拿舊版來比：該紅；要 numpy）"""
import ast, os, shutil, subprocess, sys, tempfile, unittest, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('SYNC_CORE') or os.path.join(ROOT, 'core'); sys.path.insert(0, CORE)
import common as C  # noqa: E402
V = dict(C.VAD_DEFAULTS); F = C.FRAME_S; SR = 16000; T_ = 200                            # 對話 200 秒
NAMES = ['甲', '乙', '丙', '丁']                                                          # 丙、丁：沒人用的麥，只收到環境聲與別人的聲音
LEADS = (0, 10, 36, 134)                                                                  # 開頭加這麼多秒純靜音＝0／5／15／40%
fix = getattr(C, 'no_rec_floor', lambda x, v: x)                                          # 舊版沒有＝原樣


def levels():
    """四條分軌的音量包絡（甲乙輪流各講 4 秒、停 1 秒）"""
    g = np.random.default_rng(7); n = int(T_ / F); t = np.arange(n) * F; a = (t % 10) < 4; b = ((t % 10) >= 5) & ((t % 10) < 9); N = lambda m, s=1.2: g.normal(m, s, n)
    return [np.where(a, N(-26, 4), np.where(b, N(-50), N(-66))), np.where(b, N(-24, 4), np.where(a, N(-49), N(-65))), np.where(a | b, N(-58), N(-67)), np.where(a | b, N(-57), N(-67))]


LV = [list(map(float, x)) for x in levels()]
def lead(x, s): return [-120.0] * int(round(s / F)) + x
def lab(xs): return C.label_frames([fix(x, V) for x in xs], V)
def floor(x): return lab([x])[1][0]


class Frames(unittest.TestCase):
    def test_leading_silence(self):
        """開頭 0／5／15／40% 純靜音：後面每一格是誰在講都一樣，沒人用的麥不會變成在講話"""
        l0, th0 = lab(LV); self.assertFalse({2, 3} & set(l0)); self.assertGreater(l0.count(0), 8000 * .3); self.assertGreater(l0.count(1), 8000 * .3)
        for s in LEADS[1:]:
            k = int(round(s / F)); l, th = lab([lead(x, s) for x in LV])
            self.assertEqual(th, th0, s); self.assertEqual(l[k + 50:], l0[50:], s); self.assertFalse([x for x in l[:k] if x is not None], s)

    def test_only_some_tracks_start_late(self):
        """只有丙、丁那台晚 60 秒開錄（wintest 的情況）：那段之後照樣，門檻差不到 1 dB"""
        l0, th0 = lab(LV); k = int(60 / F); l, th = lab([x if i < 2 else [-120.0] * k + x[k:] for i, x in enumerate(LV)])
        for a, b in zip(th, th0): self.assertAlmostEqual(a, b, delta=1.0)
        self.assertGreater(np.mean([a == b for a, b in zip(l, l0)]), 0.995)

    def test_stopped_in_the_middle_and_at_the_end(self):
        k = int(80 / F); z = [-120.0] * int(60 / F); l0, th0 = lab(LV)
        for cut in (lambda x: x[:k] + z + x[k:], lambda x: x + z, lambda x: z[:len(z) // 2] + x[:k] + z + x[k:] + z):
            self.assertEqual(lab([cut(x) for x in LV])[1], th0)
        self.assertEqual(floor(C.quiet_tail(lead(LV[3], 60), 20000, V)), th0[3])                                   # 補尾巴也用同一個底噪

    def test_quiet_but_recording(self):
        """真的在錄、只是非常安靜：一格都不可以換掉（−119.9 也算有錄）"""
        x = [-119.9] * 3000 + [-30.0] * 3000; self.assertIs(fix(x, V), x); self.assertEqual(floor(x), V['floor_db'])
        self.assertIs(fix(LV[0], V), LV[0])

    def test_gated_track_keeps_low_threshold(self):
        """降噪閘門／剪過的分軌：句子之間就是 0，短的純靜音算它的底噪、不換，門檻照舊壓在最低（小聲的話才聽得到）"""
        x = ([-32.0] * 100 + [-120.0] * 60) * 40; self.assertEqual(fix(x, V), x); self.assertEqual(floor(x), V['floor_db']); self.assertEqual(floor(lead(x, 100)), V['floor_db'])

    def test_nothing_or_too_little_recorded(self):
        """整條靜音、有在錄的不到 10 秒：照整條算（門檻最低），不報錯"""
        z = [-120.0] * 6000; self.assertEqual(floor(z), V['floor_db']); self.assertFalse([1 for l in lab([z, LV[0]])[0] if l == 0])
        self.assertEqual(floor(z + [-30.0] * 400), V['floor_db']); self.assertEqual(C.quiet_tail(z[:10], 20, V), z[:20]); self.assertEqual(C.quiet_tail([], 5, V), [])

    def test_transcript_opening_check(self):
        """逐字稿開頭有沒有漏聽：環境聲不可以算成「有聲但沒有字」"""
        src = open(os.path.join(CORE, 'talk_transcribe_mix.py'), encoding='utf-8').read(); fn = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'opening_uncovered']
        x = [y if y < -60 else -57.5 for y in LV[3]]
        for s in LEADS:
            g = {'common': C, 'spec': {}, 'LV': {'丁': lead(x, s)}, 'ST': F, 'a0': float(s), 'cfg': {'opening_window_s': 60.0, 'pre_roll_s': 0.0}}; exec(compile(ast.Module(fn, []), 'x', 'exec'), g)
            r = g['opening_uncovered']([]); base = r if s == 0 else base; self.assertAlmostEqual(r, base, delta=0.05, msg=str(s))


def missing_model():
    """重新分字也會用辨識模型聽開頭：本機沒有就回模型名（不可以在測試裡下載好幾 GB），有就回空字串"""
    import asr, model_dl
    w = C.load_tools().get('whisper') or {}; name = 'large-v3-turbo'                      # 專案沒指定時的預設（talk_transcribe_mix.D）
    repo = (w.get('mlx_model') or asr.MLX_REPO.get(name)) if str(w.get('engine', '')).lower().startswith('mlx') else asr.FW_REPO.get(name); mid = model_dl.model_id_for_repo(repo)
    return '' if mid and model_dl.single_dir(mid) else str(repo)


class Reassign(unittest.TestCase):
    """真的跑 talk_transcribe_mix.py --reassign：開頭加純靜音，每一句分給誰都不變"""
    def setUp(self):
        m = missing_model()
        if m: print('略過：本機沒有辨識模型 %s，測試不下載' % m, flush=True); self.skipTest('本機沒有辨識模型 %s，測試不下載' % m)

    def run_one(self, s, late=()):
        """s＝全部往後移幾秒；late＝這幾條晚 60 秒才開錄。回每一句分給誰"""
        d = tempfile.mkdtemp(prefix='sfl_'); self.addCleanup(shutil.rmtree, d, True); g = np.random.default_rng(1); fr = int(SR * F); fs = []; T = os.path.join(d, 'talk'); os.makedirs(T)
        for i, x in enumerate(LV + [list(np.max(LV, 0))]):
            y = (g.normal(0, 1, (len(x), fr)) * (10 ** (np.array(x) / 20))[:, None]).reshape(-1)
            if i in late: y[:60 * SR] = 0
            y = np.clip(np.concatenate([np.zeros(s * SR), y]), -1, 1); f = os.path.join(d, 't%d.wav' % i); fs.append(f)
            with wave.open(f, 'wb') as h: h.setnchannels(1); h.setsampwidth(3); h.setframerate(SR); h.writeframes((y * 8388607).astype('<i4').view('u1').reshape(-1, 4)[:, :3].tobytes())
        C.save_json(os.path.join(d, 'project.json'), {'name': 'x', 'media': {'dir': d}, 'talk': {'transcript': {'engine': 'whisper', 'align_words': False}}, 'podcast': {'start_s': float(s), 'main_audio': {'file': fs[4]}, 'speakers': [{'name': n, 'audio': {'file': f}, 'camera': ''} for n, f in zip(NAMES, fs)]}}, ensure_ascii=False)
        ss = [k * 10 + o + e for k in range(6, 14) for o in (0, 5) for e in (0.3, 2.3)]; segs = [{'s': s + a, 'e': s + a + 1.5, 't': '句%d' % i, 'w': [[s + a, s + a + 0.8, '句'], [s + a + 0.8, s + a + 1.5, str(i)]]} for i, a in enumerate(ss)]
        C.save_json(os.path.join(T, 'transcript_mix.json'), segs, ensure_ascii=False)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'talk_transcribe_mix.py'), '--project', d, '--reassign'], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        who = {x['t']: n for n in NAMES for x in C.load_json(os.path.join(T, 'transcript_%s.json' % n))}; self.assertEqual(len(who), len(segs)); return [who['句%d' % i] for i in range(len(segs))]

    def test_same_speaker_for_every_sentence(self):
        want = [n for _ in range(8) for n in ('甲', '甲', '乙', '乙')]
        for s in (0, 36):                                                                 # 其他比例在 Frames 比
            with self.subTest('開頭 %d 秒純靜音' % s): self.assertEqual(self.run_one(s), want)
        with self.subTest('丙、丁晚 60 秒開錄'): self.assertEqual(self.run_one(0, (2, 3)), want)


if __name__ == '__main__': unittest.main(verbosity=1)
