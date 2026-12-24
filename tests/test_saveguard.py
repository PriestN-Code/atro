# -*- coding: utf-8 -*-
"""saveguard：短片存檔通用保護——外部寫的故事檔不被本機（自動）存檔蓋回。
reel_data 讀入回 story_sig；reel_edit save 帶 base_sig，檔案簽章不同＝外部改過 → 不寫入、本機編輯另存 story.local_*.json、回 conflict；
沒帶 base_sig（CLI／AI）照舊直接寫。兩邊資料都找得到。
執行：~/venvs/editdesk/bin/python -I tests/test_saveguard.py"""
import json, os, shutil, struct, sys, tempfile, unittest, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common, reel_data, reel_edit  # noqa: E402


def png(path):
    def ch(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    raw = b'\x00' + b'\x00\x00\x00' * 4
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', 4, 1, 8, 2, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw)) + ch(b'IEND', b''))


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='sg_')
        md = os.path.join(self.d, 'media'); os.makedirs(md); png(os.path.join(md, 'a.png'))
        json.dump({'name': 'x', 'media': {'dir': md}, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(self.d, 'project.json'), 'w'))
        r = reel_data.load_media(self.d, common.load_spec(self.d), thumbs=False)[0]
        self.assertTrue(r, '夾具素材沒掃到'); self.m = r[0]['id']

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def st(self, *outs): return [{'id': 's%d' % (i + 1), 'media': self.m, 'in_s': 0, 'out_s': o} for i, o in enumerate(outs)]

    def sf(self): return common.rpath(self.d, 'story.json')

    def ids(self, p=None): return [x['out_s'] for x in common.load_json(p or self.sf())['story']]

    def test_sig_roundtrip_and_no_base(self):
        self.assertEqual(reel_data.story_sig(self.d), '')
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2)}); self.assertTrue(r['ok'], r)
        self.assertEqual(r['story_sig'], reel_data.story_sig(self.d)); self.assertNotEqual(r['story_sig'], '')
        r2 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2, 3), 'base_sig': r['story_sig']}); self.assertTrue(r2['ok'], r2)   # 自己上次寫的簽章＝可寫
        self.assertEqual(self.ids(), [1, 2, 3])

    def test_first_save_with_empty_base(self):
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1), 'base_sig': ''}); self.assertTrue(r['ok'], r)

    def test_external_write_not_overwritten(self):
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2)}); base = r['story_sig']
        reel_edit.run(self.d, {'op': 'save', 'story': self.st(7, 8, 9)})                      # 外部（CLI／AI）寫：不帶 base_sig
        mine = self.st(1, 2, 4)
        r2 = reel_edit.run(self.d, {'op': 'save', 'story': mine, 'base_sig': base, 'music': []})
        self.assertFalse(r2['ok']); self.assertTrue(r2.get('conflict')); self.assertTrue(os.path.exists(r2['backup_file']))
        self.assertEqual(self.ids(), [7, 8, 9], '外部版本必須保留')
        bk = common.load_json(r2['backup_file']); self.assertEqual([x['out_s'] for x in bk['story']], [1, 2, 4], '本機編輯在備份裡')
        self.assertEqual(r2['story_sig'], reel_data.story_sig(self.d))

    def test_external_delete_and_identical_rewrite(self):
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1)}); base = r['story_sig']
        reel_edit.run(self.d, {'op': 'save', 'story': self.st(1)})                              # 內容相同的外部重寫：不算衝突（只比內容）
        r2 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(2), 'base_sig': base}); self.assertTrue(r2['ok'], r2)
        os.remove(self.sf())
        r3 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(3), 'base_sig': r2['story_sig']}); self.assertTrue(r3.get('conflict'), r3)

    def test_conflict_still_saves_other_tracks(self):
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2)}); base = r['story_sig']
        reel_edit.run(self.d, {'op': 'save', 'story': self.st(7)})
        card = {'id': 'k1', 'text': 'hi', 't_s': 0, 'dur': 1}
        r2 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2, 4), 'base_sig': base, 'cards': [card]})
        self.assertTrue(r2.get('conflict')); self.assertEqual(self.ids(), [7], '故事檔不被蓋')
        cf = common.rpath(self.d, 'cards.json'); self.assertTrue(os.path.exists(cf), '卡片（非故事檔）照存')
        self.assertEqual(len(common.load_json(cf)['cards']), 1)

    def test_local_backup_op_and_unique_names(self):
        a = reel_edit.run(self.d, {'op': 'local_backup', 'story': self.st(5)}); b = reel_edit.run(self.d, {'op': 'local_backup', 'story': self.st(6)})
        self.assertTrue(a['ok'] and b['ok']); self.assertNotEqual(a['backup_file'], b['backup_file'])
        self.assertFalse(os.path.exists(self.sf()), 'local_backup 不碰故事檔')

    def test_reel_data_returns_sig(self):
        r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1)})
        j = reel_data.build(self.d, thumbs=False, strips='off')
        self.assertEqual(j.get('story_sig'), r['story_sig'])

    def test_local_backup_prune_keeps_latest_10(self):
        d = os.path.dirname(common.rpath(self.d, 'story.local_x.json')); os.makedirs(d, exist_ok=True)
        for i in range(15):   # 預先放 15 份舊備份（檔名時間遞增）＋一個不相干的檔
            json.dump({'i': i}, open(os.path.join(d, 'story.local_20260101_0000%02d.json' % i), 'w'))
        open(os.path.join(d, 'story.local_notes.json'), 'w').write('{}'); open(os.path.join(d, 'story.json.bak'), 'w').write('{}')
        r = reel_edit.run(self.d, {'op': 'local_backup', 'story': self.st(5)}); self.assertTrue(r['ok'])
        left = sorted(x for x in os.listdir(d) if x.startswith('story.local_2'))
        self.assertEqual(len(left), 10); self.assertIn(os.path.basename(r['backup_file']), left, '新寫的那份不能被清掉')
        self.assertNotIn('story.local_20260101_000000.json', left); self.assertIn('story.local_20260101_000014.json', left)
        self.assertTrue(os.path.exists(os.path.join(d, 'story.local_notes.json')) and os.path.exists(os.path.join(d, 'story.json.bak')), '樣式外的檔不碰')

    def test_race_external_write_between_recheck_and_replace(self):
        # 外部寫發生在「第二次比簽章」之後、replace 之前的視窗＝殘留視窗（不可能擋）；發生在第一次比對之後、第二次比對之前＝擋得住
        base = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2)})['story_sig']
        real = reel_data.load_media
        def slow(*a, **k):   # 第一次比對（簽章相符）與寫檔之間：模擬外部寫（load_media 在兩者之間被呼叫）
            reel_data.load_media = real   # 只觸發一次
            reel_edit.run(self.d, {'op': 'save', 'story': self.st(7, 8, 9)}); return real(*a, **k)
        reel_data.load_media = slow
        try: r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2, 4), 'base_sig': base})
        finally: reel_data.load_media = real
        self.assertTrue(r.get('conflict'), r); self.assertEqual(self.ids(), [7, 8, 9], '外部版本不被蓋')
        self.assertEqual([x['out_s'] for x in common.load_json(r['backup_file'])['story']], [1, 2, 4])
        self.assertEqual([x for x in os.listdir(os.path.dirname(self.sf())) if x.endswith('.tmp')], [], '.tmp 要清掉')

    def test_race_window_known_residual(self):
        # 掛鉤＝recheck 之後、replace 之前：這段視窗不擋（記錄現況：後寫者贏，外部那份被換掉）。測試鎖住「視窗只剩這裡」
        base = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2)})['story_sig']
        old = reel_edit._SG_HOOK_BEFORE_REPLACE
        reel_edit._SG_HOOK_BEFORE_REPLACE = lambda: common.save_json(self.sf(), {'version': 1, 'story': self.st(7)})
        try: r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2, 4), 'base_sig': base})
        finally: reel_edit._SG_HOOK_BEFORE_REPLACE = old
        self.assertTrue(r['ok'], r); self.assertEqual(self.ids(), [1, 2, 4])

    @unittest.skipIf(sys.platform == 'win32', 'Windows 沒有 fcntl.flock：sgclean 設計上 Windows 不鎖、只剩 recheck（環境限制）')
    def test_lock_serializes_two_writers(self):
        sf = self.sf(); os.makedirs(os.path.dirname(sf), exist_ok=True)
        import threading, time as _t
        order = []
        old = reel_edit._SG_HOOK_BEFORE_REPLACE
        def hook(): order.append('a-in'); _t.sleep(0.3); order.append('a-out')
        reel_edit._SG_HOOK_BEFORE_REPLACE = hook
        t = threading.Thread(target=lambda: reel_edit._write_story_guarded(self.d, sf, {'story': [1]}, None)); t.start(); _t.sleep(0.1)
        reel_edit._SG_HOOK_BEFORE_REPLACE = lambda: order.append('b-in')
        try: reel_edit._write_story_guarded(self.d, sf, {'story': [2]}, None)
        finally: reel_edit._SG_HOOK_BEFORE_REPLACE = old
        t.join(); self.assertEqual(order, ['a-in', 'a-out', 'b-in'], '第二個寫入者要等第一個換完檔')

    def test_sig_is_written_bytes_and_survives_late_exception(self):
        # 🟡2/🟢8：回傳簽章＝自己寫出去的位元組；後段（卡片）出例外時簽章仍帶回；之後外部再寫＝下一次存檔判衝突
        base = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1)})['story_sig']
        real = reel_edit._save_cards
        def boom(proj, req, res): common.save_json(self.sf(), {'version': 1, 'story': self.st(9)}); raise RuntimeError('boom')
        reel_edit._save_cards = boom
        try: r = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2), 'base_sig': base, 'cards': []})
        finally: reel_edit._save_cards = real
        self.assertFalse(r['ok']); self.assertTrue(r['story_sig']); self.assertNotEqual(r['story_sig'], reel_data.story_sig(self.d), '簽章是寫出的位元組，不是之後磁碟上的外部版')
        r2 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(1, 2, 3), 'base_sig': r['story_sig']})
        self.assertTrue(r2.get('conflict'), '外部在存檔後段寫入 → 下一次存檔要判衝突')
        r3 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(4)}); r4 = reel_edit.run(self.d, {'op': 'save', 'story': self.st(5), 'base_sig': r3['story_sig']})
        self.assertTrue(r4['ok'] and r4['story_sig'] == reel_data.story_sig(self.d))


if __name__ == '__main__':
    unittest.main(verbosity=1)
