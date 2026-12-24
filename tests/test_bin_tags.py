# -*- coding: utf-8 -*-
"""素材庫自動分類（W7，core/bin_tags.py）：GPS 解析（ISO6709／Sony NRT／JPEG EXIF）、地點分群、人臉數分類、場景關鍵字、
整個專案跑一次（快取、改名、改名後重算不掉名）。執行：python -I tests/test_bin_tags.py（整專案那項要 ffmpeg，沒有就略過）。"""
import json, os, shutil, struct, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import bin_tags as B  # noqa: E402
import reel_data  # noqa: E402


def jpeg_with_gps(path, lat, lon):
    """最小 JPEG：SOI＋APP1(Exif，IFD0 只有 GPS 指標，GPS IFD 四個欄位)＋一張 8×8 灰圖（ffmpeg 產）。"""
    def rat(v):
        d = int(abs(v)); m = int((abs(v) - d) * 60); s = ((abs(v) - d) * 60 - m) * 60
        return struct.pack('<6I', d, 1, m, 1, int(round(s * 10000)), 10000)
    ifd0 = 8; gps = ifd0 + 2 + 12 + 4; data = gps + 2 + 4 * 12 + 4
    t = b'II*\x00' + struct.pack('<I', ifd0)
    t += struct.pack('<H', 1) + struct.pack('<HHII', 0x8825, 4, 1, gps) + struct.pack('<I', 0)
    t += struct.pack('<H', 4)
    t += struct.pack('<HHI', 1, 2, 2) + (b'S\x00\x00\x00' if lat < 0 else b'N\x00\x00\x00')
    t += struct.pack('<HHII', 2, 5, 3, data)
    t += struct.pack('<HHI', 3, 2, 2) + (b'W\x00\x00\x00' if lon < 0 else b'E\x00\x00\x00')
    t += struct.pack('<HHII', 4, 5, 3, data + 24) + struct.pack('<I', 0)
    t += rat(lat) + rat(lon)
    app1 = b'Exif\x00\x00' + t
    body = b''
    ff = reel_data.tools()[0]
    tmp = path + '.src.jpg'
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=8x8', '-frames:v', '1', tmp], check=True)
    body = open(tmp, 'rb').read()[2:]; os.remove(tmp)
    open(path, 'wb').write(b'\xff\xd8' + b'\xff\xe1' + struct.pack('>H', len(app1) + 2) + app1 + body)


def have_ff():
    try: ff, fp = reel_data.tools(); return bool(shutil.which(ff) or os.path.exists(ff)) and bool(shutil.which(fp) or os.path.exists(fp))
    except Exception: return False


class Parse(unittest.TestCase):
    def test_iso6709(self):
        self.assertEqual(B.parse_iso6709('+25.0330+121.5654+012.345/'), (25.033, 121.5654))
        self.assertEqual(B.parse_iso6709('-33.8688+151.2093/'), (-33.8688, 151.2093))
        self.assertIsNone(B.parse_iso6709('+00.0000+000.0000/'))
        self.assertIsNone(B.parse_iso6709(''))

    def test_nrt(self):
        x = ('<Group name="ExifGPS"><Item name="LatitudeRef" value="N"/><Item name="Latitude" value="25:1:58.8"/>'
             '<Item name="LongitudeRef" value="E"/><Item name="Longitude" value="121:33:55.44"/></Group>')
        lat, lon = B.parse_nrt(x)
        self.assertAlmostEqual(lat, 25.033, places=3); self.assertAlmostEqual(lon, 121.5654, places=3)
        lat, lon = B.parse_nrt(x.replace('"N"', '"S"').replace('"E"', '"W"'))
        self.assertLess(lat, 0); self.assertLess(lon, 0)
        self.assertIsNone(B.parse_nrt('<Item name="Latitude" value="25:1:58"/>'))

    def test_sony_embedded_and_sidecar(self):
        d = tempfile.mkdtemp()
        try:
            f = os.path.join(d, 'C0001.MP4')
            open(f, 'wb').write(b'\x00' * 5000 + b'<Group name="ExifGPS"><Item name="Latitude" value="24:8:0"/><Item name="Longitude" value="121:16:30"/></Group>' + b'\x00' * 100)
            lat, lon = B.sony_gps(f); self.assertAlmostEqual(lat, 24.1333, places=3); self.assertAlmostEqual(lon, 121.275, places=3)
            g = os.path.join(d, 'C0002.MP4'); open(g, 'wb').write(b'\x00' * 100)
            self.assertIsNone(B.sony_gps(g))
            open(os.path.join(d, 'C0002M01.XML'), 'w').write('<Item name="Latitude" value="23.5"/><Item name="Longitude" value="120.5"/>')
            self.assertEqual(B.sony_gps(g), (23.5, 120.5))
        finally: shutil.rmtree(d, ignore_errors=True)

    @unittest.skipUnless(have_ff(), '沒有 ffmpeg')
    def test_exif(self):
        d = tempfile.mkdtemp()
        try:
            f = os.path.join(d, 'a.jpg'); jpeg_with_gps(f, 25.0478, -121.5170)
            lat, lon = B.exif_gps(f); self.assertAlmostEqual(lat, 25.0478, places=3); self.assertAlmostEqual(lon, -121.5170, places=3)
            g = os.path.join(d, 'b.jpg'); jpeg_with_gps(g, -10.5, 20.25)
            self.assertAlmostEqual(B.exif_gps(g)[0], -10.5, places=3)
        finally: shutil.rmtree(d, ignore_errors=True)


