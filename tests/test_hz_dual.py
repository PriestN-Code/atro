"""dual（2026-12-07，測試者 一台攝影機給兩位講者）：素材對應改了講話者名稱 → 逐字稿只重新分字（talk_transcribe_mix.py --reassign）時，
使用者改過的字（transcript_<名>.json，transcript_edit 寫的）要保留、復原紀錄 transcript_edits.json 的講者跟著改，復原照樣能用；
改名找不到舊名＝白話錯誤＋code=nospk；名稱含 +＝提示改用一台攝影機勾多位。
python3 -I -X utf8 tests/test_hz_dual.py（要 ffmpeg；App venv 優先）"""
import json, math, os, shutil, struct, subprocess, sys, tempfile, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VPY = os.path.expanduser('~/venvs/editdesk/bin/python')
PY = VPY if os.path.exists(VPY) else sys.executable


def wav(p, loud):   # 10 秒 16k 單聲道；loud(t)＝這一刻有沒有在講
    with wave.open(p, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b''.join(struct.pack('<h', int((9000 if loud(i / 16000) else 30) * math.sin(i * 2 * math.pi * 220 / 16000))) for i in range(160000)))


def jw(p, o):
    with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)


def seg(s, text, cw=0.2):
    return {'s': s, 'e': round(s + cw * len(text), 3), 't': text, 'w': [[round(s + k * cw, 3), round(s + (k + 1) * cw - .02, 3), c] for k, c in enumerate(text)]}


def core(d, script, *a, ok=True):
    r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script), '--project', d] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if ok and r.returncode: raise AssertionError(script + ' 失敗：' + (r.stderr or r.stdout)[-800:])
    return r


class T(unittest.TestCase):
    def setUp(self):
        self.d = d = tempfile.mkdtemp(prefix='hz_dual_'); m = os.path.join(d, 'media'); os.makedirs(m); os.makedirs(os.path.join(d, 'talk'))
        wav(os.path.join(m, 'a.wav'), lambda t: t < 5); wav(os.path.join(m, 'b.wav'), lambda t: t >= 5); wav(os.path.join(m, 'mix.wav'), lambda t: True)
        self.pj = os.path.join(d, 'project.json')
        jw(self.pj, {'name': 'hz', 'media': {'dir': m}, 'podcast': {'start_s': 0.0, 'main_audio': {'file': os.path.join(m, 'mix.wav')},
                   'speakers': [{'name': '甲', 'audio': {'file': os.path.join(m, 'a.wav')}, 'camera': ''}, {'name': '乙', 'audio': {'file': os.path.join(m, 'b.wav')}, 'camera': ''}]}})
        self.T = os.path.join(d, 'talk')
        jw(os.path.join(self.T, 'transcript_mix.json'), [seg(1.0, '前面一句話'), seg(6.0, '後面一句話')])
        jw(os.path.join(self.T, 'opening_mix.json'), [])
        core(d, 'talk_transcribe_mix.py', '--reassign')

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def tr(self, n):
        with open(os.path.join(self.T, 'transcript_%s.json' % n), encoding='utf-8') as f: return json.load(f)

    def edit(self, req):
        f = os.path.join(self.d, 'req.json'); jw(f, req)
        return json.loads(core(self.d, 'transcript_edit.py', '--file', f).stdout.strip().splitlines()[-1])

    def test_reassign_keeps_edits_after_rename(self):
        self.assertEqual([g['t'] for g in self.tr('甲')], ['前面一句話']); self.assertEqual([g['t'] for g in self.tr('乙')], ['後面一句話'])
        self.assertTrue(self.edit({'op': 'set', 'speaker': '甲', 's': 1.0, 'text': '前面一句改過'}).get('ok'))
        P = json.load(open(self.pj, encoding='utf-8')); P['podcast']['speakers'][0]['name'] = 'Guest'      # 素材對應把「甲」改叫 Guest
        jw(self.pj, P)
        r = core(self.d, 'talk_transcribe_mix.py', '--reassign')
        self.assertIn('保留改過的字 1 句', r.stdout)
        self.assertEqual([g['t'] for g in self.tr('Guest')], ['前面一句改過'])                         # 改過的字跟著句子到新名字
        self.assertEqual([g['t'] for g in self.tr('乙')], ['後面一句話'])
        h = json.load(open(os.path.join(self.T, 'transcript_edits.json'), encoding='utf-8'))
        self.assertEqual(h[-1]['speaker'], 'Guest')
        u = self.edit({'op': 'undo'}); self.assertTrue(u.get('ok'), u)                                    # 復原照樣能用
        self.assertEqual([g['t'] for g in self.tr('Guest')], ['前面一句話'])
        core(self.d, 'talk_transcribe_mix.py', '--reassign')                                              # 沒改名再重分：內容不變
        self.assertEqual([g['t'] for g in self.tr('Guest')], ['前面一句話'])

    def test_rename_messages(self):
        r = json.loads(core(self.d, 'rename_speaker.py', '--from', '講話者1', '--to', 'X', ok=False).stdout.strip().splitlines()[-1])
        self.assertFalse(r['ok']); self.assertEqual(r.get('code'), 'nospk'); self.assertIn('講話者1', r['error'])
        r = json.loads(core(self.d, 'rename_speaker.py', '--from', '甲', '--to', '甲+乙乙').stdout.strip().splitlines()[-1])
        self.assertTrue(r['ok']); self.assertIn('hint', r)
        r = json.loads(core(self.d, 'rename_speaker.py', '--from', '甲+乙乙', '--to', '丙').stdout.strip().splitlines()[-1])
        self.assertTrue(r['ok']); self.assertNotIn('hint', r)


if __name__ == '__main__': unittest.main()
