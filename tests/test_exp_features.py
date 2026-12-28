"""N6 實驗功能：機位切換引擎的選擇優先序與 speaker_switch 接線。
python -I -X utf8 tests/test_exp_features.py
優先序：命令列／專案明寫（explicit）> 環境變數 EDITDESK_SWITCH_ENGINE > App 設定檔 exp_switch_content（明確關＝rules）> content（預設，2026-12-22）"""
import json, os, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree
import common as C


class ExpEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(); self.saved = {k: os.environ.pop(k, None) for k in ('EDITDESK_APPDIR', 'EDITDESK_HOME', 'EDITDESK_SWITCH_ENGINE')}
        os.environ['EDITDESK_APPDIR'] = self.tmp
    def tearDown(self):
        for k in ('EDITDESK_APPDIR', 'EDITDESK_SWITCH_ENGINE'): os.environ.pop(k, None)
        for k, v in self.saved.items():
            if v is not None: os.environ[k] = v
    def put(self, d):
        with open(os.path.join(self.tmp, 'settings.json'), 'w', encoding='utf-8') as f: json.dump(d, f)

    def test_default_content(self):
        self.assertEqual(C.exp_switch_engine(), 'content')
        self.put({}); self.assertEqual(C.exp_switch_engine(), 'content')
        self.put({'exp_switch_content': False}); self.assertEqual(C.exp_switch_engine(), 'rules')

    def test_setting_on(self):
        self.put({'exp_switch_content': True}); self.assertEqual(C.exp_switch_engine(), 'content')

    def test_broken_file(self):
        with open(os.path.join(self.tmp, 'settings.json'), 'w') as f: f.write('{壞掉')
        self.assertEqual(C.exp_switch_engine(), 'content')

    def test_env_overrides_setting(self):
        self.put({'exp_switch_content': True}); os.environ['EDITDESK_SWITCH_ENGINE'] = 'rules'
        self.assertEqual(C.exp_switch_engine(), 'rules')
        self.put({'exp_switch_content': False}); os.environ['EDITDESK_SWITCH_ENGINE'] = 'content'
        self.assertEqual(C.exp_switch_engine(), 'content')
        os.environ['EDITDESK_SWITCH_ENGINE'] = 'bogus'; self.assertEqual(C.exp_switch_engine(), 'rules')

    def test_explicit_wins(self):
        self.put({'exp_switch_content': True}); os.environ['EDITDESK_SWITCH_ENGINE'] = 'content'
        self.assertEqual(C.exp_switch_engine('rules'), 'rules')
        self.put({}); self.assertEqual(C.exp_switch_engine('content'), 'content')

    def test_content_switch_over(self):
        def over(sw, params=None):
            with open(os.path.join(self.tmp, 'project.json'), 'w', encoding='utf-8') as f: json.dump({'podcast': {'switch': sw}}, f)
            with open(os.path.join(self.tmp, 'logic.json'), 'w', encoding='utf-8') as f: json.dump({'params': params or {}}, f)
            return C.content_switch_over(self.tmp, C.load_spec(self.tmp))
        old = os.environ.pop('EDITDESK_HABITS_DIR', None); os.environ['EDITDESK_HABITS_DIR'] = self.tmp
        try:
            self.assertEqual(over({}), C.CONTENT_SWITCH)                                           # 舊專案沒寫
            self.assertEqual(over({'min_shot_s': 4.0, 'bridge_via_wide': True}), C.CONTENT_SWITCH)  # 樣板寫的規則預設
            self.assertNotIn('min_shot_s', over({'min_shot_s': 2.5}))                              # project.json 改過
            got = over({}, {'podcast.switch.bridge_via_wide': True, 'podcast.switch.min_shot_s': 4.0})
            self.assertEqual(sorted(got), ['flex_s', 'ref_s'])                                     # 介面上自己設的
            with open(os.path.join(self.tmp, 'habits_talk.json'), 'w', encoding='utf-8') as f: json.dump({'values': {'podcast.switch.min_shot_s': 4.0}}, f)
            self.assertNotIn('min_shot_s', over({}))                                               # 核准過的剪輯習慣
        finally:
            os.environ.pop('EDITDESK_HABITS_DIR', None)
            if old is not None: os.environ['EDITDESK_HABITS_DIR'] = old

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_console_save_and_defaults(self):
        """專案設定存檔（logic_apply --params-only）不可把使用者的值當成「跟原本一樣」刪掉；頁面的預設值跟著引擎。"""
        import shutil, subprocess
        T = C.load_json(os.path.join(ROOT, 'core', 'logic_template.json'))
        m = next(x for x in T['modules'] if x['id'] == 'edit.speaker_switch'); ix = {p.get('path'): i for i, p in enumerate(m['params'])}
        shutil.copy(os.path.join(ROOT, 'core', 'project_template_talk.json'), os.path.join(self.tmp, 'project.json'))
        env = dict(os.environ, EDITDESK_HABITS_DIR=self.tmp)
        def py(script, *a):
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script), '--project', self.tmp, *a], capture_output=True, text=True, encoding='utf-8', env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
        def save(mn, bridge):
            d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, 'modules'))
            with open(os.path.join(d, 'modules', 'edit.speaker_switch.json'), 'w', encoding='utf-8') as f:
                json.dump({'params': {'p%d' % ix['podcast.switch.min_shot_s']: mn, 'p%d' % ix['podcast.switch.bridge_via_wide']: bridge}}, f)
            py('logic_apply.py', '--from', d, '--params-only')
            got = C.load_logic(self.tmp)['params']
            return got.get('podcast.switch.min_shot_s'), got.get('podcast.switch.bridge_via_wide')
        self.assertEqual(save(4.0, True), (4.0, True))      # content：跟 project.json 樣板一樣也要留下
        self.assertEqual(save(4.0, True), (4.0, True))      # 重存不掉
        self.assertEqual(save(3.0, False), (None, None))    # 改回 content 預設＝拿掉覆蓋
        def page():
            py('build_logic_page.py')
            s = open(os.path.join(self.tmp, 'logic_console.html'), encoding='utf-8').read()
            i = s.index('{', s.index('"id": "edit.speaker_switch"') - 2)
            ps = {p['path']: p for p in json.JSONDecoder().raw_decode(s, i)[0]['params']}
            return [(ps['podcast.switch.' + k]['default'], ps['podcast.switch.' + k]['value']) for k in ('min_shot_s', 'bridge_via_wide')]
        self.assertEqual(page(), [(3.0, 3.0), (False, False)])
        self.put({'exp_switch_content': False})
        self.assertEqual(page(), [(4.0, 4.0), (True, True)])
        self.assertEqual(save(4.0, True), (None, None))     # 舊規則：照舊

    @pubtree.skip_if_missing('core/speaker_switch.py')      # 保密模組，公開樹沒有
    def test_speaker_switch_wired(self):
        src = open(os.path.join(ROOT, 'core', 'speaker_switch.py'), encoding='utf-8').read()
        self.assertIn('common.exp_switch_engine(explicit)', src)
        self.assertIn("explicit = (pod.get('switch') or {}).get('engine')", src)


if __name__ == '__main__': unittest.main()