class Logic(unittest.TestCase):
    def test_cluster(self):
        a = (25.0330, 121.5654); b = (25.0340, 121.5660); c = (25.0360, 121.5670); far = (24.1477, 120.6736)
        self.assertLess(B.dist_m(a, b), 300); self.assertGreater(B.dist_m(a, far), 100000)
        gs = B.cluster_places([('x', a), ('y', far), ('z', b), ('w', c)])
        self.assertEqual(gs, [[0, 2, 3], [1]])           # single-link：c 離 b ≈ 245 m 也接上

    def test_faces(self):
        e = lambda fs, n=10: {'n': n, 'faces': [{'t': t, 'box': [0, 0, 1, 1]} for t in fs]}
        self.assertEqual(B.face_bucket(e([])), 'none')
        self.assertEqual(B.face_bucket(e([0], 40)), 'none')               # 40 張只有 1 張有臉＝誤判
        self.assertEqual(B.face_bucket(e([0, 1, 2, 3])), 'one')
        self.assertEqual(B.face_bucket(e([0, 0, 1, 1, 2])), 'two')
        self.assertEqual(B.face_bucket(e([0, 0, 0, 1, 1, 1, 2])), 'many')

    def test_scene(self):
        self.assertEqual(B.scene_of(''), ['none'])
        self.assertEqual(B.scene_of('一位女性在播客或錄音室中微笑對著麥克風說話'), ['indoor'])
        self.assertIn('street', B.scene_of('城市街道上的行人，陽光很好'))
        self.assertIn('outdoor', B.scene_of('城市街道上的行人，陽光很好'))
        self.assertIn('water', B.scene_of('夕陽下的海邊沙灘'))
        self.assertEqual(B.scene_of('一隻貓'), ['other'])


    def test_local_dt_and_date_groups(self):
        d = B.local_dt('2026-08-21T16:21:00+0800'); self.assertIsNotNone(d)
        self.assertIsNotNone(B.local_dt('2026-08-21T08:21:00.000000Z')); self.assertIsNone(B.local_dt('nope'))
        same = [{'id': 'm1', 'created': '2026-08-21T09:00:00'}, {'id': 'm2', 'created': '2026-08-21T15:10:00'}, {'id': 'm3', 'created': '2026-08-21T15:40:00'}, {'id': 'm4', 'created': ''}]
        out, gs = B.date_groups(same, {})
        self.assertEqual((out['m1'], out['m2'], out['m3'], out['m4']), ('t_am', 't_pm', 't_pm', 'nodate'))
        pm = next(g for g in gs if g['id'] == 't_pm'); self.assertEqual((pm['label'], pm['n'], pm['range']), ('下午', 2, '15:10–15:40'))
        out, gs = B.date_groups([{'id': 'a', 'created': '2026-08-21T10:00:00'}, {'id': 'b', 'created': '2026-08-22T10:00:00'}], {'d20260822': '第二天'})
        self.assertEqual([g['label'] for g in gs], ['8/21（五）', '第二天'])

    def test_mixed_naive_aware(self):
        # iPhone 帶時區、FX3 不帶：不可丟 can't compare offset-naive and offset-aware
        self.assertIsNotNone(B.local_dt('2026-08-21T16:21:00').tzinfo)
        self.assertIsNotNone(B.local_dt('2026-08-21T08:21:00Z').tzinfo)
        mix = [{'id': 'a', 'created': '2026-08-21T08:21:00.000000Z'}, {'id': 'b', 'created': '2026-08-21T16:21:00'},
               {'id': 'c', 'created': '2026-08-22T10:00:00+0800'}, {'id': 'd', 'created': ''}]
        out, gs = B.date_groups(mix, {})
        self.assertEqual(out['d'], 'nodate'); self.assertTrue(all(g['id'] for g in gs))
        out, gs = B.date_groups(mix[:2], {})                          # 同一天：走時段＋range 排序
        self.assertTrue(all(v.startswith('t_') for v in out.values()))

    def test_validate_custom(self):
        media = [{'id': 'm1', 'rel': 'a/IMG_1.MOV'}, {'id': 'm2', 'rel': 'IMG_2.MOV'}, {'id': 'm3', 'rel': 'x/DUP.MP4'}, {'id': 'm4', 'rel': 'y/DUP.MP4'}]
        c, rep = B.validate_custom({'dims': [{'id': 'loc', 'label': '地點', 'groups': [
            {'label': '台北 101', 'media': ['m1', 'img_2.mov', 'nope']}, {'label': '象山', 'media': ['m1', 'DUP.MP4', 'y/DUP.MP4']}, {'label': '空的', 'media': []}]}]}, media)
        g = c['dims'][0]['groups']
        self.assertEqual([(x['label'], x['media']) for x in g], [('台北 101', ['m1', 'm2']), ('象山', ['m4'])])   # 空類刪掉；重名檔名只認路徑
        self.assertEqual(rep['dropped'], ['nope', 'DUP.MP4']); self.assertEqual(rep['dup'], ['m1']); self.assertEqual(rep['unassigned'], {'地點': 1})
        self.assertEqual(c['active'], 'loc'); self.assertEqual(c['seen'], ['m1', 'm2', 'm3', 'm4'])
        c2, _ = B.validate_custom({'label': '人物', 'groups': [{'label': '小安', 'media': ['m3']}]}, media, c)   # 單一維度、沒給 id → 自動 id
        self.assertEqual([d['id'] for d in c2['dims']], ['loc', 'd1']); self.assertEqual(c2['active'], 'd1')
        c3, _ = B.validate_custom({'dims': [{'id': 'loc', 'label': '地點', 'groups': [{'label': '全部', 'media': ['m1', 'm2', 'm3', 'm4']}]}], 'active': 'd1'}, media, c2)   # 同 id 取代、其他保留
        self.assertEqual([d['id'] for d in c3['dims']], ['d1', 'loc']); self.assertEqual(c3['active'], 'd1')
        c4, _ = B.validate_custom({'remove': ['loc']}, media, c3); self.assertEqual([d['id'] for d in c4['dims']], ['d1'])
        c5, _ = B.validate_custom({'dims': [{'label': '時段', 'groups': [{'label': '早', 'media': ['m1']}]}], 'replace': True}, media, c4)
        self.assertEqual([d['label'] for d in c5['dims']], ['時段'])
        bad = [
            'x', {'dims': 'x'}, {'dims': [{'groups': [{'label': 'a', 'media': ['m1']}]}]}, {'dims': [{'label': '一二三四五六七八九十一二三', 'groups': [{'label': 'a', 'media': ['m1']}]}]},
            {'dims': [{'label': 'a', 'groups': []}]}, {'dims': [{'label': 'a', 'groups': [{'label': 'b', 'media': ['zzz']}]}]}, {'dims': [{'id': 'Bad-ID', 'label': 'a', 'groups': [{'label': 'b', 'media': ['m1']}]}]},
            {'dims': [{'label': 'a', 'groups': [{'label': str(i), 'media': ['m1']} for i in range(31)]}]},
            {'dims': [{'id': 'k%d' % i, 'label': 'a', 'groups': [{'label': 'b', 'media': ['m1']}]} for i in range(7)]}]
        for b in bad:
            with self.assertRaises(ValueError, msg=str(b)[:60]): B.validate_custom(b, media)
        v = B.custom_view(c, ['m1', 'm2', 'm4', 'm5'])
        self.assertEqual(v['new'], ['m5']); self.assertEqual([(g['id'], g['n']) for g in v['dims'][0]['groups']], [('_new', 1), ('c1', 2), ('c2', 1)])


