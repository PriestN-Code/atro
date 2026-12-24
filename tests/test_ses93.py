"""ses93：一個資料夾兩場錄影（flow90 L15）＋影片多條音軌（L13）的測試（需要 ffmpeg）。
python -I -X utf8 tests/test_ses93.py            （約 1 分鐘）
SES93_UPDATE=1 python -I -X utf8 tests/test_ses93.py   重寫快照 tests/fixtures/ses93_snapshots.json（改規則後先看 diff 再提交）

夾具 desktop/fixtures/ses93_fixture.sh：F5 兩場（11/10 40 秒、11/11 60 秒，bext／creation_time）、F5b 同一場停錄重開（10 分鐘間隔，不算兩場）、F9 影片 2 條音軌（機頂麥＋XLR）、F9b MXF 每聲道一條 stream。
Snapshot：每組 --suggest 的（檔、stream、聲道、角色、是否標黃）＋各場摘要。
Engine：命令列 --media 選最完整那場並記 notes；--session 換場；--files 只掃一場；assign 寫 audio.stream；main_audio.stream 實體化。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
PY = sys.executable; FF = C.load_tools().get('ffmpeg', 'ffmpeg'); NP = os.path.join(ROOT, 'core', 'new_project.py')
SNAP = os.path.join(ROOT, 'tests', 'fixtures', 'ses93_snapshots.json')


def run(args, ok=True):
    r = subprocess.run([PY, '-I', '-X', 'utf8'] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT)
    if ok: assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def last_json(out): return json.loads(out.strip().splitlines()[-1])


def suggest(d, mode='talk', extra=()): return last_json(run([NP, '--suggest', '--media', d, '--mode', mode] + list(extra)).stdout)


def compact(sg):
    low, ex = sg['low_conf'], sg['excl_conf']
    rows = sorted(([r['rel'], r.get('stream'), r.get('channel'), r['role'], r['conf'] < (ex if r['role'] == 'unused' else low)] for r in sg['rows']), key=lambda x: json.dumps(x, ensure_ascii=False))
    return {'rows': rows, 'sessions': [[s['label'], s['dur'], len(s['files'])] for s in sg['sessions']], 'session': sg['session']}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='ses93_'); cls.D = os.path.join(cls.tmp, 'fx')
        subprocess.run(['bash', os.path.join(ROOT, 'desktop', 'fixtures', 'ses93_fixture.sh'), cls.D], check=True, capture_output=True, env=dict(os.environ, FFMPEG=FF))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def new(self, media, extra=()):
        out = os.path.join(self.tmp, 'proj_%s_%d' % (os.path.basename(media), len(os.listdir(self.tmp)))); j = last_json(run([NP, '--media', media, '--dir', out] + list(extra)).stdout)
        return j, json.load(open(os.path.join(j['project'], 'project.json'), encoding='utf-8'))

    def files(self, l):
        f = os.path.join(self.tmp, 'f_%d.json' % len(os.listdir(self.tmp))); json.dump(l, open(f, 'w', encoding='utf-8')); return f


class Snapshot(Base):
    def test_snapshots(self):
        got = {c: compact(suggest(os.path.join(self.D, c))) for c in ('F5', 'F5b', 'F9', 'F9b')}; got['F5|session0'] = compact(suggest(os.path.join(self.D, 'F5'), 'talk', ['--session', '0']))
        if os.environ.get('SES93_UPDATE'):
            json.dump(got, open(SNAP, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True); open(SNAP, 'a').write('\n'); self.skipTest('快照已更新')
        want = json.load(open(SNAP, encoding='utf-8'))
        for k in sorted(set(got) | set(want)): self.assertEqual(got.get(k), want.get(k), '快照不符：' + k)


class Sessions(Base):   # L15
    def test_two_sessions(self):
        sg = suggest(os.path.join(self.D, 'F5')); self.assertEqual(len(sg['sessions']), 2); self.assertEqual(sg['session'], 1)         # 預設最長（11/11 的 60 秒）
        role = {r['rel']: r for r in sg['rows']}
        for f in ('A.wav', 'B.wav', 'Mix.wav', 'wide.mp4', 'close_a.mp4'):
            self.assertNotEqual(role['ep2/' + f]['role'], 'unused'); r = role['ep1/' + f]
            self.assertEqual((r['role'], r['conf'], r['reason'].startswith('另一場錄影（11/10 10:00）')), ('unused', 0.5, True))      # 其他場：不使用、理由、標黃（0.5 < 0.9）
        self.assertTrue(any(n.startswith('這個資料夾看起來有 2 場錄影') for n in sg['notes']))
        sg0 = suggest(os.path.join(self.D, 'F5'), 'talk', ['--session', '0']); self.assertEqual(sg0['session'], 0)                    # 切換重算預選
        r0 = {r['rel']: r['role'] for r in sg0['rows']}; self.assertEqual((r0['ep1/wide.mp4'], r0['ep2/wide.mp4'], r0['ep1/Mix.wav'], r0['ep2/Mix.wav']), ('wide', 'unused', 'main', 'unused'))
        self.assertEqual(sorted(sg['sessions'][1]['files']), ['ep2/A.wav', 'ep2/B.wav', 'ep2/Mix.wav', 'ep2/close_a.mp4', 'ep2/wide.mp4'])

    def test_restart_same_session_not_new(self):   # 同一場停錄重開（間隔 < 30 分鐘）不算新場
        sg = suggest(os.path.join(self.D, 'F5b')); self.assertEqual(sg['sessions'], []); self.assertFalse(any('另一場' in r['reason'] for r in sg['rows']))

    def test_cli_picks_longest_and_notes(self):   # 不經視窗的入口：選最完整那場，notes 記一筆
        j, pj = self.new(os.path.join(self.D, 'F5'))
        self.assertEqual(sorted(s['name'] for s in pj['podcast']['speakers']), ['A', 'B']); self.assertTrue(all('/ep2/' in s['audio']['file'] for s in pj['podcast']['speakers'])); self.assertTrue(pj['podcast']['main_audio']['file'].endswith('ep2/Mix.wav'))
        self.assertTrue(any(n.startswith('這個資料夾看起來有 2 場錄影') for n in pj['notes'])); self.assertEqual(pj['podcast']['wide']['camera'], 'ep2/wide.mp4')

    def test_split_by_files_and_name(self):   # 每場各建一個專案：--files 限定一場、--name 加 _場N
        a = self.new(os.path.join(self.D, 'F5'), ['--files', self.files(['ep1/wide.mp4', 'ep1/close_a.mp4', 'ep1/A.wav', 'ep1/B.wav', 'ep1/Mix.wav']), '--name', 'F5_場1'])
        self.assertTrue(a[0]['project'].endswith('_F5_場1')); self.assertEqual(a[0]['name'], 'F5_場1'); self.assertEqual(a[1]['podcast']['wide']['camera'], 'ep1/wide.mp4')
        self.assertFalse(any(n.startswith('這個資料夾看起來有') for n in a[1].get('notes') or []))      # 單一場的專案不再有多場提示
        self.assertEqual(sorted(s['name'] for s in a[1]['podcast']['speakers']), ['A', 'B'])


class Streams(Base):   # L13
    def test_probe_streams(self):
        with open(NP, encoding='utf-8') as fh: src = fh.read()
        i = src.index('def probe_file('); j = src.index('\ndef ', i + 10)
        import re, types
        ns = {'subprocess': subprocess, 're': re, 'json': json, '_tools': C.load_tools}; exec(src[i:j], ns)
        o = ns['probe_file'](os.path.join(self.D, 'F9', 'wide.mp4')); self.assertEqual([s['index'] for s in o['astreams']], [0, 1]); self.assertEqual([s['channels'] for s in o['astreams']], [1, 1]); self.assertEqual(o['channels'], 1)
        o = ns['probe_file'](os.path.join(self.D, 'F9b', 'cam.mxf')); self.assertEqual(len(o['astreams']), 4); self.assertTrue(all(s['channels'] == 1 for s in o['astreams']))
        self.assertEqual(ns['probe_file'](os.path.join(self.D, 'F9', 'close.mp4'))['astreams'][0]['index'], 0)

    def test_rows(self):
        sg = suggest(os.path.join(self.D, 'F9')); st = {r['stream']: r for r in sg['rows'] if r.get('stream') is not None}
        self.assertEqual(sorted(st), [0, 1]); self.assertEqual((st[0]['role'], st[1]['role']), ('unused', 'speaker')); self.assertIn('機頂麥', st[0]['reason'])
        self.assertTrue(st[0]['conf'] < 0.9 and st[1]['conf'] < 0.6)                                      # 兩列都標黃
        self.assertTrue(all(r['kind'] == 'audio' and r['rel'] == 'wide.mp4' for r in st.values())); self.assertIsNone(sg['hint'])
        sg = suggest(os.path.join(self.D, 'F9b')); st = {r['stream']: r['role'] for r in sg['rows'] if r.get('stream') is not None}
        self.assertEqual(st, {0: 'unused', 1: 'speaker', 2: 'speaker', 3: 'unused'})                     # ivp3：第 4 條沒聲音：列成無聲軌（視窗收合）
        self.assertTrue(next(r for r in sg['rows'] if r.get('stream') == 3)['silent']); cam = next(r for r in sg['rows'] if r['rel'] == 'cam.mxf' and r['role'] == 'close'); self.assertEqual(cam['speaker'], '講話者1')

    def test_assign_writes_stream(self):
        j, pj = self.new(os.path.join(self.D, 'F9b')); sp = pj['podcast']['speakers']
        self.assertEqual(sorted((s['audio']['file'].rsplit('/', 1)[-1], s['audio']['stream']) for s in sp), [('cam.mxf', 1), ('cam.mxf', 2)]); self.assertTrue(all('channel' not in s['audio'] for s in sp))
        self.assertEqual(next(s for s in sp if s['audio']['stream'] == 1)['camera'], 'cam.mxf')                  # 影片自己的 XLR＝它自己的特寫
        # 確認視窗送回來的 items 帶 stream → 專案一樣；overlay_current（重開確認視窗）認得 stream
        items = [{'rel': 'cam.mxf', 'stream': 2, 'channel': None, 'role': 'speaker', 'speaker': '嘉賓'}, {'rel': 'cam.mxf', 'stream': 1, 'channel': None, 'role': 'unused', 'speaker': ''}, {'rel': 'cam.mxf', 'channel': None, 'role': 'wide', 'speaker': ''}]
        af = os.path.join(self.tmp, 'assign.json'); json.dump({'items': items}, open(af, 'w', encoding='utf-8'))
        j, pj = self.new(os.path.join(self.D, 'F9b'), ['--assign', af]); self.assertEqual([(s['name'], s['audio']['stream']) for s in pj['podcast']['speakers']], [('嘉賓', 2)])
        self.assertEqual(pj['media_map']['items'][0]['stream'], 2)
        sg = suggest(os.path.join(self.D, 'F9b'), 'talk', ['--project', j['project']]); r = {(x['rel'], x.get('stream')): x['role'] for x in sg['rows']}
        self.assertEqual((r[('cam.mxf', 2)], r[('cam.mxf', 1)], r[('cam.mxf', 0)]), ('speaker', 'unused', 'unused'))

    def test_main_audio_stream(self):   # main_audio.stream：影片第 N 條音軌實體化成主混音（av_sync／automix 已認 stream，這裡補主混音）
        j, pj = self.new(os.path.join(self.D, 'F9')); proj = j['project']
        pj['podcast']['main_audio'] = {'file': os.path.join(self.D, 'F9', 'wide.mp4'), 'stream': 1}; spec = pj
        out = C.main_audio(spec, proj); self.assertTrue(out.endswith('main_aligned.wav'), out)
        r = subprocess.run([FF, '-nostdin', '-v', 'info', '-i', out, '-af', 'astats=metadata=0', '-f', 'null', '-'], capture_output=True, text=True); import re
        db = float(re.findall(r'RMS level dB:\s*(-?[\d.]+)', r.stderr)[-1]); self.assertGreater(db, -20)      # 第 2 條（XLR，440 Hz 大聲）；第 1 條約 -27 dB
        spec['podcast']['main_audio']['stream'] = 0; out0 = C.main_audio(spec, proj)
        r = subprocess.run([FF, '-nostdin', '-v', 'info', '-i', out0, '-af', 'astats=metadata=0', '-f', 'null', '-'], capture_output=True, text=True)
        self.assertLess(float(re.findall(r'RMS level dB:\s*(-?[\d.]+)', r.stderr)[-1]), db - 8)                  # 簽章含 stream：換條就重做


class Clock(unittest.TestCase):   # who104：相機時鐘錯（單支影片自成一場、長度跟另一場差 <0.2%）→ 併回同一場
    def ds(self, items):
        with open(NP, encoding='utf-8') as fh: src = fh.read()
        i = src.index('def detect_sessions('); j = src.index('\ndef ', i + 10)
        import datetime as dt
        ns = {'dt': dt, 'SESS_MIN_S': 5.0, 'SESS_GAP_S': 1800.0, 'name_hit': lambda k, n: False, 'export_kind': lambda n: '', 'LAST_SESS': {}, 'common': C,
              'local_dt_': lambda s: dt.datetime.fromisoformat(s) if s else None}
        exec(src[i:j], ns); return ns['detect_sessions'](items), ns['LAST_SESS']
    def it(self, rel, kind, dur, created, ch=2): return {'rel': rel, 'name': rel, 'kind': kind, 'ok': True, 'dur': dur, 'w': 1920, 'h': 1080, 'channels': ch, 'created': created}
    def test_wrong_clock_merged(self):
        base = [self.it('A7S.MP4', 'video', 980.98, '2026-08-21T08:42:40+00:00'), self.it('FX3_B.MP4', 'video', 980.98, '2026-08-21T08:44:34+00:00'), self.it('mix.wav', 'audio', 980.56, '2026-08-21T08:43:00+00:00')]
        (se, d), L = self.ds(base + [self.it('FX3_A.MP4', 'video', 980.98, '2026-08-21T07:33:23+00:00')])
        self.assertEqual(se, []); self.assertIn('FX3_A.MP4', L['clock']); self.assertTrue(60 <= L['clock']['FX3_A.MP4'] <= 75)
        (se, d), L = self.ds(base + [self.it('other.MP4', 'video', 600.0, '2026-08-21T07:00:00+00:00')])   # 長度不同＝真的另一場
        self.assertEqual(len(se), 2); self.assertEqual(L['clock'], {})


class Rules(unittest.TestCase):
    def test_mxf_in_scan_rules(self):
        for mode in ('talk', 'reel'): self.assertIn('.mxf', C.scan_ext(mode)[0])
        sj = json.load(open(os.path.join(ROOT, 'core', 'scan_rules.json'), encoding='utf-8')); self.assertIn('.mxf', sj['talk']['video']); self.assertIn('.mxf', sj['reel']['video'])


if __name__ == '__main__': unittest.main()
