# -*- coding: utf-8 -*-
"""vmulti：正片影像多軌——攝影機軌清單（core/reel_data.cam_tracks）與換機位換算（cam_switch）。
軌道順序＝訪談數字鍵順序（common.cam_order：有代理檔＝特寫在前、全景最後）；只有交棒出來的正片才有；換機位後主混音位置不變、字幕時間跟著換。
前端同公式（desktop/tlshared.js CAMS）在 tests/test_vmulti.js 對拍。XML 多軌在 tests/test_vmulti_xml.py。
執行：~/venvs/editdesk/bin/python -I tests/test_vmulti.py；--cases 印對拍用的 JSON"""
import json, os, sys, tempfile, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common, reel_audio, reel_data

MD = os.path.abspath(os.sep + 'm')


def fixture(handoff=True):
    spec = {'media': {'dir': MD}, 'podcast': {
        'main_audio': {'file': os.path.join(MD, 'mix.wav'), 'offset_s': 0.3},
        'speakers': [{'name': '甲', 'camera': 'A.mp4', 'camera_offset_s': 45.7315, 'camera_drift_ppm': -25.53},
                     {'name': '乙', 'camera': 'B.mp4', 'camera_offset_s': 40.5622, 'camera_drift_ppm': -29.62},
                     {'name': '丙', 'camera': 'A.mp4', 'camera_offset_s': 9.0}],
        'wide': {'camera': 'W.mp4', 'offset_s': 43.2144, 'drift_ppm': -20.68},
        'cameras': [{'file': 'B2.mp4', 'of': 'B.mp4', 'role': 'more', 'offset_s': -1800.0, 'drift_ppm': -29.62}]}}
    if handoff: spec['parent'] = {'v': 1, 'root': '../..', 'handoff': 1}
    durs = {'A.mp4': 5000.0, 'B.mp4': 1830.0, 'W.mp4': 5000.0, 'B2.mp4': 3000.0, 'ad.mp4': 30.0}
    media = [{'id': 'm' + r[:-4], 'rel': r, 'abs': os.path.join(MD, r), 'kind': 'video', 'dur': d} for r, d in durs.items()] + [{'id': 'mpic', 'rel': 'p.jpg', 'abs': os.path.join(MD, 'p.jpg'), 'kind': 'image', 'dur': 0}]
    reel_data.rec_offsets(spec, media)
    return spec, media


def clip_at(media, mid, r0, r1, **kw):
    """錄音機秒 r0～r1 用素材 mid 的片段（素材秒照對時換算）。"""
    m = next(x for x in media if x['id'] == mid); k = 1 + (m.get('rec_ppm') or 0) * 1e-6
    f = lambda r: round(r * k + m['rec_off'], 6)
    return dict({'id': 's1', 'media': mid, 'in_s': f(r0), 'out_s': f(r1), 'speed': 1.0, 'crop': {'cx': 0.3, 'cy': 0.4, 'zoom': 1.5}}, **kw)


def cases():
    """對拍用：[{clip, to, out｜why}]（tests/test_vmulti.js 拿同一批片段跑 CAMS.switch）。"""
    spec, media = fixture(); cams = reel_data.cam_tracks('', spec, media); by = {m['id']: m for m in media}
    L = [(clip_at(media, 'mA', 100, 110.5, captions_auto=[{'t0': 150.0, 't1': 152.5, 'text': '你好'}, {'t0': 153.0, 't1': 155.0, 'text': '改過', 'o': [152.9, 155.2]}], gain_db=-3, color={'preset': 'warm'}), 2),
         (clip_at(media, 'mA', 100, 110.5), 0), (clip_at(media, 'mW', 3000, 3600), 1), (clip_at(media, 'mW', 2000, 2010), 2), (clip_at(media, 'mB2', 2500, 2501), 0),
         (clip_at(media, 'mW', 1780, 1795), 2), (clip_at(media, 'mA', 10, 20), 1), (clip_at(media, 'mA', 10, 20, speed=2.0), 2), (clip_at(media, 'mA', 10, 20, curve={'pts': [[0, 1], [1, 2]]}), 2),
         ({'id': 'x', 'media': 'mad', 'in_s': 0, 'out_s': 5, 'speed': 1.0}, 1), (clip_at(media, 'mA', 10, 20), 7), (clip_at(media, 'mW', -43.2, -41.0), 2)]   # 順序（沒有代理檔）＝0 全景、1 甲、2 乙
    out = []
    for c, to in L:
        n, why = reel_data.cam_switch(c, cams, by, to); out.append({'clip': c, 'to': to, 'out': n, 'why': why})
    return {'cams': cams, 'media': media, 'cases': out}


