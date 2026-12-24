"""zoom8：輸出端（reel_render.crop_expr／reel_xml geom）對 zoom 沒有 <8 的上限：5、8 不被夾。python -I tests/test_zoom_max.py"""
import ast, os, re
C = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core')
src = open(os.path.join(C, 'reel_render.py'), encoding='utf8').read()
fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'crop_expr')
ns = {'AR': 9 / 16}; exec(ast.get_source_segment(src, fn), ns)
for z in (5, 6, 8):
    assert '/%.6f' % z in ns['crop_expr']({'cx': 0.5, 'cy': 0.5, 'zoom': z}), z
x = open(os.path.join(C, 'reel_xml.py'), encoding='utf8').read()
assert "zm = max(0.25, fnum(c.get('zoom'), 1) or 1)" in x   # 只有下限、沒有上限
print('test_zoom_max.py OK')

# kfzoom：關鍵影格縮放上限三處一致（存檔 KF_STORY、輸出 zoompan clip、JS ZMAX）＝ reel_text.ZOOM_MAX＝8
import sys; sys.path.insert(0, C)
import reel_text, reel_edit
js = re.search(r'const ZMAX = (\d+);', open(os.path.join(C, '..', 'desktop', 'tlshared.js'), encoding='utf8').read())
assert js and float(js.group(1)) == reel_text.ZOOM_MAX == 8.0, 'JS ZMAX 與 reel_text.ZOOM_MAX 不一致'
assert reel_text.KF_STORY['zoom'] == (1.0, reel_text.ZOOM_MAX) and reel_edit.ZOOM[1] == reel_text.ZOOM_MAX
k = reel_text.clean_kf({'zoom': [{'t': 0, 'v': 1}, {'t': 1, 'v': 6}, {'t': 2, 'v': 20}]}, reel_text.KF_STORY)
assert [p['v'] for p in k['zoom']] == [1.0, 6.0, 8.0], k          # 6 不再被夾到 4；超過上限夾 8
assert "clip(%s,1,%g)' % (ex(zL, z0), reel_text.ZOOM_MAX)" in src and "clip(%s,1,4)" not in src   # 輸出端引用同一常數
print('test_zoom_max.py kf OK')
