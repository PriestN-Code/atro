"""輸出視窗「匯出到剪輯軟體」格式勾選（N4①）：export_info 回 settings.targets（訪談／短片都有）、
寫回走 deliver.project_file 模組、短片版不列 Final Cut 多機位、只勾 Premiere 時 reel_xml 不產 FCPXML 的設定讀得到。
python -I -X utf8 tests/test_export_targets.py   （用 tests/fixtures/空白專案 複本，不需素材）"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
D = None


def run(*a):
    r = subprocess.run([PY, '-I', '-X', 'utf8'] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    return r


def info(layout):
    r = run(os.path.join(ROOT, 'core', 'export_info.py'), '--project', D, '--layout', layout)
    assert r.returncode == 0, r.stderr[-400:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def setUpModule():
    global D
    D = os.path.join(tempfile.mkdtemp(prefix='n4t_'), 'p')
    shutil.copytree(os.path.join(ROOT, 'tests', 'fixtures', '空白專案'), D)


class T(unittest.TestCase):
    def test_reel_has_edl_card_and_targets(self):
        j = info('reel'); self.assertEqual([i['key'] for i in j['items']], ['reel_mp4', 'edl'])
        t = j['settings'].get('targets'); self.assertIsNotNone(t, 'settings.targets 不能是 None（模組 id 要用 deliver.project_file）')
        self.assertEqual(t['module'], 'deliver.project_file')

    def test_talk_has_targets(self):
        self.assertEqual(info('talk')['settings']['targets']['module'], 'deliver.project_file')

    def test_save_roundtrip(self):
        t = info('reel')['settings']['targets']; td = tempfile.mkdtemp(); os.makedirs(os.path.join(td, 'modules'))
        json.dump({'params': {'p%d' % t['idx']: ['premiere']}}, open(os.path.join(td, 'modules', t['module'] + '.json'), 'w'))
        r = run(os.path.join(ROOT, 'core', 'logic_apply.py'), '--project', D, '--from', td, '--params-only'); self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertEqual(info('reel')['settings']['targets']['value'], ['premiere'])
        self.assertEqual(info('talk')['settings']['targets']['value'], ['premiere'])

    def test_page_reel_hides_multicam(self):   # 頁面層：短片版格式清單濾掉 fcp_mc、edl 卡也顯示勾選、全部輸出在短片也看 tgOk
        s = open(os.path.join(ROOT, 'desktop', 'export.html'), encoding='utf-8').read()
        self.assertRegex(s, r"INFO\.layout === 'reel' \? TG_ALL\.filter\(\(\[k\]\) => k !== 'fcp_mc'\)")
        self.assertIn("XMLK(it) && INFO.settings && INFO.settings.targets && !mine", s)
        self.assertNotIn("INFO.layout !== 'reel' && INFO.settings && INFO.settings.targets", s)


if __name__ == '__main__': unittest.main()
