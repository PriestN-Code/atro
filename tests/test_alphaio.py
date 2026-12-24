# -*- coding: utf-8 -*-
"""alphaio 疊加素材入場／出場預設（alpha2 的延伸；預設＝烤進 kf 點，不另開格式）：
  1. reel_layers.anim_apply 語意：入場起點在畫面外／透明、休息值＝tf、出場＝入場時間反轉、換預設只換自己的點、清除還原、使用者自己的點保留、舊專案不變
  2. Python anim_apply ＝ overlay_gl.js animApply（隨機 300 例）
  3. 成片：滑入第 0 格在畫面外、入場結束位置＝休息位置（要 ffmpeg、numpy、Pillow）
  4. 交棒：預設產生的點照 alpha2 寫成 Premiere／FCPXML 關鍵影格
執行：python -I tests/test_alphaio.py"""
import json, os, random, shutil, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import reel_layers as RL  # noqa: E402
import reel_text  # noqa: E402
NODE = shutil.which('node'); JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')
try:
    import test_alpha2 as A2
    HAS = A2.HAS
except Exception:
    A2 = None; HAS = False


def item(**kw):
    return RL.clean_item(dict({'id': 'o1', 'media': 'm', 'source': 'red.png', 'dur': 3.0, 'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}}, **kw))


def at(o, t, p): return reel_text.kf_eval(o['kf'][p], t, o['tf'][p])


class Sem(unittest.TestCase):
    def test_1_old_unchanged(self):
        o = item(); self.assertNotIn('anim', o); self.assertNotIn('kf', o)
        o2 = RL.clean_item(dict(o, anim={'in': {'k': 'bogus', 'd': 1}, 'out': 5})); self.assertNotIn('anim', o2)
        o3 = RL.clean_item(dict(o, anim={'in': {'k': 'fade', 'd': 99}})); self.assertEqual(o3['anim'], {'in': {'k': 'fade', 'd': 1.5}}, 'd 夾到 dur/2')

    def test_2_fade_pop_zoom_spin(self):
        o = item(tf={'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 10, 'opacity': 0.8})
        a = RL.anim_apply(o, 'in', 'fade', 0.5); self.assertEqual(at(a, 0, 'opacity'), 0); self.assertAlmostEqual(at(a, 0.5, 'opacity'), 0.8); self.assertAlmostEqual(at(a, 2.9, 'opacity'), 0.8)
        a = RL.anim_apply(o, 'out', 'fade', 0.5); self.assertAlmostEqual(at(a, 2.4, 'opacity'), 0.8); self.assertEqual(at(a, 3.0, 'opacity'), 0); self.assertAlmostEqual(at(a, 0.0, 'opacity'), 0.8)
        a = RL.anim_apply(o, 'in', 'pop', 0.5); w = [q['v'] for q in a['kf']['w']]; self.assertGreater(max(w), 0.5 * 1.05, '彈：過衝'); self.assertAlmostEqual(at(a, 0.5, 'w'), 0.5); self.assertLess(at(a, 0, 'w'), 0.2)
        a = RL.anim_apply(o, 'in', 'zoom', 0.4); self.assertAlmostEqual(at(a, 0, 'w'), 0.25); self.assertAlmostEqual(at(a, 0.4, 'w'), 0.5)
        a = RL.anim_apply(o, 'in', 'spin', 0.4); self.assertAlmostEqual(at(a, 0, 'rot'), -80); self.assertAlmostEqual(at(a, 0.4, 'rot'), 10); self.assertEqual(sorted(a['kf']), ['opacity', 'rot', 'w'])

    def test_3_slide_offscreen(self):
        """四個方向 × 九個錨點 × 入／出：起點（出場＝終點）整個框在畫面外、休息位置＝tf。"""
        for an in RL.ANCHORS:
            for kind in ('slide_l', 'slide_r', 'slide_t', 'slide_b'):
                o = item(tf={'anchor': an, 'x': 0.1 if an[-1] == 'r' else 0.3, 'y': 0.1 if an[0] == 'b' else 0.4, 'w': 0.4, 'rot': 0, 'opacity': 1})
                for which in ('in', 'out'):
                    a = RL.anim_apply(o, which, kind, 0.5, ar=1.0); p = 'x' if kind in ('slide_l', 'slide_r') else 'y'
                    k_off, k_rest = (0, 15) if which == 'in' else (90, 75)
                    bx, by, bw, bh = RL.box(RL.tf_at(a, k_off, 30), 1080, 1920, 1.0)
                    gone = {'slide_l': bx + bw <= 0.5, 'slide_r': bx >= 1080 - 0.5, 'slide_t': by + bh <= 0.5, 'slide_b': by >= 1920 - 0.5}[kind]
                    self.assertTrue(gone, '%s %s %s 起點要在畫面外：%s' % (an, kind, which, (bx, by, bw, bh)))
                    self.assertAlmostEqual(RL.tf_at(a, k_rest, 30)[p], a['tf'][p], 3, (an, kind, which))

    def test_4_replace_clear_keep_user(self):
        o = item(kf={'x': [{'t': 1.0, 'v': 0.4, 'ease': 'linear'}, {'t': 2.0, 'v': 0.6, 'ease': 'linear'}]})
        a = RL.anim_apply(o, 'in', 'slide_l', 0.5); a = RL.anim_apply(a, 'out', 'slide_r', 0.5)
        self.assertEqual([q['t'] for q in a['kf']['x']], [0.0, 0.5, 1.0, 2.0, 2.5, 3.0], '使用者的 1.0／2.0 點保留')
        self.assertAlmostEqual(a['kf']['x'][1]['v'], 0.4, 3, '休息值＝視窗外剩下的點補間到視窗邊界（不是 tf.x）')
        b = RL.anim_apply(a, 'in', 'fade', 0.3); self.assertEqual([q['t'] for q in b['kf']['x']], [1.0, 2.0, 2.5, 3.0], '換預設：舊的 x 點拿掉')
        self.assertIn('opacity', b['kf']); self.assertEqual(b['anim']['in'], {'k': 'fade', 'd': 0.3})
        c = RL.anim_apply(RL.anim_apply(b, 'in', '', None), 'out', None, None)
        self.assertEqual(c['kf']['x'][0]['t'], 1.0); self.assertEqual([q['t'] for q in c['kf']['x']], [1.0, 2.0], '全清＝回到原本的點'); self.assertNotIn('anim', c); self.assertNotIn('opacity', c['kf'])
        z = RL.anim_apply(item(), 'in', 'fade', 0.5); z = RL.anim_apply(z, 'in', '', None); self.assertNotIn('kf', z); self.assertNotIn('anim', z)
        s1 = RL.anim_apply(a, 'in', 'slide_l', 0.5); self.assertEqual(s1, RL.anim_apply(s1, 'in', 'slide_l', 0.5), '重複套用同一個＝不變')

    def test_5_mirror(self):
        a = RL.anim_apply(RL.anim_apply(item(), 'in', 'zoom', 0.6), 'out', 'zoom', 0.6)
        for k in range(0, 18):                                                                  # 入場第 k 格 ＝ 出場倒數第 k 格
            self.assertAlmostEqual(RL.tf_at(a, k, 30)['w'], RL.tf_at(a, 90 - k, 30)['w'], 2, k)
        self.assertEqual(a['kf']['w'][0]['ease'], 'out'); self.assertEqual(a['kf']['w'][-2]['ease'], 'in', '出場緩動對調')


    def test_6_retime_out_follows_end(self):
        """fix52 Y4：套了出場後拉長／縮短片段，出場的點跟著新的尾端（不會提早消失、也不會沒做完就結束）。"""
        a = RL.anim_apply(item(dur=3.0), 'out', 'fade', 0.5)
        self.assertEqual([q['t'] for q in a['kf']['opacity']], [2.5, 3.0])
        b = RL.anim_retime(a, 6.0)                                                              # 拉長
        self.assertEqual(b['dur'], 6.0); self.assertEqual([(q['t'], q['v']) for q in b['kf']['opacity']], [(5.5, 1.0), (6.0, 0.0)])
        self.assertEqual(RL.tf_at(b, int(4.0 * 30), 30)['opacity'], 1.0, '原本的 3～6 秒不再停在 0（舊 bug：提早消失）')
        self.assertEqual(b['anim'], {'out': {'k': 'fade', 'd': 0.5}})
        c = RL.anim_retime(a, 2.0)                                                              # 縮短
        self.assertEqual([q['t'] for q in c['kf']['opacity']], [1.5, 2.0]); self.assertEqual(RL.tf_at(c, 60, 30)['opacity'], 0.0)
        self.assertEqual(RL.anim_retime(RL.anim_retime(a, 6.0), 3.0)['kf'], a['kf'], '拉長再縮回＝原狀')
        n = item(dur=3.0); self.assertEqual(RL.anim_retime(n, 5.0), dict(n, dur=5.0), '沒有出場預設＝只換 dur')
        i = RL.anim_apply(RL.anim_apply(item(dur=3.0), 'in', 'fade', 0.5), 'out', 'slide_r', 0.5)   # 入場＋出場：入場的點不動
        j = RL.anim_retime(i, 5.0); self.assertEqual([q for q in j['kf']['opacity'] if q['t'] <= 0.5], [q for q in i['kf']['opacity'] if q['t'] <= 0.5])
        self.assertEqual(j['anim']['in'], {'k': 'fade', 'd': 0.5}); self.assertEqual(j['kf']['x'][-1]['t'], 5.0)

    def test_7_timeline_wired(self):
        t = open(os.path.join(ROOT, 'desktop', 'reel', 'timeline.js'), encoding='utf-8').read()
        self.assertIn('animRetime(Object.assign({}, x, { dur: d.orig.dur }), v.dur', t)


@unittest.skipUnless(NODE, '沒有 node')
class Parity(unittest.TestCase):
    def test_py_js(self):
        rng = random.Random(11); cases = []
        for _ in range(300):
            dur = round(rng.uniform(0.5, 6), 3)
            o = item(dur=dur, tf={'anchor': rng.choice(RL.ANCHORS), 'x': rng.uniform(-0.1, 1.1), 'y': rng.uniform(-0.1, 1.1), 'w': rng.uniform(0.05, 1.5), 'rot': rng.choice([0, 30, -45]), 'opacity': rng.choice([1, 0.6])})
            if rng.random() < 0.4: o = RL.clean_item(dict(o, kf={rng.choice(['x', 'y', 'w', 'opacity']): [{'t': round(rng.uniform(0, dur), 3), 'v': rng.uniform(0.1, 0.9), 'ease': 'linear'}]}))
            ops = [(rng.choice(['in', 'out']), rng.choice(list(RL.ANIM_KINDS) + ['']), round(rng.uniform(0.05, 2.5), 3), rng.choice([1.0, 0.5625, 1.7])) for _ in range(rng.randint(1, 4))]
            cases.append({'o': o, 'ops': ops})
        py = []
        for c in cases:
            o = c['o']
            for w, k, d, ar in c['ops']: o = RL.anim_apply(o, w, k, d, ar)
            py.append(o)
        code = "const O=require(%s);const C=%s;console.log(JSON.stringify(C.map(c=>{let o=c.o;for(const [w,k,d,ar] of c.ops)o=O.animApply(o,w,k,d,ar);return o;})))" % (json.dumps(JS), json.dumps(cases))
        r = subprocess.run([NODE, '-'], input=code, capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        js = json.loads(r.stdout); bad = []

        def same(a, b):
            if isinstance(a, dict) and isinstance(b, dict): return set(a) == set(b) and all(same(a[k], b[k]) for k in a)
            if isinstance(a, list) and isinstance(b, list): return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool): return abs(a - b) <= 2e-4
            return a == b
        for i, (p, j) in enumerate(zip(py, js)):
            jc = RL.clean_item(dict(j, id=p['id']))      # 存檔一定過 Python clean（位數、排序），對這個結果
            if not same({k: p.get(k) for k in ('kf', 'anim')}, {k: jc.get(k) for k in ('kf', 'anim')}): bad.append(i)
        self.assertEqual(bad[:5], [], '%d / 300 例 Python 與 JS 不一致' % len(bad))

    def test_retime_py_js(self):
        rng = random.Random(5); cases = []
        for _ in range(120):
            dur = round(rng.uniform(1.0, 6), 3); o = item(dur=dur)
            for w in ('in', 'out'):
                if rng.random() < 0.7: o = RL.anim_apply(o, w, rng.choice(RL.ANIM_KINDS), round(rng.uniform(0.1, 1.0), 3), 1.0)
            cases.append({'o': o, 'nd': round(rng.uniform(1.0, 8), 3)})
        py = [RL.anim_retime(c['o'], c['nd'], 1.0) for c in cases]
        code = "const O=require(%s);const C=%s;console.log(JSON.stringify(C.map(c=>O.animRetime(c.o,c.nd,1.0))))" % (json.dumps(JS), json.dumps(cases))
        r = subprocess.run([NODE, '-'], input=code, capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        js = json.loads(r.stdout); bad = []

        def same(a, b):
            if isinstance(a, dict) and isinstance(b, dict): return set(a) == set(b) and all(same(a[k], b[k]) for k in a)
            if isinstance(a, list) and isinstance(b, list): return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
            if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool): return abs(a - b) <= 2e-4
            return a == b
        for i, (p, j) in enumerate(zip(py, js)):
            jc = RL.clean_item(dict(j, id=p['id']))
            if not same({k: p.get(k) for k in ('kf', 'anim', 'dur')}, {k: jc.get(k) for k in ('kf', 'anim', 'dur')}): bad.append(i)
        self.assertEqual(bad[:5], [], '%d / 120 例 retime Python 與 JS 不一致' % len(bad))


if A2:
    @unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
    class Render(A2.Render):
        """借 test_alpha2 的夾具（紅色 100×100 素材、藍底）；父類別的測試不重跑。"""
        def test_alphaio_slide_render(self):
            np = A2.np; o = RL.anim_apply(A2.ov('red.png', 2.0, 0.5), 'in', 'slide_l', 0.5, 1.0); o = RL.anim_apply(o, 'out', 'fade', 0.4, 1.0)
            d = os.path.join(self.tmp, 'pio'); A2.make_project(d, self.md, [A2.clip(1, 'bg.mp4', 0, 3.0)], {'items': [o]}); A2.render(d)
            co = RL.clean_item(o); ks = [0, 8, 14, 30]; fr = A2.frames(A2.out(d), [15 + k for k in ks])
            for k, f in zip(ks, fr):
                red = (f[:, :, 0].astype(int) - f[:, :, 2].astype(int)) > 40; ys, xs = np.nonzero(red)
                g = RL.ov_geom_at(co, k, 1080, 1920, 100, 100, 30.0)
                if g['x'] + g['rw'] <= 0: self.assertEqual(len(xs), 0, 'k=%d 滑入起點在畫面外，不該有紅' % k); continue
                if g['x'] >= 0 and k > 3:
                    self.assertLess(abs(xs.mean() - (g['x'] + g['rw'] / 2.0)), 3.0, 'k=%d 中心 x 要 %.1f 實得 %.1f' % (k, g['x'] + g['rw'] / 2.0, xs.mean()))
            self.assertGreater(len(np.nonzero((fr[-1][:, :, 0].astype(int) - fr[-1][:, :, 2].astype(int)) > 40)[0]), 1000, '入場結束後＝在休息位置')

        def test_alphaio_handoff(self):
            import xml.etree.ElementTree as ET
            o = RL.anim_apply(A2.ov('red.png', 1.5, 0.3), 'in', 'zoom', 0.5, 1.0)
            d = os.path.join(self.tmp, 'piox'); A2.make_project(d, self.md, [A2.clip(1, 'bg.mp4', 0, 3.0)], {'items': [o]})
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
            root = ET.parse(os.path.join(d, 'exports', 'piox_reel_premiere.xml')).getroot(); ci = {c.get('id'): c for c in root.iter('clipitem')}
            self.assertGreaterEqual(ET.tostring(ci['ov-1'], encoding='unicode').count('<keyframe>'), 4, '大小＋不透明度各 2 點')
            self.assertIn('keyframeAnimation', open(os.path.join(d, 'exports', 'piox_reel.fcpxml'), encoding='utf-8').read())

    for _n in [n for n in dir(A2.Render) if n.startswith('test_') and not n.startswith('test_alphaio')]: setattr(Render, _n, None)

if __name__ == '__main__':
    unittest.main(verbosity=2)
