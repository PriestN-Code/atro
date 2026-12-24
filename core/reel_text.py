"""Reels 字幕／標題文字（第七輪 W-TEXT）：Pillow 畫成透明 PNG（給 reel_render 用 ffmpeg overlay 疊）＋給監視器預覽用的 ASS 事件（同一套版面）。
Homebrew ffmpeg 沒有 libass／drawtext → 文字一律 Pillow 畫（Mac／Windows 一致）。

版面座標一律以 1080×1920 為基準（scale＝W/1080 等比換算到實際輸出，例如 preview 540×960）。
樣式 preset：照 core/caption_styles.json（跟訪談長片共用：clean 乾淨｜bold 粗體｜yellow 黃字｜box 底框｜thin 細字）；pos：under（預設，安全框下方）｜bottom｜center｜top｜custom（x／y）；size 0.6～1.6。
under（2026-11-08 作者）：字塊放在安全框底線外側、帳號列之上（core/export_presets.json 各平台 under：IG 中心 y 1340、上緣 ≥1262、下緣 ≤1480；抖音 1452～1528；多平台＝under_band 共同可見帶），
  橫向在左緣～右側按鈕欄之間置中（IG x 470，寬 772）。custom：監視器拖曳的字塊中心 x／y（1080×1920）。
一行為主：caption_items 依版面寬（max_units）用 caption_style.split_timed 把太長的字幕切成連續幾句（時間依字寬比例），切不開才換兩行。
安全區：core/export_presets.json 的 safe（monitor.js 經 reel_data 的 presets 讀同一份）；複選平台＝zone_rect 交集（exp12 一支通用）。
  bottom：字塊底邊貼安全區底線上方 24px；字塊若伸進右欄高度，寬度改用「以 540 置中、不碰右欄」的窄寬（IG 680px）→ 字幕不會被 IG 底部介面／右側按鈕擋到。
  center：字塊中心 y 960；top：字塊頂邊在安全區頂線下方 24px。
字幕來源（settings.captions.source）：manual＝story[].caption 整段顯示；auto＝story[].captions_auto 每句 {t0,t1}（來源時間）各一張；
  both＝自動字幕照樣式位置；這段若真的有自動字幕，手打 caption 當標題（樣式 pos 是 top 時放 center，其他放 top），沒有就照樣式位置。captions.enabled false＝都不畫。
函式：
  load_settings(proj) → 合併預設值的 settings dict
  seg_captions(item, settings, seg_dur_s, W, H, out_dir) → [{png, x, y, w, h, t0, t1, text}]（t0／t1＝這段輸出時間，秒；已扣 speed）
  ass_events(item, settings, ox=0, oy=0) → [{t0, t1, ass}]（1080×1920 座標＋偏移 ox／oy，跟 monitor.js simGeom 的換算一樣；給 osd-overlay id 7802）
  zone_for(settings, W, H) → 9:16 用平台安全區；1:1／4:5 沒有平台介面 → 四邊留 6%
調色（story[].color {preset none|warm|cool|vivid|bw|film, brightness, contrast, saturation}）：
  color_filter(color) → ffmpeg 濾鏡串（reel_render 放在構圖／縮放／Ken Burns 之後、字幕 overlay 之前 → 字幕顏色不受影響）
  mpv_eq(color) → {brightness, contrast, saturation, gamma（mpv 屬性 -100～100）, approx, note}：監視器即時預覽用。換算：
    mpv brightness＝round(b×100)；contrast＝round((c×preset對比−1)×100)；saturation＝round((s×preset飽和−1)×100)；gamma＝preset 值（film +6，其他 0）。
    數值單位＝ffmpeg eq（b -1～1、c 0～2、s 0～3，中性 0／1／1）；傳 -100～100 滑桿值也認（見「調色」段）。warm／cool／film 的冷暖色偏 mpv 屬性做不到 → approx True。
CLI：python -I core/reel_text.py --project <專案> --ass [--seg <story id>] [--ox 偏移 --oy 偏移（monitor.js simGeom 的 ox／oy；res 用 simGeom 的 rx×ry）]  → 最後一行 JSON {ok, res:[1080,1920], font, events:{id:[{t0,t1,ass}]}, warnings}
     python -I core/reel_text.py --demo <輸出資料夾>  → 每種 preset×pos 各畫一張（檢查用）"""
import glob, hashlib, json, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import caption_style
import common   # proj89 #7：rpath（短片專案檔的新舊位置）

# 平台預設（exp12：單一參數表 core/export_presets.json；這裡只推出舊介面 PLATFORMS／ZONES／UNDER，數字不在本檔）。數字只是提醒，超過不截斷。
EXPORT_PRESETS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'export_presets.json'), encoding='utf-8'))
_TG = EXPORT_PRESETS['targets']
REEL_KEYS = tuple(EXPORT_PRESETS['reel'])
PLATFORMS = {k: (_TG[k]['name'], (_TG[k]['limits'].get('rec_s') or _TG[k]['limits'].get('max_s') or 0)) for k in REEL_KEYS}   # 鍵 → (顯示名稱, 第一階提醒秒數)（exp0 介面，保留）
# H1（2026-12-04 橫式）：版面座標畫布依專案輸出規格。直式／方形＝1080×1920（舊專案完全不變）；橫式＝短邊 1080（16:9＝1920×1080），
# 字級、描邊、圓角等「1080 基準 px」＝短邊基準，橫式不會被放大成 1.78 倍。monitor 端同公式＝overlay_gl.js canvasFor（改一邊要改另一邊）。
BASE_W, BASE_H = 1080, 1920
CARD_Y0 = 700   # 新字卡預設中心 y（直式基準 700／1920；橫式按高度比例）


def canvas_for(W, H):
    return (int(math.floor(1080.0 * W / H + 0.5)), 1080) if W > H else (1080, 1920)


def set_canvas(W, H):
    """設定版面座標畫布（W×H＝專案輸出規格）；KF_CARD 的 x／y 範圍跟著換。"""
    global BASE_W, BASE_H, CARD_Y0
    BASE_W, BASE_H = canvas_for(float(W), float(H))
    CARD_Y0 = 700 if BASE_W <= BASE_H else int(math.floor(BASE_H * 700 / 1920.0 + 0.5))
    KF_CARD['x'] = (0.0, float(BASE_W)); KF_CARD['y'] = (0.0, float(BASE_H))


def landscape():
    return BASE_W > BASE_H


def use_project(proj):
    """照專案輸出規格（含 logic.json 覆蓋）設定畫布；讀不到＝直式。"""
    W, H = 1080, 1920
    try:
        o = common.load_spec(proj).get('output') or {}
        W, H = int(o.get('width') or 1080), int(o.get('height') or 1920)
    except Exception: pass
    set_canvas(W, H)


ZONES = {k: dict(_TG[k]['safe']) for k in REEL_KEYS}
UNDER = {k: dict(_TG[k]['under']) for k in REEL_KEYS}


def plat_list(settings):
    """settings.export.platforms（複選，exp12）→ 合法鍵清單（照參數表順序）；沒有＝[preset]（舊專案）。"""
    ex = (settings or {}).get('export') or {}
    pl = ex.get('platforms') if isinstance(ex.get('platforms'), list) else [ex.get('preset')]
    out = [k for k in REEL_KEYS if k in pl]
    return out or ['ig']


def length_checks(total_s, keys):
    """長度兩階提醒（決定 11：都只提醒、不截）：→ [(鍵, 'max'|'rec', 秒數)]；超過上限優先於超過建議長度。"""
    out = []
    for k in keys:
        L = (_TG.get(k) or {}).get('limits') or {}
        if L.get('max_s') and total_s > L['max_s'] + 1e-6: out.append((k, 'max', L['max_s']))
        elif L.get('rec_s') and total_s > L['rec_s'] + 1e-6: out.append((k, 'rec', L['rec_s']))
    return out


def mbps_for(keys, fps):
    """平台碼率（參數表 video.mbps，30／60 兩檔，>30fps 用 60 那檔）；多平台取最大。"""
    tier = '60' if fps > 30.5 else '30'
    return max([(_TG.get(k) or {}).get('video', {}).get('mbps', {}).get(tier, 8) for k in keys] or [8])


def zone_key(settings):
    """字幕版面用的平台鍵：一個平台＝原鍵；多個＝'ig+tiktok'（共同安全框，見 zone_rect／under_band）。"""
    return '+'.join(plat_list(settings))


def zone_rect(key):
    """平台鍵（可用 + 串多個）→ 安全框；多個＝交集（一支檔案在每個平台都不被介面蓋到）。monitor.js capZone 同一算法。"""
    ks = [k for k in str(key or '').split('+') if k in ZONES] or ['ig']
    Z = [ZONES[k] for k in ks]
    return {'top': max(z['top'] for z in Z), 'bot': min(z['bot'] for z in Z), 'l': max(z['l'] for z in Z), 'r': min(z['r'] for z in Z),
            'rc': min(z['rc'] for z in Z), 'rcTop': min(z['rcTop'] for z in Z)}


def under_band(key):
    """「安全框下方」字幕帶：多個平台＝每個平台都看得到的範圍——下緣取最高的那個（不壓任何平台的帳號列），上緣取最低要求，中心夾在帶內。"""
    ks = [k for k in str(key or '').split('+') if k in UNDER] or ['ig']
    U = [UNDER[k] for k in ks]
    top, bot = min(u['top'] for u in U), min(u['bot'] for u in U)
    return {'top': top, 'bot': bot, 'cy': min(max(min(u['cy'] for u in U), top), bot)}


MARGIN = 24
LAND_CAP_W = 0.70   # 橫式字幕一行最寬（畫面寬比例）
_CT = caption_style.table()
PRESETS = {k: dict(v, fill=tuple(v['fill'])) for k, v in _CT['presets'].items()}   # 1080 寬基準：字級 px、描邊 px、字色、粗體、底框（core/caption_styles.json，跟訪談共用）
LINE_GAP = _CT['line_gap']      # 行距（字級的比例）
BOX_PAD = tuple(_CT['box_pad'])   # 底框左右／上下留白（1080 基準）
BOX_ALPHA = _CT['box_alpha']
ASS_FS = _CT['ass_fs']      # Pillow 字級 px → libass \fs（PingFang，mpv 實測對齊寬度；monitor.js 平台模擬用 1.22 是另一回事）
DEFAULT_SETTINGS = {'captions': {'enabled': True, 'source': 'manual', 'style': {'preset': 'clean', 'pos': 'under', 'size': 1}},
                    'audio': {'duck': True, 'duck_db': -10, 'loudnorm': True, 'lufs': -14, 'music_fade_in': 0.3},
                    'export': {'preset': 'ig', 'cover_t': None}}
WARN = []


def deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(out.get(k), dict) and isinstance(v, dict) else v
    return out


def load_settings(proj):
    use_project(proj)
    f = common.rpath(proj, 'settings.json')
    try:
        with open(f, encoding='utf-8') as fh: d = json.load(fh)
    except FileNotFoundError: d = {}
    except Exception as e: WARN.append('reel/settings.json 讀不到（%s），用預設值' % e); d = {}
    st = deep_merge(DEFAULT_SETTINGS, d if isinstance(d, dict) else {})
    cs = st.get('captions') or {}
    if cs.get('tr') is True: cs['_tr'] = caption_style.tr_load(proj)   # B3：翻譯開關開＝帶譯文快取（captions/captions_tr.json，跟訪談同一份、鍵＝原文雜湊）給 caption_items 換字；關＝沒有 _tr＝原文
    else: cs.pop('tr', None)
    return st

# ---------- 間隙（reelgap）：片段 gap_s＝這段前面的空白秒數（第一段＝開頭留空）。版面規則＝前端 store.layoutOf：
#   第 0 段起點＝gap_s；第 i 段 gap_s>0 → 起點＝上一段結尾＋gap_s、溶接不重疊（當硬切）；gap_s=0 照舊 ----------
ORIGIN_ZERO = False   # 監視器預覽檔／封面（reel_render --preview／--cover）：用時間軸秒＝原點 0


def gap_of(it):
    try: g = float((it or {}).get('gap_s') or 0)
    except (TypeError, ValueError, AttributeError): return 0.0
    return min(36000.0, g) if g == g and g > 1e-6 else 0.0


def legacy_lead(settings):
    """舊檔 settings.lead_s（開頭留空；reel_data 讀專案時會搬到第一段 gap_s）。"""
    try: v = float((settings or {}).get('lead_s') or 0)
    except (TypeError, ValueError): return 0.0
    return min(3600.0, v) if v == v and v > 0 else 0.0


def fill_lead(story, settings):
    """舊專案還沒遷移（沒開過編輯器就輸出）：settings 有 lead_s 而第一段沒 gap_s＝當第一段的 gap_s（不寫檔）。"""
    ld = legacy_lead(settings)
    if ld and story and isinstance(story[0], dict) and 'gap_s' not in story[0]: return [dict(story[0], gap_s=ld)] + list(story[1:])
    return story


def origin_of(story, settings):
    """輸出原點（時間軸秒）＝第一段起點；輸出範圍生效（range_on 不是 False 且有入點）而且入點更早（在開頭空白裡）＝入點。"""
    story = fill_lead(story, settings)
    o = gap_of(story[0]) if story else legacy_lead(settings)
    rg = (settings or {}).get('range')
    if ((settings or {}).get('export') or {}).get('range_on') is not False and isinstance(rg, dict) and rg.get('in_s') is not None:
        try: v = float(rg['in_s'])
        except (TypeError, ValueError): return o
        if v == v: o = min(o, max(0.0, v))
    return o


def rebase_story(story, origin):
    """第一段的 gap_s 改成相對輸出原點（起點在 [原點, 第一段) 的空白才留著）。"""
    if not story: return story
    first = dict(story[0]); g = max(0.0, gap_of(first) - origin)
    if g > 1e-6: first['gap_s'] = g
    else: first.pop('gap_s', None)
    if gap_of(story[0]) and isinstance(first.get('trans_in'), dict) and first['trans_in'].get('type') == 'dissolve': first.pop('trans_in')
    return [first] + list(story[1:])


def read_story(proj):
    try:
        with open(common.rpath(proj, 'story.json'), encoding='utf-8') as f: j = json.load(f)
    except Exception: return []
    st = j.get('story', []) if isinstance(j, dict) else j
    return [x for x in st if isinstance(x, dict)] if isinstance(st, list) else []


def lead_s(proj):
    """輸出原點（時間軸秒）：成片第 0 格對到時間軸的哪一秒。各輸出腳本把「時間軸絕對秒」的東西（音樂、旁白、字卡、疊加）減掉它。預覽／封面＝0。"""
    if ORIGIN_ZERO: return 0.0
    st = load_settings(proj)
    return origin_of(read_story(proj), st)


def shift_items(items, sh, src_in=False):
    """把時間軸絕對秒（start_s）往前挪 sh 秒（留空開頭、輸出範圍起點）。挪到負的＝頭被切掉：有素材入點（in_s；音樂／旁白／疊加）就往後推（疊加乘速度），有 dur（字卡／疊加）就縮短、沒了就丟掉。sh≤0＝原樣。"""
    if not sh or sh <= 0: return items
    out = []
    for x in items:
        y = dict(x); s0 = float(y.get('start_s') or 0) - sh
        if s0 < 0:
            cut = -s0; s0 = 0.0
            if src_in or 'in_s' in y: y['in_s'] = round(float(y.get('in_s') or 0) + cut * (float(y.get('speed') or 1) if 'dur' in y else 1.0), 4)
            if y.get('dur') is not None:
                y['dur'] = round(float(y['dur']) - cut, 4)
                if y['dur'] <= 1e-6: continue
        y['start_s'] = round(s0, 4); out.append(y)
    return out


def export_range(proj, fps, total_frames):
    """輸出範圍（reel/settings.json：range{in_s,out_s}＝時間軸秒；export.range_on 不是 False＝只輸出範圍）→ 成片幀區間 (f0, f1)（成片＝從輸出原點 lead_s 起算）；
    f1 可超過 total_frames（出點在最後一段之後＝呼叫端補黑）。沒設、關掉、或等於整支＝None。小於 1 格或整個在結尾之後＝None 並警告。"""
    st = load_settings(proj); rg = st.get('range')
    if (st.get('export') or {}).get('range_on') is False or not isinstance(rg, dict) or (rg.get('in_s') is None and rg.get('out_s') is None): return None
    org = lead_s(proj)
    def _f(v, d):
        try: return d if v is None else int(round((float(v) - org) * fps))
        except Exception: return d
    f0 = max(0, _f(rg.get('in_s'), 0)); f1 = max(0, _f(rg.get('out_s'), total_frames))
    if f1 - f0 < 1 or f0 >= total_frames: WARN.append(common.msg('ex.226')); return None
    return None if (f0, f1) == (0, total_frames) else (f0, f1)



# ---------- 字型 ----------
_fc = {}
def _font_candidates(bold):
    if sys.platform == 'darwin':
        pf = sorted(glob.glob('/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*/AssetData/PingFang.ttc')) + ['/System/Library/Fonts/PingFang.ttc']
        want = ('PingFang TC', 'Semibold' if bold else 'Medium')
        for p in pf: yield p, want
        yield '/System/Library/Fonts/Hiragino Sans GB.ttc', ('Hiragino Sans GB', 'W6' if bold else 'W3')
        yield '/System/Library/Fonts/STHeiti Medium.ttc', ('Heiti TC', None)
    elif os.name == 'nt':
        fd = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
        if bold: yield os.path.join(fd, 'msjhbd.ttc'), (None, None)
        yield os.path.join(fd, 'msjh.ttc'), (None, None)
        yield os.path.join(fd, 'msyh.ttc'), (None, None)
    else:
        for p in glob.glob('/usr/share/fonts/**/NotoSansCJK*.tt[cf]', recursive=True): yield p, ('Noto Sans CJK TC', 'Bold' if bold else 'Regular')


