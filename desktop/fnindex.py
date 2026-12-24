# -*- coding: utf-8 -*-
"""函式索引：python desktop/fnindex.py <檔> [關鍵字] — 列出 function／const／let／事件綁定的行號，讓人直接 sed -n 看那幾行，不必整檔讀。"""
import re, sys

f = sys.argv[1]; key = sys.argv[2].lower() if len(sys.argv) > 2 else ''
pat = re.compile(r"^\s*(?:async\s+)?function\s+(\w+)|^\s*(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?(?:\(|\w+\s*=>|function)|^\s*(\w[\w.$#']*)\s*=\s*(?:async\s*)?(?:\(|ev\s*=>|function)|^\s*(?:document|window|tlc|\$\('\w+'\))\.(?:addEventListener|on\w+)\s*(?:\(\s*'(\w+)')?|^\s*if \(cmd === '(\w+)'")
for i, ln in enumerate(open(f, encoding='utf-8', errors='replace'), 1):
    m = pat.match(ln)
    if not m: continue
    name = next((g for g in m.groups() if g), None) or ln.strip()[:40]
    if key and key not in name.lower() and key not in ln.lower(): continue
    print('%5d  %-32s %s' % (i, name[:32], ln.strip()[:90].replace('\t', ' ')))
