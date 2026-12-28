"""-77 打包前再檢查（剪輯點、贅字、字幕區塊）的回歸測試；狀態表在 knowledge/檢查_cuts_2026-12-23.md。
python -I -X utf8 tests/test_cuts_recheck.py
每一項都是「修改前會失敗」的狀態：檔案寫到一半／兩個程序同時寫／空講者／缺講者逐字稿／平移後補做／輸出後只改字幕。
在暫存資料夾合成小專案（不需要影片檔；要聲音的自己合成 wav）。"""
import json, math, os, shutil, struct, subprocess, sys, tempfile, time, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402
from test_retime_followups import Base as PipeBase, jw, jr

FPS = 30
try: _FF = common.load_tools().get('ffmpeg', 'ffmpeg'); HAS_FF = bool(shutil.which(_FF) or os.path.exists(_FF))
except Exception: HAS_FF = False
BASE = [('a.mp4', 'A', 'A', 4), ('wide.mp4', 'wide', None, 4), ('a.mp4', 'A', 'A', 4), ('wide.mp4', 'wide', None, 4), ('b.mp4', 'B', 'B', 4)]   # 每段 4 秒，共 600 格


def raw(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: f.write(s)


def words(a, b, ch):
    """每 0.5 秒一個字（0.3 秒長），8 個字一句"""
    segs, t = [], a
    while t < b - 0.01:
        w = []
        while len(w) < 8 and t < b - 0.01: w.append([round(t, 2), round(t + 0.3, 2), ch]); t += 0.5
        segs.append({'s': w[0][0], 'e': w[-1][1], 't': ''.join(x[2] for x in w), 'w': w})
    return segs


def make_proj(d, audio=False):
    """A 講 0–8 秒、B 講 8–20 秒；包絡＝字的 0.3 秒有聲、其餘安靜。audio＝真的產生 main.wav 並設成主混音（包絡不預先放）。"""
    spk = [{'name': 'A', 'camera': 'a.mp4', 'camera_offset_s': 0.0}, {'name': 'B', 'camera': 'b.mp4', 'camera_offset_s': 0.0}]
    spec = {'name': 't', 'mode': '訪談長片', 'output': {'width': 1920, 'height': 1080, 'fps_num': FPS, 'fps_den': 1}, 'media': {'dir': os.path.join(d, 'media'), 'glob': '*.mp4'},
            'podcast': {'wide': {'camera': 'wide.mp4', 'offset_s': 0.0}, 'switch': {'min_shot_s': 1.0}, 'speakers': spk},
            'talk': {'apply': {'overrides': [], 'jump_cut': {'enabled': False}, 'sliver_merge_s': 0.1}}}
    clips, t = [], 0
    for i, (src, cam, sp, sec) in enumerate(BASE, 1):
        clips.append({'id': i, 'source': src, 'in_s': float(t), 'frames': sec * FPS, 'speaker': sp, 'camera': cam, 'reason': 'speech'}); t += sec
    jw(os.path.join(d, 'speaker_switch', 'cutlist.json'), {'start_s': 0.0, 'clips': clips})
    jw(os.path.join(d, 'talk', 'transcript_A.json'), words(0, 8, '甲')); jw(os.path.join(d, 'talk', 'transcript_B.json'), words(8, 20, '乙'))
    jw(os.path.join(d, 'talk', 'transcript_mix.json'), words(0, 8, '甲') + words(8, 20, '乙'))
    if audio:
        os.makedirs(os.path.join(d, 'media'), exist_ok=True); p = os.path.join(d, 'media', 'main.wav'); buf = bytearray()
        for i in range(20 * 16000):
            x = i / 16000.0; buf += struct.pack('<h', int(9000 * math.sin(2 * math.pi * 440 * x)) if (x % 0.5) < 0.3 else 0)
        with wave.open(p, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(bytes(buf))
        spec['podcast']['main_audio'] = {'file': p}
    else:
        lv = [-20.0 if ((i * 0.02) % 0.5) < 0.3 else -60.0 for i in range(1000)]
        for n in ('main', 'A', 'B'): jw(os.path.join(d, 'talk', 'lv_%s.json' % n), lv)
    jw(os.path.join(d, 'project.json'), spec)
    return spec


def py(d, script, *a):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, script)] + (['--project', d] if d else []) + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace')
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def frames(d): return sum(c['frames'] for c in jr(d, 'speaker_switch', 'cutlist_final.json')['clips'])


class Tmp(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='cuts_recheck_'); self.spec = make_proj(self.d)
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def T(self, *a): return os.path.join(self.d, 'talk', *a)
    def edit(self, f):
        s = jr(self.d, 'project.json'); f(s); jw(os.path.join(self.d, 'project.json'), s)
    def plain(self, rc, out, code, *has):
        self.assertEqual(rc, code, out[-600:]); self.assertNotIn('Traceback', out)
        for h in has: self.assertIn(h, out)


