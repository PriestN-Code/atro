"""逐字稿中文統一成繁體（台灣寫法）：Whisper 常混出簡體、Qwen3-ASR 出簡體，用 OpenCC s2tw 轉字形＋一張台灣寫法表，不換講的詞，英文與數字不動。
用法（其他腳本）：from zh_tw import conv, convert_transcript, convert_keep_time
  conv('软件')                      → '軟件'
  convert_transcript(list_of_segments) 就地轉 t 與 w[*][2]（整句看，每個詞的時間不變）
命令列：python -I core\\zh_tw.py --project <專案資料夾>   把 talk/transcript_*.json、opening_mix.json 轉成繁體（先備份 .before_tw.json）
套件：runtime/pylib 的 opencc-python-reimplemented（純 Python，隨工作區走）。設定 talk.transcript.zh_variant＝「不轉換」時逐字稿腳本不呼叫本檔。
規則（nx-79-s2t，2026-12-25）：
  ①一定整句（整段文字）一起轉，不准一個詞一個詞轉：單獨一個字沒有前後文，西西里→西西裡、批准→批準。
  ②已經是繁體（有繁體專用字、沒有簡體專用字）不再轉，只處理少數混字（_in_trad）→ 轉兩次結果一樣。
  ③一對多的字（签、赞、娘、干、准、游）用短修正表（_fix_pairs）。「台」照舊轉「臺」（舊逐字稿一直是「臺」）。
  ④大陸寫法的譯名／地名／近音詞換成台灣寫法（TW_WORDS，從 OpenCC 用語字典逐條挑）；台灣人也會那樣講的照原話。
  ⑤「連用語一起換」（s2twp）還在：zh_variant 值含「換詞」才開（介面沒有這個選項）。"""
import glob, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ZONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ZONE, 'runtime', 'pylib'))
_cc = {}
PHRASES = False                                        # True＝連用語一起換（s2twp）
S2T_KEEP = ('支持',)                                   # 換用語模式：s2twp 會把「支持」換成「支援」→ 保護不換（2026-11-11 作者）


