"""短片字幕「轉成字卡」（reelcard）：成片／翻譯不畫已轉的句子、reel_edit 保留連結、存檔時字卡跟著那句走＋清懸空連結（Python 與 desktop/reel/shell.js capLinks 對拍）、
重新產生保留連結（Python carry_card 與 desktop/tlshared.js capCarryCard 對拍）。"""
import json, os, shutil, subprocess, sys, copy
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_text, reel_asr, reel_edit


def C(a, b, t, card=None, dt=None, hide=False):
    d = {'t0': a, 't1': b, 'text': t}
    if card: d['card'] = card
    if dt is not None: d['card_dt'] = dt
    if hide: d['hide'] = True
    return d


# 1. 成片字幕與翻譯待翻：已轉成字卡的句子不畫，仍算句數（both 模式手打標題位置不跳）
item = {'in_s': 0.0, 'out_s': 10.0, 'captions_auto': [C(0, 2, '甲甲'), C(2, 4, '乙乙', 'k1'), C(4, 6, '丙丙')]}
S = {'captions': {'enabled': True, 'source': 'auto', 'style': {}}}
assert [x[0] for x in reel_text.caption_items(item, S, 10.0)] == ['甲甲', '丙丙']
assert reel_text.tr_texts([{'captions_auto': [C(0, 1, 'Hi there', 'k1'), C(1, 2, 'Bye now')]}], S) == ['Bye now']
allc = {'in_s': 0.0, 'out_s': 4.0, 'caption': '標題', 'captions_auto': [C(0, 2, '甲甲', 'k1')]}
both = reel_text.caption_items(allc, {'captions': {'source': 'both', 'style': {}}}, 4.0)
assert [x[0] for x in both] == ['標題'] and both[0][1]['pos'] != reel_text.style_for(allc, {'captions': {'style': {}}})['pos']

# 2. reel_edit.validate：card 只收非空字串、card_dt 轉數字；沒有 card 就不留 card_dt
media = [{'id': 'm1', 'rel': 'a.mp4', 'kind': 'video', 'dur': 20.0}]
story = [{'id': 's1', 'media': 'm1', 'in_s': 0, 'out_s': 10, 'captions_auto': [C(0, 1, 'a', 'k1', '0.25'), C(1, 2, 'b', '', 1), {'t0': 2, 't1': 3, 'text': 'c', 'card': 5}]}]
out, _w, errs = reel_edit.validate(story, media, 30.0)
ca = out[0]['captions_auto']
assert not errs and ca[0]['card'] == 'k1' and ca[0]['card_dt'] == 0.25, ca
assert 'card' not in ca[1] and 'card_dt' not in ca[1] and 'card' not in ca[2], ca

# 3. cap_card_sync：字卡起點＝那句（故事順序第一個看得到的）成片起點＋card_dt；連到不存在字卡＝拿掉連結
SYNC = [
    # 第二段裡的一句（第一段長 4 秒）：字卡跟著到 4＋(3−2)/1＝5
    ([{'id': 's1', 'in_s': 0, 'out_s': 4, 'captions_auto': []},
      {'id': 's2', 'in_s': 2, 'out_s': 8, 'captions_auto': [C(3, 5, 'x', 'k1')]}], [{'id': 'k1', 'start_s': 0}]),
    # 片段 2 倍速、card_dt 0.5、入點切進句子裡（起點＝入點）
    ([{'id': 's1', 'in_s': 4, 'out_s': 10, 'speed': 2, 'captions_auto': [C(3, 6, 'x', 'k2', 0.5), C(7, 8, 'y', 'k9')]}], [{'id': 'k2', 'start_s': 9}]),
    # 溶接重疊（第二段 dissolve 0.4）＋同一張卡兩句（取第一句）
    ([{'id': 'a', 'in_s': 0, 'out_s': 3, 'captions_auto': []},
      {'id': 'b', 'in_s': 0, 'out_s': 5, 'trans_in': {'type': 'dissolve', 'dur': 0.4}, 'captions_auto': [C(1, 2, 'p', 'k3'), C(2, 3, 'q', 'k3')]}], [{'id': 'k3', 'start_s': 0}]),
    # 修剪掉、看不到：位置不動
    ([{'id': 's1', 'in_s': 5, 'out_s': 9, 'captions_auto': [C(1, 2, 'z', 'k4')]}], [{'id': 'k4', 'start_s': 7.5}]),
]
WANT = [(5.0, 0), (9.0 - 9 + 0.5, 1), (3 - 0.4 + 1.0, 0), (7.5, 0)]
res = []
for (st, cards), (want, nstrip) in zip(SYNC, WANT):
    st2, cd2 = copy.deepcopy(st), copy.deepcopy(cards)
    ns, _nm = reel_edit.cap_card_sync(st2, cd2)
    assert abs(cd2[0]['start_s'] - want) < 1e-6 and ns == nstrip, (st, cd2, ns)
    assert not any(q.get('card') == 'k9' for s in st2 for q in s.get('captions_auto') or [])
    res.append(cd2[0]['start_s'])