class SaveJson(unittest.TestCase):
    """兩個程序同時存同一個檔（字幕重產兩個同時跑、連剪兩刀各跑一次套用剪輯）：以前共用 <檔>.tmp，後換檔的那個丟 FileNotFoundError（Windows＝存取被拒）。"""
    def setUp(self): self.d = tempfile.mkdtemp(prefix='cuts_recheck_sj_')
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_two_processes_same_file(self):
        path, ready, go = os.path.join(self.d, 'x.json'), os.path.join(self.d, 'ready'), os.path.join(self.d, 'go')
        slow = ("import os, sys, time; sys.path.insert(0, %r); import common\n"
                "real = os.replace\n"
                "def slow(a, b):\n"
                "    open(%r, 'w').close(); t = time.time()\n"
                "    while not os.path.exists(%r) and time.time() - t < 20: time.sleep(0.02)\n"
                "    return real(a, b)\n"
                "os.replace = slow\n"
                "common.save_json(%r, {'who': 'A'})\n") % (CORE, ready, go, path)
        a = subprocess.Popen([sys.executable, '-I', '-c', slow], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)   # A 寫好暫存檔、停在換檔前
        t = time.time()
        while not os.path.exists(ready) and time.time() - t < 20: time.sleep(0.02)
        self.assertTrue(os.path.exists(ready), 'A 沒有跑到換檔')
        b = subprocess.run([sys.executable, '-I', '-c', "import sys; sys.path.insert(0, %r); import common; common.save_json(%r, {'who': 'B'})" % (CORE, path)], capture_output=True, text=True)   # B 這時整個存完
        self.assertEqual(b.returncode, 0, b.stderr[-400:])
        open(go, 'w').close(); out = a.communicate(timeout=30)[0]
        self.assertEqual(a.returncode, 0, out[-600:])                     # 以前：A 的暫存檔被 B 換走 → FileNotFoundError
        self.assertEqual(jr(path), {'who': 'A'})
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith('.tmp')], [])

    def test_levels_cache_not_left_half_written(self):
        """音量包絡快取寫到一半出錯（被取消／磁碟滿）：舊的那份要原封不動。以前直接開檔寫＝留下半份，之後字幕與每一次手動剪都讀不了。"""
        p, src = os.path.join(self.d, 'lv_main.json'), os.path.join(self.d, 'src.bin')
        jw(p, [1.0, 2.0]); raw(p + '.src', 'old-signature'); raw(src, 'x')
        with self.assertRaises(TypeError): common.cached_levels(p, src, lambda: [1.0, 2.0, object()])   # 寫到第三個值才出錯
        self.assertEqual(jr(p), [1.0, 2.0])
        self.assertEqual([f for f in os.listdir(self.d) if f.endswith('.tmp')], [])


class WorkLock(Tmp):
    """同一個專案同一種工作一次只做一個：後開始的等前一個做完才讀檔（不然先開始、讀到舊內容的那個晚寫完，剪輯清單／字幕就停在舊的）。"""
    def hold(self, name):
        ready, go = os.path.join(self.d, 'ready_' + name), os.path.join(self.d, 'go_' + name)
        code = ("import os, sys, time; sys.path.insert(0, %r); import common\n"
                "L = common.work_lock(%r, %r); open(%r, 'w').close(); t = time.time()\n"
                "while not os.path.exists(%r) and time.time() - t < 30: time.sleep(0.02)\n") % (CORE, self.d, name, ready, go)
        h = subprocess.Popen([sys.executable, '-I', '-c', code]); t = time.time()
        while not os.path.exists(ready) and time.time() - t < 20: time.sleep(0.02)
        self.assertTrue(os.path.exists(ready)); return h, go

    def waits(self, name, script, *a):
        h, go = self.hold(name)
        try:
            p = subprocess.Popen([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, script), '--project', self.d] + list(a), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
            time.sleep(1.5); self.assertIsNone(p.poll(), '前一個還沒做完，這個就做完了（沒有等）')
            open(go, 'w').close(); out = p.communicate(timeout=60)[0]; self.assertEqual(p.returncode, 0, out[-400:])
        finally:
            open(go, 'w').close(); h.wait(timeout=30)

    def test_apply_cuts_waits_for_the_running_one(self): self.waits('apply', 'apply_cuts.py')

    def test_caption_build_waits_for_the_running_one(self): self.waits('captions_captions', 'caption_build.py', '--srt', '--timeline')

    def test_gives_up_instead_of_hanging(self):
        h, go = self.hold('x')
        try:
            t = time.time(); f = common.work_lock(self.d, 'x', wait_s=0.4); dt = time.time() - t
            self.assertIsNotNone(f); f.close(); self.assertGreater(dt, 0.3); self.assertLess(dt, 15.0)   # 等不到就照做，不會一直卡著（持有的那個最多等 30 秒才放）
        finally:
            open(go, 'w').close(); h.wait(timeout=30)
        t = time.time(); f = common.work_lock(self.d, 'x', wait_s=20.0); self.assertLess(time.time() - t, 10.0); f.close()   # 前一個結束（含當掉）鎖就放開（門檻放寬：機器很忙時也不誤報）

    def test_other_project_or_other_work_not_blocked(self):
        h, go = self.hold('apply')
        try:
            t = time.time(); f = common.work_lock(self.d, 'captions_captions', wait_s=25.0); g = common.work_lock(self.d + '_other', 'apply', wait_s=25.0)
            self.assertLess(time.time() - t, 10.0); f.close(); g.close()                      # 被擋住的話至少要等 25 秒
        finally:
            open(go, 'w').close(); h.wait(timeout=30)