def font(px, bold=False, fid=None):
    """回 (ImageFont, 字型說明)。fid＝內建字體 id（core/fonts.json，字體資料夾有才算）→ 直接載該檔；否則系統中文字型。找不到中文字型 → Pillow 預設字型＋warning（中文會變方塊）。"""
    from PIL import ImageFont
    e = caption_style.font_entry(fid) if fid else None
    key = (int(px), bool(bold), e['id'] if e else None)
    if key in _fc: return _fc[key]
    if e:
        try:
            f = ImageFont.truetype(caption_style.font_path(e), int(px)); _fc[key] = (f, '%s（內建）' % e['family'])
            if e.get('cjk') is False: f.kfb = _font_fb(px, bold)          # win87：這套沒有中文 → 掛後備字型（tlen／dtext／tbbox 分段用）
            elif e.get('part'): f.kfb = _font_fb(px, bold); f.kinfo = caption_style._sfnt(caption_style.font_path(e))   # jpfonts：中文字形不齊（日文字體）→ 只有這套缺的漢字走後備
            return _fc[key]
        except Exception: pass                                             # 檔案壞了／讀不到 → 退回系統預設
    for path, (fam, sty) in _font_candidates(bold):
        if not os.path.exists(path): continue
        best = None
        for i in range(32):
            try: f = ImageFont.truetype(path, int(px), index=i)
            except Exception: break
            n = f.getname()
            if best is None: best = (f, '%s %s' % n)
            if (fam is None or n[0] == fam) and (sty is None or n[1] == sty): best = (f, '%s %s' % n); break
        if best: _fc[key] = best; return best
    msg = '找不到中文字型（Mac：PingFang／Hiragino；Windows：msjh.ttc），改用 Pillow 預設字型，中文可能顯示成方塊'
    if msg not in WARN: WARN.append(msg)
    try: f = ImageFont.load_default(size=int(px))
    except TypeError: f = ImageFont.load_default()
    _fc[key] = (f, 'Pillow default'); return _fc[key]


def _font_fb(px, bold=False):
    """win87 缺字後備：fonts.json fallback_cjk 第一個檔案在的（Noto Sans TC Bold → 源樣圓體）；都沒有＝系統中文字型（font() 不帶 fid）。"""
    from PIL import ImageFont
    e = caption_style.font_fallback()
    if e:
        try: return ImageFont.truetype(caption_style.font_path(e), int(px))
        except Exception: pass
    return font(px, bold)[0]


# win87：字體沒有中文時（font() 掛了 f.kfb），漢字那幾段用後備字型量寬／畫字。漢字範圍＝caption_style.CJK_RE（＝tlshared.js，監視器 libass 用 \fn 切換同一段）。
# 一律以主字體的基線對齊（Pillow anchor 只支援這裡用到的 la／mm／ls 系列）。沒掛後備＝原本的 Pillow 呼叫，結果逐位元不變。
def _fbruns(t, f=None):
    """[(片段, 是否用後備)]。f 掛了 kinfo（part 字體）＝只有字體缺的漢字標 True；否則漢字段整段 True。相鄰同旗標合併。"""
    info = getattr(f, 'kinfo', None); out = []
    if info is None:                                                   # 沒有中文的字體：原本的切法（漢字逐字一段），結果逐位元不變
        i = 0
        for m in caption_style.CJK_RE.finditer(t):
            if m.start() > i: out.append((t[i:m.start()], False))
            out.append((m.group(0), True)); i = m.end()
        if i < len(t): out.append((t[i:], False))
        return out
    for c in t:
        u = bool(caption_style.CJK_RE.match(c)) and (info is None or not caption_style._has(info, c))
        if out and out[-1][1] == u: out[-1] = (out[-1][0] + c, u)
        else: out.append((c, u))
    return out


def tlen(f, t):
    """字串寬（px）＝f.getlength，漢字段用後備字型量。"""
    fb = getattr(f, 'kfb', None)
    if not t: return 0.0
    if not fb or not caption_style.CJK_RE.search(t): return f.getlength(t)
    return sum((fb if u else f).getlength(x) for x, u in _fbruns(t, f))


def _fbbase(f, t, x, y, anchor):
    asc, desc = f.getmetrics(); h, v = (anchor or 'la')[0], (anchor or 'la')[1]
    W = tlen(f, t)
    x0 = x - W / 2 if h == 'm' else x - W if h == 'r' else x
    base = y + (asc - desc) / 2 if v == 'm' else y + asc if v == 'a' else y - desc if v == 'd' else y
    return x0, base


def dtext(d, xy, t, f, anchor=None, **kw):
    """= d.text(xy, t, font=f, anchor=anchor, **kw)；漢字段換後備字型、接著畫在同一條基線上。"""
    fb = getattr(f, 'kfb', None)
    if not fb or not caption_style.CJK_RE.search(t or ''): return d.text(xy, t, font=f, anchor=anchor, **kw)
    x, base = _fbbase(f, t, xy[0], xy[1], anchor)
    for s_, u in _fbruns(t, f):
        ff = fb if u else f; d.text((x, base), s_, font=ff, anchor='ls', **kw); x += ff.getlength(s_)


def tbbox(t, f):
    """= ImageDraw.textbbox((0, 0), t, font=f)（anchor la）；有後備＝各段聯集。"""
    from PIL import Image, ImageDraw
    dd = ImageDraw.Draw(Image.new('L', (1, 1))); fb = getattr(f, 'kfb', None)
    if not fb or not caption_style.CJK_RE.search(t or ''): return dd.textbbox((0, 0), t, font=f)
    x, base = _fbbase(f, t, 0, 0, 'la'); bb = None
    for s_, u in _fbruns(t, f):
        ff = fb if u else f; b = dd.textbbox((x, base), s_, font=ff, anchor='ls'); x += ff.getlength(s_)
        bb = b if bb is None else (min(bb[0], b[0]), min(bb[1], b[1]), max(bb[2], b[2]), max(bb[3], b[3]))
    return bb


# ---------- 版面 ----------
def norm_style(st):
    st = dict(st or {})
    pre = st.get('preset') if st.get('preset') in PRESETS else 'clean'
    pos = st.get('pos') if st.get('pos') in ('under', 'bottom', 'center', 'top', 'custom') else 'under'
    try: size = min(1.6, max(0.6, float(st.get('size') or 1)))
    except Exception: size = 1.0
    out = {'preset': pre, 'pos': pos, 'size': size}
    if isinstance(st.get('font'), str) and caption_style.font_entry(st['font']): out['font'] = st['font']   # 內建字體 id；沒選或這台沒放字體＝不帶＝系統預設
    c = _hex(st.get('color'))                                         # 字色覆蓋（W3 #12，#RRGGBB；沒有＝preset 的顏色）
    if c: out['color'] = '#%02X%02X%02X' % c
    if st.get('bw') is not None:                                      # fx2 #18 邊框寬度覆蓋（1080 基準 px，×size；沒有＝preset 的 stroke）
        try: out['bw'] = min(20.0, max(0.0, float(st['bw'])))
        except Exception: pass
    c = _hex(st.get('bc'))                                            # fx2 #18 邊框顏色覆蓋（沒有＝黑／preset 的 stroke_fill）
    if c: out['bc'] = '#%02X%02X%02X' % c
    if pos == 'custom':
        try: out['x'] = min(float(BASE_W), max(0.0, float(st.get('x', BASE_W / 2)))); out['y'] = min(float(BASE_H), max(0.0, float(st.get('y', BASE_H * 1340 / 1920.0))))
        except Exception: out['pos'] = 'under'
    return out


_CS_WARNED = []
def style_for(item, settings):
    # kacha-49（2026-11-16 作者）：字幕不跟單一素材——片段自己的 caption_style（舊專案的單段覆寫）讀到就忽略、只記一次 log，資料不刪
    g = ((settings.get('captions') or {}).get('style')) or {}
    if isinstance((item or {}).get('caption_style'), dict) and (item or {}).get('caption_style') and not _CS_WARNED:
        _CS_WARNED.append(1); print('[字幕] 片段有舊的單段字幕樣式（caption_style），已忽略、改用整支影片的字幕樣式（資料保留）', file=sys.stderr, flush=True)
    return norm_style(g)


def _wrap(text, f, maxw, stroke):
    """自動換行：中日文逐字斷、英數字以詞為單位；手動 \\n 保留。標點不放行首。"""
    import re
    lines = []
    for para in str(text).replace('\r', '').split('\n'):
        para = para.strip()
        if not para: continue
        toks = re.findall(r'[A-Za-z0-9_\-\'\.,!?%#@&+/:]+\s*|\s+|.', para)
        cur = ''
        for tk in toks:
            trial = cur + tk
            if cur and tlen(f, trial.rstrip()) + 2 * stroke > maxw:
                if tk.strip() and tk[0] in '，。、！？：；」』）,.!?:;)》…' and len(cur) > 1:   # 避頭點：把上一行最後一字帶下來
                    lines.append(cur[:-1].rstrip()); cur = cur[-1] + tk.lstrip()
                else:
                    lines.append(cur.rstrip()); cur = tk.lstrip()
            else: cur = trial
        if cur.strip(): lines.append(cur.rstrip())
    return lines


def layout(text, style, zone='ig'):
    """1080×1920 基準的版面：回 {lines:[{text,cx,cy,w}], fs, stroke, box:[x0,y0,x1,y1]（整塊）, preset…}；沒字回 None。"""
    if landscape() and not isinstance(zone, dict): zone = zone_for({}, BASE_W, BASE_H)   # 橫式沒有直式平台介面
    st = norm_style(style); P = PRESETS[st['preset']]; Z = zone if isinstance(zone, dict) else zone_rect(zone)
    HB = Z.get('h', BASE_H); MID = Z.get('w', 1080) / 2.0
    fs = int(round(P['fs'] * st['size'])); stroke = int(round((st['bw'] if 'bw' in st else P['stroke']) * st['size']))
    f, _ = font(fs, P['bold'], st.get('font'))
    padx = BOX_PAD[0] * st['size'] if P['box'] else 0
    wide = min(MID - Z['l'], Z['r'] - MID) * 2 - 2 * MARGIN                 # 以畫面中線置中、在安全框左右內
    narrow = min(MID - Z['l'], Z['rc'] - MID) * 2 - 2 * MARGIN              # 也不碰右側按鈕欄
    if 'w' in Z: wide = narrow = min(wide, LAND_CAP_W * Z['w'])             # 橫式：一行最寬佔畫面 70%（同訪談 talk.width_landscape）
    asc, desc = f.getmetrics(); lh = asc + desc; gap = int(round(fs * LINE_GAP)); pady = BOX_PAD[1] * st['size'] if P['box'] else 0
    U = None if isinstance(zone, dict) else under_band(zone)
    pos = st['pos'] if not (st['pos'] == 'under' and U is None) else 'bottom'   # 1:1／4:5 沒有平台介面 → 安全框下方＝下
    cx0 = float(MID)
    if pos == 'under': cx0 = (Z['l'] + Z['rc']) / 2; wide = (Z['rc'] - Z['l']) - 2 * MARGIN   # 安全框外側：右側按鈕欄還在旁邊 → 左緣～按鈕欄之間置中
    elif pos == 'custom': cx0 = st['x']

    def build(maxw):
        ls = _wrap(text, f, maxw - 2 * padx, stroke)
        if len(ls) > 1:                                                    # 平衡行長：找「行數不變」的最窄寬度（避免最後一行只剩一兩個字）
            lo, hi = 0.4 * maxw, maxw
            for _ in range(12):
                mid = (lo + hi) / 2
                if len(_wrap(text, f, mid - 2 * padx, stroke)) <= len(ls): hi = mid
                else: lo = mid
            ls = _wrap(text, f, hi - 2 * padx, stroke)
        hh = len(ls) * lh + (len(ls) - 1) * gap + 2 * stroke + 2 * pady
        return ls, hh
    maxw = wide; ls, hh = build(maxw)
    if not ls: return None

    def place(hh):
        if pos == 'top': y0 = Z['top'] + MARGIN
        elif pos == 'center': y0 = HB / 2 - hh / 2
        elif pos == 'under':                                               # 中心 cy、夾在 top～bot 帶內；帶子比字塊矮 → 貼帶子下緣（不壓帳號列）
            y0 = min(max(U['cy'] - hh / 2, U['top']), U['bot'] - hh)
        elif pos == 'custom': y0 = st['y'] - hh / 2
        else: y0 = Z['bot'] - MARGIN - hh
        return y0
    y0 = place(hh)
    if pos in ('bottom', 'center', 'top') and y0 + hh > Z['rcTop']:       # 伸進右欄高度 → 用窄寬重排
        maxw = narrow; ls, hh = build(maxw); y0 = place(hh)
        if pos == 'center' and y0 + hh > Z['rcTop']: y0 = max(Z['top'] + MARGIN, Z['rcTop'] - hh)
    if pos in ('bottom', 'center', 'top'): y0 = max(Z['top'] + MARGIN, y0)
    else: y0 = min(max(0, y0), HB - hh)
    lines = []; y = y0 + stroke + pady
    for t in ls:
        w = tlen(f, t)
        lines.append({'text': t, 'cx': cx0, 'cy': y + lh / 2, 'w': w, 'top': y})
        y += lh + gap
    bw = max(l['w'] for l in lines) + 2 * stroke + 2 * padx
    return {'lines': lines, 'fs': fs, 'stroke': stroke, 'lh': lh, 'asc': asc, 'preset': st['preset'], 'pos': st['pos'], 'size': st['size'], 'font': st.get('font'), 'color': st.get('color'), 'bc': st.get('bc'),
            'box': [cx0 - bw / 2, y0, cx0 + bw / 2, y0 + hh], 'maxw': maxw, 'P': P, 'padx': padx, 'pady': pady}


