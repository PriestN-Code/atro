"""短片字幕「隱藏」：成片／交棒不畫隱藏的句子、手打標題位置不跳、翻譯待翻略過、reel_edit 保留旗標、重新產生保留隱藏（Python 與 desktop/tlshared.js capCarryHide 對拍）。"""
import json, os, shutil, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_text, reel_asr, reel_edit

C = lambda a, b, t, h=False: dict({'t0': a, 't1': b, 'text': t}, **({'hide': True} if h else {}))
item = {'in_s': 0.0, 'out_s': 10.0, 'captions_auto': [C(0, 2, '甲甲'), C(2, 4, '乙乙', True), C(4, 6, '丙丙')]}
S = {'captions': {'enabled': True, 'source': 'auto', 'style': {}}}
assert [x[0] for x in reel_text.caption_items(item, S, 10.0)] == ['甲甲', '丙丙']
assert reel_text.tr_texts([{'captions_auto': [C(0, 1, 'Hi there', True), C(1, 2, 'Bye now')]}], S) == ['Bye now']
# 全藏時 both 模式的手打標題仍在上方
allh = {'in_s': 0.0, 'out_s': 4.0, 'caption': '標題', 'captions_auto': [C(0, 2, '甲甲', True)]}
both = reel_text.caption_items(allh, {'captions': {'source': 'both', 'style': {}}}, 4.0)
assert [x[0] for x in both] == ['標題'] and both[0][1]['pos'] != reel_text.style_for(allh, {'captions': {'style': {}}})['pos']
# reel_edit：只存 hide:true，其他值丟掉
media = [{'id': 'm1', 'rel': 'a.mp4', 'kind': 'video', 'dur': 20.0}]
story = [{'id': 's1', 'media': 'm1', 'in_s': 0, 'out_s': 10, 'captions_auto': [C(0, 1, 'a', True), {'t0': 1, 't1': 2, 'text': 'b', 'hide': False}]}]
out, _w, errs = reel_edit.validate(story, media, 30.0)
assert not errs and out[0]['captions_auto'][0]['hide'] is True and 'hide' not in out[0]['captions_auto'][1]

# 重新產生
CASES = [
    # 同樣斷句＝原樣保留
    ([C(0, 2, 'a'), C(2, 4, 'b', True)], [C(0, 2, 'A'), C(2, 4, 'B')], 0, 10, [False, True], 0),
    # 隱藏的一句被切成兩句＝兩句都藏
    ([C(2, 6, 'x', True)], [C(2, 4, 'x1'), C(4, 6, 'x2'), C(6, 8, 'y')], 0, 10, [True, True, False], 0),
    # 短的隱藏句併進長句＝不藏、回報 1
    ([C(2, 2.5, '嗯', True)], [C(1, 5, '併起來')], 0, 10, [False], 1),
    # 新結果是空的
    ([C(2, 4, 'b', True)], [], 0, 10, [], 1),
    # 已修剪到範圍外的隱藏句不算
    ([C(12, 14, 'z', True)], [C(0, 2, 'a')], 0, 10, [False], 0),
    (None, [C(0, 2, 'a', True)], 0, 10, [False], 0),
]
for old, new, a, b, want, lost in CASES:
    got, n = reel_asr.carry_hide(old, new, a, b)
    assert [bool(c.get('hide')) for c in got] == want and n == lost, (old, new, got, n)
node = shutil.which('node')
if node:
    src = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
    i = src.index('  function capCarryHide('); fn = src[i:src.index('\n  }\n', i) + 4]      # tlshared 要瀏覽器環境，只取這一支函式
    js = (fn + 'const C=%s;process.stdout.write(JSON.stringify(C.map(c=>{const r=capCarryHide(c[0],c[1],c[2],c[3]);return [r.list.map(x=>!!x.hide),r.lost]})))'
          % json.dumps([c[:4] for c in CASES]))
    r = subprocess.run([node, '-e', js], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    assert json.loads(r.stdout) == [[c[4], c[5]] for c in CASES], r.stdout
print('✓ 字幕隱藏：輸出略過／標題位置／翻譯略過／存檔／重新產生保留（%d 例%s）' % (len(CASES), '，JS 對拍' if node else ''))