class ApplyCuts(Tmp):
    CUT = [{'src_a': 5.0, 'src_b': 6.0, 'action': 'remove', 'source': 'manual', 'exact': True}]   # 時間軸上剪 1 秒（30 格），不貼齊

    def test_levels_half_written(self):
        raw(self.T('lv_main.json'), '[-20.0, -20.0, -6'); jw(self.T('manual_cuts.json'), self.CUT)
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertEqual(frames(self.d), 570)

    def test_plan_half_written_says_how_to_fix(self):
        for junk in ('', '[{"src_a": 1.0, "src_b"', '{"removals": []}'):
            raw(self.T('cut_plan.json'), junk); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 2, 'talk/cut_plan.json')
        self.assertFalse(os.path.exists(os.path.join(self.d, 'speaker_switch', 'cutlist_final.json')))

    def test_plan_bad_rows_skipped_not_guessed(self):
        jw(self.T('cut_plan.json'), [{'src_a': None, 'src_b': 4.0}, {'src_a': 1.0}, 'x', {'src_a': 10.0, 'src_b': 11.0}])   # 空值以前被當成 0 秒＝從頭多剪 4 秒；缺鍵＝KeyError
        raw(self.T('cut_plan_nan.json'), '[{"src_a": NaN, "src_b": 3.0}]')
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠'); self.assertEqual(frames(self.d), 570)
        rc, out = py(self.d, 'apply_cuts.py', '--cuts', self.T('cut_plan_nan.json')); self.plain(rc, out, 0, '⚠'); self.assertEqual(frames(self.d), 600)

    def test_manual_bad_rows_do_not_block_later_cuts(self):
        jw(self.T('manual_cuts.json'), [{'action': 'remove'}, 'x', None, {'src_a': 2.0, 'src_b': 2.0, 'action': 'remove'}, {'src_a': 3, 'src_b': 1, 'action': 'remove'}] + self.CUT)
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠'); self.assertEqual(frames(self.d), 570)   # 以前 KeyError：之後每一次手動剪都失敗

    def test_manual_half_written(self):
        raw(self.T('manual_cuts.json'), '[{"src_a": 1.0,'); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 2, 'talk/manual_cuts.json')

    def test_base_missing_or_half_written(self):
        p = os.path.join(self.d, 'speaker_switch', 'cutlist.json')
        raw(p, '{"start_s": 0.0, "clips": [{"id": 1'); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 2, 'speaker_switch/cutlist.json')
        os.remove(p); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 2, 'speaker_switch/cutlist.json')

    def test_project_holes(self):
        def f(s): s['podcast']['speakers'][0]['camera_offset_s'] = None; s['podcast']['wide']['offset_s'] = None; s['podcast']['speakers'].append({'name': 'C'})
        self.edit(f); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertEqual(frames(self.d), 600)

    def test_durations_cache_half_written(self):
        raw(os.path.join(self.d, 'cache_durations.json'), '{"a.mp4": 12.'); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertEqual(frames(self.d), 600)

    def test_interject_transcript_unreadable_is_skipped_with_warning(self):
        """插話改全景要讀講者的逐字稿；讀不到＝這次不做那一項、其他照剪，並警告（以前整步丟 JSON 錯誤）。"""
        def f(s): s['talk']['apply']['interject'] = {'speaker': 'A'}
        self.edit(f); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertNotIn('⚠', out)   # 讀得到：沒有警告
        raw(self.T('transcript_B.json'), '[{"s": 8.0, "w": [[8.0'); jw(self.T('manual_cuts.json'), self.CUT)
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.interjectSkip')); self.assertEqual(frames(self.d), 570)

    def test_empty_result_is_warned(self):
        """剪完是空的時間軸：照做（整段剪掉可能是故意的），但要說；以前 0 個片段、沒有任何訊息。"""
        jw(self.T('cut_plan.json'), [{'src_a': 0.0, 'src_b': 10.0}]); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertNotIn('⚠', out)
        jw(self.T('cut_plan.json'), [{'src_a': 0.0, 'src_b': 20.0}]); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.allCut')); self.assertEqual(frames(self.d), 0)
        os.remove(self.T('cut_plan.json')); jw(os.path.join(self.d, 'speaker_switch', 'cutlist.json'), {'start_s': 0.0, 'clips': []})
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.emptyBase'))

    def test_total_checked_before_saving(self):
        """總格數不符（程式算錯）＝不能把錯的清單存出去。以前先存檔才檢查，錯的已經蓋掉好的。這裡看程式的順序（從輸入製造不出算錯的情況）。"""
        with open(os.path.join(CORE, 'apply_cuts.py'), encoding='utf-8') as f: src = f.read()
        self.assertIn("common.msg('cutq.badTotal')", src); self.assertLess(src.index("common.msg('cutq.badTotal')"), src.index('common.save_json(out_p'))

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), '用資料夾唯讀模擬「存不進去」：Windows／root 模擬不出來（Windows 實機另驗檔案被別的程式開著）')
    def test_cannot_write_says_so(self):
        """存不進去（Windows：檔案被別的程式開著；這裡用唯讀資料夾模擬）：一句白話＋檔名，不丟程式錯誤；原本的清單還在。"""
        self.plain(*py(self.d, 'apply_cuts.py'), 0); before = jr(self.d, 'speaker_switch', 'cutlist_final.json'); jw(self.T('manual_cuts.json'), self.CUT)
        sw = os.path.join(self.d, 'speaker_switch'); os.chmod(sw, 0o555)
        try: rc, out = py(self.d, 'apply_cuts.py')
        finally: os.chmod(sw, 0o755)
        self.assertNotEqual(rc, 0); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.locked').replace('{f}', 'cutlist_final.json'), out)
        self.assertEqual(jr(self.d, 'speaker_switch', 'cutlist_final.json'), before)

    def test_disk_full_says_so(self):
        """存檔時磁碟滿：一句白話（以前是程式錯誤）。磁碟塞不滿，改成讓存檔那一步丟出「空間不足」；套用剪輯與字幕都驗。"""
        self.plain(*py(self.d, 'apply_cuts.py'), 0)
        for script, extra, fn in (('apply_cuts.py', [], 'save_json'), ('caption_build.py', ['--srt', '--timeline'], 'save_json')):
            code = ('import errno, runpy, sys; sys.path.insert(0, %r); import common\n'
                    'def full(*a, **k): raise OSError(errno.ENOSPC, "No space left on device", str(a[0]))\n'
                    'common.%s = full; sys.argv = %r; runpy.run_path(sys.argv[0], run_name="__main__")') % (CORE, fn, [os.path.join(CORE, script), '--project', self.d] + extra)
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', '-c', code], capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertNotEqual(r.returncode, 0, script); self.assertNotIn('Traceback', r.stderr, script); self.assertIn(common.msg('cutq.diskFull'), r.stderr, script)

    def test_word_cut_without_levels_is_warned(self):
        """量不到音量（包絡不在、來源也不在）：選字剪照字的時間剪——以前不說；時間軸上剪的（exact）本來就不貼齊，不用說。"""
        for n in ('main', 'A', 'B'): os.remove(self.T('lv_%s.json' % n))
        jw(self.T('manual_cuts.json'), self.CUT); rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0); self.assertNotIn(common.msg('cutq.noSnap').split('{n}')[0], out)
        jw(self.T('manual_cuts.json'), [{'src_a': 5.0, 'src_b': 6.0, 'action': 'remove', 'source': 'manual', 'from': 'transcript'}])
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.noSnap').replace('{n}', '1')); self.assertEqual(frames(self.d), 570)

    def test_cut_reference_levels_unreadable_falls_back_with_warning(self):
        raw(self.T('lv_cut.json'), '[-20.0, -3'); jw(self.T('manual_cuts.json'), self.CUT)
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.badLvCut')); self.assertEqual(frames(self.d), 570)

    def test_timeline_history_unreadable_is_kept(self):
        """時間軸拖接點／剪刀的紀錄讀不到：以前當成空的、接著把空清單存回去（拖過的全部不見，還回報成功）。"""
        self.plain(*py(self.d, 'apply_cuts.py'), 0)
        rc, out = py(self.d, 'timeline_edit.py', '--roll', '--clip', '1', '--delta', '15'); self.assertEqual(rc, 0, out[-400:])
        hp = os.path.join(self.d, 'speaker_switch', 'timeline_edits.json'); junk = '[{"op": "roll", "src"'; raw(hp, junk)
        rc, out = py(self.d, 'timeline_edit.py', '--list'); self.assertEqual(rc, 0, out[-300:])
        with open(hp, encoding='utf-8') as f: self.assertEqual(f.read(), junk)                 # 只是列出來：不動它
        rc, out = py(self.d, 'timeline_edit.py', '--roll', '--clip', '1', '--delta', '5')      # 使用者拖接點：當場說、壞的另存、這次不做
        self.assertNotEqual(rc, 0); self.assertIn('timeline_edits.json.bad', out); self.assertFalse(json.loads(out.strip().splitlines()[-1])['ok'])
        with open(hp + '.bad', encoding='utf-8') as f: self.assertEqual(f.read(), junk)
        rc, out = py(self.d, 'timeline_edit.py', '--roll', '--clip', '1', '--delta', '5'); self.assertEqual(rc, 0, out[-300:])   # 再做一次：從新的紀錄開始
        os.remove(hp + '.bad'); raw(hp, junk)
        rc, out = py(self.d, 'apply_cuts.py'); self.plain(rc, out, 0, '⚠', 'timeline_edits.json.bad')   # 套用剪輯重套時遇到：另存＋警告，步驟照樣完成
        with open(hp + '.bad', encoding='utf-8') as f: self.assertEqual(f.read(), junk)

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), '用「檔案不給讀」模擬被別的程序占用：Windows／root 模擬不出來')
    def test_timeline_history_busy_is_left_alone(self):
        """拖接點紀錄暫時讀不到（Windows：別的程序正在換這個檔）：以前當成沒有紀錄、把只剩這一筆的新紀錄蓋回去（之前拖的全部不見）。現在不動它、請使用者再試。"""
        self.plain(*py(self.d, 'apply_cuts.py'), 0)
        rc, out = py(self.d, 'timeline_edit.py', '--roll', '--clip', '1', '--delta', '15'); self.assertEqual(rc, 0, out[-400:])
        hp = os.path.join(self.d, 'speaker_switch', 'timeline_edits.json'); before = open(hp, encoding='utf-8').read(); os.chmod(hp, 0)
        try: rc, out = py(self.d, 'timeline_edit.py', '--roll', '--clip', '2', '--delta', '5')
        finally: os.chmod(hp, 0o644)
        self.assertNotEqual(rc, 0); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.histBusy'), out)
        self.assertEqual(open(hp, encoding='utf-8').read(), before)

    def test_replay_failure_is_warned(self):
        """套用剪輯後重套拖接點紀錄的那一步失敗：以前只印一行普通訊息、步驟顯示完成，沒人知道拖過的接點沒套回去。現在是警告。"""
        self.plain(*py(self.d, 'apply_cuts.py'), 0)
        hp = os.path.join(self.d, 'speaker_switch', 'timeline_edits.json'); jw(hp, [{'op': 'split'}])   # 缺欄位的剪刀紀錄：重套那支會出錯
        rc, out = py(self.d, 'apply_cuts.py'); self.assertEqual(rc, 0, out[-600:]); self.assertIn('⚠ ' + common.msg('cutq.replayFail'), out); self.assertEqual(frames(self.d), 600)
        self.assertEqual(jr(self.d, 'speaker_switch', 'timeline_edits.json'), [{'op': 'split'}])                # 紀錄沒有被動到