class CamTracks(unittest.TestCase):
    def test_order_and_gate(self):
        spec, media = fixture()
        with tempfile.TemporaryDirectory() as d:
            cams = reel_data.cam_tracks(d, spec, media)                         # 沒有代理檔＝全景在前（同訪談頁）
            self.assertEqual([c['key'] for c in cams], ['wide', '甲', '乙'])
            self.assertEqual([c['files'] for c in cams], [['mW'], ['mA'], ['mB', 'mB2']])   # 同一台拍兩人只算一台；續錄段歸同一台
            self.assertEqual(cams[1]['name'], '甲＋丙')
            os.makedirs(os.path.join(d, 'proxy')); common.save_json(os.path.join(d, 'proxy', 'proxies.json'), {'cams': [{'key': '甲'}]})
            self.assertEqual([c['key'] for c in reel_data.cam_tracks(d, spec, media)], ['甲', '乙', 'wide'])   # 有代理檔＝特寫在前、全景最後＝訪談數字鍵 1、2、3
            self.assertEqual(common.cam_order(['w'], ['a', 'b'], True), ['a', 'b', 'w'])
        spec2, media2 = fixture(handoff=False)
        self.assertEqual(reel_data.cam_tracks('', spec2, media2), [])           # 不是交棒出來的正片（直式 Reel、手動子專案、一般專案）＝沒有
        self.assertEqual(reel_data.cam_tracks('', {'media': {}}, media), [])
        one = {'media': {'dir': MD}, 'parent': {'handoff': 1}, 'podcast': {'speakers': [{'name': '甲', 'camera': 'A.mp4', 'camera_offset_s': 1.0}]}}
        m1 = [{'id': 'mA', 'rel': 'A.mp4', 'abs': os.path.join(MD, 'A.mp4'), 'kind': 'video', 'dur': 100.0}]; reel_data.rec_offsets(one, m1)
        self.assertEqual(reel_data.cam_tracks('', one, m1), [])                 # 只有一台＝沒有多軌