# 台灣寫法（nx-79-s2t）：辨識模型常寫大陸寫法。從 OpenCC 的用語字典（TWPhrases）逐條挑，只收：
# 譯名與地名、同音或近音的寫法、台灣人幾乎不會照大陸說法講的。台灣人也會那樣講的（支持、項目、程序、通過、優化、聯繫、搜索、信息、視頻…）不收＝照原話。
_W = '''
意大利=義大利 新西蘭=紐西蘭 老撾=寮國 乍得=查德 也門=葉門 伯利茲=貝里斯 佛得角=維德角 克羅地亞=克羅埃西亞 列支敦士登=列支敦斯登 利比里亞=賴比瑞亞 加納=迦納 加蓬=加彭
博茨瓦納=波札那 卡塔爾=卡達 危地馬拉=瓜地馬拉 厄瓜多爾=厄瓜多 厄立特里亞=厄利垂亞 吉布堤=吉布地 哈薩克斯坦=哈薩克 哥斯達黎加=哥斯大黎加 圖瓦盧=吐瓦魯 土庫曼斯坦=土庫曼
圭亞那=蓋亞那 坦桑尼亞=坦尚尼亞 埃塞俄比亞=衣索比亞 基里巴斯=吉里巴斯 塔吉克斯坦=塔吉克 塞拉利昂=獅子山 塞浦路斯=塞普勒斯 塞舌爾=塞席爾 多米尼加=多明尼加
安提瓜和巴布達=安地卡及巴布達 尼日利亞=奈及利亞 尼日爾=尼日 岡比亞=甘比亞 巴巴多斯=巴貝多 巴布亞新幾內亞=巴布亞紐幾內亞 布基納法索=布吉納法索 布隆迪=蒲隆地 帕勞=帛琉
幾內亞比紹=幾內亞比索 所羅門群島=索羅門群島 文萊=汶萊 斯威士蘭=史瓦濟蘭 斯洛文尼亞=斯洛維尼亞 格林納達=格瑞那達 格魯吉亞=喬治亞 歐拉=尤拉 毛里塔尼亞=茅利塔尼亞
毛里求斯=模里西斯 沙特阿拉伯=沙烏地阿拉伯 波斯尼亞黑塞哥維那=波士尼亞赫塞哥維納 津巴布韋=辛巴威 洪都拉斯=宏都拉斯 烏茲別克斯坦=烏茲別克 特立尼達和多巴哥=千里達及托巴哥
瑙魯=諾魯 瓦努阿圖=萬那杜 盧旺達=盧安達 科摩羅=葛摩 科特迪瓦=象牙海岸 突尼斯=突尼西亞 索馬里=索馬利亞 聖基茨和尼維斯=聖克里斯多福及尼維斯 聖文森特和格林納丁斯=聖文森及格瑞那丁
聖盧西亞=聖露西亞 聖馬力諾=聖馬利諾 肯尼亞=肯亞 莫桑比克=莫三比克 萊索托=賴索托 蘇里南=蘇利南 貝寧=貝南 贊比亞=尚比亞 阿塞拜疆=亞塞拜然 阿拉伯聯合酋長國=阿拉伯聯合大公國
馬爾代夫=馬爾地夫 馬里共和國=馬利共和國 傅里葉=傅立葉 仙童半導體=快捷半導體
軟件=軟體 硬件=硬體 硬盤=硬碟 移動硬盤=行動硬碟 軟驅=軟碟機 光盤=光碟 光驅=光碟機 U盤=隨身碟 網絡=網路 移動網絡=行動網路 城域網=都會網路 鼠標=滑鼠 服務器=伺服器
打印=列印 打印機=印表機 內存=記憶體 屏幕=螢幕 芯片=晶片 短信=簡訊 博客=部落格 出租車=計程車 奔馳=賓士 納米=奈米 塑料=塑膠 硅=矽 激光=雷射 晶體管=電晶體 二極管=二極體
三極管=三極體 場效應管=場效電晶體 晶閘管=閘流體 金屬氧化物半導體=金氧半導體 集成電路=積體電路 分辨率=解析度 寄存器=暫存器 緩存=快取 高速緩存=快取記憶體 堆棧=堆疊
鏈表=連結串列 鏈接=連結 界面=介面 藍牙=藍芽 幾率=機率 咖喱=咖哩 人工智能=人工智慧 操作系統=作業系統 航天飛機=太空梭 筆記本電腦=筆記型電腦
砹=砈 酰=醯 鈁=鍅 鈈=鈽 錇=鉳 鍀=鎝 鎄=鑀 鎇=鋂 鎿=錼 鐦=鉲 鑥=鎦
'''
TW_WORDS = dict(x.split('=') for x in _W.split())
_AT = '(?<![^在去到和與跟、，。 ])'                      # 前面要是句首或這幾個字（也門、加納這類很容易撞到一般的話）
_GUARD = {                                             # 詞的一部分剛好長得像時不換：（前面要過的條件, 後面要過的條件）
    '也門': (_AT, '(?=$|[的人內，。、 ])'), '加納': (_AT, '(?=$|[的人共，。、 ])'), '加蓬': (_AT, '(?=$|[的人共，。、 ])'),
    '乍得': ('', '(?![知聞见見到])'), '貝寧': ('(?<!寶)', '(?!靜)'), '索馬里': ('', '(?!亞)'), '文萊': ('(?<![英中天日作課])', '(?!恩)'), '歐拉': ('', '(?![拉朱])'), '帕勞': ('(?<!手)', ''),
    '軟件': ('(?<![心手嘴耳腿口])', ''), '硬件': ('(?<![很太好超較越])', '(?!事)'), '硬盤': ('(?<![很太好超較越])', '(?!子)'),
    '網絡': ('(?<![脈際係])', '(?!繹)'),                  # 人脈網絡、人際網絡、關係網絡：台灣就這樣講
    '光盤': ('(?<![時燈陽目觀風吃喝花掃清燒剩])', '(?![點子])'), '光驅': ('(?<![時燈陽目觀風])', ''), '鼠標': ('(?<![老松袋倉田地])', '(?!本)'), '服務器': ('', '(?![材官械])'),
    '打印': ('(?<![拍挨毆敲抽])', '(?![象記])'),
    '內存': ('(?<![体國国境室庫年期場场内內])', '(?=$|[不很太條容大小的空佔占滿够夠卡，。、 ])'), '短信': ('(?<!簡)', '(?![件任用心])'), '博客': ('(?<![賭淵廣])', '(?!來)'), '出租車': ('', '(?![位庫輛主行])'),
    'U盤': ('(?<![A-Za-z])', ''), '塑料': ('(?<![雕可])', ''), '納米': ('(?<![接容收出採交歸])', ''), '晶體管': ('(?<!水)', '(?![理道])'),
    '激光': ('(?<![刺感])', ''), '緩存': ('(?<![緩暫])', ''), '幾率': ('', '(?![領先])'),
    '鏈表': ('(?<![項鎖鐵])', '(?![面現示達])'), '鏈接': ('(?<![項鎖鐵食產供應業條])', '(?!下來)'),
    '界面': ('(?<![世各境外眼業學政商分邊視租限天仙])', '(?![臨临對试試活張])'), '奔馳': ('(?:(?<=[開买買台臺部輛])|(?<=[開買換租][到個了過])|(?=奔馳(?:汽車|轎車|車)))', ''),
}
_TW_RE = re.compile('|'.join('%s%s%s' % (_GUARD.get(k, ('', ''))[0], re.escape(k), _GUARD.get(k, ('', ''))[1]) for k in sorted(TW_WORDS, key=len, reverse=True)))