class Captions(Tmp):
    def build(self): return py(self.d, 'caption_build.py', '--srt', '--timeline')
    def cues(self): return jr(self.d, 'captions', 'captions_cues.json')

    def test_speaker_without_audio(self):
        """時間軸「＋」新增的空講者、只有攝影機的講者：以前字幕永遠產生失敗（完整流程停在字幕）。"""
        def f(s):
            for sp, w in zip(s['podcast']['speakers'], ('a.wav', 'b.wav')): sp['audio'] = {'file': os.path.join(self.d, 'media', w)}   # 檔不在也沒關係：包絡有快取
            s['podcast']['speakers'] += [{'name': 'C', 'audio': {'file': ''}, 'camera': '', 'camera_offset_s': 0.0}, {'name': 'D', 'camera': 'd.mp4', 'camera_offset_s': 0.0}]
        self.edit(f); rc, out = self.build(); self.plain(rc, out, 0); self.assertEqual({c['who'][0] for c in self.cues()}, {'A', 'B'})

    def test_project_holes(self):
        """機位偏移是空值（還沒量到）：字幕換算時間軸時以前 float(None) 當掉。"""
        def f(s): s['podcast']['speakers'][0]['camera_offset_s'] = None; s['podcast']['wide']['offset_s'] = None
        self.edit(f); self.plain(*py(self.d, 'apply_cuts.py'), 0); rc, out = self.build(); self.plain(rc, out, 0); self.assertTrue(self.cues())

    def test_speaker_with_audio_still_needs_transcript(self):
        def f(s): s['podcast']['speakers'][1]['audio'] = {'file': os.path.join(self.d, 'media', 'b.wav')}
        self.edit(f); os.remove(self.T('transcript_B.json')); rc, out = self.build(); self.plain(rc, out, 2, 'B')   # 有收音卻沒逐字稿＝照舊請使用者先跑逐字稿，不默默少一個人

    def test_reasons_go_to_stderr(self):
        """缺逐字稿、沒有講者：原因要印在錯誤輸出。App 的字幕按鈕只顯示那一邊，以前印在標準輸出＝使用者只看到「Command failed…」。"""
        def err():
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'caption_build.py'), '--project', self.d, '--srt', '--timeline'], capture_output=True, text=True, encoding='utf-8', errors='replace')
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr); return r.stderr
        def f(s):
            for sp, w in zip(s['podcast']['speakers'], ('a.wav', 'b.wav')): sp['audio'] = {'file': os.path.join(self.d, 'media', w)}
        self.edit(f); os.remove(self.T('transcript_B.json')); self.assertIn('找不到：B', err())
        def g(s): s['podcast']['speakers'] = []
        self.edit(g); self.assertIn('字幕 0 條', err())

    def test_transcript_half_written(self):
        raw(self.T('transcript_B.json'), '[{"s": 8.0, "w": [[8.0, 8.3'); rc, out = self.build(); self.plain(rc, out, 2, 'talk/transcript_B.json')

    def test_segment_without_words(self):
        jw(self.T('transcript_A.json'), [{'s': 0, 'e': 1, 't': '甲'}] + words(1, 8, '甲')); rc, out = self.build(); self.plain(rc, out, 0); self.assertTrue(self.cues())

    def test_plan_half_written_not_needed_with_timeline(self):
        self.plain(*py(self.d, 'apply_cuts.py'), 0); raw(self.T('cut_plan.json'), '[{"src_a"')
        rc, out = self.build(); self.plain(rc, out, 0); self.assertTrue(self.cues())           # 照剪輯清單對時間，用不到那個檔
        rc, out = py(self.d, 'caption_build.py', '--srt'); self.plain(rc, out, 2, 'talk/cut_plan.json')   # 真的要用它（不照剪輯清單）＝白話說怎麼救

    def test_final_half_written(self):
        raw(os.path.join(self.d, 'speaker_switch', 'cutlist_final.json'), '{"start_s": 0.0, "clips": [{"id"'); rc, out = self.build(); self.plain(rc, out, 2, 'speaker_switch/cutlist_final.json')

    def test_manual_caption_edits_unreadable_is_warned_and_kept(self):
        """手動斷行／字幕時間的紀錄讀不到：以前只印一行就照做（流程頁看不到、下一次改字幕就整份蓋掉）。現在是警告，並另存一份。檔不在＝正常，不警告。"""
        rc, out = self.build(); self.plain(rc, out, 0); self.assertNotIn('⚠', out)
        for fn in ('breaks.json', 'timing.json'):
            raw(os.path.join(self.d, 'captions', fn), '[{"r": 1.0, "who"'); rc, out = self.build(); self.plain(rc, out, 0, '⚠ ' + common.msg('cutq.badCapEdit').replace('{f}', 'captions/' + fn))
            self.assertTrue(os.path.exists(os.path.join(self.d, 'captions', fn + '.bad'))); os.remove(os.path.join(self.d, 'captions', fn))

    @unittest.skipIf(os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0), '用資料夾唯讀模擬「存不進去」：Windows／root 模擬不出來')
    def test_cannot_write_says_so(self):
        self.plain(*self.build(), 0); cp = os.path.join(self.d, 'captions'); os.chmod(cp, 0o555)
        try: rc, out = self.build()
        finally: os.chmod(cp, 0o755)
        self.assertNotEqual(rc, 0); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.locked').split('（')[0], out)

    def test_levels_empty_or_half_written(self):
        jw(self.T('lv_main.json'), []); rc, out = self.build(); self.plain(rc, out, 0); self.assertTrue(self.cues())
        def f(s): s['podcast']['speakers'][0]['camera_offset_s'] = None
        self.edit(f); rc, out = self.build(); self.plain(rc, out, 0)

    @unittest.skipUnless(HAS_FF, '需要 ffmpeg')
    def test_levels_half_written_recomputed(self):
        d = tempfile.mkdtemp(prefix='cuts_recheck_au_')
        try:
            make_proj(d, audio=True); raw(os.path.join(d, 'talk', 'lv_main.json'), '[-20.0, -3')   # 寫到一半的包絡：照主混音重算
            rc, out = py(d, 'caption_build.py', '--srt', '--timeline'); self.plain(rc, out, 0)
            self.assertGreater(len(jr(d, 'talk', 'lv_main.json')), 900); self.assertTrue(jr(d, 'captions', 'captions_cues.json'))
        finally: shutil.rmtree(d, ignore_errors=True)