class CamSwitch(unittest.TestCase):
    def setUp(self):
        self.spec, self.media = fixture(); self.cams = reel_data.cam_tracks('', self.spec, self.media); self.by = {m['id']: m for m in self.media}
        offs, drs = {}, {}
        for m in self.media:
            if m.get('rec_off') is not None:
                offs[reel_audio._pkey(m['abs'])] = round(m['rec_off'] - 0.3, 4)
                if m.get('rec_ppm'): drs[reel_audio._pkey(m['abs'])] = m['rec_ppm']
        self.mm = {'file': 'mix.wav', 'offsets': offs, 'drifts': drs, 'main_offset_s': 0.3, 'mdir': MD}

    def pos(self, c, key): return reel_audio.main_pos(self.mm, self.by[c['media']]['abs'], c[key])

    def test_switch_keeps_main_position(self):
        for mid, to in (('mA', 0), ('mA', 2), ('mW', 1), ('mB', 0), ('mB', 1)):
            c = clip_at(self.media, mid, 600, 612.5, gain_db=-3, fade_in=0.2, trans_in={'type': 'cut'}, kf={'zoom': [{'t': 0, 'v': 1}]})
            n, why = reel_data.cam_switch(c, self.cams, self.by, to); self.assertEqual(why, '', (mid, to))
            self.assertIn(n['media'], self.cams[to]['files']); self.assertEqual(n['source'], self.by[n['media']]['rel'])
            for k in ('in_s', 'out_s'): self.assertAlmostEqual(self.pos(n, k), self.pos(c, k), delta=5e-6)      # 主混音上的位置不變（H2 聲音連續 ≤1 ms 的判斷不受影響）
            self.assertAlmostEqual(self.pos(n, 'in_s'), 600.3, delta=5e-6)
            self.assertAlmostEqual((n['out_s'] - n['in_s']), (c['out_s'] - c['in_s']), delta=2e-4)                # 長度只差時鐘漂移（12.5 秒 × ≤10 ppm）
            self.assertEqual(n['crop'], reel_data.default_crop())                                                  # 構圖回置中
            for k in ('gain_db', 'fade_in', 'trans_in', 'kf', 'speed', 'id'): self.assertEqual(n[k], c[k])
            self.assertEqual(c['crop']['zoom'], 1.5)                                                               # 原片段沒被改

    def test_round_trip(self):
        c = clip_at(self.media, 'mA', 1234.5, 1250.25)
        n, _ = reel_data.cam_switch(c, self.cams, self.by, 2); b, _ = reel_data.cam_switch(n, self.cams, self.by, 1)
        self.assertAlmostEqual(b['in_s'], c['in_s'], delta=3e-6); self.assertAlmostEqual(b['out_s'], c['out_s'], delta=3e-6)

    def test_captions_follow(self):
        c = clip_at(self.media, 'mA', 100, 110, captions_auto=[{'t0': 0, 't1': 0, 'text': 'x'}])
        q = c['captions_auto'][0]; q['t0'] = round(c['in_s'] + 2, 3); q['t1'] = round(c['in_s'] + 4.5, 3); q['o'] = [q['t0'] - 0.1, q['t1'] + 0.2]
        n, _ = reel_data.cam_switch(c, self.cams, self.by, 0); p = n['captions_auto'][0]
        self.assertAlmostEqual(p['t0'] - n['in_s'], 2, delta=2e-3); self.assertAlmostEqual(p['t1'] - n['in_s'], 4.5, delta=2e-3)   # 句子在段內的位置不變
        self.assertAlmostEqual(p['o'][0] - n['in_s'], 1.9, delta=2e-3); self.assertEqual(p['text'], 'x')

    def test_more_file_and_gaps(self):
        n, why = reel_data.cam_switch(clip_at(self.media, 'mW', 2000, 2010), self.cams, self.by, 2)
        self.assertEqual((why, n['media']), ('', 'mB2'))                                                         # 那一刻主檔已停錄＝用續錄段
        self.assertAlmostEqual(n['in_s'], round(2000 * (1 - 29.62e-6) - 1800.0, 6), delta=2e-6)
        self.assertEqual(reel_data.cam_switch(clip_at(self.media, 'mW', 1780, 1795), self.cams, self.by, 2), (None, 'none'))   # 跨過停錄空檔＝沒有一個檔蓋得住
        self.assertEqual(reel_data.cam_switch(clip_at(self.media, 'mW', -43.2, -41.0), self.cams, self.by, 2), (None, 'none'))  # 另一台還沒開錄

    def test_refuse(self):
        c = clip_at(self.media, 'mA', 10, 20)
        self.assertEqual(reel_data.cam_switch(c, self.cams, self.by, 1), (None, 'same'))
        self.assertEqual(reel_data.cam_switch(c, self.cams, self.by, 9), (None, 'bad'))
        self.assertEqual(reel_data.cam_switch(dict(c, curve={'pts': [[0, 1], [1, 2]]}), self.cams, self.by, 0), (None, 'curve'))
        self.assertEqual(reel_data.cam_switch({'id': 'x', 'media': 'mad', 'in_s': 0, 'out_s': 5}, self.cams, self.by, 0), (None, 'nocam'))
        self.assertEqual(reel_data.cam_switch({'id': 'x', 'media': 'mpic', 'in_s': 0, 'out_s': 5}, self.cams, self.by, 0), (None, 'nocam'))
        n, why = reel_data.cam_switch(dict(c, speed=2.0), self.cams, self.by, 0); self.assertEqual((why, n['speed']), ('', 2.0))   # 等速變速可以換


if __name__ == '__main__':
    if '--cases' in sys.argv: sys.stdout.reconfigure(encoding='utf-8'); print(json.dumps(cases(), ensure_ascii=False))
    else: unittest.main()
