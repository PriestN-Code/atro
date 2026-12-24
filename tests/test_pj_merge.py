# -*- coding: utf-8 -*-
"""project.json 兩個寫入交錯（2026-12-22 使用者回報：對齊進行中，剛寫入的 podcast.sync_fix 整段不見）。
執行：python -I tests/test_pj_merge.py（要 ffmpeg）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C  # noqa: E402

FIX = {'cam': {'mode': 'offset', 'offset_s': 18.0}}
# 真的跑那支腳本；它「讀 project.json 準備改寫」（第 n 次讀）之後，立刻由另一個行程的寫法插入 sync_fix
SHIM = r'''
import json, os, runpy, sys
script, nth, proj = sys.argv[1], int(sys.argv[2]), sys.argv[3]
sys.path.insert(0, os.path.dirname(script)); import common
real = common.load_json; n = [0]; pj = os.path.join(proj, 'project.json')
def insert():
    with open(pj, encoding='utf-8') as f: o = json.load(f)
    o['podcast']['sync_fix'] = {'cam': {'mode': 'offset', 'offset_s': 18.0}}
    with open(pj, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)
def ld(p):
    j = real(p)
    if os.path.abspath(p) == pj:
        n[0] += 1
        if n[0] == nth: insert()
    return j
common.load_json = ld; unjoin = common.cam_unjoin
def cu(spec):                                   # nth＝0：重新掃描讀完舊專案後第一個呼叫的就是 cam_unjoin
    if nth == 0 and not n[1:]: n.append(1); insert()
    return unjoin(spec)
common.cam_unjoin = cu; sys.argv = [script, '--project', proj] + sys.argv[4:]
try: runpy.run_path(script, run_name='__main__')
finally: print('LOADS', n[0])
'''


class Merge(unittest.TestCase):
    def test_merge3(self):
        m = C.merge3; b = {'a': 1, 'd': 1, 'L': [{'name': 'A', 'o': 0}, {'name': 'B', 'o': 0}], 'x': ['p', 'q'], 'n': [1, 2]}
        mine = {'a': 2, 'L': [{'name': 'A', 'o': 5}, {'name': 'B', 'o': 0}], 'x': ['p', 'q', 'm'], 'n': [1, 2]}
        cur = {'a': 1, 'd': 1, 'new': 9, 'L': [{'name': 'A', 'o': 0, 'fx': 1}, {'name': 'B', 'o': 0}, {'name': 'C'}], 'x': ['q', 'c'], 'n': [3]}
        self.assertEqual(m(b, mine, cur), {'a': 2, 'new': 9, 'L': [{'name': 'A', 'o': 5, 'fx': 1}, {'name': 'B', 'o': 0}, {'name': 'C'}], 'x': ['q', 'm', 'c'], 'n': [3]})
        self.assertEqual(m({'a': 1}, {'a': 2}, {'a': 3}), {'a': 2})       # 同一個值兩邊都改：後寫的為準
        self.assertEqual(m({'a': [1]}, {'a': [1, 2]}, {'a': [0]}), {'a': [1, 2]})
        self.assertEqual(m({'k': 1, 'z': 0}, {'k': 1, 'z': 5}, {'z': 0}), {'z': 5})   # 別人刪的、我沒動＝不復活


class Files(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix='pjm_')); self.p = os.path.join(self.d, 'proj'); os.makedirs(self.p); self.f = os.path.join(self.p, 'project.json')

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def put(self, o):
        with open(self.f, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)

    def got(self):
        with open(self.f, encoding='utf-8') as f: return json.load(f)

    def test_two_writers(self):
        self.put({'podcast': {'speakers': [{'name': 'A', 'camera_offset_s': 0}]}})
        a = C.load_json(self.f); b = C.load_json(self.f)
        b['podcast']['sync_fix'] = FIX; C.save_json(self.f, b, ensure_ascii=False, indent=1)
        a['podcast']['speakers'][0]['camera_offset_s'] = 1.5; C.save_json(self.f, a, ensure_ascii=False, indent=1)
        self.assertEqual(self.got(), {'podcast': {'speakers': [{'name': 'A', 'camera_offset_s': 1.5}], 'sync_fix': FIX}})
        a['name'] = 'x'; C.save_json(self.f, a, ensure_ascii=False)          # 同一份再存一次：別人的欄位仍在
        self.assertEqual(self.got()['podcast']['sync_fix'], FIX); self.assertEqual(self.got()['name'], 'x')
        self.assertEqual(os.listdir(self.p), ['project.json'])

    def test_write_between_reread_and_replace(self):
        self.put({'a': 1}); P = C.load_json(self.f); P['a'] = 2; real = os.fsync; hit = []
        def fs(fd):
            real(fd)
            if not hit: hit.append(1); self.put({'a': 1, 'other': 7})        # 暫存寫好、還沒換檔時有人寫入
        os.fsync = fs
        try: C.save_json(self.f, P)
        finally: os.fsync = real
        self.assertEqual(self.got(), {'a': 2, 'other': 7})

    def test_no_concurrency_same_bytes_and_other_path(self):
        self.put({'b': 1, 'a': [1]}); P = C.load_json(self.f); P['c'] = '字'; C.save_json(self.f, P, ensure_ascii=False, indent=1)
        with open(self.f, encoding='utf-8') as f: self.assertEqual(f.read(), json.dumps({'b': 1, 'a': [1], 'c': '字'}, ensure_ascii=False, indent=1))
        q = os.path.join(self.d, 'project.json'); C.save_json(q, P); self.assertTrue(os.path.exists(q))   # 存到別處＝整份寫

    def run_shim(self, script, nth, *a):
        r = subprocess.run([sys.executable, '-X', 'utf8', '-c', SHIM, os.path.join(ROOT, 'core', script), str(nth), self.p] + list(a), capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stdout[-600:] + r.stderr[-1200:]); self.assertGreaterEqual(int(r.stdout.rsplit('LOADS', 1)[1]), nth); return r

    def test_av_sync_write_keeps_sync_fix(self):
        self.put({'output': {'width': 160, 'height': 90, 'fps_num': 10, 'fps_den': 1}, 'media': {'dir': self.d}, 'podcast': {'speakers': [{'name': 'A', 'camera': 'a.mp4', 'camera_offset_s': 0}], 'wide': {'camera': 'w.mp4', 'offset_s': 0}}})
        nle = os.path.join(self.d, 'n.json'); C.save_json(nle, {'A': {'offset_s': 2.5}})
        self.run_shim('av_sync.py', 2, '--from-nle', nle, '--write')            # 第 1 次＝load_spec，第 2 次＝準備改寫
        g = self.got(); self.assertEqual(g['podcast']['speakers'][0]['camera_offset_s'], 2.5); self.assertEqual(g['podcast'].get('sync_fix'), FIX)

    def test_rescan_keeps_sync_fix(self):
        m = os.path.join(self.d, 'media'); os.makedirs(m); ff = C.load_tools().get('ffmpeg', 'ffmpeg')
        for n in ('W.mp4', 'A.mp4'): subprocess.run([ff, '-v', 'error', '-y', '-nostdin', '-f', 'lavfi', '-i', 'color=s=160x90:r=10:d=3', '-f', 'lavfi', '-i', 'sine=d=3', '-pix_fmt', 'yuv420p', '-shortest', os.path.join(m, n)], check=True)
        env = dict(os.environ, EDITDESK_PROJECTS=os.path.join(self.d, 'ps'))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--media', m, '--mode', 'talk', '--dir', os.path.join(self.d, 'ps')], capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); src = json.loads(r.stdout.strip().splitlines()[-1])['project']
        shutil.copyfile(os.path.join(src, 'project.json'), self.f)
        self.assertNotIn('sync_fix', self.got()['podcast']); self.run_shim('new_project.py', 0, '--rescan'); self.assertEqual(self.got()['podcast'].get('sync_fix'), FIX)


if __name__ == '__main__': unittest.main()
