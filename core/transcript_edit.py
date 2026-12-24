"""逐字稿改字（編輯器「改字」）：改一句的文字，詞級時間保留，之後「產生字幕」就用改過的字。
  python -I core/transcript_edit.py --project <專案> --file <請求.json>
請求：{"op":"set","speaker":"A","s":13.18,"text":"新的整句文字"} 或 {"op":"undo"}
  或 {"op":"cue","speaker":"A","toks":[[a,b,顯示字],…],"text":"新的一條字幕文字"}（#20 2026-11-11：逐字稿面板一行＝SRT 一條字幕，
     toks＝captions_cues.json 的 wk（這條字幕用到的詞，錄音機秒＋去標點／簡轉繁後的字），可跨好幾個 ASR 段。
     對回詞：新文字跟 toks 顯示字逐字比對（同 set）；沒變的詞原樣不動，變了的詞＝新字＋原本詞尾被隱藏的標點（，。、；：等，斷句要用）＋原本開頭空白）
做法：舊句子（各詞串起來）與新句子逐字比對（difflib）。相同的字留在原本的詞、被換掉的字依位置分給原本那幾個詞、
      新插入的字跟前一個詞，刪掉的字就從那個詞拿掉（詞變空字串＝字幕不放，時間不動）。
寫回 talk/transcript_<講者>.json（第一次改之前備份成 talk/transcript_<講者>.orig.json）；
復原記錄在 talk/transcript_edits.json（最多 200 筆）；外包校對整批套用（core/caption_proof.py）也記成一筆（batch＝多位講者、bak＝套用前備份、aux＝被移過的手動斷點／時間），undo 一次整批還原。重跑「逐字稿」步驟會重新產生逐字稿，改過的字就沒了。
最後一行印 JSON：{ok, speaker, s, text, w（新的詞級清單）, count} 或 {error}"""
import difflib, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
opt = lambda n, d=None: args[args.index(n) + 1] if n in args else d
T = os.path.join(PROJ, 'talk')
HIST = os.path.join(T, 'transcript_edits.json')


def out(o): print(json.dumps(o, ensure_ascii=False)); sys.exit(0)


def tpath(sp): return os.path.join(T, 'transcript_%s.json' % sp)


def find_seg(segs, s, idx=None, used=None, old_w=None):
    """找段落：Whisper 會產生同起點的兩個 ASR 段，所以不能只靠 s。
    idx＝歷史記下的段落索引（新紀錄才有；s 對得上才採用）；舊紀錄沒有 idx → 同 s 的候選裡挑「沒被這次復原用過、詞數跟 old_w 相同」的。"""
    if not segs: return None
    used = used if used is not None else set()
    if idx is not None and 0 <= idx < len(segs) and idx not in used and abs(float(segs[idx]['s']) - s) < 0.005: return idx
    c = [i for i in range(len(segs)) if abs(float(segs[i]['s']) - s) < 0.005 and i not in used]
    if not c: return None
    if old_w is not None:
        m = [i for i in c if len(segs[i].get('w') or []) == len(old_w)]
        if m: return m[0]
    return c[0]


