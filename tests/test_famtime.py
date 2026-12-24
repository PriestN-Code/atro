# -*- coding: utf-8 -*-
"""famnav：子專案切換停在同一時間點用的錄音機偏移（core/reel_data.rec_offsets）。
素材秒＝錄音機秒＋rec_off（同訪談剪輯清單 in_s−src_s）；不扣主混音自己的偏移、主混音檔不在也要有；續錄段與漂移照 podcast.cameras[]。時間換算本身在 tests/test_famtime.js。
執行：~/venvs/editdesk/bin/python -I tests/test_famtime.py"""
import os, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import reel_data


class RecOffsets(unittest.TestCase):
    def test_offsets(self):
        md = os.path.abspath(os.sep + 'm')
        spec = {'media': {'dir': md}, 'podcast': {
            'main_audio': {'file': os.path.join(md, 'no_such.wav'), 'offset_s': 4.16},
            'speakers': [{'name': '甲', 'camera': 'A.mp4', 'camera_offset_s': 1.0}, {'name': '丙', 'camera': 'A.mp4', 'camera_offset_s': 9.0}, {'name': '乙', 'camera': 'B.mp4', 'camera_offset_s': 0.75, 'camera_drift_ppm': 37}],
            'wide': {'camera': 'W.mp4', 'offset_s': -2.5},
            'cameras': [{'file': 'A2.mp4', 'of': 'A.mp4', 'role': 'more', 'offset_s': -1800.0}, {'file': 'A3.mp4', 'of': 'A.mp4', 'role': 'more', 'offset_s': None}]}}
        media = [{'rel': r, 'abs': os.path.join(md, r), 'kind': 'video'} for r in ('A.mp4', 'B.mp4', 'W.mp4', 'A2.mp4', 'A3.mp4', 'ad.mp4')] + [{'rel': 'A.mp4', 'abs': os.path.join(md, 'A.mp4'), 'kind': 'image'}]
        reel_data.rec_offsets(spec, media)
        self.assertEqual([m.get('rec_off') for m in media], [1.0, 0.75, -2.5, -1800.0, None, None, None])   # 同一台取第一位講者；沒量到偏移的續錄段、外來片段、照片沒有
        self.assertEqual([m.get('rec_ppm') for m in media][:3], [None, 37.0, None])

    def test_not_podcast(self):
        media = [{'rel': 'A.mp4', 'abs': os.path.abspath('A.mp4'), 'kind': 'video'}]
        reel_data.rec_offsets({'media': {}}, media)
        self.assertNotIn('rec_off', media[0])


if __name__ == '__main__': unittest.main()