@unittest.skipUnless(HAS_FF, '需要 ffmpeg')
class Prepare(Tmp):
    """移除贅字／修剪停頓（atro-alg 之前的開源前處理）：缺檔、寫到一半的檔＝白話，不讓 atro-alg 丟「FileNotFoundError」「Expecting ',' delimiter」。
    聲音檔是真的（量得到音量）：以前前處理會照過，壞的檔原樣交給 atro-alg。"""
    def setUp(self): self.d = tempfile.mkdtemp(prefix='cuts_recheck_pp_'); self.spec = make_proj(self.d, audio=True)

    def audio(self):
        def f(s):
            for sp in s['podcast']['speakers']: sp['audio'] = {'file': s['podcast']['main_audio']['file']}
        self.edit(f)

    def prep(self, mod):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'alg_prepare.py'), mod, '--project', self.d], capture_output=True, text=True, encoding='utf-8', errors='replace')
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def test_cleanup_speaker_without_transcript(self):
        self.audio(); os.remove(self.T('transcript_B.json')); rc, out = self.prep('talk_cleanup')
        self.assertNotEqual(rc, 0, out[-300:]); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.spkNoTx').replace('{who}', 'B'), out)

    def test_cleanup_speaker_transcript_half_written(self):
        self.audio(); raw(self.T('transcript_B.json'), '[{"s": 8.0, "w": [[8.0'); rc, out = self.prep('talk_cleanup')
        self.assertNotEqual(rc, 0); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.badTx').replace('{f}', 'talk/transcript_B.json'), out)

    def test_cleanup_no_transcript_at_all(self):
        self.audio(); [os.remove(self.T(f)) for f in ('transcript_A.json', 'transcript_B.json', 'transcript_mix.json')]; rc, out = self.prep('talk_cleanup')
        self.assertNotEqual(rc, 0, out[-300:]); self.assertNotIn('Traceback', out); self.assertIn(common.msg('cutq.noTx'), out)

    def test_cleanup_opening_half_written_is_set_aside(self):
        """開頭段的逐字稿寫到一半：以前前處理就丟 JSON 錯誤，而且重新分字不會重產它 → 移除贅字從此做不了。現在另存、這次不檢查開頭、步驟照做。"""
        self.audio(); raw(self.T('opening_mix.json'), '[{"s": 0.0, "w": [[0.0'); rc, out = self.prep('talk_cleanup')
        self.assertEqual(rc, 0, out[-300:]); self.assertIn('⚠ ' + common.msg('cutq.badOpening'), out)
        self.assertFalse(os.path.exists(self.T('opening_mix.json'))); self.assertTrue(os.path.exists(self.T('opening_mix.json.bad')))

    def test_cut_reference_levels_unreadable_falls_back(self):
        raw(self.T('lv_cut.json'), '[-20.0, -3'); rc, out = self.prep('cut_refine')                  # 以前：JSONDecodeError
        self.assertEqual(rc, 0, out[-300:]); self.assertIn('⚠ ' + common.msg('cutq.badLvCut'), out); self.assertTrue(json.loads(out.strip().splitlines()[-1])['ok'])

    def test_cut_refine_plan_half_written(self):
        raw(self.T('cleanup_plan.json'), '{"params": {"a": 1'); rc, out = self.prep('cut_refine')
        self.assertNotEqual(rc, 0, out[-300:]); self.assertNotIn('Traceback', out); self.assertIn('talk/cleanup_plan.json', out); self.assertNotIn('delimiter', out)


