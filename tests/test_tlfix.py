"""tlfix（2026-12-04）：①訪談四格數字換機位「滾雪球合併」（作者，小美專訪 18:30–19:17：連按 6 次範圍 8→47 秒、接點全被吃）
③訪談頁開著時外部（右欄 AI／CLI）直接改剪輯清單，頁面下一次編輯重算就把它蓋掉 → 以檔案為準（class External）。
python -I -X utf8 tests/test_tlfix.py
在暫存資料夾合成一個小專案（不需要影片檔），用 core/cam_override.py＋core/apply_cuts.py 走跟 App 一樣的路：
  1. 暫停時換目前一段：換完跟前後同機位也不併段——連按 6 次，每次換到的都還是原本那一段（habits 的 a/b 不會逐次擴大）
  2. 播放中從播放頭切到原本下一個接點（導播式）：只多一個切點，原本的接點都還在
  3. 換機位邊界差幾格沒對齊鏡頭邊界：碎片併進換機位那段，接點留在碎片外側（不併回前一段）
  4. 復原（--undo）回到換之前的清單；總格數始終不變
  5. 舊紀錄（沒有 seam 欄位）照舊併段
  6. 外部直接改 cutlist_final.json（移接點、換機位）之後頁面再換別段機位：外部改動還在，記成 ext 換機位、排在新紀錄之前；
     同一段頁面後來又換＝頁面的為準；外部把總長改掉＝換算不了、不帶；流程自己的拖接點（timeline_edit）不會被當成外部改動"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common

FPS = 30
BASE = [('a.mp4', 'A', 'A', 4), ('wide.mp4', 'wide', None, 4), ('a.mp4', 'A', 'A', 4), ('wide.mp4', 'wide', None, 4), ('b.mp4', 'B', 'B', 4)]   # 每段 4 秒：A｜全景｜A｜全景｜B


def make_proj(d):
    os.makedirs(os.path.join(d, 'speaker_switch'))
    spec = {'name': 't', 'output': {'width': 64, 'height': 36, 'fps_num': FPS, 'fps_den': 1}, 'media': {'dir': os.path.join(d, 'media'), 'glob': '*.mp4'},
            'podcast': {'wide': {'camera': 'wide.mp4', 'offset_s': 0.0}, 'switch': {'min_shot_s': 1.0},
                        'speakers': [{'name': 'A', 'camera': 'a.mp4', 'camera_offset_s': 0.0}, {'name': 'B', 'camera': 'b.mp4', 'camera_offset_s': 0.0}]},
            'talk': {'apply': {'overrides': [], 'jump_cut': {'enabled': False}, 'sliver_merge_s': 0.1}}}
    with open(os.path.join(d, 'project.json'), 'w', encoding='utf-8') as f: json.dump(spec, f)
    clips, t = [], 0
    for i, (src, cam, sp, sec) in enumerate(BASE, 1):
        clips.append({'id': i, 'source': src, 'in_s': float(t), 'frames': sec * FPS, 'speaker': sp, 'camera': cam, 'reason': 'speech'}); t += sec
    with open(os.path.join(d, 'speaker_switch', 'cutlist.json'), 'w', encoding='utf-8') as f: json.dump({'start_s': 0.0, 'clips': clips}, f)


def py(d, script, *a):
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', script), '--project', d, *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: raise AssertionError((r.stdout + r.stderr)[-800:])
    return r.stdout


def shots(d):
    """[(起格, 止格, 機位)]"""
    out, t = [], 0
    for c in common.load_json(os.path.join(d, 'speaker_switch', 'cutlist_final.json'))['clips']:
        out.append((t, t + c['frames'], c['camera'])); t += c['frames']
    return out


def override(d, a, b, cam):
    """跟 main.js cam_override 一樣：先記覆寫、再重套剪輯；回最後一筆覆寫的錄音機秒範圍（＝habits/events.jsonl kind=cam 的 a/b）"""
    o = json.loads(py(d, 'cam_override.py', '--a', str(a), '--b', str(b), '--cam', cam).strip().splitlines()[-1])['overrides'][-1]
    py(d, 'apply_cuts.py')
    return o['src_a'], o['src_b']


def at(d, sec):
    return next(s for s in shots(d) if s[0] <= sec * FPS < s[1])


class CamSnowball(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='tlfix_'); make_proj(self.d); py(self.d, 'apply_cuts.py'); self.base = shots(self.d)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_base(self):
        self.assertEqual(self.base, [(0, 120, 'A'), (120, 240, 'wide'), (240, 360, 'A'), (360, 480, 'wide'), (480, 600, 'B')])

    def test_paused_keeps_seams(self):
        """播放頭停在第 2 段（4～8 秒），1／3 鍵輪流按 6 次：每次換到的都是 4～8 秒"""
        ranges = []
        for cam in ['A', 'wide', 'A', 'wide', 'A', 'wide']:
            a, b, _ = at(self.d, 6)                                    # 頁面的 clipAt(播放頭)
            ranges.append(override(self.d, a / FPS, b / FPS, cam))
            s = shots(self.d)
            self.assertEqual([(x, y) for x, y, _ in s], [(x, y) for x, y, _ in self.base], '接點被吃掉了：%s' % s)
            self.assertEqual(at(self.d, 6), (120, 240, cam))
        self.assertEqual(ranges, [(4.0, 8.0)] * 6, '換機位範圍逐次擴大（滾雪球）')
        self.assertEqual(len(common.load_json(os.path.join(self.d, 'project.json'))['talk']['apply']['overrides']), 1)   # 同一段再指定＝取代

    def test_same_cam_neighbours_not_merged(self):
        """第 2 段換成 A：前後都是 A，仍是三段（之前併成 0～12 秒一段）"""
        override(self.d, 4, 8, 'A')
        self.assertEqual(shots(self.d)[:3], [(0, 120, 'A'), (120, 240, 'A'), (240, 360, 'A')])
        self.assertEqual(shots(self.d)[-1][1], 600)

    def test_playing_cuts_from_playhead(self):
        """播放中在 5.5 秒按 B：5.5 秒到原本下一個接點（8 秒）換成 B，其他接點不動"""
        self.assertEqual(override(self.d, 5.5, 8, 'B'), (5.5, 8.0))
        self.assertEqual(shots(self.d), [(0, 120, 'A'), (120, 165, 'wide'), (165, 240, 'B'), (240, 360, 'A'), (360, 480, 'wide'), (480, 600, 'B')])
        override(self.d, 13, 16, 'B')                                  # 再往後播、13 秒按 B：切到 16 秒，後面本來就是 B 的那段不併
        self.assertEqual(shots(self.d)[-3:], [(360, 390, 'wide'), (390, 480, 'B'), (480, 600, 'B')])
        a, b, _ = at(self.d, 17)
        self.assertEqual((a, b), (480, 600))                           # 下一次按數字只會換到 16～20 秒這段

    def test_sliver_joins_override_keeps_outer_seam(self):
        """從 4.1 秒換（離接點 3 格）：3 格碎片併進換機位那段，接點留在 4 秒"""
        override(self.d, 4.1, 8, 'A')
        self.assertEqual(shots(self.d)[:3], [(0, 120, 'A'), (120, 240, 'A'), (240, 360, 'A')])

    def test_undo_after_repeats_restores_replaced(self):
        """同一段連換 4 次再復原 4 次：回到換之前，更早的別段紀錄一筆都不少（之前每次復原多彈掉一筆不相干的）"""
        override(self.d, 13, 16, 'B'); keep = common.load_json(os.path.join(self.d, 'project.json'))['talk']['apply']['overrides']; s0 = shots(self.d)
        for cam in ['A', 'B', 'A', 'B']: override(self.d, 4, 8, cam)
        self.assertEqual(len(common.load_json(os.path.join(self.d, 'project.json'))['talk']['apply']['overrides']), 2)
        for _ in range(4): py(self.d, 'cam_override.py', '--undo'); py(self.d, 'apply_cuts.py')
        self.assertEqual(common.load_json(os.path.join(self.d, 'project.json'))['talk']['apply']['overrides'], keep)
        self.assertEqual(shots(self.d), s0)

    def test_legacy_override_still_merges(self):
        """12/04 之前寫的紀錄（沒有 seam）照舊併段：舊專案重套剪輯不會突然多出接點"""
        pj = os.path.join(self.d, 'project.json'); P = common.load_json(pj); P['talk']['apply']['overrides'] = [{'src_a': 4.0, 'src_b': 8.0, 'cam': 'A'}]
        with open(pj, 'w', encoding='utf-8') as f: json.dump(P, f)
        py(self.d, 'apply_cuts.py')
        self.assertEqual(shots(self.d), [(0, 360, 'A'), (360, 480, 'wide'), (480, 600, 'B')])

    def test_undo_restores(self):
        override(self.d, 4, 8, 'A'); override(self.d, 13, 16, 'B')
        for _ in range(2): py(self.d, 'cam_override.py', '--undo'); py(self.d, 'apply_cuts.py')
        self.assertEqual(shots(self.d), self.base)


def final(d): return os.path.join(d, 'speaker_switch', 'cutlist_final.json')


def edit_final(d, fn):
    """外部工具直接改清單：讀 → 改 clips → 寫回（其他欄位原樣留著）"""
    cl = common.load_json(final(d)); fn(cl['clips'])
    with open(final(d), 'w', encoding='utf-8') as f: json.dump(cl, f, ensure_ascii=False, indent=1)


def ovs(d): return common.load_json(os.path.join(d, 'project.json'))['talk']['apply']['overrides']


class External(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='tlfix_'); make_proj(self.d); py(self.d, 'apply_cuts.py'); self.base = shots(self.d)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_reapply_without_external_adds_nothing(self):
        py(self.d, 'apply_cuts.py'); py(self.d, 'apply_cuts.py')
        self.assertEqual(ovs(self.d), []); self.assertEqual(shots(self.d), self.base)

    def test_external_roll_survives_page_edit(self):
        def roll(c): c[0]['frames'] += 30; c[1]['frames'] -= 30; c[1]['in_s'] += 1.0; c[1]['src_s'] += 1.0     # 第 1／2 段接點往後 30 格
        edit_final(self.d, roll)
        self.assertEqual(shots(self.d)[:2], [(0, 150, 'A'), (150, 240, 'wide')])
        override(self.d, 13, 16, 'B')                                  # 頁面換別段機位 → 重套剪輯
        s = shots(self.d)
        self.assertEqual(s[:3], [(0, 150, 'A'), (150, 240, 'wide'), (240, 360, 'A')], '外部移的接點被重算蓋掉了')
        self.assertEqual(s[-3:], [(360, 390, 'wide'), (390, 480, 'B'), (480, 600, 'B')])
        o = ovs(self.d)
        self.assertEqual([(x['src_a'], x['src_b'], x['cam'], x.get('ext')) for x in o], [(4.0, 5.0, 'A', 1), (13.0, 16.0, 'B', None)])   # 外部的排在新加的之前
        py(self.d, 'apply_cuts.py')                                    # 再重算：不重複帶
        self.assertEqual(len(ovs(self.d)), 2); self.assertEqual(shots(self.d), s)

    def test_external_cam_swap_survives_and_keeps_seams(self):
        def swap(c): c[3]['camera'] = 'B'; c[3]['source'] = 'b.mp4'; c[3]['speaker'] = 'B'      # 第 4 段（12～16 秒全景）換成 B，後一段本來就是 B
        edit_final(self.d, swap); override(self.d, 4, 8, 'B')
        self.assertEqual(shots(self.d), [(0, 120, 'A'), (120, 240, 'B'), (240, 360, 'A'), (360, 480, 'B'), (480, 600, 'B')])

    def test_page_edit_after_external_wins(self):
        def swap(c): c[1]['camera'] = 'B'; c[1]['source'] = 'b.mp4'
        edit_final(self.d, swap); override(self.d, 4, 8, 'A')          # 外部把第 2 段換成 B，頁面接著把同一段換成 A
        self.assertEqual(at(self.d, 6), (120, 240, 'A'))

    def test_external_length_change_is_not_adopted(self):
        edit_final(self.d, lambda c: c.pop())                           # 外部刪掉最後一段（總長變了）
        log = py(self.d, 'cam_override.py', '--a', '4', '--b', '8', '--cam', 'B') and py(self.d, 'apply_cuts.py')
        self.assertIn('換算不了', log)
        self.assertEqual(shots(self.d)[-1][1], 600); self.assertEqual([x.get('ext') for x in ovs(self.d)], [None])

    def test_own_roll_is_not_external(self):
        cid = common.load_json(final(self.d))['clips'][0]['id']
        py(self.d, 'timeline_edit.py', '--roll', '--clip', str(cid), '--delta', '12')
        self.assertEqual(shots(self.d)[:2], [(0, 132, 'A'), (132, 240, 'wide')])
        override(self.d, 13, 16, 'B')
        self.assertEqual(shots(self.d)[:2], [(0, 132, 'A'), (132, 240, 'wide')])                  # 拖的接點照舊由 timeline_edit 重套
        self.assertEqual([x.get('ext') for x in ovs(self.d)], [None])

    def test_external_then_roll_then_page_edit(self):
        def swap(c): c[3]['camera'] = 'B'; c[3]['source'] = 'b.mp4'
        edit_final(self.d, swap)
        cid = common.load_json(final(self.d))['clips'][0]['id']
        py(self.d, 'timeline_edit.py', '--roll', '--clip', str(cid), '--delta', '12')            # 外部改完、頁面先拖接點（直接改檔）再換機位
        override(self.d, 8, 12, 'B')
        self.assertEqual(shots(self.d), [(0, 132, 'A'), (132, 240, 'wide'), (240, 360, 'B'), (360, 480, 'B'), (480, 600, 'B')])


if __name__ == '__main__':
    unittest.main(verbosity=2)
