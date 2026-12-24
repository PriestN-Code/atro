"""lr90：兩位講者分別在相機（或錄音檔）的左右聲道（2026-11-20）。
python -I -X utf8 tests/test_lr90.py   （需要 numpy／scipy 的 venv，例如 ~/venvs/editdesk/bin/python）
用 ffmpeg 造假素材：影片（純色畫面）L 放 A 的麥、R 放 B 的麥、互相漏音 −20 dB；一般立體聲影片；單邊靜音影片；只有一個人在講（不確定）。
- stereo_probe：split／stereo／mono／unsure 各判對，信心與理由有寫
- --suggest：影片列帶 vs（左右指派）、特寫機位依序配給左／右、mix.auto＝c 型（同一支影片）；已有分軌錄音＝不預選；音檔版拆成兩列／單邊
- --assign → project.json：兩位講話者 audio.file＝同一支影片、channel 0／1，main_audio.auto
- av_sync --write：同一個時鐘不對時、該機位零偏移；自動混音串音指標同 mix90
- edl_build＋preview.html audioGraphA：Solo A／B 各只聽到自己
- 重新掃描：同一支影片的兩位講話者名稱／偏移各自沿用"""
import json, os, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
import pubtree
pubtree.skip_module_if_missing('tests/test_automix.py', __name__)      # 公開樹沒有 test_automix（保密段測試）：整支略過
import test_automix as TA                                                      # 借用 voice／mics／wav／rd（只當函式庫用，不重跑它的測試）
FF, PY, SR = TA.FF, sys.executable, TA.SR
NP = os.path.join(ROOT, 'core', 'new_project.py')
SC_A, SC_B = TA.tile(TA.SCRIPT2[0], 2), TA.tile(TA.SCRIPT2[1], 2); DUR = 72.0
sh = TA.sh


