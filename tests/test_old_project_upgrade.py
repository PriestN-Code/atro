"""77-upchk（2026-12-24）：-76 做的專案用 -77 打開再重跑，不能默默沿用該重做的、也不能丟掉手動改的。清單與判定見 knowledge/檢查_舊專案升級_2026-12-24.md。
python -I -X utf8 tests/test_old_project_upgrade.py            （約 10 秒；要 numpy、ffmpeg；SYNC_CORE=<別版的 core> 可拿舊版來比 Ignored）

Settings：-76 的逐字稿沒有 talk/asr_sig.json。改了逐字稿的設定（標 stale_from=transcript）→ 要重聽，不能把新設定記成舊逐字稿的簽章；沒改設定照舊沿用。
Ignored ：-76 選「忽略這一軌」＝偏移維持原值。那個原值（先前量到的、手動填的）-77 不能換成後備排位。
OldCuts ：更早的時間軸剪口沒有 exact、只有說明文字（時間軸片段／入出點範圍），apply_cuts 當時間軸剪；逐字稿平移時不能跟著移。"""
import os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import test_asr_sig as A  # noqa: E402
import test_retime_followups as R  # noqa: E402
import test_sync_bigoffset as B  # noqa: E402
import pubtree  # noqa: E402
C = B.C


class Settings(R.Base):
    def cmds(self, stale, sig, *args):
        T = os.path.join(self.d, 'talk'); self.ran = []; self.mark = os.path.join(T, 'transcript_extend.json'); os.path.exists(self.mark) and os.remove(self.mark); R.jw(os.path.join(T, 'transcript_mix.json'), [{'s': 1.0, 'e': 2.0, 't': '舊', 'w': [[1.0, 2.0, '舊']]}])
        if sig: R.jw(os.path.join(T, 'asr_sig.json'), {'v': 1})
        R.jw(os.path.join(self.d, 'logic.json'), {'params': {'language': 'en'}, 'stale_from': stale})
        self.state(**{k: {'state': 'done'} for k in ('setup', 'sync', 'cam_check', 'transcript', 'captions')}); self.run_pl(*args)
        return [c for n, c in self.ran if n == 'talk_transcribe_mix' and '--retime' not in c]

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_changed_settings_rehear(self):
        """舊專案（沒有簽章）改了語言：背景重算與 AI 分析都要重聽"""
        for a in (['--auto-stale'], ['--group', 'analyze']):
            c = self.cmds('transcript', False, *a); self.assertEqual(len(c), 1, (a, c)); self.assertTrue(C.load_json(self.mark)['full']); self.assertNotIn('--force', c[0], '有改過字的要先問，不能強制')

    def test_signed_project_unchanged(self):
        """有簽章的（-77 做的）由逐字稿步驟自己比對要不要重聽"""
        c = self.cmds('transcript', True, '--auto-stale'); self.assertEqual(len(c), 1, c); self.assertFalse(os.path.exists(self.mark))

    def test_untouched_old_project_kept(self):
        """沒改逐字稿設定的舊專案：照舊沿用，不重聽"""
        self.assertEqual(self.cmds('sync', False, '--auto-stale'), [])


class Ignored(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='upchk_'); cls.L = B.Lab(cls.tmp, 160.0, 4)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def go(self, name, off, main='mix', spans=None, was=None, **src):
        p, _, _ = self.L.go(name, rec=(30, 155), main=main, spans=spans, cams=[('w.mp4', 'wide', B.R3, 20, 155, None), ('a.mp4', 'A', B.R3, 35, 150, None), ('b.mp4', 'B', B.R3, 25, 153, None)])
        f = os.path.join(self.tmp, name + '_m', 'a.mp4'); g = f + '.x.mp4'; subprocess.run([B.FF, '-v', 'error', '-y', '-i', f, '-an', '-c', 'copy', g], check=True); os.replace(g, f)      # A 機沒有聲音軌：量不到
        d = C.load_json(os.path.join(p, 'project.json')); d['podcast']['speakers'][0].update(camera_offset_s=off, **src)
        if was: d['podcast']['main_audio']['offset_s'], d['podcast']['wide']['offset_s'], d['podcast']['speakers'][1]['camera_offset_s'] = was      # -76 對齊過的數字
        d['podcast']['sync_fix'] = {'A': {'mode': 'ignore', 'at': '2026-12-20 10:00:00'}}
        C.save_json(os.path.join(p, 'project.json'), d, ensure_ascii=False); self.p = p; return self.again()

    def again(self):
        r, _, _ = B.sync(self.p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); return C.load_json(os.path.join(self.p, 'project.json'))['podcast']

    def test_offset_kept(self):
        pc = self.go('keep', -5.0); self.assertAlmostEqual(pc['speakers'][0]['camera_offset_s'], -5.0, places=2)
        self.assertIn('a.mp4', C.unsure_cams(pc))                                       # 照樣不讓自動切機位用
        self.assertAlmostEqual(self.again()['speakers'][0]['camera_offset_s'], -5.0, places=2)   # 再跑一次也不變

    def test_offset_follows_origin(self):
        """總混音早 10 秒開錄 → 時間軸原點移 10 秒：保留的偏移要跟著移，畫面位置才不變"""
        pc = self.go('move', -5.0, spans={'micA': (30, 155), 'micB': (30, 155), 'main': (20, 155)}, was=(10.0, 10.0, 5.0))
        self.assertEqual([round(x, 1) for x in (pc['main_audio']['offset_s'], pc['wide']['offset_s'], pc['speakers'][1]['camera_offset_s'], pc['speakers'][0]['camera_offset_s'])], [0.0, 0.0, -5.0, -15.0])

    def test_guess_not_kept(self):
        """從來沒排過位置（0）、或本來就是後備排的：照舊用後備排位，不當成使用者的數字"""
        self.assertEqual(self.go('zero', 0.0)['speakers'][0].get('sync_src'), 'guess'); self.assertEqual(self.go('guess', -5.0, sync_src='guess')['speakers'][0].get('sync_src'), 'guess')


