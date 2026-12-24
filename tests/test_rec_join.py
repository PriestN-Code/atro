"""f6join（2026-12-01）：續錄檔／分軌判斷（廠牌中立，規則 knowledge/多軌錄音辨識規則.md）＋無聲軌。
python -I -X utf8 tests/test_rec_join.py   （需要 numpy：~/venvs/editdesk/bin/python）
夾具全用合成：自己寫 WAV（fmt＋bext＋iXML＋data，聲音＝間歇的「講話」或只有底噪），影片用 ffmpeg 造。
- 規則單元：seq_next、cont_judge（無縫／中斷重開／分軌／格式不同／設備不同／iXML 檔案組／沒有樣本時間碼用起錄時間／只剩大小上限／判斷不了／影片）
- wav_meta：讀 bext time_reference、起錄時間、iXML FILE_SET、軌名、位元深度、樣本數
- (a) 每軌一檔＋MIX：分軌組、MIX 當主混音、純底噪的軌＝無聲軌不當講話者
- (b) poly 被切兩段（無縫）：後段＝「續錄」列；建專案串成一支（長度＝兩段、BWF 起點＝第一段）；沒插麥／只有底噪的聲道＝無聲軌
- (c) 每軌一檔且每軌都被切段：每軌各自接
- (d) 規律判斷不了（只差軌號、長度不同）：當獨立檔、標「判斷不了」、信心低
- (e) 雙聲道：左右各一支麥＝兩位講話者；一般立體聲＝一位；單聲道＝一位
- 斷掉重開（中間停 5 秒、相機一直錄）：依時間碼接、空檔補靜音（全部都停的情況在 test_ivp3）
- 相機：三段續錄（無縫＋停錄 60 秒）都接到第一支、理由分開寫
- 再建一次（快取）不重做；重新掃描保留 audio_joins"""
import json, os, shutil, struct, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
T = C.load_tools(); FF, FP = T.get('ffmpeg', 'ffmpeg'), T.get('ffprobe', 'ffprobe')
NP = os.path.join(ROOT, 'core', 'new_project.py'); PY = sys.executable
SR = 48000; T0 = 10 * 3600 * SR


def talk(dur, seed, sr=SR):
    """像講話的間歇聲音（−20 dB 左右的帶通雜訊一段一段）＋ −70 dB 底噪"""
    rng = np.random.default_rng(seed); n = int(dur * sr); x = rng.normal(0, 10 ** (-70 / 20), n)
    t = 0.3 + rng.random() * 0.5
    while t < dur:
        L = 0.8 + rng.random() * 1.5; a, b = int(t * sr), min(n, int((t + L) * sr))
        k = np.arange(b - a); x[a:b] += 0.12 * np.sin(2 * np.pi * (150 + 40 * seed) * k / sr) * (1 + 0.5 * np.sin(2 * np.pi * 4 * k / sr)) + rng.normal(0, 0.03, b - a)
        t += L + 0.4 + rng.random() * 1.2
    return x


def noise(dur, db=-62, seed=9): return np.random.default_rng(seed).normal(0, 10 ** (db / 20), int(dur * SR))


def wav(path, chans, tref=None, start=('2026-11-30', '10:00:00'), ixml=None, origin=''):
    """chans＝[聲道陣列…]（float，−1～1）→ 16-bit PCM WAV；tref 有給才寫 bext；ixml＝dict(family, index, total, names)。"""
    X = np.stack([np.clip(c, -1, 1) for c in chans], 1); pcm = (X * 32767).astype('<i2').tobytes(); ch = len(chans)
    def chunk(cid, b): return cid + struct.pack('<I', len(b)) + b + (b'\0' if len(b) & 1 else b'')
    body = chunk(b'fmt ', struct.pack('<HHIIHH', 1, ch, SR, SR * ch * 2, ch * 2, 16))
    if tref is not None:
        be = b''.join([b'\0' * 256, origin.encode().ljust(32, b'\0'), b'\0' * 32, start[0].encode(), start[1].encode(), struct.pack('<II', tref & 0xFFFFFFFF, tref >> 32), struct.pack('<H', 1), b'\0' * 64, b'\0' * 10, b'\0' * 180])
        body += chunk(b'bext', be)
    if ixml:
        x = '<?xml version="1.0"?><BWFXML><FILE_SET><TOTAL_FILES>%d</TOTAL_FILES><FAMILY_UID>%s</FAMILY_UID><FILE_SET_INDEX>%d</FILE_SET_INDEX></FILE_SET><TRACK_LIST>%s</TRACK_LIST></BWFXML>' % (
            ixml['total'], ixml['family'], ixml['index'], ''.join('<TRACK><NAME>%s</NAME></TRACK>' % n for n in ixml.get('names', [])))
        body += chunk(b'iXML', x.encode())
    body += chunk(b'data', pcm)
    open(path, 'wb').write(b'RIFF' + struct.pack('<I', 4 + len(body)) + b'WAVE' + body)


