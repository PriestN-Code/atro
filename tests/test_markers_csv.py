"""驗證 core/export_info.py --markers-csv（2026-11-06）：用 projects/20261102_小安預錄 的副本，檢查 BOM、欄位、時間碼、行數、狀態。
python -I -X utf8 tests/test_markers_csv.py"""
import csv, json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
SRC = os.path.join(C.projects_dir(), '20261102_小安預錄')      # 真實專案：在專案根目錄（W8：不再進 git，沒有就略過）
HEAD = ['序號', '時間碼', '秒', '類型', '說明', '機位／講話者', '狀態', '備註', '片段編號']


@unittest.skipUnless(os.path.isdir(SRC), '沒有範例專案')
class MarkersCsv(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mk_'); cls.proj = os.path.join(cls.tmp, 'P')
        shutil.copytree(SRC, cls.proj)
        st = os.path.join(cls.proj, 'speaker_switch', 'marker_state.json')
        cls.cl = json.load(open(os.path.join(cls.proj, 'speaker_switch', 'cutlist_final.json'), encoding='utf-8'))
        cls.ms = sorted(cls.cl['markers'], key=lambda m: m['t_s'])
        json.dump({C.marker_key(cls.ms[0]): {'done': True}}, open(st, 'w', encoding='utf-8'))   # 第 1 個標成已處理
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'export_info.py'), '--project', cls.proj, '--markers-csv'], capture_output=True, text=True, encoding='utf-8')
        cls.res = json.loads(r.stdout.strip().splitlines()[-1]); cls.file = cls.res.get('file')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_path_and_bom(self):
        self.assertTrue(self.res.get('ok')); self.assertTrue(self.file.endswith('P_markers.csv'))
        self.assertEqual(open(self.file, 'rb').read(3), b'\xef\xbb\xbf')

    def test_rows_and_timecode(self):
        rows = list(csv.reader(open(self.file, encoding='utf-8-sig', newline='')))
        self.assertEqual(rows[0], HEAD); self.assertEqual(len(rows), len(self.ms) + 1)
        fq = C.FPS_FRAC(24000, 1001)
        for i, (r, m) in enumerate(zip(rows[1:], self.ms), 1):
            fr = C.sec_to_frames(m['t_s'], fq)
            self.assertEqual(r[0], str(i)); self.assertEqual(r[1], C.fmt_tc(fr, fq)); self.assertEqual(r[3], C.MARKER_KIND_NAME.get(m['kind'], m['kind']))
            self.assertRegex(r[1], r'^\d\d:\d\d:\d\d:\d\d$'); self.assertEqual(r[7], ''); self.assertEqual(len(r), 9)
        self.assertEqual(rows[1][1], '00:00:06:18')          # 6.757 秒 @23.976（時基 24）＝6 秒 18 幀

    def test_status(self):
        rows = list(csv.reader(open(self.file, encoding='utf-8-sig', newline='')))[1:]
        self.assertEqual(rows[0][6], '已處理'); self.assertTrue(all(r[6] == '未處理' for r in rows[1:]))


if __name__ == '__main__': unittest.main()
