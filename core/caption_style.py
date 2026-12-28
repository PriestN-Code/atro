"""字幕樣式與一行斷句（2026-11-08 作者）：訪談長片與短片共用。樣式表在 core/caption_styles.json（前端 desktop/tlshared.js 讀同一份）。
一行為主（split_line）：每行最多 max_u 個「字寬單位」（中日文／全形＝1、英數半形＝units.ascii≈0.55，實測微軟正黑體／PingFang 中文字寬＝1.00 字級），
  超過就切成幾句連續字幕：段數 n＝ceil(總寬/max_u)、目標長＝總寬/n（切完剩下的要能在 n−1 句內放完；多切一句的切點扣 0.5 分）；候選切點評分＝優先度 − 2×|累積寬−目標|/目標，
  優先度：標點或空白之後 3｜中英交界、或下一句開頭是連接詞（但／而且／所以／然後／因為／如果／可是／就／還／也／又／再／並／或）2｜上一字是語尾（的了嗎呢吧啊呀喔哦嘛著過）1｜其他 0；
  標點不放行首、英數詞不拆；切不開（一個超長英文字）才整句交給版面換兩行。
  2026-11-08 作者（split_idx）：，。、；：,.;:？！ 之後強制斷（＜2 字碎片併到前一段）；停頓≥0.25 秒＝3；禁止切點（量詞前後、的了著過們前、動補、疊字、數字＋單位、固定詞中間）＝−4；
  輸出文字去掉 ，。、；：,.;:（strip_punct，？！保留、數字中間的保留）。JS 版 TLSHARED.capSplit 同一套規則（uitest／reeltest 比對範例）。
  split_timed：時間依每句字寬比例分配（不跨講話者：呼叫端每位講者各自切）。
長片版面（talk_metrics）：字級＝preset.fs×talk.scale×(短邊/1080)；行寬＝畫面寬×0.70（橫式）／0.90（直式）；max_u＝floor((行寬−2×描邊−2×底框留白)/字級)
  → 1920×1080／3840×2160 乾淨 17 字、粗體 13、黃字 15、底框 17、細字 18。
長片設定存 <專案>/captions/style.json：{preset, pos:{x,y}（字塊中心，0～1，預設 0.5／0.9）, show（監視器與 MP4 是否帶字幕）, scale（字級倍率，預設 1.0，#15）, base（切到 YouTube CC 前的樣式，「目前的字幕」切回用）}。
  scale 乘在字級／描邊／底框留白上，max_u（一行字數）跟著重算；preset 可帶自己的 box_alpha／box_pad（youtube_cc）。
CLI：python -I core/caption_style.py --project <專案> [--set '{"preset":"bold","pos":{"x":0.5,"y":0.85},"show":true}'] [--ass] [--cues]
  --tr-todo：印 {ok,total,done,todo:[{h,t}]}（翻譯英文內容，C4；快取 captions/captions_tr.json，開關＝style.json tr）
  --ass：照 captions/captions_cues.json 重寫 captions/captions.ass（節目時間，含片頭 intro_s）與 captions_src.ass（錄音機時間，原始影片模式用）
  最後一行 JSON {ok, style, max_u, res, intro, ass, src, n, cues?}"""
import json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_T = None


def table():
    global _T
    if _T is None:
        with open(os.path.join(HERE, 'caption_styles.json'), encoding='utf-8') as f: _T = json.load(f)
    return _T


def preset(name):
    P = table()['presets']; return P.get(name) or P['clean']


# ---------- 一行斷句（JS：tlshared.js capSplit，規則逐行相同） ----------
# 2026-11-08 作者：字幕與逐字稿不顯示 ，。、；：,.;:（？！保留）；逗點／頓號／分號／冒號／句號（與？！）之後一定斷（＜2 字的碎片併到前一段）；不斷在詞中間
PUNCT = '，。、！？；：,.!?;:…」』）)》'
BRK = '，。、；：,.;:！？!?'                          # 這些字之後強制斷句
DROP = re.compile(r'[，。、；：;]|(?<![0-9])[,.:]|[,.:](?![0-9])')   # 不顯示的標點（數字中間的 3.5／10:30／1,000 保留）
START = ('但是', '而且', '所以', '然後', '因為', '如果', '可是', '不過', '還有', '就是', '或是', '其實', '但', '就', '還', '也', '又', '再', '並', '或')
END = '的了嗎呢吧啊呀喔哦嘛著過'
NOSTART = '的了著過們'                                 # 不放在下一句開頭（我的｜書 ×）
FREE = ('了解', '了不起', '的確', '到底', '到時', '完全')  # 上面規則的例外詞
NUM = '一二三四五六七八九十兩幾半百千萬億零0123456789'
DEM = '這那每哪某'
MEAS = '個位隻條張本件次種些點天年月分秒塊元台部場家間句篇份把歲倍度號樓週周段首輛杯碗頓趟遍'
UNIT = MEAS + '公萬千百億%'
COMP = ('到', '完', '掉', '住', '懂', '見', '起來', '出來', '下來', '上來', '回來', '過來', '進來', '下去', '出去', '上去', '回去')   # 動補（看｜到 ×）
FIX = ('為什麼', '什麼', '怎麼', '怎麼樣', '這樣', '那樣', '這個', '那個', '這些', '那些', '因為', '所以', '但是', '然後', '如果', '可以', '覺得', '知道', '就是', '其實', '我們', '你們', '他們', '大家',
       '真的', '非常', '時候', '一樣', '一下', '一起', '已經', '應該', '自己', '沒有', '現在', '今天', '明天', '昨天', '喜歡', '需要', '事情', '東西', '問題', '不是', '不會', '不要', '還是', '或是',
       '而且', '可是', '不過', '還有', '一定', '可能', '開始', '最後', '比較', '特別', '一直', '看到', '聽到', '想到', '找到', '做完', '出來', '起來', '下來', '回來', '過來', '進來')   # 固定詞：逐字切（沒有詞界）時不拆
PAUSE = 0.25                                           # 詞間靜音 ≥ 0.25 秒＝語氣停頓，好切點
BAD = -4                                               # 禁止切點：只有別無選擇才用
_TOK = re.compile(r"[A-Za-z0-9_'\u2019$\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f.%#@&+\-/:]+|\s+|.", re.S)
# asrlang（2026-12-02）：英文／日文斷行。看整段文字決定規則（JS：tlshared.js capMode 同一份）：沒有任何中日韓字＝en（按單字）；假名夠多＝ja（CJK 寬度、不套中文疊字／動補規則）；其餘＝zh（原規則不動）
BRK_EN = '.;:!?'                                       # 英文只有句尾／分號冒號一定斷；逗號只是好切點
EN_NOEND = ('a', 'an', 'the', 'to', 'of', 'in', 'on', 'at', 'for', 'with', 'and', 'or', 'but', 'my', 'your', 'his', 'her', 'its', 'our', 'their', 'is', 'are', 'was', 'be', 'i', 'very', 'from', 'by', 'as')   # 不放行尾
EN_BEFORE = ('and', 'but', 'or', 'so', 'because', 'which', 'that', 'who', 'when', 'where', 'while', 'if', 'then', 'with', 'for', 'to', 'of', 'in', 'on', 'at', 'from', 'about', 'like', 'than')                    # 從這些字前面切比較順
JA_NOSTART = 'ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶー々ゝゞ'
JA_PART = 'はがをにでとへもの'                           # 助詞不放行首
JA_START = ('でも', 'しかし', 'そして', 'だから', 'また', 'それで', 'ところで', 'じゃあ', 'あと')


def _kata(c): return 'ァ' <= c <= 'ヺ' or c == 'ー'


def _hira(c): return 'ぁ' <= c <= 'ゟ'


def _han(c): return '㐀' <= c <= '鿿' or c == '々'


def split_mode(s):
    s = str(s); wide = [c for c in s if ('぀' <= c <= 'ヿ') or ('㐀' <= c <= '鿿') or ('가' <= c <= '힯') or ('㄀' <= c <= 'ㄯ')]
    if not wide: return 'en' if re.search(r'[A-Za-zÀ-ɏ]', s) else 'zh'
    kana = sum(1 for c in wide if '぀' <= c <= 'ヿ')
    return 'ja' if kana >= 2 and kana >= 0.2 * len(wide) else 'zh'