def video(path, dur, created=None):
    sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=10:d=%g' % dur, '-f', 'lavfi', '-i', 'sine=f=500:d=%g' % dur,
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest'] + (['-metadata', 'creation_time=' + created] if created else []) + [path])


def sh(a): subprocess.run(a, check=True, capture_output=True)


def cams(d, dur):
    for n in ('Acam.MP4', 'Ccam.MP4', 'Bcam_wide.MP4'): video(os.path.join(d, n), dur)


def probe(path):
    j = json.loads(subprocess.run([FP, '-v', 'error', '-show_entries', 'stream=duration_ts,channels:format=duration:format_tags=time_reference', '-of', 'json', path], capture_output=True, text=True).stdout)
    return j['streams'][0], j['format']


def run_np(*a):
    r = subprocess.run([PY, '-I', '-X', 'utf8', NP] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if r.returncode: raise AssertionError(r.stderr[-1500:])
    return json.loads(r.stdout.strip().splitlines()[-1]), r.stdout


class SeqNext(unittest.TestCase):
    def test_names(self):
        self.assertTrue(C.seq_next('261130_001_0001', '261130_001_0002'))
        self.assertTrue(C.seq_next('C0001', 'C0002'))
        self.assertTrue(C.seq_next('REC_0001S12', 'REC_0002S12'))
        self.assertTrue(C.seq_next('T01_A', 'T01_B'))
        self.assertFalse(C.seq_next('261130_001_0001', '261130_001_0003'))
        self.assertFalse(C.seq_next('261130_001_0001', '261130_002_0002'))     # 兩組數字都變＝不是續錄
        self.assertFalse(C.seq_next('261130_001', '261130_001_0001'))
        self.assertTrue(C.seq_next('261130_001', '261130_001_0001', bare_first=True))


class Judge(unittest.TestCase):
    N = SR * 20

    def a(self, name, **kw):
        d = {'name': name, 'sr': SR, 'channels': 4, 'bits': 24, 'nsamp': self.N, 'dur': 20.0, 'size': 10 ** 6}; d.update(kw); return d

    def test_rules(self):
        J = C.cont_judge
        j = J(self.a('X_0001.WAV', tref=0), self.a('X_0002.WAV', tref=self.N)); self.assertEqual((j['rel'], j['conf']), ('seamless', 0.95)); self.assertIn('時間碼無縫', '、'.join(j['why']))
        j = J(self.a('X_0001.WAV', tref=0), self.a('X_0002.WAV', tref=self.N + SR * 5)); self.assertEqual((j['rel'], j['gap_s']), ('gap', 5.0))
        j = J(self.a('X_0001.WAV', tref=0), self.a('X_0002.WAV', tref=self.N + SR * 4000)); self.assertEqual((j['rel'], j['skip'][:4]), (None, 'gap:'))   # 超過 30 分鐘＝另一次錄音
        j = J(self.a('Take1_Tr1.WAV', tref=0, channels=1), self.a('Take1_Tr2.WAV', tref=0, channels=1)); self.assertEqual(j['rel'], 'track')
        j = J(self.a('S_1.WAV', tref=0, channels=1), self.a('S_2.WAV', tref=0, channels=1)); self.assertEqual(j['rel'], 'track', '名字像續錄、但起點與長度相同＝分軌')
        j = J(self.a('X_0001.WAV', tref=0), self.a('X_0002.WAV', tref=self.N, sr=44100)); self.assertEqual((j['rel'], j['skip']), (None, 'format'))
        j = J(self.a('X_0001.WAV', tref=0), self.a('X_0002.WAV', tref=self.N, bits=32)); self.assertEqual((j['rel'], j['skip']), (None, 'format'))
        j = J(self.a('X_0001.WAV', tref=0, device='REC-A'), self.a('X_0002.WAV', tref=self.N, device='REC-B')); self.assertEqual((j['rel'], j['skip']), (None, 'device'))
        j = J(self.a('A.WAV', family='F1', findex=1), self.a('B.WAV', family='F1', findex=2)); self.assertEqual((j['rel'], j['conf']), ('seamless', 0.7))   # iXML FILE_SET 連號＝續錄最強證據；沒有時間資料當無縫
        j = J(self.a('Microphone 1.wav', channels=1), self.a('Microphone 2.wav', channels=1)); self.assertEqual((j['rel'], j['conf']), ('track', 0.6))   # 沒有時間資料、長度相同＝分軌，不是續錄
        self.assertEqual(J(self.a('P_1.wav'), self.a('P_2.wav'))['rel'], 'seamless')   # ivp3：4 聲道＝建議續錄
        j = J(self.a('A.WAV', family='F1', findex=1, tref=0), self.a('B.WAV', family='F1', findex=2, tref=self.N)); self.assertEqual(j['rel'], 'seamless'); self.assertIn('iXML', j['why'][0])
        j = J(self.a('X_0001.WAV', family='F1', tref=0), self.a('X_0002.WAV', family='F2', tref=self.N)); self.assertEqual(j['rel'], None)
        j = J(self.a('X_0001.WAV', start='2026-11-30T10:00:00'), self.a('X_0002.WAV', start='2026-11-30T10:00:20')); self.assertEqual(j['rel'], 'seamless'); self.assertLess(j['conf'], 0.95)
        j = J(self.a('X_0001.WAV', start='2026-11-30T10:00:00'), self.a('X_0002.WAV', start='2026-11-30T10:01:20')); self.assertEqual((j['rel'], j['gap_s']), ('gap', 60.0))
        j = J(self.a('X_0001.WAV', size=2 ** 32 - 1000), self.a('X_0002.WAV')); self.assertEqual((j['rel'], j['conf']), ('seamless', 0.55))
        j = J(self.a('X_0001.WAV'), self.a('X_0002.WAV', nsamp=SR * 5)); self.assertEqual((j['rel'], j['conf'], j['blind']), ('seamless', 0.55, True))   # ivp3：沒有時間資料、長度不同
        self.assertEqual(J(self.a('X_A.WAV', channels=1), self.a('X_B.WAV', channels=1, nsamp=SR * 5))['rel'], 'unsure')   # ivp3：只差字母
        j = J(self.a('X_Tr1.WAV', channels=1), self.a('X_Tr2.WAV', channels=1, nsamp=SR * 5)); self.assertEqual(j['rel'], 'unsure')
        j = J(self.a('X_0001.WAV', tref=0, size=2 ** 31 - 10), self.a('X_0002.WAV', tref=0, nsamp=SR * 3)); self.assertEqual(j['rel'], 'seamless', '每段時間碼都寫整次起點＋前段在上限')
        v = lambda n, s: {'name': n, 'w': 1920, 'h': 1080, 'fps': 30.0, 'dur': 100.0, 'start': s}
        j = J(v('C0001.MP4', '2026-11-30T10:00:00'), v('C0002.MP4', '2026-11-30T10:01:40'), 'video'); self.assertEqual(j['rel'], 'seamless')
        j = J(v('C0001.MP4', '2026-11-30T10:00:00'), v('C0002.MP4', '2026-11-30T10:02:40'), 'video'); self.assertEqual((j['rel'], j['gap_s']), ('gap', 60.0))

    def test_analyze_chain(self):
        an = C.rec_analyze([dict(self.a('d/X_0001.WAV', tref=0), rel='d/X_0001.WAV'), dict(self.a('d/X_0002.WAV', tref=self.N), rel='d/X_0002.WAV'),
                            dict(self.a('d/X_0003.WAV', tref=2 * self.N + SR * 7), rel='d/X_0003.WAV')])
        self.assertEqual(an['chains'][0]['parts'], ['d/X_0001.WAV', 'd/X_0002.WAV', 'd/X_0003.WAV']); self.assertEqual(an['chains'][0]['gaps'], [0.0, 7.0])


class Meta(unittest.TestCase):
    def test_wav_meta(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, 'x.wav')
        try:
            wav(p, [talk(2, 1), talk(2, 2)], tref=T0, ixml={'total': 2, 'family': 'FAM-1', 'index': 1, 'names': ['Host', 'Guest']}, origin='REC-X')
            m = C.wav_meta(p)
            self.assertEqual((m['sr'], m['channels'], m['bits'], m['nsamp'], m['tref']), (SR, 2, 16, 2 * SR, T0))
            self.assertEqual((m['family'], m['findex'], m['ftotal'], m['tracks'], m['originator'], m['start']), ('FAM-1', 1, 2, ['Host', 'Guest'], 'REC-X', '2026-11-30T10:00:00'))
            self.assertEqual(int(probe(p)[1]['tags']['time_reference']), T0, 'ffprobe 也讀得到（夾具格式正確）')
            self.assertEqual(C.wav_meta(os.path.join(ROOT, 'core', 'common.py')), {})
        finally: shutil.rmtree(d, True)


class Project(unittest.TestCase):
    D1, D2 = 32.0, 20.0

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='f6join_'); cls.pd = os.path.join(cls.tmp, 'projects'); os.makedirs(cls.pd)
        D1, D2, n1 = cls.D1, cls.D2, int(cls.D1 * SR)
        def fold(name, dur):
            d = os.path.join(cls.tmp, name); os.makedirs(d); cams(d, dur); return d
        cls.a = fold('a_tracks', D1)                       # (a) 每軌一檔＋MIX，Tr3 只有底噪
        A1, A2 = talk(D1, 1), talk(D1, 2)
        wav(os.path.join(cls.a, 'TAKE7_Tr1.WAV'), [A1], T0); wav(os.path.join(cls.a, 'TAKE7_Tr2.WAV'), [A2], T0); wav(os.path.join(cls.a, 'TAKE7_Tr3.WAV'), [noise(D1, db=-40)], T0)
        wav(os.path.join(cls.a, 'TAKE7_MIX.WAV'), [(A1 + A2) * 0.6, (A1 + A2) * 0.6], T0)
        cls.b = fold('b_poly', D1 + D2)                    # (b) poly 4 聲道被切兩段：第 3 軌沒插麥、第 4 軌只有底噪
        P = [talk(D1 + D2, 3), talk(D1 + D2, 4), np.zeros(int((D1 + D2) * SR)), noise(D1 + D2)]
        wav(os.path.join(cls.b, 'REC_001_0001.WAV'), [c[:n1] for c in P], T0); wav(os.path.join(cls.b, 'REC_001_0002.WAV'), [c[n1:] for c in P], T0 + n1)
        cls.c = fold('c_both', D1 + D2)                    # (c) 每軌一檔、每軌都被切段
        for k in (1, 2):
            x = talk(D1 + D2, 10 + k); wav(os.path.join(cls.c, 'REC_001_Tr%d_0001.WAV' % k), [x[:n1]], T0); wav(os.path.join(cls.c, 'REC_001_Tr%d_0002.WAV' % k), [x[n1:]], T0 + n1)
        cls.d = fold('d_unsure', D1)                       # (d) 名字連號、沒有任何時間資料、長度不同、不在上限
        wav(os.path.join(cls.d, 'voice_Tr1.WAV'), [talk(D1, 5)]); wav(os.path.join(cls.d, 'voice_Tr2.WAV'), [talk(D1 - 8, 6)])
        cls.e1 = fold('e_dualmic', D1); wav(os.path.join(cls.e1, 'interview.WAV'), [talk(D1, 7) + 0.1 * talk(D1, 8), talk(D1, 8) + 0.1 * talk(D1, 7)], T0)   # (e) 左右各一支麥
        cls.e2 = fold('e_stereo', D1); x = talk(D1, 9); wav(os.path.join(cls.e2, 'room.WAV'), [x, x * 0.95], T0)                                  # 一般立體聲（左右幾乎一樣）
        cls.e3 = fold('e_mono', D1); wav(os.path.join(cls.e3, 'lav.WAV'), [talk(D1, 10)], T0)
        cls.g = fold('gap', D1 + D2 + 5)                   # 斷掉重開：停 5 秒
        P = [talk(D1 + D2 + 5, 13), talk(D1 + D2 + 5, 14), talk(D1 + D2 + 5, 15)]; n2 = n1 + 5 * SR
        wav(os.path.join(cls.g, 'REC_001_0001.WAV'), [c[:n1] for c in P], T0); wav(os.path.join(cls.g, 'REC_001_0002.WAV'), [c[n2:] for c in P], T0 + n2)
        tmp = os.path.join(cls.tmp, 'field.wav'); wav(tmp, [sum(P)])      # 相機一直在錄：收得到現場聲
        for n in ('Acam.MP4', 'Ccam.MP4', 'Bcam_wide.MP4'):
            os.remove(os.path.join(cls.g, n)); sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=10:d=%g' % (D1 + D2 + 5), '-i', tmp, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(cls.g, n)])
        cls.v = os.path.join(cls.tmp, 'v_cam'); os.makedirs(cls.v)   # 相機三段：C0001 →（無縫）C0002 →（停 60 秒）C0003
        for n, c in (('Acam.MP4', '2026-11-30T10:00:00Z'), ('Wide.MP4', '2026-11-30T10:00:00Z')): video(os.path.join(cls.v, n), 130, c)
        video(os.path.join(cls.v, 'C0001.MP4'), 40, '2026-11-30T10:00:00Z'); video(os.path.join(cls.v, 'C0002.MP4'), 30, '2026-11-30T10:00:40Z'); video(os.path.join(cls.v, 'C0003.MP4'), 40, '2026-11-30T10:02:10Z')
        wav(os.path.join(cls.v, 'mix.WAV'), [talk(130, 16), talk(130, 16)], T0)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def sug(self, d):
        j, _ = run_np('--suggest', '--media', d, '--mode', 'talk'); return j, [r for r in j['rows'] if r['kind'] == 'audio' and r.get('stream') is None]

    def build(self, d, name):
        res, _ = run_np('--media', d, '--mode', 'talk', '--dir', self.pd, '--name', name)
        return res, C.load_json(os.path.join(res['project'], 'project.json'))

    def test_a_tracks(self):
        j, aud = self.sug(self.a); by = {r['name']: r for r in aud}
        self.assertEqual(by['TAKE7_MIX.WAV']['role'], 'main')
        self.assertEqual({n for n, r in by.items() if r['role'] == 'speaker'}, {'TAKE7_Tr1.WAV', 'TAKE7_Tr2.WAV'})
        self.assertEqual((by['TAKE7_Tr3.WAV']['role'], by['TAKE7_Tr3.WAV'].get('silent')), ('unused', True)); self.assertIn('底噪', by['TAKE7_Tr3.WAV']['reason'])
        self.assertIn('同一次錄音', by['TAKE7_Tr1.WAV']['reason'])
        self.assertFalse(any(r['role'] == 'more' for r in aud), '分軌不是續錄')
        res, spec = self.build(self.a, 'a')
        self.assertEqual(len(spec['podcast']['speakers']), 2); self.assertEqual(spec['media']['audio_check'].get('TAKE7_Tr3.WAV'), {'silent': [-1]})

    def test_b_poly(self):
        j, aud = self.sug(self.b)
        more = [r for r in aud if r['role'] == 'more']
        self.assertEqual([(r['name'], r['of']) for r in more], [('REC_001_0002.WAV', 'REC_001_0001.WAV')]); self.assertIn('時間碼無縫', more[0]['reason'])
        head = [r for r in aud if r['name'] == 'REC_001_0001.WAV']
        self.assertTrue(all(r.get('joined') == 2 and abs(r['dur'] - (self.D1 + self.D2)) < 0.05 for r in head))
        self.assertEqual(sorted(r['channel'] for r in head if r['role'] == 'speaker'), [0, 1])
        self.assertEqual(sorted(r['channel'] for r in head if r.get('silent')), [2, 3])
        res, spec = self.build(self.b, 'b'); pc = spec['podcast']
        jf = os.path.join(res['project'], 'audio', 'REC_001_0001.WAV').replace('\\', '/')
        self.assertEqual({(s['audio']['file'], s['audio'].get('channel')) for s in pc['speakers']}, {(jf, 0), (jf, 1)})
        self.assertEqual([os.path.basename(p) for p in pc['audio_joins'][0]['parts']], ['REC_001_0001.WAV', 'REC_001_0002.WAV'])
        st, fm = probe(jf)
        self.assertEqual(int(st['duration_ts']), int((self.D1 + self.D2) * SR)); self.assertEqual(int(fm['tags']['time_reference']), T0)
        self.assertEqual(C.wav_meta(os.path.join(self.b, 'REC_001_0001.WAV'))['nsamp'], int(self.D1 * SR), '原始檔不動')
        self.assertEqual(spec['media']['audio_check'], {'REC_001_0001.WAV': {'silent': [2, 3]}})
        self.assertFalse(any('還沒指定' in n for n in res['notes']), res['notes'])
        m = os.path.getmtime(jf)
        run_np('--project', res['project'], '--rescan')
        self.assertEqual(os.path.getmtime(jf), m, '素材沒變不重做')
        self.assertEqual(C.load_json(os.path.join(res['project'], 'project.json'))['podcast']['audio_joins'], pc['audio_joins'])
        j2, _ = run_np('--suggest', '--project', res['project'])                       # 既有專案重開確認視窗：續錄列照舊
        self.assertEqual([(r['name'], r['role'], r.get('of')) for r in j2['rows'] if r['name'] == 'REC_001_0002.WAV'], [('REC_001_0002.WAV', 'more', 'REC_001_0001.WAV')])

    def test_c_both(self):
        j, aud = self.sug(self.c)
        self.assertEqual(sorted((r['name'], r['of']) for r in aud if r['role'] == 'more'), [('REC_001_Tr1_0002.WAV', 'REC_001_Tr1_0001.WAV'), ('REC_001_Tr2_0002.WAV', 'REC_001_Tr2_0001.WAV')])
        res, spec = self.build(self.c, 'c'); pc = spec['podcast']
        self.assertEqual(len(pc['speakers']), 2); self.assertEqual(len(pc['audio_joins']), 2)
        for s in pc['speakers']:
            self.assertIn('/audio/', s['audio']['file']); self.assertEqual(int(probe(s['audio']['file'])[0]['duration_ts']), int((self.D1 + self.D2) * SR))

    def test_d_unsure(self):
        j, aud = self.sug(self.d); by = {r['name']: r for r in aud}
        self.assertEqual({r['role'] for r in aud}, {'speaker'}, '判斷不了＝兩個都當獨立檔')
        self.assertTrue(by['voice_Tr2.WAV'].get('unsure')); self.assertLessEqual(by['voice_Tr2.WAV']['conf'], 0.5); self.assertIn('判斷不了', by['voice_Tr2.WAV']['reason'])
        self.assertTrue(any(n.startswith('判斷不了') for n in j['notes']))
        res, spec = self.build(self.d, 'd')
        self.assertTrue(spec['media']['audio_check']['voice_Tr2.WAV']['unsure']); self.assertEqual(spec['podcast']['audio_joins'], [])

    def test_e_stereo_mono(self):
        _, aud = self.sug(self.e1); self.assertEqual(sorted(r['channel'] for r in aud if r['role'] == 'speaker'), [0, 1], aud)
        _, aud = self.sug(self.e2); sp = [r for r in aud if r['role'] in ('speaker', 'main')]; self.assertEqual(len(sp), 1, aud); self.assertIsNone(sp[0]['channel'])
        _, aud = self.sug(self.e3); self.assertEqual([(r['role'], r['channel']) for r in aud], [('speaker', None)])

    def test_gap_restart(self):
        j, aud = self.sug(self.g)
        more = [r for r in aud if r['role'] == 'more']; self.assertEqual(len(more), 1); self.assertIn('中斷後重開', more[0]['reason'])
        res, spec = self.build(self.g, 'g')
        jf = spec['podcast']['audio_joins'][0]['file']
        self.assertEqual(int(probe(jf)[0]['duration_ts']), int((self.D1 + self.D2 + 5) * SR), '空檔 5 秒補靜音')
        self.assertTrue(any('空檔 5.0 秒' in n for n in res['notes']), res['notes'])

    def test_video_chain(self):
        j, _ = self.sug(self.v); by = {r['name']: r for r in j['rows'] if r['kind'] == 'video'}
        self.assertEqual((by['C0002.MP4']['role'], by['C0002.MP4']['of']), ('more', 'C0001.MP4')); self.assertIn('無縫續錄', by['C0002.MP4']['reason'])
        self.assertEqual((by['C0003.MP4']['role'], by['C0003.MP4']['of']), ('more', 'C0001.MP4')); self.assertIn('停錄 60 秒', by['C0003.MP4']['reason'])
        res, spec = self.build(self.v, 'v')
        self.assertEqual(sorted((c['file'], c['of']) for c in spec['podcast']['cameras'] if c.get('role') == 'more'), [('C0002.MP4', 'C0001.MP4'), ('C0003.MP4', 'C0001.MP4')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
