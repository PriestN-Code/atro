"""C6：來源重新連結的改寫（不需要影音）：路徑、檔名、資料夾、glob 都換成新的，復原快照裡的 project.json 一起換；同一支才保留快取簽章。"""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core'))
import sub_reuse as SR


class RelinkRewrite(unittest.TestCase):
    def test_rewrite(self):
        with tempfile.TemporaryDirectory() as d:
            proj = os.path.join(d, 'p'); new = os.path.join(d, 'm', '新名字.mov'); os.makedirs(os.path.join(proj, 'captions', 'match', 'orig')); os.makedirs(os.path.join(proj, 'speaker_switch')); os.makedirs(os.path.join(d, 'm'))
            open(new, 'w').write('x'); old = '/old/dir/a.mp4'
            spec = {'media': {'dir': '/old/dir', 'glob': '*.mp4', 'only': ['a.mp4']}, 'sub': {'src': old}, 'podcast': {'wide': {'camera': 'a.mp4'}, 'main_audio': {'file': old}}, 'name': 'a'}
            for rel in ('project.json', 'captions/match/orig/project.json'): json.dump(spec, open(os.path.join(proj, rel), 'w'))
            json.dump({'clips': [{'source': 'a.mp4'}], 'own': [[1, 'wide', 'a.mp4']]}, open(os.path.join(proj, 'speaker_switch', 'cutlist.json'), 'w'))
            open(os.path.join(proj, 'x.json.src'), 'w').write(old + '|1|2')
            ch = SR.relink_rewrite(proj, old, new, same=False)
            for rel in ('project.json', 'captions/match/orig/project.json'):
                j = json.load(open(os.path.join(proj, rel)))
                self.assertEqual(j['sub']['src'], new.replace('\\', '/')); self.assertEqual(j['media']['only'], ['新名字.mov']); self.assertEqual(j['media']['glob'], '*.mov')
                self.assertEqual(j['media']['dir'], os.path.dirname(new).replace('\\', '/')); self.assertEqual(j['name'], 'a')
            c = json.load(open(os.path.join(proj, 'speaker_switch', 'cutlist.json'))); self.assertEqual(c['clips'][0]['source'], '新名字.mov'); self.assertEqual(c['own'][0][2], '新名字.mov')
            self.assertFalse(os.path.exists(os.path.join(proj, 'x.json.src')))      # 不是同一支：快取簽章刪掉重算
            self.assertIn('x.json.src', ch)


if __name__ == '__main__': unittest.main()
