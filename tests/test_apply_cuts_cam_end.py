"""驗證 core/apply_cuts.py 第 8 步「機位檔尾」（W8／盤點 3.7，bugs 2026-11-03 S2_media_in_range）。
python -I -X utf8 tests/test_apply_cuts_cam_end.py
在暫存資料夾合成一個小專案（ffmpeg 產 3 支短檔：全景 10 秒、A 機 6 秒、B 機 3 秒），用手動換機位把片尾換到檔比較短的機位：
  1. 超出的格數改用別台還有畫面的機位（全景優先），時間軸總格數不變
  2. 沒有別台可補 → 黑畫面（camera_ended）
  3. 輸出每段 in_s＋frames/fps 都 ≤ 機位檔長（＝harness S2_media_in_range 的判準）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common

FF = common.load_tools().get('ffmpeg', 'ffmpeg')
FPS = 30


def make_proj(d, lens, overrides, wide_len=None):
    media = os.path.join(d, 'media'); os.makedirs(media); os.makedirs(os.path.join(d, 'speaker_switch'))
    for name, L in dict(lens, **({'wide.mp4': wide_len} if wide_len else {})).items():
        subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=64x36:r=30:d=%s' % L, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(media, name)], check=True)
    spec = {'name': 't', 'output': {'width': 64, 'height': 36, 'fps_num': FPS, 'fps_den': 1}, 'media': {'dir': media, 'glob': '*.mp4'},
            'podcast': {'speakers': [{'name': 'A', 'camera': 'a.mp4', 'camera_offset_s': 0.0}, {'name': 'B', 'camera': 'b.mp4', 'camera_offset_s': 0.0}],
                        'switch': {'min_shot_s': 1.0}},
            'talk': {'apply': {'overrides': overrides, 'jump_cut': {'enabled': False}, 'sliver_merge_s': 0.1}}}
    if wide_len: spec['podcast']['wide'] = {'camera': 'wide.mp4', 'offset_s': 0.0}
    json.dump(spec, open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'))
    cl = {'start_s': 0.0, 'clips': [{'id': 1, 'source': 'a.mp4', 'in_s': 0.0, 'frames': 4 * FPS, 'speaker': 'A', 'camera': 'A', 'reason': 'speech'},
                                    {'id': 2, 'source': 'wide.mp4' if wide_len else 'a.mp4', 'in_s': 4.0, 'frames': 6 * FPS - (0 if wide_len else 3 * FPS), 'speaker': None, 'camera': 'wide' if wide_len else 'A', 'reason': 'silence'}]}
    json.dump(cl, open(os.path.join(d, 'speaker_switch', 'cutlist.json'), 'w', encoding='utf-8'))
    return sum(c['frames'] for c in cl['clips'])


def run(d):
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'apply_cuts.py'), '--project', d], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: raise AssertionError(r.stderr[-800:])
    return common.load_json(os.path.join(d, 'speaker_switch', 'cutlist_final.json')), r.stdout


def in_range(d, clips):
    bad = []
    for c in clips:
        if not c.get('source'): continue
        p = os.path.join(d, 'media', c['source'])
        L = float(subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout)
        if c['in_s'] + c['frames'] / FPS > L: bad.append((c['id'], c['source'], c['in_s'] + c['frames'] / FPS, L))
    return bad


class CamEnd(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='w8_camend_')
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_alt_wide(self):
        tot = make_proj(self.d, {'a.mp4': 6, 'b.mp4': 3}, [[4.0, 10.0, 'A']], wide_len=10)   # 片尾 4～10 秒換到 A 機（檔長 6 秒）
        out, log = run(self.d)
        cl = out['clips']
        self.assertEqual(sum(c['frames'] for c in cl), tot)
        self.assertEqual(in_range(self.d, cl), [])
        self.assertIn('機位檔尾', log)
        tail = cl[-1]
        self.assertEqual((tail['source'], tail['reason']), ('wide.mp4', 'camera_ended'))
        self.assertAlmostEqual(tail['in_s'], 6.0, delta=1.5 / FPS)                       # 全景從 A 機斷掉的那一刻接上（聲畫同步）

    def test_blank_when_no_alt(self):
        tot = make_proj(self.d, {'a.mp4': 5, 'b.mp4': 3}, [[3.0, 7.0, 'B']])           # 沒有全景；B 機 3 秒、A 機 5 秒都不夠蓋 3～7 秒
        out, _ = run(self.d)
        cl = out['clips']
        self.assertEqual(sum(c['frames'] for c in cl), tot)
        self.assertEqual(in_range(self.d, cl), [])
        self.assertEqual((cl[-1]['camera'], cl[-1]['reason']), ('blank', 'camera_ended'))

    def test_untouched_when_in_range(self):
        tot = make_proj(self.d, {'a.mp4': 12, 'b.mp4': 12}, [], wide_len=12)
        out, log = run(self.d)
        self.assertEqual([c['source'] for c in out['clips']], ['a.mp4', 'wide.mp4'])
        self.assertNotIn('機位檔尾', log)
        self.assertEqual(sum(c['frames'] for c in out['clips']), tot)


if __name__ == '__main__':
    unittest.main()
