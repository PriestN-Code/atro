# -*- coding: utf-8 -*-
"""77-g2（2026-12-23，客戶）：總混音＝全景機的機頂麥時，全景機停錄、後半段的檔壞掉、機頂麥沒開 → 那一段用講者分軌補上。
以前：停錄那段成品沒有聲音；後半段壞掉時成品直接少了後半段。
python -I -X utf8 tests/test_main_fill.py            （SYNC_CORE=<別版的 core> 可拿舊版來比：Flow 都該紅；要 numpy、ffmpeg）
Flow 真的跑：影音對齊 → 切機位 → 套用剪輯 → 三種交棒＋交棒檢查 → 整支 MP4，聽成品那一段有沒有聲音、跟前後差多少。"""
import os, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.environ.get('SYNC_CORE') or os.path.join(ROOT, 'core')); sys.path.insert(1, os.path.join(ROOT, 'tests'))
import common as C  # noqa: E402
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402
import test_sync_bigoffset as B  # noqa: E402
FF = B.FF; R3 = B.R3; LA, LB = ['lavA', 'quiet'], ['quiet', 'lavB']


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='mfill_'); cls.L = B.Lab(cls.tmp, 420.0, 4)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def core(self, p, name, *a, ok=True):
        if pubtree.missing('core/' + name): self.skipTest('公開樹沒有 core/%s（匯出時排除）' % name)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(B.CORE, name), '--project', p] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG='py', EDITDESK_REEL_ENC='cpu'))
        if ok: self.assertEqual(r.returncode, 0, name + '\n' + r.stdout[-2500:] + r.stderr[-2500:])
        return r.stdout

    def run_all(self, name, cams, src, breakf=None):
        """回 (專案, 待確認清單, 對時的輸出, MP4 的音量包絡, 交棒檢查)"""
        p, _, _ = self.L.go(name, rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=cams, src=src)
        if breakf: f = os.path.join(self.tmp, name + '_m', breakf); n = os.path.getsize(f); h = open(f, 'r+b'); h.truncate(n // 3); h.close()      # 沒複製完
        d = C.load_json(os.path.join(p, 'project.json')); d.pop('intro', None); d['output'].update(width=64, height=36, fps_num=24, fps_den=1); d['deliver'] = {'project': {'targets': ['premiere', 'fcp', 'fcp_mc'], 'sequence_name': 'x', 'markers': False}}
        d['podcast']['switch'] = {'engine': 'rules'}; C.save_json(os.path.join(p, 'project.json'), d, ensure_ascii=False)
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        self.core(p, 'speaker_switch.py', '--no-cache'); self.core(p, 'apply_cuts.py'); self.core(p, 'export_handoff.py'); self.core(p, 'handoff_check.py', '--json', ok=False)
        mp4 = os.path.join(p, 'full.mp4'); self.core(p, 'export_mp4.py', '--out', mp4)
        chk = os.path.join(p, 'run_logs', 'handoff_check.json')
        return p, C.load_json(os.path.join(p, 'project.json'))['podcast'].get('sync_unsure') or {}, r.stdout, np.array(C.track_levels(mp4, None, None, FF)), C.load_json(chk)

    def at(self, lv, a, b): return lv[int(a / C.FRAME_S):int(b / C.FRAME_S)]
    def talking(self, x): return float((x > -45).mean())
    def loud(self, x): return float(np.percentile(x[x > -55], 90))

    def note(self, chk):
        i = [i for i, k in enumerate(chk.get('notes_k') or []) if k['k'] in ('mainFill', 'mainFillPart')]; self.assertEqual(len(i), 1, chk.get('notes')); self.assertTrue(chk['ok'], chk); return chk['notes_k'][i[0]]['a']

    def test_wide_stopped_60s(self):
        """全景機中途停錄 62 秒、兩位來賓的相機照錄：那段有聲音、音量跟前後一樣；交棒說明與任務區的提醒講得出在哪裡"""
        cams = [('w/W1.mp4', 'wide', R3, 0, 150, 0), ('w/W2.mp4', 'more:w/W1.mp4', R3, 212, 400, 0), ('a/A1.mp4', 'A', LA, 5, 395, 0), ('b/B1.mp4', 'B', LB, 12, 398, 0)]
        p, un, out, lv, chk = self.run_all('stop', cams, {'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)})
        self.assertGreater(self.talking(self.at(lv, 152, 210)), 0.4, '停錄那段沒有聲音'); self.assertLess(abs(self.loud(self.at(lv, 152, 210)) - self.loud(self.at(lv, 60, 148))), 4.0)
        self.assertAlmostEqual(len(lv) * C.FRAME_S, 400, delta=1.0); self.assertFalse(un, un)
        a = self.note(chk); self.assertEqual(a['n'], 1); self.assertAlmostEqual(float(a['s']), 62, delta=1.0); self.assertIn('2:30', a['at'])
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠ ' + C.msg('mainfill.note').split('%')[0])], out[-1500:])
        # 補的聲音跟畫面同一把尺：那一段拿 A 的分軌比，差不到 1 格
        a_lv = C.track_levels(os.path.join(self.tmp, 'stop_m', 'a/A1.mp4'), 0, 0, FF); d = [np.corrcoef(self.at(lv, 155, 205), np.array(a_lv)[int(150 / C.FRAME_S) + k:int(200 / C.FRAME_S) + k])[0, 1] for k in range(-25, 26)]
        self.assertLessEqual(abs(int(np.argmax(d)) - 25), 2, d)

    def test_wide_stopped_filled_in_part(self):
        """77fix5：全景停錄 50 秒、唯一一支收音 30 秒後也停了：剩下 20 秒還是靜音，任務區與交棒說明都講得出在哪裡"""
        cams = [('w/W1.mp4', 'wide', R3, 0, 150, 0), ('w/W2.mp4', 'more:w/W1.mp4', R3, 200, 400, 0), ('a/A1.mp4', 'A', R3, 5, 180, 0), ('a/A2.mp4', 'more:a/A1.mp4', R3, 203, 395, 0), ('c/C1.mp4', 'free:C', R3, 2, 398, 0)]      # C 一直在錄，但不是誰的收音＝不拿來補
        p, _, out, lv, chk = self.run_all('part', cams, {'A': ('a/A1.mp4', 0), 'B': ('a/A1.mp4', 1)}); ln = next(l for l in out.splitlines() if l.startswith('⚠ ' + C.msg('mainfill.note').split('%')[0])); self.assertIn('3:00', ln)
        self.assertGreater(self.talking(self.at(lv, 152, 178)), 0.4); self.assertLess(self.talking(self.at(lv, 182, 198)), 0.05)
        a = next(k for k in chk['notes_k'] if k['k'] == 'mainFillPart')['a']; self.assertAlmostEqual(float(a['ls']), 20, delta=1.0); self.assertIn('3:00', a['lat']); self.assertAlmostEqual(float(a['s']), 30, delta=1.5)

    def test_old_transcript_follows(self):
        """77fix5 真的跑一次流程的影音對齊：-76 的專案（時間 0＝分軌開頭、總混音開頭 5 秒被裁掉、停錄那段沒有補）重跑 → 逐字稿跟著平移、標補聽、講出位置"""
        cams = [('w/W1.mp4', 'wide', R3, 0, 150, 0), ('w/W2.mp4', 'more:w/W1.mp4', R3, 212, 400, 0), ('a/A1.mp4', 'A', LA, 5, 395, 0), ('b/B1.mp4', 'B', LB, 12, 398, 0)]
        p, _, _ = self.L.go('old76', rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=cams, src={'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)}); r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        pj = os.path.join(p, 'project.json'); d = C.load_json(pj); pc = d['podcast']; h = -pc['speakers'][0]['audio']['offset_s']; self.assertAlmostEqual(h, 5, delta=0.1); pc['main_audio']['offset_s'] = h; pc['start_s'] = -h
        for x in pc['speakers']: x['audio']['offset_s'] = round(x['audio'].get('offset_s', 0) + h, 3)
        C.save_json(pj, d, ensure_ascii=False); T = os.path.join(p, 'talk'); [os.remove(os.path.join(T, n)) for n in os.listdir(T) if n.startswith(('main_', 'time_map', 'asr_sig'))]
        S = lambda s, t: {'s': s, 'e': s + 1.0, 't': t, 'w': [[s, s + 1.0, t]]}; C.save_json(os.path.join(T, 'transcript_mix.json'), [S(20.0, '原本'), S(230.0, '復錄')], ensure_ascii=False)
        for n, x in (('A', [S(20.0, '改過')]), ('B', [S(230.0, '復錄')])): C.save_json(os.path.join(T, 'transcript_%s.json' % n), x, ensure_ascii=False)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(B.CORE, 'run_pipeline.py'), '--project', p, '--only', 'sync'], capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG='py')); log = open(os.path.join(p, 'run_logs', 'sync.log'), encoding='utf-8').read()
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); self.assertAlmostEqual(C.load_json(os.path.join(T, 'transcript_A.json'))[0]['s'], 20 + h, delta=0.1, msg=log[-2500:]); self.assertEqual(C.load_json(os.path.join(T, 'transcript_A.json'))[0]['t'], '改過')
        self.assertAlmostEqual(C.load_json(os.path.join(T, 'transcript_mix.json'))[1]['s'], 230 + h, delta=0.1); self.assertEqual(C.load_json(os.path.join(T, 'transcript_extend.json')), {'front': True}); s = C.load_json(os.path.join(p, 'run_state.json'))['steps']['sync']
        self.assertEqual(len(s['notice']), 2, s); self.assertIn('2:30', s['notice'][1]); self.assertIn('retimed=1', log)

    def test_wide_second_half_broken(self):
        """全景機第二支檔壞掉：成品要有後半段——有聲音、有畫面（來賓的相機）；兩台來賓機互相對得上，不標紅"""
        cams = [('w/W1.mp4', 'wide', R3, 0, 200, 0), ('w/W2.mp4', 'more:w/W1.mp4', R3, 215, 400, 0), ('a/A1.mp4', 'A', R3, 5, 198, 0), ('a/A2.mp4', 'more:a/A1.mp4', R3, 216, 395, 0), ('b/B1.mp4', 'B', R3, 12, 199, 0), ('b/B2.mp4', 'more:b/B1.mp4', R3, 218, 398, 0)]
        p, un, _, lv, chk = self.run_all('broken', cams, {'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)}, breakf='w/W2.mp4')
        self.assertGreater(len(lv) * C.FRAME_S, 370, '後半段不見了'); self.assertGreater(self.talking(self.at(lv, 225, 370)), 0.4)
        cl = C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['clips']; self.assertLess(sum(c['frames'] for c in cl if not c.get('source')), 24 * 20, '後半段是黑畫面')
        self.assertEqual({k: v['level'] for k, v in un.items() if 'W2' not in k and v['level'] != 'mid'}, {}, un); self.assertEqual(un['續錄 W2.mp4']['why'], 'unreadable'); self.note(chk)

    def test_wide_second_half_muted(self):
        """全景機第二支檔有畫面、機頂麥沒開：後半段用分軌的聲音；那支全景的位置沒有依據 → 標紅、自動切機位不用它"""
        cams = [('w/W1.mp4', 'wide', R3, 0, 200, 0), ('w/W2.mp4', 'more:w/W1.mp4', ['quiet', 'quiet'], 215, 400, 0), ('a/A1.mp4', 'A', LA, 5, 198, 0), ('a/A2.mp4', 'more:a/A1.mp4', LA, 216, 395, 0), ('b/B1.mp4', 'B', LB, 12, 199, 0), ('b/B2.mp4', 'more:b/B1.mp4', LB, 218, 398, 0)]
        p, un, _, lv, chk = self.run_all('mute', cams, {'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)})
        self.assertGreater(self.talking(self.at(lv, 225, 370)), 0.4); self.assertEqual((un['續錄 W2.mp4']['level'], un['續錄 W2.mp4']['why']), ('low', 'silent'))
        cl = C.load_json(os.path.join(p, 'speaker_switch', 'cutlist_final.json'))['clips']; src = {c.get('source') for c in cl}; self.assertNotIn('w/W2.mp4', src); self.assertTrue({'a/A2.mp4', 'b/B2.mp4'} & src, src); self.assertLess(float(self.note(chk).get('ls') or 0), 4)      # 77fix5：最後兩三秒大家的麥都停了、只剩沒收音的全景機在錄＝補不到，也講


class Holes(unittest.TestCase):
    """缺段的判斷（不跑 ffmpeg）"""
    T = [-30.0] * 40 + [-60.0] * 10                                      # 1 秒：大半在講話

    def h(self, m, *t, **k): return C.fill_holes(m, t, **k)

    def test_stop_silent_and_end(self):
        t = self.T * 60; self.assertEqual(self.h(self.T * 20 + [-120.0] * 1000 + self.T * 20, t), [(1000, 2000, 'stop')])
        self.assertEqual(self.h(self.T * 20 + [-75.0] * 1000 + self.T * 20, t), [(1000, 2000, 'silent')]); self.assertEqual(self.h(self.T * 30, t), [(1500, 3000, 'end')])
        self.assertEqual(self.h(self.T * 20 + [-120.0] * 50 + self.T * 39, t), [(1000, 1050, 'stop')], '停 1 秒重開也補')

    def test_left_alone(self):
        t = self.T * 60; self.assertEqual(self.h(self.T * 60, t), []); self.assertEqual(self.h(self.T * 58, t), [], '別台晚 2 秒停：照舊到總混音為止')
        self.assertEqual(self.h(self.T * 58, t, dead=True), [(2900, 3000, 'end')], '確定缺後半段：照補'); self.assertEqual(self.h([-120.0] * 3000, t), [], '整支沒聲音＝選錯檔，不是缺段')
        self.assertEqual(self.h(self.T * 20 + [-75.0] * 1000 + self.T * 20, [-80.0] * 3000), [], '分軌也沒聲音'); self.assertEqual(self.h(self.T * 20 + [-120.0] * 1000 + self.T * 20, self.T * 20 + [-120.0] * 1000 + self.T * 20), [], '大家都停了')

    def test_not_fully_filled(self):
        """77fix5：總混音缺 50 秒、分軌只錄到 30 秒 → 剩下 20 秒的位置與秒數寫進同一則提示；補滿的不多說"""
        m = self.T * 20 + [-120.0] * 2500 + self.T * 20; t = self.T * 50 + [-120.0] * 1000 + self.T * 20; h = self.h(m, t); self.assertEqual(h, [(1000, 2500, 'stop')])
        self.assertEqual(C.fill_left(m, [t], h), [(2500, 3500)]); self.assertEqual(C.fill_left(m, [self.T * 90], [(1000, 3500, 'stop')]), [])
        t = self.T * 30 + [-120.0] * 1000 + self.T * 40; self.assertEqual(C.fill_left(m, [t], self.h(m, t)), [(1500, 2500)], '中間那一段分軌也停了')
        a = C.fills_note([[20.0, 50.0, 'stop']], [[50.0, 70.0, '']]); self.assertTrue(a.startswith(C.fills_note([[20.0, 50.0, 'stop']]))); self.assertIn('20.0', a); self.assertIn('0:50–1:10', a); self.assertNotIn('0:50–1:10', C.fills_note([[20.0, 50.0, 'stop']]))

    def test_only_camera_mix(self):
        """獨立錄音機的總混音不動；位置沒把握的麥不拿來補"""
        s = {'media': {'dir': '/m'}, 'podcast': {'main_audio': {'file': '/m/mix.wav'}, 'wide': {'camera': 'W.mp4'}, 'speakers': [{'name': 'A', 'camera': 'A.mp4', 'audio': {'file': '/m/A.mp4'}}]}}
        self.assertEqual(C._fill_cam(s)[0], None); s['podcast']['main_audio']['file'] = '/m/W.mp4'; self.assertEqual(C._fill_cam(s)[0], 'W.mp4')
        self.assertEqual(C._fill_skip({'sync_unsure': {'src:A、B': {'level': 'none'}, 'src:C': {'level': 'mid'}}}), {'A', 'B'}); self.assertIsNone(C._fill_skip({'sync_unsure': {'main_audio': {'level': 'low'}}}))

    def test_where_on_the_timeline(self):
        cl = {'clips': [], 'audio_pieces': [{'src_s': 0.0, 'frames': 240}, {'src_s': 20.0, 'frames': 240}]}      # 10～20 秒剪掉了
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b in C.fills_on([[5.0, 25.0, 'stop']], cl, 2.0, 24)], [(7.0, 17.0)]); self.assertEqual(C.fills_on([[12.0, 18.0, 'stop']], cl, 0.0, 24), [])


if __name__ == '__main__': unittest.main(verbosity=1)
