"""-79 A7：人物對應換主混音／換講話者收音之後，背景重算不能默默蓋掉手動改過的字。python -I -X utf8 tests/test_a7_swap_audio.py（要 numpy、ffmpeg；不載真模型、不開 App）
真的跑 cam_override.py → run_pipeline.py --auto-stale → talk_transcribe_mix.py，只有辨識模型是假的（test_asr_sig 的 STUB）、其他步驟空跑。"""
import io, json, os, subprocess, sys, unittest, wave
from contextlib import redirect_stderr, redirect_stdout
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for d in ('core', 'tests'): sys.path.insert(0, os.path.join(ROOT, d))
import test_asr_sig as S  # noqa: E402
import test_queue as Q  # noqa: E402
EDITED, HEARD = '改過句子', '重聽出來的句子'


def noise(p, seed, sec=12):
    import numpy as np
    n = 16000 * sec; g = np.random.default_rng(seed); x = g.normal(0, 3000, n) * np.repeat(g.choice([0.02, 1.0], n // 3200 + 1), 3200)[:n]
    with wave.open(p, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(x.clip(-30000, 30000).astype('<i2').tobytes())


class Base(S.Base):
    signed = True

    def setUp(self):
        super().setUp(); self.spec['mode'] = '訪談長片'; self.save()
        if self.signed: self.run_tr()

    def file(self, name, seed):
        p = os.path.join(self.m, name); noise(p, seed); return p

    def cam(self, *a):
        r = subprocess.run([S.PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'cam_override.py'), '--project', self.d] + list(a), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, EDITDESK_HOME=self.d))
        j = json.loads(r.stdout.strip().splitlines()[-1]); self.assertTrue(j.get('ok'), r.stdout[-500:] + r.stderr[-800:]); self.spec = S.jr(self.d, 'project.json'); return j

    def track(self, role, f, sp=''): return self.cam('--set-track', json.dumps({'role': role, 'speaker': sp, 'file': f, 'reuse': False}, ensure_ascii=False))

    def pipe(self, *a):
        os.environ.update(EDITDESK_HOME=self.d, STUB_LOG=self.log, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models')); rp = Q.load_rp(self.d)
        for s in rp.FLOW['steps']:
            if s.get('run'): s['run'] = [S.PY, self.stub, 'core/talk_transcribe_mix.py', '--project', self.d] if s['id'] == 'transcript' else [S.PY, '-c', 'pass']
        rs = os.path.join(self.d, 'run_state.json'); b = io.StringIO()
        if not os.path.exists(rs): S.jw(rs, {'mode': rp.MODE, 'waiting': None, 'steps': {i: {'state': 'done'} for i in ('sync', 'cam_check', 'transcript', 'switch')}})
        rp.ARGV = ['--project', self.d] + list(a)
        with redirect_stdout(b), redirect_stderr(b): rp.main()
        return S.jr(rs)['steps']['transcript']


class Mix(Base):
    def asked(self, rec):
        self.assertEqual((rec.get('relisten_ask'), rec.get('relisten_hold')), (1, True)); self.assertEqual(self.loads(), 0, '沒有問就重聽'); self.assertEqual(self.texts(), [EDITED, '後面句子'])

    def test_swap_asks_then_relistens_on_yes(self):
        self.track('mix', self.file('LR.wav', 777)); self.asked(self.pipe('--auto-stale'))
        rec = self.pipe('--only', 'transcript'); self.assertNotIn('relisten_ask', rec); self.assertEqual(self.texts(), [HEARD])
        self.assertNotIn('relisten_ask', self.pipe('--group', 'analyze'))

    def test_automix_to_file(self):
        """12/25 研究 A7 的原路：沒有總混音（自動混音）→ 指定 LR 檔"""
        self.spec['podcast']['main_audio'] = {'file': ''}; self.save(); os.remove(os.path.join(self.T, 'asr_sig.json')); self.run_tr()
        self.track('mix', self.file('LR.wav', 777)); self.asked(self.pipe('--auto-stale'))

    def test_swap_back_needs_no_question(self):
        old = self.spec['podcast']['main_audio']['file']; self.track('mix', self.file('LR.wav', 777)); self.asked(self.pipe('--auto-stale'))
        self.track('mix', old); rec = self.pipe('--auto-stale'); self.assertNotIn('relisten_ask', rec); self.assertEqual((self.loads(), self.texts()), (0, [EDITED, '後面句子']))

    def test_no_edits_relistens_as_before(self):
        S.jw(os.path.join(self.T, 'transcript_甲.json'), self.mix()); self.track('mix', self.file('LR.wav', 777)); rec = self.pipe('--auto-stale')
        self.assertNotIn('relisten_ask', rec); self.assertEqual(self.texts(), [HEARD])

    def test_mix_and_speaker_together(self):
        self.track('audio', self.file('b.wav', 550), '甲'); self.track('mix', self.file('LR.wav', 777)); self.asked(self.pipe('--auto-stale'))


class MixUnsigned(Base):
    """-76 以前的專案（還沒有簽章）"""
    signed = False

    def test_asks_and_warns_old_cuts(self):
        self.track('mix', self.file('LR.wav', 777)); rec = self.pipe('--auto-stale')
        self.assertEqual((rec.get('relisten_ask'), rec.get('relisten_hold'), rec.get('cuts_oldsound')), (1, True, 3)); self.assertEqual((self.loads(), self.texts()[0]), (0, EDITED))
        self.assertEqual(self.pipe('--only', 'transcript').get('cuts_oldsound'), 3); self.assertEqual(self.texts(), [HEARD])


class Speaker(Base):
    def kept(self, who='甲'):
        rec = self.pipe('--auto-stale'); self.assertNotIn('relisten_ask', rec); self.assertEqual(self.loads(), 0); self.assertEqual([g['t'] for g in S.jr(self.T, 'transcript_%s.json' % who)][0], EDITED)

    def test_set_audio(self): self.cam('--set-audio', json.dumps({'甲': self.file('b.wav', 550)}, ensure_ascii=False)); self.kept()

    def test_set_track(self): self.track('audio', self.file('b.wav', 550), '甲'); self.kept()

    def test_backup_mic(self):
        """講話者其實是另一位的第二支麥：句子併回本人，改過的字跟著走"""
        self.spec['podcast']['speakers'].append({'name': '乙', 'audio': {'file': self.file('c.wav', 660)}, 'camera': ''}); self.save(); S.jw(os.path.join(self.T, 'transcript_乙.json'), [])
        self.cam('--set-audio', json.dumps({'甲': {'backup_of': '乙'}}, ensure_ascii=False)); self.kept('乙')

    def test_moved_by_sync(self):
        """換收音之後對齊把時間移了：退下來的那份也要跟著移，才接得回來"""
        self.track('audio', self.file('b.wav', 550), '甲'); self.spec['podcast']['main_audio']['offset_s'] = -2.0; self.save(); self.kept(); self.assertAlmostEqual(self.times()[0], 5.0, delta=0.01)

    def test_older_copy_does_not_win(self):
        """_stale 裡別人更早的一份有同一句：以剛退下來的為準"""
        os.makedirs(os.path.join(self.T, '_stale')); S.jw(os.path.join(self.T, '_stale', 'transcript_丁.json'), [S.seg(3.0, '更早的字')]); S.jw(os.path.join(self.T, 'transcript_丁.json'), [])
        self.track('audio', self.file('b.wav', 550), '甲'); self.kept()


if __name__ == '__main__': unittest.main()