def realign(words, new):
    """words：[[a,b,詞],…]；new：新整句 → 每個詞的新文字（長度跟 words 一樣）"""
    old = ''.join(w[2] for w in words)
    owner = [i for i, w in enumerate(words) for _ in w[2]]          # 舊字串每個字屬於哪個詞
    res = [''] * len(words)
    last = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1): res[owner[i1 + k]] += new[j1 + k]
            last = owner[i2 - 1]
        elif tag == 'replace':
            n_old = i2 - i1
            for k in range(j2 - j1): res[owner[i1 + min(n_old - 1, k * n_old // (j2 - j1))]] += new[j1 + k]
            last = owner[i2 - 1]
        elif tag == 'insert':
            tgt = owner[i1 - 1] if i1 > 0 else (owner[0] if owner else 0)
            res[tgt] += new[j1:j2]
        elif tag == 'delete':
            last = owner[i2 - 1]
    if not owner and words: res[0] = new                            # 原本整句都是空字串
    return res


def typed(words, txt):
    """整句改字：每個變了的詞，哪幾個字是使用者打的 → {第幾個詞: True｜[[起, 迄], …]}（同一個詞裡沒改的字，產字幕時照舊轉）"""
    out = {}
    for k, (w, t) in enumerate(zip(words, txt)):
        if t == w[2]: continue
        R = [[j1, j2] for tag, _, _, j1, j2 in difflib.SequenceMatcher(None, w[2], t, autojunk=False).get_opcodes() if tag in ('replace', 'insert')]
        if R: out[k] = True if R == [[0, len(t)]] else R
    return out


def put_back(seg, x):
    """復原一段：字、詞跟「手動改過」的記號一起換回（舊版存的紀錄沒有 old_k：記號留著，字對不上的自然不算）"""
    seg['w'] = x['old_w']; seg['t'] = x['old_t']
    if 'old_k' in x:
        if x['old_k']: seg['kept'] = x['old_k']
        else: seg.pop('kept', None)


def was(i, g): return {'i': i, 's': g['s'], 'old_w': [list(w) for w in g['w']], 'old_t': g.get('t', ''), 'old_k': g.get('kept')}


req = common.load_json(opt('--file'))
hist = common.load_json(HIST) if os.path.exists(HIST) else []

if req.get('op') == 'undo':
    if not hist: out({'error': common.msg('ex.203')})
    h = hist.pop()
    if h.get('batch'):                                   # 外包校對整批套用（core/caption_proof.py，proof1）：好幾位講者算一筆；還原後內容跟備份相同就整檔換回備份（逐位元相同）
        out_segs = []
        for g in h['batch']:
            p = tpath(g['speaker']); segs = common.load_json(p)
            used = set()
            for x in g['segs']:
                i = find_seg(segs, float(x['s']), x.get('i'), used, x.get('old_w')); used.add(i)
                if i is None: out({'error': common.msg('ex.204')})
                put_back(segs[i], x); out_segs.append({'speaker': g['speaker'], 's': x['s'], 'w': x['old_w'], 'text': x['old_t']})
            b = (h.get('bak') or {}).get(g['speaker'])
            if b and os.path.exists(b) and common.load_json(b) == segs: shutil.copyfile(b, p)
            else: common.save_json(p, segs, ensure_ascii=False)
        for f, b in (h.get('aux') or {}).items():          # 手動斷點／手動時間被移過（R6）→ 換回備份
            if b and os.path.exists(b): shutil.copyfile(b, f)
        common.save_json(HIST, hist, ensure_ascii=False)
        out({'ok': True, 'undo': True, 'proof': h.get('proof'), 'n': h.get('n', 0), 'speaker': h['speaker'], 's': h['s'], 'text': h['old_t'], 'w': h['old_w'], 'count': len(hist), 'segs': out_segs})
    p = tpath(h['speaker']); segs = common.load_json(p)
    L = h.get('segs') or [{k: h[k] for k in ('s', 'old_w', 'old_t', 'old_k') if k in h}]     # cue 改字可能一次動好幾個 ASR 段
    used = set()
    for x in L:
        i = find_seg(segs, float(x['s']), x.get('i'), used, x.get('old_w'))
        if i is None: out({'error': common.msg('ex.204')})
        used.add(i); put_back(segs[i], x)
    common.save_json(p, segs, ensure_ascii=False)
    common.save_json(HIST, hist, ensure_ascii=False)
    out({'ok': True, 'undo': True, 'speaker': h['speaker'], 's': h['s'], 'text': ''.join(w[2] for w in h['old_w']), 'w': h['old_w'], 'count': len(hist),
         'segs': [{'s': x['s'], 'w': x['old_w'], 'text': x['old_t']} for x in L]})

sp = str(req.get('speaker') or ''); new = str(req.get('text') or '').replace('\n', '').replace('\r', '')
p = tpath(sp)
if not sp or not os.path.exists(p): out({'error': common.msg('ex.205') % sp})
segs = common.load_json(p)
orig = os.path.join(T, 'transcript_%s.orig.json' % sp)

if req.get('op') == 'cue':
    toks = req.get('toks') or []
    if not toks: out({'error': common.msg('ex.206')})
    at = {}                                              # 起點毫秒 → 所有 (段,詞)；同起點／重疊的 ASR 段會有好幾個候選
    for i, g in enumerate(segs):
        for k, w in enumerate(g.get('w') or []): at.setdefault(int(round(float(w[0]) * 1000)), []).append((i, k))
    strip = lambda x: re.sub(r'[\s，。、；：;,.:]', '', str(x))
    loc = []; taken = set(); prev = None
    for a, b, t in toks:
        m = int(round(float(a) * 1000))
        cand = [h for d in (0, -1, 1, -2, 2) for h in at.get(m + d, []) if h not in taken]
        if not cand: out({'error': common.msg('ex.207')})
        # 候選優先序：字對得上＋跟前一個詞同段 > 字對得上 > 同段 > 第一個（同起點時別把詞對到別段）
        ok = lambda h: strip(segs[h[0]]['w'][h[1]][2]) == strip(t)
        hit = next((h for h in cand if ok(h) and prev is not None and h[0] == prev[0]), None) or next((h for h in cand if ok(h)), None) \
            or next((h for h in cand if prev is not None and h[0] == prev[0]), None) or cand[0]
        loc.append(hit); taken.add(hit); prev = hit
    old = [str(t) for _, _, t in toks]
    if ''.join(old) == new: out({'ok': True, 'speaker': sp, 'same': True, 'count': len(hist), 'segs': []})
    res = realign([[0, 0, t] for t in old], new)
    if not os.path.exists(orig): shutil.copyfile(p, orig)
    touched = sorted({i for i, _ in loc})
    hist.append({'speaker': sp, 's': segs[touched[0]]['s'], 'old_w': [list(w) for w in segs[touched[0]]['w']], 'old_t': segs[touched[0]].get('t', ''),
                 'segs': [was(i, segs[i]) for i in touched]}); hist = hist[-200:]
    kept = {i: common.kept_words(segs[i]) for i in touched}   # 使用者改過的字原樣保留（重產字幕不再轉換）；r＝畫面上看到、改完的字，整個詞都算
    for (i, k), o, r in zip(loc, old, res):
        if r == o: continue
        w = segs[i]['w'][k]; m = re.match(r'^(\s*)(.*?)([，。、；：;,.:]*)$', str(w[2]), re.S)
        segs[i]['w'][k] = [w[0], w[1], m.group(1) + r + m.group(3)]; kept[i][k] = True
    for i in touched: segs[i]['t'] = ''.join(w[2] for w in segs[i]['w']); common.set_kept(segs[i], kept[i])
    common.save_json(p, segs, ensure_ascii=False)
    common.save_json(HIST, hist, ensure_ascii=False)
    out({'ok': True, 'speaker': sp, 'text': new, 'res': res, 'count': len(hist), 'segs': [{'s': segs[i]['s'], 'w': segs[i]['w'], 'text': segs[i]['t']} for i in touched]})

i = find_seg(segs, float(req.get('s', -1)))
if i is None: out({'error': common.msg('ex.208')})
words = segs[i].get('w') or []
if not words: out({'error': common.msg('ex.209')})
if ''.join(w[2] for w in words) == new: out({'ok': True, 'speaker': sp, 's': segs[i]['s'], 'text': new, 'count': len(hist), 'same': True})
if not os.path.exists(orig): shutil.copyfile(p, orig)
hist.append(dict(was(i, segs[i]), speaker=sp)); hist = hist[-200:]
txt = realign(words, new); kept = common.kept_words(segs[i])
now = typed(words, txt); kept = {k: True if k in kept and txt[k] != words[k][2] else m for k, m in {**now, **kept}.items()}   # 同一個詞以前也改過＝整個詞都算使用者的
segs[i]['w'] = [[w[0], w[1], t] for w, t in zip(words, txt)]
segs[i]['t'] = new; common.set_kept(segs[i], kept)
common.save_json(p, segs, ensure_ascii=False)
common.save_json(HIST, hist, ensure_ascii=False)
out({'ok': True, 'speaker': sp, 's': segs[i]['s'], 'text': new, 'w': segs[i]['w'], 'count': len(hist)})