class Pipeline(PipeBase):
    """run_pipeline（子程序用假的）：實際會跑哪些步驟。"""
    def setUp(self):
        super().setUp()
        jw(os.path.join(self.d, 'project.json'), {'name': 'fu', 'mode': '訪談長片', 'media': {'dir': self.d}, 'talk': {},
            'podcast': {'speakers': [{'name': '甲', 'camera': 'a.mp4', 'audio': {'file': 'a.wav'}}, {'name': '乙', 'camera': 'b.mp4', 'audio': {'file': 'b.wav'}}], 'wide': {'camera': 'w.mp4'}}})
        for f in ('transcript_mix.json', 'transcript_甲.json'): jw(os.path.join(self.d, 'talk', f), [])   # 乙有收音、還沒有逐字稿（換了分軌後還沒重新分字）
        self.state(transcript={'state': 'done'})

    @pubtree.skip_if_missing('core/talk_cleanup.py')
    def test_only_cleanup_reassigns_first(self):
        self.run_pl('--only', 'cleanup'); self.assertEqual(self.names(), ['talk_transcribe_mix', 'talk_cleanup'])   # 以前只跑移除贅字 → 找不到乙的逐字稿、失敗
        self.assertIn('--reassign', self.ran[0][1]); self.assertNotIn('--force', self.ran[0][1])                       # 只重新分字，不重聽

    @pubtree.skip_if_missing('core/talk_cleanup.py')
    def test_queue_trim_words_reassigns_first(self):
        self.run_pl('--queue', 'trim_words'); self.assertEqual(self.names()[:2], ['talk_transcribe_mix', 'talk_cleanup']); self.assertIn('--reassign', self.ran[0][1])

    @pubtree.skip_if_missing('core/talk_cleanup.py')
    def test_half_written_speaker_transcript_reassigns_first(self):
        """講話者逐字稿寫到一半（聽寫最後存檔時被停止）：字幕／移除贅字會說「重跑逐字稿」，但逐字稿步驟是「已完成」、排隊會略過它 → 以前只剩整支重聽。現在當成缺，自動重新分字。"""
        full = json.dumps([{'s': 0.0, 'e': 0.3, 't': '乙', 'w': [[0.0, 0.3, '乙']]}], ensure_ascii=False, indent=1); p = os.path.join(self.d, 'talk', 'transcript_乙.json')
        raw(p, full); self.run_pl('--only', 'cleanup'); self.assertEqual(self.names(), ['talk_cleanup'])                 # 完整的：不多做
        for cut in (full[:full.rindex('"乙"') + 3], full[:full.rindex(']', 0, full.rindex(']', 0, full.rindex(']'))) + 1], ''):   # 停在字後面／停在裡層的「]」後面／0 位元組
            raw(p, cut); self.ran = []; self.run_pl('--only', 'cleanup')
            self.assertEqual(self.names(), ['talk_transcribe_mix', 'talk_cleanup'], repr(cut[-12:])); self.assertIn('--reassign', self.ran[0][1])
        raw(p, json.dumps([{'s': 0.0, 'w': [[0.0, 0.3, '乙']]}], ensure_ascii=False)); self.ran = []; self.run_pl('--queue', 'transcript')   # 改字後存的檔沒有縮排（原子寫，不會寫到一半）：不算壞
        self.assertNotIn('talk_transcribe_mix', self.names())

    def test_export_or_align_alone_not_touched(self):
        self.run_pl('--only', 'project'); self.assertEqual(self.names(), ['export_handoff'])
        self.ran = []; self.run_pl('--only', 'sync'); self.assertIn('av_sync', self.names())
        self.assertEqual([c for n, c in self.ran if n == 'talk_transcribe_mix' and '--retime' not in c], [])   # 對齊自己會叫逐字稿做時間平移（--retime，不載模型）；不多插一個重新分字的步驟
        self.ran = []; self.run_pl('--only', 'proxies'); self.assertEqual(self.names(), ['make_proxies'])   # 背景做代理檔：不插

    def test_pending_retime_is_finished_before_a_fresh_looking_export(self):
        """時間平移後還沒補做（套用剪輯、字幕）就停了：剪輯清單還是舊位置、時間也舊 → 排隊勾「匯出」以前會說「都做完了」直接略過。現在先補做，再重新匯出。"""
        now = time.time(); cl = os.path.join(self.d, 'speaker_switch', 'cutlist_final.json'); srt = os.path.join(self.d, 'captions', 'captions.srt')
        jw(cl, {'clips': []}); jw(srt, ''); jw(os.path.join(self.d, 'talk', 'transcript_乙.json'), [])
        for f in (cl, srt): os.utime(f, (now - 300, now - 300))
        done = dict(transcript={'state': 'done'}, apply_cuts={'state': 'done'}, captions={'state': 'done'}, project={'state': 'done', 'ended': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 100))})
        self.state(**done); self.run_pl('--queue', 'project'); self.assertEqual(self.names(), [])            # 沒有待補的：照舊略過
        self.state(**done); st = jr(self.d, 'run_state.json'); st['captions_retime'] = True; jw(os.path.join(self.d, 'run_state.json'), st); self.ran = []
        self.run_pl('--queue', 'project'); self.assertEqual(self.names(), ['apply_cuts', 'caption_build', 'export_handoff'])
        st = jr(self.d, 'run_state.json'); self.assertNotIn('captions_retime', st); self.assertEqual(st['queue']['state'], 'done')

    def test_queue_export_again_after_caption_edit(self):
        """輸出之後只改了字幕（改字、樣式）：排隊勾「匯出」要重新輸出。以前只跟剪輯清單比 → 略過，成品是舊字幕。"""
        now = time.time(); cl = os.path.join(self.d, 'speaker_switch', 'cutlist_final.json'); srt = os.path.join(self.d, 'captions', 'captions.srt')
        jw(cl, {'clips': []}); jw(srt, ''); os.utime(cl, (now - 300, now - 300)); os.utime(srt, (now - 200, now - 200))
        self.state(transcript={'state': 'done'}, project={'state': 'done', 'ended': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 100))})
        self.run_pl('--queue', 'project'); self.assertEqual(self.names(), [])                     # 輸出比剪輯清單、字幕都新：不用重做
        os.utime(srt, (now - 10, now - 10)); self.ran = []
        self.run_pl('--queue', 'project'); self.assertEqual(self.names(), ['export_handoff'])


class ExportInfo(Tmp):
    def test_stale_after_caption_edit(self):
        now = time.time(); cl = os.path.join(self.d, 'speaker_switch', 'cutlist_final.json'); srt = os.path.join(self.d, 'captions', 'captions.srt'); x = os.path.join(self.d, 'exports', 't_premiere.xml')
        jw(cl, {'clips': []}); raw(srt, ''); raw(x, '<xmeml/>')
        os.utime(cl, (now - 300, now - 300)); os.utime(srt, (now - 200, now - 200)); os.utime(x, (now - 100, now - 100))
        def state():
            rc, out = py(self.d, 'export_info.py'); self.assertEqual(rc, 0, out[-400:])
            return next(i for i in json.loads(out.strip().splitlines()[-1])['items'] if i['key'] == 'project')
        self.assertEqual(state()['state'], 'done')
        os.utime(srt, (now - 10, now - 10)); it = state()
        self.assertEqual(it['state'], 'stale'); self.assertIn('字幕', it['detail'])                # 以前：完成（不提醒）


if __name__ == '__main__':
    unittest.main()
