"""asrst：舊專案寫死的 large-v3 自動改 turbo。python -I -X utf8 tests/test_asr_migrate.py（要 numpy、ffmpeg；不載真模型、不出聲）
真的跑 build_logic_page.py（開專案走這支）與 talk_transcribe_mix.py，tools 的 whisper 換成 Windows 或 Mac 的樣子。"""
import json, os, subprocess, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import test_asr_sig as S  # noqa: E402

TOOLS = r'''
import os, sys
sys.path.insert(0, os.environ['CORE']); import common
_lt = common.load_tools
common.load_tools = lambda: dict(_lt(), whisper={'engine': 'mlx'} if os.environ.get('MLX') else {'model': 'large-v3-turbo', 'default_engine': 'whisper'})
'''


class Migrate(S.Base):
    def setUp(self):
        super().setUp()
        self.spec['talk']['transcript']['model'] = 'large-v3'; self.save()
        with open(self.stub, 'w', encoding='utf-8') as f: f.write(TOOLS + S.STUB)

    def fresh(self):                                           # 還沒做過逐字稿
        for n in os.listdir(self.T):
            if n.startswith('transcript_') or n == 'opening_mix.json': os.remove(os.path.join(self.T, n))

    def open_proj(self, **env):                                # 開專案＝背景服務重建專案設定頁
        r = subprocess.run([S.PY, '-I', '-X', 'utf8', self.stub, os.path.join(ROOT, 'core', 'build_logic_page.py'), '--project', self.d],
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, CORE=os.path.join(ROOT, 'core'), STUB_LOG=self.log, **env))
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])

    def tx(self): return S.jr(self.d, 'project.json')['talk']['transcript']

    def test_no_transcript_becomes_turbo_and_page_shows_it(self):
        self.fresh(); self.open_proj()
        self.assertEqual(self.tx()['model'], 'large-v3-turbo'); self.assertTrue(self.tx()['model_migrated'])
        with open(os.path.join(self.d, 'logic_console.html'), encoding='utf-8') as f: html = f.read()
        m = json.JSONDecoder()
        obj = html[:html.index('"path": "talk.transcript.model"')].rfind('{')
        self.assertEqual(m.raw_decode(html, obj)[0]['value'], 'large-v3-turbo')

    def test_run_transcribe_without_opening(self):
        self.fresh(); self.run_tr(CORE=os.path.join(ROOT, 'core'))
        self.assertEqual(self.tx()['model'], 'large-v3-turbo')

    def test_has_transcript_untouched(self):
        self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3'); self.assertNotIn('model_migrated', self.tx())

    def test_only_speaker_transcript_untouched(self):
        self.fresh(); S.jw(os.path.join(self.T, 'transcript_甲.json'), [S.seg(3.0, '原本句子')])
        self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3')

    def test_resume_file_untouched(self):
        for n in ('asr_resume_whisper.json', 'asr_resume.json'):
            self.fresh(); p = os.path.join(self.T, n); S.jw(p, {'key': [], 'segs': []})
            self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3', n); os.remove(p)

    def test_picked_in_settings_untouched(self):
        self.fresh(); S.jw(os.path.join(self.d, 'logic.json'), {'params': {'talk.transcript.model': 'large-v3'}, 'modules': {}})
        self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3')

    def test_changed_back_stays(self):
        self.fresh(); self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3-turbo')
        self.spec = S.jr(self.d, 'project.json'); self.spec['talk']['transcript']['model'] = 'large-v3'; self.save()
        self.open_proj(); self.assertEqual(self.tx()['model'], 'large-v3')

    def test_mac_untouched(self):
        self.fresh(); self.open_proj(MLX='1')
        self.assertEqual(self.tx()['model'], 'large-v3'); self.assertNotIn('model_migrated', self.tx())


if __name__ == '__main__':
    unittest.main()
