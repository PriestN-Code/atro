# -*- coding: utf-8 -*-
"""專案檔完整性與當機復原（-77 打包前再檢查，2026-12-23；清單見 knowledge/檢查_projfile_2026-12-23.md）。
壞掉的 project.json／logic.json／run_state.json／逐字稿、記事本或 PowerShell 存出來的 BOM／UTF-16、兩個行程同時存同一個檔、
檔被防毒或同步程式鎖住、磁碟滿、斷電重開機後留下的行程編號。每一項在修改前的程式上都會失敗。
執行：python -I -X utf8 -m unittest tests.test_projfile_guard"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
TMP = tempfile.mkdtemp(prefix='pfg_'); HOME = os.path.join(TMP, 'home'); os.makedirs(HOME)
os.environ['EDITDESK_HOME'] = os.environ['EDITDESK_APPDIR'] = HOME        # 訊息語言、習慣檔都不讀這台電腦真的設定
import common as C  # noqa: E402

PY = sys.executable; RP = os.path.join(ROOT, 'core', 'run_pipeline.py')
ENV = dict(os.environ, PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)                       # Windows：測試開的子行程不跳主控台視窗
BASE = []


def base():
    """空白訪談專案（new_project.py 建一次，之後每個測試各複製一份）。"""
    if not BASE:
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--mode', 'talk', '--dir', os.path.join(TMP, 'base')], capture_output=True, text=True, encoding='utf-8', env=ENV, creationflags=NOWIN)
        BASE.append(json.loads(r.stdout.strip().splitlines()[-1])['project'])
    return BASE[0]


def tearDownModule():
    for d, _, fs in os.walk(TMP):
        try: os.chmod(d, 0o755)
        except OSError: pass
    shutil.rmtree(TMP, ignore_errors=True)


def run(proj, *a):
    return subprocess.run([PY, '-I', '-X', 'utf8', RP, '--project', proj] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', env=ENV, creationflags=NOWIN)


def put(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data if isinstance(data, bytes) else data.encode('utf-8'))


def rd(p):
    with open(p, 'rb') as f: return f.read()


class Case(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(TMP, 'p%d' % (time.time_ns() % 10 ** 12)); shutil.copytree(base(), self.p)
        self.pj, self.lj, self.rs = (os.path.join(self.p, n) for n in ('project.json', 'logic.json', 'run_state.json'))

    def broken(self, name): return sorted(glob.glob(os.path.join(self.p, name + '.broken_*')))
    def snap(self, stamp, rel, data): put(os.path.join(self.p, '.autosave', stamp, *rel.split('/')), data)


class Encoding(Case):
    """記事本、PowerShell 5.1（App 內的 AI 用它改檔）存出來的檔帶 BOM 或整份 UTF-16：以前 project.json 一帶 BOM 整個專案就開不了。"""
    def test_bom_project_json(self):
        raw = rd(self.pj); put(self.pj, b'\xef\xbb\xbf' + raw)
        self.assertEqual(C.load_json(self.pj)['mode'], json.loads(raw)['mode'])
        spec = C.load_spec(self.p); self.assertIn('podcast', spec)
        r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-400:])
        j = C.load_json(self.pj); j['name'] = '改過'; C.save_json(self.pj, j, ensure_ascii=False, indent=1)   # 存回去＝一般的 UTF-8，別的欄位都在
        self.assertFalse(rd(self.pj).startswith(b'\xef\xbb\xbf')); self.assertEqual(json.loads(rd(self.pj))['name'], '改過'); self.assertIn('podcast', json.loads(rd(self.pj)))

    def test_utf16_logic_json(self):
        put(self.lj, json.dumps({'params': {'output.fps_num': 30000}, 'modules': {}}).encode('utf-16'))
        self.assertEqual(C.load_logic(self.p)['params'], {'output.fps_num': 30000})
        r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-400:])

    def test_crlf_project_json_still_merges(self):
        """Windows 記事本存的 CRLF：讀進來再存回去不能被當成「別人改過」而走合併失敗。"""
        j = json.loads(rd(self.pj)); put(self.pj, json.dumps(j, ensure_ascii=False, indent=1).replace('\n', '\r\n'))
        s = C.load_json(self.pj); s['name'] = 'crlf'; C.save_json(self.pj, s, ensure_ascii=False, indent=1)
        self.assertEqual(json.loads(rd(self.pj))['name'], 'crlf')


class BrokenFiles(Case):
    """真的跑 run_pipeline：專案裡某個狀態檔壞了，以前每次啟動都是一串 Traceback（流程永遠起不來）。"""
    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stderr[-500:]); self.assertNotIn('Traceback', r.stderr); self.assertIn('多機排列', r.stdout)

    def test_run_state_variants(self):
        good = json.dumps({'mode': 'talk', 'steps': {'sync': {'state': 'done'}}, 'waiting': None})
        for name, data in (('空檔', b''), ('寫到一半', good[:30]), ('全是 0', b'\x00' * 64), ('是清單', '[]'), ('是 null', 'null')):
            with self.subTest(name):
                for f in self.broken('run_state.json'): os.remove(f)
                put(self.rs, data); r = run(self.p, '--list'); self.ok(r)
                self.assertRegex(r.stderr, '⚠|run_state'); self.assertFalse(os.path.exists(self.rs), '壞檔要移開，下次不再警告')
                kept = self.broken('run_state.json') + [n for n in os.listdir(self.p) if n == 'run_state.bad.json']      # 流程區（nx-77-fb-flow）存成 run_state.bad.json，整合後兩種檔名都算
                if (data if isinstance(data, bytes) else data.encode()).strip(b'\x00'): self.assertEqual(len(kept), 1, '有內容的壞檔要留一份')
                self.ok(run(self.p, '--list'))

    def test_run_state_odd_shapes(self):
        """最外層是物件但裡面形狀不對（手動改壞）：不當掉。"""
        for data in ({'mode': 'talk', 'steps': []}, {'mode': 'talk', 'steps': {'sync': 'done', 'setup': None}}, {'mode': 'talk'}):
            with self.subTest(str(data)):
                put(self.rs, json.dumps(data)); self.ok(run(self.p, '--list'))

    def test_logic_variants_without_backup(self):
        for name, data in (('空檔', b''), ('寫到一半', '{"params": {"output.fps_n'), ('是 null', 'null'), ('是清單', '[1]')):
            with self.subTest(name):
                put(self.lj, data); put(self.rs, json.dumps({'mode': 'talk', 'steps': {'setup': {'state': 'done'}}, 'waiting': None}))
                r = run(self.p, '--list'); self.ok(r); self.assertIn('logic.json', r.stderr); self.assertIn('⚠', r.stderr)
                self.assertFalse(os.path.exists(self.lj)); self.assertFalse(os.path.exists(self.rs), '設定沒了＝已完成的步驟要重新跑，不能照舊標完成')
                self.assertNotIn('✓', r.stdout.split('群組')[0])

    def test_logic_inner_shape(self):
        put(self.lj, '{"params": [], "modules": "x", "stale_from": "sync"}'); self.ok(run(self.p, '--list'))
        self.assertEqual(C.load_logic(self.p)['params'], {})

    def test_project_broken_without_backup(self):
        for name, data in (('空檔', b''), ('寫到一半', rd(self.pj)[:300]), ('尾逗號', rd(self.pj).rstrip()[:-1] + b',}'), ('是清單', b'[]')):
            with self.subTest(name):
                put(self.pj, data); r = run(self.p, '--list')
                self.assertNotEqual(r.returncode, 0); self.assertNotIn('Traceback', r.stderr); self.assertIn('project.json', r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, '一句白話：' + r.stderr[-300:])
                self.assertEqual(rd(self.pj), data if isinstance(data, bytes) else data.encode(), '沒有備份可換＝原檔留在原位不動')
                self.assertEqual(self.broken('project.json'), [], '不能每跑一次就多留一份壞檔')


class Heal(Case):
    """壞檔自救：換回專案 .autosave 裡最新一份讀得懂的同一個檔；壞檔另存；設定／專案檔換過＝分析進度重來。"""
    def test_logic_restored_from_newest_good_snapshot(self):
        self.snap('20261201_101010', 'logic.json', json.dumps({'params': {'a.b': 1}}))
        self.snap('20261202_101010_m', 'logic.json', json.dumps({'params': {'a.b': 2}}))     # 手動版，比上一份新
        self.snap('20261203_101010', 'logic.json', '{"params": {"a.b": 3')                   # 最新那份自己也壞了 → 跳過
        self.snap('20261204_101010', 'project.json', '{}')                                   # 沒有 logic.json 的版本 → 跳過
        put(self.lj, '{"params": {"a.b": 9'); put(self.rs, json.dumps({'mode': 'talk', 'steps': {}}))
        lg = C.load_logic(self.p)
        self.assertEqual(lg['params'], {'a.b': 2}); self.assertEqual(json.loads(rd(self.lj))['params'], {'a.b': 2})
        b = self.broken('logic.json'); self.assertEqual(len(b), 1); self.assertEqual(rd(b[0]), b'{"params": {"a.b": 9')
        self.assertFalse(os.path.exists(self.rs)); self.assertEqual(len(self.broken('run_state.json')), 1)
        self.assertEqual(C.load_logic(self.p)['params'], {'a.b': 2}); self.assertEqual(len(self.broken('logic.json')), 1, '修好後不再動')

    def test_project_restored_picks_newest_of_snapshot_and_bak(self):
        good = json.loads(rd(self.pj))
        self.snap('20261201_101010', 'project.json', json.dumps(dict(good, name='自動存檔')))
        bak = self.pj + '.bak'; put(bak, json.dumps(dict(good, name='重新連結前的備份')))
        t = time.mktime(time.strptime('20261205_090000', '%Y%m%d_%H%M%S')); os.utime(bak, (t, t))
        put(self.pj + '.bak_out90_20261101000000', '{"name": "更舊'); put(self.pj, rd(self.pj)[:200]); put(self.rs, json.dumps({'mode': 'talk', 'steps': {'sync': {'state': 'done'}}}))
        spec = C.load_spec(self.p)
        self.assertEqual(spec['name'], '重新連結前的備份'); self.assertEqual(json.loads(rd(self.pj))['name'], '重新連結前的備份')
        self.assertEqual(len(self.broken('project.json')), 1); self.assertFalse(os.path.exists(self.rs))
        spec['name'] = '接著改'; C.save_json(self.pj, spec, ensure_ascii=False, indent=1); self.assertEqual(json.loads(rd(self.pj))['name'], '接著改')
        r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-300:]); self.assertNotIn('✓', r.stdout.split('群組')[0])

    def test_project_restore_via_pipeline_prints_note(self):
        self.snap('20261201_101010', 'project.json', rd(self.pj)); put(self.pj, b'{"name": ')
        r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn('⚠', r.stderr); self.assertIn('2026-12-01 10:10', r.stderr); self.assertNotIn('⚠', r.stdout, '說明走 stderr：有些腳本的 stdout 是給 App 解析的 JSON')

    def test_transient_half_written_file_is_not_touched(self):
        """別的程式（不是先寫暫存檔再換的那種）正寫到一半：等一下再讀就好，不能把它當壞檔換掉。"""
        self.snap('20261201_101010', 'logic.json', json.dumps({'params': {'old': 1}}))
        put(self.lj, '{"params": {"new": 1'); th = threading.Timer(0.1, lambda: put(self.lj, '{"params": {"new": 1}}')); th.start()
        try: self.assertEqual(C.load_logic(self.p)['params'], {'new': 1})
        finally: th.join()
        self.assertEqual(self.broken('logic.json'), [])

    def test_transcript_restored(self):
        tp = os.path.join(self.p, 'talk', 'transcript_mix.json'); self.snap('20261201_101010', 'talk/transcript_mix.json', json.dumps([{'s': 0, 'e': 1, 't': '好'}]))
        put(tp, '[{"s": 0, "e"'); j, note = C.heal_json(self.p, tp)
        self.assertEqual(j, [{'s': 0, 'e': 1, 't': '好'}]); self.assertIn('transcript_mix.json', note); self.assertEqual(json.loads(rd(tp)), j)

    def test_no_backup_moves_file_aside(self):
        tp = os.path.join(self.p, 'talk', 'transcript_mix.json'); put(tp, '[{"s": 0, "e"')
        j, note = C.heal_json(self.p, tp); self.assertIsNone(j); self.assertTrue(note.startswith('⚠')); self.assertFalse(os.path.exists(tp))
        self.assertEqual(len(glob.glob(tp + '.broken_*')), 1)
        put(tp, b''); j, note = C.heal_json(self.p, tp); self.assertIsNone(j); self.assertFalse(os.path.exists(tp)); self.assertEqual(len(glob.glob(tp + '.broken_*')), 1, '空檔沒東西可留')

    def test_bad_json_error_says_which_file(self):
        put(self.lj + '.x.json', '{"a": '); put(self.lj + '.y.json', b'')
        for f, word in ((self.lj + '.x.json', '格式'), (self.lj + '.y.json', '空的')):
            with self.assertRaises(ValueError) as c: C.load_json(f)
            self.assertIn(os.path.basename(f), str(c.exception)); self.assertIn(word, str(c.exception))


class CannotWrite(Case):
    """專案資料夾寫不進去（唯讀的外接碟／網路磁碟、磁碟滿、檔被別的程式鎖住）時遇到壞檔：不能卡住，也不能亂刪或說錯原因。
    什麼都不刪、不留暫存檔或一份又一份的壞檔複本；有備份＝這次先照備份的內容進行；說明要講是「寫不進去」。"""
    def leftovers(self, d=None):
        return sorted(n for n in os.listdir(d or self.p) if '.broken_' in n or n.endswith('.tmp'))

    def lock(self, fn):
        """模擬「換不進去／移不開」：os.replace 一律 PermissionError（Windows 檔被鎖住、Mac 唯讀資料夾都是這個錯）。"""
        real, real_w = os.replace, C.SAVE_WAITS
        def no(a, b): raise PermissionError(13, 'Permission denied', b)
        os.replace, C.SAVE_WAITS = no, (0.01,)
        try: return fn()
        finally: os.replace, C.SAVE_WAITS = real, real_w

    def test_backup_exists_but_cannot_be_put_back(self):
        self.snap('20261201_101010', 'logic.json', json.dumps({'params': {'a.b': 2}})); bad = b'{"params": {"a.b": 9'
        put(self.lj, bad); put(self.rs, json.dumps({'mode': 'talk', 'steps': {'sync': {'state': 'done'}}})); rs0 = rd(self.rs)
        j, note = self.lock(lambda: C.heal_json(self.p, self.lj))
        self.assertEqual(j, {'params': {'a.b': 2}}, '這次先照備份的內容進行'); self.assertIn('2026-12-01 10:10', note); self.assertIn(C.msg('cm.101'), note, note)
        self.assertNotIn(C.msg('cm.094') % 'logic.json', note, '不能說「沒有備份」')
        self.assertEqual(rd(self.lj), bad, '壞檔留在原位'); self.assertEqual(rd(self.rs), rs0, '沒換成＝分析進度不動'); self.assertEqual(self.leftovers(), [], '不留暫存檔、不留一份又一份的壞檔複本')
        j, note = C.heal_json(self.p, self.lj)                              # 之後寫得進去了：照常換回、壞檔另存、分析進度重來
        self.assertEqual(j, {'params': {'a.b': 2}}); self.assertEqual(json.loads(rd(self.lj)), j); self.assertEqual(len(self.broken('logic.json')), 1); self.assertFalse(os.path.exists(self.rs))

    def test_no_backup_and_cannot_move_aside(self):
        tp = os.path.join(self.p, 'talk', 'transcript_mix.json'); bad = b'[{"s": 0, "e"'; put(tp, bad)
        j, note = self.lock(lambda: C.heal_json(self.p, tp))
        self.assertIsNone(j); self.assertIn(C.msg('cm.101'), note, note); self.assertEqual(rd(tp), bad); self.assertEqual(self.leftovers(os.path.dirname(tp)), [])
        with self.assertRaises(C.BadJsonError) as c: self.lock(lambda: C.heal_json(self.p, tp, must=True))   # 呼叫端之後還要自己讀這個檔：白話說明後停下，不往下跑出一串追蹤
        self.assertIn(C.msg('cm.101'), str(c.exception)); self.assertEqual(rd(tp), bad)
        with open(os.path.join(ROOT, 'core', 'talk_transcribe_mix.py'), encoding='utf-8') as f: src = f.read()
        self.assertRegex(src, r'common\.heal_json\(PROJ, _bp, must=True, pick=bak_time\)\s*\n\s*except common\.BadJsonError as _e: sys\.exit\(str\(_e\)\)')

    def test_project_json_backup_exists_but_cannot_be_put_back(self):
        self.snap('20261201_101010', 'project.json', rd(self.pj)); bad = rd(self.pj)[:150]; put(self.pj, bad)
        with self.assertRaises(C.BadJsonError) as c: self.lock(lambda: C.load_spec(self.p))
        m = str(c.exception); self.assertIn(C.msg('cm.101'), m, m); self.assertNotIn(C.msg('cm.099'), m, '備份在，不能說「沒有備份可以換回」'); self.assertIn('project.json', m)
        self.assertEqual(rd(self.pj), bad); self.assertEqual(self.leftovers(), [])

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), 'Windows 的資料夾唯讀屬性不擋寫入；root 不受權限限制')
    def test_read_only_project_folder(self):
        """真的唯讀（外接碟不正常退出後被唯讀掛載、沒有寫入權限的網路磁碟）：流程照樣走得下去、訊息講得出原因、資料夾裡什麼都沒變。"""
        self.snap('20261201_101010', 'logic.json', json.dumps({'params': {'a.b': 2}, 'modules': {}})); put(self.lj, b'{"par'); put(self.rs, b'{"mode": "talk", "ste')
        before = {n: rd(os.path.join(self.p, n)) for n in os.listdir(self.p) if os.path.isfile(os.path.join(self.p, n))}
        os.chmod(self.p, 0o555)
        try:
            self.assertEqual(C.load_logic(self.p)['params'], {'a.b': 2})
            r = run(self.p, '--list')
        finally: os.chmod(self.p, 0o755)
        self.assertEqual(r.returncode, 0, r.stderr[-400:]); self.assertNotIn('Traceback', r.stderr); self.assertIn(C.msg('cm.101'), r.stderr, r.stderr[-400:])
        self.assertEqual({n: rd(os.path.join(self.p, n)) for n in os.listdir(self.p) if os.path.isfile(os.path.join(self.p, n))}, before)


W_SRC = r'''
import os, sys
sys.path.insert(0, sys.argv[1]); import common
p, tag = sys.argv[2], sys.argv[3]
for i in range(300): common.save_json(p, {'who': tag, 'i': i, 'pad': 'x' * 4000}, ensure_ascii=False, indent=1)
'''


class Atomic(Case):
    def test_two_processes_saving_the_same_file(self):
        """run_pipeline 存步驟狀態、步驟自己寫進度（common.step_detail）是兩個行程存同一個 run_state.json：以前共用一個暫存檔名，後換檔的那個 FileNotFoundError 整個流程當掉。"""
        f = os.path.join(self.p, 'run_state.json'); src = os.path.join(TMP, 'w.py'); put(src, W_SRC)
        ps = [subprocess.Popen([PY, '-I', '-X', 'utf8', src, os.path.join(ROOT, 'core'), f, t], stderr=subprocess.PIPE, text=True, encoding='utf-8', env=ENV, creationflags=NOWIN) for t in 'AB']
        bad = 0
        while any(p.poll() is None for p in ps):
            try: json.loads(rd(f))
            except (FileNotFoundError, PermissionError): pass                 # Windows：正好撞到別人換檔的那一瞬間會被擋（產品的讀取有重試，這裡只看有沒有讀到半個檔）
            except ValueError: bad += 1
            time.sleep(0.001)                                                 # 像真的讀取者一樣隔一下再讀；不停地讀在 Windows 上等於一直握著檔，換檔永遠被擋
        errs = [p.communicate()[1] for p in ps]
        self.assertEqual([p.returncode for p in ps], [0, 0], ''.join(errs)[-400:]); self.assertEqual(bad, 0, '讀的人不能讀到半個檔')
        self.assertEqual([x for x in os.listdir(self.p) if x.endswith('.tmp')], [])

    def _replace_failing(self, n):
        real = os.replace; left = [n]
        def fake(a, b):
            if left[0] > 0: left[0] -= 1; raise PermissionError(13, 'locked', b)
            return real(a, b)
        return real, fake

    def test_locked_target_is_retried_long_enough(self):
        """Windows：目標檔被防毒／雲端同步／另一個程式開著的那一下，換檔會被拒絕。以前只等 0.45 秒（試 3 次）。"""
        f = os.path.join(self.p, 'talk', 'x.json'); C.save_json(f, {'v': 1}); real, fake = self._replace_failing(10); sl = time.sleep
        os.replace = fake; time.sleep = lambda s: None
        try: C.save_json(f, {'v': 2})
        finally: os.replace = real; time.sleep = sl
        self.assertEqual(json.loads(rd(f)), {'v': 2})

    def test_failed_save_keeps_old_file_and_leaves_no_tmp(self):
        f = os.path.join(self.p, 'talk', 'x.json'); C.save_json(f, {'v': 1}); real, fake = self._replace_failing(10 ** 6); sl = time.sleep
        os.replace = fake; time.sleep = lambda s: None
        try:
            with self.assertRaises(PermissionError): C.save_json(f, {'v': 2})
        finally: os.replace = real; time.sleep = sl
        self.assertEqual(json.loads(rd(f)), {'v': 1}); self.assertEqual(os.listdir(os.path.dirname(f)), ['x.json'], '失敗不能留暫存檔')

    def test_disk_full_while_writing(self):
        f = os.path.join(self.p, 'talk', 'x.json'); C.save_json(f, {'v': 1}); real = json.dump
        def full(obj, fp, **kw): fp.write('{"v": '); raise OSError(28, 'No space left on device')
        json.dump = full
        try:
            with self.assertRaises(OSError): C.save_json(f, {'v': 2})
            pj = C.load_json(self.pj); pj['name'] = 'x'
            with self.assertRaises(OSError): C.save_json(self.pj, pj)
        finally: json.dump = real
        self.assertEqual(json.loads(rd(f)), {'v': 1}); self.assertEqual(os.listdir(os.path.dirname(f)), ['x.json'])
        self.assertNotEqual(json.loads(rd(self.pj))['name'], 'x'); self.assertEqual([x for x in os.listdir(self.p) if x.endswith('.tmp')], [])

    def test_transcript_files_are_written_atomically(self):
        """逐字稿（最貴的成品，重聽要幾十分鐘）以前直接開檔覆寫：寫到一半當機／斷電＝留下半個檔，之後每次跑到這步都當掉。"""
        src = open(os.path.join(ROOT, 'core', 'talk_transcribe_mix.py'), encoding='utf-8').read()
        self.assertEqual(re.findall(r"json\.dump\([^\n]*?open\((?:MIXP|OPP|_p), 'w'", src), [])
        self.assertGreaterEqual(len(re.findall(r'common\.save_json\((?:MIXP|OPP|_p),', src)), 5)
        self.assertIn('common.heal_json(PROJ, _bp, must=True, pick=bak_time)', src)

    def test_os_error_in_plain_words(self):
        self.assertEqual(C.os_why(OSError(28, 'No space left on device')), C.msg('cm.100'))
        self.assertEqual(C.os_why(PermissionError(13, 'Permission denied')), C.msg('cm.101'))
        self.assertEqual(C.os_why("PermissionError: [WinError 32] 程序無法存取檔案，因為檔案正由另一個程序使用。: 'x.wav'"), C.msg('cm.101'))
        self.assertEqual(C.os_why("OSError: [WinError 112] 磁碟空間不足。"), C.msg('cm.100'))
        self.assertEqual(C.os_why("[Errno 2] No such file or directory: 'E:/x.mp4'"), C.msg('cm.103'))
        self.assertEqual(C.os_why('對齊失敗：相關太低'), '對齊失敗：相關太低')
        self.assertTrue(all(C.msg(k) != k for k in ('cm.100', 'cm.101', 'cm.102', 'cm.103')))


class BusyTarget(Case):
    """做好的聲音檔要換掉舊的那支，舊的正被 App 自己的預覽播放器開著：Windows 上直接蓋掉會「存取被拒」，整步失敗
    （2026-12-22 使用者回報的是 暫存/spk_<名>.wav，那一支與對齊檔由對時那邊處理；這裡是其他四支聲音成品）。
    模擬那個鎖：目標檔被開著時不能被蓋掉，但可以改名。"""
    def held(self, path):
        real = os.replace
        def fake(a, b):
            if os.path.abspath(b) == os.path.abspath(path) and os.path.exists(b) and self.locked: raise PermissionError(13, '存取被拒', a, 5, b)
            return real(a, b)
        return real, fake

    def test_audio_file_regenerated_while_player_holds_old_file(self):
        """重寫成 RF64 的錄音（預覽與交棒讀的那支）：來源換了要重做，舊的那支正被播放器開著也要換得進去。"""
        ff = C.load_tools().get('ffmpeg', 'ffmpeg'); src = os.path.join(self.p, 'rec.wav'); out = os.path.join(self.p, 'audio', 'rec.rf64.wav')
        mk = lambda sec: subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=%d' % sec, '-ar', '48000', '-ac', '1', src], check=True, creationflags=NOWIN)
        mk(1); self.assertEqual(C.wav_unwrap(src, out), out); first = rd(out); self.assertGreater(len(first), 90000)
        mk(2); self.locked = True; real, fake = self.held(out); os.replace = fake; sl = time.sleep; time.sleep = lambda s: None
        try: self.assertEqual(C.wav_unwrap(src, out), out)
        finally: os.replace = real; time.sleep = sl
        self.assertGreater(len(rd(out)), len(first) + 90000, '要換成新來源做出來的檔'); d = os.path.dirname(out)
        self.assertEqual([x for x in os.listdir(d) if '.tmp' in x], [], '不留暫存檔：' + str(os.listdir(d)))
        mk(3); self.assertEqual(C.wav_unwrap(src, out), out); self.assertEqual([x for x in os.listdir(d) if x.endswith('.old')], [], '讓位的舊檔下次順手清掉')
        with open(os.path.join(ROOT, 'core', 'common.py'), encoding='utf-8') as f: code = f.read()
        for fn in ('wav_unwrap', 'rec_join', 'spk_stems', 'dn_make'):
            body = code[code.index('\ndef %s(' % fn):]; body = body[:body.index('\ndef ', 5)]
            self.assertIn('put_file(tmp, ', body, fn); self.assertNotIn('os.replace(tmp, ', body, fn)

    def test_swap_in_plain(self):
        d = os.path.join(self.p, 'x'); a, b = os.path.join(d, 'a.wav'), os.path.join(d, 'b.wav'); put(a, 'new'); put(b, 'old')
        C.swap_in(a, b); self.assertEqual(rd(b), b'new'); self.assertEqual(os.listdir(d), ['b.wav'])
        put(a, 'new2'); os.remove(b); C.swap_in(a, b); self.assertEqual(rd(b), b'new2')          # 目標不存在也行

    def test_swap_in_when_even_rename_is_refused(self):
        """連改名讓位都不行（防毒掃描中、別的程式獨占開著）：等一下再試；一直不行＝丟 PermissionError，舊檔原封不動。"""
        d = os.path.join(self.p, 'x'); a, b = os.path.join(d, 'a.wav'), os.path.join(d, 'b.wav'); put(a, 'new'); put(b, 'old'); real = os.replace; n = [0]
        def fake(x, y):
            n[0] += 1
            if n[0] <= 6: raise PermissionError(13, '存取被拒', x, 32, y)
            return real(x, y)
        os.replace = fake; sl = time.sleep; time.sleep = lambda s: None
        try: C.swap_in(a, b)
        finally: os.replace = real; time.sleep = sl
        self.assertEqual(rd(b), b'new'); put(a, 'new3')
        os.replace = lambda x, y: (_ for _ in ()).throw(PermissionError(13, '存取被拒', x, 32, y)); time.sleep = lambda s: None
        try:
            with self.assertRaises(PermissionError): C.swap_in(a, b)
        finally: os.replace = real; time.sleep = sl
        self.assertEqual(rd(b), b'new')


class LongName(Case):
    def test_long_media_folder_name(self):
        """素材資料夾名字很長：以前專案資料夾照抄整個名字（這裡 125 個字），Windows 上裡面的暫存檔、自動存檔路徑超過 260 字上限，步驟寫檔失敗。"""
        name = '客戶新聞雜誌專訪第一二三四集三機加無線麥克風最終版給剪接師' * 4
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--mode', 'talk', '--name', name, '--dir', os.path.join(self.p, 'out')], capture_output=True, text=True, encoding='utf-8', env=ENV, creationflags=NOWIN)
        self.assertEqual(r.returncode, 0, r.stderr[-300:]); j = json.loads(r.stdout.strip().splitlines()[-1]); d = os.path.basename(j['project'])
        self.assertTrue(os.path.isfile(os.path.join(j['project'], 'project.json'))); self.assertLessEqual(len(d), 9 + 60); self.assertLessEqual(len(d.encode('utf-8')), 9 + 150)
        self.assertEqual(j['name'], name, '顯示的專案名稱不截')

    def test_setting_can_be_saved_after_logic_json_broke(self):
        put(self.lj, '{"params": {"a'); src = os.path.join(self.p, 'edit'); os.makedirs(src)
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'logic_apply.py'), '--project', self.p, '--from', src], capture_output=True, text=True, encoding='utf-8', env=ENV, creationflags=NOWIN)
        self.assertEqual(r.returncode, 0, r.stderr[-400:]); self.assertIsInstance(json.loads(rd(self.lj)), dict)


class AfterReboot(Case):
    """斷電／當機／強制重開機後，run.lock 與 run_state.json 裡記的行程編號可能已經是別的程式（這裡用測試行程自己的編號當那個「別的程式」）。"""
    OLD = '2000-01-01 00:00:00'

    def test_before_boot(self):
        self.assertIsNotNone(C.boot_time()); self.assertLess(C.boot_time(), time.time())
        self.assertTrue(C.before_boot(self.OLD)); self.assertTrue(C.before_boot(946684800))
        self.assertFalse(C.before_boot(time.time())); self.assertFalse(C.before_boot(time.strftime('%Y-%m-%d %H:%M:%S')))
        for x in (None, '', '?', 'abc'): self.assertFalse(C.before_boot(x), x)

    def test_lock_from_before_reboot_is_stale(self):
        put(os.path.join(self.p, 'run.lock'), json.dumps({'pid': os.getpid(), 'started': self.OLD}))
        r = run(self.p, '--group', 'no_such_group')
        self.assertNotEqual(r.returncode, 4, '以前：永遠回「已有分析在跑」，使用者只能自己去刪 run.lock'); self.assertNotIn('"busy"', r.stdout)

    def test_live_lock_still_blocks(self):
        put(os.path.join(self.p, 'run.lock'), json.dumps({'pid': os.getpid(), 'started': time.strftime('%Y-%m-%d %H:%M:%S')}))
        r = run(self.p, '--group', 'no_such_group'); self.assertEqual(r.returncode, 4); self.assertIn('"busy": true', r.stdout)

    def test_running_step_from_before_reboot(self):
        put(self.rs, json.dumps({'mode': 'talk', 'steps': {'sync': {'state': 'running', 'pid': os.getpid(), 'started': self.OLD, 'started_at': 946684800}}, 'waiting': None}))
        r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-300:])
        line = next(l for l in r.stdout.splitlines() if '影音對齊' in l and '群組' not in l); self.assertNotIn('running', line)

    @unittest.skipIf(os.name == 'nt', 'Windows 的資料夾唯讀屬性擋不住寫入')
    def test_state_cannot_be_saved(self):
        """進度寫不進去（唯讀、磁碟滿、被鎖住）：以前 run_pipeline 直接當掉（正在跑的步驟變孤兒）；現在印一行說明、照跑。"""
        os.makedirs(os.path.join(self.p, 'run_logs'), exist_ok=True); os.chmod(self.p, 0o555)
        try: r = run(self.p, '--reset')
        finally: os.chmod(self.p, 0o755)
        self.assertEqual(r.returncode, 0, r.stderr[-400:]); self.assertNotIn('Traceback', r.stderr); self.assertIn('⚠', r.stderr)


class ReadWhileReplaced(Case):
    """Windows 實機量到（2026-12-23）：一邊連續「寫暫存檔→改名蓋過去」、一邊連續讀同一個檔，讀的人 4 萬次有 12～115 次 open 被擋（PermissionError）。
    以前撞到＝讀專案檔的步驟直接失敗。這裡讓前兩次 open 被擋、第三次才放行。"""
    def _blocked(self, path, times):
        real = open; left = [times]
        def fake(f, *a, **k):
            if os.path.abspath(os.fspath(f)) == os.path.abspath(path) and left[0] > 0:
                left[0] -= 1; raise PermissionError(13, 'Permission denied', os.fspath(f))
            return real(f, *a, **k)
        C.open = fake; self.addCleanup(lambda: C.__dict__.pop('open', None)); return left

    def test_read_is_retried_when_the_file_is_being_replaced(self):
        left = self._blocked(self.pj, 2); j = C.load_json(self.pj)
        self.assertEqual(left[0], 0); self.assertTrue(isinstance(j, dict) and j)
        left = self._blocked(self.rs, 2); put(self.rs, json.dumps({'steps': {}, 'waiting': None}))
        self.assertEqual(C.load_json(self.rs), {'steps': {}, 'waiting': None})

    def test_a_file_that_stays_locked_still_fails_loudly(self):
        self._blocked(self.pj, 99); t0 = time.time()
        with self.assertRaises(PermissionError): C.load_json(self.pj)
        self.assertLess(time.time() - t0, 3, '一直被鎖住＝等一下就放棄、照實丟出去，不能卡住')

    def test_save_waits_for_a_reader_to_let_go(self):
        """存檔前要比對「磁碟上還是不是我讀到的那一份」：這一讀被擋到也算在重試裡。"""
        f = os.path.join(self.p, 'talk', 'x.json'); os.makedirs(os.path.dirname(f), exist_ok=True); put(f, '{"a": 1}')
        self._blocked(f, 2); C._save_json(f, {'a': 2}, '{"a": 1}'); self.assertEqual(json.loads(rd(f)), {'a': 2})
        self.assertEqual([n for n in os.listdir(os.path.dirname(f)) if n.endswith('.tmp')], [])


class PidReuse(Case):
    """分析被強制結束（App 當掉、工作管理員結束、登出）後紀錄留著，沒有重開機：同一個行程編號被系統給了別的程式（Windows 很快就會）。
    以前只看「編號還在」：永遠回「已有分析在跑」、步驟永遠顯示執行中（按停止會結束到那個不相干的程式）。
    這裡的「別的程式」＝剛啟動的另一個行程，紀錄的時間是 10 分鐘前；對照組＝紀錄時間在它啟動之後（真的還在跑），照樣算在。"""
    def setUp(self):
        super().setUp(); self.other = subprocess.Popen([PY, '-c', 'import time; time.sleep(120)'], creationflags=NOWIN); time.sleep(0.4)
        self.ago = time.time() - 600; self.fmt = lambda t: time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))

    def tearDown(self):
        self.other.kill(); self.other.wait()

    def test_proc_started_and_pid_reused(self):
        t = C.proc_started(self.other.pid); self.assertIsNotNone(t); self.assertLess(abs(time.time() - t), 30)
        self.assertTrue(C.pid_reused(self.other.pid, self.ago)); self.assertTrue(C.pid_reused(self.other.pid, self.fmt(self.ago)))
        for when in (time.time(), self.fmt(time.time()), None, '', '?'): self.assertFalse(C.pid_reused(self.other.pid, when), when)
        dead = subprocess.Popen([PY, '-c', 'pass'], creationflags=NOWIN); dead.wait()
        self.assertIsNone(C.proc_started(dead.pid)); self.assertFalse(C.pid_reused(dead.pid, self.ago), '不在了＝交給原本的存活判斷')

    def test_lock_whose_pid_now_belongs_to_another_program(self):
        lock = os.path.join(self.p, 'run.lock'); put(lock, json.dumps({'pid': self.other.pid, 'started': self.fmt(self.ago)}))
        r = run(self.p, '--group', 'no_such_group'); self.assertNotEqual(r.returncode, 4, r.stdout[-200:]); self.assertNotIn('"busy"', r.stdout)
        put(lock, json.dumps({'pid': self.other.pid, 'started': self.fmt(time.time())}))
        r = run(self.p, '--group', 'no_such_group'); self.assertEqual(r.returncode, 4, '紀錄在它啟動之後＝真的還在跑，照樣擋'); self.assertIn('"busy": true', r.stdout)

    def test_running_step_whose_pid_now_belongs_to_another_program(self):
        rec = lambda t: json.dumps({'mode': 'talk', 'steps': {'sync': {'state': 'running', 'pid': self.other.pid, 'started': self.fmt(t), 'started_at': t}}, 'waiting': None})
        line = lambda r: next(l for l in r.stdout.splitlines() if '影音對齊' in l and '群組' not in l)
        put(self.rs, rec(self.ago)); r = run(self.p, '--list'); self.assertEqual(r.returncode, 0, r.stderr[-300:]); self.assertNotIn('running', line(r))
        put(self.rs, rec(time.time())); r = run(self.p, '--list'); self.assertIn('running', line(r), '真的還在跑的步驟不能被當成中斷')


TL_SRC = r"""
import os, sys
core, proj = sys.argv[1], sys.argv[2]
sys.argv = ['run_pipeline.py', '--project', proj, '--list']; sys.path.insert(0, core)
import run_pipeline as rp
CSV = '"python.exe","4242","Console","1","12,345 K"\r\n'.encode('ascii')
TABLE = ('\r\n映像名稱                       PID 工作階段名稱      工作階段 #    RAM使用量\r\n========================= ======== ================ =========== ============\r\n'
         'python.exe                    4242 Console                    1     12,345 K\r\n').encode('cp950')
