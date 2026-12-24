"""core/alg_prepare.py（開源前處理）：三支模組寫出的輸入清單內容、run 模式缺 atro-alg 時的白話、保密檔不再含前處理。"""
import json, os, subprocess, sys, tempfile, unittest

ZONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ZONE, 'core'))
import common, alg_prepare  # noqa: E402


def mk(root, spk=True, lv=True):
    p = os.path.join(root, 'p'); os.makedirs(os.path.join(p, 'talk')); os.makedirs(os.path.join(p, 'pipeline_out'))
    json.dump({'podcast': {'speakers': [{'name': 'A'}, {'name': 'B'}] if spk else []}}, open(os.path.join(p, 'project.json'), 'w'))
    json.dump({'removals': []}, open(os.path.join(p, 'talk', 'cleanup_plan.json'), 'w'))
    json.dump([-50.0] * 10, open(os.path.join(p, 'talk', 'lv_cut.json'), 'w'))
    json.dump({'A': 1}, open(os.path.join(p, 'talk', 'transcript_A.json'), 'w'))
    return p


class Prep(unittest.TestCase):
    def test_cut_refine(self):
        with tempfile.TemporaryDirectory() as t:
            p = mk(t); alg_prepare.PREPARE['cut_refine'](p, [], False)
            d = json.load(open(os.path.join(p, '.alg', 'cut_refine.in.json')))
            self.assertEqual(d['module'], 'cut_refine'); self.assertEqual(d['levels'], {'cut': os.path.join(p, 'talk', 'lv_cut.json')})
            self.assertEqual(sorted(d['paths']), ['cleanup_plan', 'transcript:A'])

    def test_decide(self):
        with tempfile.TemporaryDirectory() as t:
            p = mk(t); open(os.path.join(p, 'pipeline_out', 'speech.csv'), 'w').write('x')
            alg_prepare.PREPARE['decide'](p, [], False)
            d = json.load(open(os.path.join(p, '.alg', 'decide.in.json')))
            self.assertEqual(sorted(d['paths']), ['speech', 'state', 'windows'])

    def test_funnel_l2_no_mediapipe(self):
        """winfix69：沒裝 mediapipe（ModuleNotFoundError）→ 印 L2_SKIP、寫 skip，不整段報錯。"""
        with tempfile.TemporaryDirectory() as t:
            p = mk(t); os.makedirs(os.path.join(p, '.alg'))
            common.save_json(os.path.join(p, '.alg', 'funnel.l2job.json'),
                             {'params': {'lm_faces': 2, 'pose_conf': 0.5}, 'items': [{'abs': 'x.mp4', 'w': 64, 'h': 36, 'pts': [{'t': 0.0}]}]})
            saved = {k: sys.modules.get(k) for k in ('mediapipe', 'mp_face')}; g = alg_prepare.grab_rgb
            sys.modules['mediapipe'] = None; sys.modules.pop('mp_face', None); alg_prepare.grab_rgb = lambda *a: (object(), 'jpg')
            try: out = alg_prepare.funnel_l2_faces(p)
            finally:
                alg_prepare.grab_rgb = g
                for k, v in saved.items():
                    if v is None: sys.modules.pop(k, None)
                    else: sys.modules[k] = v
            self.assertEqual(len(out), 1); self.assertTrue(out[0].startswith('L2_SKIP '))
            self.assertIn('skip', json.load(open(os.path.join(p, '.alg', 'funnel.l2raw.json'), encoding='utf-8')))

    def test_cli_unknown(self):
        r = subprocess.run([sys.executable, '-I', os.path.join(ZONE, 'core', 'alg_prepare.py'), 'nope'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def test_all_entry_modules_covered(self):
        """pubalg：每支有入口的保密模組都有開源前處理（或明確不用，habits_learn），公開版一律經 run 走 atro-alg。"""
        for m in ('speaker_switch', 'cam_assign', 'cut_refine', 'talk_cleanup', 'join_smooth', 'habits_learn', 'funnel', 'select_pipeline', 'decide', 'draft_cutlist'):
            self.assertIn(m, alg_prepare.MODULES); self.assertIn(m, alg_prepare.PREPARE)

    def test_no_algorithm_defaults_in_shell(self):
        """開源薄殼不帶判斷用的預設字詞／權重（talk_cleanup 的預設字詞在 atro-alg；funnel 的權重門檻不在這裡）。"""
        s = open(os.path.join(ZONE, 'core', 'alg_prepare.py'), encoding='utf-8').read()
        for w in ('好了嗎', '大家好', 'RANK_W', 'SMILE_TH', 'TUNE', 'py_main'): self.assertNotIn(w, s)

    def test_run_without_alg(self):
        with tempfile.TemporaryDirectory() as t:
            env = dict(os.environ, EDITDESK_ALG_BIN=os.path.join(t, 'none'))
            r = subprocess.run([sys.executable, '-I', os.path.join(ZONE, 'core', 'alg_prepare.py'), 'run', 'speaker_switch', '--project', t], capture_output=True, text=True, env=env)
            if common.alg_bin(): self.skipTest('開發樹有 rust/target/release/atro-alg')
            self.assertEqual(r.returncode, 1); self.assertIn('atro-alg', r.stderr)

    def test_secret_files_have_no_prepare(self):
        for m in alg_prepare.MODULES:
            if not os.path.exists(os.path.join(ZONE, 'core', m + '.py')): continue          # 公開版沒有保密檔
            s = open(os.path.join(ZONE, 'core', m + '.py'), encoding='utf-8').read()
            self.assertNotIn('def prepare', s); self.assertNotIn('alg_manifest', s)


if __name__ == '__main__':
    unittest.main()
