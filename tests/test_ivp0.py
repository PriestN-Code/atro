"""ivp0（2026-12-03，依 knowledge/研究_訪談多段素材與RODECaster一代_2026-12-03.md §2.6 的 P0）：多聲道單檔的主混音判斷、主混音兩聲道、大檔檔頭。
python -I -X utf8 tests/test_ivp0.py   （需要 numpy：~/venvs/editdesk/bin/python）
夾具全合成：14 聲道 24-bit WAV（第 1–2 軌＝兩支麥加總、第 3–4 軌＝麥、第 5–6 軌＝底噪、第 7–14 軌＝數位靜音）。
- R1 規則 §5「L／R 加總檢查」：通過＝兩軌預選主混音（標黃）、不當講話者、不啟動自動混音；推桿／壓縮過的混音也認得；
  四支獨立麥、同一聲源被每支麥收到＝不誤判；檔名已有主混音＝這兩軌只排除
- R2 主混音寫 channels [0, 1]；main_audio() 實體化成立體聲；短片的 main_mix 讀實體化那支；重開確認視窗還原兩列；影音對齊同一支檔不量
- R3（資料面）沒插麥的軌＝不使用、有把握（不標黃，確認視窗才能收成一行）
- R4 wav_meta：RF64、32 位元溢位（>4 GB 稀疏檔）、0xFFFFFFFF、0 都算對長度；溢位檔 ffmpeg 加 -ignore_length 讀得到後段；
  無損重寫（改小溢位模數模擬）；大片零值不慢掃；正常檔（尾端 chunk、空 data）不受影響"""
import json, os, shutil, struct, subprocess, sys, tempfile, time, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
import reel_audio as RA
T = C.load_tools(); FF = T.get('ffmpeg', 'ffmpeg')
NP = os.path.join(ROOT, 'core', 'new_project.py'); AV = os.path.join(ROOT, 'core', 'av_sync.py'); PY = sys.executable
SR = 48000; DUR = 12


def mic(seed, slots, dur=DUR):
    """像講話的聲音：只在指定的秒段發聲（帶 4 Hz 起伏的音調＋雜訊），其他時候是 −75 dB 底噪"""
    rng = np.random.default_rng(seed); n = dur * SR; x = rng.normal(0, 10 ** (-75 / 20), n)
    for a, b in slots:
        i, j = int(a * SR), int(b * SR); k = np.arange(j - i)
        x[i:j] += (0.12 * np.sin(2 * np.pi * (150 + 60 * seed) * k / SR) + rng.normal(0, 0.03, j - i)) * (1 + 0.6 * np.sin(2 * np.pi * (3 + seed) * k / SR))
    return x


M1 = mic(1, [(0.3, 2.2), (4.1, 5.8), (8.0, 9.6)]); M2 = mic(2, [(2.5, 3.8), (6.2, 7.7), (9.9, 11.6)])


def room14():
    n = DUR * SR; rng = np.random.default_rng(7); z = np.zeros(n); mix = M1 + M2
    return [mix, mix, M1, M2, rng.normal(0, 10 ** (-80 / 20), n), rng.normal(0, 10 ** (-80 / 20), n)] + [z] * 8