def video(path, stereo=None, dur=DUR, audio=True):
    """純色畫面；stereo＝(N,2) 或 None（無聲）。"""
    ins = [FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=10:d=%g' % dur]
    if stereo is None: sh(ins + ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-an', path]); return
    w = path + '.tmp.wav'; TA.wav(w, stereo.T, ch=2)
    sh(ins + ['-i', w, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', '-shortest', path]); os.remove(w)


def probe_mod():
    """new_project.py 是腳本（import 會跑主流程）：只把 stereo_probe 那一段取出來執行。"""
    import re, types
    src = open(NP, encoding='utf-8').read(); i = src.index('def stereo_probe('); j = src.index('\ndef ', i + 10)
    m = types.SimpleNamespace(); ns = {'subprocess': subprocess, 're': re, 'os': os, 'SILENT_DB': -46.0, '_tools': C.load_tools, '_t': C.msg}; exec(src[i:j], ns); m.stereo_probe = ns['stereo_probe']; return m


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='lr90_')
        (a, _), (b, _) = TA.voice(DUR, 120, 1, SC_A), TA.voice(DUR, 210, 2, SC_B)
        cls.a, cls.b = a, b; m, cls.comp = TA.mics([a, b], bleed_db=-20.0)
        cls.mics = m
        cls.split = np.stack([m[0], m[1]], 1)                                    # L＝A 的麥（含 B 漏音 −20 dB）、R＝B 的麥
        mixed = (m[0] + m[1]) * 0.6
        cls.stereo = np.stack([mixed, mixed], 1)
        cls.mono = np.stack([m[0], np.zeros_like(m[0])], 1)
        (a1, _), = [TA.voice(DUR, 120, 3, SC_A + SC_B[:0])]; m1, _ = TA.mics([a1, np.zeros_like(a1)], bleed_db=-20.0)
        cls.one = np.stack([m1[0], m1[1]], 1)                                    # 只有一個人在講：R 只有 −20 dB 的漏音

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def folder(self, name, **vids):
        d = os.path.join(self.tmp, name); os.makedirs(d, exist_ok=True)
        for fn, x in vids.items():
            p = os.path.join(d, fn.replace('__', '.'))
            if fn.endswith('__wav'): TA.wav(p, x, ch=2) if x.ndim == 2 else TA.wav(p, x)
            else: video(p, x)
        return d

    def py(self, *a):
        r = subprocess.run([PY, '-I', '-X', 'utf8'] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:]); return r.stdout

    def suggest(self, d): return json.loads(self.py(NP, '--suggest', '--media', d, '--mode', 'talk').strip().splitlines()[-1])


class Probe(Base):
    def test_kinds(self):
        P = probe_mod()
        for nm, x, kind in (('split', self.split, 'split'), ('stereo', self.stereo, 'stereo'), ('mono', self.mono, 'mono'), ('one', self.one, 'unsure')):
            p = os.path.join(self.tmp, 'pr_%s.mov' % nm); video(p, x); r = P.stereo_probe(p, DUR)
            print('  probe %-6s' % nm, {k: r.get(k) for k in ('kind', 'conf', 'L', 'R', 'corr', 'pL', 'pR')}, r['why'])
            self.assertEqual(r['kind'], kind, r); self.assertTrue(r['why'])
            if kind == 'mono': self.assertEqual(r['channel'], 0)
            if kind == 'split': self.assertGreaterEqual(r['conf'], 0.6)
        p = os.path.join(self.tmp, 'pr_monoR.wav'); TA.wav(p, np.stack([np.zeros(len(self.a)), self.mics[1]]), ch=2)
        r = P.stereo_probe(p, DUR); self.assertEqual((r['kind'], r['channel']), ('mono', 1))                    # 右邊有聲音 → 用第 2 聲道（索引 1）


def cams_(t, d):
    """特寫機位：各自有現場音（A 的特寫聽到 A 的麥一樣的聲音、B 的聽到 B）。"""
    for n, x in (('camA.mp4', t.mics[0]), ('camB.mp4', t.mics[1])): video(os.path.join(d, n), np.stack([x * 0.5, x * 0.5], 1))


class Suggest(Base):
    def cams(self, d): cams_(self, d)

    def test_video_split(self):
        d = self.folder('sg_split', wide_split__mov=self.split); self.cams(d); j = self.suggest(d); R = {r['name']: r for r in j['rows']}
        w = R['wide_split.mov']; self.assertEqual(w['role'], 'wide'); vs = w['vs']
        self.assertEqual((vs['kind'], vs['on'], vs['L'], vs['R']), ('split', True, '講話者1', '講話者2')); self.assertTrue(vs['why'])
        self.assertEqual((R['camA.mp4']['role'], R['camA.mp4']['speaker']), ('close', '講話者1')); self.assertEqual(R['camB.mp4']['speaker'], '講話者2')
        self.assertTrue(j['mix']['auto']); self.assertEqual((j['mix']['kind'], j['mix']['n']), ('c', 2))
        self.assertTrue(any('左聲道' in n for n in j['notes']))

    def test_video_stereo_mono(self):
        d = self.folder('sg_st', wide_st__mov=self.stereo); self.cams(d); j = self.suggest(d)
        self.assertNotIn('vs', {r['name']: r for r in j['rows']}['wide_st.mov']); self.assertFalse(j['mix']['auto'])
        d = self.folder('sg_mono', wide_mono__mov=self.mono); self.cams(d); j = self.suggest(d)
        self.assertNotIn('vs', {r['name']: r for r in j['rows']}['wide_mono.mov'])                              # 單邊有聲音＝一般的一支麥，不拆

    def test_video_unsure_yellow(self):
        d = self.folder('sg_one', wide_one__mov=self.one); self.cams(d); j = self.suggest(d); w = {r['name']: r for r in j['rows']}['wide_one.mov']
        self.assertEqual(w['vs']['kind'], 'unsure'); self.assertFalse(w['vs']['on']); self.assertLess(w['conf'], j['low_conf'])    # 標黃、不預選

    def test_video_split_but_has_wavs(self):
        d = self.folder('sg_has', wide_split__mov=self.split, A__wav=self.mics[0], B__wav=self.mics[1]); self.cams(d); j = self.suggest(d)
        w = {r['name']: r for r in j['rows']}['wide_split.mov']; self.assertFalse(w['vs']['on']); self.assertEqual(len([r for r in j['rows'] if r['role'] == 'speaker']), 2)   # 已有分軌錄音：不預選

    def test_audio_split_and_mono(self):
        d = self.folder('sg_aud', lav__wav=self.split.T); self.cams(d); j = self.suggest(d)
        sp = [r for r in j['rows'] if r['role'] == 'speaker']; self.assertEqual([(r['name'], r['channel']) for r in sp], [('lav.wav', 0), ('lav.wav', 1)])
        self.assertEqual([r['speaker'] for r in sp], ['講話者1', '講話者2']); self.assertTrue(j['mix']['auto']); self.assertEqual(j['mix']['kind'], 'c')
        d = self.folder('sg_aud_m', lav__wav=np.stack([np.zeros(len(self.a)), self.mics[1]])); self.cams(d); j = self.suggest(d)
        sp = [r for r in j['rows'] if r['role'] == 'speaker']; self.assertEqual([r['channel'] for r in sp], [1]); self.assertFalse(j['mix']['auto'])


class Flow(Base):
    """建專案 → 影音對齊／自動混音 → 預覽獨奏。"""
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.md = os.path.join(cls.tmp, 'flow'); os.makedirs(cls.md)
        video(os.path.join(cls.md, 'wide_split.mov'), cls.split)
        cams_(cls, cls.md)
        j = json.loads(cls.py_(cls, NP, '--suggest', '--media', cls.md, '--mode', 'talk').strip().splitlines()[-1])
        items = [{k: r[k] for k in ('rel', 'channel', 'role', 'speaker')} for r in j['rows']]
        for it, r in zip(items, j['rows']):
            if r.get('vs'): it['vs'] = {'on': r['vs']['on'], 'L': r['vs']['L'], 'R': r['vs']['R']}
        cls.items = items; cls.af = os.path.join(cls.tmp, 'assign.json'); json.dump({'items': items, 'mix': {'strength': '標準'}}, open(cls.af, 'w', encoding='utf-8'), ensure_ascii=False)
        cls.pd = os.path.join(cls.tmp, 'projects'); os.makedirs(cls.pd)
        out = cls.py_(cls, NP, '--media', cls.md, '--assign', cls.af, '--dir', cls.pd); cls.res = json.loads(out.strip().splitlines()[-1]); cls.proj = cls.res['project']

    def py_(self, *a):
        r = subprocess.run([PY, '-I', '-X', 'utf8'] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT)
        if r.returncode: raise RuntimeError(r.stdout[-2000:] + r.stderr[-2000:])
        return r.stdout

    def spec(self): return C.load_json(os.path.join(self.proj, 'project.json'))

    def test_1_project(self):
        S = self.spec(); sp = S['podcast']['speakers']; vf = self.md.replace('\\', '/') + '/wide_split.mov'
        self.assertEqual([(s['name'], s['audio']['file'], s['audio']['channel']) for s in sp], [('講話者1', vf, 0), ('講話者2', vf, 1)])
        self.assertEqual([s['camera'] for s in sp], ['camA.mp4', 'camB.mp4']); self.assertTrue(S['podcast']['main_audio'].get('auto'))
        self.assertEqual(S['podcast']['wide']['camera'], 'wide_split.mov')
        self.assertEqual([i.get('vs', {}).get('on') for i in S['media_map']['items'] if i['rel'] == 'wide_split.mov'], [True])      # 確認過的指派存進 media_map
        S.setdefault('audio', {})['target_lufs'] = -24; C.save_json(os.path.join(self.proj, 'project.json'), S, ensure_ascii=False, indent=1)

    def test_2_sync_and_automix(self):
        out = self.py(os.path.join(ROOT, 'core', 'av_sync.py'), '--project', self.proj, '--write'); print('\n' + '\n'.join(l for l in out.splitlines() if '收音' in l or '零偏移' in l or '自動混音' in l or '⚠' in l))
        self.assertIn('同一個時鐘', out); self.assertIn('零偏移', out)
        S = self.spec(); self.assertEqual(S['podcast']['main_audio']['clock']['kind'], 'c'); self.assertEqual(S['podcast']['wide']['offset_s'], 0.0)
        self.assertFalse(any('offset_s' in s['audio'] for s in S['podcast']['speakers']))
        j = C.load_json(os.path.join(self.proj, 'talk', 'automix.json')); print('  混音：', j['metrics'], j['warnings'])
        self.assertLessEqual(j['metrics']['crosstalk_db_est'], -20); self.assertAlmostEqual(j['metrics']['lufs'], -24, delta=0.5)
        self.assertEqual(len(j['sources']), 2)

    def test_3_solo(self):
        S = self.spec(); sh([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'edl_build.py'), '--project', self.proj])
        tl = json.load(open(os.path.join(self.proj, 'preview', 'timeline.json'), encoding='utf-8')); au = [a for a in tl['audio'] if a['key'] != 'mix']
        self.assertEqual([(a['key'], a.get('channel')) for a in au], [('講話者1', 0), ('講話者2', 1)]); self.assertTrue(all(a['file'].endswith('wide_split.mov') for a in au))
        src = open(os.path.join(ROOT, 'desktop', 'preview.html'), encoding='utf-8').read(); i = src.index('function audioGraphA()'); j = src.index('function toggleSolo')
        js = ('const AU={solo:new Set(),mute:new Set()};let audioTracks=[1,2];const D={audio:%s};%s;AU.solo.add(process.argv[1]);process.stdout.write(audioGraphA());' % (json.dumps(au), src[i:j]))
        vid = os.path.join(self.md, 'wide_split.mov'); n = len(self.a)
        for key, own, other in (('講話者1', self.a, self.b), ('講話者2', self.b, self.a)):
            g = sh(['node', '-e', js, key]).stdout.decode()
            raw = sh([FF, '-nostdin', '-v', 'error', '-i', vid, '-filter_complex', '[0:a]asplit=2[aid1][aid2];' + g, '-map', '[ao]', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-']).stdout
            x = np.frombuffer(raw, np.float32).astype(float); m = min(len(x), n)
            co = lambda y: abs(np.corrcoef(x[:m], y[:m])[0, 1])
            print('  Solo %s：corr(自己)=%.2f corr(對方)=%.2f' % (key, co(own), co(other))); self.assertGreater(co(own), 0.9); self.assertLess(co(other), 0.3)

    def test_4_rescan_keeps_names(self):
        S = self.spec(); S['podcast']['speakers'][0]['audio']['offset_s'] = 0.25; S['podcast']['speakers'][1]['audio']['offset_s'] = -0.5
        C.save_json(os.path.join(self.proj, 'project.json'), S, ensure_ascii=False, indent=1)
        self.py(NP, '--project', self.proj, '--rescan', '--assign', self.af); S2 = self.spec(); sp = S2['podcast']['speakers']
        self.assertEqual([(s['name'], s['audio']['channel']) for s in sp], [('講話者1', 0), ('講話者2', 1)])
        self.assertEqual([s['audio'].get('offset_s') for s in sp], [0.25, -0.5]) if S2['podcast']['main_audio'].get('auto') else None
        sg = json.loads(self.py(NP, '--suggest', '--project', self.proj).strip().splitlines()[-1]); w = {r['name']: r for r in sg['rows']}['wide_split.mov']
        self.assertTrue(w['vs']['on']); self.assertEqual((w['vs']['L'], w['vs']['R']), ('講話者1', '講話者2')); self.assertEqual(w['role'], 'wide')


if __name__ == '__main__': unittest.main(verbosity=2)