def max_units(style, zone='ig'):
    """這個樣式／位置一行放得下幾個字寬（中文 1、英數 0.55）：版面寬扣描邊與底框留白 ÷ 字級（一行的探針版面，決定寬／窄版）。"""
    L = layout('國', style, zone)
    if not L: return 12
    return max(4, int((L['maxw'] - 2 * L['stroke'] - 2 * L['padx']) // L['fs']))


def variety_sprite(text, f, fs, stroke, P):
    """綜藝字卡（v1 畫法）：粗黑體、橘色斜切雙色、深咖啡粗描邊、立體陰影、字身略斜。回 RGBA（已裁到內容）。"""
    from PIL import Image, ImageDraw
    sw = max(2, stroke); dep = max(3, int(fs * 0.07)); pad = sw + dep + 10
    dark = tuple(P.get('stroke_fill') or (58, 34, 22)); c1 = tuple(P['fill']); c2 = tuple(P.get('fill2') or c1); sh = float(P.get('shear', 0.14))
    l, t_, r, b = tbbox(text, f)
    w, h = r - l + pad * 2 + int(fs * 0.3), b - t_ + pad * 2
    fill = Image.new('L', (w, h), 0); dtext(ImageDraw.Draw(fill), (pad - l, pad - t_), text, f, fill=255)
    stro = Image.new('L', (w, h), 0); dtext(ImageDraw.Draw(stro), (pad - l, pad - t_), text, f, fill=255, stroke_width=sw, stroke_fill=255)
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    for k in range(dep, 0, -1): out.paste(Image.new('RGBA', (w, h), dark + (255,)), (int(k * 0.5), k), stro)
    out.paste(Image.new('RGBA', (w, h), dark + (255,)), (0, 0), stro)
    g = Image.new('RGBA', (w, h), c1 + (255,)); ImageDraw.Draw(g).polygon([(0, h * 0.62), (w, h * 0.30), (w, h), (0, h)], fill=c2 + (255,))
    out.paste(g, (0, 0), fill)
    out = out.transform((w + int(h * sh), h), Image.AFFINE, (1, sh, -h * sh, 0, 1, 0), Image.BICUBIC)
    bb = out.getbbox()
    return out.crop(bb) if bb else out


def render_png(text, style, W, H, out_path, zone='ig'):
    """畫一張字幕 PNG（RGBA，只裁到字塊範圍）→ {png, x, y, w, h}（實際輸出像素座標，W×H 畫面）；沒字回 None。同內容重複呼叫直接沿用檔案。"""
    from PIL import Image, ImageDraw
    L = layout(text, style, zone)
    if not L: return None
    k = W / BASE_W
    P = L['P']; fs = max(8, int(round(L['fs'] * k))); stroke = int(round(L['stroke'] * k))
    if _hex(L.get('color')): P = dict(P, fill=_hex(L['color']))      # 字色覆蓋（字卡與字幕共用的顏色選擇，W3）
    edge = _hex(L.get('bc')) or (0, 0, 0)                              # fx2 #18 邊框顏色
    if _hex(L.get('bc')): P = dict(P, stroke_fill=edge)
    f, _ = font(fs, P['bold'], L.get('font'))
    bx0, by0, bx1, by1 = [v * k for v in L['box']]
    pad = 4 + stroke + (int(fs * 0.25) if P.get('variety') else 0)
    x0, y0 = max(0, int(bx0) - pad), max(0, int(by0) - pad); x1, y1 = min(W, int(bx1 + 0.999) + pad), min(H, int(by1 + 0.999) + pad)
    x0 -= x0 % 2; y0 -= y0 % 2                                             # overlay 起點取偶數（4:2:0 色度對齊）
    im = Image.new('RGBA', (x1 - x0, y1 - y0), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if P['box']:
        r = int(round(14 * k * L['size']))
        for ln in L['lines']:
            lw = ln['w'] * fs / L['fs']
            px, py = L['padx'] * k, L['pady'] * k
            lt = ln['top'] * k; lb = lt + L['lh'] * k
            d.rounded_rectangle([ln['cx'] * k - lw / 2 - px - x0, lt - py - y0, ln['cx'] * k + lw / 2 + px - x0, lb + py - y0], radius=r, fill=(0, 0, 0, int(255 * BOX_ALPHA)))
    for ln in L['lines']:
        cx, cy = ln['cx'] * k - x0, ln['cy'] * k - y0
        if P.get('variety'):
            sp = variety_sprite(ln['text'], f, fs, stroke, P)
            lay = Image.new('RGBA', im.size, (0, 0, 0, 0)); lay.paste(sp, (int(round(cx - sp.width / 2)), int(round(cy - sp.height / 2)))); im.alpha_composite(lay)
            continue
        if stroke:   # 淡陰影讓亮底也看得清楚
            dtext(d, (cx + 2 * k + 1, cy + 3 * k + 1), ln['text'], f, anchor='mm', fill=(0, 0, 0, 90), stroke_width=stroke, stroke_fill=(0, 0, 0, 90))
        dtext(d, (cx, cy), ln['text'], f, anchor='mm', fill=P['fill'] + (255,), stroke_width=stroke, stroke_fill=edge + (255,))
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    im.save(out_path)
    return {'png': out_path, 'x': x0, 'y': y0, 'w': im.width, 'h': im.height}


# ---------- 字卡（kacha-44，2026-11-16 作者：「追加字卡功能，可以壓在畫面上出現，調整邊框粗細、顏色…字體要給它用…預設可選的特效」）----------
# 資料：<專案>/reel/cards.json {version, cards:[{id, start_s, dur, text, x, y, style:{…}, fx:{in, out}}]}（x／y＝字塊中心，1080×1920 基準）。
# 預覽（desktop/reel/monitor.js cardAss）與輸出（這裡 card_png／seg_cards）同一套版面與特效公式：
#   行高＝字級×CARD_LH、每行以 (x, 行中心) 置中；邊框＝描邊 bw px；底框＝整塊圓角矩形；陰影 soft＝黑 50% 偏移、3d＝邊框色往右下疊 4 層；雙色＝下半斜切換第二色。
#   特效＝card_state(u)：每一格算 {透明度, 縮放, 位移, 打到第幾字}；輸出逐格畫（相同狀態的連續格共用一張 PNG＋overlay enable），預覽每次時間更新照同一公式重畫 ASS（不用 \t，mpv osd 與 Mac ffmpeg 沒 libass 都一致）。
CARD_FX_IN = ('none', 'pop', 'type', 'fade', 'zoom', 'slide')
CARD_FX_OUT = ('none', 'fade')
# cardb2：v2 字卡的分層動態。進場 rise 分層上浮／write 書寫（由左揭開）／drop 掉落／stamp 蓋章；退場 sink 分層下沉淡出；循環 fx.loop（只在標了 lp 的圖層上動，沒有標＝整張字卡）。v1 字卡不吃這幾個值。
CARD_FX_IN2 = CARD_FX_IN + ('rise', 'write', 'drop', 'stamp')
CARD_FX_OUT2 = CARD_FX_OUT + ('sink',)
CARD_FX_LOOP = ('none', 'sway', 'spin', 'float', 'breathe')
CARD_SHADOW = ('none', 'soft', '3d')
CARD_IN_S, CARD_OUT_S, CARD_LH = 0.4, 0.3, 1.25
CARD_DEF = {'font': '', 'size': 96, 'color': '#FFFFFF', 'color2': '', 'bw': 4, 'bc': '#1A1A1A', 'box': False, 'box_color': '#000000', 'box_alpha': 0.6, 'radius': 16, 'shadow': 'soft'}


def _hex(c, d=None):
    s = str(c or '').strip().lstrip('#')
    if len(s) == 3: s = ''.join(ch * 2 for ch in s)
    try:
        if len(s) == 6: return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError: pass
    return d


def _num(v, d, lo, hi):
    try: x = float(v)
    except (TypeError, ValueError): return d
    if x != x: return d
    return min(hi, max(lo, x))


def card_style(st):
    """字卡樣式 → 乾淨 dict（缺的補預設、非法值退預設）。font＝內建字體 id（這台沒有＝''＝系統預設粗體）。"""
    st = st if isinstance(st, dict) else {}
    o = dict(CARD_DEF)
    f = st.get('font')
    o['font'] = f if isinstance(f, str) and f and caption_style.font_entry(f) else ''
    o['size'] = round(_num(st.get('size'), 96, 24, 400), 1)
    for k, d in (('color', '#FFFFFF'), ('bc', '#1A1A1A'), ('box_color', '#000000')):
        c = _hex(st.get(k)); o[k] = '#%02X%02X%02X' % c if c else d
    c2 = _hex(st.get('color2')); o['color2'] = '#%02X%02X%02X' % c2 if c2 else ''
    o['bw'] = round(_num(st.get('bw'), 4, 0, 40), 1)
    o['box'] = bool(st.get('box'))
    o['box_alpha'] = round(_num(st.get('box_alpha'), 0.6, 0, 1), 2)
    o['radius'] = round(_num(st.get('radius'), 16, 0, 80), 1)
    o['shadow'] = st.get('shadow') if st.get('shadow') in CARD_SHADOW else 'soft'
    return o


# ---------- 關鍵幀（kacha-56）：kf＝{屬性: [{t, v, ease}]}；t＝片段（字卡）內秒數，ease＝inout（緩入緩出，預設）｜linear｜in（緩入 u²）｜out（緩出 u(2−u)）（P2b 加 in／out），管「這個點到下一個點」 ----------
KF_EASES = ('linear', 'in', 'out', 'inout')   # 不認得的值＝inout（舊檔只有 inout／linear，照舊）
ZOOM_MAX = 8.0   # 構圖縮放上限單一來源（11/29 zoom8；JS 端 tlshared.js ZMAX 要同值，tests/test_zoom_max.py 對拍）：關鍵幀存檔夾值、reel_edit.ZOOM、輸出 zoompan 都引用
KF_STORY = {'cx': (0.0, 1.0), 'cy': (0.0, 1.0), 'zoom': (1.0, ZOOM_MAX), 'gain_db': (-60.0, 12.0), 'rot': (-180.0, 180.0)}
KF_CARD = {'x': (0.0, 1080.0), 'y': (0.0, 1920.0), 'size': (20.0, 300.0), 'opacity': (0.0, 1.0), 'rot': (-180.0, 180.0)}


def clean_kf(kf, allowed, warns=None, tag=''):
    """合法的關鍵幀原樣保留（依 t 排序、值夾到範圍、t<0 或不是數字的點丟掉）；全空回 None。"""
    if not isinstance(kf, dict): return None
    out = {}
    for k, L in kf.items():
        if k not in allowed or not isinstance(L, list): continue
        lo, hi = allowed[k]; pts = []
        for p in L:
            try: t, v = float(p['t']), float(p['v'])
            except Exception: continue
            if not (t >= 0) or t > 36000 or v != v: continue
            pts.append({'t': round(t, 3), 'v': round(min(hi, max(lo, v)), 4), 'ease': p.get('ease') if p.get('ease') in KF_EASES else 'inout'})
        pts.sort(key=lambda q: q['t'])
        if pts: out[k] = pts
        elif warns is not None: warns.append('%s kf.%s 沒有合法的點，略過' % (tag, k))
    return out or None


def kf_eval(L, t, fb):
    """= tlshared.js KF.eval：第一點之前＝第一點值、最後一點之後＝最後一點值，中間線性／緩入緩出補間。"""
    if not L: return fb
    if t <= L[0]['t']: return float(L[0]['v'])
    n = len(L)
    if t >= L[n - 1]['t']: return float(L[n - 1]['v'])
    i = 0
    while i < n - 2 and t >= L[i + 1]['t']: i += 1
    a, b = L[i], L[i + 1]; d = b['t'] - a['t']
    if not d > 1e-9: return float(b['v'])
    return float(a['v']) + (float(b['v']) - float(a['v'])) * kf_ease(a.get('ease'), (t - a['t']) / d)


def kf_ease(e, u):
    """= tlshared.js KF.ease：linear＝u、in＝u²、out＝u(2−u)、其他（inout）＝smoothstep。"""
    if e == 'linear': return u
    if e == 'in': return u * u
    if e == 'out': return u * (2 - u)
    return u * u * (3 - 2 * u)


def kf_ease_expr(e, u):
    """kf_ease 的 ffmpeg 表達式版（u＝已夾在 0～1 的子表達式）。"""
    if e == 'linear': return u
    if e == 'in': return '(%s*%s)' % (u, u)
    if e == 'out': return '(%s*(2-%s))' % (u, u)
    return '(%s*%s*(3-2*%s))' % (u, u, u)


def kf_expr(L, var, fb, scale=1.0):
    """= kf_eval 的 ffmpeg 表達式（巢狀 if／lt）：var＝時間變數名（'t' 或 '(on/30)'），scale＝var 秒數乘幾倍才是關鍵幀的 t（例：crop 的 t 是素材秒，要乘 1/速度）。
    只含數字、var、+ - * / if lt clip，可放進單引號包住的濾鏡選項。"""
    if not L: return '%.6f' % fb
    f = lambda x: ('%.6f' % x).rstrip('0').rstrip('.') or '0'
    T = '(%s*%s)' % (var, f(scale)) if abs(scale - 1.0) > 1e-9 else var
    n = len(L); e = f(float(L[n - 1]['v']))
    for i in range(n - 2, -1, -1):
        a, b = L[i], L[i + 1]; d = b['t'] - a['t']
        if not d > 1e-9: continue
        u = kf_ease_expr(a.get('ease'), 'clip((%s-%s)/%s,0,1)' % (T, f(a['t']), f(d)))
        seg = '(%s+(%s)*%s)' % (f(float(a['v'])), f(float(b['v']) - float(a['v'])), u)
        e = 'if(lt(%s,%s),%s,%s)' % (T, f(b['t']), seg, e)
    return 'if(lt(%s,%s),%s,%s)' % (T, f(L[0]['t']), f(float(L[0]['v'])), e)


# ---------- 變速曲線（W5 #20，CapCut 式）：片段 curve＝{'pts': [[u, v], …], 'preset': 名稱}；u＝素材位置 0～1（入點→出點），v＝速度 0.1～10×。
#   點之間在 log2(v) 上用餘弦平滑內插（點上斜率 0，拖點＝整條平滑跟著動）。切成 CURVE_N 等分素材段，每段輸出秒＝素材秒×平均(1/v)（每段取 CURVE_M 個中點）。
#   片段 speed＝平均速度＝(出點−入點)／總輸出秒 → 時間軸、總長、幀數照舊用 speed 算，跟曲線一致。前端 tlshared.js TLSHARED.SPEEDCURVE 同一套公式（改一邊要改另一邊）。
CURVE_V = (0.1, 10.0); CURVE_N = 32; CURVE_M = 8; CURVE_MAXPTS = 10


def clean_curve(c, warns=None, tag=''):
    """→ 合法的 curve dict 或 None。點依 u 排序、頭尾補成 0／1、v 夾 0.1～10、最多 10 點。"""
    if not isinstance(c, dict) or not isinstance(c.get('pts'), list): return None
    pts = []
    for p in c['pts']:
        try: u, v = float(p[0]), float(p[1])
        except Exception: continue
        if not (math.isfinite(u) and math.isfinite(v)): continue
        pts.append([round(min(1.0, max(0.0, u)), 4), round(min(CURVE_V[1], max(CURVE_V[0], v)), 3)])
    pts.sort(key=lambda x: x[0]); out = []
    for p in pts:
        if out and abs(p[0] - out[-1][0]) < 1e-3: out[-1] = p
        else: out.append(p)
    if len(out) < 2:
        if warns is not None: warns.append('%s 變速曲線少於 2 點，拿掉' % tag)
        return None
    out[0][0] = 0.0; out[-1][0] = 1.0
    if len(out) > CURVE_MAXPTS: out = out[:CURVE_MAXPTS - 1] + [out[-1]]
    r = {'pts': out}
    if isinstance(c.get('preset'), str) and c['preset']: r['preset'] = c['preset'][:20]
    return r


def curve_v(pts, u):
    """速度 v(u)：log2 空間的餘弦平滑內插。"""
    if u <= pts[0][0]: return pts[0][1]
    for i in range(1, len(pts)):
        u0, v0 = pts[i - 1]; u1, v1 = pts[i]
        if u <= u1:
            f = 0.0 if u1 <= u0 else (u - u0) / (u1 - u0); w = (1 - math.cos(math.pi * f)) / 2
            return 2 ** (math.log2(v0) + (math.log2(v1) - math.log2(v0)) * w)
    return pts[-1][1]


def curve_pieces(curve, a, b):
    """→ [(s0, s1, t0, t1)]：素材秒 a～b 切 CURVE_N 段，t＝片段內輸出秒（累積）。"""
    pts = curve['pts']; L = b - a; out = []; t = 0.0
    for k in range(CURVE_N):
        u0, u1 = k / CURVE_N, (k + 1) / CURVE_N
        inv = sum(1.0 / curve_v(pts, u0 + (j + 0.5) / CURVE_M * (u1 - u0)) for j in range(CURVE_M)) / CURVE_M
        d = L * (u1 - u0) * inv; out.append((a + L * u0, a + L * u1, t, t + d)); t += d
    return out


def curve_speed(curve, a, b):
    """平均速度＝素材長／總輸出秒（片段 speed 欄位存這個）。"""
    P = curve_pieces(curve, a, b); return (b - a) / P[-1][3] if P and P[-1][3] > 0 else 1.0


def curve_src2out(curve, a, b, s):
    """素材秒 s → 片段內輸出秒（段內線性）。"""
    for s0, s1, t0, t1 in curve_pieces(curve, a, b):
        if s <= s1 or s1 >= b - 1e-9: return t0 + (min(max(s, s0), s1) - s0) / (s1 - s0) * (t1 - t0) if s1 > s0 else t0
    return 0.0


def curve_setpts(curve, a, b):
    """ffmpeg setpts 表達式（輸入先 setpts=PTS-STARTPTS，T＝素材相對秒）：分段線性 F(T)。"""
    P = curve_pieces(curve, a, b); e = '%.6f+(T-%.6f)*%.8f' % (P[-1][2], P[-1][0] - a, (P[-1][3] - P[-1][2]) / max(1e-9, P[-1][1] - P[-1][0]))
    for s0, s1, t0, t1 in reversed(P[:-1]):
        e = 'if(lt(T,%.6f),%.6f+(T-%.6f)*%.8f,%s)' % (s1 - a, t0, s0 - a, (t1 - t0) / max(1e-9, s1 - s0), e)
    return "setpts='(%s)/TB'" % e


def clean_card(c, warns=None, tag='字卡'):
    """一張字卡 → 乾淨 dict；不是 dict 或沒有字＝None。v＝2（card87 字卡系統）走 clean_card_v2。"""
    if not isinstance(c, dict): return None
    if c.get('v') == 2 or (isinstance(c.get('layers'), list) and 'text' not in c): return clean_card_v2(c, warns, tag)
    txt = str(c.get('text') or '').replace('\r', '').strip('\n')
    if not txt.strip():
        if warns is not None: warns.append('%s 沒有文字，略過' % tag)
        return None
    fx = c.get('fx') if isinstance(c.get('fx'), dict) else {}
    out = {'id': str(c.get('id') or ''), 'start_s': round(_num(c.get('start_s'), 0, 0, 36000), 3), 'dur': round(_num(c.get('dur'), 3, 0.1, 600), 3), 'text': txt[:500],
           'x': round(_num(c.get('x'), BASE_W / 2, 0, BASE_W), 1), 'y': round(_num(c.get('y'), CARD_Y0, 0, BASE_H), 1), 'rot': round(((_num(c.get('rot'), 0, -3600, 3600) + 180) % 360) - 180, 2), 'style': card_style(c.get('style')),
           'fx': {'in': fx.get('in') if fx.get('in') in CARD_FX_IN else 'none', 'out': fx.get('out') if fx.get('out') in CARD_FX_OUT else 'none'}}
    if c.get('opacity') is not None: out['opacity'] = round(_num(c.get('opacity'), 1, 0, 1), 3)   # kacha-56：沒有＝1（舊專案輸出不變）
    kf = clean_kf(c.get('kf'), KF_CARD, warns, tag)
    if kf: out['kf'] = kf
    return out


# ---------- 字卡 v2（card87：字卡系統第一版，規格 knowledge/字卡系統_設計評估_2026-11-18.md §2、§8.4；樣板 core/card_templates/README.md）----------
# 一張 v2 字卡＝時間軸欄位（id／start_s／dur／x／y／rot／opacity／kf／fx 跟 v1 完全一樣）＋外觀：
#   v:2, tpl（樣板 key）, fields{欄位: 文字}, palette[色…]（$pN 指這裡）, stack{items,gap,align,x,y}, layers[…]（由下往上畫）, style{size: 大小 %（100＝樣板原尺寸；關鍵幀 size 同一個值）}
#   text＝欄位文字串起來（時間軸標籤、空白判斷用；存檔時重算）。
# 畫：App 的 desktop/reel/card_render.js（Canvas，監視器 overlay-add 與輸出 PNG 同一支）；Python 不畫 v2，只算「每格狀態」（v2_runs）跟 PNG 的鍵（v2_key）：
#   輸出前 App 先跑 reel_render.py --card-plan 拿到要畫的狀態清單 → card_render 畫成 <專案>/reel/_cards/<鍵>.png＋.json{x,y}（輸出像素左上角）→ seg_cards 依鍵取用；
#   沒有（純指令列沒開 App）＝這張略過＋WARN（裁示 #5）。v1 字卡照舊 Pillow（外觀不變）。
CARD_V2_FX_TEXT = ('fill', 'stroke', 'shadow', 'glow', 'inner', 'bevel', 'chroma', 'plate')
CARD_V2_FX_SHAPE = ('fill', 'stroke', 'shadow', 'glow', 'inner', 'glass')
CARD_V2_MAX = {'layers': 24, 'fx': 12, 'fields': 12, 'palette': 6, 'stops': 8, 'field_len': 200}
CARD_V2_DIR = '_cards'                    # <專案>/reel/_cards：App 畫好的 v2 字卡 PNG（鍵＝內容＋狀態＋輸出寬高）
CARD_V2_REN = 'cr2'                       # 渲染器版本（card_render.js VER）：畫法改了就換，舊 PNG 不沿用
_V2_ID = __import__('re').compile(r'^[A-Za-z0-9_.\-]{1,40}$')
_V2_HEX = __import__('re').compile(r'^#([0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$')
_V2_RGBA = __import__('re').compile(r'^rgba?\(\s*[0-9.]+\s*,\s*[0-9.]+\s*,\s*[0-9.]+\s*(,\s*[0-9.]+\s*)?\)$')
_V2_P = __import__('re').compile(r'^\$p([0-5])$')
_ASSET = {}


def _card_asset(name):
    """core/card_assets 的 shapes.json／stickers/index.json／textures/index.json（讀一次）。讀不到＝空表（v2 字卡照樣能存，畫的時候渲染器退回預設）。"""
    if name not in _ASSET:
        f = {'shapes': ('shapes.json', 'shapes', 'key'), 'stickers': (os.path.join('stickers', 'index.json'), 'stickers', 'id'), 'tex': (os.path.join('textures', 'index.json'), 'textures', 'id')}[name]
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'card_assets', f[0]), encoding='utf-8') as fh: _ASSET[name] = {x[f[2]]: x for x in json.load(fh)[f[1]]}
        except Exception: _ASSET[name] = {}
    return _ASSET[name]


def _v2_paint(p):
    """paint：'#hex'／'rgba()'／'$pN'／{linear:[角度, [[位置, 色]…]]}／{pattern:'dots'|'stripes', fg, bg, size}；不合法＝None。"""
    if isinstance(p, str):
        p = p.strip()
        return p if (_V2_HEX.match(p) or _V2_RGBA.match(p) or _V2_P.match(p)) else None
    if isinstance(p, dict) and isinstance(p.get('linear'), list) and len(p['linear']) == 2 and isinstance(p['linear'][1], list):
        st = []
        for q in p['linear'][1][:CARD_V2_MAX['stops']]:
            if isinstance(q, (list, tuple)) and len(q) == 2 and _v2_paint(q[1]) and isinstance(q[1], str): st.append([round(_num(q[0], 0, 0, 1), 4), q[1].strip()])
        return {'linear': [round(_num(p['linear'][0], 180, -360, 360), 2), st]} if len(st) >= 2 else None
    if isinstance(p, dict) and p.get('pattern') in ('dots', 'stripes'):
        o = {'pattern': p['pattern'], 'size': round(_num(p.get('size'), 10, 2, 80), 1)}
        for k, d in (('fg', '#000000'), ('bg', '#FFFFFF')): o[k] = p.get(k) if isinstance(p.get(k), str) and _v2_paint(p.get(k)) else d
        return o
    return None


def _v2_fx(L, allowed, warns=None, tag=''):
    """fx 陣列（由下往上）→ 乾淨陣列：不認得的 t 丟掉、數值夾到範圍（§8.4：最多 12 個、描邊 ≤40、模糊 ≤60、長陰影 ≤80）。"""
    out = []
    for e in (L if isinstance(L, list) else [])[:CARD_V2_MAX['fx']]:
        if not isinstance(e, dict) or e.get('t') not in allowed:
            if warns is not None and isinstance(e, dict): warns.append('%s 效果 %s 不認得，略過' % (tag, e.get('t')))
            continue
        t = e['t']; o = {'t': t}
        if e.get('on') is False: o['on'] = False
        if 'alpha' in e: o['alpha'] = round(_num(e.get('alpha'), 1, 0, 1), 3)
        for pk in ('paint', 'hi', 'lo', 'a', 'b'):
            if pk in e:
                v = _v2_paint(e[pk])
                if v is not None: o[pk] = v
        if t == 'stroke':
            o['w'] = round(_num(e.get('w'), 4, 0, 40), 2)
            if e.get('pos') in ('inside', 'center'): o['pos'] = e['pos']
        elif t == 'shadow':
            o['kind'] = e.get('kind') if e.get('kind') in ('soft', 'hard', 'long') else 'soft'
            if o['kind'] == 'long': o['len'] = round(_num(e.get('len'), 12, 0, 80), 1); o['angle'] = round(_num(e.get('angle'), 45, -360, 360), 1)
            else:
                o['dx'] = round(_num(e.get('dx'), 0, -200, 200), 2); o['dy'] = round(_num(e.get('dy'), 0, -200, 200), 2)
                if o['kind'] == 'soft': o['blur'] = round(_num(e.get('blur'), 8, 0, 60), 2)
        elif t == 'glow':
            o['mode'] = 'inner' if e.get('mode') == 'inner' else 'outer'; o['r'] = round(_num(e.get('r'), 12, 0, 60), 2); o['strength'] = round(_num(e.get('strength'), 1, 0.1, 4), 2)
        elif t == 'inner':
            o['dx'] = round(_num(e.get('dx'), 0, -200, 200), 2); o['dy'] = round(_num(e.get('dy'), 0, -200, 200), 2); o['blur'] = round(_num(e.get('blur'), 4, 0, 60), 2)
        elif t == 'bevel':
            o['d'] = round(_num(e.get('d'), 2, 0, 20), 2); o['blur'] = round(_num(e.get('blur'), 2, 0, 60), 2)
        elif t == 'chroma':
            o['dx'] = round(_num(e.get('dx'), 3, -60, 60), 2)
            if 'dy' in e: o['dy'] = round(_num(e.get('dy'), 0, -60, 60), 2)
        elif t == 'glass':   # cardb2 霧面玻璃：輸出時底下畫面模糊 blur px（1080 基準）＋ paint 染色（alpha）＋ edge 邊光＋ shine 上緣高光＋ grain 顆粒；預覽取不到底下畫面＝只畫染色層
            o['blur'] = round(_num(e.get('blur'), 22, 0, 80), 1); o['shine'] = round(_num(e.get('shine'), 0.5, 0, 1), 2); o['grain'] = round(_num(e.get('grain'), 0.25, 0, 1), 2)
            ed = _v2_paint(e.get('edge')) if 'edge' in e else None
            if ed is not None: o['edge'] = ed
        elif t == 'plate':
            pad = e.get('pad') if isinstance(e.get('pad'), (list, tuple)) and len(e.get('pad')) == 2 else [18, 8]
            o['pad'] = [round(_num(pad[0], 18, 0, 200), 1), round(_num(pad[1], 8, 0, 200), 1)]; o['r'] = round(_num(e.get('r'), 6, 0, 200), 1); o['skew'] = round(_num(e.get('skew'), 0, -1, 1), 3)
        if t in ('fill', 'stroke', 'glow', 'plate', 'glass') and 'paint' not in o: o['paint'] = '#FFFFFF' if t in ('fill', 'glass') else '#000000'
        out.append(o)
    return out


def _v2_shape_p(key, p):
    """形狀參數依 core/card_assets/shapes.json 白名單夾值（數字夾 min～max；seed 整數；字串選項與 tail 物件照型別收）。"""
    sh = _card_asset('shapes').get(key) or {}; out = {}
    for k, spec in (sh.get('params') or {}).items():
        if not isinstance(p, dict) or k not in p: continue
        v = p[k]
        if k == 'tail' and (v is None or isinstance(v, dict)):
            out[k] = None if v is None else {kk: round(_num(vv, 0, -1000, 1000), 3) for kk, vv in v.items() if kk in ('pos', 'len', 'width', 'bend', 'n', 'px')}
        elif isinstance(spec.get('default'), str) or k in ('body', 'ends', 'edges'):
            if isinstance(v, str) and len(v) <= 8: out[k] = v
        elif isinstance(spec.get('default'), list) or isinstance(v, list):
            if isinstance(v, list): out[k] = [round(_num(x, 0, spec.get('min', 0), spec.get('max', 200)), 2) for x in v[:4]]
        else:
            lo, hi = spec.get('min'), spec.get('max'); lo = -1000 if lo is None else lo; hi = 1000 if hi is None else hi; m = (hi - lo) * 0.5   # 範圍兩邊各放寬一半（樣板會用到略超出建議值的數，例：速度線 x0 −0.06）
            x = _num(v, spec.get('default') if isinstance(spec.get('default'), (int, float)) else 0, lo - m, hi + m)
            out[k] = int(round(x)) if k in ('seed', 'n') else round(x, 4)
    return out


def _v2_nums(src, keys, lo, hi):
    return [round(_num(v, 0, lo, hi), 3) for v in (src if isinstance(src, (list, tuple)) else [])[:keys]]


def _v2_layer(L, ids, warns=None, tag=''):
    """一個圖層 → 乾淨 dict；不認得的 type＝None。座標＝字卡中心為原點、1080 寬基準 px。"""
    if not isinstance(L, dict) or L.get('type') not in ('text', 'shape', 'sticker', 'ring'): return None
    lid = str(L.get('id') or '')
    if not _V2_ID.match(lid) or lid in ids: lid = 'L%d' % (len(ids) + 1)
    o = {'id': lid, 'type': L['type']}
    if L.get('on') is False: o['on'] = False
    for k, lo, hi in (('x', -2000, 2000), ('y', -2000, 2000), ('rot', -360, 360), ('alpha', 0, 1)):
        if k in L: o[k] = round(_num(L.get(k), 0 if k != 'alpha' else 1, lo, hi), 3)
    an = L.get('an')   # cardb2：分層動態——d＝這層進場延遲（秒，蓋過自動錯開）、still＝這層不跟著進退場動；lp＝這層吃 fx.loop（循環）
    if isinstance(an, dict):
        a2 = {}
        if an.get('d') is not None: a2['d'] = round(_num(an.get('d'), 0, 0, 3), 3)
        if an.get('still'): a2['still'] = True
        if a2: o['an'] = a2
    if L.get('lp'): o['lp'] = True
    if L['type'] in ('text', 'ring'):
        f = L.get('field'); o['field'] = f if isinstance(f, str) and _V2_ID.match(f) else 'title'
        fo = L.get('font'); o['font'] = fo if isinstance(fo, str) and _V2_ID.match(fo) else ''
        o['size'] = round(_num(L.get('size'), 80, 8, 600), 2); o['track'] = round(_num(L.get('track'), 0, -40, 200), 2)
        if 'skew' in L: o['skew'] = round(_num(L.get('skew'), 0, -45, 45), 2)
        if L.get('upper'): o['upper'] = True
        if L.get('wght') is not None: o['wght'] = int(round(_num(L.get('wght'), 400, 100, 900)))   # cardb1：字重（可變字型才有效果）、靠邊、多行、行高、逐字傾角
        if L.get('align') in ('left', 'right'): o['align'] = L['align']
        if L.get('multi'): o['multi'] = True
        if L['type'] == 'text':   # cardb2 自動填字：字太多時先換行（最多 maxl 行）、再縮字（最小 minr 倍）塞進 fitw 寬（1080 基準 px）
            if L.get('fitw') is not None: o['fitw'] = round(_num(L.get('fitw'), 600, 40, 3000), 1)
            if L.get('fitw') is not None and L.get('maxl') is not None: o['maxl'] = int(round(_num(L.get('maxl'), 1, 1, 6)))
            if L.get('fitw') is not None and L.get('minr') is not None: o['minr'] = round(_num(L.get('minr'), 0.55, 0.3, 1), 3)
        else:               # ring：環形文字（圓章）——r＝半徑、a0＝起點角度（0＝正上方、順時針）、span＝佔幾度（字距自動撐滿）、dir＝1 順時針／-1 逆時針
            o['r'] = round(_num(L.get('r'), 200, 20, 1200), 2); o['a0'] = round(_num(L.get('a0'), 0, -720, 720), 2); o['span'] = round(_num(L.get('span'), 360, 20, 360), 2); o['dir'] = -1 if L.get('dir') == -1 else 1
        if L.get('lh') is not None: o['lh'] = round(_num(L.get('lh'), 1.25, 0.8, 3), 3)
        if isinstance(L.get('jit'), list): o['jit'] = _v2_nums(L['jit'], 24, -30, 30)
        if isinstance(L.get('style'), str) and L['style'].startswith('ts:'): o['style'] = L['style'][:40]
        o['fx'] = _v2_fx(L.get('fx'), CARD_V2_FX_TEXT, warns, tag)
        if not o['fx'] and 'style' not in o: o['fx'] = [{'t': 'fill', 'paint': '#FFFFFF'}]
    elif L['type'] == 'shape':
        sk = L.get('shape')
        if sk not in _card_asset('shapes') and _card_asset('shapes'):
            if warns is not None: warns.append('%s 形狀 %s 不認得，改成圓角矩形' % (tag, sk))
            sk = 'rect'
        o['shape'] = sk if isinstance(sk, str) and _V2_ID.match(str(sk)) else 'rect'
        if isinstance(L.get('p'), dict): o['p'] = _v2_shape_p(o['shape'], L.get('p'))
        fit = L.get('fit')
        if isinstance(fit, dict):
            f2 = {'to': [x for x in (fit.get('to') or []) if isinstance(x, str) and _V2_ID.match(x)][:8], 'pad': _v2_nums(fit.get('pad') or [40, 20], 2, -200, 600)}
            if isinstance(fit.get('min'), list): f2['min'] = _v2_nums(fit['min'], 2, 0, 2000)
            if isinstance(fit.get('fixed'), list): f2['fixed'] = [None if v is None else round(_num(v, 0, 0, 2000), 2) for v in fit['fixed'][:2]]
            o['fit'] = f2
        elif isinstance(L.get('box'), dict) and isinstance(L['box'].get('to'), str):
            b = L['box']; o['box'] = {'to': b['to'][:40], 'rect': _v2_nums(b.get('rect') or [0, 0, 1, 1], 4, -2, 3)}
            if isinstance(b.get('px'), list): o['box']['px'] = _v2_nums(b['px'], 4, -2000, 2000)
        else:
            o['w'] = round(_num(L.get('w'), 200, 1, 3000), 2); o['h'] = round(_num(L.get('h'), 100, 1, 3000), 2)
        o['fx'] = _v2_fx(L.get('fx'), CARD_V2_FX_SHAPE, warns, tag)
        if isinstance(L.get('roles'), dict):
            r = {k: _v2_paint(v) for k, v in L['roles'].items() if k in ('back', 'shade', 'panel', 'line', 'p0', 'p1', 'p2', 'p3')}
            r = {k: v for k, v in r.items() if v is not None}
            if r: o['roles'] = r
        if isinstance(L.get('inline'), dict):
            i = L['inline']; o['inline'] = {'inset': round(_num(i.get('inset'), 6, 0, 80), 2), 'lw': round(_num(i.get('lw'), 2, 0, 20), 2), 'paint': _v2_paint(i.get('paint')) or '#FFFFFF'}
        for k in ('mask', 'tex'):
            m = L.get(k)
            if isinstance(m, dict) and isinstance(m.get('src'), str) and (m['src'].startswith('b:tex/') and m['src'][6:] in _card_asset('tex') or m['src'] in ('gen:grid', 'gen:noise')):
                o[k] = {'src': m['src']}
                if k == 'tex':
                    o[k]['blend'] = m.get('blend') if m.get('blend') in ('multiply', 'overlay', 'source-over', 'screen', 'soft-light') else 'multiply'; o[k]['alpha'] = round(_num(m.get('alpha'), 1, 0, 1), 3)
        if L.get('gloss'): o['gloss'] = True
    if L['type'] in ('text', 'shape', 'ring'):
        at = L.get('at')   # cardb1：相對另一個圖層定位 {to, x:l|c|r, y:t|m|b}
        if isinstance(at, dict) and isinstance(at.get('to'), str) and _V2_ID.match(at['to']) and 'fit' not in o and 'box' not in o:
            o['at'] = {'to': at['to'], 'x': at.get('x') if at.get('x') in ('l', 'c', 'r') else 'l', 'y': at.get('y') if at.get('y') in ('t', 'm', 'b') else 't'}
    if L['type'] == 'sticker':
        src = L.get('src')
        if not (isinstance(src, str) and src.startswith('b:') and (src[2:] in _card_asset('stickers') or not _card_asset('stickers'))):
            if warns is not None: warns.append('%s 貼圖 %s 不認得，略過' % (tag, src))
            return None
        o['src'] = src; o['size'] = round(_num(L.get('size'), 100, 4, 1200), 2)
        a = L.get('anchor') if isinstance(L.get('anchor'), dict) else {}
        o['anchor'] = {'to': a.get('to') if isinstance(a.get('to'), str) else '', 'at': _v2_nums(a.get('at') or [0.5, 0.5], 2, -2, 3)}
        if isinstance(a.get('d'), list): o['anchor']['d'] = _v2_nums(a['d'], 2, -2000, 2000)
        if isinstance(L.get('colors'), dict):
            cs = {k: v for k, v in L['colors'].items() if k in ('c', 'c2', 'c3') and isinstance(v, str) and _v2_paint(v)}
            if cs: o['colors'] = cs
    return o


def card_v2_text(c):
    """v2 字卡的摘要文字（欄位依圖層順序串起來，空格隔開）：時間軸標籤與空白判斷用。"""
    f = c.get('fields') or {}; seen = []; out = []
    for L in c.get('layers') or []:
        if L.get('type') in ('text', 'ring') and L.get('field') not in seen: seen.append(L.get('field'))   # cardb2：環形文字的欄位也算
    for k in seen + [k for k in f if k not in seen]:
        v = str(f.get(k) or '').strip()
        if v: out.append(v)
    return ' '.join(out)


def card_v2_chars(c):
    """打字機特效的總字數（各欄位、去掉換行；跟 card_render.js chars 同一套）。"""
    f = c.get('fields') or {}; n = 0; seen = []
    for L in c.get('layers') or []:
        if L.get('type') == 'text' and L.get('on') is not False and L.get('field') not in seen:
            seen.append(L.get('field')); n += len(str(f.get(L.get('field')) or '').replace('\n', ''))
    return n


def clean_card_v2(c, warns=None, tag='字卡'):
    """v2 字卡 → 乾淨 dict；欄位全空＝None（跟 v1 沒字一樣略過）。"""
    fx = c.get('fx') if isinstance(c.get('fx'), dict) else {}
    out = {'id': str(c.get('id') or ''), 'start_s': round(_num(c.get('start_s'), 0, 0, 36000), 3), 'dur': round(_num(c.get('dur'), 3, 0.1, 600), 3), 'v': 2,
           'x': round(_num(c.get('x'), BASE_W / 2, 0, BASE_W), 1), 'y': round(_num(c.get('y'), CARD_Y0, 0, BASE_H), 1), 'rot': round(((_num(c.get('rot'), 0, -3600, 3600) + 180) % 360) - 180, 2),
           'fx': {'in': fx.get('in') if fx.get('in') in CARD_FX_IN2 else 'none', 'out': fx.get('out') if fx.get('out') in CARD_FX_OUT2 else 'none'}}
    if fx.get('loop') in CARD_FX_LOOP and fx.get('loop') != 'none': out['fx']['loop'] = fx['loop']   # cardb2：沒設循環＝fx 欄位跟以前一樣
    tpl = c.get('tpl'); out['tpl'] = tpl if isinstance(tpl, str) and _V2_ID.match(tpl) else ''
    st = c.get('style') if isinstance(c.get('style'), dict) else {}
    out['style'] = {'size': round(_num(st.get('size'), 100, 20, 300), 1)}
    pal = [x.strip() for x in (c.get('palette') if isinstance(c.get('palette'), list) else []) if isinstance(x, str) and (_V2_HEX.match(x.strip()) or _V2_RGBA.match(x.strip()))][:CARD_V2_MAX['palette']]
    out['palette'] = pal
    flds = {}
    for k, v in (c.get('fields') if isinstance(c.get('fields'), dict) else {}).items():
        if len(flds) >= CARD_V2_MAX['fields']: break
        if isinstance(k, str) and _V2_ID.match(k): flds[k] = str(v if v is not None else '').replace('\r', '')[:CARD_V2_MAX['field_len']]
    out['fields'] = flds
    sk = c.get('stack')
    if isinstance(sk, dict) and isinstance(sk.get('items'), list):
        out['stack'] = {'items': [x for x in sk['items'] if isinstance(x, str) and _V2_ID.match(x)][:8], 'gap': round(_num(sk.get('gap'), 12, -200, 400), 2), 'align': sk.get('align') if sk.get('align') in ('left', 'right') else 'center'}
        for k in ('x', 'y'):
            if k in sk: out['stack'][k] = round(_num(sk.get(k), 0, -2000, 2000), 2)
    ids = []; layers = []
    for L in (c.get('layers') if isinstance(c.get('layers'), list) else [])[:CARD_V2_MAX['layers']]:
        x = _v2_layer(L, ids, warns, tag)
        if x: ids.append(x['id']); layers.append(x)
    if not any(L['type'] == 'text' for L in layers):
        layers.append({'id': 'title' if 'title' not in ids else 'L%d' % (len(ids) + 1), 'type': 'text', 'field': 'title', 'font': '', 'size': 96, 'track': 0, 'fx': [{'t': 'stroke', 'w': 6, 'paint': '#1A1A1A'}, {'t': 'fill', 'paint': '#FFFFFF'}]})
    out['layers'] = layers
    out['text'] = card_v2_text(out)
    if not out['text']:
        if warns is not None: warns.append('%s 沒有文字，略過' % tag)
        return None
    if c.get('opacity') is not None: out['opacity'] = round(_num(c.get('opacity'), 1, 0, 1), 3)
    kf = clean_kf(c.get('kf'), KF_CARD, warns, tag)
    if kf: out['kf'] = kf
    return out


def migrate_v1(c):
    """v1 字卡 → v2 字卡（§2.1／§8.4；= card_render.js migrateV1；layers 跟 core/card_templates/plain.json 舊 16 組完全一樣，見 tests/test_card87.py）：
    color/color2 → fill（color2＝硬切線性漸層 168°，近似 Pillow 下半斜切）、bw/bc → stroke outside、shadow soft → hard（max(2, fs×0.06)、黑 50%）、
    3d → long（63°、max(3, fs×0.07)×1.118、bc）、box → rect 圖層 base（pad fs×0.35+bw／fs×0.12+bw、r＝radius、box_alpha<1 才寫 alpha）。
    時間軸欄位照搬；text → fields.title；大小 100（v1 字級寫進文字圖層）。不寫回檔案（呼叫端決定）。"""
    st = card_style(c.get('style')); fs, bw = st['size'], st['bw']
    r1 = lambda v: round(v, 1)
    fx = []
    if st['shadow'] == 'soft': sd = r1(max(2.0, fs * 0.06)); fx.append({'t': 'shadow', 'kind': 'hard', 'dx': sd, 'dy': sd, 'paint': '#000000', 'alpha': 0.5})
    elif st['shadow'] == '3d': fx.append({'t': 'shadow', 'kind': 'long', 'len': r1(max(3.0, fs * 0.07) * 1.118), 'angle': 63, 'paint': st['bc']})
    if bw: fx.append({'t': 'stroke', 'w': bw, 'paint': st['bc']})
    fx.append({'t': 'fill', 'paint': {'linear': [168, [[0, st['color']], [0.5, st['color']], [0.5, st['color2']], [1, st['color2']]]]}} if st['color2'] else {'t': 'fill', 'paint': st['color']})
    layers = []
    if st['box']:
        layers.append({'id': 'base', 'type': 'shape', 'shape': 'rect', 'p': {'r': st['radius']}, 'fit': {'to': ['title'], 'pad': [r1(fs * 0.35 + bw), r1(fs * 0.12 + bw)]},
                       'fx': [dict({'t': 'fill', 'paint': st['box_color']}, **({'alpha': st['box_alpha']} if st['box_alpha'] < 1 else {}))]})
    layers.append({'id': 'title', 'type': 'text', 'field': 'title', 'font': st['font'], 'size': fs, 'track': 0, 'fx': fx})
    out = {k: c[k] for k in ('id', 'start_s', 'dur', 'x', 'y', 'rot', 'opacity', 'kf') if k in c}
    out.update({'v': 2, 'tpl': '', 'fields': {'title': str(c.get('text') or '')}, 'palette': [], 'style': {'size': 100}, 'layers': layers, 'fx': dict(c.get('fx') or {'in': 'none', 'out': 'none'})})
    return out


# ---------- cardb2 分層動態＋循環（card_render.js layerAnim／loopCard 同公式；tests/test_cardb2.py 對拍）----------
# 每格算：①整張卡的（透明度、縮放、y 位移、旋轉）＝既有特效＋fx.loop 沒標 lp 時的整張循環 ②每個圖層的 [id, 透明度, dx, dy, 縮放, 旋轉, 揭開比例]（只列跟「不動」不一樣的圖層）。
# 進場 rise／write／drop／stamp：圖層依畫的順序錯開（stag 秒），整段進場超過卡長一半就等比壓縮；退場 sink：反過來由最後一層先走。時間 u＝字卡開始後幾秒。
_AN_IN = {'rise': (0.62, 0.09), 'write': (0.55, 0.16), 'drop': (0.7, 0.1), 'stamp': (0.38, 0.12)}   # (每層長度, 錯開)
_AN_OUT_D, _AN_OUT_STAG = 0.28, 0.045
_LOOP_P = {'sway': 1.8, 'float': 2.4, 'breathe': 3.2, 'spin': 16.0}


def _cl(v, a=0.0, b=1.0): return a if v < a else b if v > b else v
def _back(e): x = e - 1.0; return 1.0 + 2.70158 * x * x * x + 1.70158 * x * x


def _loop_vals(kind, u):
    """循環在 u 秒的 (dx, dy, 縮放, 旋轉度)。"""
    if kind == 'sway': return 0.0, 0.0, 1.0, 1.6 * math.sin(2 * math.pi * u / _LOOP_P['sway'])
    if kind == 'float': return 0.0, 7.0 * math.sin(2 * math.pi * u / _LOOP_P['float']), 1.0, 0.0
    if kind == 'breathe': return 0.0, 0.0, 1.0 + 0.025 * math.sin(2 * math.pi * u / _LOOP_P['breathe']), 0.0
    if kind == 'spin': return 0.0, 0.0, 1.0, (360.0 * u / _LOOP_P['spin']) % 360.0
    return 0.0, 0.0, 1.0, 0.0


def card_loop_card(c, u):
    """fx.loop 的整張卡部分（沒有任何圖層標 lp 才用）→ (dy, 縮放, 旋轉)。"""
    k = (c.get('fx') or {}).get('loop')
    if not k or k == 'none' or any(L.get('lp') and L.get('on') is not False for L in c.get('layers') or []): return 0.0, 1.0, 0.0
    d = _loop_vals(k, u); return d[1], d[2], d[3]


def card_layer_anim(c, u, dur=None):
    """分層動態 → [[id, a, dx, dy, s, rot, wipe], …]（identity 的圖層不列；沒有分層特效也沒有 lp 循環＝[]）。"""
    fx = c.get('fx') or {}; fi, fo, lp = fx.get('in', 'none'), fx.get('out', 'none'), fx.get('loop') or 'none'
    dur = float(dur if dur is not None else c.get('dur') or 3)
    lay = [L for L in c.get('layers') or [] if L.get('on') is not False]
    use_in, use_out = fi in _AN_IN, fo == 'sink'
    ltargets = [L for L in lay if L.get('lp')] if lp != 'none' else []
    if not (use_in or use_out or ltargets): return []
    mov = [L for L in lay if not (L.get('an') or {}).get('still')]; n = len(mov); out = []
    qi = 1.0
    if use_in:
        D, G = _AN_IN[fi]; tot = D + max(0, n - 1) * G; qi = min(1.0, 0.5 * dur / tot) if tot > 0 else 1.0
    qo = min(1.0, 0.45 * dur / (_AN_OUT_D + max(0, n - 1) * _AN_OUT_STAG)) if use_out else 1.0
    for L in lay:
        a, dx, dy, sc, rot, wipe = 1.0, 0.0, 0.0, 1.0, 0.0, 1.0
        if L in mov:
            i = mov.index(L)
            if use_in:
                D, G = _AN_IN[fi]; d = (L.get('an') or {}).get('d'); d0 = (d if d is not None else i * G) * qi; e = _cl((u - d0) / (D * qi))
                if fi == 'rise': a = _cl(e / 0.55); dy = (1 - e) ** 3 * 44
                elif fi == 'write':
                    if L.get('type') in ('text', 'ring'): a = 1.0 if e > 0 else 0.0; wipe = 1 - (1 - e) ** 2
                    else: a = _cl(e / 0.6); sc = 0.94 + 0.06 * (1 - (1 - e) ** 3)
                elif fi == 'drop': a = _cl(e / 0.25); dy = 170.0 * (_back(e) - 1.0)
                elif fi == 'stamp': a = _cl(e / 0.2); sc = 1 + 0.7 * (1 - e) ** 3; rot = -9.0 * (1 - e) ** 3
            if use_out:
                j = n - 1 - i; e = _cl((u - (dur - (_AN_OUT_D + (n - 1) * _AN_OUT_STAG) * qo + j * _AN_OUT_STAG * qo)) / (_AN_OUT_D * qo))   # 最後一層先走、第一層最後走，整段在卡結束時收完
                a *= 1 - e * e; dy += 22.0 * e * e
        if L in ltargets:
            lx, ly, ls, lr = _loop_vals(lp, u); dx += lx; dy += ly; sc *= ls; rot += lr
        if a < 0.9995 or abs(dx) > 0.04 or abs(dy) > 0.04 or abs(sc - 1) > 0.0005 or abs(rot) > 0.004 or wipe < 0.9995:
            out.append([L['id'], round(a, 3), round(dx, 1), round(dy, 1), round(sc, 3), round(rot, 2), round(wipe, 3)])
    return out



def card_v2_frame(c, f, F0, fps, n):
    """v2 字卡第 f 格的狀態 (透明度, 縮放, y 位移, 打到第幾字, x, y, 大小 %, 旋轉)；monitor.js 用同一組公式（cardState＋關鍵幀）。"""
    u = (f - F0) / fps; s = card_state(u, c['dur'], c['fx'], n); kf = c.get('kf') or {}
    x, y = kf_eval(kf.get('x'), u, c['x']), kf_eval(kf.get('y'), u, c['y'])
    sz, rot = kf_eval(kf.get('size'), u, c['style']['size']), kf_eval(kf.get('rot'), u, c.get('rot', 0.0))
    a = s[0] * min(1.0, max(0.0, kf_eval(kf.get('opacity'), u, c.get('opacity', 1.0))))
    sc, dy = s[1], s[2]
    if (c.get('fx') or {}).get('loop'):   # cardb2：整張循環（沒有圖層標 lp）加進整張的縮放／位移／旋轉；分層的放第 9 格
        ldy, lsc, lrot = card_loop_card(c, u); sc = round(sc * lsc, 3); dy = round(dy + ldy, 1); rot = rot + lrot
    out = (round(a, 3), sc, dy, s[3], round(x, 1), round(y, 1), round(sz, 1), round(rot, 2))
    ly = card_layer_anim(c, u)
    return out + (ly,) if ly else out


def card_v2_body(c):
    """畫面內容（不含時間軸欄位）：PNG 的鍵跟它走，移動時間不必重畫。"""
    return {k: c.get(k) for k in ('tpl', 'fields', 'palette', 'stack', 'layers')}


def card_v2_key(c, st, W, H):
    miss = sorted({L['font'] for L in c.get('layers') or [] if L.get('type') == 'text' and L.get('font') and not caption_style.font_entry(L['font'])})   # cardb1：缺字型時畫的是後備字型 → 補到字型後要重畫
    return hashlib.sha1(json.dumps([card_v2_body(c), list(st), W, H, CARD_V2_REN] + ([miss] if miss else []) + _land_key(), ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def card_v2_runs(c, a, b, fps):
    """[a, b) 這幾格（整支影片的格）同狀態的連續段 → [(f0, f1, 狀態)]。"""
    F0 = int(round(c['start_s'] * fps)); n = card_v2_chars(c); out = []
    for f in range(a, b):
        s = card_v2_frame(c, f, F0, fps, n)
        if out and out[-1][2] == s: out[-1][1] = f + 1
        else: out.append([f, f + 1, s])
    return out


def card_v2_plan(cards, fps, sizes):
    """--card-plan：要 App 畫的 v2 字卡狀態清單 [{key, W, H, card, st}]（同鍵只列一次；透明或縮到看不見的不列）。"""
    seen = set(); out = []
    for c in cards or []:
        if c.get('v') != 2: continue
        F0 = int(round(c['start_s'] * fps)); F1 = int(round((c['start_s'] + c['dur']) * fps))
        for W, H in sizes:
            for f0, f1, s in card_v2_runs(c, F0, F1, fps):
                if s[0] <= 0.004 or s[1] < 0.02: continue
                k = card_v2_key(c, s, W, H)
                if k in seen: continue
                seen.add(k); out.append(dict({'key': k, 'W': W, 'H': H, 'card': dict(card_v2_body(c), id=c['id']), 'st': list(s)}, **({'bw': BASE_W, 'bh': BASE_H} if landscape() else {})))
    return out


# ---------- cardb2 看畫面挑變體（研究 §4.4 第 2 層，不用 AI）----------
# 取字卡底下那一格畫面（reel_render --cover --preview --t）→ 縮成小灰階圖 → 每個候選位置量「亮度」「雜亂度（邊緣能量）」「主體重疊（邊緣最密的前 22% 像素落在這個位置的比例）」。
# 位置＝分數最低的（雜亂×0.35＋主體重疊×0.65；樣板預設位置在 0.04 差距內優先）；配色＝亮度≥0.60 選標 on-light 的、≤0.38 選標 on-dark 的，中間或沒標＝維持目前這組。
SENSE_W = 96
SENSE_LIGHT, SENSE_DARK = 0.60, 0.38


def card_sense_stats(img):
    """PIL 影像 → (灰階小圖, 邊緣圖, 主體遮罩)：後兩者跟小圖同大小。"""
    from PIL import ImageChops, ImageFilter, ImageStat
    g = img.convert('L'); w, h = g.size; g = g.resize((SENSE_W, max(8, int(round(SENSE_W * h / max(1, w))))), 3)
    e = g.filter(ImageFilter.FIND_EDGES).point(lambda v: min(255, v * 3)); med = ImageStat.Stat(g).median[0]   # 邊緣＋跟畫面中位亮度差很多的大塊（剪影、天空裡的人）都算主體
    sm = ImageChops.lighter(e.filter(ImageFilter.GaussianBlur(2)), g.point(lambda v: min(255, int(abs(v - med) * 2.5))).filter(ImageFilter.GaussianBlur(2)))
    hist = sm.histogram(); tot = sum(hist); acc = 0; thr = 255
    for v in range(255, -1, -1):
        acc += hist[v]
        if acc >= tot * 0.22: thr = v; break
    return g, e, sm.point(lambda v, t=max(thr, 24): 255 if v >= t else 0)


def card_region(g, cw, ch, x, y, bw, bh):
    """畫布座標的框（中心 x,y、寬 bw、高 bh）→ 小圖上的框 (x0,y0,x1,y1)（夾在畫面內，至少 1 格）。"""
    gw, gh = g.size; sx, sy = gw / float(cw), gh / float(ch)
    x0, y0 = max(0, int((x - bw / 2.0) * sx)), max(0, int((y - bh / 2.0) * sy)); x1, y1 = min(gw, int((x + bw / 2.0) * sx + 0.999)), min(gh, int((y + bh / 2.0) * sy + 0.999))
    return x0, y0, max(x0 + 1, x1), max(y0 + 1, y1)


def card_pick(img, canvas, box, places, tones=None, cur=0):
    """→ {place: 選到的位置序號, pal: 配色序號｜None, lum, busy, subj, cands:[…]}。canvas＝(寬, 高)；box＝(字卡寬, 字卡高)（畫布座標）；places＝[{x, y}…]（第 cur 個＝樣板預設）；tones＝每組配色的標記（on-light／on-dark／any）。"""
    from PIL import ImageStat
    g, e, m = card_sense_stats(img); cw, ch = canvas; bw, bh = box; out = []
    for i, p in enumerate(places or [{'x': cw / 2.0, 'y': ch / 2.0}]):
        r = card_region(g, cw, ch, p['x'], p['y'], bw, bh); area = float((r[2] - r[0]) * (r[3] - r[1]))
        lum = ImageStat.Stat(g.crop(r)).mean[0] / 255.0; busy = min(1.0, ImageStat.Stat(e.crop(r)).mean[0] / 80.0); subj = ImageStat.Stat(m.crop(r)).mean[0] / 255.0
        out.append({'i': i, 'lum': round(lum, 3), 'busy': round(busy, 3), 'subj': round(subj, 3), 'score': round(0.35 * busy + 0.65 * subj + (0.0 if i == cur else 0.04), 4)})
    best = min(out, key=lambda c: (c['score'], c['i'])); pal = None
    want = 'on-light' if best['lum'] >= SENSE_LIGHT else 'on-dark' if best['lum'] <= SENSE_DARK else None
    if want and tones:
        for j, t in enumerate(tones):
            if t == want: pal = j; break
    return {'place': best['i'], 'pal': pal, 'lum': best['lum'], 'busy': best['busy'], 'subj': best['subj'], 'cands': out}


def card_glass_blur(c):
    """這張字卡玻璃圖層的模糊強度（1080 基準 px，取最大）；沒有＝0。"""
    b = 0.0
    for L in c.get('layers') or []:
        if L.get('type') == 'shape' and L.get('on') is not False:
            for e in L.get('fx') or []:
                if e.get('t') == 'glass' and e.get('on') is not False: b = max(b, float(e.get('blur', 22)))
    return b


def _seg_v2(c, st_f, nfr, fps, W, H, proj_cards):
    F0 = int(round(c['start_s'] * fps)); F1 = int(round((c['start_s'] + c['dur']) * fps))
    a, b = max(F0, st_f), min(F1, st_f + nfr); out = []; miss = False
    if b <= a: return out
    for f0, f1, s in card_v2_runs(c, a, b, fps):
        if s[0] <= 0.004 or s[1] < 0.02: continue
        png = os.path.join(proj_cards, card_v2_key(c, s, W, H) + '.png'); meta = png[:-4] + '.json'
        try:
            with open(meta, encoding='utf-8') as fh: m = json.load(fh)
            if not m.get('empty') and not os.path.exists(png): raise FileNotFoundError(png)   # cardb2：空狀態（分層進場第一格全透明）只有 json、沒有 PNG
        except Exception: miss = True; continue
        if m.get('empty'): continue
        it = {'png': png, 'x': int(m['x']), 'y': int(m['y']), 'f0': f0 - st_f, 'f1': f1 - st_f}
        if m.get('mask') and os.path.exists(png[:-4] + '.m.png'):   # cardb2 霧面玻璃：遮罩（剪影）PNG＋模糊強度（1080 基準 px；輸出寬／畫布寬換算在 reel_render）
            it.update({'cid': c.get('id'), 'mask': png[:-4] + '.m.png', 'w': int(m['w']), 'h': int(m['h']), 'blur': card_glass_blur(c)})
        out.append(it)
    if miss:
        w = '字卡「%s」是新樣板字卡，要在 App 內輸出才畫得出來（指令列輸出先略過）' % (c.get('text') or c.get('id'))[:20]
        if w not in WARN: WARN.append(w)
        return []
    return out


def load_cards(proj, shift=False):
    """<專案>/reel/cards.json → 乾淨字卡清單（檔案沒有＝[]）。shift＝輸出用：減掉輸出原點（lead_s）；編輯用維持時間軸秒。"""
    use_project(proj)
    try:
        with open(common.rpath(proj, 'cards.json'), encoding='utf-8') as f: j = json.load(f)
    except FileNotFoundError: return []
    except Exception as e: WARN.append('reel/cards.json 讀不到（%s），字卡略過' % e); return []
    if isinstance(j, list): j = {'cards': j}
    out = []
    for c in (j.get('cards') if isinstance(j, dict) else None) or []:
        x = clean_card(c)
        if x: out.append(x)
    return shift_items(out, lead_s(proj)) if shift else out


def _ease(e): return 1 - (1 - e) ** 3


def card_state(u, dur, fx, n):
    """特效狀態（u＝字卡開始後幾秒）→ (透明度 0～1, 縮放, y 位移 px(1080 基準), 打到第幾字)。monitor.js cardState 同公式。"""
    fi, fo = fx.get('in', 'none'), fx.get('out', 'none')
    a, sc, dy, k = 1.0, 1.0, 0.0, n
    e = min(1.0, max(0.0, u / CARD_IN_S))
    if fi == 'type':
        T = min(1.5, max(0.3, 0.08 * n)); k = min(n, max(1, int(math.ceil(n * u / T - 1e-9))))
    elif fi == 'fade': a = e
    elif fi == 'zoom': a = e; sc = 0.6 + 0.4 * _ease(e)
    elif fi == 'slide': a = e; dy = (1 - _ease(e)) * 120
    elif fi == 'pop':
        a = min(1.0, max(0.0, u / 0.12)); sc = 1.15 * _ease(e / 0.6) if e < 0.6 else 1.15 - 0.15 * (e - 0.6) / 0.4
    if fo == 'fade': a *= min(1.0, max(0.0, (dur - u) / CARD_OUT_S))
    return round(a, 3), round(sc, 3), round(dy, 1), k


def card_layout(c, sc=1.0, dy=0.0, k=None):
    """1080×1920 基準的字卡版面：{lines:[{text, cx, cy, w}], fs, bw, lh, box:[x0,y0,x1,y1]|None, bbox}。k＝打字機只顯示前 k 個字（換行不算字）。"""
    st = c['style']; fs = st['size'] * sc; bw = st['bw'] * sc
    f, _ = font(max(1, int(round(fs))), not st['font'], st['font'] or None)
    raw = c['text'].split('\n'); lines = []; left = k if k is not None else 10 ** 9
    lh = fs * CARD_LH; n = len(raw); y0 = c['y'] + dy - n * lh / 2
    for i, t in enumerate(raw):
        vis = t[:max(0, left)]; left -= len(t)
        w = tlen(f, t); wv = tlen(f, vis)   # 打字機：已打出的字從整行左緣開始（不從中間長出來）
        lines.append({'text': vis, 'full': t, 'cx': c['x'] - w / 2 + wv / 2, 'fx0': c['x'] - w / 2, 'cy': y0 + lh * (i + 0.5), 'w': w})
    mw = max([ln['w'] for ln in lines] + [0.0])
    padx, pady = fs * 0.35 + bw, fs * 0.12 + bw
    box = [c['x'] - mw / 2 - padx, y0 - pady, c['x'] + mw / 2 + padx, y0 + n * lh + pady] if st['box'] else None
    ext = bw + max(2.0, fs * 0.06) + (max(3.0, fs * 0.07) if st['shadow'] == '3d' else 0) + 4
    bb = box or [c['x'] - mw / 2, y0, c['x'] + mw / 2, y0 + n * lh]
    return {'lines': lines, 'fs': fs, 'bw': bw, 'lh': lh, 'box': box, 'font': f, 'bbox': [bb[0] - ext, bb[1] - ext, bb[2] + ext, bb[3] + ext]}


def _land_key():
    """橫式畫布＝快取鍵多一段（舊版以 1080 寬基準畫的橫式快取不沿用）；直式鍵不變。"""
    return ['land', BASE_W, BASE_H] if landscape() else []


def card_png(c, state, W, H, out_dir):
    """畫一個狀態的字卡 PNG（RGBA，只裁到字塊範圍）→ {png, x, y}（輸出像素）；看不到（透明／太小／沒字）回 None。同內容沿用檔案。"""
    from PIL import Image, ImageDraw
    a, sc, dy, k = state
    if a <= 0.004 or sc < 0.02: return None
    kk = W / BASE_W; st = c['style']
    rot = float(c.get('rot') or 0)
    key = hashlib.sha1(json.dumps([c['text'], c['x'], c['y'], st, a, sc, dy, k, W, H, 'card1'] + ([rot] if abs(rot) >= 0.05 else []) + ([] if caption_style.font_cjk(st.get('font')) else ['fb1']) + _land_key()).encode()).hexdigest()[:12]   # win87：沒中文的字體加 fb1（以前畫成方塊的舊檔不沿用）
    png = os.path.join(out_dir, 'cap_card_%s.png' % key); meta = png[:-4] + '.json'
    if os.path.exists(png) and os.path.exists(meta):
        try:
            with open(meta, encoding='utf-8') as f: return json.load(f)
        except Exception: pass
    cc = dict(c); L0 = card_layout(c, sc, dy, k)
    bx0, by0, bx1, by1 = [v * kk for v in L0['bbox']]
    if abs(rot) >= 0.05: x0, y0, x1, y1 = int(bx0) - 2, int(by0) - 2, int(bx1 + 0.999) + 2, int(by1 + 0.999) + 2   # 旋轉：先畫整張（不裁到畫面），轉完再裁
    else: x0, y0 = max(0, int(bx0)), max(0, int(by0)); x1, y1 = min(W, int(bx1 + 0.999)), min(H, int(by1 + 0.999))
    x0 -= x0 % 2; y0 -= y0 % 2
    if x1 - x0 < 2 or y1 - y0 < 2: return None
    fs = max(1, int(round(L0['fs'] * kk))); bw = int(round(L0['bw'] * kk)); f, _ = font(fs, not st['font'], st['font'] or None)
    im = Image.new('RGBA', (x1 - x0, y1 - y0), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if L0['box']:
        b = [v * kk for v in L0['box']]; bc = _hex(st['box_color'], (0, 0, 0))
        d.rounded_rectangle([b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0], radius=st['radius'] * sc * kk, fill=bc + (int(round(255 * st['box_alpha'])),))
    fill, edge = _hex(st['color'], (255, 255, 255)), _hex(st['bc'], (0, 0, 0)); fill2 = _hex(st['color2'])
    sd = max(2.0, L0['fs'] * 0.06) * kk; dep = max(3.0, L0['fs'] * 0.07) * kk
    for ln in L0['lines']:
        if not ln['text']: continue
        cx, cy = ln['cx'] * kk - x0, ln['cy'] * kk - y0
        if st['shadow'] == 'soft': dtext(d, (cx + sd, cy + sd), ln['text'], f, anchor='mm', fill=(0, 0, 0, 128), stroke_width=bw, stroke_fill=(0, 0, 0, 128))
        elif st['shadow'] == '3d':
            for j in range(4, 0, -1): dtext(d, (cx + dep * j / 4 * 0.5, cy + dep * j / 4), ln['text'], f, anchor='mm', fill=edge + (255,), stroke_width=bw, stroke_fill=edge + (255,))
        dtext(d, (cx, cy), ln['text'], f, anchor='mm', fill=fill + (255,), stroke_width=bw, stroke_fill=edge + (255,))
        if fill2:   # 雙色：字身下半（左 62%→右 30% 斜切）換第二色
            lw = ln['w'] * kk; lh = L0['lh'] * kk; gx0, gy0 = ln['fx0'] * kk - x0, cy - lh / 2
            m = Image.new('L', im.size, 0); dtext(ImageDraw.Draw(m), (cx, cy), ln['text'], f, anchor='mm', fill=255)
            p = Image.new('L', im.size, 0); ImageDraw.Draw(p).polygon([(gx0, gy0 + lh * 0.62), (gx0 + lw, gy0 + lh * 0.30), (gx0 + lw, gy0 + lh), (gx0, gy0 + lh)], fill=255)
            from PIL import ImageChops
            im.paste(Image.new('RGBA', im.size, fill2 + (255,)), (0, 0), ImageChops.multiply(m, p))
    if a < 0.999:
        al = im.getchannel('A').point(lambda v: int(round(v * a))); im.putalpha(al)
    if abs(rot) >= 0.05:                                               # kacha-54：以字卡中心（x, y＋dy）順時針轉 rot 度＝監視器 ASS rz 同一個中心；先四周補空白再轉，轉完裁到有字的範圍（不超出畫面）
        pad = int(math.hypot(im.size[0], im.size[1])) + 4
        big = Image.new('RGBA', (im.size[0] + 2 * pad, im.size[1] + 2 * pad), (0, 0, 0, 0)); big.paste(im, (pad, pad))
        big = big.rotate(-rot, resample=Image.BICUBIC, center=(c['x'] * kk - x0 + pad, (c['y'] + dy) * kk - y0 + pad))
        ox, oy = x0 - pad, y0 - pad; bb = big.getbbox()
        if not bb: return None
        X0, Y0 = max(0, ox + bb[0]), max(0, oy + bb[1]); X1, Y1 = min(W, ox + bb[2]), min(H, oy + bb[3]); X0 -= X0 % 2; Y0 -= Y0 % 2
        if X1 - X0 < 2 or Y1 - Y0 < 2: return None
        im = big.crop((X0 - ox, Y0 - oy, X1 - ox, Y1 - oy)); x0, y0 = X0, Y0
    os.makedirs(out_dir, exist_ok=True); im.save(png)
    r = {'png': png, 'x': x0, 'y': y0}
    with open(meta, 'w', encoding='utf-8') as f2: json.dump(r, f2)
    return r


def seg_cards(cards, st_f, nfr, fps, W, H, out_dir, proj=None):
    """這一段（整支影片第 st_f 格起、nfr 格）要疊的字卡：[{png, x, y, f0, f1}]（f＝這段的格，[f0, f1)）。相同狀態的連續格合成一筆。
    v2 字卡（card87）：取 App 畫好的 <proj>/reel/_cards/<鍵>.png（沒有＝略過＋WARN）；v1 照舊 Pillow。"""
    out = []
    for c in cards or []:
        if c.get('v') == 2:
            if proj: out += _seg_v2(c, st_f, nfr, fps, W, H, common.rpath(proj, CARD_V2_DIR))
            continue
        F0 = int(round(c['start_s'] * fps)); F1 = int(round((c['start_s'] + c['dur']) * fps))
        a, b = max(F0, st_f), min(F1, st_f + nfr)
        if b <= a: continue
        n = len(c['text'].replace(chr(10), '')); run = None; kf = c.get('kf') or {}
        for f in range(a, b):
            u = (f - F0) / fps; s = card_state(u, c['dur'], c['fx'], n); ce = c; sk = s
            if kf:   # kacha-56：x／y／字級／不透明度有關鍵幀 → 這一格用補間值（沒有的屬性照靜態值）；不透明度乘進特效的透明度
                ce = dict(c, x=kf_eval(kf.get('x'), u, c['x']), y=kf_eval(kf.get('y'), u, c['y']), rot=kf_eval(kf.get('rot'), u, c.get('rot', 0.0)), style=dict(c['style'], size=kf_eval(kf.get('size'), u, c['style']['size'])))
                s = (round(s[0] * min(1.0, max(0.0, kf_eval(kf.get('opacity'), u, c.get('opacity', 1.0)))), 3),) + tuple(s[1:]); sk = (s, round(ce['x'], 1), round(ce['y'], 1), round(ce['style']['size'], 1), round(ce['rot'], 2))
            elif c.get('opacity') is not None: s = (round(s[0] * c['opacity'], 3),) + tuple(s[1:]); sk = s
            if run and run['s'] == sk: run['f1'] = f - st_f + 1; continue
            if run and run['r']: out.append(dict(run['r'], f0=run['f0'], f1=run['f1']))
            run = {'s': sk, 'r': card_png(ce, s, W, H, out_dir), 'f0': f - st_f, 'f1': f - st_f + 1}
        if run and run['r']: out.append(dict(run['r'], f0=run['f0'], f1=run['f1']))
    return out


# ---------- 這段要畫哪些字 ----------
def tr_one(TRm, txt):
    """B3：這句有譯文就換成譯文（鍵＝caption_style.tr_hash(tr_text)，同訪談；不需翻或沒譯文＝原文）。"""
    if not TRm or not txt: return txt
    t = caption_style.tr_text([txt])
    return TRm.get(caption_style.tr_hash(t), txt) if caption_style.tr_needs(t) else txt


def tr_texts(story, settings):
    """B3：這支短片會顯示的字幕原文（跟 caption_items 同一套來源：auto／manual／both）→ [文字]，已正規化（空白併一）。"""
    cs = (settings or {}).get('captions') or {}
    src = cs.get('source') if cs.get('source') in ('manual', 'auto', 'both') else 'manual'; out = []
    for it in story or []:
        if src in ('auto', 'both'): out += [str(c.get('text') or '') for c in it.get('captions_auto') or [] if isinstance(c, dict) and not c.get('hide') and not c.get('card')]
        if src in ('manual', 'both'): out.append(str(it.get('caption') or ''))
    return [t for t in (caption_style.tr_text([x]) for x in out) if t]


def tr_info(proj, story, settings):
    """B3：{ok, total（要翻的條數）, done, todo:[{h,t}]（同句只列一次）, map:{原文: 譯文}（監視器用；JS 沒有 sha1，用正規化原文查）}。"""
    C = caption_style.tr_load(proj); seen = set(); todo = []; total = done = 0; mp = {}
    for t in tr_texts(story, settings):
        if not caption_style.tr_needs(t): continue
        h = caption_style.tr_hash(t); total += 1
        if h in C: done += 1; mp[t] = C[h]
        elif h not in seen: seen.add(h); todo.append({'h': h, 't': t})
    return {'ok': True, 'total': total, 'done': done, 'todo': todo, 'map': mp}


def caption_items(item, settings, seg_dur_s, zone=None):
    """→ [(text, style, t0, t1)]，t 是這段輸出時間（秒）；speed 已換算。一行為主：語音字幕與（source＝manual 的）手打字幕超過 max_units 就切成連續幾句。"""
    cs = settings.get('captions') or {}
    if cs.get('enabled') is False: return []
    src = cs.get('source') if cs.get('source') in ('manual', 'auto', 'both') else 'manual'
    st = style_for(item, settings); out = []
    zone = zone or zone_default(settings); mu = max_units(st, zone)
    sp = min(4.0, max(0.25, float(item.get('speed') or 1))); a = float(item.get('in_s') or 0)
    cv = clean_curve(item.get('curve')); b_ = float(item.get('out_s') or 0)
    o2 = (lambda x: curve_src2out(cv, a, b_, x)) if cv and b_ > a else (lambda x: (x - a) / sp)   # W5 #20：有變速曲線＝素材秒照曲線換成輸出秒
    n_auto = 0; TRm = cs.get('_tr') if cs.get('tr') is True else None
    if src in ('auto', 'both'):
        for c in item.get('captions_auto') or []:
            try: t0 = o2(float(c['t0'])); t1 = o2(float(c['t1'])); txt = tr_one(TRm, str(c.get('text') or '').strip())
            except Exception: continue
            t0, t1 = max(0.0, t0), min(seg_dur_s, t1)
            if txt and t1 - t0 > 0.02:
                if not c.get('hide') and not c.get('card'):                    # 隱藏的句子、已轉成字卡的句子（reelcard）不畫；仍算在 n_auto（手打標題的位置才不會跳）
                    for p, u0, u1 in caption_style.split_timed(txt, t0, t1, mu): out.append((p, st, u0, u1))
                n_auto += 1
    man = tr_one(TRm, str(item.get('caption') or '').strip())
    if man and src in ('manual', 'both'):
        mst = dict(st)
        if src == 'both' and n_auto:                                       # 這段真的有自動字幕才把手打的移去當標題（避免疊在同一位置）
            mst['pos'] = 'center' if st['pos'] == 'top' else 'top'
        if src == 'manual':
            for p, u0, u1 in caption_style.split_timed(man, 0.0, seg_dur_s, mu): out.append((p, mst, u0, u1))
        else: out.append((man, mst, 0.0, seg_dur_s))                       # both：手打的是標題，不切
    return out


def zone_for(settings, W, H):
    """9:16 → 平台安全區（settings.export.preset）；其他比例（1:1、4:5、橫式）沒有平台介面 → 四邊留 6%（畫布寬基準，h＝基準高；橫式另帶 w）。"""
    if abs(W / H - 9 / 16) < 0.01: return zone_key(settings)
    hb = int(round(BASE_W * H / W)); m = 0.06
    z = {'top': round(hb * m), 'bot': round(hb * (1 - m)), 'l': round(BASE_W * m), 'r': round(BASE_W * (1 - m)), 'rc': round(BASE_W * (1 - m)), 'rcTop': hb, 'h': hb}
    if landscape(): z['w'] = BASE_W
    return z


def zone_default(settings):
    """沒指定安全區時：直式＝平台鍵；橫式＝6% 邊距。"""
    return zone_for(settings, BASE_W, BASE_H) if landscape() else zone_key(settings)


def seg_captions(item, settings, seg_dur_s, W, H, out_dir, zone=None):
    zone = zone or zone_for(settings, W, H)
    res = []
    for txt, st, t0, t1 in caption_items(item, settings, seg_dur_s, zone):
        h = hashlib.sha1(json.dumps([txt, st, W, H, zone, 'v1'] + ([] if caption_style.font_cjk(st.get('font')) else ['fb1'])).encode()).hexdigest()[:12]   # win87：同上
        out = os.path.join(out_dir, 'cap_%s.png' % h)
        meta = out[:-4] + '.json'
        if os.path.exists(out) and os.path.exists(meta):
            try:
                with open(meta, encoding='utf-8') as fh: r = json.load(fh)
                r['png'] = out
            except Exception: r = None
        else: r = None
        if r is None:
            r = render_png(txt, st, W, H, out, zone)
            if not r: continue
            with open(meta, 'w', encoding='utf-8') as fh: json.dump({k: r[k] for k in ('x', 'y', 'w', 'h')}, fh)
        res.append(dict(r, t0=t0, t1=t1, text=txt))
    return res


# ---------- 調色（story[].color）：ffmpeg 濾鏡＋mpv 即時預覽對照 ----------
# color = {preset:'none'|'warm'|'cool'|'vivid'|'bw'|'film', brightness:0, contrast:1, saturation:1}
#   數值用 ffmpeg eq 的單位：brightness -1～1（加在亮度上，0＝不變；實用 ±0.3）、contrast 0～2（1＝不變）、saturation 0～3（1＝不變）。
#   相容：若 |brightness|>1 或 contrast／saturation>3，當成 -100～100 的滑桿值換算（b/100、1+c/100、1+s/100）。
# 先套 preset、再疊使用者數值（eq 依序：preset 的 eq → 使用者 eq）。preset 定義（可重現、只用內建濾鏡）：
#   warm＝colorbalance 暗／中／亮部偏紅黃（rs/rm/rh +0.05/+0.05/+0.03、bs/bm/bh −0.05/−0.05/−0.03）＋飽和 1.08
#   cool＝colorbalance 偏藍青（rs/rm/rh −0.04/−0.04/−0.02、bs/bm/bh +0.05/+0.05/+0.03）
#   vivid＝eq saturation 1.25、contrast 1.08｜bw＝hue=s=0｜film＝飽和 0.85、curves 提暗部（0→0.06、1→0.96）＋輕微暖（rm +0.03、bm −0.03）
# colorbalance／curves 只吃 RGB：明確用 709 limited ↔ RGB 轉（不讓 ffmpeg 自動用 601 轉，否則顏色偏）。
# mpv 即時預覽（mpv_eq）：mpv 的 brightness／contrast／saturation／gamma 屬性都是 -100～100 整數：
#   mpv brightness＝round(b×100)（mpv 也是把 b/100 加到亮度）｜contrast＝round((c−1)×100)｜saturation＝round((s−1)×100)｜gamma 0（film 用 +6 近似提暗部）。
#   preset 的 eq 部分先乘進 c／s；colorbalance 的冷暖色偏 mpv 屬性做不到 → approx 標 True，note 說明（監視器看不到冷暖，只看得到飽和／對比）。
COLOR_PRESETS = ('none', 'warm', 'cool', 'vivid', 'bw', 'film')
_CP = {   # preset → (RGB 段濾鏡, eq 乘數 contrast, saturation, 亮度加值, mpv gamma)
    'warm': ('colorbalance=rs=0.05:rm=0.05:rh=0.03:bs=-0.05:bm=-0.05:bh=-0.03', 1.0, 1.08, 0.0, 0),
    'cool': ('colorbalance=rs=-0.04:rm=-0.04:rh=-0.02:bs=0.05:bm=0.05:bh=0.03', 1.0, 1.0, 0.0, 0),
    'vivid': ('', 1.08, 1.25, 0.0, 0),
    'bw': ('', 1.0, 0.0, 0.0, 0),
    'film': ("curves=all='0/0.06 0.5/0.52 1/0.96',colorbalance=rm=0.03:bm=-0.03", 1.0, 0.85, 0.0, 6),
}


# col1（2026-11-29）：參數表＝core/color_params.json（範圍、預設、新段係數；監視器與右欄讀同一份）。舊三條＋六預設的濾鏡完全不動（沒用到新欄位＝輸出位元組不變）；
# 新欄位（temp／tint／exposure／highlights／shadows／whites／blacks／vibrance）、Log 還原（settings.media_log）、風格 LUT（color.look）任一有用到 →
# 整條「Log LUT → 新浮點段 → 預設＋eq（照 kgrot.glsl 的定點仿算）→ 風格 LUT×強度」在 numpy 算好烘成一顆 cube，輸出只放一個 lut3d（color_cube）。
# color.on＝false：數值留著、監視器與輸出都當沒調色。
_CPJ = None
def color_params():
    global _CPJ
    if _CPJ is None: _CPJ = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'color_params.json'), encoding='utf-8'))
    return _CPJ
NEW_KEYS = ('temp', 'tint', 'exposure', 'highlights', 'shadows', 'whites', 'blacks', 'vibrance')
VIG_KEYS = ('vignette',)   # color2：暈影＝畫布上的遮罩（color_params.json stage canvas），不是顏色轉換：不進 cube、不算「有調色濾鏡」；成片／交棒用 vignette_png
OPT_KEYS = NEW_KEYS + VIG_KEYS   # 非 0 才寫進 story[].color 的欄位
def color_range(k):
    P = color_params()['params'][k]; return P['range'][0], P['range'][1], P['def']


def norm_color(c):
    """→ {preset, brightness, contrast, saturation[, 新欄位…][, look{lut, mix}]}（夾範圍；沒設定／關掉回 None＝不調色）。"""
    if not isinstance(c, dict) or c.get('on') is False: return None
    def f(k, d):
        try: v = float(c.get(k, d)); return v if v == v else d
        except Exception: return d
    pre = c.get('preset') if c.get('preset') in COLOR_PRESETS else 'none'
    b, ct, sa = f('brightness', 0.0), f('contrast', 1.0), f('saturation', 1.0)
    if abs(b) > 1 or ct > 3 or sa > 3 or ct < 0 or sa < 0:            # -100～100 滑桿值
        if abs(b) > 1: b = b / 100.0
        if ct > 3 or ct < 0: ct = 1 + ct / 100.0
        if sa > 3 or sa < 0: sa = 1 + sa / 100.0
    cl = lambda k, v: round(min(color_range(k)[1], max(color_range(k)[0], v)), 4)
    out = {'preset': pre, 'brightness': cl('brightness', b), 'contrast': cl('contrast', ct), 'saturation': cl('saturation', sa)}
    for k in OPT_KEYS:
        v = cl(k, f(k, 0.0))
        if abs(v) >= 1e-4: out[k] = v
    lk = c.get('look')
    if isinstance(lk, dict) and isinstance(lk.get('lut'), str) and lk['lut'].strip():
        try: mx = float(lk.get('mix', 1))
        except Exception: mx = 1.0
        mx = round(min(1.0, max(0.0, mx if mx == mx else 1.0)), 4)
        if mx > 1e-4: out['look'] = {'lut': lk['lut'].strip(), 'mix': mx}
    if pre == 'none' and abs(out['brightness']) < 1e-4 and abs(out['contrast'] - 1) < 1e-4 and abs(out['saturation'] - 1) < 1e-4 and not any(k in out for k in OPT_KEYS) and 'look' not in out: return None
    return out


def color_clean(o):
    """＝desktop/tlshared.js colorClean（寫回調色欄位的唯一規則，訪談 podcast.cam_colors 用；改一邊要改另一邊）：
    舊三條一律帶、新欄位非 0 才帶、on 只有 false 才帶、look 有檔才帶；全部預設＝None（呼叫端刪掉）。"""
    if not isinstance(o, dict): return None
    P = color_params()['params']
    def num(k, d):
        try: v = float(o.get(k, d) if o.get(k) is not None else d); return v if v == v else d
        except Exception: return d
    cl = lambda k, v: max(P[k]['range'][0], min(P[k]['range'][1], v)) if k in P else v
    import math
    r3 = lambda v: math.floor(v * 1000 + 0.5) / 1000 + 0.0   # ＝JS Math.round(v*1000)/1000（Python round 是銀行家捨入，會差 0.001）
    pre = str(o.get('preset') or 'none')   # ＝colorNow（不認得的預設照存；輸出時 norm_color 當 none）
    n = {'preset': pre, 'brightness': r3(cl('brightness', num('brightness', P['brightness']['def']))), 'contrast': r3(cl('contrast', num('contrast', P['contrast']['def']))),
         'saturation': r3(cl('saturation', num('saturation', P['saturation']['def'])))}
    for k in OPT_KEYS:
        v = r3(cl(k, num(k, P[k]['def'] if k in P else 0.0)))
        if abs(v) >= 0.0005: n[k] = v
    lk = o.get('look')
    if isinstance(lk, dict) and isinstance(lk.get('lut'), str) and lk['lut']:
        try: mx = float(1 if lk.get('mix') is None else lk.get('mix'))
        except Exception: mx = 1.0
        n['look'] = {'lut': lk['lut'], 'mix': r3(max(0.0, min(1.0, mx if mx == mx else 1.0)))}
    if pre == 'none' and abs(n['brightness']) < 0.005 and abs(n['contrast'] - 1) < 0.005 and abs(n['saturation'] - 1) < 0.005 and not any(k in n for k in OPT_KEYS) and 'look' not in n: return None
    if o.get('on') is False: n['on'] = False
    return n


def grade_only(c):
    """norm_color 的結果拿掉暈影（顏色轉換那部分；只剩暈影＝None）。"""
    if not c or not any(k in c for k in VIG_KEYS): return c
    c = {k: v for k, v in c.items() if k not in VIG_KEYS}
    if c['preset'] == 'none' and abs(c['brightness']) < 1e-4 and abs(c['contrast'] - 1) < 1e-4 and abs(c['saturation'] - 1) < 1e-4 and not any(k in c for k in NEW_KEYS) and 'look' not in c: return None
    return c


def vig_amount(color):
    """片段的暈影數量（-1～1；關掉／沒有＝0）。"""
    c = norm_color(color); return c.get('vignette', 0.0) if c else 0.0


def vig_alpha(a, W, H):
    """暈影遮罩：(H, W) uint8 不透明度（疊黑 a<0、疊白 a>0）。式子＝color_params.json vig（＝kgrot.glsl kvAt，tests/test_color_grade.py 對拍）。"""
    import numpy as np
    V = color_params()['vig']
    u = (np.arange(W) + 0.5) / W * 2 - 1; v = (np.arange(H) + 0.5) / H * 2 - 1
    r = np.sqrt((u[None, :] ** 2 + v[:, None] ** 2) / 2)
    t = np.clip((r - V['in']) / (V['out'] - V['in']), 0, 1); m = t * t * (3 - 2 * t)
    k = V['dark'] * -a if a < 0 else V['light'] * a
    return np.floor(255 * k * m + 0.5).astype(np.uint8)


def vignette_png(color, W, H, d):
    """這段的暈影 PNG（W×H RGBA：黑或白＋alpha；依數量與尺寸快取在 d）→ 路徑；沒有暈影回 None。成片（reel_render）與交棒（reel_xml）用同一張。"""
    a = vig_amount(color)
    if abs(a) < 1e-4: return None
    V = color_params()['vig']
    h = hashlib.sha1(json.dumps([round(a, 4), W, H, V['in'], V['out'], V['dark'], V['light']]).encode()).hexdigest()[:12]
    out = os.path.join(d, 'vig_%s.png' % h)
    if os.path.exists(out) and os.path.getsize(out) > 0: return out
    import numpy as np
    from PIL import Image
    os.makedirs(d, exist_ok=True)
    al = vig_alpha(round(a, 4), W, H); rgb = np.full((H, W, 3), 255 if a > 0 else 0, np.uint8)
    tmp = out + '.part.png'; Image.fromarray(np.dstack([rgb, al]), 'RGBA').save(tmp); os.replace(tmp, out)
    return out


def _old_filter(c):
    rgb, pc, ps, pb, _ = _CP.get(c['preset'], ('', 1.0, 1.0, 0.0, 0))
    parts = []
    if rgb: parts.append('scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrp,%s,scale=out_color_matrix=bt709:out_range=tv:in_range=pc,format=yuv420p' % rgb)
    if c['preset'] == 'bw': parts.append('hue=s=0')
    elif abs(pc - 1) > 1e-6 or abs(ps - 1) > 1e-6 or abs(pb) > 1e-6: parts.append('eq=contrast=%.4f:saturation=%.4f:brightness=%.4f' % (pc, ps, pb))
    if abs(c['brightness']) > 1e-4 or abs(c['contrast'] - 1) > 1e-4 or abs(c['saturation'] - 1) > 1e-4:
        parts.append('eq=brightness=%.4f:contrast=%.4f:saturation=%.4f' % (c['brightness'], c['contrast'], c['saturation']))
    return ','.join(parts + ['format=yuv420p'])


def color_filter(c, log=None, proj=None, cdir=None, pix='yuv420p'):
    """ffmpeg 濾鏡串（輸入／輸出都是 yuv420p BT.709 limited）；不調色回 ''。
    log＝這支素材的 Log 還原 LUT 檔名（settings.media_log，已確認開著）；proj＝專案（找 LUT 檔、cube 快取放 暫存/color）；cdir＝cube 快取資料夾（沒有專案時，例如縮圖）。
    pix（intcol）＝輸出像素格式：預設 yuv420p（短片、訪談 MP4，字串跟以前一字不差）；訪談非 MP4 規格（ProRes）傳 10-bit 格式＝一律走 cube（eq 只吃 8-bit），不降成 8-bit。"""
    c = grade_only(norm_color(c))   # color2：暈影不在這裡（vignette_png）
    if c and not log and not any(k in c for k in NEW_KEYS) and 'look' not in c and pix == 'yuv420p': return _old_filter(c)
    if not c and not log: return ''
    p = color_cube(c, log, proj, cdir)
    if not p: return (_old_filter(c) + ('' if pix == 'yuv420p' else ',format=' + pix)) if c else ''
    import hdr_lut
    return ('scale=in_color_matrix=bt709:in_range=tv:out_range=pc,format=gbrpf32le,lut3d=file=%s:interp=tetrahedral,'
            'scale=out_color_matrix=bt709:out_range=tv:in_range=pc,format=%s' % (hdr_lut.ff_path(p), pix))


# ---------- 新浮點 RGB 段＋舊段定點仿算（＝desktop/reel/kgrot.glsl kacha color；改一邊要改另一邊，tests/test_color_grade.py 對拍） ----------
Y709 = (0.2126, 0.7152, 0.0722)
KC_RGB = {'warm': (0.05, 0.05, 0.03, -0.05, -0.05, -0.03, 0), 'cool': (-0.04, -0.04, -0.02, 0.05, 0.05, 0.03, 0), 'film': (0, 0.03, 0, 0, -0.03, 0, 1)}   # ＝monitor.js KC_RGB（_CP 的 colorbalance 數字）


def kn_vals(c):
    """新段參數 → 監視器 shader 參數（monitor.js knVals 同式）：{gr, gg, gb, lo, hi, sh, hl, vb}；全部恆等回 None。"""
    if not c or not any(abs(c.get(k, 0)) >= 1e-4 for k in NEW_KEYS): return None
    K = color_params()['coef']; t, n, e = c.get('temp', 0), c.get('tint', 0), c.get('exposure', 0)
    g = [1 + t * K['temp'] + n * K['tint'] / 2, 1 - n * K['tint'], 1 - t * K['temp'] + n * K['tint'] / 2]
    y = sum(a * w for a, w in zip(g, Y709)); x = 2 ** (e / K['gamma'])
    g = [v / y * x for v in g]
    return {'gr': g[0], 'gg': g[1], 'gb': g[2], 'lo': c.get('blacks', 0) * K['blacks'], 'hi': 1 + c.get('whites', 0) * K['whites'],
            'sh': c.get('shadows', 0) * K['shadows'], 'hl': c.get('highlights', 0) * K['highlights'], 'vb': c.get('vibrance', 0) * K['vibrance']}


def kn_apply(p, v):
    """p：(N,3) 709 編碼 R'G'B'（0～1）→ 新段之後（0～1）。＝kgrot.glsl knSect。"""
    import numpy as np
    W = np.array(Y709)
    p = p * np.array([v['gr'], v['gg'], v['gb']])
    p = v['lo'] + p * (v['hi'] - v['lo'])
    y = p @ W; yc = np.clip(y, 0, 1)
    y2 = y + v['sh'] * yc * (1 - yc) ** 3 + v['hl'] * yc ** 3 * (1 - yc)
    p = np.where((y > 1e-4)[:, None], p * (y2 / np.maximum(y, 1e-4))[:, None], p + (y2 - y)[:, None])
    s = np.clip(p.max(1) - p.min(1), 0, 1); y = p @ W
    p = y[:, None] + (p - y[:, None]) * (1 + v['vb'] * (1 - s))[:, None]
    return np.clip(p, 0, 1)


def kc_stage(c, b, s):
    """ffmpeg vf_eq（gamma 1）定點參數（＝monitor.js kcStage）：參數先過 '%.4f' 再當 float32；恆等的平面傳 C 4096、B 0。"""
    import struct
    q = lambda v: struct.unpack('f', struct.pack('f', float('%.4f' % v)))[0]
    c, b, s = q(c), q(b), q(s); T = lambda x: int(x)
    yOn, cOn = not (c == 1 and b == 0), s != 1; Cy, Cc = T(c * 4096), T(s * 4096)
    return [Cy if yOn else 4096, (T(T(100 * b + 100) * 511 / 200) - 128 - T(Cy / 32)) if yOn else 0, Cc if cOn else 4096, (127 - T(Cc / 32)) if cOn else 0]


def kc_old_on(c):
    return bool(c) and (c['preset'] != 'none' or abs(c['brightness']) > 1e-4 or abs(c['contrast'] - 1) > 1e-4 or abs(c['saturation'] - 1) > 1e-4)


def kc_old_apply(p, c):
    """舊段（預設的 colorbalance／curves＋預設 eq＋使用者 eq）在 R'G'B' 上的定點仿算（＝kgrot.glsl kcComp／kcCurve／kcEq）。"""
    import numpy as np
    R = KC_RGB.get(c['preset'], (0, 0, 0, 0, 0, 0, 0)); _, pc, ps, pb, _ = _CP.get(c['preset'], ('', 1.0, 1.0, 0.0, 0)); st = []
    if c['preset'] != 'bw' and (abs(pc - 1) > 1e-6 or abs(ps - 1) > 1e-6 or abs(pb) > 1e-6): st.append(kc_stage(pc, pb, ps))
    if abs(c['brightness']) > 1e-4 or abs(c['contrast'] - 1) > 1e-4 or abs(c['saturation'] - 1) > 1e-4: st.append(kc_stage(c['contrast'], c['brightness'], c['saturation']))
    p = np.clip(p, 0, 1)
    if R[6]:
        x = p; lo = -0.12 * x ** 3 / 3 + 0.12 * (0.5 - x) + 1.05 * x; t = x - 0.5; u = 1 - x; hi = -0.12 * u ** 3 / 3 + 1.05 * u + 1.92 * t
        p = np.clip(np.where(x < 0.5, lo, hi), 0, 1)
    l = p.max(1) + p.min(1)
    def comp(v, s_, m_, h_):
        s_ = s_ * np.clip((0.333 - l) * 4 + 0.5, 0, 1) * 0.7
        m_ = m_ * np.clip((l - 0.333) * 4 + 0.5, 0, 1) * np.clip((1 - l - 0.333) * 4 + 0.5, 0, 1) * 0.7
        h_ = h_ * np.clip((l + 0.333 - 1) * 4 + 0.5, 0, 1) * 0.7
        return np.clip(v + s_ + m_ + h_, 0, 1)
    p = np.stack([comp(p[:, 0], R[0], R[1], R[2]), p[:, 1], comp(p[:, 2], R[3], R[4], R[5])], 1)
    yp = p @ np.array(Y709)
    Y = np.floor(16 + 219 * yp + 0.5); U = np.floor(128 + 224 * (p[:, 2] - yp) / 1.8556 + 0.5); V = np.floor(128 + 224 * (p[:, 0] - yp) / 1.5748 + 0.5)
    if c['preset'] == 'bw': U = np.full_like(U, 128.0); V = np.full_like(V, 128.0)
    eq = lambda v, cc, bb: np.clip(np.floor(v * cc / 4096.0) + bb, 0, 255)
    for x in st: Y = eq(Y, x[0], x[1]); U = eq(U, x[2], x[3]); V = eq(V, x[2], x[3])
    yp = (Y - 16) / 219.0; pb_ = (U - 128) / 224.0; pr_ = (V - 128) / 224.0
    return np.clip(np.stack([yp + 1.5748 * pr_, yp - 0.1873 * pb_ - 0.4681 * pr_, yp + 1.8556 * pb_], 1), 0, 1)


def lut_dir(proj):
    """專案裡的使用者 LUT（套用時從 App 的 LUT 庫複製一份進來，專案可攜）：新結構 專案檔/luts，舊結構 reel/luts。"""
    if not proj: return None
    new = os.path.join(proj, common.REEL_DIRS['cfg'])
    return os.path.join(new if os.path.isdir(new) or not os.path.isdir(os.path.join(proj, 'reel')) else os.path.join(proj, 'reel'), 'luts')


LUT_LIB = None   # 縮圖專用：專案 luts/ 沒有時退到 App 的 LUT 庫讀（不必為了縮圖把整個庫複製進專案；輸出／監視器不設，照舊只看專案；colorfix 🟢9）


def lut_file(name, proj):
    if not name or not proj: return None
    p = os.path.join(lut_dir(proj), os.path.basename(str(name)))
    if os.path.isfile(p): return p
    if LUT_LIB:
        p = os.path.join(LUT_LIB, os.path.basename(str(name)))
        if os.path.isfile(p): return p
    return None


def color_chain(p, c, log_lut=None, look_lut=None):
    """整條調色（R'G'B' 0～1，(N,3)）：Log LUT → 新段 → 舊段 → 風格 LUT×強度。log_lut／look_lut＝hdr_lut.read_lut 的結果。"""
    import numpy as np, hdr_lut
    if log_lut is not None: p = hdr_lut.lut_sample(log_lut, p)
    v = kn_vals(c)
    if v: p = kn_apply(p, v)
    if kc_old_on(c): p = kc_old_apply(p, c)
    if look_lut is not None and c and c.get('look'):
        m = c['look']['mix']; p = p * (1 - m) + hdr_lut.lut_sample(look_lut, p) * m
    return np.clip(p, 0, 1)


CUBE_FORMULA = 1   # 改 kn_apply／kc_old_apply／color_chain 公式時 +1，舊 暫存/color 的 cube 才會重烘（colorfix 🟢11）


def color_cube(c, log=None, proj=None, cdir=None):
    """烘 cube（依參數＋LUT 內容雜湊快取）→ 路徑；LUT 檔不見就略過那一段（回 None＝整個都不能算）。"""
    import hdr_lut
    L = color_params()['lut']; lg = lut_file(log, proj) if log else None
    lk = lut_file(c['look']['lut'], proj) if c and c.get('look') else None
    if c and c.get('look') and not lk: c = dict(c); c.pop('look')
    if not c and not lg: return None
    size = L['out_size'] if (lg or lk) else L['new_size']
    sig = lambda f: [os.path.basename(f), os.path.getsize(f), int(os.path.getmtime(f))] if f else None
    hk = [color_params()['ver'], color_params()['coef'], c, sig(lg), sig(lk), size] + ([CUBE_FORMULA] if CUBE_FORMULA > 1 else [])   # 公式版本>1 才進簽章（=1 時簽章與舊版位元組相同，舊專案快取檔名不變）
    h = hashlib.sha1(json.dumps(hk, sort_keys=True).encode()).hexdigest()[:16]
    d = cdir or (common.rpath(proj, 'color') if proj else hdr_lut.LUT_DIR); out = os.path.join(d, 'col_%s.cube' % h)
    if os.path.exists(out) and os.path.getsize(out) > 0: return out
    os.makedirs(d, exist_ok=True)
    try:
        cc = c or {'preset': 'none', 'brightness': 0.0, 'contrast': 1.0, 'saturation': 1.0}
        rgb = hdr_lut.grid(size)
        res = color_chain(rgb, cc, hdr_lut.read_lut(lg) if lg else None, hdr_lut.read_lut(lk) if lk else None)
        hdr_lut.save_cube(out, res, size, 'atro color %s' % h)
    except Exception as e:
        print('調色 cube 產生失敗：%s' % e, flush=True)
        w = '調色／Log 還原／風格 LUT 沒套上（cube 產生失敗：%s）' % str(e)[:80]   # colorfix 🟡2：輸出要明確警告，不能只 print
        if w not in WARN: WARN.append(w)
        return None
    return out


def mpv_eq(color):
    """同一組調色換成 mpv 屬性（-100～100 整數）：{brightness, contrast, saturation, gamma, approx, note}。"""
    c = norm_color(color) or {'preset': 'none', 'brightness': 0.0, 'contrast': 1.0, 'saturation': 1.0}
    _, pc, ps, pb, pg = _CP.get(c['preset'], ('', 1.0, 1.0, 0.0, 0))
    cl = lambda v: int(max(-100, min(100, round(v))))
    out = {'brightness': cl((c['brightness'] + pb) * 100), 'contrast': cl((c['contrast'] * pc - 1) * 100),
           'saturation': cl((c['saturation'] * ps - 1) * 100), 'gamma': cl(pg), 'approx': c['preset'] in ('warm', 'cool', 'film'), 'note': ''}
    if out['approx']: out['note'] = '冷暖色偏（colorbalance）在監視器預覽看不到，整支影片才有'
    return out


# ---------- ASS（監視器預覽） ----------
def _assc(rgb): return '&H%02X%02X%02X&' % (rgb[2], rgb[1], rgb[0])
def _n1(v): return round(v * 10) / 10


def ass_for(text, style, ox=0.0, oy=0.0, zone='ig'):
    """一則字幕的 ASS 事件文字（多行；1080×1920 座標＋偏移）。字級 px×ASS_FS≈libass \\fs（mpv 實測跟 PNG 等寬）。"""
    L = layout(text, style, zone)
    if not L: return ''
    P = L['P']; out = []; fn = caption_style.font_name(L.get('font'))
    if P['box']:
        for ln in L['lines']:
            x0 = ln['cx'] - ln['w'] / 2 - L['padx'] + ox; x1 = ln['cx'] + ln['w'] / 2 + L['padx'] + ox
            y0 = ln['top'] - L['pady'] + oy; y1 = ln['top'] + L['lh'] + L['pady'] + oy
            out.append('{\\an7\\pos(0,0)\\shad0\\bord0\\1c&H000000&\\1a&H%02X&\\p1}m %s %s l %s %s %s %s %s %s{\\p0}' % (int(255 * (1 - BOX_ALPHA)), _n1(x0), _n1(y0), _n1(x1), _n1(y0), _n1(x1), _n1(y1), _n1(x0), _n1(y1)))
    for ln in L['lines']:
        t = caption_style.fb_ass(ln['text'].replace('\\', '＼').replace('{', '｛').replace('}', '｝'), L.get('font'))   # win87：沒中文的字體＝漢字段 \\fn 換後備（= monitor.js capAssOne）
        out.append('{\\an5\\pos(%s,%s)\\fn%s\\fs%d\\b%d\\bord%s\\3c%s\\shad%s\\4c&H000000&\\4a&HA0&\\1c%s\\1a&H00&}%s'
                   % (_n1(ln['cx'] + ox), _n1(ln['cy'] + oy), fn, round(L['fs'] * ASS_FS), 1 if P['bold'] else 0, _n1(L['stroke'] * 0.75), _assc(_hex(L.get('bc')) or P.get('stroke_fill') or (0, 0, 0)), 2 if L['stroke'] else 0, _assc(_hex(L.get('color')) or P['fill']), t))   # fx2 #18 邊框色＋W3 字色覆蓋（= monitor.js capAssOne）
    return '\n'.join(out)


def ass_events(item, settings, ox=0.0, oy=0.0, seg_dur_s=None):
    """這段所有字幕的 ASS：[{t0, t1, ass}]（t＝這段輸出時間，秒）。前端依播放頭挑出 t0≤t<t1 的串起來送 osd-overlay。"""
    zone = zone_default(settings)
    if seg_dur_s is None:
        sp = min(4.0, max(0.25, float(item.get('speed') or 1)))
        seg_dur_s = max(0.0, (float(item.get('out_s') or 0) - float(item.get('in_s') or 0)) / sp)
    return [{'t0': round(t0, 3), 't1': round(t1, 3), 'ass': ass_for(txt, st, ox, oy, zone)} for txt, st, t0, t1 in caption_items(item, settings, seg_dur_s, zone)]


def _main():
    a = sys.argv[1:]
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if '--demo' in a:
        od = a[a.index('--demo') + 1]; os.makedirs(od, exist_ok=True)
        from PIL import Image
        for pre in PRESETS:
            for pos in ('under', 'bottom', 'center', 'top'):
                bg = Image.new('RGBA', (BASE_W, BASE_H), (90, 120, 150, 255))
                r = render_png('五靈精選 Reels 字幕測試，自動換行看看會不會超出安全區 OK', {'preset': pre, 'pos': pos}, BASE_W, BASE_H, os.path.join(od, '%s_%s.png' % (pre, pos)))
                bg.alpha_composite(Image.open(r['png']), (r['x'], r['y'])); bg.convert('RGB').save(os.path.join(od, 'comp_%s_%s.jpg' % (pre, pos)))
        print(json.dumps({'ok': True, 'dir': od, 'font': font(64)[1], 'warnings': WARN}, ensure_ascii=False)); return
    if '--project' not in a: print(json.dumps({'ok': False, 'error': '用法：--project <專案> --ass [--seg id]'}, ensure_ascii=False)); sys.exit(1)
    proj = a[a.index('--project') + 1]; seg = a[a.index('--seg') + 1] if '--seg' in a else None
    st = load_settings(proj); ev = {}
    try:
        with open(common.rpath(proj, 'story.json'), encoding='utf-8') as fh: d = json.load(fh)
        story = d.get('story', []) if isinstance(d, dict) else d
    except Exception: story = []
    if '--tr-info' in a: print(json.dumps(tr_info(proj, story, st), ensure_ascii=False)); return   # B3：翻譯待辦＋譯文對照（App 的 cap_tr 用）
    for it in story:
        if seg and it.get('id') != seg: continue
        ev[it.get('id')] = ass_events(it, st, float(a[a.index('--ox') + 1]) if '--ox' in a else 0.0, float(a[a.index('--oy') + 1]) if '--oy' in a else 0.0)
    print(json.dumps({'ok': True, 'res': [BASE_W, BASE_H], 'font': font(64)[1], 'events': ev, 'warnings': WARN}, ensure_ascii=False))


if __name__ == '__main__': _main()
