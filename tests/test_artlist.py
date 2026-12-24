# -*- coding: utf-8 -*-
"""F7 Artlist 試點：音樂授權資訊（lic）在後端的存取。clean_lic 清洗、music_add 帶 lic、存檔／重讀不掉、全空＝不存、reel_data 讀回帶 lic。
執行：python -I tests/test_artlist.py"""
import json, os, struct, sys, tempfile, unittest, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_edit  # noqa: E402
import reel_data  # noqa: E402


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='art_')
        json.dump({'media': {'dir': self.d}, 'output': {}}, open(os.path.join(self.d, 'project.json'), 'w'))
        self.wav = os.path.join(self.d, 'a.wav')
        w = wave.open(self.wav, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(struct.pack('<h', 0) * 16000); w.close()

    def test_clean_lic(self):
        L = reel_edit.clean_lic({'src': 'artlist', 'title': 'A\nB', 'artist': ' X ', 'code': 'Z' * 500, 'url': 'u'})
        self.assertEqual(L['title'], 'A B'); self.assertEqual(L['artist'], 'X'); self.assertEqual(len(L['code']), 200)
        self.assertIsNone(reel_edit.clean_lic({'src': 'artlist'}))           # 只有來源沒有內容＝不存
        self.assertIsNone(reel_edit.clean_lic('x')); self.assertIsNone(reel_edit.clean_lic(None))

    def test_music_add_with_lic_roundtrip(self):
        lic = {'src': 'artlist', 'title': 'Song', 'artist': 'Me', 'code': 'AL-1', 'url': 'https://artlist.io/song/1'}
        j = reel_edit.op_music_add(self.d, {'file': self.wav, 'lic': lic}); self.assertTrue(j['ok'], j)
        self.assertEqual(j['music']['lic'], lic)
        m, _ = reel_data.read_music_doc(self.d); self.assertEqual(m[0]['lic'], lic)           # 檔裡有
        full = reel_edit.full_music(self.d, reel_edit.clean_music(m, self.d)[0]); self.assertEqual(full[0]['lic'], lic)   # 前端存檔來回不掉
        # 前端改一個欄位後再存（clean_music 重建）→ 仍在；清空全部欄位 → lic 消失
        m[0]['lic'] = dict(lic, code='AL-2'); c = reel_edit.clean_music(m, self.d)[0]; self.assertEqual(c[0]['lic']['code'], 'AL-2')
        m[0]['lic'] = {'src': 'artlist', 'title': '', 'artist': '', 'code': '', 'url': ''}; c = reel_edit.clean_music(m, self.d)[0]; self.assertNotIn('lic', c[0])

    def test_music_add_without_lic_unchanged(self):
        j = reel_edit.op_music_add(self.d, {'file': self.wav}); self.assertTrue(j['ok'], j); self.assertNotIn('lic', j['music'])


if __name__ == '__main__':
    unittest.main()