def set_variant(v):
    """talk.transcript.zh_variant：值含「換詞」＝換用語模式；其他（含預設「繁體（台灣用語）」）只換字。"""
    global PHRASES
    PHRASES = '換詞' in str(v or '')


def _load(name):
    if name not in _cc:
        try:
            from opencc import OpenCC
            c = OpenCC(name); c.convert('一'); _cc[name] = c
        except Exception as e:
            print('OpenCC 不可用（%s），逐字稿不轉繁體' % e, flush=True); _cc[name] = False
    return _cc[name]


def _tables():
    """→ (簡體專用字, 繁體專用字, 台灣不寫的異體字)。從 opencc 內附字表算；讀不到＝三個空集合（一律照轉）。"""
    if 'tables' not in _cc:
        try:
            import opencc
            d = os.path.join(os.path.dirname(opencc.__file__), 'dictionary')
            read = lambda f: {k: v.split() for k, v in (l.rstrip('\r\n').split('\t') for l in open(os.path.join(d, f), encoding='utf-8') if '\t' in l)}
            st, var = read('STCharacters.txt'), read('TWVariants.txt')
            tw = lambda c: var.get(c, [c])[0]
            simp = {k for k, v in st.items() if k not in v and tw(v[0]) != k}                 # 群→羣→群 這種不算簡體
            trad = {x for v in list(st.values()) + list(var.values()) for x in v} - set(st) - set(var)
            _cc['tables'] = (simp, trad, set(var) - {'幺'} | {'着'})
        except Exception:
            _cc['tables'] = (set(), set(), set())
    return _cc['tables']


# 整句是繁體時，仍要處理的混字（辨識常見的繁簡混打；只換這幾種位置）
_MIXED = re.compile('台|(?<=[這那哪心])里|(?<![公千海英華])里(?=[面頭邊])|(?<![老么])么(?!么)|(?<=[然以之最背往今])后|(?<![皇王天影太歌])后(?=[面來来果天])')


def _in_trad(s, new):
    """已經是繁體的句子：只換台灣不寫的異體字（裏爲着…）與 _MIXED 那幾種混字，其他一個字都不動。"""
    if len(new) != len(s): return s
    var = _tables()[2]; at = {m.start() for m in _MIXED.finditer(s)}
    if '台' in s:                                      # 台／臺看詞（指揮台不改、台灣改臺）：詞庫的鍵是簡體，先轉回簡體再轉一次
        t2s, cc = _load('t2s'), _load('s2tw')
        back = cc.convert(t2s.convert(s)) if t2s and cc else ''
        if len(back) == len(s): new = ''.join(('臺' if s[i + 1:i + 2] and s[i + 1] in '北中南东東湾灣' else back[i]) if c == '台' else new[i] for i, c in enumerate(s))
    return ''.join(n if i in at or c in var else c for i, (c, n) in enumerate(zip(s, new)))