@unittest.skipUnless(have_ff(), '沒有 ffmpeg')
class Project(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='bintags_'); self.src = os.path.join(self.d, 'src'); os.makedirs(self.src)
        ff = reel_data.tools()[0]
        def mp4(name, loc):
            cmd = [ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x64:d=0.5']
            if loc: cmd += ['-metadata', 'location=' + loc]
            subprocess.run(cmd + [os.path.join(self.src, name)], check=True)
        mp4('a.mp4', '+25.0330+121.5654/'); mp4('b.mov', '+25.0335+121.5658/'); mp4('c.mp4', '+24.1477+120.6736/'); mp4('d.mp4', '')
        jpeg_with_gps(os.path.join(self.src, 'e.jpg'), 24.1480, 120.6740)
        self.p = os.path.join(self.d, 'proj'); os.makedirs(os.path.join(self.p, 'reel'))
        json.dump({'media': {'dir': self.src}, 'mode': 'reel'}, open(os.path.join(self.p, 'project.json'), 'w'))
        ids = {n: reel_data.media_id(n) for n in ('a.mp4', 'b.mov', 'c.mp4', 'd.mp4', 'e.jpg')}
        self.ids = ids
        key = lambda n: reel_data._key(os.path.join(self.src, n)) + ':yunet-sf'
        fl = lambda ts: [{'t': t, 'box': [0, 0, .1, .1]} for t in ts]
        json.dump({'_ver': 1, ids['a.mp4']: {'key': key('a.mp4'), 'n': 4, 'faces': fl([0, 1, 2])},
                   ids['b.mov']: {'key': key('b.mov'), 'n': 4, 'faces': fl([0, 0, 1, 1])},
                   ids['c.mp4']: {'key': key('c.mp4'), 'n': 4, 'faces': []},
                   'people': [{'id': 'p1', 'n': 3, 'media': {ids['a.mp4']: [0], ids['b.mov']: [0]}, 'thumb': 'reel/faces/p1.jpg'}]},
                  open(os.path.join(self.p, 'reel', 'faces.json'), 'w'))
        json.dump([{'id': 1, 'source': 'a.mp4', 't_s': 0, 'dur_s': 1}, {'id': 2, 'source': 'c.mp4', 't_s': 0, 'dur_s': 1}], open(os.path.join(self.p, 'windows.json'), 'w'))
        os.makedirs(os.path.join(self.p, 'pipeline_out'))
        with open(os.path.join(self.p, 'pipeline_out', 'table.csv'), 'w', encoding='utf-8') as fh:
            fh.write('id,source,reason\n1,a.mp4,在錄音室裡說話\n2,c.mp4,城市街道和建築\n')

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_build_cache_rename(self):
        r = B.build(self.p); i = self.ids; M = r['media']
        self.assertEqual(r['stats']['gps_read'], 5); self.assertEqual(r['stats']['gps'], 4)
        self.assertEqual(M[i['a.mp4']]['place'], M[i['b.mov']]['place'])            # 相距約 60 m：同地點
        self.assertEqual(M[i['c.mp4']]['place'], M[i['e.jpg']]['place'])            # 影片＋照片 EXIF 同地點
        self.assertNotEqual(M[i['a.mp4']]['place'], M[i['c.mp4']]['place'])
        self.assertEqual(M[i['d.mp4']]['place'], 'nogps')
        self.assertEqual((M[i['a.mp4']]['faces'], M[i['b.mov']]['faces'], M[i['c.mp4']]['faces'], M[i['d.mp4']]['faces']), ('one', 'two', 'none', 'unk'))
        self.assertEqual(M[i['a.mp4']]['people'], ['p1'])
        self.assertEqual(M[i['a.mp4']]['scene'], ['indoor']); self.assertIn('street', M[i['c.mp4']]['scene']); self.assertEqual(M[i['d.mp4']]['scene'], ['none'])
        pl = {g['id']: g for g in r['groups']['place']}
        g1 = M[i['a.mp4']]['place']; self.assertEqual(pl[g1]['n'], 2); self.assertTrue(pl[g1]['label'].startswith('地點'))
        self.assertIn('p1', [g['id'] for g in r['groups']['person']])
        # 快取：第二次不重讀 GPS
        r2 = B.build(self.p); self.assertEqual(r2['stats']['gps_read'], 0); self.assertEqual(r2['stats']['gps_cached'], 5)
        # 改名：地點、人物、場景
        B.build(self.p, rename={'kind': 'place', 'id': g1, 'name': '台北 101'})
        B.build(self.p, rename={'kind': 'person', 'id': 'p1', 'name': '小安'})
        r3 = B.build(self.p, rename={'kind': 'scene', 'id': 'indoor', 'name': '棚內'})
        lab = lambda r, k, gid: next(g['label'] for g in r['groups'][k] if g['id'] == gid)
        self.assertEqual((lab(r3, 'place', g1), lab(r3, 'person', 'p1'), lab(r3, 'scene', 'indoor')), ('台北 101', '小安', '棚內'))
        # 地點群中心變了（多一支素材），名字還在
        ff = reel_data.tools()[0]
        subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x64:d=0.5', '-metadata', 'location=+25.0345+121.5665/', os.path.join(self.src, 'f.mp4')], check=True)
        r4 = B.build(self.p)
        g4 = r4['media'][reel_data.media_id('f.mp4')]['place']; self.assertNotEqual(g4, g1)
        self.assertEqual(lab(r4, 'place', g4), '台北 101'); self.assertEqual(r4['stats']['gps_read'], 1)
        # 清空名稱＝回預設
        r5 = B.build(self.p, rename={'kind': 'place', 'id': g4, 'name': ''})
        self.assertTrue(lab(r5, 'place', g4).startswith('地點'))
        doc = json.load(open(reel_data.common.rpath(self.p, 'bin_tags.json'), encoding='utf-8'))
        self.assertEqual(doc['names']['person'], {'p1': '小安'})

    def test_custom_write_keep_brief(self):
        i = self.ids; B.build(self.p)
        cli = [sys.executable, '-I', os.path.join(ROOT, 'core', 'bin_tags.py'), '--project', self.p]
        txt = subprocess.run(cli + ['--brief'], capture_output=True, text=True, encoding='utf-8').stdout
        self.assertIn(i['a.mp4'] + '｜a.mp4｜', txt); self.assertIn('在錄音室裡說話', txt); self.assertIn('--custom -', txt)
        self.assertNotIn(self.src, txt)                                       # 不給絕對路徑
        obj = {'dims': [{'id': 'loc', 'label': '地點', 'groups': [{'label': '台北', 'media': ['a.mp4', 'b.mov']}, {'label': '台中', 'media': ['c.mp4', 'e.jpg']}]}]}
        rr = subprocess.run(cli + ['--custom', '-'], input=json.dumps(obj, ensure_ascii=False), capture_output=True, text=True, encoding='utf-8')
        j = json.loads(rr.stdout.strip().splitlines()[-1]); self.assertTrue(j['ok']); self.assertEqual(j['unassigned'], {'地點': 1})
        bad = subprocess.run(cli + ['--custom', '-'], input='{"dims":[{"label":"x","groups":[]}]}', capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(bad.returncode, 1); self.assertFalse(json.loads(bad.stdout.strip().splitlines()[-1])['ok'])
        r = B.build(self.p)                                                   # 背景重算不蓋掉 custom
        cv = r['custom']; self.assertEqual(cv['active'], 'loc')
        self.assertEqual([(g['label'], g['n']) for g in cv['dims'][0]['groups']], [('未分類', 1), ('台北', 2), ('台中', 2)])
        r = B.build(self.p, rename={'kind': 'custom', 'dim': 'loc', 'id': 'c1', 'name': '台北 101'})
        self.assertEqual(r['custom']['dims'][0]['groups'][1]['label'], '台北 101')
        B.write_custom(self.p, {'label': '人物', 'groups': [{'label': '小安', 'media': [i['a.mp4']]}]})
        doc = json.load(open(reel_data.common.rpath(self.p, 'bin_tags.json'), encoding='utf-8'))
        self.assertEqual([d['label'] for d in doc['custom']['dims']], ['地點', '人物']); self.assertEqual(len(doc['custom_prev']['dims']), 1)
        self.assertIn('date', doc['groups']); self.assertEqual(B.write_custom(self.p, {'clear': True})['cleared'], True)
        self.assertIsNone(B.build(self.p)['custom'])

    def test_cli(self):
        out = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'bin_tags.py'), '--project', self.p], capture_output=True, text=True, encoding='utf-8').stdout
        j = json.loads(out.strip().splitlines()[-1]); self.assertTrue(j['ok']); self.assertEqual(len(j['media']), 5)
        out = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'bin_tags.py'), '--project', self.p, '--rename', '{"kind":"x"}'], capture_output=True, text=True, encoding='utf-8').stdout
        self.assertFalse(json.loads(out.strip().splitlines()[-1])['ok'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