# 4. 重新產生：新句子跟舊的已轉字卡句重疊最多且超過自己一半＝接上同一張卡；對不到的回報字卡 id
CARRY = [
    ([C(0, 2, 'a'), C(2, 4, 'b', 'k1', 0.3)], [C(0, 2, 'A'), C(2, 4, 'B')], 0, 10, [None, 'k1'], []),
    ([C(2, 6, 'x', 'k1')], [C(2, 4, 'x1'), C(4, 6, 'x2'), C(6, 8, 'y')], 0, 10, ['k1', 'k1', None], []),
    ([C(2, 2.5, '嗯', 'k2')], [C(1, 5, '併起來')], 0, 10, [None], ['k2']),
    ([C(0, 2, 'a', 'k1'), C(2, 4, 'b', 'k2')], [C(0.5, 3.8, 'ab')], 0, 10, ['k2'], ['k1']),
    ([C(12, 14, 'z', 'k5')], [C(0, 2, 'a')], 0, 10, [None], []),
    (None, [C(0, 2, 'a', 'k7')], 0, 10, [None], []),
]
for old, new, a, b, want, lost in CARRY:
    got, ls = reel_asr.carry_card(old, new, a, b)
    assert [c.get('card') for c in got] == want and ls == lost, (old, new, got, ls)
got, _ = reel_asr.carry_card([C(2, 4, 'b', 'k1', 0.3)], [C(2, 4, 'B')], 0, 10); assert got[0]['card_dt'] == 0.3

node = shutil.which('node')
if node:
    src = open(os.path.join(ROOT, 'desktop', 'tlshared.js'), encoding='utf-8').read()
    i = src.index('  function capCarryCard('); fn = src[i:src.index('\n  }\n', i) + 4]
    js = fn + 'const C=%s;process.stdout.write(JSON.stringify(C.map(c=>{const r=capCarryCard(c[0],c[1],c[2],c[3]);return [r.list.map(x=>x.card||null),r.lost]})))' % json.dumps([c[:4] for c in CARRY])
    r = subprocess.run([node, '-e', js], capture_output=True, text=True); assert r.returncode == 0, r.stderr[-800:]
    assert json.loads(r.stdout) == [[c[4], c[5]] for c in CARRY], r.stdout
    sh = open(os.path.join(ROOT, 'desktop', 'reel', 'shell.js'), encoding='utf-8').read()
    j = sh.index('    layoutOf(list, durFn) {'); lay = sh[j:sh.index('\n', j)].strip().rstrip(',')
    g = sh.index('    gapOf: c =>'); lay += ',' + sh[g:sh.index('\n', g)].strip().rstrip(',')   # reelgap：layoutOf 用到 store.gapOf
    k = sh.index('  function capLinks('); cl = sh[k:sh.index('\n  }\n', k) + 4]
    js = ('const store={clipDur:c=>Math.max(0,(c.out_s-c.in_s)/(c.speed||1)),%s};%sconst X=%s;process.stdout.write(JSON.stringify(X.map(x=>{const e=capLinks(x[0]).get(x[1][0].id);return e&&e.vis?Math.round((e.vis.t+e.vis.dt)*1000)/1000:null})))'
          % (lay, cl, json.dumps(SYNC)))
    r = subprocess.run([node, '-e', js], capture_output=True, text=True); assert r.returncode == 0, r.stderr[-800:]
    jv = json.loads(r.stdout)
    assert all((a is None and b == 7.5) or abs(a - b) < 1e-6 for a, b in zip(jv, res)), (jv, res)
print('✓ 字幕轉字卡：輸出略過／標題位置／翻譯略過／存檔欄位／跟著那句走（%d 例）／重新產生保留（%d 例%s）' % (len(SYNC), len(CARRY), '，JS 對拍' if node else ''))
