"""-77 spkfix：換分軌不能害逐字稿退役。python -I -X utf8 tests/test_spkfix.py（要 node；不載模型、不開 App）
Reassign：講者逐字稿缺了、主混音逐字稿還在——套用後的「對齊＋切機位」群組、背景重算都要重新分字（假的 run_step，跑真的 main()）。
Dropdown：人物對應的收音下拉（desktop/preview.html 那段原文丟進 node 跑）——時差校正暫存檔認回原始分軌、對不到保持原值。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import test_queue as Q  # noqa: E402

DONE = ['sync', 'cam_check', 'transcript', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts']


def jw(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)


class Reassign(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='spkfix_'); os.environ['EDITDESK_HOME'] = self.tmp
        self.p = Q.make_project(self.tmp)
        jw(os.path.join(self.p, 'project.json'), {'name': 'q', 'mode': '訪談長片', 'podcast': {'speakers': [{'name': '甲', 'audio': {'file': '/x/a.wav'}}]}})
        jw(os.path.join(self.p, 'talk', 'transcript_mix.json'), [])
        jw(os.path.join(self.p, 'run_state.json'), {'mode': Q.load_rp(self.p).MODE, 'waiting': None, 'steps': {i: {'state': 'done'} for i in DONE}})
        jw(os.path.join(self.p, 'logic.json'), {'params': {}, 'stale_from': 'sync'})

    def tearDown(self): shutil.rmtree(self.tmp, True)

    def go(self, *a):
        rp = Q.load_rp(self.p); self.calls = []
        def fake(step, st):
            self.calls.append(step['id']); st['steps'].setdefault(step['id'], {}).update(state='done'); return 'done'
        rp.run_step = fake; rp.ARGV = ['--project', self.p] + list(a); rp.main()
        return self.calls

    def have(self): jw(os.path.join(self.p, 'talk', 'transcript_甲.json'), [])

    def test_video_group_reassigns(self):
        c = self.go('--group', 'video'); self.assertIn('transcript', c)
        self.assertLess(c.index('cam_check'), c.index('transcript')); self.assertLess(c.index('transcript'), c.index('switch'))

    def test_auto_stale_reassigns(self):
        c = self.go('--auto-stale'); self.assertIn('transcript', c); self.assertLess(c.index('transcript'), c.index('captions'))

    def test_trim_group_reassigns_first(self):
        self.assertEqual(self.go('--group', 'trim_words')[0], 'transcript')

    def test_nothing_missing_no_rerun(self):
        self.have()
        for a in (('--group', 'video'), ('--auto-stale',)): self.assertNotIn('transcript', self.go(*a), a)

    def test_never_transcribed_not_started(self):
        rs = os.path.join(self.p, 'run_state.json'); j = json.load(open(rs, encoding='utf-8')); del j['steps']['transcript']; jw(rs, j)
        self.assertNotIn('transcript', self.go('--group', 'video'))


JS = r'''
const fs = require('fs'), src = fs.readFileSync(process.argv[1], 'utf8'), c = JSON.parse(process.argv[2]);
const a = src.indexOf("const sel = document.createElement('select'); sel.className = 'btn'; sel.title = LC.t('prev.c.buildWho.02'"), b = src.indexOf('audSel[sp] = sel;', a);
class Option { constructor(t, v) { this.text = t; this.value = v; } }
const sel = { options: [], append(o) { this.options.push(o); }, prepend(o) { this.options.unshift(o); }, _v: null,
  get value() { const o = this.options.find(x => x.value === this._v) || this.options[0]; return o ? o.value : ''; }, set value(v) { this._v = v; } };
const document = { createElement: () => sel }, LC = { t: k => k }, fill = (t, o) => t + ':' + o.f, sp = '甲', D = { audio: [{ key: '甲', file: c.played }] };
const j = { dir: '/m', items: [{ rel: 'Stereo Mix.wav', name: 'Stereo Mix.wav', kind: 'audio' }, { rel: 'Track1.wav', name: 'Track1.wav', kind: 'audio', path: '/m/Track1.wav' }], slots: { speakers: [{ name: '甲', audio: c.raw }] } };
const audioItems = j.items;
eval(src.slice(a, b));
console.log(JSON.stringify({ value: sel.value, first: sel.options[0].text, n: sel.options.length }));
'''


@unittest.skipUnless(shutil.which('node'), '沒有 node')
class Dropdown(unittest.TestCase):
    def pick(self, raw, played=None):
        r = subprocess.run(['node', '-e', JS, os.path.join(ROOT, 'desktop', 'preview.html'), json.dumps({'raw': raw, 'played': raw if played is None else played})], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); return json.loads(r.stdout)

    def test_aligned_temp_file_maps_to_original(self):
        self.assertEqual(self.pick('/m/Track1.wav', '/p/暫存/spk_甲.wav')['value'], '/m/Track1.wav')

    def test_same_file_other_spelling_sends_stored_string(self):
        for raw in ('/m//Track1.wav', 'Track1.wav', '\\m\\Track1.wav'):
            r = self.pick(raw); self.assertEqual(r['value'], raw); self.assertEqual(r['n'], 2, raw)

    def test_unknown_keeps_current(self):
        r = self.pick('/other/Lav.wav'); self.assertEqual(r['value'], '/other/Lav.wav'); self.assertIn('Lav.wav', r['first'])

    def test_no_audio_stays_empty(self):
        self.assertEqual(self.pick('')['value'], '')


if __name__ == '__main__':
    unittest.main()