def ja_regroup(words):
    """日文：辨識引擎的片段（半個詞）併成 ICU 日文詞（Node 的 Intl.Segmenter，跟監視器同一套）。words＝[(起, 迄, 字)]；沒有 node＝原樣回傳。"""
    import json, shutil, subprocess
    ch = []
    for a, b, w in words:
        w = w.strip(); n = len(w)
        ch += [(a + (b - a) * i / n, a + (b - a) * (i + 1) / n, c) for i, c in enumerate(w)]
    exe = os.environ.get('EDITDESK_NODE') or shutil.which('node')
    if not exe or not ch: return words
    js = "let d='';process.stdin.setEncoding('utf8');process.stdin.on('data',c=>d+=c).on('end',()=>process.stdout.write(JSON.stringify([...new Intl.Segmenter('ja',{granularity:'word'}).segment(JSON.parse(d))].map(x=>[...x.segment].length))));"
    try:
        r = subprocess.run([exe, '-e', js], input=json.dumps(''.join(c[2] for c in ch), ensure_ascii=False), capture_output=True, text=True, encoding='utf-8', timeout=120, env=dict(os.environ, ELECTRON_RUN_AS_NODE='1'), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        sizes = json.loads(r.stdout); assert sum(sizes) == len(ch)
    except Exception: return words
    out, k = [], 0
    for n in sizes:
        g = ch[k:k + n]; k += n; t = ''.join(c[2] for c in g)
        if out and not any(c.isalnum() for c in t): out[-1] = (out[-1][0], g[-1][1], out[-1][2] + t)     # 標點跟著前一個詞
        else: out.append((g[0][0], g[-1][1], t))
    return out


def _word(s, last):
    w = str(s).split()
    return re.sub(r"^[^A-Za-z0-9']+|[^A-Za-z0-9']+$", '', w[-1 if last else 0]).lower() if w else ''


def _bad_ja(L, R, chars):
    a, b = L[-1], R[0]
    if b in JA_NOSTART or a in 'っッ': return True
    if R.startswith(('たち', 'さん', 'ちゃん', 'ます', 'ませ', 'まし')) or L.endswith(('この', 'その', 'あの', 'どの')) or (a == 'ま' and R.startswith('せん')): return True   # 接尾詞不放行首、連體詞不放行尾
    if b in JA_PART and a not in PUNCT: return True
    if chars:                                          # 逐字切（沒有詞界）：片假名詞、漢字詞、送り仮名中間不切
        if _kata(a) and _kata(b): return True
        if _han(a) and (_han(b) or _hira(b)): return True
    return False


def unit(ch):
    return table()['units']['cjk'] if ord(ch) >= 0x2E80 else table()['units']['ascii']


def units(s): return sum(unit(c) for c in str(s))


def strip_punct(s): return DROP.sub('', str(s))


def _asc(tok): return not tok.isspace() and all(ord(c) < 0x2E80 for c in tok)


def _cjk(c): return ord(c) >= 0x2E80 and c not in PUNCT


def _bad(L, R, mode=None, chars=False):
    """切在 L｜R 之間會斷在詞中間？（L＝前面整段，R＝後面整段）mode＝split_mode（不給就看 L＋R）。"""
    if not L or not R: return False
    if (mode or split_mode(L + R)) == 'ja': return _bad_ja(L, R, chars)
    a, b = L[-1], R[0]
    if R.startswith(FREE): return False
    if b in NOSTART: return True
    if (a in NUM or a in DEM) and b in MEAS: return True                       # 一｜個、這｜本
    if a in NUM and b in NUM: return True                                      # 三｜百
    if '0' <= a <= '9' and b in UNIT: return True                                  # 5｜公里
    if a in MEAS and len(L) >= 2 and (L[-2] in NUM or L[-2] in DEM) and not R.startswith(START): return True   # 一個｜人（十幾歲｜就 可以）
    if _cjk(a) and _cjk(b) and a == b: return True                            # 疊字 AA
    if len(L) >= 2 and len(R) >= 2 and L[-2:] == R[:2] and _cjk(a): return True   # ABAB
    if _cjk(a) and R.startswith(COMP): return True                             # 動補
    for w in FIX:                                                              # 固定詞跨在切點上（為什｜麼）
        for k in range(1, len(w)):
            if L.endswith(w[:k]) and R.startswith(w[k:]): return True
    return False


def _uw(t): return units(strip_punct(t))      # 不顯示的標點不佔字寬


def split_groups(toks, max_u, gaps=None, mode=None):
    """toks（字或詞）→ 每句的 [起, 迄) 索引；gaps[i]＝toks[i] 前面的靜音秒（有詞時間才有）。"""
    res = []; base = 0; toks = list(toks); mode = mode or split_mode(''.join(toks))
    chars = mode == 'ja' and all(len(t.strip()) <= 1 or _asc(t) for t in toks)
    while toks:
        tot = sum(_uw(t) for t in toks)
        if tot <= max_u + 1e-9 or len(toks) < 2: res.append((base, base + len(toks))); break
        n = math.ceil(tot / max_u - 1e-9); target = tot / n
        best = None; loose = None; acc = 0.0; L = ''
        for i in range(1, len(toks)):
            acc += _uw(toks[i - 1]); L += toks[i - 1]
            if acc > max_u + 1e-9: break
            a, b = toks[i - 1], toks[i]
            if b[0] in PUNCT: continue
            R = ''.join(toks[i:i + 3])
            if mode == 'en':                           # 只在單字之間切（詞前後有空白）
                if not (a[-1:].isspace() or b[:1].isspace()): continue
                prev, nxt = _word(L, True), _word(''.join(toks[i:i + 4]), False)
                if L.rstrip()[-1:] in PUNCT: pr = 3
                elif gaps and gaps[base + i] is not None and gaps[base + i] >= PAUSE: pr = 3
                elif prev in EN_NOEND: pr = -1
                elif nxt in EN_BEFORE: pr = 2
                else: pr = 1
            elif _bad(L.strip(), R.strip(), mode, chars): pr = BAD
            elif a[-1] in PUNCT or a.isspace(): pr = 3
            elif gaps and gaps[base + i] is not None and gaps[base + i] >= PAUSE: pr = 3
            elif _asc(a) != _asc(b) and not b.isspace(): pr = 2
            elif R.startswith(JA_START if mode == 'ja' else START): pr = 2
            elif a[-1] in (JA_PART + 'てね' if mode == 'ja' else END): pr = 1
            else: pr = 0
            sc = pr - 2.0 * abs(acc - target) / target
            if loose is None or sc > loose[0] + 1e-9: loose = (sc, i)
            if tot - acc <= (n - 1) * max_u + 1e-9 and (best is None or sc > best[0] + 1e-9): best = (sc, i)
        if loose and (best is None or loose[0] - 0.5 > best[0] + 1e-9): best = loose   # 多切一句（−0.5）換到好切點
        if best is None: res.append((base, base + len(toks))); break
        i = best[1]; res.append((base, base + i)); toks = toks[i:]; base += i
        while toks and toks[0].isspace(): toks = toks[1:]; base += 1
    return res


def _shown(toks): return len(re.sub(r'\s', '', strip_punct(''.join(toks))))


def split_idx(toks, max_u, gaps=None):
    """完整一行斷句（索引版）：先在 BRK 標點後強制斷開（顯示不到 2 字的碎片併到前一段，沒有前一段就併到後一段），每段再用 split_groups 依字寬切。"""
    toks = list(toks); ps = []; s0 = 0; mode = split_mode(''.join(toks)); brk = BRK_EN if mode == 'en' else BRK
    for i, t in enumerate(toks):
        e = t.rstrip()
        if e and e[-1] in brk and i + 1 < len(toks) and not (mode == 'en' and not (t[-1:].isspace() or toks[i + 1][:1].isspace())): ps.append([s0, i + 1]); s0 = i + 1
    if s0 < len(toks): ps.append([s0, len(toks)])
    k = 0
    while len(ps) > 1 and k < len(ps):
        if _shown(toks[ps[k][0]:ps[k][1]]) < 2:
            if k > 0: ps[k - 1][1] = ps[k][1]; del ps[k]; k -= 1
            else: ps[1][0] = ps[0][0]; del ps[0]
            k = max(k, 0); continue
        k += 1
    res = []
    for a, b in ps:
        for x, y in split_groups(toks[a:b], max_u, list(gaps[a:b]) if gaps else None, mode): res.append((a + x, a + y))
    return res


# ---------- 英文／日文訪談長片斷句（2026-12-03 subdecb，檢查報告 B5）----------
# 中文那套是「邊收字邊切」：收到時長上限就先送出前面幾行，英文與日文會切得很碎。這兩種語言改成先收完整句（lang_hard 決定哪裡一定斷），
# 再整句一起排行（split_lang：動態規劃挑切點，每行不超過 max_u、不超過 max_dur 秒，偏好標點／停頓／詞組邊界）。中文不走這裡。
EN_TITLE = ('mr', 'mrs', 'ms', 'dr', 'mister', 'miss', 'st', 'prof', 'sir', 'lady')
EN_HOLD = ('i', 'we', 'you', 'he', 'she', 'they', 'it', 'have', 'has', 'had', 'will', 'would', 'can', 'could', 'not', 'just', 'so', 'how', 'what', 'about', 'than', 'this', 'that', 'these', 'those', 'been', 'being', 'who', 'no', 'more', 'some', 'any',
           "i'm", "i've", "we're", "we've", "it's", "that's", "don't", "didn't")   # 放行尾不順（不是絕對不行）
HARD_GAP = {'en': 1.0, 'ja': 0.8}                      # 停頓超過就一定斷
JA_SEG_MIN = 8                                         # 日文對齊字不帶標點：辨識的句界（原本的、。處）累積夠長就是斷點
JA_HEAD = ('そして', 'そこで', 'それ', 'でも', 'しかし', 'だから', 'また', 'ところ', 'じゃあ', 'あと', 'この', 'その', 'あの', 'どの', 'これ', 'あれ', 'どれ', 'ここ', 'そこ', 'どこ', 'もう', 'まだ', 'もし', 'もちろん', 'ちょうど', 'すぐ', 'やはり', 'やっぱり', 'いつも', 'いつ', 'そんな', 'こんな', 'どんな', 'ほとんど', 'とても', 'ずっと', 'ぜひ', 'みなさん', 'そう', 'こう', 'どう', 'いろいろ', 'たくさん', 'ちょっと', 'なぜ', 'いずれ', 'あまり', 'すっかり', 'ゆっくり', 'はっきり', 'わざわざ', 'おすすめ', 'おそらく', 'ある日')   # 平假名開頭但自成一個詞組：可以放行首


def _en_end(t):
    """這個詞是句尾嗎（.?!，不含 Mr. 這類稱謂與單一大寫縮寫）"""
    s = (t.split() or [''])[-1].rstrip('"\'\u201d\u2019)')      # t 可能是整串累積文字：只看最後一個詞
    if s[-1:] not in '.?!' or not s[-1:]: return False
    if s.endswith('.'):
        w = s[:-1].lstrip('"\'\u201c(').lower()
        if w in EN_TITLE or (len(w) == 1 and w != 'i') or '.' in w: return False
    return True


def lang_hard(mode, cur, nxt, gap, new_seg):
    """cur（目前收到的字串）之後、nxt（下一個詞）之前一定要斷嗎。new_seg＝下一個詞開始新的辨識句段。"""
    if gap >= HARD_GAP[mode]: return True
    if mode == 'en': return _en_end(cur) and nxt[:1].isspace()
    s = cur.rstrip()
    if s[-1:] in '。？！?!': return True
    return new_seg and len(s) >= JA_SEG_MIN and not _ja_attach(nxt)


def _ja_attach(t):
    """這個日文詞要黏在前一個詞後面嗎（助詞、助動詞、語尾：整個是平假名而且不是常見的詞組開頭）"""
    t = t.strip()
    if not t: return False
    if t[0] in JA_NOSTART: return True
    return all(_hira(c) or c == 'ー' for c in t) and not t.startswith(JA_HEAD)


def _cut_cost(mode, L, R, prev, nxt, gap, seg):
    """切在 prev｜nxt 之間的代價（越低越適合斷）"""
    c = 0.0
    if gap >= 0.5: c -= 3.0
    elif gap >= PAUSE: c -= 1.5
    if mode == 'en':
        p, n = prev.strip(), nxt.strip(); pw, nw = _word(p, True), _word(n, False)
        if p[-1:] in ',;:.?!\u2014': c -= 4.0
        else:
            if pw in EN_TITLE: c += 12
            elif pw in EN_NOEND: c += 7
            elif pw in EN_HOLD: c += 2.5
            if p[:1].isupper() and n[:1].isupper() and pw != 'i' and nw != 'i': c += 5          # 專有名詞不拆
            if p[-1:].isdigit() and nw.isalpha(): c += 6                                       # 15｜years
            if nw in ('out', 'up', 'off', 'down') and pw.endswith(('ing', 'ed')): c += 3         # starting｜out
        if nw in EN_BEFORE: c -= 2.0
        return c
    if seg: c -= 4.0
    a, b = prev.rstrip()[-1:], nxt.lstrip()[:1]
    if prev.rstrip()[-1:] in PUNCT: return c - 4.0
    if _ja_attach(nxt): c += 9
    elif _bad_ja(L, R, False): c += 9
    if _han(a) and _han(b) and not seg: c += 12 if len(nxt.strip()) == 1 and nxt.strip() in '人者的性化家員中上下内外後側用式型感力' else 6   # 西洋｜人
    if a == 'い' and _han(b) and len(nxt.strip()) == 1: c += 8                          # 長い｜間
    if _kata(a) and _kata(b): c += 10
    if _han(a) and _hira(b) and not nxt.strip().startswith(JA_HEAD): c += 6      # 送り仮名中間
    if prev.rstrip().endswith(('は', 'が', 'を', 'に', 'で', 'と', 'も', 'て', 'ば', 'ら', 'ど', 'ね', 'よ', 'から', 'まで', 'ので')): c -= 2.0
    elif a == 'の' or a == 'な': c += 1.5
    return c


def split_lang(mode, toks, starts, ends, max_u, max_dur, segs=None):
    """一整句（英文按單字、日文按詞）→ 每行 [起, 迄)。segs[i]＝toks[i] 是辨識句段開頭。單一超長詞自成一行。"""
    n = len(toks)
    if n < 2: return [(0, n)] if n else []
    cut = [0.0] * (n + 1)
    for j in range(1, n):
        cut[j] = _cut_cost(mode, ''.join(toks[max(0, j - 8):j]).strip(), ''.join(toks[j:j + 4]).strip(), toks[j - 1], toks[j], starts[j] - ends[j - 1], bool(segs and segs[j]))
    best = [0.0] + [None] * n; back = [0] * (n + 1)
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            w = _uw(''.join(toks[i:j]).strip()); d = ends[j - 1] - starts[i]
            if j - i > 1 and (w > max_u + 1e-9 or d > max_dur): break
            r = min(1.0, w / max_u)
            c = 8.0 + 8.0 * (1 - r) ** 2                  # 每多一行有固定代價；各行長度盡量平均
            if r < 0.3: c += 5.0 * (0.3 - r) / 0.3        # 只有兩三個詞的碎行
            if d < 1.0: c += 2.0 * (1.0 - d)
            tot = best[i] + c + (cut[j] if j < n else 0.0)
            if best[j] is None or tot < best[j] - 1e-9: best[j] = tot; back[j] = i
    res = []; j = n
    while j > 0: res.append((back[j], j)); j = back[j]
    return res[::-1]


def split_line(text, max_u, words=None, gaps=None):
    """words＝語音辨識的詞（長片逐字稿詞級時間，中文多半是 1～3 字的詞）：給了就只在詞界切（同一個詞不拆）；沒給（短片手打／語音字幕文字）逐字。
    回每句文字（已去掉不顯示的標點）。"""
    text = str(text or '').strip()
    toks = [w for w in (words or []) if w] if words else _TOK.findall(text)
    if max_u <= 0: return [strip_punct(text).strip()] if strip_punct(text).strip() else []
    out = [strip_punct(''.join(toks[a:b])).strip() for a, b in split_idx(toks, max_u, gaps)]
    return [o for o in out if o]


def split_timed(text, t0, t1, max_u, words=None):
    ps = split_line(text, max_u, words)
    if len(ps) <= 1: return [(ps[0] if ps else strip_punct(text).strip(), t0, t1)]
    us = [max(0.5, units(p)) for p in ps]; tot = sum(us); res = []; cum = 0.0
    for p, u in zip(ps, us):
        a = t0 + (t1 - t0) * cum / tot; cum += u; b = t0 + (t1 - t0) * cum / tot
        res.append((p, round(a, 3), round(b, 3)))
    return res


# ---------- 長片 ----------
def talk_metrics(name, W, H, scale=1.0):
    T = table(); P = preset(name); k = T['talk']['scale'] * min(W, H) / 1080.0 * float(scale or 1.0); bp = P.get('box_pad') or T['box_pad']
    fs = int(round(P['fs'] * k)); stroke = int(round(P['stroke'] * k)); padx = int(round(bp[0] * k)) if P['box'] else 0
    pady = int(round(bp[1] * k)) if P['box'] else 0
    width = W * (T['talk']['width_landscape'] if W >= H else T['talk']['width_portrait'])
    max_u = max(4, int((width - 2 * stroke - 2 * padx) // fs))
    return {'fs': fs, 'stroke': stroke, 'padx': padx, 'pady': pady, 'width': width, 'max_u': max_u, 'k': k}


def cue_box(lines, M):
    """字塊寬高（輸出 px；同 preview.html capCueNow）：寬＝最長行字寬×字級＋描邊＋底框留白，高＝行數×1.34 字級＋行距＋描邊＋底框留白。"""
    n = max(1, len(lines)); fs = M['fs']
    return ((max([units(l) for l in lines] or [0]) * fs + 2 * M['stroke'] + 2 * M['padx']) * 1.06, (n * fs * 1.34 + (n - 1) * fs * 0.22 + 2 * M['stroke'] + 2 * M['pady']) * 1.08)   # ×1.06／1.08：libass 實測字寬約 1.04 字級、底框比估計高（2026-11-11 實測各樣式×倍率）


def safe_pos(x, y, w, h, W, H):
    """字塊中心 (x, y)（px）夾進安全框（talk.safe＝畫面 90%，四邊各留 5%；JS 同 capCueNow）（#15 補，2026-11-11 作者）。"""
    m = (1 - table()['talk'].get('safe', 0.9)) / 2; x0, x1, y0, y1 = W * m, W * (1 - m), H * m, H * (1 - m)
    x = min(max(x, x0 + w / 2), x1 - w / 2) if w < x1 - x0 else W / 2
    y = min(max(y, y0 + h / 2), y1 - h / 2) if h < y1 - y0 else H / 2
    return round(x, 1), round(y, 1)


def style_path(proj): return os.path.join(proj, 'captions', 'style.json')


def load_style(proj):
    T = table(); st = {'preset': 'clean', 'pos': dict(T['talk']['pos']), 'show': True, 'scale': 1.0, 'base': None}
    try:
        with open(style_path(proj), encoding='utf-8') as f: d = json.load(f)
        if isinstance(d, dict): st.update({k: d[k] for k in ('preset', 'pos', 'show', 'scale', 'base', 'font', 'tr') if k in d})
    except Exception: pass
    if st['preset'] not in T['presets']: st['preset'] = 'clean'
    p = st['pos'] if isinstance(st['pos'], dict) else {}
    try: st['pos'] = {'x': round(min(1.0, max(0.0, float(p.get('x', 0.5)))), 4), 'y': round(min(1.0, max(0.0, float(p.get('y', 0.9)))), 4)}
    except Exception: st['pos'] = dict(T['talk']['pos'])
    st['show'] = st['show'] is not False
    try: st['scale'] = round(min(2.0, max(0.5, float(st['scale']))), 3)
    except Exception: st['scale'] = 1.0
    if st['base'] not in T['presets'] or st['base'] == 'youtube_cc': st['base'] = None
    if st.get('tr') is not True: st.pop('tr', None)   # 翻譯英文內容開關（C4）：只有 True 才帶這個欄位；關＝沒有
    if not (isinstance(st.get('font'), str) and st['font']): st.pop('font', None)   # 字體＝內建字體 id；沒選（或空）＝不帶這個欄位＝系統預設
    return st


def save_style(proj, st):
    os.makedirs(os.path.dirname(style_path(proj)), exist_ok=True)
    tmp = '%s.%d.tmp' % (style_path(proj), os.getpid())   # subfix：同 write_text，暫存檔名帶 pid（兩個行程同時存樣式不互搶）
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, style_path(proj))


_F = None


def fonts_dir():
    """內建字體資料夾（開發＝runtime/fonts；安裝版＝Resources/fonts，由環境變數 EDITDESK_FONTS 指到）。不存在＝''（呼叫端退回系統預設、不報錯）。字卡功能重用。"""
    for d in (os.environ.get('EDITDESK_FONTS'), os.path.join(os.path.dirname(HERE), 'runtime', 'fonts')):   # 安裝版：main.js 設 EDITDESK_FONTS＝Resources/fonts（不重複複製進使用者的 workspace）；開發／分區＝repo 的 runtime/fonts
        if d and os.path.isdir(d): return d
    return ''


_FA = None


def fonts(subtitle_only=False):
    """core/fonts.json 的字體清單，只留檔案真的在 fonts_dir() 裡的；subtitle_only＝只要字幕選單用的。字體資料夾沒放＝[]。"""
    global _F
    if _F is None:
        try:
            with open(os.path.join(HERE, 'fonts.json'), encoding='utf-8') as f: _F = json.load(f).get('fonts') or []
        except Exception: _F = []
    d = fonts_dir()
    return [y for y in (_locate(x, d) for x in _F if d and (x.get('subtitle') or not subtitle_only)) if y] + [x for x in fonts_user() if x.get('subtitle') or not subtitle_only]


def _locate(x, d):
    """cardb1 下載制字型（fonts.json dl）：runtime/fonts 有檔就用；沒有看下載資料夾（model_dl.models_root()/<項目 dir>/），回的項目 file＝完整路徑、dl_root＝資料夾。= desktop/main.js fontLocate"""
    if os.path.isfile(os.path.join(d, x['file'])): return x
    if not x.get('dl'): return None
    try:
        import model_dl
        m = model_dl.load_manifest()[x['dl']]
        name = os.path.basename(x['file']); size = [f['size'] for f in m['files'] if f['name'] == name][0]
        p = os.path.join(model_dl.model_dir(x['dl'], {x['dl']: m}), name)
        if os.path.getsize(p) == size: return dict(x, file=p, dl_root=os.path.dirname(p))
    except Exception: pass
    return None


def fonts_user():
    """fx2 #17：使用者在 App 字體下拉「加入字體…」放進 <HOME>/fonts_user/ 的字體（main.js 設 EDITDESK_FONTS_USER；清單＝該資料夾 fonts.json，欄位同 core/fonts.json＋user）。只留檔案真的在的。"""
    d = os.environ.get('EDITDESK_FONTS_USER') or ''
    if not d or not os.path.isdir(d): return []
    try:
        with open(os.path.join(d, 'fonts.json'), encoding='utf-8') as f: L = json.load(f).get('fonts') or []
    except Exception: return []
    return [dict(x, user=True) for x in L if isinstance(x, dict) and x.get('id') and x.get('file') and os.path.isfile(os.path.join(d, x['file']))]


def font_path(e):
    """字體項目 → 檔案完整路徑（內建在 fonts_dir()，使用者加的在 EDITDESK_FONTS_USER）。"""
    return os.path.join((os.environ.get('EDITDESK_FONTS_USER') or '') if e.get('user') else fonts_dir(), e['file'])


def font_entry(fid):
    global _FA
    if _FA is None:
        try:
            with open(os.path.join(HERE, 'fonts.json'), encoding='utf-8') as f: _FA = json.load(f).get('alias') or {}
        except Exception: _FA = {}
    fid = _FA.get(fid, fid)   # 舊 id→新 id（kacha-55）
    for x in fonts():
        if x['id'] == fid: return x
    return None


def font_name(fid=None):
    """ASS Fontname：fid＝內建字體 id 且檔案在 → 該字體 family；否則系統預設（Mac 蘋方／Win 微軟正黑體，跟改版前一樣）。"""
    e = font_entry(fid) if fid else None
    if e: return e['family']
    return 'PingFang TC' if sys.platform == 'darwin' else 'Microsoft JhengHei'


# win87（2026-11-18 缺字後備）：沒有中文字形的字體（fonts.json／fonts_user 的 cjk:false）打中文 → 漢字那幾段改用後備字型。
# CJK_RE＝desktop/tlshared.js CJK_RE 同一份（改一邊要改另一邊）：CJK 部首／符號標點／假名／注音／諺文／圈字／擴充 A／基本漢字／諺文音節／相容漢字／直排標點／全形、擴充 B 以後。
CJK_RE = re.compile('[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u312f\u3130-\u318f\u31a0-\u31bf\u3200-\u33ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef\U00020000-\U0002fa1f]+')


def font_cjk(fid):
    """這套字體有沒有中文：沒選（系統中文字型）／找不到／沒標 cjk＝有；cjk:false＝沒有。"""
    e = font_entry(fid) if fid else None
    return not (e and e.get('cjk') is False)


def font_fallback():
    """後備字型項目：fonts.json fallback_cjk 第一個檔案在的內建字體；都沒有＝None（＝系統中文字型）。"""
    try:
        with open(os.path.join(HERE, 'fonts.json'), encoding='utf-8') as f: L = json.load(f).get('fallback_cjk') or []
    except Exception: L = []
    for i in L:
        e = font_entry(i)
        if e and not e.get('user'): return e
    return None


def fb_runs(text, fid):
    """[(片段, 是否用後備)]：字體有中文＝整段一個；沒有＝漢字段標 True。"""
    text = str(text)
    if font_cjk(fid) or not text: return [(text, False)]
    out, i = [], 0
    for m in CJK_RE.finditer(text):
        if m.start() > i: out.append((text[i:m.start()], False))
        out.append((m.group(0), True)); i = m.end()
    if i < len(text): out.append((text[i:], False))
    return out


def fb_ass(text, fid):
    """ASS 事件文字（已跳脫）裡的漢字段包成 {\fn後備}…{\fn原字體}；字體有中文＝原樣。= monitor.js capAssOne／cardAss（tlshared.js fbAss）"""
    if font_cjk(fid): return text
    fb, fn = font_name_fb(), font_name(fid)
    return CJK_RE.sub(lambda m: '{\\fn%s}%s{\\fn%s}' % (fb, m.group(0), fn), str(text))


def font_name_fb():
    """後備字型的 ASS 名稱（family；沒有內建後備＝系統中文字型）。"""
    e = font_fallback()
    return e['family'] if e else ('PingFang TC' if sys.platform == 'darwin' else 'Microsoft JhengHei')


def fonts_active(ids):
    """這次輸出用到的內建字體 → 給 libass fontsdir 的資料夾（burnsub 起輸出不用 libass；留給測試拿 mpv 比對監視器）。一套＝直接指到 runtime/fonts/<id>/（不複製）；兩套以上＝複製進 <HOME>/fonts_active/（main.js 設 EDITDESK_FONTS_ACTIVE，跟預覽 mpv 用同一個；終端機跑時退回系統暫存），內容剛好等於這些 id。沒有可用字體＝''。"""
    es = []
    for i in ids or []:
        e = font_entry(i) if i else None
        if e and e not in es: es.append(e)
    if any(e.get('cjk') is False for e in es):   # win87：用到沒有中文的字體＝後備字型檔一起放進 fontsdir（fb_ass 的 \fn 才找得到）
        fb = font_fallback()
        if fb and fb not in es: es.append(fb)
    if not es: return ''
    if len(es) == 1: return os.path.dirname(font_path(es[0]))
    import shutil, tempfile
    d = os.environ.get('EDITDESK_FONTS_ACTIVE') or os.path.join(tempfile.gettempdir(), 'editdesk_fonts_active')
    want = {}
    for e in es:
        sd = os.path.dirname(font_path(e))
        for f in ([os.path.basename(e['file'])] if e.get('dl_root') else os.listdir(sd)):
            if os.path.isfile(os.path.join(sd, f)): want[f] = os.path.join(sd, f)
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f not in want and os.path.isfile(os.path.join(d, f)): os.remove(os.path.join(d, f))
    for f, sp in want.items():
        dp = os.path.join(d, f)
        if not (os.path.isfile(dp) and os.path.getsize(dp) == os.path.getsize(sp)): shutil.copyfile(sp, dp)
    return d


def _assc(rgb, a=0): return '&H%02X%02X%02X%02X' % (a, rgb[2], rgb[1], rgb[0])


def _ts(t):
    cs = max(0, int(round(t * 100))); h, r = divmod(cs, 360000); m, r = divmod(r, 6000); s, c = divmod(r, 100)
    return '%d:%02d:%02d.%02d' % (h, m, s, c)


def _esc(t): return str(t).replace('\\', '＼').replace('{', '｛').replace('}', '｝')


def ass_text(cues, W, H, st, tkey=('s', 'e'), offset=0.0):
    """cues＝[{s,e,lines,(r0,r1)}] → 完整 ASS 文字（樣式名＝preset 名，跟短片同名）。"""
    T = table(); name = st['preset']; P = preset(name); M = talk_metrics(name, W, H, st.get('scale', 1.0))
    fsz = int(round(M['fs'] * T['ass_fs']))
    if P['box']: bs, outline, shadow, oc = 3, M['pady'], 0, _assc((0, 0, 0), int(round(255 * (1 - P.get('box_alpha', T['box_alpha'])))))
    else: bs, outline, shadow, oc = 1, round(M['stroke'] * 0.75, 1), (round(max(1, M['stroke'] * 0.35), 1) if M['stroke'] else 0), _assc(tuple(P.get('stroke_fill') or (0, 0, 0)))
    ml = int(round((W - M['width']) / 2))
    out = ['[Script Info]', '; 字幕樣式表 core/caption_styles.json（%s）' % name, 'ScriptType: v4.00+', 'PlayResX: %d' % W, 'PlayResY: %d' % H, 'WrapStyle: 0', 'ScaledBorderAndShadow: yes', '',
           '[V4+ Styles]', 'Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding',
           'Style: %s,%s,%d,%s,%s,%s,%s,%d,0,0,0,100,100,0,0,%d,%s,%s,5,%d,%d,0,1' % (name, font_name(st.get('font')), fsz, _assc(P['fill']), _assc(P['fill']), oc, _assc((0, 0, 0), 0x60), -1 if P['bold'] else 0, bs, outline, shadow, ml, ml),
           '', '[Events]', 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text']
    n = 0
    for a, b, x, y, lines in events(cues, W, H, st, tkey):
        out.append('Dialogue: 0,%s,%s,%s,,0,0,0,,{\\an5\\pos(%s,%s)}%s' % (_ts(a + offset), _ts(b + offset), name, x, y, '\\N'.join(fb_ass(_esc(l), st.get('font')) for l in lines))); n += 1   # win87：沒有中文的字體＝漢字段換後備字型
    return '\n'.join(out) + '\n', n


def events(cues, W, H, st, tkey=('s', 'e')):
    """字幕事件 [(開始, 結束, x, y, lines)]（x／y＝字塊中心 px）：ASS（監視器）與燒字幕 PNG（burn_plan）共用同一份位置。"""
    M = talk_metrics(st['preset'], W, H, st.get('scale', 1.0)); x0 = st['pos']['x'] * W; y0 = st['pos']['y'] * H; out = []
    for c in cues:
        a, b = c.get(tkey[0]), c.get(tkey[1])
        if a is None or b is None or b <= a: continue
        x, y = safe_pos(x0, y0, *cue_box(c['lines'], M), W, H)   # #15 補：每條依自己的字塊大小夾進安全框（放大、手動拖到邊邊都不出框）
        out.append((a, b, x, y, list(c['lines'])))
    return out


# ---------- 燒字幕：Pillow 畫 PNG＋ffmpeg overlay（burnsub 2026-12-02）----------
# Mac／Windows 的 ffmpeg 常沒有 libass（Homebrew 9.0.2、全包版內附的都沒有 ass／subtitles／drawtext）→ 成片燒字幕一律走這條（跟短片 reel_text 一樣靠 Pillow，各平台結果一致）。
# 畫法照 libass 畫 ass_text 那份 ASS 的規則（＝監視器所見；mpv 截圖逐像素比對過，報告 內部開發報告）：
#   \fs＝字級×ass_fs；字型 em＝\fs ÷ asr（(OS/2 winAscent+winDescent)/unitsPerEm）；行高＝win 上緣＋下緣；\an5\pos＝整塊（各行行高相加）中心、每行依字寬置中；
#   描邊＝Outline px（黑）、陰影＝Shadow px 偏移（BackColour 黑、透明 0x60）；底框（BorderStyle 3）＝每行 [字寬×行高] 往外擴 Outline px 的聯集；
#   要粗體但字型本身不夠粗（usWeightClass＋150＜700）＝libass 合成加粗（輪廓每邊加 em/128）。
#   缺字：主字型沒有的字依序找後備（沒有中文的字體：漢字段＝fallback_cjk，同 fb_ass；再來系統中文字型、emoji、符號字型）。
# 時間軸：所有事件的起訖切成區間，每個區間「正在顯示的那幾條」合成一張（全部同一個框＝所有字塊的聯集，偶數對齊）；同內容同一張 PNG（檔名＝內容雜湊，重跑沿用）；
#   空檔＝一張全透明；ffconcat（每張帶 duration）當第二路輸入，overlay 只在字幕框那塊混色。
_SF = {}


def _sfnt(path, index=0):
    """字型檔 → {asr, asc, desc（÷em）, weight, cmap（[(起, 迄)] 排序好的碼位區間）}；讀不到＝None。只讀 head／OS/2／hhea／cmap，不需要 fontTools。"""
    k = (path, index)
    if k in _SF: return _SF[k]
    import struct
    r = None
    try:
        with open(path, 'rb') as fh: data = fh.read()
        off = struct.unpack('>I', data[12 + 4 * index:16 + 4 * index])[0] if data[:4] == b'ttcf' else 0
        T = {}
        for i in range(struct.unpack('>H', data[off + 4:off + 6])[0]):
            tag, _, o, ln = struct.unpack('>4sIII', data[off + 12 + 16 * i:off + 28 + 16 * i]); T[tag] = (o, ln)
        upem = struct.unpack('>H', data[T[b'head'][0] + 18:T[b'head'][0] + 20])[0] or 1000
        if b'OS/2' in T:
            o = T[b'OS/2'][0]; wt = struct.unpack('>H', data[o + 4:o + 6])[0]; wa, wd = struct.unpack('>HH', data[o + 74:o + 78])
        else:
            o = T[b'hhea'][0]; wa, wd = struct.unpack('>hh', data[o + 4:o + 8]); wd = -wd; wt = 400
        if wa + wd <= 0:
            o = T[b'hhea'][0]; wa, wd = struct.unpack('>hh', data[o + 4:o + 8]); wd = -wd
        cm = []
        if b'cmap' in T:
            co = T[b'cmap'][0]; best = None
            for i in range(struct.unpack('>H', data[co + 2:co + 4])[0]):
                pid, eid, so = struct.unpack('>HHI', data[co + 4 + 8 * i:co + 12 + 8 * i]); fmt = struct.unpack('>H', data[co + so:co + so + 2])[0]
                rank = {(3, 10): 0, (0, 4): 1, (0, 6): 1, (3, 1): 2, (0, 3): 3}.get((pid, eid), 9) if fmt in (4, 12) else 99
                if best is None or rank < best[0]: best = (rank, co + so, fmt)
            if best and best[0] < 99:
                so, fmt = best[1], best[2]
                if fmt == 12:
                    for g in range(struct.unpack('>I', data[so + 12:so + 16])[0]):
                        a, b, _ = struct.unpack('>III', data[so + 16 + 12 * g:so + 28 + 12 * g]); cm.append((a, b))
                else:
                    n2 = struct.unpack('>H', data[so + 6:so + 8])[0]; ends = so + 14; starts = ends + n2 + 2; dl = starts + n2; ro = dl + n2
                    for s in range(n2 // 2):
                        e, a = struct.unpack('>H', data[ends + 2 * s:ends + 2 * s + 2])[0], struct.unpack('>H', data[starts + 2 * s:starts + 2 * s + 2])[0]
                        if a == 0xFFFF: continue
                        rof = struct.unpack('>H', data[ro + 2 * s:ro + 2 * s + 2])[0]
                        if rof == 0: cm.append((a, e)); continue
                        d = struct.unpack('>h', data[dl + 2 * s:dl + 2 * s + 2])[0]
                        for c in range(a, e + 1):                              # 有 idRangeOffset：逐字查 glyph id（0＝沒有）
                            p = ro + 2 * s + rof + 2 * (c - a)
                            gid = struct.unpack('>H', data[p:p + 2])[0] if p + 2 <= len(data) else 0
                            if gid and (gid + d) & 0xFFFF: cm.append((c, c))
                cm.sort()
        r = {'asr': (wa + wd) / upem, 'asc': wa / upem, 'desc': wd / upem, 'weight': wt, 'cmap': cm}
    except Exception: r = None
    _SF[k] = r; return r


def _has(info, ch):
    import bisect
    cm = info['cmap'] if info else None
    if not cm: return True                                                     # 讀不到 cmap＝當作有（交給字型自己畫）
    o = ord(ch); i = bisect.bisect_right(cm, (o, 0x10FFFF)) - 1
    return i >= 0 and cm[i][0] <= o <= cm[i][1]


def _sys_faces(bold):
    """系統字型（＝font_name() 沒選字體時 libass 拿到的）→ [(路徑, index)]：第一個＝主字型，其餘＝缺字後備（中文、emoji、符號）。"""
    import glob
    out = []
    if sys.platform == 'darwin':
        from PIL import ImageFont
        want = 'Semibold' if bold else 'Regular'
        for p in sorted(glob.glob('/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc')) + ['/System/Library/Fonts/PingFang.ttc']:
            if not os.path.exists(p): continue
            for i in range(32):
                try: n = ImageFont.truetype(p, 10, index=i).getname()
                except Exception: break
                if n == ('PingFang TC', want): out.append((p, i)); break
            if out: break
        out += [(p, 0) for p in ('/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/Apple Symbols.ttf',   # Apple Color Emoji 只有點陣圖：libass 畫不出來（監視器空白），這裡也不用
                                 '/System/Library/Fonts/Supplemental/Arial Unicode.ttf') if os.path.exists(p)]
    elif os.name == 'nt':
        fd = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
        out = [(os.path.join(fd, f), 0) for f in (['msjhbd.ttc'] if bold else []) + ['msjh.ttc', 'msyh.ttc', 'YuGothM.ttc', 'meiryo.ttc', 'seguiemj.ttf', 'seguisym.ttf', 'malgun.ttf', 'arialuni.ttf'] if os.path.exists(os.path.join(fd, f))]
    else:
        out = [(p, 0) for p in sorted(glob.glob('/usr/share/fonts/**/NotoSansCJK*.tt[cf]', recursive=True))[:1] + sorted(glob.glob('/usr/share/fonts/**/NotoColorEmoji.ttf', recursive=True))[:1]]
    return out


def _face(path, index, fsz, bold):
    """一個字型在 \\fs＝fsz 下的畫法 → dict(font, em, asc, desc（px）, emb（合成加粗每邊 px）)；載不到＝None。
    emoji：libass 只畫輪廓（Windows Segoe UI Emoji＝單色輪廓、Mac Apple Color Emoji 只有點陣圖＝畫不出來），這裡同樣只畫輪廓、不畫彩色。"""
    from PIL import ImageFont
    info = _sfnt(path, index)
    if not info: return None
    em = fsz / max(0.5, info['asr'])
    try: f = ImageFont.truetype(path, em, index=index, layout_engine=ImageFont.Layout.RAQM if _raqm() else ImageFont.Layout.BASIC)
    except Exception: return None
    return {'font': f, 'em': em, 'asc': info['asc'] * em, 'desc': info['desc'] * em, 'info': info, 'emb': em / 128.0 if bold and info['weight'] + 150 < 700 else 0.0}


_RQ = None
import threading
_FTL = threading.RLock()


def _raqm():
    global _RQ
    if _RQ is None:
        try:
            from PIL import features; _RQ = bool(features.check('raqm'))
        except Exception: _RQ = False
    return _RQ


_FC = {}


def _chain(st, fsz):
    """(主字型, 漢字後備或 None, [其他缺字後備])：主字型＝style.font 的內建字體（檔案在才算）否則系統字型（同 font_name）。"""
    P = preset(st['preset']); bold = bool(P['bold']); fid = st.get('font'); k = (fid, bold, fsz)
    if k in _FC: return _FC[k]
    sysf = _sys_faces(bold); e = font_entry(fid) if fid else None
    main = _face(font_path(e), 0, fsz, bold) if e else None
    rest = [x for x in (_face(p, i, fsz, bold) for p, i in sysf) if x]
    if main is None: main, rest = (rest[0], rest[1:]) if rest else (None, [])
    cjk = None
    if e and e.get('cjk') is False:                                           # win87：同 fb_ass，漢字段一律換後備字型
        fb = font_fallback(); cjk = _face(font_path(fb), 0, fsz, bold) if fb else (rest[0] if rest else None)
    _FC[k] = (main, cjk, rest); return _FC[k]


def _runs(text, ch):
    """一行字 → [(片段, face)]：漢字後備（沒中文的字體）→ 主字型 → 依序找有這個字的後備；都沒有＝主字型（畫方框，同 libass 找不到字）。"""
    main, cjk, rest = ch; out = []
    for c in str(text):
        if cjk and CJK_RE.match(c): f = cjk
        elif c.isspace() or _has(main['info'], c): f = main
        else: f = next((x for x in rest if _has(x['info'], c)), main)
        if out and out[-1][1] is f: out[-1][0] += c
        else: out.append([c, f])
    return [(t, f) for t, f in out]


def _rlen(t, f): return f['font'].getlength(t)


def _burn_layout(lines, st, W, H, x, y):
    """一條字幕（ASS 同一個事件）→ 版面 {lines:[{runs, x0, base, w, asc, desc}], box:(x0, y0, x1, y1)（含描邊／陰影／底框的外框，px）, …}。"""
    T = table(); P = preset(st['preset']); M = talk_metrics(st['preset'], W, H, st.get('scale', 1.0))
    fsz = int(round(M['fs'] * T['ass_fs'])); ch = _chain(st, fsz)
    if ch[0] is None: return None
    if P['box']: bord, sh = float(M['pady']), 0.0
    else: bord, sh = round(M['stroke'] * 0.75, 1), (round(max(1, M['stroke'] * 0.35), 1) if M['stroke'] else 0.0)
    L = []
    for t in lines:
        rs = _runs(t, ch); fs_ = [f for _, f in rs] or [ch[0]]
        L.append({'runs': rs, 'w': sum(_rlen(s, f) for s, f in rs), 'asc': max(f['asc'] for f in fs_), 'desc': max(f['desc'] for f in fs_)})
    hb = sum(l['asc'] + l['desc'] for l in L); yy = y - hb / 2
    for l in L: l['x0'] = x - l['w'] / 2; l['base'] = yy + l['asc']; yy += l['asc'] + l['desc']
    emb = max([f['emb'] for l in L for _, f in l['runs']] or [0.0]); m = bord + sh + emb + 0.12 * ch[0]['em'] + 2
    bx0 = min([l['x0'] for l in L] or [x]) - m; bx1 = max([l['x0'] + l['w'] for l in L] or [x]) + m
    return {'lines': L, 'bord': bord, 'sh': sh, 'P': P, 'box': (bx0, y - hb / 2 - m, bx1, y + hb / 2 + m), 'alpha': P.get('box_alpha', T['box_alpha'])}


def _burn_paint(im, B, ox, oy):
    """把一條字幕（_burn_layout）畫進 RGBA 畫布 im（畫布左上角＝畫面座標 (ox, oy)）。順序同 libass：陰影 → 描邊／底框 → 字。"""
    from PIL import Image, ImageDraw
    sz = im.size; P = B['P']; bord, sh = B['bord'], B['sh']
    mf = Image.new('L', sz, 0); df = ImageDraw.Draw(mf)                       # 字
    mo = Image.new('L', sz, 0); do = ImageDraw.Draw(mo)                       # 描邊（含字身）或底框
    boxes = []                                                                # 底框：每行一塊、各自疊（libass 行與行重疊處會比較深，照做）
    with _FTL:                                                                # 同一個 FreeType 字型物件不能多執行緒同時畫（合成／存 PNG 才平行）
        for l in B['lines']:
            xx = l['x0'] - ox; base = l['base'] - oy
            if P['box']: boxes.append([xx - bord, base - l['asc'] - bord, xx + l['w'] + bord, base + l['desc'] + bord])
            for s, f in l['runs']:
                kw = {'stroke_width': f['emb'], 'stroke_fill': 255} if f['emb'] else {}
                df.text((xx, base), s, font=f['font'], anchor='ls', fill=255, **kw)
                if not P['box'] and bord: do.text((xx, base), s, font=f['font'], anchor='ls', fill=255, stroke_width=bord + f['emb'], stroke_fill=255)
                xx += _rlen(s, f)
    def lay(mask, rgb, a=1.0):
        c = Image.new('RGBA', sz, tuple(rgb) + (0,)); c.putalpha(mask if a >= 1 else mask.point(lambda v: int(v * a + 0.5))); im.alpha_composite(c)
    if sh and not P['box']:
        ms = Image.new('L', sz, 0); ix, iy = int(sh), int(sh)
        ms.paste(mo, (ix, iy)); fr = sh - ix
        if fr > 1e-3: ms = ms.transform(sz, Image.AFFINE, (1, 0, -fr, 0, 1, -fr), Image.BILINEAR)
        lay(ms, (0, 0, 0), (255 - 0x60) / 255.0)
    for r in boxes:
        c = Image.new('RGBA', sz, (0, 0, 0, 0)); ImageDraw.Draw(c).rectangle(r, fill=(0, 0, 0, 255 - int(round(255 * (1 - B['alpha']))))); im.alpha_composite(c)
    if bord and not P['box']: lay(mo, tuple(P.get('stroke_fill') or (0, 0, 0)))
    lay(mf, P['fill'])


def burn_png(lines, st, W, H, x, y, out=None):
    """單條字幕畫成整個畫面大小的 RGBA（測試／比對用）；out＝存檔。"""
    from PIL import Image
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); B = _burn_layout(lines, st, W, H, x, y)
    if B: _burn_paint(im, B, 0, 0)
    if out: im.save(out)
    return im


BURN_VER = 1


def burn_plan(evs, W, H, st, out_dir, offset=0.0, jobs=4):
    """evs＝events() 的結果（秒＝事件時間，加 offset＝輸出時間）→ 寫 PNG 與 <out_dir>/burn.ffconcat，回
    {list, x, y, w, h, n（事件數）, png（張數）, made（這次新畫的張數）, sec（畫圖秒數）}；沒有事件＝None。ffmpeg 用法見 burn_args。"""
    import hashlib, time
    from PIL import Image
    t0 = time.time(); os.makedirs(out_dir, exist_ok=True)
    E = []
    for a, b, x, y, lines in evs:
        a, b = max(0.0, a + offset), b + offset
        if b <= a or not any(str(l).strip() for l in lines): continue
        B = _burn_layout(lines, st, W, H, x, y)
        if B: E.append((a, b, B, json.dumps([lines, x, y], ensure_ascii=False)))
    if not E: return None
    bx0 = max(0, int(min(e[2]['box'][0] for e in E))); by0 = max(0, int(min(e[2]['box'][1] for e in E)))
    bx1 = min(W, int(max(e[2]['box'][2] for e in E)) + 1); by1 = min(H, int(max(e[2]['box'][3] for e in E)) + 1)
    bx0 -= bx0 % 2; by0 -= by0 % 2; bx1 += (bx1 - bx0) % 2; by1 += (by1 - by0) % 2                 # 4:2:0 色度對齊
    bx1, by1 = min(bx1, W), min(H, by1); cw, chh = bx1 - bx0, by1 - by0
    sig = hashlib.sha1(json.dumps([BURN_VER, st, W, H, bx0, by0, cw, chh], sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()[:8]
    ts = sorted(set([0.0] + [e[0] for e in E] + [e[1] for e in E])); segs = []
    for i in range(len(ts) - 1):                                              # 區間 [ts[i], ts[i+1]) 正在顯示的事件
        act = tuple(j for j, e in enumerate(E) if e[0] <= ts[i] < e[1])
        if segs and segs[-1][2] == act: segs[-1][1] = ts[i + 1]
        else: segs.append([ts[i], ts[i + 1], act])
    names = {}
    def name(act):
        if not act: return 'blank_%s.png' % sig
        return 'c_%s_%s.png' % (sig, hashlib.sha1('|'.join(E[j][3] for j in act).encode('utf-8')).hexdigest()[:12])
    for _, _, act in segs: names.setdefault(act, name(act))
    names.setdefault((), name(()))
    uniq = {nm: act for act, nm in names.items()}                             # 不同時段同內容＝同一張（檔名＝內容雜湊）
    todo = [(act, nm) for nm, act in uniq.items() if not os.path.exists(os.path.join(out_dir, nm))]
    def draw(item):
        act, nm = item; im = Image.new('RGBA', (cw, chh), (0, 0, 0, 0))
        for j in act: _burn_paint(im, E[j][2], bx0, by0)
        tmp = os.path.join(out_dir, nm + '.part'); im.save(tmp, 'PNG', compress_level=1); os.replace(tmp, os.path.join(out_dir, nm))
    if jobs > 1 and len(todo) > 8:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=jobs) as ex: list(ex.map(draw, todo))
    else:
        for it in todo: draw(it)
    L = ['ffconcat version 1.0']
    def ent(nm, d): L.extend(["file '%s'" % os.path.join(out_dir, nm).replace('\\', '/').replace("'", "'\\''"), 'duration %.6f' % d])
    for a, b, act in segs: ent(names[act], b - a)
    ent(names[()], 1.0)                                                      # 結尾一張透明（之後 overlay eof_action=pass）
    lst = os.path.join(out_dir, 'burn.ffconcat'); write_text(lst, '\n'.join(L) + '\n')
    return {'list': lst, 'x': bx0, 'y': by0, 'w': cw, 'h': chh, 'n': len(E), 'png': len(uniq), 'made': len(todo), 'sec': round(time.time() - t0, 2),
            'dir': out_dir, 'blank': names[()], 'segs': [(a, b, names[act]) for a, b, act in segs]}


def burn_window(plan, t0, t1, path):
    """只取輸出時間 [t0, t1) 這段（時間改成從 0 起）寫成 ffconcat（逐段編碼時每段自己疊：不用整支再重編一次）→ 內容簽章（段檔名用）；
    這段完全沒有字幕＝None（不寫檔，這段照舊不疊）。"""
    import hashlib
    W_ = [(round(max(a, t0) - t0, 6), round(min(b, t1) - t0, 6), nm) for a, b, nm in plan['segs'] if b > t0 and a < t1]
    if not any(nm != plan['blank'] for _, _, nm in W_): return None
    L = ['ffconcat version 1.0']
    for a, b, nm in W_ + [(0, 1.0, plan['blank'])]:
        L.extend(["file '%s'" % os.path.join(plan['dir'], nm).replace('\\', '/').replace("'", "'\\''"), 'duration %.6f' % (b - a)])
    write_text(path, '\n'.join(L) + '\n')
    return hashlib.sha1(json.dumps([W_, plan['x'], plan['y']]).encode('utf-8')).hexdigest()[:8]


def burn_args(plan, vf=None, fmt=None, lst=None):
    """burn_plan 的結果 → (ffmpeg 第二路輸入參數, -filter_complex 字串, 輸出標籤)。vf＝主畫面先套的濾鏡（逐段編碼的縮放／HDR／調色）；
    fmt＝最後轉的像素格式（MP4＝yuv420p；None＝跟主畫面一樣）；lst＝burn_window 寫的那段 ffconcat（None＝整支）。"""
    fc = ('[0:v]%s[vb];[vb]' % vf if vf else '[0:v]') + '[1:v]overlay=x=%d:y=%d:eof_action=pass:format=auto%s[vsub]' % (plan['x'], plan['y'], ',format=' + fmt if fmt else '')
    return ['-f', 'concat', '-safe', '0', '-i', lst or plan['list']], fc, '[vsub]'


def spec_res(spec):
    o = spec.get('output') or {}; return int(o.get('width') or 1920), int(o.get('height') or 1080)


def intro_s(spec):
    try: return float(((spec.get('deliver') or {}).get('project') or {}).get('intro_s') or 0.0)
    except Exception: return 0.0


def write_text(path, txt):
    """原子寫入（2026-11-10 稽核 #13）：先寫 .tmp 再 os.replace，監視器 sub-add／sub-reload 不會讀到寫一半的字幕檔；Windows 被占用時重試幾次。"""
    import time
    tmp = '%s.%d.tmp' % (path, os.getpid())         # subfix（12/08）：暫存檔名帶 pid。以前固定 <檔>.tmp：兩個行程同時寫（訪談頁改字重產＋字幕頁開頁讀字幕）會搶同一個暫存檔，後到的 os.replace 丟 FileNotFoundError → 頁面拿不到字幕
    try:
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f: f.write(txt); f.flush(); os.fsync(f.fileno())
        for i in range(5):
            try: os.replace(tmp, path); return path
            except PermissionError:
                if i == 4: raise
                time.sleep(0.15 * (i + 1))
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass


def _srt_ts(t): h, r = divmod(int(round(max(0.0, t) * 1000)), 3600000); m, r = divmod(r, 60000); s, ms = divmod(r, 1000); return '%02d:%02d:%02d,%03d' % (h, m, s, ms)


def srt_text(cues): return '\n'.join('%d\n%s --> %s\n%s\n' % (c['i'], _srt_ts(c['s']), _srt_ts(c['e']), '\n'.join(l.strip() for l in c['lines'])) for c in cues)


def write_srt(path, cues):
    """#20（2026-11-11 作者）：字幕 SRT＝唯一文字來源（節目時間，含片頭 intro_s）。內容有變才寫；舊的那份留成 <名稱>.prev.srt（只留一版）；原子寫入。"""
    txt = srt_text(cues)
    try: old = open(path, encoding='utf-8-sig').read()
    except Exception: old = None
    if old == txt: return path
    if old is not None:
        try: write_text(path[:-4] + '.prev.srt', old)
        except Exception: pass
    return write_text(path, txt)


def read_srt(path):
    """→ [{i, s, e, lines}]；讀不到＝None"""
    try: raw = open(path, encoding='utf-8-sig').read()
    except Exception: return None
    def sec(x): h, m, r = x.strip().replace('.', ',').split(':'); s, ms = r.split(','); return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    out = []
    for blk in re.split(r'\n\s*\n', raw.replace('\r\n', '\n').strip()):
        L = blk.split('\n')
        if len(L) < 2 or '-->' not in L[1]: continue
        a, b = L[1].split('-->')
        try: out.append({'i': int(L[0].strip()), 's': sec(a), 'e': sec(b), 'lines': [l for l in L[2:]]})
        except Exception: continue
    return out


def sync_srt(proj, cues):
    """字幕文字以 captions/captions.srt 為準（#20）：條數對得上 → cues 的 lines 換成 SRT 的字；對不上／沒有 SRT（舊專案）→ 照 cues 寫一份 SRT（遷移）。回 cues。"""
    p = os.path.join(proj, 'captions', 'captions.srt'); S = read_srt(p)
    if S is not None and len(S) == len(cues) and all(x['i'] == c['i'] for x, c in zip(S, cues)):
        for x, c in zip(S, cues): c['lines'] = x['lines'] or ['']
    else: write_srt(p, cues)
    return cues


# ---------- 翻譯英文內容（C4，2026-11-24 作者需求）----------
# 快取 captions/captions_tr.json＝{"v":1,"tr":{<原文 sha1 前 16 碼>: 繁中譯文}}；鍵是「這條字幕原文」的雜湊 → 同一句不重翻、原文改了鍵就變＝重翻。
# 開關＝style.json 的 tr:true。SRT（captions.srt）永遠是原文（逐字稿面板／改字都靠它）；ASS（監視器／MP4 燒字幕）與交棒 SRT 在開關開時才換成譯文。
TR_FILE = 'captions_tr.json'


def tr_path(proj): return os.path.join(proj, 'captions', TR_FILE)


def tr_text(lines): return re.sub(r'\s+', ' ', ' '.join(str(l).strip() for l in (lines or []))).strip()   # 一條字幕的原文（多行併一行）


def tr_hash(text):
    import hashlib; return hashlib.sha1(str(text).encode('utf-8')).hexdigest()[:16]


def tr_needs(text):
    """要不要翻：英文字母 ≥3 且「英文詞數×2 ≥ 中文字數」（以英文為主的句子／片段；中文裡夾一個英文名詞不翻）。"""
    en = len(re.findall(r'[A-Za-z]', text)); w = len(re.findall(r'[A-Za-z]+', text)); cj = sum(1 for c in text if _cjk(c))
    return en >= 3 and w * 2 >= cj


def tr_load(proj):
    try:
        with open(tr_path(proj), encoding='utf-8') as f: d = json.load(f)
        t = d.get('tr') if isinstance(d, dict) else None
        return {str(k): str(v) for k, v in t.items() if str(v).strip()} if isinstance(t, dict) else {}
    except Exception: return {}


def tr_todo(proj, cues):
    """→ {ok, total（要翻的條數）, done（已有譯文）, todo:[{h, t}]（還沒翻；同一句只列一次）}"""
    C = tr_load(proj); seen = set(); todo = []; total = done = 0
    for c in cues:
        t = tr_text(c.get('lines'))
        if not t or not tr_needs(t): continue
        h = tr_hash(t); total += 1
        if h in C: done += 1
        elif h not in seen: seen.add(h); todo.append({'h': h, 't': t})
    return {'ok': True, 'total': total, 'done': done, 'todo': todo}


def tr_apply(proj, cues, max_u):
    """開關開時用：回 cues 的複本，有譯文的那幾條 lines 換成譯文（照一行字數 max_u 斷行）；沒譯文＝保留原文。不動傳入的 cues。"""
    C = tr_load(proj); out = []
    for c in cues:
        t = tr_text(c.get('lines')); h = tr_hash(t) if t and tr_needs(t) else None
        if h and h in C:
            c = dict(c); c['lines'] = split_line(C[h], max_u) or [C[h]]
        out.append(c)
    return out


def tr_srt(proj, spec=None):
    """交棒用 SRT 文字：開關開＝譯文版（沒譯文的條保留原文），關＝None（呼叫端複製原檔）。"""
    st = load_style(proj)
    if not st.get('tr'): return None
    S = read_srt(os.path.join(proj, 'captions', 'captions.srt'))
    if S is None: return None
    if spec is None:
        sys.path.insert(0, HERE); import common; spec = common.load_spec(proj)
    W, H = spec_res(spec); M = talk_metrics(st['preset'], W, H, st['scale'])
    return srt_text(tr_apply(proj, S, M['max_u']))


def write_ass(proj, spec=None, offset=None, out=None):
    """照 captions_cues.json（時間）＋captions.srt（文字，#20）寫 captions.ass／captions_src.ass。offset＝None 用檔案本身的時間（含 intro_s）；out＝另存一份（輸出燒字幕用，不寫 src）。回 dict。"""
    if spec is None:
        sys.path.insert(0, HERE); import common; spec = common.load_spec(proj)
    W, H = spec_res(spec); st = load_style(proj); cp = os.path.join(proj, 'captions', 'captions_cues.json')
    if not os.path.exists(cp): return {'ok': False, 'error': '還沒有字幕：先按「產生字幕」'}
    with open(cp, encoding='utf-8') as f: cues = json.load(f)
    cues = sync_srt(proj, cues)
    M = talk_metrics(st['preset'], W, H, st['scale'])
    vc = tr_apply(proj, cues, M['max_u']) if st.get('tr') else cues   # 翻譯開關開：ASS 畫譯文；回給面板的 cues 仍是原文（逐字稿對詞時間用）
    D = os.path.join(proj, 'captions'); a1 = out or os.path.join(D, 'captions.ass'); a2 = os.path.join(D, 'captions_src.ass')
    txt, n = ass_text(vc, W, H, st, ('s', 'e'), offset or 0.0)
    write_text(a1, txt)
    if out is None:
        txt2, _ = ass_text(vc, W, H, st, ('r0', 'r1'))
        write_text(a2, txt2)
    sl = next((l for l in txt.split(chr(10)) if l.startswith('Style: ')), '')
    return {'ok': True, 'style_line': sl, 'style': st, 'max_u': M['max_u'], 'fs': M['fs'], 'stroke': M['stroke'], 'res': [W, H], 'intro': intro_s(spec), 'ass': a1, 'src': a2, 'n': n, 'cues': cues}


MIN_SHOW = 0.7                                          # 每條字幕最短顯示秒數（2026-12-03 作者：字幕模式決定⑧）


def hold_min(cues, skip, end=None):
    """依起點排好的字幕：短於 MIN_SHOW、後面有空檔 → 迄點往後延（最多到下一條開頭前 0.02 秒、不超過 end）；沒有空檔＝原樣。skip(c)＝不要動的條（手動調過的、沿用舊字幕的）"""
    for i, c in enumerate(cues):
        if skip(c): continue
        lim = c['s'] + MIN_SHOW
        if i + 1 < len(cues): lim = min(lim, cues[i + 1]['s'] - 0.02)
        if end is not None: lim = min(lim, end)
        if lim > c['e'] + 0.001:
            if 'r1' in c: c['r1'] = round(c['r1'] + lim - c['e'], 3)
            c['e'] = round(lim, 3)


# ---------- subui1（字幕版面 N5）：匯出 SRT／VTT（時間碼偏移照幀率換算）----------
def vtt_text(cues):
    """WebVTT：開頭 WEBVTT、毫秒前用句點、不寫編號。"""
    return 'WEBVTT\n\n' + '\n'.join('%s --> %s\n%s\n' % (_srt_ts(c['s']).replace(',', '.'), _srt_ts(c['e']).replace(',', '.'), '\n'.join(l.strip() for l in c['lines'])) for c in cues)


def tc_offset(tc, fps):
    """時間碼字串（HH:MM:SS:FF，丟幀用 ;）→ 實際經過秒數（float）。23.976／29.97／59.94 用 24／30／60 計數再乘 1001/1000：
    01:00:00:00 @23.976 ＝ 3603.6 秒，不是 3600（直接加一小時整片會差 3.6 秒）。空字串＝0；格式不對＝None。"""
    tc = str(tc or '').strip()
    if not tc or re.fullmatch(r'0+[:;.]0+[:;.]0+([:;.]0+)?', tc): return 0.0
    sys.path.insert(0, HERE); import common
    f = float(fps or 0) or 30.0; tb = int(round(f))
    if re.fullmatch(r'\d{1,2}:\d{2}:\d{2}', tc): tc += ':00'
    n = common.tc_parse(tc, tb)
    if n is None: return None
    ntsc = abs(f - tb * 1000 / 1001) < 0.005
    return n / tb * (1001 / 1000 if ntsc else 1)


def sub_export(proj, fmt='srt', tc='', out=None, exists='ask', spec=None):
    """字幕版面「匯出」：captions.srt（翻譯開關開＝譯文版）→ SRT／VTT。tc＝時間碼起點（空＝00:00:00:00，Final Cut 用「相對於時間軸」）。
    out＝None：寫在影片旁邊、同檔名（project.json sub.src）；那邊寫不進去＝退到專案 exports/。exists＝ask（同名檔已在就回 exists 讓 App 問）｜overwrite｜serial（加流水號）。"""
    sys.path.insert(0, HERE); import common
    if spec is None: spec = common.load_spec(proj)
    fmt = 'vtt' if str(fmt).lower() == 'vtt' else 'srt'
    S = read_srt(os.path.join(proj, 'captions', 'captions.srt'))
    if not S: return {'ok': False, 'error': 'nocap'}
    txt = tr_srt(proj, spec)
    if txt is not None: S = [dict(c, i=k + 1) for k, c in enumerate(read_srt_text(txt))]
    sub = spec.get('sub') or {}; fps = sub.get('fps') or (spec.get('output') or {}).get('fps_num', 30) / max(1, (spec.get('output') or {}).get('fps_den', 1))
    off = tc_offset(tc, fps)
    if off is None: return {'ok': False, 'error': 'badtc', 'tc': tc}
    S = [dict(c, s=c['s'] + off, e=c['e'] + off) for c in S]
    body = vtt_text(S) if fmt == 'vtt' else srt_text(S)
    src = sub.get('src') or ''; stem = os.path.splitext(os.path.basename(src))[0] if src else (spec.get('name') or os.path.basename(proj))
    fb = False
    if not out:
        d = os.path.dirname(src) if src and os.path.isdir(os.path.dirname(src)) and os.access(os.path.dirname(src), os.W_OK) else ''
        if not d: d = os.path.join(proj, 'exports'); fb = bool(src)
        os.makedirs(d, exist_ok=True); out = os.path.join(d, stem + '.' + fmt)
    if os.path.exists(out):
        if exists == 'ask': return {'ok': False, 'exists': True, 'path': out.replace('\\', '/'), 'n': len(S)}
        if exists == 'serial':
            b, e = os.path.splitext(out); k = 2
            while os.path.exists('%s_%d%s' % (b, k, e)): k += 1
            out = '%s_%d%s' % (b, k, e)
    try: write_text(out, body)
    except OSError as e:
        if fb or not src: return {'ok': False, 'error': 'write', 'msg': str(e)}
        return sub_export(proj, fmt, tc, os.path.join(proj, 'exports', stem + '.' + fmt), exists, spec)
    return {'ok': True, 'path': out.replace('\\', '/'), 'n': len(S), 'fmt': fmt, 'offset_s': round(off, 4), 'fallback': fb}


def read_srt_text(raw):
    """SRT 文字 → [{i, s, e, lines}]（read_srt 的字串版）"""
    import tempfile
    fd, p = tempfile.mkstemp(suffix='.srt'); os.close(fd)
    try:
        with open(p, 'w', encoding='utf-8') as f: f.write(raw)
        return read_srt(p) or []
    finally: os.remove(p)


def _main():
    sys.path.insert(0, HERE); import common
    proj, args = common.parse_project(); spec = common.load_spec(proj)
    if '--tr-todo' in args:                            # C4：翻譯待辦（還沒有譯文的原文，給 App 分批丟給 AI）
        with open(os.path.join(proj, 'captions', 'captions_cues.json'), encoding='utf-8') as f: cues = sync_srt(proj, json.load(f))
        sys.stdout.reconfigure(encoding='utf-8'); print(json.dumps(tr_todo(proj, cues), ensure_ascii=False)); return
    if '--sub-export' in args:                         # subui1：字幕版面匯出 SRT／VTT（--tc 起點、--out 路徑、--exists ask|overwrite|serial）
        g = lambda k, d='': args[args.index(k) + 1] if k in args else d
        sys.stdout.reconfigure(encoding='utf-8'); print(json.dumps(sub_export(proj, g('--sub-export', 'srt'), g('--tc'), g('--out') or None, g('--exists', 'ask'), spec), ensure_ascii=False)); return
    if '--set' in args:
        patch = json.loads(args[args.index('--set') + 1]); st = load_style(proj)
        for k in ('preset', 'pos', 'show', 'scale', 'base', 'font', 'tr'):
            if k in patch: st[k] = patch[k]
        save_style(proj, st)
    r = write_ass(proj, spec) if '--ass' in args else None
    if r is None or not r.get('ok'):
        st = load_style(proj); W, H = spec_res(spec); M = talk_metrics(st['preset'], W, H, st['scale'])
        r = dict(r or {'ok': True}, style=st, max_u=M['max_u'], fs=M['fs'], stroke=M['stroke'], res=[W, H], intro=intro_s(spec))
    if r.get('ok') and r.get('cues') is not None:
        t = tr_todo(proj, r['cues']); r['tr'] = {'total': t['total'], 'done': t['done']}   # 翻譯英文內容（C4）：要翻幾條、已有譯文幾條（右鍵選單用）
    if '--cues' not in args: r.pop('cues', None)
    elif r.get('ok'):                                  # 字幕母版（captions_master.json，2026-11-11）：逐字稿面板一行＝母版一條（被剪掉的也在）；舊專案沒有＝不帶
        try:
            with open(os.path.join(proj, 'captions', 'captions_master.json'), encoding='utf-8') as f: r['master'] = json.load(f)
            import cutmap
            if cutmap.captions_old(proj, spec): r['cut_old'] = True      # 字幕是照別份剪輯排的（舊版做的）：預覽頁提示重新產生
        except Exception: pass
    sys.stdout.reconfigure(encoding='utf-8'); print(json.dumps(r, ensure_ascii=False))


if __name__ == '__main__':
    _main()