def _fix_pairs(s, new):
    """一對多的字：OpenCC 挑錯的那幾種。只改「原文是簡體那個字」的位置（原本就寫繁體的不動）。"""
    if len(new) != len(s): return new
    out = list(new)
    for i, c in enumerate(s):
        n = new[i]; prev, nxt = s[i - 1:i], s[i + 1:i + 2]
        if c == '签' and n in '簽籤':                   # 簽合約／簽名；籤只有抽籤、書籤、標籤這類（詞庫的「签上」會吃掉「标签上」，兩邊都看）
            lot = (prev and prev in '书書牙抽标標竹便求') or s[max(0, i - 2):i] in ('上上', '下下') or (nxt and nxt in '诗詩筒') or (prev == '中' and nxt in ('', '了', '的', '率'))
            out[i] = '籤' if lot and not (nxt and nxt in '名字约約到收发發订訂合') else '簽'
        elif c == '赞' and n == '贊':                   # 很讚／稱讚；贊成、贊助
            if not (nxt and nxt in '成助同比') and prev not in ('参', '參') and s[i + 1:i + 3] not in ('不赞', '不贊'): out[i] = '讚'
        elif c == '娘' and n == '孃': out[i] = '娘'
        elif c == '么' and (prev in ('老', '么') or nxt == '么'): out[i] = c          # 老么
        elif c in '苧幺': out[i] = c                                                  # 本來就是繁體寫法，字表當成簡體（苧麻→薴麻）
        elif c == '干' and nxt in ('练', '練'): out[i] = '幹'                         # 很幹練（詞庫先吃掉「很干」）
        elif c == '干' and n == '幹':                   # 超乾／很乾／比較乾（後面接別的詞就照 OpenCC：很幹練、超幹部、別幹了）
            if ((prev and prev in '超很太好') or s[max(0, i - 2):i] in ('比较', '比較', '特别', '特別', '有点', '有點')) and (not nxt or nxt in '的了喔哦啊耶吧呢嘛，。！？,.!? '): out[i] = '乾'
        elif c == '准' and n == '準' and prev == '不':  # 不准進去；很不準、不準確
            if nxt and nxt not in '确確的了喔哦啊吧耶呢，。！？,.!? ' and not (s[i - 2:i - 1] and s[i - 2:i - 1] in '很超太得测測看算说說猜打抓拿也还還都又'): out[i] = '准'
        elif c == '游' and n == '遊' and prev in ('鱼', '魚'): out[i] = '游'
        elif c == '里' and n == '里':                   # 詞庫的「九里」會吃掉「…九裡面」
            if nxt and nxt in '面头頭' and prev not in '公千海英华華阿巴伯鄰邻故' and s[i + 1:i + 3] not in ('面试', '面試', '面对', '面對', '面积', '面積'): out[i] = '裡'
        elif c == '台' and n == '台' and nxt and nxt in '北中南东東湾灣': out[i] = '臺'     # 詞庫的「台湾台」會漏掉後面的地名
        elif c == '只' and n == '只' and prev and prev in '一二两兩三四五六七八九十百千万萬几幾' and nxt and nxt in '猫貓狗鸟鳥鱼魚虫蟲龟龜海手脚腳眼耳羊牛马馬鸡雞鸭鴨兔象熊虎蛇猪豬': out[i] = '隻'
    return ''.join(out)


def _glyphs(s, cc):
    """只換字（字數一定不變）。"""
    new = cc.convert(s)
    simp, trad, _ = _tables()
    if not any(c in simp for c in s) and any(c in trad for c in s): return _in_trad(s, new)
    return _fix_pairs(s, new)


def _chars(text, protect=(), owner=None):
    """整段一起轉 → 跟原文逐字對齊的字串清單（''.join＝結果）。protect＝使用者改過的字的位置：不動。
    owner＝每個字屬於第幾個詞：給了＝不准把任何一個詞換到空掉（字幕層：詞數與時間不變）。"""
    cc = _load('s2twp' if PHRASES else 's2tw')
    if not cc: return list(text)
    keep = [k for k in S2T_KEEP if PHRASES and k in text]
    if PHRASES:
        new = keep[0].join(cc.convert(x) for x in text.split(keep[0])) if keep else cc.convert(text)
        if len(new) == len(text): out = list(new)
        else:                                          # 字數變了（例如「U盘」→「隨身碟」）：跟逐字轉換的結果比對，變動的那一小段整段放在它開頭那個字
            import difflib
            per = ''.join(cc.convert(c) if len(cc.convert(c)) == 1 else c for c in text); out = [''] * len(text)
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, per, new, autojunk=False).get_opcodes():
                if op == 'equal':
                    for i, j in zip(range(i1, i2), range(j1, j2)): out[i] += new[j]
                else: out[min(i1, len(text) - 1)] += new[j1:j2]
    else:
        out = list(_glyphs(text, cc))
        for m in _TW_RE.finditer(''.join(out)):
            k, v, i = m.group(0), TW_WORDS[m.group(0)], m.start()
            if any(j in protect for j in range(i, m.end())): continue
            n = i + len(v)                             # 字數不同：一個字對一個字放；多出來的接在最後一個字，少掉的那幾格變空
            if owner is not None and n < m.end() and set(owner[n:m.end()]) - {owner[n - 1]} - set(owner[m.end():m.end() + 1]): continue
            out[i:m.end()] = list(v[:len(k) - 1]) + [''] * max(0, len(k) - 1 - len(v)) + [v[len(k) - 1:]]
    for i in protect: out[i] = text[i]
    return out


def conv(s):
    """整段文字一起轉；不要拿單一個詞呼叫（沒有前後文會轉錯）。"""
    return ''.join(_chars(s)) if s else s


def conv_compare(s):
    """只拿來比兩份辨識結果像不像（tw_hint）：連用語一起換，软件＝軟體。結果不存檔、不顯示。"""
    cc = _load('s2twp')
    return cc.convert(s) if cc and s else s