class Unused(unittest.TestCase):
    """手動填的偏移沒用上：講一聲（任務區看得到）；跟量到的一樣、或真的用上了就不講"""
    def test_says_so(self):
        tmp = tempfile.mkdtemp(prefix='upchk_u_'); self.addCleanup(shutil.rmtree, tmp, True); L = B.Lab(tmp, 160.0, 4); head = '⚠ ' + C.msg('syncq.fixUnused').split('%')[0]
        p, _, _ = L.go('u', rec=(30, 155), cams=[('w.mp4', 'wide', B.R3, 20, 155, None), ('a.mp4', 'A', B.R3, 35, 150, None), ('b.mp4', 'B', ['quiet', 'quiet'], 25, 153, None)])
        f = os.path.join(p, 'project.json'); d = C.load_json(f); d['podcast']['sync_fix'] = {'A': {'mode': 'offset', 'offset_s': -4.5}, 'wide': {'mode': 'offset', 'offset_s': 10.01}, 'B': {'mode': 'offset', 'offset_s': 5.0}, 'main_audio': {'mode': 'offset', 'offset_s': 3.0}}; C.save_json(f, d, ensure_ascii=False)
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stderr[-1500:]); got = [l for l in r.stdout.splitlines() if l.startswith(head)]
        self.assertEqual(len(got), 2, r.stdout[-2500:]); self.assertIn(C.msg('syncq.main'), got[0]); self.assertIn('A', got[1]); self.assertIn('-4.50', got[1]); self.assertRegex(got[1], r'-(4\.9|5\.0)')


class Notice(R.Base):
    def test_goes_to_task_area(self):
        l = '⚠ ' + C.msg('syncq.fixUnused') % ('A', -5.0, -4.5); self.sync_out = l + '\n'; self.state(setup={'state': 'done'}); self.run_pl('--only', 'sync')
        self.assertEqual(R.jr(self.d, 'run_state.json')['steps']['sync'].get('notice'), [l])


class Rehear(A.Base):
    def test_mark_makes_it_listen(self):
        """沒有簽章＋「整支重聽」記號（Settings 留的）→ 真的重聽"""
        self.spec['language'] = 'en'; self.save(); A.jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True})
        for f in os.listdir(self.T):                                    # 沒有改過字
            if f == 'transcript_edits.json': os.remove(os.path.join(self.T, f))
        A.jw(os.path.join(self.T, 'transcript_甲.json'), A.jr(self.T, 'transcript_mix.json')); n = self.loads(); self.run_tr(); self.assertEqual(self.loads(), n + 1)


class OldCuts(A.Base):
    def test_text_only_timeline_cut(self):
        self.run_tr(); q = os.path.join(self.T, 'manual_cuts.json')
        A.jw(q, [{'src_a': 8.6, 'src_b': 8.8, 'action': 'remove', 'source': 'manual', 'text': '時間軸片段（全景）'}, {'src_a': 9.1, 'src_b': 9.2, 'action': 'remove', 'source': 'manual', 'text': '入出點範圍'}, {'src_a': 8.0, 'src_b': 8.4, 'action': 'remove', 'source': 'manual', 'text': '後面句子'}])
        self.spec['podcast']['main_audio']['offset_s'] = -2.0; self.save(); self.run_tr('--retime')
        self.assertEqual([round(c['src_a'], 2) for c in A.jr(self.T, 'manual_cuts.json')], [8.6, 9.1, 10.0])


if __name__ == '__main__': unittest.main()
