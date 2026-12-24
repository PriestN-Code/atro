"""flow92：單一判斷引擎＋一致掃描 的測試（需要 ffmpeg；掃描比對需要 node，沒有就跳過那兩項）。
python -I -X utf8 tests/test_flow92.py            （全部，約 1 分鐘）
FLOW92_UPDATE=1 python -I -X utf8 tests/test_flow92.py   重寫快照 tests/fixtures/flow92_snapshots.json（改規則後先看 diff 再提交）

Snapshot：desktop/fixtures/flow92_fixture.sh 的 F1／F2／F3／F7／F8／F11／F12，每組固定 --suggest 輸出（每個檔的角色＋是否標黃＋不支援清單＋版面不符提示）。
Parity：同一個夾具資料夾，Python（common.scan_media）與 JS（desktop/scan_rules.js，async＋sync）掃描結果一致（talk／reel 兩種）。
Engine：命令列 --media（不經確認視窗）＝跑 suggest_rows 照建議 assign（poly 一個聲道一位講話者、不是一個 wav 一位）；低信心寫進 project.json notes／import_pending；不寫 media_map。
Names：media_map 比對 NFC（NFD 寫法的檔名對得上）。"""
import json, os, shutil, subprocess, sys, tempfile, unicodedata, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
PY = sys.executable; FF = C.load_tools().get('ffmpeg', 'ffmpeg'); NP = os.path.join(ROOT, 'core', 'new_project.py')
SNAP = os.path.join(ROOT, 'tests', 'fixtures', 'flow92_snapshots.json')
NODE = shutil.which('node') or shutil.which('node.exe')


def run(args, ok=True):
    r = subprocess.run([PY, '-I', '-X', 'utf8'] + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT)
    if ok: assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    return r


def last_json(out): return json.loads(out.strip().splitlines()[-1])


def suggest(d, mode, files=None):
    a = [NP, '--suggest', '--media', d, '--mode', mode]
    if files is not None:
        f = os.path.join(os.path.dirname(d), 'files_%s.json' % os.path.basename(d)); json.dump(files, open(f, 'w', encoding='utf-8')); a += ['--files', f]
    return last_json(run(a).stdout)


def compact(sg):
    """快照格式：每個檔 [rel, 聲道, 角色, 是否標黃]，不支援清單，版面不符提示的類型。"""
    low, ex = sg['low_conf'], sg['excl_conf']
    rows = sorted([r['rel'], r.get('channel'), r['role'], r['conf'] < (ex if r['role'] == 'unused' else low)] for r in sg['rows'])
    return {'rows': rows, 'unsupported': sorted(u['rel'] for u in sg['unsupported']), 'hint': (sg.get('hint') or {}).get('kind')}


CASES = [('F1', 'talk'), ('F2', 'talk'), ('F3', 'talk'), ('F7', 'talk'), ('F8', 'talk'), ('F8', 'reel'), ('F11', 'talk', ['pick_1.mp4', 'pick_2.mp4']),
         ('F12/talk_like', 'reel'), ('F12/talk_like', 'talk'), ('F12/reel_like', 'talk'), ('F12/reel_like', 'reel')]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='flow92_'); cls.D = os.path.join(cls.tmp, 'fx')
        subprocess.run(['bash', os.path.join(ROOT, 'desktop', 'fixtures', 'flow92_fixture.sh'), cls.D], check=True, capture_output=True, env=dict(os.environ, FFMPEG=FF))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)