def convert_words(texts, keep=None, whole=False):
    """一句的各詞字串 → 轉好的各詞字串（一對一，整句看）。keep＝common.kept_words 的回傳：使用者改過的字原樣。
    whole＝True：詞數要保住（字幕層），會讓某個詞整個不見的換法就不換。"""
    text = ''.join(texts); owner = [k for k, t in enumerate(texts) for _ in t]
    protect = set(); at = 0
    for k, t in enumerate(texts):
        m = (keep or {}).get(k)
        if m: protect.update(range(at, at + len(t)) if m is True else (at + i for a, b in m for i in range(a, b)))
        at += len(t)
    ns = [''] * len(texts)
    for c, k in zip(_chars(text, protect, owner if whole else None), owner): ns[k] += c
    return ns


def _merge(ws, ns):
    """把轉好的字放回 ws（[[起, 迄, 字, …], …]）。整個詞被併掉（字數變少）＝拿掉它、時間併給前一個詞。→ 留下來的原索引。"""
    left = []
    for k, w in enumerate(ws):
        if ns[k] or not w[2].strip(): w[2] = ns[k]; left.append(k)
        elif left: ws[left[-1]][1] = max(ws[left[-1]][1], w[1])
        elif k + 1 < len(ws): ws[k + 1][0] = min(ws[k + 1][0], w[0])
    return left


def convert_transcript(segs):
    """就地轉 t 與每個詞（整句一起看）。字數沒變＝詞數與時間都不動；字數變少被併掉的詞，時間併給前一個詞。使用者手動改過的詞不動。"""
    for sg in segs or []:
        keep = {}
        if sg.get('kept'):                                 # 使用者手動改過的詞不動（common.kept_words）
            import common
            keep = common.kept_words(sg)
        ws = [(k, w) for k, w in enumerate(sg.get('w') or []) if len(w) >= 3]
        if ws:
            at = {k: i for i, (k, _) in enumerate(ws)}
            ns = convert_words([w[2] for _, w in ws], {at[k]: m for k, m in keep.items() if k in at})
            left = _merge([w for _, w in ws], ns)
            if len(left) < len(ws):
                gone = {ws[i][0] for i in range(len(ws)) if i not in left}
                move = {}; new = []
                for k, w in enumerate(sg['w']):
                    if k not in gone: move[k] = len(new); new.append(w)
                sg['w'] = new
                if keep: common.set_kept(sg, {move[k]: m for k, m in keep.items() if k in move})
        if 't' in sg: sg['t'] = ''.join(w[2] for w in sg['w']) if keep else conv(sg['t'])
    return segs


TW_FIX = {'哦': '喔'}       # OpenCC 之後再換的台灣用字（2026-11-06：Qwen3-ASR 常出「哦」，台灣寫「喔」）；「臺」照 OpenCC 原樣（舊逐字稿一直是「臺」，不改）


def convert_keep_time(segs):
    """整句轉繁體（詞組一起看，例如「头发」→「頭髮」），但每個字的時間不變：
    轉換前後字數一樣就一個對一個放回；字數變了（例如「航天飞机」→「太空梭」）＝被吃掉的字時間併進前一個（不會有沒有時間的字）。最後套 TW_FIX。就地修改並回傳。"""
    for sg in segs or []:
        ws = [w for w in sg.get('w') or [] if len(w) >= 3]
        if not ws:
            if 't' in sg: sg['t'] = fix(conv(sg['t']))
            continue
        left = _merge(ws, convert_words([w[2] for w in ws]))
        sg['w'] = [ws[k] for k in left]
        for w in sg['w']: w[2] = fix(w[2])
        if 't' in sg: sg['t'] = ''.join(w[2] for w in sg['w']).strip()
    return segs


def fix(s):
    for a, b in TW_FIX.items(): s = s.replace(a, b)
    return s


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    import common
    proj, _ = common.parse_project()
    n = 0
    for f in glob.glob(os.path.join(proj, 'talk', 'transcript_*.json')) + glob.glob(os.path.join(proj, 'talk', 'opening_mix.json')):
        if f.endswith('.before_tw.json'): continue
        bk = f[:-5] + '.before_tw.json'
        if not os.path.exists(bk): shutil.copyfile(f, bk)
        data = json.load(open(f, encoding='utf-8'))
        convert_transcript(data if isinstance(data, list) else data.get('segments') or [])
        json.dump(data, open(f, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); n += 1
        print('已轉繁體：', os.path.relpath(f, proj))
    print('共 %d 個檔；原檔備份為 *.before_tw.json' % n)
