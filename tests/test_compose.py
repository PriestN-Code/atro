# compose（0.5.87 構圖重設計：畫面框併入構圖）單元測試
# 跑法：python3 -I -X utf8 tests/test_compose.py（不需要 ffmpeg；reel_render／reel_xml 是腳本，這裡用 AST 只取需要的函式）
#   1. reel_render.card_on：frame.on＋v≥2 才算卡片（0.5.85 隱藏期間的舊 frame.on 沒有 v＝維持關）
#   2. reel_render.bg_black：rot_bg black；舊卡片 frame.bg dark 且沒有 rot_bg＝黑；rot_bg 明寫 blur 蓋過舊 dark
#   3. reel_data.clean_frame 保留 v；clean_settings 保留 compose_ask（只問一次）
#   4. 卡片幾何三處一致：reel_render.frame_geo（輸出）＝reel_xml.card（交棒）；monitor.js cardGeo 由 tests/test_compose.js 對同一組
#   5. kgrot.glsl 有拉伸路徑參數（ks_*、kf_r、kf_sh、kf_gh），edlcrop.lua 段表帶 scale 與 f
import ast, json, math, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_data  # noqa: E402

bad = []
def ok(c, msg):
    print(('PASS ' if c else 'FAIL ') + msg)
    if not c: bad.append(msg)

def grab(path, names, env):
    src = open(path, encoding='utf-8').read(); tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            exec(compile(ast.Module(body=[node], type_ignores=[]), path, 'exec'), env)
    return env

R = grab(os.path.join(ROOT, 'core', 'reel_render.py'), {'card_on', 'bg_black', 'frame_geo', 'fnum'}, {'reel_text': type('T', (), {'BASE_W': 1080})})   # H1：frame_geo 讀版面座標畫布寬（直式 1080）
ok(not R['card_on']({'frame': {'on': True, 'x': 0.1}}), '舊 frame.on（沒有 v）＝不是卡片')
ok(R['card_on']({'frame': {'on': True, 'v': 2}}) and not R['card_on']({'frame': {'on': False, 'v': 2}}) and not R['card_on']({}), 'v2＝卡片；on false／沒有 frame＝不是')
ok(R['bg_black']({'rot_bg': 'black'}) and not R['bg_black']({}), 'rot_bg black＝黑，沒有＝模糊')
ok(R['bg_black']({'frame': {'on': True, 'v': 2, 'bg': 'dark'}}), '舊卡片 bg dark（沒有 rot_bg）＝黑')
ok(not R['bg_black']({'frame': {'on': True, 'bg': 'dark'}}), '舊 frame（沒有 v）dark 不影響背景')
ok(not R['bg_black']({'rot_bg': 'blur', 'frame': {'on': True, 'v': 2, 'bg': 'dark'}}), 'rot_bg 明寫 blur 蓋過舊 dark')

w = []
ok(reel_data.clean_frame({'on': True, 'v': 2, 'x': 0.1, 'y': 0.2, 'w': 0.5, 'h': 0.4})['v'] == 2, 'clean_frame 保留 v')
ok('v' not in reel_data.clean_frame({'on': True, 'v': 'x'}, w), 'clean_frame：v 不是數字＝丟掉')
ok(reel_data.clean_settings({'compose_ask': 1}).get('compose_ask') == 1 and 'compose_ask' not in reel_data.clean_settings({}), 'clean_settings 保留 compose_ask')

# 卡片幾何：輸出 frame_geo（S＝1）vs 交棒 reel_xml.card
CASES = [((3840, 2160), {'x': 0.425, 'y': 0.13, 'w': 0.241, 'h': 0.415, 'width': 0.64}), ((3840, 2160), {'x': 0.1, 'y': 0.1, 'w': 0.8, 'h': 0.8}),
         ((1080, 1920), {'x': 0.0, 'y': 0.2, 'w': 1.0, 'h': 0.5, 'width': 1.0, 'cy': 0.3, 'radius': 80}), ((1920, 1080), {'x': 0.3, 'y': 0.0, 'w': 0.2, 'h': 1.0, 'cy': 0.9})]
X = grab(os.path.join(ROOT, 'core', 'reel_xml.py'), {'card', 'fnum'}, {'W': 1080, 'H': 1920})
R['W'], R['H'] = 1080, 1920
out = []
for (dw, dh), fm in CASES:
    g = R['frame_geo'](fm, {'disp_w': dw, 'disp_h': dh}, 1, '', False)
    c = X['card']({'it': {'frame': dict(fm, on=True, v=2)}, 'inf': {'dw': dw, 'dh': dh}})
    out.append({'dw': dw, 'dh': dh, 'fm': fm, 'geo': [g['px'], g['py'], g['cw'], g['ch'], round(g['rad'], 3)]})
    ok(c is not None and list(c[1]) == [g['px'], g['py'], g['cw'], g['ch']], '交棒卡片＝輸出卡片 %s %s → %s' % ((dw, dh), fm, [g['px'], g['py'], g['cw'], g['ch']]))
    ok(g['ch'] <= 1920 * 0.62 + 1 and g['cw'] % 2 == 0 and g['ch'] % 2 == 0, '卡片高上限 62%%、偶數像素 %s' % [g['cw'], g['ch']])
ok(X['card']({'it': {'frame': {'on': True, 'x': 0.1}}, 'inf': {'dw': 1920, 'dh': 1080}}) is None, '交棒：舊 frame（沒有 v）不帶卡片')
json.dump(out, open(os.path.join(ROOT, 'tests', 'fixtures', 'compose_geo.json'), 'w', encoding='utf-8', newline='\n'), ensure_ascii=False, indent=1)   # test_compose.js 對 monitor.js cardGeo

gl = open(os.path.join(ROOT, 'desktop', 'reel', 'kgrot.glsl'), encoding='utf-8').read()
ok(all(('//!PARAM ' + k) in gl for k in ('ks_x0', 'ks_y0', 'ks_x1', 'ks_y1', 'kf_r', 'kf_sh', 'kf_gh', 'kz_x0')), 'kgrot.glsl 有拉伸路徑參數')
lua = open(os.path.join(ROOT, 'desktop', 'reel', 'edlcrop.lua'), encoding='utf-8').read()
ok("set_property('video-scale-x'" in lua and 'set_property_native' in lua and "segs[k].f" in lua, 'edlcrop.lua：段界換 video-scale 與卡片 shader 參數（一次寫）')
print('compose: %d 項失敗' % len(bad) if bad else 'compose: 全部通過')
sys.exit(1 if bad else 0)
