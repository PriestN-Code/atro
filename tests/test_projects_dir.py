"""專案根目錄（W8／盤點 3.1）：core/common.py projects_dir()。
python -I -X utf8 tests/test_projects_dir.py
  1. 沒設定＝<工作區>/projects（相容舊版）
  2. 環境變數 EDITDESK_PROJECTS 優先（~ 會展開）
  3. 倉庫不再追蹤 projects/（.gitignore 排除；git ls-files 為空）
  4. tests/fixtures 只有夾具（空白專案、demo_podcast 的 project.json、compose_geo.json 構圖幾何數值表），沒有真實專案內容"""
import os, subprocess, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C


class ProjectsDir(unittest.TestCase):
    def setUp(self): self.env = os.environ.pop('EDITDESK_PROJECTS', None)
    def tearDown(self):
        os.environ.pop('EDITDESK_PROJECTS', None)
        if self.env is not None: os.environ['EDITDESK_PROJECTS'] = self.env

    def test_default(self):
        if C.load_tools().get('projects_dir'): self.skipTest('本機 tools.local.json 設了 projects_dir')
        self.assertEqual(C.projects_dir(), os.path.join(ROOT, 'projects'))
        self.assertEqual(C.projects_dir('/x/ws'), os.path.join('/x/ws', 'projects'))

    def test_env(self):
        os.environ['EDITDESK_PROJECTS'] = '~/KachaProjects'
        self.assertEqual(C.projects_dir(), os.path.join(os.path.expanduser('~'), 'KachaProjects'))

    def test_settings_fixed(self):   # proj89：系統設定「固定位置」存在 App 設定檔，core 讀同一份；環境變數仍優先
        import json, tempfile
        with tempfile.TemporaryDirectory() as td:
            old = os.environ.get('EDITDESK_APPDIR'); os.environ['EDITDESK_APPDIR'] = td
            try:
                json.dump({'proj_loc': 'fixed', 'proj_dir': '/x/fixed'}, open(os.path.join(td, 'settings.json'), 'w'))
                self.assertEqual(C.projects_dir(), os.path.abspath('/x/fixed'))
                os.environ['EDITDESK_PROJECTS'] = '/x/env'; self.assertEqual(C.projects_dir(), os.path.abspath('/x/env')); del os.environ['EDITDESK_PROJECTS']
                json.dump({'proj_loc': 'media', 'proj_dir': '/x/fixed'}, open(os.path.join(td, 'settings.json'), 'w'))
                self.assertNotEqual(C.projects_dir(), os.path.abspath('/x/fixed'))
            finally:
                if old is None: os.environ.pop('EDITDESK_APPDIR', None)
                else: os.environ['EDITDESK_APPDIR'] = old

    def test_scan_skips_kacha_and_xmp(self):   # proj89 #6：Kacha專案/ 與 .xmp 不算素材
        import tempfile; sys.path.insert(0, os.path.join(ROOT, 'core'))
        src = open(os.path.join(ROOT, 'core', 'new_project.py'), encoding='utf-8').read()
        rules = open(os.path.join(ROOT, 'core', 'scan_rules.json'), encoding='utf-8').read(); self.assertIn('kacha專案', rules); self.assertNotIn('.xmp', rules); self.assertIn('scan_media', src)   # flow92：規則搬到 core/scan_rules.json

    def test_reel_layout_rpath(self):   # proj89 #7：新專案寫新結構、舊專案（reel/）照舊讀寫；兩種位置都有時新的優先
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            R = C.rpath
            self.assertEqual(R(td, 'story.json'), os.path.join(td, '專案檔', 'story.json'))
            self.assertEqual(R(td, 'voice', 'a.wav'), os.path.join(td, '錄音', 'a.wav'))
            self.assertEqual(R(td, '_cards'), os.path.join(td, '生成', '字卡'))
            self.assertEqual(R(td, 'peaks', 'x.json'), os.path.join(td, '暫存', 'peaks', 'x.json'))
            os.makedirs(os.path.join(td, 'reel', 'peaks')); open(os.path.join(td, 'reel', 'story.json'), 'w').close()
            self.assertEqual(R(td, 'story.json'), os.path.join(td, 'reel', 'story.json'))      # 舊專案：照舊
            self.assertEqual(R(td, 'peaks'), os.path.join(td, 'reel', 'peaks'))
            self.assertEqual(R(td, 'cache.json'), os.path.join(td, '暫存', 'cache.json'))       # 舊專案裡新建的檔：寫新結構
            os.makedirs(os.path.join(td, '專案檔')); open(os.path.join(td, '專案檔', 'story.json'), 'w').close()
            self.assertEqual(R(td, 'story.json'), os.path.join(td, '專案檔', 'story.json'))     # 新舊都有：新的優先
            self.assertEqual(len(C.rglob_json(td)), 2)

    def test_not_tracked(self):
        r = subprocess.run(['git', '-C', ROOT, 'ls-files', 'projects'], capture_output=True, text=True)
        if r.returncode: self.skipTest('不是 git 工作樹')
        self.assertEqual(r.stdout.strip(), '')
        self.assertEqual(subprocess.run(['git', '-C', ROOT, 'check-ignore', '-q', 'projects/x/project.json']).returncode, 0)

    def test_fixtures_minimal(self):
        r = subprocess.run(['git', '-C', ROOT, '-c', 'core.quotepath=off', 'ls-files', '-z', 'tests/fixtures'], capture_output=True, text=True, encoding='utf-8')
        if r.returncode: self.skipTest('不是 git 工作樹')
        files = sorted(x for x in r.stdout.split('\0') if x)
        if not files: self.skipTest('夾具還沒加入 git')
        files = [x for x in files if not x.endswith('_snapshots.json')]      # 各任務的夾具快照（tests/fixtures/<任務>_snapshots.json）是刻意追蹤的
        self.assertEqual(files, ['tests/fixtures/col1_log.cube', 'tests/fixtures/col1_look.cube',   # col1 調色：合成 9³ 測試 LUT（numpy 產生，無私人內容）
                                 'tests/fixtures/compose_geo.json', 'tests/fixtures/demo_podcast/project.json',
                                 'tests/fixtures/kacha_fixture.txt',        # clip8：小安夾具路徑設定（只有一行路徑）
                                 'tests/fixtures/sync_real_env.npz',         # syncfix：示範素材 的 20 ms 音量包絡（沒有聲音內容；作者 2026-12-22 同意留著）
                                 'tests/fixtures/vofollow_bench.json',       # vf2 跟著我講測試台情境（合成，無私人內容）
                                 'tests/fixtures/vofollow_nick1130.json',    # vf3 跟著我講重講情境（93c4b7c 加的夾具，白名單補上）
                                 'tests/fixtures/vofollow_nick1130b.json',   # vf5 作者第二批錄音辨識時間軸（只有口播稿文字與時間）
                                 'tests/fixtures/vofollow_timelines.json',   # B2 語音跟稿：macOS say 合成朗讀＋辨識時間軸，無私人內容
                                 'tests/fixtures/空白專案/logic.json', 'tests/fixtures/空白專案/project.json'])


if __name__ == '__main__':
    unittest.main()