NONE = '資訊: 沒有執行符合指定準則的工作。\r\n'.encode('cp950')
class R: returncode = 0
def fake(cmd, **kw):
    assert cmd[0] == 'tasklist', cmd
    out = (CSV if '/NH' in cmd else TABLE) if '4242' in cmd[2] else NONE; r = R()
    if kw.get('text') or kw.get('encoding') or kw.get('universal_newlines'):
        try: r.stdout = out.decode('utf-8')
        except UnicodeDecodeError: r.stdout = None        # 真的 subprocess：讀取執行緒丟 UnicodeDecodeError，stdout 是 None
    else: r.stdout = out
    return r
rp.subprocess.run = fake; rp.os.name = 'nt'
print('ALIVE=%s GONE=%s' % (rp.pid_alive(4242), rp.pid_alive(4243)))
"""


class WindowsTasklist(Case):
    """中文 Windows：tasklist 印的是系統碼頁（cp950），App 一律用 UTF-8 模式啟動 Python（-X utf8），以前 text=True 解不開 →
    「行程還在嗎」一律回不在：同一個專案可以同時跑兩個流程、別人正在跑的步驟被當成已取消。實機確認過（2026-12-23，Windows 10 繁中）。
    這裡把 tasklist 換成同樣位元組的假輸出，在任何系統都能驗。"""
    def test_alive_check_does_not_decode_tasklist_output(self):
        drv = os.path.join(self.p, 'tl_drv.py'); put(drv, TL_SRC)
        r = subprocess.run([PY, '-I', '-X', 'utf8', drv, os.path.join(ROOT, 'core'), self.p], capture_output=True, text=True, encoding='utf-8', errors='replace', env=ENV, creationflags=NOWIN)
        self.assertEqual(r.returncode, 0, r.stderr[-400:]); self.assertIn('ALIVE=True GONE=False', r.stdout, r.stdout[-200:] + r.stderr[-300:])


if __name__ == '__main__':
    unittest.main(verbosity=2)
