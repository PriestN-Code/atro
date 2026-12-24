# -*- coding: utf-8 -*-
"""測試結果摘要：python desktop/testsum.py <HOME/logs> — 只印每個 JSON 的 ok/pass=false 路徑與 menutest／keeptest 數字，省得讀整份 JSON。"""
import json, os, sys

# 預期的 ok:false（回傳值不是判定）：w12 對話鎖「第二個請求被擋」second＝{busy:true,ok:false}；判定看同層的 lock.ok。auth3.noai 的 send／tr＝沒裝 AI 時的拒絕回傳（need:setup／why），判定看 noai.ok
EXPECT_FALSE = ('.lock.second.ok', '.noai.send.ok', '.noai.tr.ok')

def walk(x, p, bad):
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ('ok', 'pass') and v is False and not (p + '.' + k).endswith(EXPECT_FALSE): bad.append(p + '.' + k)
            walk(v, p + '.' + k, bad)
    elif isinstance(x, list):
        for i, v in enumerate(x): walk(v, p + '[%d]' % i, bad)

d = sys.argv[1] if len(sys.argv) > 1 else 'logs'
rc = 0
for f in ('preview.json', 'selftest.json', 'reeltest.json', 'exporttest.json'):
    p = os.path.join(d, f)
    if not os.path.exists(p): continue
    try: j = json.load(open(p, encoding='utf-8'))
    except Exception as e: print(f, 'JSON 壞掉', e); rc = 1; continue
    bad = []; walk(j, '', bad)
    line = f + ': ' + ('OK' if not bad else 'FAIL ' + str(len(bad)))
    if f == 'preview.json':
        m = j.get('menutest') or {}
        if m: line += '  menutest %s/%s' % (m.get('pass'), (m.get('pass') or 0) + len(m.get('failed') or []))
        k = ((j.get('extra') or {}).get('keep') or {}).get('P') or {}
        if k: line += '  keep %s' % ('OK' if k.get('pass') else 'FAIL')
        u = j.get('uitest') or {}
        if isinstance(u, dict) and u.get('error'): line += '  uitest.error'
        if j.get('error'): line += '  ERROR ' + str(j['error'])[:120]
    print(line)
    for b in bad[:12]: print('   -', b)
    if bad: rc = 1
sys.exit(rc)