class Snapshot(Base):
    def test_snapshots(self):
        got = {}
        for c in CASES:
            key = '%s|%s%s' % (c[0], c[1], '|files' if len(c) > 2 else ''); got[key] = compact(suggest(os.path.join(self.D, c[0]), c[1], c[2] if len(c) > 2 else None))
        if os.environ.get('FLOW92_UPDATE'):
            json.dump(got, open(SNAP, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, sort_keys=True); open(SNAP, 'a').write('\n'); self.skipTest('快照已更新')
        want = json.load(open(SNAP, encoding='utf-8'))
        for k in sorted(set(got) | set(want)): self.assertEqual(got.get(k), want.get(k), '快照不符：' + k)

    def test_expectations(self):   # 夾具要驗的重點（不靠快照也要成立）
        f2 = compact(suggest(os.path.join(self.D, 'F2'), 'talk'))['rows']
        role = {r[0]: r[2] for r in f2}
        self.assertEqual(role['Microphone 1.wav'], 'speaker'); self.assertEqual(role['Microphone 2.wav'], 'speaker'); self.assertNotEqual(role['A001_4K.mov'], 'unused'); self.assertNotEqual(role['cam_right.mp4'], 'unused')
        self.assertEqual(compact(suggest(os.path.join(self.D, 'F7'), 'talk'))['unsupported'], ['360.insv', 'shot.braw'])
        f11 = compact(suggest(os.path.join(self.D, 'F11'), 'talk', ['pick_1.mp4', 'pick_2.mp4']))['rows']; self.assertEqual(sorted({r[0] for r in f11}), ['pick_1.mp4', 'pick_2.mp4'])   # ivp3：只有相機＝同一支影片另有講話者候選列
        self.assertEqual(compact(suggest(os.path.join(self.D, 'F12/talk_like'), 'reel'))['hint'], 'talk')      # L14：長片＋分軌在短片版面 → 提示改訪談
        self.assertEqual(compact(suggest(os.path.join(self.D, 'F12/reel_like'), 'talk'))['hint'], 'reel')      # 手機直式短片在訪談版面 → 提示改短片
        self.assertIsNone(compact(suggest(os.path.join(self.D, 'F12/talk_like'), 'talk'))['hint'])


class Deep(Base):
    def test_card_whitelist_and_proxies(self):   # L12／L18
        L = {x['rel'] for x in C.scan_media(os.path.join(self.D, 'F8'), 'talk') if x['kind'] == 'video'}
        self.assertEqual(L, {'top.mp4', 'CARD/PRIVATE/AVCHD/BDMV/STREAM/00000.MTS', 'CARD/PRIVATE/M4ROOT/CLIP/C0001.MP4', 'CARD/DCIM/100MSDCF/DSC00001.MP4'})   # SUB／proxy／LRV／超過三層的一般資料夾都不在
        self.assertFalse(any('SUB' in r or 'proxy' in r.lower() or r.lower().endswith('.lrv') or 'too_deep' in r for r in L))


@unittest.skipUnless(NODE, '沒有 node')
class Parity(Base):
    def js(self, d, mode, sync=False):
        r = subprocess.run([NODE, os.path.join(ROOT, 'desktop', 'scan_rules.js'), d, mode] + (['sync'] if sync else []), capture_output=True, text=True, encoding='utf-8', cwd=ROOT); assert r.returncode == 0, r.stderr
        return sorted(tuple(x) for x in json.loads(r.stdout))

    def test_python_js_same(self):
        dirs = ['F1', 'F2', 'F3', 'F7', 'F8', 'F11', 'F12']
        # 再加一個混合資料夾：隱藏檔、Kacha專案、專案資料夾裡的 reel／talk、.xmp、大寫副檔名、.avi／.mkv（短片收、訪談不支援）、照片
        m = os.path.join(self.tmp, 'mixed'); os.makedirs(os.path.join(m, '.hidden')); os.makedirs(os.path.join(m, 'Kacha專案')); os.makedirs(os.path.join(m, 'sub', 'proxy')); os.makedirs(os.path.join(m, '專案A', 'reel'))
        for rel in ['a.MP4', '.b.mp4', '.hidden/c.mp4', 'Kacha專案/d.mp4', 'sub/e.mov', 'sub/proxy/f.mp4', 'x.avi', 'y.mkv', 'p.jpg', 'q.GIF', 'r.xmp', 'n.ts', 'x.braw', 'z.opus', '專案A/g.mp4', '專案A/project.json', '專案A/reel/h.mp4', 'v.wav']:
            open(os.path.join(m, rel), 'wb').write(b'x')
        for d in [os.path.join(self.D, x) for x in dirs] + [m]:
            for mode in ('talk', 'reel'):
                py = sorted((x['rel'], x['kind']) for x in C.scan_media(d, mode))
                self.assertEqual(py, self.js(d, mode), '%s %s（async）' % (d, mode)); self.assertEqual(py, self.js(d, mode, True), '%s %s（sync）' % (d, mode))
        pm = {x['rel']: x['kind'] for x in C.scan_media(m, 'reel')}
        self.assertEqual(pm.get('x.avi'), 'video'); self.assertEqual(pm.get('q.GIF'), 'image'); self.assertNotIn('n.ts', pm); self.assertNotIn('專案A/reel/h.mp4', pm); self.assertIn('專案A/g.mp4', pm)
        self.assertEqual({x['rel']: x['kind'] for x in C.scan_media(m, 'talk')}['x.avi'], 'unsup')

    def test_reel_only_folder_is_not_empty(self):
        """短片版面開資料夾：只有 mkv／webm／3gp／m2ts／照片也要算有素材（回歸：countMedia 曾用比 reel 少的副檔名清單，被當成「沒有影音檔」）。
        同一份 scan_rules.json：Python／JS 掃描一致；main.js 的 countMedia 只經 SR.listMedia、不自帶副檔名清單。"""
        exts = ['mkv', 'webm', '3gp', 'm2ts', 'jpg', 'heic', 'png']
        for e in exts:
            d = os.path.join(self.tmp, 'only_' + e); os.makedirs(d); open(os.path.join(d, 'a.' + e), 'wb').write(b'x')
            reel = C.scan_media(d, 'reel'); self.assertEqual(len(reel), 1, e); self.assertIn(reel[0]['kind'], ('video', 'image'), e)
            self.assertEqual(sorted((x['rel'], x['kind']) for x in reel), self.js(d, 'reel'), e)
            self.assertEqual(sorted((x['rel'], x['kind']) for x in reel), self.js(d, 'reel', True), e)
        src = open(os.path.join(ROOT, 'desktop', 'main.js'), encoding='utf-8').read(); i = src.index('async function countMedia(dir)'); body = src[i:src.index('\n}', i)]
        self.assertIn("SR.listMedia(dir, LAYOUT === 'reel' ? 'reel' : 'talk')", body); self.assertNotRegex(body, r"\.(mkv|mp4|webm)")

    def test_reel_data_uses_same_rules(self):
        import reel_data
        for d in ('F8', 'F12/reel_like'):
            self.assertEqual(sorted(t[0] for t in reel_data.scan(os.path.join(self.D, d))), sorted(x['rel'] for x in C.scan_media(os.path.join(self.D, d), 'reel') if x['kind'] in ('video', 'image')))


class Engine(Base):
    def new(self, media, mode='talk', extra=()):
        out = os.path.join(self.tmp, 'proj_' + os.path.basename(media) + '_' + mode); shutil.rmtree(out, True)
        j = last_json(run([NP, '--media', media, '--mode', mode, '--dir', out] + list(extra)).stdout); return j, json.load(open(os.path.join(j['project'], 'project.json'), encoding='utf-8'))

    def test_cli_uses_suggest_engine(self):   # L2：命令列 --media 不再「每個 wav＝一位講話者」
        j, pj = self.new(os.path.join(self.D, 'F3'))
        sp = pj['podcast']['speakers']
        self.assertEqual(sorted((s['audio'].get('channel')) for s in sp), [0, 1, 2, 3])           # poly 一個聲道一位（舊路徑：整個檔一位）；靜音的 4–7 軌不當講話者
        self.assertTrue(all(s['audio']['file'].endswith('261120_001.WAV') for s in sp)); self.assertEqual(pj['podcast']['wide']['camera'], 'wide.mp4')
        j, pj = self.new(os.path.join(self.D, 'F1'))
        self.assertEqual(sorted(s['name'] for s in pj['podcast']['speakers']), ['A', 'B']); self.assertTrue(pj['podcast']['main_audio']['file'].endswith('Mix.wav')); self.assertEqual(pj['podcast']['wide']['camera'], 'wide.mp4')
        self.assertNotIn('media_map', pj)                                                       # 沒經過確認＝不是「確認過的對應」

    def test_pending_notes(self):   # 低信心（標黃）項目寫進 project.json notes／import_pending
        j, pj = self.new(os.path.join(self.D, 'F2'))
        self.assertGreater(j['pending'], 0); ip = pj['import_pending']; self.assertEqual(ip['n'], j['pending']); self.assertFalse(ip['shown'])
        self.assertTrue(any(n.startswith('素材判斷待確認') for n in pj['notes'])); self.assertIn('A001_4K.mov', [x['rel'] for x in ip['items']])
        j, pj = self.new(os.path.join(self.D, 'F7'), extra=['--files', self.files(['ok.mp4'])]); self.assertEqual(pj['media']['only'], ['ok.mp4'])

    def files(self, l):
        f = os.path.join(self.tmp, 'f_%d.json' % len(os.listdir(self.tmp))); json.dump(l, open(f, 'w', encoding='utf-8')); return f

    def test_rescan_without_media_map_uses_engine(self):   # 「重新掃描素材」沒有 media_map＝suggest 引擎；已改過的講話者名稱沿用
        j, pj = self.new(os.path.join(self.D, 'F1')); proj = j['project']; f = os.path.join(proj, 'project.json')
        for s in pj['podcast']['speakers']:
            if s['name'] == 'A': s['name'] = '小明'
        pj['deliver']['project']['track_order'] = ['wide', '小明', 'B']; json.dump(pj, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
        r = last_json(run([NP, '--project', proj, '--rescan']).stdout); self.assertTrue(r['rescan'])
        pj2 = json.load(open(f, encoding='utf-8')); self.assertEqual(sorted(s['name'] for s in pj2['podcast']['speakers']), ['B', '小明']); self.assertNotIn('media_map', pj2)

    def test_reel_cli_uses_engine(self):   # 短片也走 suggest：直式短片都用
        j, pj = self.new(os.path.join(self.D, 'F12/reel_like'), 'reel')
        self.assertEqual(sorted(pj['media']['files']), ['clip_%d.mp4' % i for i in range(1, 5)])

    def test_assign_nfc(self):   # L24：確認過的對應用 NFD 寫的檔名，也對得上磁碟上的 NFC 檔名
        d = os.path.join(self.tmp, 'nfc'); os.makedirs(d); nfc = unicodedata.normalize('NFC', 'café_wide.mp4'); nfd = unicodedata.normalize('NFD', nfc); self.assertNotEqual(nfc, nfd)
        shutil.copy(os.path.join(self.D, 'F7', 'ok.mp4'), os.path.join(d, nfc))
        if sorted(os.listdir(d))[0] != nfc: self.skipTest('檔案系統會改寫檔名')
        a = os.path.join(self.tmp, 'assign_nfc.json'); json.dump({'items': [{'rel': nfd, 'role': 'wide'}]}, open(a, 'w', encoding='utf-8'))
        out = os.path.join(self.tmp, 'proj_nfc'); j = last_json(run([NP, '--media', d, '--mode', 'talk', '--assign', a, '--dir', out]).stdout)
        pj = json.load(open(os.path.join(j['project'], 'project.json'), encoding='utf-8')); self.assertEqual(pj['podcast']['wide']['camera'], nfc)
        self.assertFalse(any('新增' in n for n in j['notes']))                                    # 不會變成「確認之後新增的檔案」
        self.assertEqual(C.rel_key(nfd), C.rel_key(nfc))


if __name__ == '__main__': unittest.main(verbosity=1)