def chunk(cid, b): return cid + struct.pack('<I', len(b)) + b + (b'\0' if len(b) & 1 else b'')
def fmt(ch, bits=24): return chunk(b'fmt ', struct.pack('<HHIIHH', 1, ch, SR, SR * ch * bits // 8, ch * bits // 8, bits))


def pcm24(chans):
    X = (np.clip(np.stack(chans, 1), -1, 1) * 8388607).astype('<i4')
    return X.reshape(-1, 1).view(np.uint8)[:, :3].tobytes()


def wav(path, chans):
    body = fmt(len(chans)) + chunk(b'data', pcm24(chans))
    open(path, 'wb').write(b'RIFF' + struct.pack('<I', 4 + len(body)) + b'WAVE' + body)


def head(path, riff, data_n, data, tail=b'', ds64=None):
    """自己決定 data 大小欄位寫什麼（模擬各種大檔檔頭）"""
    pre = (chunk(b'ds64', struct.pack('<QQQI', 0, ds64, 0, 0)) if ds64 is not None else b'') + fmt(1, 16)
    open(path, 'wb').write(riff + struct.pack('<I', 0xFFFFFFFF if ds64 is not None else 0) + b'WAVE' + pre + b'data' + struct.pack('<I', data_n) + data + tail)


def sine(sec, f=1000):
    """帶一點雜訊的音調（純週期的位元組會讓 ffmpeg 的格式猜測誤認成別的容器，真錄音不會）"""
    return (np.sin(2 * np.pi * f * np.arange(int(sec * SR)) / SR) * 12000 + np.random.default_rng(5).normal(0, 60, int(sec * SR))).astype('<i2').tobytes()


def samples(cmd):
    r = subprocess.run(cmd, capture_output=True)
    return np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.float32)


def run(script, *a):
    r = subprocess.run([PY, '-I', '-X', 'utf8', script] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if r.returncode: raise AssertionError((r.stdout + r.stderr)[-2000:])
    return r.stdout


def np_json(*a): return json.loads(run(NP, *a).strip().splitlines()[-1])


def detect(chans, tmp):
    p = os.path.join(tmp, 'd.wav'); wav(p, chans); D = C.track_frames(p, DUR, len(chans)); act = C.track_activity(p, DUR, len(chans), frames=D)
    return C.mix_pair(D, [c for c, a in enumerate(act) if not a['silent']])


class Mix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='ivp0_'); cls.m = os.path.join(cls.tmp, 'media'); os.makedirs(cls.m)
        cls.rec = os.path.join(cls.m, 'PODCAST01.wav'); wav(cls.rec, room14())

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def test_1_detect(self):
        self.assertEqual(detect(room14(), self.tmp)['pair'], [0, 1])
        # 推桿後、有壓縮、左右 pan 不同的混音：逐樣本不相等也認得
        soft = lambda x: np.tanh(x * 2.5) / 2.5
        got = detect([M1, M2, soft(0.9 * M1 + 0.6 * M2), soft(0.6 * M1 + 0.9 * M2)], self.tmp)
        self.assertEqual(got and got['pair'], [2, 3])

    def test_2_no_false_positive(self):
        a, b, c, d = (mic(s, [(s * 2.6 - 2.3, s * 2.6 - 0.3)]) for s in (1, 2, 3, 4))
        self.assertIsNone(detect([a, b, c, d], self.tmp))                                        # 四支各自講話的麥
        rng = np.random.default_rng(3)
        self.assertIsNone(detect([M1 * g + rng.normal(0, 1e-4, len(M1)) for g in (1.0, 0.8, 0.7, 0.9)], self.tmp))   # 同一聲源每支麥都收到
        self.assertIsNone(detect([M1 + M2, M1 + M2, M1], self.tmp))                              # 有聲軌不到 4 條：不判

    def test_3_suggest_build_reopen(self):
        j = np_json('--suggest', '--media', self.m, '--mode', 'talk'); R = {r['channel']: r for r in j['rows']}
        self.assertEqual(len(j['rows']), 14)
        self.assertEqual([R[c]['role'] for c in range(4)], ['main', 'main', 'speaker', 'speaker'])
        self.assertTrue(all(R[c]['conf'] < j['low_conf'] for c in (0, 1)))                        # 標黃
        self.assertEqual([R[c]['speaker'] for c in (2, 3)], ['講話者1', '講話者2'])
        for c in range(4, 14):                                                                    # R3：有把握的無聲軌（不標黃 → 視窗收成一行）
            self.assertEqual(R[c]['role'], 'unused'); self.assertTrue(R[c]['silent']); self.assertGreaterEqual(R[c]['conf'], j['excl_conf'])
        self.assertFalse(j['mix']['auto'])
        pd = os.path.join(self.tmp, 'projects'); res = np_json('--media', self.m, '--mode', 'talk', '--dir', pd, '--name', 'a')
        proj = res['project']; spec = C.load_json(os.path.join(proj, 'project.json')); pc = spec['podcast']
        self.assertEqual(pc['main_audio']['channels'], [0, 1]); self.assertNotIn('auto', pc['main_audio']); self.assertNotIn('channel', pc['main_audio'])
        self.assertEqual([s['audio']['channel'] for s in pc['speakers']], [2, 3])
        self.assertFalse(C.automix_on(spec))
        out = C.main_audio(spec, proj, FF)
        x = samples([FF, '-v', 'error', '-i', out, '-f', 'f32le', '-']).reshape(-1, 2)
        self.assertEqual(C.audio_channels(out), 2)
        np.testing.assert_allclose(x[:, 0], np.clip(M1 + M2, -1, 1), atol=1e-4); np.testing.assert_allclose(x[:, 1], x[:, 0], atol=1e-6)
        self.assertEqual(os.path.basename(RA.main_mix(dict(spec, podcast=dict(pc, wide={'camera': 'x.mp4', 'offset_s': 0})), proj)['file']), 'main_aligned.wav')
        j2 = np_json('--suggest', '--project', proj); R2 = {r['channel']: r for r in j2['rows']}       # 既有專案重開確認視窗
        self.assertEqual([R2[c]['role'] for c in range(4)], ['main', 'main', 'speaker', 'speaker'])
        log = run(AV, '--project', proj, '--write')                                                  # 同一支檔：主混音不用量、偏移 0
        self.assertIn('主混音跟講話者分軌在同一支檔', log)
        self.assertEqual(C.load_json(os.path.join(proj, 'project.json'))['podcast']['main_audio']['offset_s'], 0.0)

    def test_4_user_assign(self):
        """視窗送回：自己把兩列設主混音（任兩軌）；只設一列＝單一聲道（跟以前一樣）"""
        pd = os.path.join(self.tmp, 'p4')
        def build(mains, name):
            items = [{'rel': 'PODCAST01.wav', 'channel': c, 'role': 'main' if c in mains else ('speaker' if c == 2 else 'unused'), 'speaker': 'A' if c == 2 else ''} for c in range(14)]
            f = os.path.join(self.tmp, name + '.json'); json.dump({'items': items}, open(f, 'w'))
            return C.load_json(os.path.join(np_json('--media', self.m, '--mode', 'talk', '--dir', pd, '--name', name, '--assign', f)['project'], 'project.json'))
        self.assertEqual(build([6, 7], 'two')['podcast']['main_audio'], {'file': self.rec.replace('\\', '/'), 'channels': [6, 7]})
        self.assertEqual(build([1], 'one')['podcast']['main_audio']['channel'], 1)

    def test_5_filename_mix_wins(self):
        d = os.path.join(self.tmp, 'm5'); os.makedirs(d); shutil.copy(self.rec, os.path.join(d, 'PODCAST01.wav')); wav(os.path.join(d, 'stereo mix.wav'), [M1 + M2, M1 + M2])
        R = np_json('--suggest', '--media', d, '--mode', 'talk')['rows']
        self.assertEqual([r['name'] for r in R if r['role'] == 'main'], ['stereo mix.wav'])
        self.assertEqual([r['role'] for r in R if r['name'] == 'PODCAST01.wav' and r['channel'] in (0, 1)], ['unused', 'unused'])


class Header(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='ivp0h_')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def p(self, n): return os.path.join(self.tmp, n)

    def test_rf64_ffff_zero(self):
        d = sine(2); N = 2 * SR
        head(self.p('rf64.wav'), b'RF64', 0xFFFFFFFF, d, ds64=len(d))
        head(self.p('rf64_bad.wav'), b'RF64', 0xFFFFFFFF, d, ds64=0)                              # 沒收尾的 RF64
        head(self.p('ffff.wav'), b'RIFF', 0xFFFFFFFF, d)
        head(self.p('zero.wav'), b'RIFF', 0, d)
        head(self.p('short.wav'), b'RIFF', len(d) * 3, d)                                         # 沒複製完整
        for n, fix in (('rf64.wav', None), ('rf64_bad.wav', 'ffff'), ('ffff.wav', 'ffff'), ('zero.wav', 'zero'), ('short.wav', 'short')):
            m = C.wav_meta(self.p(n)); self.assertEqual((m['nsamp'], m.get('size_fix')), (N, fix), n); self.assertFalse(C.wav_wrapped(self.p(n)))

    def test_normal_untouched(self):
        d = sine(1)
        head(self.p('tail.wav'), b'RIFF', len(d), d, tail=chunk(b'iXML', b'<BWFXML><FAMILY_UID>x</FAMILY_UID></BWFXML>'))
        m = C.wav_meta(self.p('tail.wav')); self.assertEqual((m['nsamp'], m.get('size_fix'), m['family']), (SR, None, 'x'))
        head(self.p('empty.wav'), b'RIFF', 0, b'', tail=chunk(b'LIST', b'INFO' + b'\0' * 20))
        m = C.wav_meta(self.p('empty.wav')); self.assertEqual((m['nsamp'], m.get('size_fix')), (0, None))

    def test_zeros_not_scanned(self):
        p = self.p('zeros.wav'); head(p, b'RIFF', 1000, b'\0' * 1000)
        with open(p, 'r+b') as f: f.truncate(300 * 1024 * 1024)
        t = time.time(); m = C.wav_meta(p); self.assertLess(time.time() - t, 1.0); self.assertEqual(m['nsamp'], 500)

    @unittest.skipIf(os.name == 'nt', 'Windows 的 truncate 不是稀疏檔')
    def test_wrap_over_4gb_sparse(self):
        if shutil.disk_usage(self.tmp).free < 8 * 2 ** 30: self.skipTest('磁碟空間不足')
        total = 2 ** 32 + 4 * SR * 2; tone = sine(1)                                              # data 實際 4 GB＋4 秒；欄位只剩 4 秒
        p = self.p('wrap.wav'); head(p, b'RIFF', total % 2 ** 32, b'')
        off = os.path.getsize(p)
        with open(p, 'r+b') as f:
            f.truncate(off + total); f.seek(off + total - len(tone)); f.write(tone)
            f.seek(off + total % 2 ** 32); f.write(b'\x11\x82\x13\x94\xf0\xff\xff\xff')              # 餘數位置接著的是聲音資料（ffmpeg 會把它當下一個 chunk 讀；全零的假檔它會 8 位元組一步掃 4 GB）
        try:
            t = time.time(); m = C.wav_meta(p); self.assertLess(time.time() - t, 1.0)
            self.assertEqual((m['nsamp'], m['size_fix']), (total // 2, 'wrap')); self.assertTrue(C.wav_wrapped(p))
            at = ['-ss', '%.3f' % (total / 2 / SR - 0.8)]; tail = ['-t', '0.5', '-f', 'f32le', '-']
            x = samples([FF, '-v', 'error'] + at + C.wav_in(p) + tail)
            self.assertGreater(float(np.abs(x).max()), 0.3)
            lv = C.track_levels(p, ffmpeg=FF, start=total / 2 / SR - 0.8); self.assertGreater(max(lv), -20)
            r = subprocess.run([C.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'stream=channels', '-of', 'csv=p=0'] + C.wav_in(p), capture_output=True, text=True, timeout=60)
            self.assertEqual(r.stdout.strip(), '1')
        finally: os.remove(p)

    def test_unwrap(self):
        """重寫與續錄串接：把溢位模數改小，用小檔模擬（真的 4 GB 重寫太大）"""
        old = C.WAV_WRAP, C.WAV_TAIL_MAX
        C.WAV_WRAP, C.WAV_TAIL_MAX = 1 << 18, 4096
        try:
            d = sine(8); p = self.p('w.wav'); head(p, b'RIFF', len(d) % C.WAV_WRAP, d)
            self.assertEqual((C.wav_meta(p)['nsamp'], C.wav_wrapped(p)), (8 * SR, True))
            out = C.rec_join([p], self.p('audio/w.wav'), [], FF)
            C.WAV_WRAP, C.WAV_TAIL_MAX = old
            self.assertEqual(open(out, 'rb').read()[-len(d):], d)                                  # 逐位元組照搬
            self.assertEqual(C.wav_meta(out)['nsamp'], 8 * SR); self.assertEqual(os.path.getsize(p), len(d) + 44)   # 原檔不動
            C.WAV_WRAP, C.WAV_TAIL_MAX = 1 << 18, 4096
            q = self.p('w2.wav'); d2 = sine(1); head(q, b'RIFF', len(d2), d2)
            both = C.rec_join([p, q], self.p('audio/j.wav'), [0.0], FF)
            C.WAV_WRAP, C.WAV_TAIL_MAX = old
            self.assertEqual(C.wav_meta(both)['nsamp'], 9 * SR)
            self.assertEqual([f for f in os.listdir(self.p('audio')) if '.fix' in f], [])
        finally: C.WAV_WRAP, C.WAV_TAIL_MAX = old


if __name__ == '__main__': unittest.main(verbosity=1)
