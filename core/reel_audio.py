"""Reels 聲音處理：組 ffmpeg 音訊濾鏡圖（給 reel_render 在串接後的混音步驟用）。
build(story, music, settings, total_s, *, fps, sr, voice_in, bounds, measured, norm, probe) → dict 或 None（API 說明見檔尾／scratchpad r7_w-audio/API.md）
處理順序：
 1) 片段原音（輸入 voice_in＝串接好的成片）：依各段在成片時間軸的區間切開，各段套 gain_db、fade_in、fade_out 再接回（只有有設定時才切）。
    區間＝bounds，沒給就由 story 算（每段 (out-in)/speed 秒，trans_in 是 dissolve 就往前重疊 dur 秒；重疊區算進來的那段）。
 2) 音樂：每條 aresample→從 in_s 起→start_s 延遲→gain_db→淡入淡出（W10：每條自己的 fade_in／fade_out，沒設＝淡入 audio.music_fade_in、淡出 0.5 秒）→疊成一軌。
 3) 人聲閃避（audio.duck、duck_db）：原音當 sidechain 壓音樂。偵測訊號先放大 30 dB 並硬削波成固定 0 dBFS，
    這樣壓縮量只取決於門檻（≈ duck_db），不隨說話大小飄；attack 30 ms、release 400 ms（不會一字一抖）。
    ui87b（2026-11-19 作者）：音效（music.json 裡 kind=='sfx'）不被閃避壓——拆成自己一組 [s*]，在 sidechain 之後才跟人聲＋（壓過的）音樂一起混。
 4) 原音＋音樂 → 響度標準化（audio.loudnorm、audio.lufs；TP -1.5）→ 重取樣回 sr → alimiter 限幅 → 截到 total_s。
    單次模式為 loudnorm 動態；給 measured（measure() 的結果）＝兩次模式 linear，準很多（短片建議兩次）。
v0.5.21 多軌（作者：短片時間軸改多軌）：
 - 旁白軌 voice（<專案>/reel/voice.json）：每條 {file, start_s, in_s, out_s, gain_db, mute}，跟原音混在一起當「人聲」（也當閃避的 sidechain）。
 - 軌道狀態 tracks（settings.json 的 tracks：orig 原始聲音／main 主混音／vo 旁白／music 音樂，各 {mute, solo}）：有任何 solo＝只留 solo 的軌；
   成片、預覽、響度量測都照這個（跟 Premiere 一樣，靜音的軌輸出也聽不到）。原音／主混音是在 reel_render 每段組聲音時決定，這裡只管旁白與音樂。
 - 主混音 main_mix(spec)：多機訪談專案（project.json podcast.main_audio）時，素材是某台攝影機的片段改用「對齊過的主混音」：
   錄音機時間＝攝影機檔時間 − offset（speakers[].camera_offset_s、wide.offset_s）。clip_src() 決定每段用哪個來源。"""
import json, math, os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

AUDIO_DEFAULTS = {'duck': True, 'duck_db': -10.0, 'loudnorm': True, 'lufs': -14.0, 'music_fade_in': 0.3}
RANGES = {'duck_db': (-30.0, 0.0), 'lufs': (-30.0, -5.0), 'music_fade_in': (0.0, 5.0)}
MUSIC_FADE_OUT = 0.5
DUCK_RATIO = 20.0
GAIN_RANGE = (-40.0, 20.0)
PEAK_LIMIT = 0.794          # 限幅 -2 dBFS 取樣峰值（真峰值通常 ≤ -1 dBTP）
MAX_NORM_GAIN = 40.0


TRACK_KEYS = ('orig', 'main', 'vo', 'music')


SPK = 'spk:'          # H2c：講話者分軌的軌道鍵＝spk:<common.spk_id>；預設靜音（主混音已經有他們的聲音，避免疊兩層）


def clean_tracks(t):
    """settings.tracks → {orig|main|vo|music: {mute, solo}}（缺的補 False；solo 一律 False＝忽略）。
    H2c：另外保留 spk:<代號> 的分軌 {mute（沒寫＝True）, solo False, gain_db}。"""
    t = t if isinstance(t, dict) else {}
    out = {k: {'mute': bool((t.get(k) or {}).get('mute', False)) if isinstance(t.get(k), dict) else False,
               'solo': False} for k in TRACK_KEYS}   # fix87：拿掉 Solo（作者 2026-11-18），舊專案存的 solo 一律忽略；欄位留著給舊呼叫端
    for k, v in t.items():
        if isinstance(k, str) and k.startswith(SPK) and isinstance(v, dict):
            out[k] = {'mute': bool(v.get('mute', True)), 'solo': False, 'gain_db': max(GAIN_RANGE[0], min(GAIN_RANGE[1], _f(v.get('gain_db'))))}
    return out


FADE_CURVES = ('tri', 'log', 'exp', 'hsin', 'qsin')   # fx3 #24：淡入淡出曲線＝ffmpeg afade curve=（線性／對數／指數／S 曲線／等功率）；時間軸 timeline.js FADE_CV、fadeK 同一組公式


def fade_curve(x, k):
    """片段／音樂的 fade_in_curve／fade_out_curve（k＝'fade_in'｜'fade_out'）；沒有或不認得＝tri（線性，舊專案照舊）。"""
    c = (x or {}).get(k + '_curve') if isinstance(x, dict) else None
    return c if c in FADE_CURVES else 'tri'


def afade(t, st, d, curve, nd=4):
    """afade 濾鏡字串；curve＝tri 時跟舊版一字不差（不加 curve=，舊專案輸出不變）。nd＝秒數小數位（片段 4、音樂 3；音樂淡出起點照舊 6 位）。"""
    if t == 'in': f = ',afade=t=in:st=0:d=%.*f' % (nd, d)
    else: f = ',afade=t=out:st=%.*f:d=%.*f' % (6 if nd == 3 else nd, st, nd, d)
    return f + (':curve=%s' % curve if curve != 'tri' else '')


# ---------- aud1 一鍵人聲優化（audio_fx；計畫_聲音調整_2026-11-29 §2.2、§4.1）----------
# 一個物件＝一個片段或一條旁白：{on, low, bright, dyn, nr}。沒動過（沒有 audio_fx、on 不是 True）＝不寫檔、不產濾鏡，舊專案輸出一字不差。
# 鏈的順序固定（R1～R8，不給使用者改）：高通 → 去噪 → 壓縮（含補償增益）→ 壓縮後才做 EQ（低擱架、壓縮補償、亮度、去噪補償）→ 限幅 -1 dBFS。
# 監視器（desktop/tlshared.js AUDFX）照同一張表產同一串字，tests/test_audio_fx.py 逐格對拍；改這張表兩邊要一起改。
FX_DEF = {'low': 2, 'bright': 3, 'dyn': 2, 'nr': 1}        # 亮度預設＝中間偏右一格（作者 2026-11-29）；去噪預設輕
FX_MAX = {'low': 4, 'bright': 4, 'dyn': 4, 'nr': 2}
FX_HP = (110, 90, 90, 65, 60)                                # 低頻 薄→厚：高通 Hz（預設格 90，aud1b 依真人聲校）
FX_LOWSH = ('-12', '-10', '-8', '-6', '-4')                  # 低頻：200 Hz 低擱架 dB（預設格 -8，aud1b）
FX_BRIGHT = (2.0, 5.5, 9.0, 12.5, 15.0)                      # 亮度 柔→亮：4 kHz 高擱架 dB（預設格 9.0＋FX_DYN[2] 補償 -1.0＝11.5，aud1b）
FX_NR = (None, ('10', '-50'), ('18', '-45'))                 # 去噪 關／輕／強：afftdn nr、nf（輕＝兩案實用值 nr=10）
FX_NR_HF = (0.0, 1.0, 2.5)                                   # 去噪吃掉 12 kHz 以上的靜態補償 dB（R6；按量測自動補回留二期）
# 新每軌預設（作者 2026-12-09 聽 A/B 選 ⑥）：只在一軌「第一次開人聲優化」時寫進 audio_fx（＝desktop AUDFX.FIRST；preview FX_FIRST、短片 fx-on、op mic 用）。
# base:6＝旋鈕以 ⑥ 為基準：預設格 4 kHz 高擱架 0、200 Hz 低擱架 −3、不加 12 kHz 去噪補償（旋鈕照舊相對移動）；沒有 base 的舊專案照原表，聲音不變。
FX_FIRST = {'deess': 2, 'base': 6}
FX_BASE_LV = (6,)
FX_BASE6 = {'low': -3.0, 'high': 0.0, 'hf': 0.0}                 # ⑥ 預設格的低擱架／高擱架／去噪補償 dB（旋鈕每格照原表差值加減）
#          壓縮門檻（線性）  ratio  makeup（線性）  壓縮後 250 Hz 補償 dB  壓縮後高頻補償 dB（R3：壓縮會把 5 kHz↑／155～390 Hz 相對拉高）
FX_DYN = (('0.063096', '1.6', '1.7', 0.0, 0.0),            # 自然  LRA≈9
          ('0.050119', '2', '2.2', -0.5, -0.5),
          ('0.039811', '2.8', '3', -1.0, -1.0),         # 中間  LRA≈6（R8）
          ('0.031623', '3.5', '3.8', -1.5, -1.5),
          ('0.025119', '4.5', '5', -2.0, -2.0))            # 平穩  LRA≈4.5
FX_LIMIT = '0.891251'                                        # -1 dBFS


def fx_clean(x):
    """任意值 → 正規化的 audio_fx 旋鈕部分（只留 on:True 和跟預設不同的旋鈕）；沒開／不合法＝None。非整數四捨五入、超範圍夾住。
    aud2：開著且有 EQ（eq_clean 不是 None）＝多一個 'eq'。"""
    if not isinstance(x, dict) or x.get('on') is not True: return None
    out = {'on': True}
    for k in ('low', 'bright', 'dyn', 'nr'):
        if k not in x: continue
        try: v = float(x[k])
        except Exception: continue
        if v != v or v in (float('inf'), float('-inf')): continue   # NaN／±Infinity 丟掉（JS isFinite 同）
        v = int(min(FX_MAX[k], max(0, round(v))))
        if v != FX_DEF[k]: out[k] = v
    eq = eq_clean(x.get('eq'))
    if eq: out['eq'] = eq
    mt = mt_clean(x.get('match'))                     # aud3：參考匹配／麥克風修正（跟 eq 一樣，人聲優化關著也照樣作用）
    if mt: out['match'] = mt
    for k, ok_ in (('deess', DEESS_LV), ('hum', HUM_HZ), ('dn', DN_LV), ('base', FX_BASE_LV)):   # S1 聲音校正：去齒音格、嗡聲基頻；dfn2：AI 降噪檔位（1 一般／2 強力；沒開＝不存；跟 eq 一樣，人聲優化關著也照樣作用；不進濾鏡鏈，另由 common.dn_* 處理成檔）
        v = x.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v in ok_: out[k] = int(v)
    return out


def fx_store(x):
    """存檔用：開著＝fx_clean 的結果；關著但旋鈕不是預設或有 EQ＝{on:False,…}（讓使用者關掉再開還記得旋鈕；EQ 關著也照樣作用）；其餘＝None（刪欄位）。"""
    if not isinstance(x, dict): return None
    c = fx_clean(dict(x, on=True))
    if x.get('on') is True: return c
    return dict(c, on=False) if len(c) > 1 else None


def fx_on(x):
    return isinstance(x, dict) and x.get('on') is True


def _g(v):
    """dB → 濾鏡字串（整數不帶小數點；跟 desktop/tlshared.js AUDFX.g 同一格式）。"""
    r = round(float(v) * 2) / 2.0
    return '%d' % r if r == int(r) else '%.1f' % r


# ---------- aud2 弧線 EQ（audio_fx.eq；計畫 §3、§4.1）----------
# 最多 6 段，每段 {t, f, g, q, on}：t＝bell（鐘形 equalizer）／ls（低擱架）／hs（高擱架）／hp（高通）／lp（低通）；hp／lp 沒有 g。
# 排在壓縮之後（R3）：人聲優化開著＝插在限幅前面；關著＝EQ 單獨作用（不加壓縮、不加限幅）。g＝0 的鐘形／擱架與 on:false 的段不產濾鏡。
# 跟預設 6 段完全一樣＝不存（eq_clean 回 None）；舊專案沒有 eq＝濾鏡字串一字不差。desktop/tlshared.js AUDFX 同一張表（tests/test_audio_fx.py 對拍）。
EQ_TYPES = ('bell', 'ls', 'hs', 'hp', 'lp')
EQ_N = 6
EQ_F = (20, 20000)
EQ_G = (-18.0, 18.0)
EQ_Q = (0.1, 10.0)
EQ_DEF = ({'t': 'hp', 'f': 70, 'q': 0.71, 'on': False}, {'t': 'ls', 'f': 150, 'g': 0.0, 'q': 0.71}, {'t': 'bell', 'f': 300, 'g': 0.0, 'q': 1.0},
          {'t': 'bell', 'f': 630, 'g': 0.0, 'q': 1.4}, {'t': 'bell', 'f': 3000, 'g': 0.0, 'q': 1.0}, {'t': 'hs', 'f': 8000, 'g': 0.0, 'q': 0.71})
EQ_FILT = {'bell': 'equalizer', 'ls': 'lowshelf', 'hs': 'highshelf', 'hp': 'highpass', 'lp': 'lowpass', 'tilt': 'tiltshelf', 'notch': 'equalizer'}
# W3（2026-12-08）：v:2 的修正 EQ／音色加段（eq_band(b, True)）才認的擴充：傾斜 tilt（ffmpeg tiltshelf，繞 f 旋轉；g＝高頻端 dB、低頻端 −g，
# 字串寫 g=-g，因為 ffmpeg 的 g 是低頻端）、凹口 notch（equalizer，g 只能 ≤0）；增益下限 −30、Q 上限 30。舊格式（audio_fx.eq）維持 EQ_TYPES／EQ_G／EQ_Q。
EQ_TYPES2 = EQ_TYPES + ('tilt', 'notch')
EQ_G2 = (-30.0, 18.0)
EQ_Q2 = (0.1, 30.0)


def _num(v, dp):
    """數字 → 濾鏡字串：dp 位小數、去掉尾端 0（跟 tlshared AUDFX.num 同一格式；值先經 _q 量化，不會碰到 .5 的進位差異）。"""
    t = '%.*f' % (dp, v)
    if '.' in t: t = t.rstrip('0').rstrip('.')
    return '0' if t in ('-0', '') else t


def _q(v, k):
    """量化到 1/k（round(v·k)/k；Python round＝.5 取偶數，JS 用同一個 pyRound，兩邊算出同一個浮點數）。"""
    return round(float(v) * k) / k


def eq_band(b, v2=False):
    """一段 → 正規化的 dict；不合法＝None。v2＝W3 擴充範圍（傾斜、凹口、增益 −30、Q 30）。"""
    TY, G, Q = (EQ_TYPES2, EQ_G2, EQ_Q2) if v2 else (EQ_TYPES, EQ_G, EQ_Q)
    if not isinstance(b, dict) or b.get('t') not in TY: return None
    try: f = float(b.get('f')); q = float(b.get('q', 0.71)); g = float(b.get('g', 0.0) or 0.0)
    except Exception: return None
    if f != f or q != q or g != g: return None
    o = {'t': b['t'], 'f': int(min(EQ_F[1], max(EQ_F[0], round(f))))}
    if b['t'] not in ('hp', 'lp'): o['g'] = min(G[1], max(G[0], _q(g, 10)))
    if b['t'] == 'notch': o['g'] = min(0.0, o['g']) + 0.0
    o['q'] = min(Q[1], max(Q[0], _q(q, 100)))
    if b.get('on') is False: o['on'] = False
    return o


def eq_clean(x):
    """audio_fx.eq → 正規化的段落清單（最多 6 段）；不是清單／全部不合法／跟預設 6 段一樣＝None。"""
    if not isinstance(x, list): return None
    out = [o for o in (eq_band(b) for b in x[:EQ_N]) if o]
    if not out or out == [eq_band(b) for b in EQ_DEF]: return None
    return out


def eq_active(o):
    return o.get('on') is not False and (o['t'] in ('hp', 'lp') or abs(o.get('g', 0.0)) > 1e-9)


def eq_chain(eq, named=False):
    """正規化後的 eq → 濾鏡串（沒有作用的段略過）；named＝每段帶名字 <濾鏡>@q<第幾段>（監視器 af-command 用；輸出不帶）。"""
    f = []
    for i, o in enumerate(eq or []):
        if not eq_active(o): continue
        n = EQ_FILT[o['t']] + ('@q%d' % (i + 1) if named else '')
        if o['t'] in ('hp', 'lp'): f.append('%s=f=%d:poles=2:t=q:w=%s' % (n, o['f'], _num(o['q'], 2)))
        else: f.append('%s=f=%d:t=q:w=%s:g=%s' % (n, o['f'], _num(o['q'], 2), _num(-o['g'] if o['t'] == 'tilt' else o['g'], 1)))
    return ','.join(f)


FX_LAG = 0.025                                         # afftdn 的固定延遲（秒；ffmpeg 內是 sr/40 樣本）
FX_LAG_CUT = ',atrim=start=%s,asetpts=PTS-STARTPTS' % FX_LAG


# ---------- S1 聲音校正（2026-12-05；研究_聲音校正範圍 §2.4）----------
# audio_fx.deess＝1 輕／2 中（ffmpeg deesser，只壓刺的瞬間；沒有固定延遲）；audio_fx.hum＝50／60（基頻與 2～4 倍頻各一個窄凹口）。沒開＝濾鏡字串一字不差。
DEESS = (None, 'deesser=i=0.4:f=0.6', 'deesser=i=0.5:f=0.6')   # 格值（示範講座夾具實測：齒音格 5～10 kHz 輕約 -4 dB、中約 -8 dB，母音格 < 0.5 dB）
DEESS_LV = (1, 2)
DN_LV = (1, 2)
HUM_HZ = (50, 60)


def hum_chain(x):
    v = x.get('hum') if isinstance(x, dict) else None
    if isinstance(v, bool) or v not in HUM_HZ: return ''
    return ','.join('bandreject=f=%d:t=h:w=%d' % (int(v) * k, 2 if k == 1 else 3) for k in (1, 2, 3, 4))


def deess_chain(x):
    v = x.get('deess') if isinstance(x, dict) else None
    return DEESS[int(v)] if not isinstance(v, bool) and v in DEESS_LV else ''


def fx_lag(x):
    """這組 audio_fx 的鏈會讓聲音晚幾秒（有去噪＝25 ms，其餘 0）。輸出端每段要多取這麼長的尾巴，鏈尾端的 atrim 才補得回長度。"""
    if isinstance(x, dict) and x.get('v') == 2:
        v = fx2_clean(x)['chain']; return (FX_LAG if v['nr']['fft'] else 0.0) + (MT_LAG if mt_lagged(v['match']) else 0.0)
    c = fx_clean(x)
    lag = FX_LAG if c and dict(FX_DEF, **c)['nr'] else 0.0
    return lag + (MT_LAG if isinstance(x, dict) and mt_lagged(mt_clean(x.get('match'))) else 0.0)   # aud3：參考匹配的 FIR 晚 MT_LAG


def fx_chain_v1(x):
    """舊鏈（model 1 旋鈕格）→ 濾鏡字串。W1 起只當閘門參考：fx_chain 走 fx_v1_to_v2＋fx2_chain，必須跟這裡一字不差。"""
    if not isinstance(x, dict): return ''
    E = ','.join(v for v in (mt_chain(mt_clean(x.get('match'))), eq_chain(eq_clean(x.get('eq')))) if v)   # aud3：匹配在使用者 EQ 之前（都在壓縮之後，R3）
    c = fx_clean(x); hm, de = hum_chain(x), deess_chain(x)
    if not c: return ','.join(v for v in (hm, E, de) if v)
    k = dict(FX_DEF, **{a: b for a, b in c.items() if a not in ('on', 'eq')})
    f = ['highpass=f=%d:poles=2' % FX_HP[k['low']]]
    if hm: f.append(hm)
    if FX_NR[k['nr']]: f.append('afftdn=nr=%s:nf=%s:tn=1' % FX_NR[k['nr']] + FX_LAG_CUT)   # afftdn 固定晚 sr/40 樣本（25 ms）→ 緊接著切掉開頭 25 ms；調用端要多給 fx_lag() 秒的尾巴
    th, ra, mk, cl, ch = FX_DYN[k['dyn']]
    f.append('acompressor=threshold=%s:ratio=%s:attack=10:release=150:knee=4:makeup=%s' % (th, ra, mk))
    if FX_LOWSH[k['low']]: f.append('lowshelf=f=200:g=%s' % FX_LOWSH[k['low']])
    if cl: f.append('equalizer=f=250:t=q:w=0.8:g=%s' % _g(cl))
    hb = FX_BRIGHT[k['bright']] + ch
    if hb: f.append('highshelf=f=4000:g=%s' % _g(hb))
    if FX_NR_HF[k['nr']]: f.append('highshelf=f=12000:g=%s' % _g(FX_NR_HF[k['nr']]))
    if E: f.append(E)                                  # aud2：使用者 EQ 在壓縮與人聲優化的固定補償之後、限幅之前
    if de: f.append(de)                                # S1：去齒音在亮度與 EQ 之後（齒音是被它們加大的）
    f.append('alimiter=limit=%s:level=false:latency=1' % FX_LIMIT)
    return ','.join(f)


# ---------- W1 新處理鏈（model 2：明確數值；設計_通用聲音面板_2026-12-07 §1.2、§3.1）----------
# audio_fx＝{v:2, chain:{…}, hum}（hum 是校正欄位，不進組合）。順序固定：工作音量 → 低切 → 嗡聲凹口 → 降噪 → 修正 EQ → 壓縮
# → 音色（低／中／高，＋去噪高頻補償）→ 匹配 → 音色加段 → 去齒音 → 上限。加段排在匹配之後：都是線性濾波、聲音等效，
# 而且讓舊格式換算後的濾鏡字串跟舊鏈一字不差（舊鏈的使用者 EQ 就在匹配之後）。
# 舊格式（沒有 v:2）一律走 fx_v1_to_v2 換算後的這條鏈；fx_chain_v1 只當閘門的參考（tests/test_audio_fx.py w1 段）。
# desktop/tlshared.js AUDFX.fx2Chain 同一條鏈（W2；tests/test_audio_fx.py W2 段逐字對拍，改一邊兩邊一起改）。
C2_PRE_LUFS = (-30.0, -10.0)
C2_HP_F = (20, 400)
C2_HP_SLOPE = (6, 12, 18, 24)                         # 低切斜率 dB/oct（W3）；預設與舊格式換算＝12（poles=2，字串同舊鏈）
C2_HP = {6: ('highpass=f=%d:poles=1',), 12: ('highpass=f=%d:poles=2',),     # 18／24＝巴特沃斯串接（一階＋Q 1；Q 0.54＋Q 1.31），f＝−3 dB 點
         18: ('highpass=f=%d:poles=1', 'highpass=f=%d:poles=2:t=q:w=1'), 24: ('highpass=f=%d:poles=2:t=q:w=0.54', 'highpass=f=%d:poles=2:t=q:w=1.31')}
C2_EQ_N = 8
C2_MORE_N = 6
C2_TH = (-60.0, 0.0)                                  # acompressor threshold 線性 0.000977～1
C2_RATIO = (1.0, 20.0)
C2_KNEE = (1.0, 8.0)                                  # acompressor knee 範圍 1～8（規格範例的 12 會被夾成 8）
C2_ATT = (0.01, 2000.0)
C2_REL = (0.01, 9000.0)
C2_MAKEUP = (0.0, 36.0)                               # 線性 1～64
C2_TONE_G = (-18.0, 18.0)
C2_CEIL = (-6.0, 0.0)
C2_OUT_LUFS = (-30.0, -5.0)
C2_NR_HF = (0.0, 6.0)                                 # 去噪高頻補償（12 kHz 高擱架）dB；沒給＝照降噪檔位 FX_NR_HF（舊格式換算＝原值）
C2_SHELF_Q = 0.5                                      # ffmpeg lowshelf／highshelf 的預設寬度（q 0.5）：等於它就不寫 t／w，字串同舊鏈
C2_DEF = {'pre': {'on': False, 'lufs': -20.0}, 'hp': {'on': True, 'f': 90, 'slope': 12}, 'nr': {'fft': 1, 'dn': 0}, 'eq': [],
          'comp': {'on': True, 'th': -28.0, 'ratio': 2.8, 'knee': 4.0, 'att': 10.0, 'rel': 150.0, 'makeup': 9.54},
          'tone': {'low': {'f': 200, 'g': -8.0, 'q': 0.5}, 'mid': {'f': 600, 'g': 0.0, 'q': 1.0}, 'high': {'f': 4000, 'g': 11.5, 'q': 0.5}, 'more': []},
          'match': None, 'deess': 0, 'out': {'on': True, 'lufs': -14.0, 'ceil': -1.0}}


def _clip(v, r, d, k=None):
    try: v = float(v)
    except Exception: return d
    if v != v or v in (float('inf'), float('-inf')): return d
    v = min(r[1], max(r[0], v))
    return _q(v, k) if k else v


def _sub(x, k):
    v = x.get(k) if isinstance(x, dict) else None
    return v if isinstance(v, dict) else {}


def fx2_tone(b, d):
    """音色的一段 {f, g, q} → 正規化。"""
    b = b if isinstance(b, dict) else {}
    return {'f': int(_clip(b.get('f', d['f']), EQ_F, d['f'], 1)), 'g': _clip(b.get('g', d['g']), C2_TONE_G, d['g'], 10), 'q': _clip(b.get('q', d['q']), EQ_Q, d['q'], 100)}


def fx2_clean(x):
    """v:2 的 audio_fx → 正規化（每一步都補齊、超範圍夾住、不認得的丟掉）；不是 v:2＝None。"""
    if not isinstance(x, dict) or x.get('v') != 2: return None
    c, D = _sub(x, 'chain'), C2_DEF
    pre, hp, nr, cp, tn, out = (_sub(c, k) for k in ('pre', 'hp', 'nr', 'comp', 'tone', 'out'))
    mk = cp.get('makeup', D['comp']['makeup'])
    o = {'pre': {'on': pre.get('on') is True, 'lufs': _clip(pre.get('lufs', -20), C2_PRE_LUFS, -20.0, 10)},
         'hp': {'on': hp.get('on', True) is not False, 'f': int(_clip(hp.get('f', 90), C2_HP_F, 90, 1)),
                'slope': int(hp['slope']) if not isinstance(hp.get('slope'), bool) and hp.get('slope') in C2_HP_SLOPE else 12},
         'nr': {k: (int(nr[k]) if not isinstance(nr.get(k), bool) and nr.get(k) in (0, 1, 2) else D['nr'][k]) for k in ('fft', 'dn')},
         'eq': [o_ for o_ in (eq_band(b, True) for b in (c.get('eq') or [])[:C2_EQ_N]) if o_] if isinstance(c.get('eq'), list) else [],
         'comp': {'on': cp.get('on', True) is not False, 'th': _clip(cp.get('th'), C2_TH, D['comp']['th'], 10), 'ratio': _clip(cp.get('ratio'), C2_RATIO, D['comp']['ratio'], 100),
                  'knee': _clip(cp.get('knee'), C2_KNEE, D['comp']['knee'], 10), 'att': _clip(cp.get('att'), C2_ATT, D['comp']['att'], 100), 'rel': _clip(cp.get('rel'), C2_REL, D['comp']['rel'], 100),
                  'makeup': 'auto' if mk == 'auto' else _clip(mk, C2_MAKEUP, D['comp']['makeup'], 100)},
         'tone': {k: fx2_tone(tn.get(k), D['tone'][k]) for k in ('low', 'mid', 'high')},
         'match': mt_clean(c.get('match')),
         'deess': int(c['deess']) if not isinstance(c.get('deess'), bool) and c.get('deess') in DEESS_LV else 0,
         'out': {'on': out.get('on', True) is not False, 'lufs': _clip(out.get('lufs', -14), C2_OUT_LUFS, -14.0, 10), 'ceil': _clip(out.get('ceil', -1), C2_CEIL, -1.0, 10)}}
    o['nr']['hf'] = _clip(nr.get('hf'), C2_NR_HF, FX_NR_HF[o['nr']['fft']], 10) if 'hf' in nr and not isinstance(nr.get('hf'), bool) else FX_NR_HF[o['nr']['fft']]
    o['tone']['more'] = [b for b in (eq_band(b, True) for b in (tn.get('more') or [])[:C2_MORE_N]) if b] if isinstance(tn.get('more'), list) else []
    r = {'v': 2, 'chain': o}
    if not isinstance(x.get('hum'), bool) and x.get('hum') in HUM_HZ: r['hum'] = int(x['hum'])
    return r


def fx_v1_to_v2(x):
    """舊旋鈕格（audio_fx 的 on／low／bright／dyn／nr＋eq／match／deess／hum／dn）→ 等效的 v:2（純函式，不寫檔）。
    低頻格＝低切頻率＋200 Hz 低擱架；亮度格＋動態格的補償＝4 kHz 高擱架；動態格＝壓縮那一列＋250 Hz 補償（音色中段）；舊 EQ＝音色加段。
    人聲優化關著＝低切、降噪、壓縮、音色、上限都關，只留 EQ／匹配／去齒音／嗡聲（同舊鏈）。"""
    x = x if isinstance(x, dict) else {}
    c = fx_clean(x)
    k = dict(FX_DEF, **{a: b for a, b in (c or {}).items() if a in FX_DEF})
    th, ra, mk, cl, ch = FX_DYN[k['dyn']]
    on = c is not None
    b6 = on and c.get('base') == 6                    # 新每軌預設 ⑥：低／高擱架、去噪補償改以 ⑥ 為基準（旋鈕格差照原表）
    lo = float(FX_LOWSH[k['low']]) - float(FX_LOWSH[FX_DEF['low']]) + FX_BASE6['low'] if b6 else float(FX_LOWSH[k['low']])
    hi = FX_BRIGHT[k['bright']] + ch - (FX_BRIGHT[FX_DEF['bright']] + FX_DYN[FX_DEF['dyn']][4]) + FX_BASE6['high'] if b6 else FX_BRIGHT[k['bright']] + ch
    ch_ = {'pre': {'on': False, 'lufs': -20.0},
           'hp': {'on': on, 'f': FX_HP[k['low']], 'slope': 12},
           'nr': {'fft': k['nr'] if on else 0, 'hf': (FX_BASE6['hf'] if b6 else FX_NR_HF[k['nr']]) if on else 0.0, 'dn': x.get('dn') if x.get('dn') in DN_LV and not isinstance(x.get('dn'), bool) else 0},
           'eq': [],
           'comp': {'on': on, 'th': round(20 * math.log10(float(th)), 1), 'ratio': float(ra), 'knee': 4.0, 'att': 10.0, 'rel': 150.0, 'makeup': round(20 * math.log10(float(mk)), 2)},
           'tone': {'low': {'f': 200, 'g': lo if on else 0.0, 'q': C2_SHELF_Q},
                    'mid': {'f': 250, 'g': cl if on else 0.0, 'q': 0.8},
                    'high': {'f': 4000, 'g': hi if on else 0.0, 'q': C2_SHELF_Q},
                    'more': eq_clean(x.get('eq')) or []},
           'match': mt_clean(x.get('match')),
           'deess': x.get('deess') if x.get('deess') in DEESS_LV and not isinstance(x.get('deess'), bool) else 0,
           'out': {'on': on, 'lufs': TALK_TRACK_LUFS, 'ceil': -1.0}}
    r = {'v': 2, 'chain': ch_}
    if x.get('hum') in HUM_HZ and not isinstance(x.get('hum'), bool): r['hum'] = int(x['hum'])
    return fx2_clean(r)


def fx2_of(x):
    """任意 audio_fx → 正規化的 v:2（舊格式先換算）。"""
    return fx2_clean(x) if isinstance(x, dict) and x.get('v') == 2 else fx_v1_to_v2(x)


def fx2_makeup(cp):
    """補償增益 dB；'auto'＝照舊鏈校過的五列（門檻 −24～−32、比例 1.6～4.5）擬合的近似：0.9 ×（−12 − 門檻）×（1 − 1/比例）。沒有用真人聲驗過。"""
    if cp['makeup'] != 'auto': return cp['makeup']
    return _q(min(C2_MAKEUP[1], max(0.0, 0.9 * (-12.0 - cp['th']) * (1 - 1 / cp['ratio']))), 100)


def _lin6(db):
    return '%.6f' % (10 ** (db / 20.0))


def _shelf(t, b):
    return '%s=f=%d:%sg=%s' % (t, b['f'], '' if abs(b['q'] - C2_SHELF_Q) < 1e-9 else 't=q:w=%s:' % _num(b['q'], 2), _num(b['g'], 1))


def fx2_chain(x, pre_g=None):
    """v:2（或舊格式）→ ffmpeg 濾鏡鏈字串。pre_g＝工作音量要補的 dB（fx2_pre_gain 量出來的；工作音量開著但沒給＝不加）。"""
    v = fx2_of(x); c = v['chain']; f = []
    if c['pre']['on'] and pre_g is not None: f.append('volume=%.3fdB' % min(GAIN_RANGE[1], max(GAIN_RANGE[0], float(pre_g))))
    if c['hp']['on']: f.append(','.join(h % c['hp']['f'] for h in C2_HP[c['hp']['slope']]))
    hm = hum_chain(v)
    if hm: f.append(hm)
    nr = c['nr']['fft']
    if FX_NR[nr]: f.append('afftdn=nr=%s:nf=%s:tn=1' % FX_NR[nr] + FX_LAG_CUT)
    e = eq_chain(c['eq'])
    if e: f.append(e)
    cp = c['comp']
    if cp['on']: f.append(comp_s(cp))
    t = c['tone']
    if abs(t['low']['g']) > 1e-9: f.append(_shelf('lowshelf', t['low']))
    if abs(t['mid']['g']) > 1e-9: f.append('equalizer=f=%d:t=q:w=%s:g=%s' % (t['mid']['f'], _num(t['mid']['q'], 2), _num(t['mid']['g'], 1)))
    if abs(t['high']['g']) > 1e-9: f.append(_shelf('highshelf', t['high']))
    hf = c['nr']['hf']
    if abs(hf) > 1e-9: f.append('highshelf=f=12000:g=%s' % _num(hf, 1))   # 去噪吃掉的 12 kHz 以上（nr.hf；沒給＝跟著降噪檔位 FX_NR_HF）
    m = mt_chain(c['match'])
    if m: f.append(m)
    e = eq_chain(t['more'])
    if e: f.append(e)
    if c['deess']: f.append(DEESS[c['deess']])
    if c['out']['on']: f.append('alimiter=limit=%s:level=false:latency=1' % _lin6(c['out']['ceil']))
    return ','.join(f)


def fx2_out(x):
    """每軌響度目標（LUFS）與上限的 alimiter limit 字串；舊格式＝(-14, FX_LIMIT)。"""
    o = fx2_of(x)['chain']['out']
    return o['lufs'], _lin6(o['ceil'])


def fx2_pre_gain(ff, in_args, lufs=-20.0):
    """工作音量：量 in_args（如 ['-i', 檔]）的整合響度 → 要補幾 dB 才到 lufs；量不到＝None。"""
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-nostdin'] + in_args + ['-af', 'ebur128', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    mi = re.search(r'I:\s+(-?[\d.]+) LUFS', (r.stderr or '').split('Summary:')[-1])
    if not mi or float(mi.group(1)) < -69: return None
    return round(min(GAIN_RANGE[1], max(GAIN_RANGE[0], lufs - float(mi.group(1)))), 2)


def fx_chain(x, pre_g=None):
    """audio_fx → ffmpeg 濾鏡鏈字串（逗號相接、不含頭尾逗號）；沒有作用＝''。輸出（_voice_chain／旁白）與監視器共用這一串。
    W1：一律走新處理鏈（舊格式先換算；換算後字串跟 fx_chain_v1 一字不差，閘門測試擋）。"""
    if not isinstance(x, dict): return ''
    return fx2_chain(x, pre_g)


# ---------- aud3 參考匹配／麥克風修正（audio_fx.match；計畫_聲音調整_2026-11-29 §2.1 R3／R5／R6／R7／R10／R14）----------
# match＝{k:'ref', curve:[[Hz, dB], …], amt, same, ref} 或 {k:'mic', mic:'sm58_sm7b', amt}。amt＝強度 %（預設 100 不存）。
# 鏈上的位置：壓縮與人聲優化固定補償之後、使用者 EQ 之前（R3：壓縮會把低頻／高頻拉高，所以「壓縮後才比」）。人聲優化關著＝匹配單獨作用（同 eq）。
# ref 曲線＝firequalizer（線性相位 FIR，固定晚 MT_LAG 秒 → 鏈裡緊接著切掉，同 afftdn 的做法）；mic＝RBJ 鐘形（ffmpeg equalizer，跟 mic-eq-match 學到的 PEQ 同一型）。
# 沒有 match＝濾鏡字串一字不差（舊專案）。desktop/tlshared.js AUDFX 同一張表（tests/test_audio_fx.py 對拍）。
MT_F = (50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000)   # 1/3 八度中心
MT_G = (-12.0, 12.0)
MT_AMT = (0, 150)
MT_LAG = 0.05                                          # firequalizer delay（秒）：FIR 長度＝頻率解析度約 20 Hz，50 Hz 那格才準
MT_LAG_CUT = ',atrim=start=%s,asetpts=PTS-STARTPTS' % MT_LAG
MT_BRIGHT = (8000, 2.5)                                # R7：8 kHz 以上比參考亮 2.5 dB（作者 2026-11-29 §7-5）
MT_LOW = (60, 400, 0.3)                                # R5：60～400 Hz 不得高於參考 0.3 dB
MT_HIGH = (12000, -2.0)                                # R6：12 kHz 以上不得低於參考 2 dB
MT_NORM = (200, 4000)                                  # 只學音色不學音量：200 Hz～4 kHz 平均歸零（mic-eq-match 同一做法）
# R14：SM58 → SM7B（~/.claude/skills/mic-eq-match/profiles/sm58_to_sm7b.json，2 位講者學得，2026-10-16）：(Hz, dB, Q)
MIC_PROFILES = {'sm58_sm7b': ((922, -0.6, 1.42), (1263, 2.2, 2.47), (7981, 0.9, 3.0), (10787, -2.4, 3.0))}


def mt_clean(x):
    """audio_fx.match → 正規化 dict；不合法＝None。ref：曲線點 f 取整數（20～20000、遞增、不重複，最多 32 點）、g 夾 ±12 取 0.1；mic：型號要在 MIC_PROFILES。"""
    if not isinstance(x, dict) or x.get('k') not in ('ref', 'mic'): return None
    o = {'k': x['k']}
    if x['k'] == 'mic':
        if x.get('mic') not in MIC_PROFILES: return None
        o['mic'] = x['mic']
    else:
        pts = []
        for p in (x.get('curve') or [])[:32] if isinstance(x.get('curve'), list) else []:
            try: f, g = float(p[0]), float(p[1])
            except Exception: continue
            if f != f or g != g or f in (float('inf'), float('-inf')) or g in (float('inf'), float('-inf')): continue
            f = int(min(EQ_F[1], max(EQ_F[0], round(f))))
            if pts and f <= pts[-1][0]: continue
            pts.append([f, min(MT_G[1], max(MT_G[0], _q(g, 10)))])
        if not pts: return None
        o['curve'] = pts
        if x.get('same') in (True, False): o['same'] = x['same']
        if isinstance(x.get('ref'), str) and x['ref']: o['ref'] = x['ref'][:1000]
    try: a = float(x.get('amt', 100))
    except Exception: a = 100.0
    a = int(min(MT_AMT[1], max(MT_AMT[0], round(a if a == a else 100))))
    if a != 100: o['amt'] = a
    return o


def _mt_gain(m, g):
    return _q(g * m.get('amt', 100) / 100.0, 10)


def mt_lagged(m):
    """這組匹配有沒有用到 firequalizer（＝鏈裡有 MT_LAG 的延遲）。"""
    return bool(m) and m['k'] == 'ref' and m.get('amt', 100) > 0 and any(abs(_mt_gain(m, g)) > 1e-9 for _, g in m['curve'])


def mt_chain(m):
    """正規化後的 match → 濾鏡串；沒有作用＝''。"""
    if not m or m.get('amt', 100) <= 0: return ''
    if m['k'] == 'mic':
        f = ['equalizer=f=%d:t=q:w=%s:g=%s' % (hz, _num(q, 2), _num(_mt_gain(m, g), 1)) for hz, g, q in MIC_PROFILES[m['mic']] if abs(_mt_gain(m, g)) > 1e-9]
        return ','.join(f)
    if not mt_lagged(m): return ''
    ent = ';'.join('entry(%d,%s)' % (f, _num(_mt_gain(m, g), 1)) for f, g in m['curve'])
    return "firequalizer=gain_entry='%s':delay=%s" % (ent, MT_LAG) + MT_LAG_CUT


# ---- 分析：長期頻譜（1/3 八度）----
MT_NFFT = 8192


def _mt_edges(sr=48000):
    import numpy as np
    fr = np.fft.rfftfreq(MT_NFFT, 1.0 / sr); k = 2 ** (1 / 6.0)
    return [(fr >= f / k) & (fr < f * k) for f in MT_F]


def mt_frames(ff, in_args, af, sr=48000):
    """讀一條聲音（ffmpeg 輸入參數＋濾鏡，轉單聲道 sr）→ 每 MT_NFFT 樣本一格（約 171 ms，不重疊）：(格中心秒 (N,), 各 1/3 八度功率 (N, 26), 總功率 (N,))。串流處理，不整檔讀進記憶體。"""
    import numpy as np
    cmd = [ff, '-nostdin', '-v', 'error'] + in_args + ['-vn', '-af', ','.join([v for v in (af, 'aresample=%d' % sr) if v]), '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    E = _mt_edges(sr); w = np.hanning(MT_NFFT).astype(np.float32); B, P, rest, n = [], [], np.zeros(0, np.float32), 0
    while True:
        b = p.stdout.read(MT_NFFT * 4 * 256)
        if not b: break
        x = np.concatenate([rest, np.frombuffer(b, np.float32)]); m = len(x) // MT_NFFT
        if m:
            X = np.abs(np.fft.rfft(x[:m * MT_NFFT].reshape(m, MT_NFFT) * w, axis=1)) ** 2
            B.append(np.stack([X[:, e].sum(1) for e in E], 1)); P.append(X.sum(1)); n += m
        rest = x[m * MT_NFFT:]
    p.wait()
    if not n: return np.zeros(0), np.zeros((0, len(MT_F))), np.zeros(0)
    t = (np.arange(n) + 0.5) * MT_NFFT / float(sr)
    return t, np.concatenate(B), np.concatenate(P)


def mt_active(pw, db=8.0):
    """有聲格：總功率高過底噪（第 10 百分位）db 以上。"""
    import numpy as np
    if not len(pw): return np.zeros(0, bool)
    nf = np.percentile(pw[pw > 0], 10) if (pw > 0).any() else 1e-12
    return pw > nf * 10 ** (db / 10.0)


def mt_db(bp, sel):
    """選到的格 → 各頻段平均功率 dB（200 Hz～4 kHz 平均歸零）。"""
    import numpy as np
    v = 10 * np.log10(bp[sel].mean(0) + 1e-20)
    nb = [i for i, f in enumerate(MT_F) if MT_NORM[0] <= f <= MT_NORM[1]]
    return v - v[nb].mean()


def mt_cells(mask, t, cell_s=0.02, frac=0.8):
    """20 ms 格的遮罩（am_analyze 的 own／act）→ 頻譜格（MT_NFFT）的遮罩：這一格涵蓋的 20 ms 格有 frac 以上是 True。"""
    import numpy as np
    if mask is None: return None
    m = np.asarray(mask, bool); half = MT_NFFT / 48000.0 / 2; out = np.zeros(len(t), bool)
    for i, c in enumerate(t):
        a, b = int((c - half) / cell_s), int((c + half) / cell_s)
        if b <= len(m) and a >= 0 and b > a: out[i] = m[a:b].mean() >= frac
    return out


def mt_same(env_t, env_r, frame_s=0.02):
    """R10：參考是不是同一集（同一場錄音、別人混過的成品）。20 ms 音量包絡去慢變化（am_hp）後做互相關，對照組＝參考時間反轉的同一運算。
    回 {same, lag_s（參考時間＝目標時間＋lag_s）, corr, ctrl}。同集＝相關 ≥ 0.3 且 ≥ 對照 2.5 倍。"""
    import numpy as np, math, common
    a, b = common.am_hp(env_t, frame_s), common.am_hp(env_r, frame_s)
    a = (a - a.mean()) / (a.std() + 1e-9); b = (b - b.mean()) / (b.std() + 1e-9)
    m = 1 << int(math.ceil(math.log2(len(a) + len(b) + 1)))
    def peak(bb):
        cc = np.fft.irfft(np.conj(np.fft.rfft(a, m)) * np.fft.rfft(bb, m), m)
        L = int(np.argmax(cc)); lag = L if L < m // 2 else L - m
        ov = min(len(a), len(bb) - lag) - max(0, -lag)
        return float(cc[L]) / max(1, ov), lag
    c, lag = peak(b); c0, _ = peak(b[::-1].copy())
    return {'same': bool(c >= 0.3 and c >= 2.5 * max(c0, 1e-3)), 'lag_s': round(lag * frame_s, 3), 'corr': round(c, 3), 'ctrl': round(c0, 3)}


def mt_curve(tgt_db, ref_db):
    """目標（壓縮後、不含匹配）與參考的頻段差 → 匹配曲線：輕度平滑、8 kHz↑ +2.5（R7）、60 Hz 以下不補低、夾 ±12。"""
    import numpy as np
    d = np.asarray(ref_db, float) - np.asarray(tgt_db, float)
    s = d.copy(); s[1:-1] = 0.25 * d[:-2] + 0.5 * d[1:-1] + 0.25 * d[2:]
    out = []
    for f, g in zip(MT_F, s):
        if f >= MT_BRIGHT[0]: g += MT_BRIGHT[1]
        if f < MT_LOW[0]: g = min(g, 0.0)
        out.append([f, float(min(MT_G[1], max(MT_G[0], round(g, 1))))])
    return out


def mt_guard(curve, res_db):
    """套上曲線後再量一次的殘差（處理後 − 參考，已歸零；8 kHz↑ 的目標本來就是 +2.5）→ 修曲線：
    R5 60～400 Hz 殘差 > +0.3 就扣回；R6 12 kHz↑ 殘差 < −2 就補。回 (新曲線, 動到的頻段清單)。"""
    out, hit = [], []
    for (f, g), r in zip(curve, res_db):
        d = 0.0
        if MT_LOW[0] <= f <= MT_LOW[1] and r > MT_LOW[2]: d = MT_LOW[2] - r
        elif f >= MT_HIGH[0] and r < MT_HIGH[1]: d = MT_HIGH[1] - r
        if d: hit.append(f)
        out.append([f, float(min(MT_G[1], max(MT_G[0], round(g + d, 1))))])
    return out, hit


def mt_report(tgt_db, ref_db):
    """各頻段（處理後 − 參考）dB，8 kHz↑ 扣掉 R7 的 +2.5 後才算偏差；回 {bands:[[Hz,dB]…], max_abs, low_over, high_under}。"""
    rows = []
    for f, a, b in zip(MT_F, tgt_db, ref_db):
        rows.append([f, round(float(a - b - (MT_BRIGHT[1] if f >= MT_BRIGHT[0] else 0.0)), 2)])
    core = [r for f, r in rows if 80 <= f <= 12500]
    return {'bands': rows, 'max_abs': round(max(abs(r) for r in core), 2) if core else None,
            'low_over': round(max([r for f, r in rows if MT_LOW[0] <= f <= MT_LOW[1]] or [0.0]), 2),
            'high_under': round(min([r + (MT_BRIGHT[1] if f >= MT_BRIGHT[0] else 0) for f, r in rows if f >= MT_HIGH[0]] or [0.0]), 2)}


def music_fades(m, a=None):
    """W10：一條音樂的 (淡入, 淡出) 秒。音樂自己有 fade_in／fade_out（時間軸上拖的）就用；沒有＝舊做法：淡入 settings.audio.music_fade_in、淡出 0.5 秒。"""
    a = a or AUDIO_DEFAULTS
    fi = m.get('fade_in'); fo = m.get('fade_out')
    fi = _f(a.get('music_fade_in', AUDIO_DEFAULTS['music_fade_in'])) if fi is None else _f(fi)
    fo = MUSIC_FADE_OUT if fo is None else _f(fo)
    return max(0.0, fi), max(0.0, fo)


def track_on(tracks, k):
    """這軌在成片裡聽不聽得到：有任何 solo＝只聽 solo 的；否則看 mute。"""
    t = clean_tracks(tracks)
    if k not in t: return False                       # 沒設定過的分軌＝靜音
    if any(v['solo'] for v in t.values()): return t[k]['solo']
    return not t[k]['mute']


def main_mix(spec, proj=None):
    """多機訪談的主混音：project.json podcast.main_audio.file 存在才回 {'file', 'offsets':{攝影機完整路徑（_pkey）: offset 秒}}，否則 None。
    鍵用完整路徑不用檔名：兩台都有 C0001.MP4 時偏移不互蓋（稽核 #10）。
    錄音機時間 t 對應攝影機檔時間 t＋offset → 片段素材秒 a 的主混音位置＝a − offset。"""
    pc = (spec or {}).get('podcast') if isinstance(spec, dict) else None
    if not isinstance(pc, dict): return None
    ma = pc.get('main_audio'); f = ma.get('file') if isinstance(ma, dict) else ma if isinstance(ma, str) else None
    import common
    auto = False
    if not f and isinstance(ma, dict) and common.automix_on(spec):                 # mix90：自動混音＝talk/main_aligned.wav（已在錄音機時間上，偏移不再扣；影音對齊跑過才有）
        pj_ = proj or os.environ.get('EDITDESK_PROJ') or ''
        cand = common.am_file(pj_)                                                    # 子專案：母專案的 talk/；被佔用時是備用檔名
        if cand: f, auto = cand, True
    if not f or not os.path.isfile(f): return None
    if not auto and common.main_channels(spec):                                    # ivp0：指定了主混音聲道（多聲道檔的某一軌或兩軌）→ 用取好聲道、對齊過的那支（原檔整支降混內容不對）
        pj_ = proj or os.environ.get('EDITDESK_PROJ') or ''
        if pj_:
            try:
                g = common.main_audio(spec, pj_)
                if g and g != f and os.path.isfile(g): f, auto = g, True
            except Exception: pass
    if not auto:                                                                   # 77-g2：總混音缺段用分軌補過（訪談流程做好的那支）→ 短片也聽它，那一段才有聲音；只看現成的，不在這裡重做
        pj_ = proj or os.environ.get('EDITDESK_PROJ') or ''
        try:
            if pj_ and common.main_fills(spec, pj_, compute=False): f, auto = common.main_audio(spec, pj_), True
        except Exception: pass
    try: md = common.media_dir(spec)
    except Exception: md = ''
    offs, drs = {}, {}
    for sp in pc.get('speakers') or []:
        if isinstance(sp, dict) and sp.get('camera'):
            offs[_pkey(os.path.join(md, str(sp['camera'])))] = _f(sp.get('camera_offset_s'), 0.0)
            if _f(sp.get('camera_drift_ppm'), 0.0): drs[_pkey(os.path.join(md, str(sp['camera'])))] = _f(sp.get('camera_drift_ppm'), 0.0)
    w = pc.get('wide')
    if isinstance(w, dict) and w.get('camera'):
        offs[_pkey(os.path.join(md, str(w['camera'])))] = _f(w.get('offset_s'), 0.0)
        if _f(w.get('drift_ppm'), 0.0): drs[_pkey(os.path.join(md, str(w['camera'])))] = _f(w.get('drift_ppm'), 0.0)
    for c in pc.get('cameras') or []:                                              # H2：續錄段（podcast.cameras[] role more，影音對齊量過偏移）也對得上主混音（以前退回機身收音）
        if isinstance(c, dict) and c.get('file') and c.get('offset_s') is not None:
            k = _pkey(os.path.join(md, str(c['file'])))
            if k in offs: continue
            offs[k] = _f(c.get('offset_s'), 0.0)
            if _f(c.get('drift_ppm'), 0.0): drs[k] = _f(c.get('drift_ppm'), 0.0)
    if not offs: return None
    mo = _f(ma.get('offset_s'), 0.0) if isinstance(ma, dict) and not auto else 0.0   # 主混音時間＝錄音機時間＋main_audio.offset_s（同步步驟量的）→ 主混音位置＝a − (camera_offset − main_offset)（2026-11-07：漏了這項，短片主混音差 4.16 秒）
    if mo: offs = {k: round(v - mo, 4) for k, v in offs.items()}
    return dict({'file': f, 'offsets': offs, 'main_offset_s': mo, 'mdir': md}, **({'drifts': drs} if drs else {}))     # drifts：攝影機時鐘漂移率 ppm（2026-11-11，沒有＝0）


def _pkey(p):
    return os.path.normcase(os.path.abspath(str(p))).replace('\\', '/')


def main_offset(mm, path, a=None):
    """這個素材檔是不是主混音對得上的攝影機：是＝offset 秒，不是＝None。path 可以是絕對路徑或相對 media.dir 的路徑。
    a＝素材秒（給了且這台有時鐘漂移，2026-11-11）：回傳在 a 這一刻的 offset（主混音位置＝a − offset；攝影機＝錄音機·(1+r)＋偏移）。"""
    if not mm or not path: return None
    k = _pkey(os.path.join(mm.get('mdir') or '', str(path))); off = mm['offsets'].get(k); r = (mm.get('drifts') or {}).get(k)
    if off is None or not r or a is None: return off
    mo = mm.get('main_offset_s') or 0.0; co = off + mo
    return round(float(a) - ((float(a) - co) / (1 + r * 1e-6) + mo), 6)


def main_pos(mm, path, a):
    """素材秒 a 在主混音上的秒數（主混音對不上這支素材＝None）。"""
    off = main_offset(mm, path, a)
    return None if off is None else float(a) - off


AUD_JOIN_S = 0.001   # H2：相鄰兩段主混音的接點差在這以內＝聲音連續（交棒過來的機位切換）：接成一段，不加微淡化、不重新定位


def aud_join(p, pp, s, sp_, mm, kp='video', ks='video'):
    """H2：前一段 p（素材 pp）接這一段 s（素材 sp_）的聲音是不是「同一段主混音接著放」：兩段都用主混音、等速、沒靜音、
    沒有溶接／轉場、接點兩邊沒有淡入淡出、音量與人聲優化一樣，且 p 的出點與 s 的入點在主混音上是同一刻（差 ≤ AUD_JOIN_S）。
    是＝輸出把兩段的主混音當一整段讀（reel_render rec／_voice_chain joins）、交棒檔併成一個片段（reel_xml）、監視器不加微淡化（monitor.js audJoin 同規則）。"""
    if not (isinstance(p, dict) and isinstance(s, dict)) or clip_src(p, pp, mm, kp) != 'main' or clip_src(s, sp_, mm, ks) != 'main': return False
    if p.get('mute') or s.get('mute') or p.get('curve') or s.get('curve'): return False
    if abs(_f(p.get('speed'), 1.0) - 1) > 1e-9 or abs(_f(s.get('speed'), 1.0) - 1) > 1e-9: return False
    ti = s.get('trans_in') if isinstance(s.get('trans_in'), dict) else {}
    if ti.get('type') not in (None, '', 'cut'): return False
    if _f(p.get('fade_out')) > 0 or _f(s.get('fade_in')) > 0: return False
    if abs(_f(p.get('gain_db')) - _f(s.get('gain_db'))) > 1e-6 or fx_chain(p.get('audio_fx')) != fx_chain(s.get('audio_fx')): return False
    e, b = main_pos(mm, pp, _f(p.get('out_s'))), main_pos(mm, sp_, _f(s.get('in_s')))
    return e is not None and b is not None and abs(e - b) <= AUD_JOIN_S


def clip_src(it, path, mm, kind='video'):
    """片段的聲音來源：'main'（對齊過的主混音）／'clip'（片段自己的原音）。預設：對得上主混音就用主混音；片段 audio_src＝'clip' 強制原音。"""
    if kind == 'image' or main_offset(mm, path) is None: return 'clip'
    return 'clip' if (it or {}).get('audio_src') == 'clip' else 'main'


def clean_audio(a, warns=None):
    """任意 dict → 合法的 audio 設定（缺的補預設、超範圍夾住並記 warns）。"""
    a = a if isinstance(a, dict) else {}
    out = dict(AUDIO_DEFAULTS)
    for k in ('duck', 'loudnorm'):
        if k in a: out[k] = bool(a[k])
    for k, (lo, hi) in RANGES.items():
        if k not in a: continue
        try: v = float(a[k])
        except Exception:
            if warns is not None: warns.append('audio.%s 不是數字，用預設 %s' % (k, AUDIO_DEFAULTS[k]))
            continue
        if v != v: continue
        c = min(hi, max(lo, v))
        if c != v and warns is not None: warns.append('audio.%s=%g 超出範圍 %g～%g，改成 %g' % (k, v, lo, hi, c))
        out[k] = round(c, 3)
    return out


def _f(x, d=0.0):
    try:
        v = float(x); return v if v == v else d
    except Exception: return d


def expand_gaps(story):
    """reelgap：片段的 gap_s → 在它前面插一個無聲的假片段（_gap），後面那段的溶接拿掉（當硬切）。沒有間隙＝原樣。"""
    import reel_text
    if not any(reel_text.gap_of(s) for s in story): return story
    out = []
    for i, s in enumerate(story):
        g = reel_text.gap_of(s)
        if g:
            out.append({'id': 'gap%d' % i, '_gap': True, 'mute': True, 'in_s': 0.0, 'out_s': g, 'speed': 1})
            s = {k: v for k, v in s.items() if k != 'gap_s' and not (k == 'trans_in' and isinstance(v, dict) and v.get('type') == 'dissolve')}
        out.append(s)
    return out


def seg_bounds(story, fps):
    """每段在成片時間軸的 (t0,t1)；dissolve 的 trans_in.dur 往前重疊（第一段忽略）；gap_s＝這段前面留空（那段的溶接不重疊）。幀對齊。"""
    import reel_text
    out, t = [], 0.0
    for i, s in enumerate(story):
        n = max(1, int(round((_f(s.get('out_s')) - _f(s.get('in_s'))) / (_f(s.get('speed'), 1.0) or 1.0) * fps)))
        d = n / fps
        ti = s.get('trans_in') if isinstance(s.get('trans_in'), dict) else {}
        g = reel_text.gap_of(s)
        if g: t += round(g * fps) / fps
        elif i > 0 and ti.get('type') == 'dissolve':
            t = max(0.0, t - round(_f(ti.get('dur'), 0.3) * fps) / fps)
        out.append((t, t + d)); t += d
    return out


def _dur(path, probe=None):
    if probe:
        try: return float(probe(path) or 0)
        except Exception: return 0.0
    try:
        import common
        fp = common.load_tools().get('ffprobe', 'ffprobe')
        r = subprocess.run([fp, '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
        return float((r.stdout or '0').strip() or 0)
    except Exception: return 0.0


MICRO_S = 0.008   # audcut1：片段原音每個硬接接點兩邊各 8 ms 等功率（qsin）微淡化，消喀聲；溶接（trans_in dissolve）已有 acrossfade 不重複。監視器 audGraph 同公式（MICRO）


def is_dissolve(s):
    ti = s.get('trans_in') if isinstance(s, dict) else None
    return isinstance(ti, dict) and ti.get('type') == 'dissolve'


def _voice_parts(story, bounds, ns, sr, joins=None):
    """原音那道要切成哪幾段（樣本）：[{i0, i1（含）, a, b, fi, fo, ci, co, g, fx, lag}]；不用切＝[]。
    joins＝聲音連續的接點（後一段的索引，aud_join）：不切、不加微淡化，兩段算同一段（H2）。"""
    joins = joins or set()
    need = any(abs(_f(s.get('gain_db'))) > 1e-6 or _f(s.get('fade_in')) > 0 or _f(s.get('fade_out')) > 0 or fx_chain(s.get('audio_fx')) for s in story) \
        or any(not is_dissolve(s) and i not in joins for i, s in enumerate(story) if i)   # audcut1：有硬接接點就一定要切段加微淡化
    if not need or not story or len(story) != len(bounds): return []
    st = [min(ns, max(0, int(round(b[0] * sr)))) for b in bounds]; st[0] = 0
    for i in range(1, len(st)): st[i] = max(st[i], st[i - 1])
    en = st[1:] + [ns]
    raw = []
    for i, (a, b) in enumerate(zip(st, en)):
        if b <= a: continue
        if raw and i in joins and raw[-1]['i1'] == i - 1: raw[-1].update(i1=i, b=b); continue
        raw.append({'i0': i, 'i1': i, 'a': a, 'b': b})
    n = len(raw)
    for k, r in enumerate(raw):
        s, z = story[r['i0']], story[r['i1']]; L = (r['b'] - r['a']) / sr
        fi = min(max(0.0, _f(s.get('fade_in'))), L); fo = min(max(0.0, _f(z.get('fade_out'))), L)
        mi = min(MICRO_S, L / 2); ci, co = fade_curve(s, 'fade_in'), fade_curve(z, 'fade_out')
        if fi <= 0 and k > 0 and not is_dissolve(s): fi, ci = mi, 'qsin'                                   # 硬接接點：這段頭加微淡入
        if fo <= 0 and k < n - 1 and not is_dissolve(story[raw[k + 1]['i0']]): fo, co = mi, 'qsin'        # 下一段不是溶接：尾加微淡出
        r.update(L=L, fi=fi, fo=fo, ci=ci, co=co, g=min(GAIN_RANGE[1], max(GAIN_RANGE[0], _f(s.get('gain_db')))), fx=fx_chain(s.get('audio_fx')), lag=fx_lag(s.get('audio_fx')))
    return raw


def _part_chain(k, r, sr, a0=0):
    """一段的濾鏡（輸入 [sp<k>]、輸出 [sq<k>]）；a0＝這批輸入從第幾個樣本開始（分批時）。"""
    c = '[sp%d]atrim=start_sample=%d:end_sample=%d,asetpts=PTS-STARTPTS' % (k, r['a'] - a0, r['b'] - a0 + int(round(r['lag'] * sr)))   # 去噪鏈的 25 ms 延遲：多取尾巴，鏈裡切掉開頭
    if r['fx']: c += ',' + r['fx']                       # aud1：人聲優化在片段自己的音量／淡入淡出之前（使用者的音量是最後一道）
    if r['fi'] > 0: c += afade('in', 0, r['fi'], r['ci'])
    if r['fo'] > 0: c += afade('out', max(0.0, r['L'] - r['fo']), r['fo'], r['co'])
    if abs(r['g']) > 1e-6: c += ',volume=%.3fdB' % r['g']
    return c + '[sq%d]' % k


def _voice_chain(story, bounds, ns, sr, vin, out, joins=None, pre=False):
    """回濾鏡字串（輸出標籤 out）＋是否真的切段。pre＝原音那道已經由 voice_prerender 處理好（只補齊長度）。"""
    lag = max([fx_lag(s.get('audio_fx')) for s in story] + [0.0])
    base = '[%d:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=end_sample=%d' % (vin, sr, ns + (0 if pre else int(round(lag * sr))))   # 有去噪時多留尾巴給最後一段
    if pre: return base + ',asetpts=PTS-STARTPTS[%s]' % out, True
    parts = _voice_parts(story, bounds, ns, sr, joins)
    n = len(parts)
    if n == 0: return base + ',asetpts=PTS-STARTPTS[%s]' % out, False
    if n > 1: f = [base + ',asetpts=PTS-STARTPTS,asplit=%d' % n + ''.join('[sp%d]' % k for k in range(n))]
    else: f = [base + ',asetpts=PTS-STARTPTS[sp0]']
    f += [_part_chain(k, r, sr) for k, r in enumerate(parts)]
    f.append('%sconcat=n=%d:v=0:a=1,atrim=end_sample=%d[%s]' % (''.join('[sq%d]' % k for k in range(n)), n, ns, out))
    return ';'.join(f), True


VOICE_BATCH = 40     # H2b：原音那道超過這麼多段＝先分批處理成一支 wav（asplit 一次切幾百段，ffmpeg 耗時隨段數平方成長：900 段 11 分鐘）


def voice_prerender(ff, src, story, bounds, total_s, sr, out, joins=None, batch=VOICE_BATCH, log=None):
    """H2b：原音那道（src 的第一條聲音）照 _voice_parts 分批處理 → out（pcm_f32le wav，長度＝total_s）。段數 ≤ batch＝不用（回 None，照舊一張圖做完）。
    每批：Python 依樣本切出那批要的範圍（含去噪尾巴）→ ffmpeg 跑那幾段的鏈 → 依序接回。各段本來就各自處理（atrim 切開），結果跟一張圖做完相同。"""
    import tempfile, time, shutil
    ns = int(round(total_s * sr)); parts = _voice_parts(story, bounds, ns, sr, joins)
    if len(parts) <= batch: return None
    t0 = time.time(); td = tempfile.mkdtemp(prefix='voice_', dir=os.path.dirname(out) or None)
    try:
        raw = os.path.join(td, 'src.wav')                # 原音整條先轉成 48k 立體聲 float wav（之後用樣本位置切，不靠 -ss 對時）
        if _is_f32st(src, sr): raw = src                 # H2c spk_mix 的輸出本來就是這個格式
        else:
            r = subprocess.run([ff, '-v', 'error', '-y', '-i', src, '-map', '0:a:0', '-af', 'aresample=%d,aformat=sample_fmts=flt:channel_layouts=stereo' % sr, '-c:a', 'pcm_f32le', raw], capture_output=True, text=True, encoding='utf-8', errors='replace')
            if r.returncode: raise RuntimeError('原音轉檔失敗：' + (r.stderr or '')[-300:])
        lagmax = max([int(round(p['lag'] * sr)) for p in parts] + [0])
        with open(raw, 'rb') as fin:
            hdr = _wav_data(fin); total_in = hdr[1] // 8
            fo = open(out, 'wb'); fo.write(_wav_header(0, sr)); written = 0
            for b0 in range(0, len(parts), batch):
                B = parts[b0:b0 + batch]; A = B[0]['a']; E = B[-1]['b'] + lagmax
                fin.seek(hdr[0] + A * 8); data = fin.read(max(0, min(E, total_in) - A) * 8)
                data += b'\0' * ((E - A) * 8 - len(data))                       # 原音比成片短（apad）：補靜音
                chunk = os.path.join(td, 'c.wav'); done = os.path.join(td, 'd.wav')
                with open(chunk, 'wb') as fc: fc.write(_wav_header(len(data), sr)); fc.write(data)
                n = len(B); f = ['[0:a:0]asetpts=PTS-STARTPTS' + (',asplit=%d' % n + ''.join('[sp%d]' % k for k in range(n)) if n > 1 else '[sp0]')]
                f += [_part_chain(k, p, sr, A) for k, p in enumerate(B)]
                f.append('%sconcat=n=%d:v=0:a=1,aformat=sample_fmts=flt:channel_layouts=stereo[o]' % (''.join('[sq%d]' % k for k in range(n)), n))
                r = subprocess.run([ff, '-v', 'error', '-y', '-i', chunk, '-filter_complex', ';'.join(f), '-map', '[o]', '-c:a', 'pcm_f32le', done], capture_output=True, text=True, encoding='utf-8', errors='replace')
                if r.returncode: raise RuntimeError('原音分批處理失敗：' + (r.stderr or '')[-300:])
                want = (B[-1]['b'] - A) * 8
                with open(done, 'rb') as fd: h2 = _wav_data(fd); fd.seek(h2[0]); got = fd.read(min(h2[1], want))
                fo.write(got + b'\0' * (want - len(got))); written += want
            if written < ns * 8: fo.write(b'\0' * (ns * 8 - written)); written = ns * 8
            fo.seek(0); fo.write(_wav_header(written, sr)); fo.close()
        if log: log('原音分批處理：%d 段、每批 %d 段，%.1f 秒' % (len(parts), batch, time.time() - t0))
        return out
    finally: shutil.rmtree(td, ignore_errors=True)


def spk_rows(items, bounds, ns_list, recs, sr):
    """H2c：分軌跟著片段走的「每段一列」→ [{p（成片起點樣本）, n（樣本數）, r（分軌秒＝錄音機秒；None＝這段沒有分軌）, x（跟前一段溶接重疊的樣本數）}]。
    items＝片段；recs＝每段在錄音機上的起點（None＝不是主混音段、外加素材、變速）。"""
    rows = []
    for j, (it, (t0, t1), n, r) in enumerate(zip(items, bounds, ns_list, recs)):
        p = int(round(t0 * sr)); x = 0
        if j and is_dissolve(it): x = max(0, rows[-1]['p'] + rows[-1]['n'] - p)
        ok = r is not None and not it.get('mute') and not it.get('curve') and abs(_f(it.get('speed'), 1.0) - 1) < 1e-9
        rows.append({'p': p, 'n': int(n), 'r': float(r) if ok else None, 'x': x})
    return rows


def spk_mix(ff, src, rows, stems, tracks, sr, total_n, out, log=None):
    """H2c／S2：開著的分軌照 rows「取代」原音（src 的第一條聲音）裡的主混音段 → out（pcm_f32le 立體聲 wav，長度 total_n）。沒有開著的分軌＝回 None（照舊）。
    S2（2026-12-05 作者：取代不疊加；疊著放同一個人會響兩次、兩份差幾個樣本）：有 r 的段（主混音、等速、沒靜音）原音歸零、改放開著的分軌；其他段原音照舊。
    每段從分軌檔的錄音機秒 r 讀 n 個樣本（聲音連續的段落本來就接著讀，不斷開）；溶接段重疊處線性交叉（跟沒被取代的鄰段互補）；軌道音量 gain_db；
    母專案講話者的校正（stems[].cal：±dB、反相、延遲）一起套。之後的片段音量、淡入淡出、微淡化照舊套在整條上。"""
    import time
    import numpy as np
    T = clean_tracks(tracks)
    on = []
    for s_ in stems or []:
        if not (s_.get('file') and track_on(tracks, SPK + s_['id'])): continue
        c = cal_clean(s_.get('cal')) or {}
        on.append((s_, 10 ** ((T[SPK + s_['id']]['gain_db'] + c.get('trim', 0.0)) / 20.0) * (-1.0 if c.get('inv') else 1.0), int(round(c.get('delay', 0) * sr / 48000.0))))
    if not on: return None
    t0 = time.time()
    with open(out, 'wb') as fo:                       # 檔頭＋ffmpeg 直接把原音寫在後面（只佔一份）
        fo.write(_wav_header(total_n * 8, sr)); fo.flush()
        r = subprocess.run([ff, '-v', 'error', '-i', src, '-map', '0:a:0', '-af', 'aresample=%d,aformat=sample_fmts=flt:channel_layouts=stereo,apad,atrim=end_sample=%d' % (sr, total_n), '-f', 'f32le', 'pipe:1'], stdout=fo, stderr=subprocess.PIPE)
    if r.returncode: raise RuntimeError('原音轉檔失敗：' + (r.stderr or b'').decode('utf-8', 'replace')[-300:])
    with open(out, 'r+b') as fo: fo.truncate(44 + total_n * 8)
    mix = np.memmap(out, dtype='<f4', mode='r+', offset=44, shape=(total_n, 2))
    for k, w in enumerate(rows):                        # S2：先把要被分軌取代的段從原音拿掉（全部拿完才疊分軌，不然後一段的歸零會吃掉前一段疊上的）
        if w['r'] is None or w['n'] <= 0: continue
        n = min(w['n'], total_n - w['p'])
        if n <= 0: continue
        keep = np.zeros(n, dtype=np.float32)
        if w['x'] > 0 and k and rows[k - 1]['r'] is None: x = min(w['x'], n); keep[:x] = np.linspace(1, 0, x, endpoint=False, dtype=np.float32)       # 前一段沒被取代：溶接重疊處它的原音照原本的交叉淡出
        nx = rows[k + 1]['x'] if k + 1 < len(rows) else 0
        if nx > 0 and rows[k + 1]['r'] is None: x = min(nx, n); keep[n - x:] = np.linspace(0, 1, x, endpoint=False, dtype=np.float32)
        mix[w['p']:w['p'] + n] *= keep[:, None]
    for st, g, dly in on:
        with open(st['file'], 'rb') as f: off, ln = _wav_data(f)
        sm = np.memmap(st['file'], dtype='<i2', mode='r', offset=off, shape=(ln // 2,)); N = sm.shape[0]
        for k, w in enumerate(rows):
            if w['r'] is None or w['n'] <= 0: continue
            a = int(round(w['r'] * sr)) - dly; n = min(w['n'], total_n - w['p'])
            if n <= 0: continue
            buf = np.zeros(n, dtype=np.float32); i0, i1 = max(0, a), min(N, a + n)
            if i1 > i0: buf[i0 - a:i1 - a] = sm[i0:i1].astype(np.float32) * (g / 32768.0)
            if w['x'] > 0: x = min(w['x'], n); buf[:x] *= np.linspace(0, 1, x, endpoint=False, dtype=np.float32)
            nx = rows[k + 1]['x'] if k + 1 < len(rows) else 0
            if nx > 0: x = min(nx, n); buf[n - x:] *= np.linspace(1, 0, x, endpoint=False, dtype=np.float32)
            mix[w['p']:w['p'] + n, 0] += buf; mix[w['p']:w['p'] + n, 1] += buf
        del sm
    mix.flush(); del mix
    if log: log('分軌（取代主混音）：%s，%d 段，%.1f 秒' % ('、'.join(s_['name'] for s_, _, _ in on), sum(1 for w in rows if w['r'] is not None), time.time() - t0))
    return out


def _is_f32st(path, sr):
    """這支 wav 是不是 pcm_f32le、立體聲、取樣率 sr（_wav_header 寫的那種）。"""
    import struct
    try:
        with open(path, 'rb') as f: h = f.read(36)
        return h[:4] == b'RIFF' and h[8:16] == b'WAVEfmt ' and struct.unpack('<HHI', h[20:28]) == (3, 2, sr) and struct.unpack('<H', h[34:36])[0] == 32
    except OSError: return False


def _wav_header(nbytes, sr):
    """pcm_f32le 立體聲 wav 檔頭（WAVE_FORMAT_IEEE_FLOAT＝3）。"""
    import struct
    return b'RIFF' + struct.pack('<I', 36 + nbytes) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 3, 2, sr, sr * 8, 8, 32) + b'data' + struct.pack('<I', nbytes)


def _wav_data(f):
    """wav 檔 → (資料區起點, 資料區長度)；ffmpeg 可能寫 LIST／fact 區塊、或資料長度寫 0／滿（串流），一律以實際檔案長度為上限。"""
    import struct
    f.seek(0, 2); size = f.tell(); f.seek(12)
    while True:
        h = f.read(8)
        if len(h) < 8: raise RuntimeError('wav 檔沒有 data 區塊')
        cid, ln = h[:4], struct.unpack('<I', h[4:])[0]
        if cid == b'data':
            st = f.tell(); return st, min(ln if ln not in (0, 0xFFFFFFFF) else size - st, size - st)
        f.seek(ln + (ln & 1), 1)


def build(story, music, settings, total_s, *, fps=30.0, sr=48000, voice_in=0, bounds=None, measured=None, norm=True, probe=None, voice=None, ov=None, joins=None, pre=False):
    """joins＝聲音連續的接點（_voice_parts）；pre＝原音那道已經 voice_prerender 處理好（輸入 voice_in 就是處理好的 wav）。"""
    a = clean_audio((settings or {}).get('audio') if isinstance(settings, dict) else None)
    tracks = clean_tracks((settings or {}).get('tracks') if isinstance(settings, dict) else None)
    story = [s for s in (story or []) if isinstance(s, dict)]
    ns = int(round(total_s * sr)); notes, inputs, mlabs = [], [], []
    if not bounds: story = expand_gaps(story)       # reelgap：有給 bounds＝呼叫端（reel_render）已經把空白當一段
    bounds = bounds or seg_bounds(story, fps)
    base_dir = os.environ.get('EDITDESK_PROJ', '')
    if not track_on(tracks, 'music') and music: notes.append('音樂軌靜音（或有其他軌獨奏），整支影片不放音樂'); music = []
    if not track_on(tracks, 'vo') and voice: notes.append('旁白軌靜音（或有其他軌獨奏），整支影片不放旁白'); voice = []
    slabs = []                                       # ui87b：音效（kind=='sfx'）另成一組，不進 [mus]、不被閃避
    for m in music or []:
        if not isinstance(m, dict) or m.get('mute'): continue
        sfx = m.get('kind') == 'sfx'
        f = m.get('file') or ''
        if f and not os.path.isabs(f) and base_dir: f = os.path.join(base_dir, f)
        if not f or not os.path.exists(f): notes.append('音樂不存在：%s' % f); continue
        mdur = _dur(f, probe)
        if not mdur: notes.append('沒有音軌：%s' % os.path.basename(f)); continue
        st = max(0.0, _f(m.get('start_s'))); a0 = max(0.0, _f(m.get('in_s')))
        g = min(24.0, max(-60.0, _f(m.get('gain_db'))))
        if st >= total_s - 1.0 / fps: notes.append('音樂 %s 起點 %.2f 秒在整支影片結尾之後，略過' % (m.get('id'), st)); continue
        span = min(total_s - st, max(0.0, mdur - a0))
        if span <= 0.02: notes.append('音樂 %s 從第 %.2f 秒開始已沒有聲音，略過' % (m.get('id'), a0)); continue
        k = len(mlabs) + len(slabs) + 1
        inputs += ['-ss', '%.6f' % a0, '-t', '%.6f' % (span + 0.1), '-i', f]
        fi, fo = music_fades(m, a); fi = min(fi, span); fo = min(fo, span)   # W10：每條音樂自己的淡入淡出（時間軸上拖），沒設＝舊預設
        c = '[%d:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,atrim=end_sample=%d' % (voice_in + k, sr, int(round(span * sr)))
        if fi > 0: c += afade('in', 0, fi, fade_curve(m, 'fade_in'), 3)
        if fo > 0: c += afade('out', max(0.0, span - fo), fo, fade_curve(m, 'fade_out'), 3)
        c += ',volume=%.3fdB,adelay=%d:all=1,apad,atrim=end_sample=%d' % (g, int(round(st * 1000)), ns)
        if sfx: slabs.append(c + '[s%d]' % (len(slabs) + 1))
        else: mlabs.append(c + '[m%d]' % (len(mlabs) + 1))
        notes.append(('音效' if sfx else '音樂') + ' %s：%s｜整支影片 %.2f 秒起、從第 %.2f 秒、%.1f dB、長 %.2f 秒' % (m.get('id'), os.path.basename(f), st, a0, g, span))
    vlabs = []                                       # 旁白（v0.5.21）：每條從 in_s～out_s、放在成片 start_s、gain_db；頭尾 20ms 淡入淡出免得爆音
    for v in voice or []:
        if not isinstance(v, dict) or v.get('mute'): continue
        f = v.get('file') or ''
        if f and not os.path.isabs(f) and base_dir: f = os.path.join(base_dir, f)
        if not f or not os.path.exists(f): notes.append('旁白不存在：%s' % f); continue
        vdur = _dur(f, probe)
        if not vdur: notes.append('旁白沒有音軌：%s' % os.path.basename(f)); continue
        st = max(0.0, _f(v.get('start_s'))); a0 = max(0.0, _f(v.get('in_s'))); a1 = _f(v.get('out_s'), vdur) or vdur
        a1 = min(vdur, a1) if a1 > a0 else vdur
        span = min(total_s - st, a1 - a0)
        if st >= total_s - 1.0 / fps or span <= 0.02: notes.append('旁白 %s 在整支影片範圍外，略過' % v.get('id')); continue
        k = len(mlabs) + len(slabs) + len(vlabs) + 1
        inputs += ['-ss', '%.6f' % a0, '-t', '%.6f' % (span + 0.1), '-i', f]
        g = min(24.0, max(-60.0, _f(v.get('gain_db')))); ed = min(0.02, span / 4)
        lag = fx_lag(v.get('audio_fx'))               # 去噪鏈晚 25 ms：素材尾端不夠長就 apad，atrim 多取 lag 再由鏈裡切掉
        fxs = fx_chain(v.get('audio_fx'))             # aud1：旁白的人聲優化（沒開＝空字串，濾鏡字串跟舊版一字不差）
        vlabs.append('[%d:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS%s,atrim=end_sample=%d%s,afade=t=in:st=0:d=%.3f,afade=t=out:st=%.6f:d=%.3f,volume=%.3fdB,adelay=%d:all=1,apad,atrim=end_sample=%d[o%d]'
                     % (voice_in + k, sr, ',apad' if lag else '', int(round(span * sr)) + int(round(lag * sr)), (',' + fxs) if fxs else '', ed, max(0.0, span - ed), ed, g, int(round(st * 1000)), ns, len(vlabs) + 1))
        notes.append('旁白 %s：%s｜整支影片 %.2f 秒起、素材 %.2f～%.2f 秒、%.1f dB' % (v.get('id'), os.path.basename(f), st, a0, a0 + span, g))
    for o in ov or []:                               # A5（D4）：打開聲音的 V2 疊加片段＝另一段原音，跟旁白一樣併進人聲 [v0]（閃避的 sidechain 也算它）
        f = o.get('file') or ''
        if not f or not os.path.exists(f): notes.append('疊加片段聲音不存在：%s' % f); continue
        st = max(0.0, _f(o.get('start_s'))); dur = min(total_s - st, max(0.0, _f(o.get('dur')))); sp = min(4.0, max(0.25, _f(o.get('speed'), 1.0) or 1.0))
        if dur <= 0.02: continue
        k = len(mlabs) + len(slabs) + len(vlabs) + 1
        inputs += ['-ss', '%.6f' % max(0.0, _f(o.get('in_s'))), '-t', '%.6f' % (dur * sp + 0.2), '-i', f]
        tp = [];  x = sp
        while x > 2.0: tp.append(2.0); x /= 2.0
        while x < 0.5: tp.append(0.5); x /= 0.5
        tp.append(x); at = ''.join(',atempo=%.6f' % p for p in tp if abs(p - 1) > 1e-9)
        g = min(24.0, max(-60.0, _f(o.get('gain_db')))); fi = min(dur / 2, max(0.02, _f(o.get('fade_in')))); fo = min(dur / 2, max(0.02, _f(o.get('fade_out'))))
        vlabs.append('[%d:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS%s,apad,atrim=end_sample=%d,afade=t=in:st=0:d=%.3f,afade=t=out:st=%.6f:d=%.3f,volume=%.3fdB,adelay=%d:all=1,apad,atrim=end_sample=%d[o%d]'
                     % (voice_in + k, sr, at, int(round(dur * sr)), fi, max(0.0, dur - fo), fo, g, int(round(st * 1000)), ns, len(vlabs) + 1))
        notes.append('疊加片段 %s 的聲音：整支影片 %.2f 秒起、長 %.2f 秒、%.1f dB' % (o.get('id'), st, dur, g))
    has_music = bool(mlabs or slabs)                 # 有音樂或音效（回傳的 has_music 意思不變：成片裡有沒有非人聲的聲音）
    do_duck = a['duck'] and bool(mlabs) and a['duck_db'] < -0.05   # 閃避只壓音樂；只有音效＝不閃避
    do_norm = bool(norm and a['loudnorm'])
    vf, seg_used = _voice_chain(story, bounds, ns, sr, voice_in, 'v0' if not vlabs else 'v00', joins, pre)
    if not has_music and not seg_used and not do_norm and not vlabs: return None
    chains = [vf]
    if vlabs:                                        # 原音＋旁白 → 人聲 [v0]（閃避用它當 sidechain）
        chains += vlabs
        chains.append('[v00]%samix=inputs=%d:duration=first:dropout_transition=0:normalize=0[v0]' % (''.join('[o%d]' % (i + 1) for i in range(len(vlabs))), len(vlabs) + 1))
    parts = ['[v0]']
    if mlabs:
        chains += mlabs
        ml = ''.join('[m%d]' % (i + 1) for i in range(len(mlabs)))
        chains.append('%samix=inputs=%d:duration=first:dropout_transition=0:normalize=0[mus]' % (ml, len(mlabs)) if len(mlabs) > 1 else '[m1]anull[mus]')
        if do_duck:
            red = abs(a['duck_db']); thr = max(0.000976563, min(1.0, 10 ** (-(red / (1 - 1 / DUCK_RATIO)) / 20)))
            chains.append('[v0]asplit=2[vo][vsc]')
            chains.append('[vsc]volume=30dB,asoftclip=type=hard[sc]')
            chains.append('[mus][sc]sidechaincompress=threshold=%.6f:ratio=%g:attack=30:release=400:knee=1:makeup=1:level_sc=1[md]' % (thr, DUCK_RATIO))
            parts = ['[vo]', '[md]']
            notes.append('人聲閃避：原音當 sidechain，音樂壓約 %.0f dB（attack 30 ms／release 400 ms）%s' % (red, '；音效不壓' if slabs else ''))
        else: parts.append('[mus]')
    if slabs:                                        # 音效在閃避之後才混進來（不被壓）
        chains += slabs; parts += ['[s%d]' % (i + 1) for i in range(len(slabs))]
    if len(parts) > 1: chains.append('%samix=inputs=%d:duration=first:dropout_transition=0:normalize=0[mix]' % (''.join(parts), len(parts)))
    else: chains.append('[v0]anull[mix]')
    tail = '[mix]'
    if do_norm and isinstance(measured, dict) and 'gain_db' in measured:     # 穩定做法：自己算增益 volume ＋ alimiter 壓峰值（不靠 loudnorm 的 linear，它遇到大增益會退回動態模式而不準）
        g = float(measured['gain_db'])
        chains.append('%svolume=%.3fdB,alimiter=limit=%.4f:level=false:latency=1[ln]' % (tail, g, PEAK_LIMIT)); tail = '[ln]'
        notes.append('響度標準化 %g LUFS（量測 %s LUFS → 補 %+.1f dB＋限幅；最後驗證 %s LUFS）' % (a['lufs'], measured.get('input_i'), g, measured.get('final_i')))
    elif do_norm:
        ln = 'loudnorm=I=%g:TP=-1.5:LRA=11' % a['lufs']
        if isinstance(measured, dict) and all(k in measured for k in ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')):
            ln += ':measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true' % tuple(measured[k] for k in ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset'))
            notes.append('響度標準化 %g LUFS（兩次模式，量測 %s LUFS）' % (a['lufs'], measured['input_i']))
        else: notes.append('響度標準化 %g LUFS（單次模式，不準；正式輸出請用 measure）' % a['lufs'])
        chains.append('%s%s,aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,alimiter=limit=0.97:level=false:latency=1[ln]' % (tail, ln, sr)); tail = '[ln]'
    elif norm:                                       # 不標準化時只限幅（norm=False＝給 measure 用，不放任何限幅：alimiter 放在 loudnorm 前會讓 loudnorm 只處理前 3 秒）
        chains.append('%salimiter=limit=0.97:level=false:latency=1[ln]' % tail); tail = '[ln]'
    chains.append('%satrim=end_sample=%d,asetpts=PTS-STARTPTS[aout]' % (tail, ns))
    return {'inputs': inputs, 'filter': ';'.join(chains), 'out': '[aout]', 'has_music': has_music, 'has_voice': bool(vlabs), 'ducked': do_duck,
            'normalized': do_norm, 'notes': notes, 'lufs': a['lufs']}


def _ebur(ff, pre_args, built, tail=''):
    """跑一次 built['filter']（可在 [aout] 後接 tail 濾鏡）並用 ebur128 量 (integrated LUFS, true peak dBTP)；量不到回 (None, None)。"""
    fc = built['filter'] + (';[aout]%s[ao]' % tail if tail else ';[aout]anull[ao]') + ';[ao]ebur128=peak=true[mo]'
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-y'] + pre_args + built['inputs'] + ['-filter_complex', fc, '-map', '[mo]', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    err = (r.stderr or '').split('Summary:')[-1]
    mi = re.search(r'I:\s+(-?[\d.]+) LUFS', err); mp = re.search(r'Peak:\s+(-?[\d.]+) dBFS', err)
    if not mi: return None, None
    return float(mi.group(1)), (float(mp.group(1)) if mp else None)


def measure(ff, pre_args, built, lufs=None):
    """built＝build(..., norm=False) 的結果；pre_args＝如 ['-i', cat]。量整體響度（ebur128）→ 算補償增益 → 套上 volume＋alimiter 再量，殘差再修（最多 3 輪）。
    回 {'gain_db','input_i','input_tp','final_i','final_tp'}（餵給 build(measured=…)）；靜音／量不到回 None（呼叫端就不標準化）。"""
    if not built: return None
    lufs = lufs if lufs is not None else built.get('lufs', -14.0)
    i0, tp0 = _ebur(ff, pre_args, built)
    if i0 is None or i0 < -69: return None
    g = min(MAX_NORM_GAIN, max(-MAX_NORM_GAIN, lufs - i0)); fi = ftp = None
    for _ in range(3):
        fi, ftp = _ebur(ff, pre_args, built, 'volume=%.3fdB,alimiter=limit=%.4f:level=false:latency=1' % (g, PEAK_LIMIT))
        if fi is None or abs(fi - lufs) < 0.15: break
        g = min(MAX_NORM_GAIN, max(-MAX_NORM_GAIN, g + lufs - fi))
    return {'gain_db': round(g, 3), 'input_i': round(i0, 2), 'input_tp': tp0, 'final_i': fi, 'final_tp': ftp}


# ---------- 響度量測（只產聲音、不產影像）：reel_edit.py 的 op:'loudness' 用 ----------
def _ebur_full(ff, pre_args, built, tail=''):
    """跑一次聲音鏈並用 ebur128（peak=true，逐 100ms 行取短時最大）量。回 {integrated,true_peak,lra,max_short,max_short_t}；量不到回 None。"""
    fc = built['filter'] + (';[aout]%s[ao]' % tail if tail else ';[aout]anull[ao]') + ';[ao]ebur128=peak=true[mo]'
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-y'] + pre_args + built['inputs'] + ['-filter_complex', fc, '-map', '[mo]', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    err = r.stderr or ''; body = err; summ = err.split('Summary:')[-1]      # 輸出裡 Summary 會出現兩次，取最後一次
    mi = re.search(r'I:\s+(-?[\d.]+) LUFS', summ)
    if not mi: return None
    mp = re.search(r'Peak:\s+(-?[\d.]+) dBFS', summ); ml = re.search(r'LRA:\s+(-?[\d.]+) LU', summ)
    best, bt = None, 0.0
    for m in re.finditer(r't:\s*([\d.]+)\s+TARGET:.*?M:\s*(-?[\d.]+)\s+S:\s*(-?[\d.]+)', body):
        t, s = float(m.group(1)), float(m.group(3))
        if t >= 2.9 and s > -100 and (best is None or s > best): best, bt = s, t        # 短時窗 3 秒，前 3 秒不滿窗不算
    if best is None:                                                                      # 比 3 秒還短的成片：改用最大瞬間值
        for m in re.finditer(r't:\s*([\d.]+)\s+TARGET:.*?M:\s*(-?[\d.]+)\s+S:', body):
            t, v = float(m.group(1)), float(m.group(2))
            if v > -100 and (best is None or v > best): best, bt = v, t
    return {'integrated': float(mi.group(1)), 'true_peak': float(mp.group(1)) if mp else None, 'lra': float(ml.group(1)) if ml else None,
            'max_short': best, 'max_short_t': bt}


def seg_audio_input(it, path, kind, a, b, mm, tracks, has_audio=None, rec=None):
    """一段的聲音輸入（reel_render 每段、_voice_wav 共用）→ (ffmpeg 輸入參數, 開頭補幾秒靜音, 說明) 或 (None, 0, 原因)。
    來源＝clip_src()：主混音從錄音機時間 a−offset 開始（a−offset<0 的部分補靜音）；原音＝素材本身。片段 mute、該軌靜音／被別軌獨奏 → None。
    rec＝主混音起點（秒）由呼叫端給（H2：跟前一段聲音連續＝接著前一段讀，整串在樣本上連續）。"""
    src = clip_src(it, path, mm, kind)
    if it.get('mute'): return None, 0.0, 'mute'
    if not track_on(tracks, 'main' if src == 'main' else 'orig'): return None, 0.0, 'track'
    if src == 'main':
        r0 = float(rec) if rec is not None else a - main_offset(mm, path, a); pad = max(0.0, -r0)
        return ['-ss', '%.6f' % max(0.0, r0), '-t', '%.6f' % max(0.05, b - a - pad + 0.5), '-i', mm['file']], pad, 'main'
    if kind != 'video' or not has_audio: return None, 0.0, 'none'
    return ['-ss', '%.6f' % a, '-t', '%.6f' % (b - a + 0.5), '-i', path], 0.0, 'clip'


def _voice_wav(story, media_by_id, total_s, fps, sr, ff, fp, out, mm=None, tracks=None, batch=VOICE_BATCH, info=None):
    """依故事組出「成片原音」wav（跟 reel_render 每段原音＋溶接同一算法，沒有影像）。成功回 None，失敗回錯誤字串。
    H2：聲音連續的接點（aud_join）主混音接著前一段讀（樣本連續，同 reel_render rec）；段數 > batch＝分批組（批次只在不溶接的接點切開，
    各批輸出直接接起來＝跟一張圖相同），避免幾百段時一張圖的 concat 鏈與開檔數爆掉。info（dict）回填 joins（接點索引集合）。"""
    probe, rows, prev, joins, recs = {}, [], None, set(), []
    for j, s in enumerate(story):
        if s.get('_gap'):                              # reelgap：空白＝靜音一段（expand_gaps）
            ns = int(round(max(1, int(round(_f(s.get('out_s')) * fps))) * sr / fps)); rows.append((None, None, ns, s)); recs.append(None); prev = None; continue
        m = media_by_id.get(s.get('media')) or {}; path, kind = m.get('abs'), m.get('kind')
        sp = min(4.0, max(0.25, _f(s.get('speed'), 1.0) or 1.0)); a, b = _f(s.get('in_s')), _f(s.get('out_s'))
        nfr = max(1, int(round((b - a) / sp * fps))); ns = int(round(nfr * sr / fps))
        if path not in probe:
            has = False
            if kind == 'video' and path and os.path.exists(path):
                r = subprocess.run([fp, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
                has = 'audio' in (r.stdout or '')
            probe[path] = has
        rec = None
        if prev and mm and prev[3] is not None and aud_join(prev[0], prev[1], s, path, mm, prev[2], kind):
            rec = prev[3] + prev[4] / sr; joins.add(j)
        inp, pad, why = seg_audio_input(s, path, kind, a, b, mm, tracks, probe[path], rec)
        r0 = rec if rec is not None else (main_pos(mm, path, a) if mm and clip_src(s, path, mm, kind) == 'main' else None)
        prev = (s, path, kind, r0, ns); recs.append(None if r0 is None else r0 - (mm.get('main_offset_s') or 0.0))
        ch = None
        if inp:
            parts, x = [], sp
            while x > 2.0: parts.append(2.0); x /= 2.0
            while x < 0.5: parts.append(0.5); x /= 0.5
            parts.append(x); at = ','.join('atempo=%.6f' % q for q in parts if abs(q - 1) > 1e-9)
            dl = ',adelay=%d:all=1' % int(round(pad * 1000)) if pad > 0 else ''
            ch = 'asetpts=PTS-STARTPTS%s%s,aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=end_sample=%d' % (dl, (',' + at) if at else '', sr, ns)
        rows.append((inp, ch, ns, s))
    if isinstance(info, dict): info.update(joins=joins, recs=recs, ns=[x[2] for x in rows])
    nt = int(round(total_s * sr))

    def graph(R):                                     # 一批（R＝rows 的一段）→ (輸入參數, filter)；第一段不跟前一批溶接
        ins, ch, nin = [], [], 0
        for j, (inp, c, ns, s) in enumerate(R):
            if inp: ins += inp; ch.append('[%d:a:0]%s[a%d]' % (nin, c, j)); nin += 1
            else: ch.append('anullsrc=r=%d:cl=stereo,aformat=sample_fmts=fltp,atrim=end_sample=%d,asetpts=PTS-STARTPTS[a%d]' % (sr, ns, j))
        cur = 'a0'
        for j in range(1, len(R)):
            ti = R[j][3].get('trans_in') if isinstance(R[j][3].get('trans_in'), dict) else {}
            if ti.get('type') == 'dissolve':
                x = int(round(min(_f(ti.get('dur'), 0.3), round(min(R[j][2], R[j - 1][2]) / sr * 0.5, 3)) * sr))
                x = min(x, R[j][2] - 1, R[j - 1][2] - 1)
                if x >= 1:
                    ch.append('[%s][a%d]acrossfade=ns=%d:c1=tri:c2=tri[b%d]' % (cur, j, x, j)); cur = 'b%d' % j; continue
            ch.append('[%s][a%d]concat=n=2:v=0:a=1[b%d]' % (cur, j, j)); cur = 'b%d' % j
        return ins, ch, cur

    def run(args):
        r = subprocess.run([ff, '-v', 'error', '-y'] + args, capture_output=True, text=True, encoding='utf-8', errors='replace')
        return None if r.returncode == 0 else ((r.stderr or '').strip().splitlines() or ['ffmpeg 失敗'])[-1][:300]

    if len(rows) <= batch:
        ins, ch, cur = graph(rows)
        ch.append('[%s]apad,atrim=end_sample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo[vo]' % (cur, nt))
        e = run(ins + ['-filter_complex', ';'.join(ch), '-map', '[vo]', '-c:a', 'pcm_f32le', out])
        return e if e else (None if os.path.exists(out) else 'ffmpeg 失敗')
    cuts, k = [0], 0                                  # 分批：每批約 batch 段，只在「後一段不溶接」的地方切
    while k < len(rows):
        k = min(len(rows), cuts[-1] + batch)
        while k < len(rows) and ((rows[k][3].get('trans_in') or {}) if isinstance(rows[k][3].get('trans_in'), dict) else {}).get('type') == 'dissolve': k += 1
        cuts.append(k)
    import tempfile, shutil
    td = tempfile.mkdtemp(prefix='voicewav_', dir=os.path.dirname(out) or None); written = 0
    try:
        with open(out, 'wb') as fo:
            fo.write(_wav_header(0, sr))
            for q in range(len(cuts) - 1):
                ins, ch, cur = graph(rows[cuts[q]:cuts[q + 1]]); ch.append('[%s]aformat=sample_fmts=flt:channel_layouts=stereo[vo]' % cur)
                f = os.path.join(td, 'b.raw')
                e = run(ins + ['-filter_complex', ';'.join(ch), '-map', '[vo]', '-f', 'f32le', '-c:a', 'pcm_f32le', f])
                if e: return e
                data = open(f, 'rb').read(); n = min(len(data), max(0, nt * 8 - written)); fo.write(data[:n]); written += n
            if written < nt * 8: fo.write(b'\0' * (nt * 8 - written)); written = nt * 8
            fo.seek(0); fo.write(_wav_header(written, sr))
        return None
    finally: shutil.rmtree(td, ignore_errors=True)


def loudness(story, music, settings, media, total_s, *, fps=30.0, sr=48000, no_norm=False, proj='', voice=None, spec=None):
    """量「目前成片的聲音」（原音＋配樂＋人聲閃避＋響度標準化，同 reel_render 的聲音鏈；不產影像）。
    回 {ok,integrated,true_peak,lra,max_short,max_short_t,target,pass,took_ms,mode}。mode：'final'＝套了標準化（與輸出同做法）、'preview'＝標準化前（no_norm 或設定關閉）。"""
    import tempfile, time, shutil, common
    t0 = time.time(); tools = common.load_tools(); ff, fp = tools['ffmpeg'], tools.get('ffprobe', 'ffprobe')
    if not story or total_s <= 0: return {'ok': False, 'errors': ['故事是空的，沒有聲音可量']}
    story = expand_gaps(story)                         # reelgap：第一段的 gap_s 由呼叫端換成相對輸出原點（reel_text.rebase_story）
    os.environ['EDITDESK_PROJ'] = proj
    a = clean_audio((settings or {}).get('audio') if isinstance(settings, dict) else None)
    td = tempfile.mkdtemp(prefix='reel_loud_')
    try:
        wav = os.path.join(td, 'voice.wav')
        vi = {}
        err = _voice_wav(story, {m['id']: m for m in media}, total_s, fps, sr, ff, fp, wav, mm=main_mix(spec, proj), tracks=(settings or {}).get('tracks'), info=vi)
        if err: return {'ok': False, 'errors': ['組原音失敗：' + err]}
        bounds = seg_bounds(story, fps); joins = vi.get('joins') or set(); trk = (settings or {}).get('tracks')
        try:
            T = clean_tracks(trk); want = {k[len(SPK):] for k, v in T.items() if k.startswith(SPK) and not v['mute']}
            if want and spec:                                                          # H2c：開著的分軌（同 reel_render）
                stems = common.spk_stems(spec, proj, ff, only=want)
                wav = spk_mix(ff, wav, spk_rows(story, bounds, vi['ns'], vi['recs'], sr), stems, trk, sr, int(round(total_s * sr)), os.path.join(td, 'voice_spk.wav')) or wav
            vp = voice_prerender(ff, wav, story, bounds, total_s, sr, os.path.join(td, 'voice_pre.wav'), joins)   # H2b：段數多＝原音那道先分批做好（同 reel_render）
        except Exception as e: return {'ok': False, 'errors': ['組原音失敗：' + str(e)[:300]]}
        kw = dict(fps=fps, sr=sr, voice_in=0, bounds=bounds, voice=voice, joins=joins, pre=bool(vp))
        pre = build(story, music, settings, total_s, norm=False, **kw)
        if pre is None: pre = {'inputs': [], 'filter': '[0:a:0]anull[aout]', 'notes': [], 'has_music': False}   # 沒配樂也沒片段增益：原音直接量
        pa = ['-i', vp or wav]; meas = None; built = pre
        do_norm = bool(a['loudnorm']) and not no_norm
        if do_norm:
            meas = measure(ff, pa, pre, a['lufs'])
            B = build(story, music, settings, total_s, measured=meas, **kw) if meas else None
            if B: built = B
            else: do_norm = False
        r = _ebur_full(ff, pa, built)
        if not r: return {'ok': False, 'errors': ['量不到響度（可能整段都是靜音）']}
        tp = r['true_peak']; ok_i = abs(r['integrated'] - a['lufs']) <= 1.0; ok_p = tp is None or tp <= -1.0
        r.update(ok=True, target=a['lufs'], target_tp=-1.5, took_ms=int((time.time() - t0) * 1000), mode='final' if do_norm else 'preview',
                 has_music=bool(pre.get('has_music')), pre_norm=(meas or {}).get('input_i'), pass_i=bool(ok_i), pass_tp=bool(ok_p), errors=[])
        r['pass'] = bool(ok_i and ok_p)
        return r
    finally: shutil.rmtree(td, ignore_errors=True)


# ---------- aud3 訪談：每人一軌＋總線＋聲音輸出（計畫_聲音調整_2026-11-29 §2.1、§3.3 (d)；提案_聲音處理分支_2026-11-21）----------
# 資料（沒有＝功能關、所有輸出一字不差）：
#   podcast.speakers[].audio_fx＝每人一軌的處理（跟短片片段同一個物件：人聲優化旋鈕、eq、match）
#   audio.bus＝{on, gate, comp, ref, fx}：on＝訪談 MP4 輸出改用處理後的整集聲音；gate＝跨軌主導 gate（R9；沒寫＝自動：≥2 軌且每人一支麥）；
#             comp＝總線壓縮 0 關／1 輕（預設不存）／2 中；ref＝參考檔；fx＝沒有分軌（只有主混音）時那一軌的處理；
#             mon＝訪談監視器即時聽處理後聲音（intaud2：同一條鏈掛進 mpv lavfi-complex，見 talk_mon_graph／desktop/tlshared.js AUDFX.talkMon）。
# 鏈：每軌〔gate（amultiply 包絡＝自動混音的 gain-sharing）〕→ fx_chain → 增益到 -14 LUFS → 限幅 -1 → 加總 → 總線 高通 90 → 輕壓縮 → 增益到 -14 → 4× 超取樣限幅（真峰值）。
# 響度一律量最終檔（R11：雙單聲道立體聲比單聲道高 3 dB）。主檔＝立體聲（兩邊相同）-14 LUFS：<專案>/talk/main_proc.wav（簽章不同才重做）。
TALK_VER = 1
TALK_TRACK_LUFS = -14.0
TALK_LUFS = -14.0
TALK_TP = -1.0                                       # 驗收：真峰值 ≤ -1 dBTP
TALK_LIMIT = '0.851138'                              # 4× 超取樣限幅 -1.4 dBFS → 真峰值約 -1.2 dBTP
TALK_TARGETS = {'-14': (-14.0, 2), '-16': (-16.0, 2), '-19': (-19.0, 1)}   # 輸出：鍵 → (LUFS, 聲道數)；-19 是單聲道（Podcast／Apple 舊規）
TALK_COMP = (None, ('0.125', '2', '20', '250'), ('0.0794', '3', '15', '200'))   # 總線壓縮 關／輕／中：門檻（線性）、ratio、attack、release
TALK_HP = 90
TALK_LRA = (5.5, 7.5)                                # R8：面板 5.5～7.5 綠
# W4（2026-12-08；設計_通用聲音面板 §1.2、§2.2）：總線 v:2＝audio.bus 帶 v:2＋chain{hp, nr, comp, out}（明確數值；跟每軌第 5 步同一張壓縮數值卡）。
# 沒有 v:2＝舊專案：comp 0／1／2 照 TALK_COMP 舊字串，一字不差（tests/test_audio_fx.py W4 閘門）。
# out.ceil＝峰值上限（真峰值 dBTP，預設 −1.0）；4× 超取樣限幅放在上限 −BUS_TP_PAD（−1.0 → −1.4 dBFS＝舊 TALK_LIMIT）。
# nr＝選配降噪（預設關）：ffmpeg 內建 afftdn（同每軌即時降噪三檔＋同一個高頻補償）；模型降噪（DeepFilterNet）只有「每人原始分軌做成檔」的接法，總線沒有，不接。
BUS_TP_PAD = 0.4
BUS2_DEF = {'hp': {'on': True, 'f': TALK_HP, 'slope': 12}, 'nr': {'fft': 0},
            'comp': {'on': True, 'th': -18.1, 'ratio': 2.0, 'knee': 6.0, 'att': 20.0, 'rel': 250.0, 'makeup': 0.0}, 'out': {'ceil': -1.0}}


def bus_clean(x):
    """audio.bus → 正規化（沒有可存的＝None）。"""
    if not isinstance(x, dict): return None
    o = {}
    if x.get('on') is True: o['on'] = True
    if x.get('mon') is True: o['mon'] = True
    if x.get('loud') is True: o['loud'] = True          # S1：沒開多軌重混時，訪談輸出把主混音補到 -14 LUFS
    if x.get('gate') in (True, False): o['gate'] = x['gate']
    try: c = int(round(float(x.get('comp', 1))))
    except Exception: c = 1
    c = min(2, max(0, c))
    if c != 1: o['comp'] = c
    if isinstance(x.get('ref'), str) and x['ref']: o['ref'] = x['ref'][:1000]
    f = fx_store(x.get('fx'))
    if f: o['fx'] = f
    b2 = bus2_clean(x)
    if b2: o.update(b2)
    return o or None


def bus2_clean(x):
    """audio.bus 的 W4 總線 v:2 → {'v': 2, 'chain': {hp, nr, comp, out}}（補齊、超範圍夾住、不認得的丟掉）；不是 v:2＝None。"""
    if not isinstance(x, dict) or x.get('v') != 2: return None
    c, D = _sub(x, 'chain'), BUS2_DEF
    hp, nr, cp, out = _sub(c, 'hp'), _sub(c, 'nr'), _sub(c, 'comp'), _sub(c, 'out')
    mk = cp.get('makeup', D['comp']['makeup'])
    return {'v': 2, 'chain': {
        'hp': {'on': hp.get('on', True) is not False, 'f': int(_clip(hp.get('f', D['hp']['f']), C2_HP_F, D['hp']['f'], 1)),
               'slope': int(hp['slope']) if not isinstance(hp.get('slope'), bool) and hp.get('slope') in C2_HP_SLOPE else 12},
        'nr': {'fft': int(nr['fft']) if not isinstance(nr.get('fft'), bool) and nr.get('fft') in (0, 1, 2) else 0},
        'comp': {'on': cp.get('on', True) is not False, 'th': _clip(cp.get('th'), C2_TH, D['comp']['th'], 10), 'ratio': _clip(cp.get('ratio'), C2_RATIO, D['comp']['ratio'], 100),
                 'knee': _clip(cp.get('knee'), C2_KNEE, D['comp']['knee'], 10), 'att': _clip(cp.get('att'), C2_ATT, D['comp']['att'], 100), 'rel': _clip(cp.get('rel'), C2_REL, D['comp']['rel'], 100),
                 'makeup': 'auto' if mk == 'auto' else _clip(mk, C2_MAKEUP, D['comp']['makeup'], 100)},
        'out': {'ceil': _clip(out.get('ceil', D['out']['ceil']), C2_CEIL, D['out']['ceil'], 10)}}}


def bus_v1_to_v2(comp):
    """舊總線壓縮格（0 關／1 輕／2 中）→ 等效的總線 v:2（純函式，給畫面顯示數值用；門檻取到 0.1 dB，聲音跟舊格不是逐位元相同，所以舊專案不走這條）。"""
    try: c = min(2, max(0, int(round(float(comp)))))
    except Exception: c = 1
    k = TALK_COMP[c] or TALK_COMP[1]
    return bus2_clean({'v': 2, 'chain': {'comp': {'on': c > 0, 'th': 20 * math.log10(float(k[0])), 'ratio': float(k[1]), 'att': float(k[2]), 'rel': float(k[3]), 'knee': 6.0, 'makeup': 0.0}}})


def bus_fx(bus):
    """talk_bus_f 的第一個參數：總線 v:2＝正規化的 {'v': 2, 'chain'}；舊格式＝壓縮格整數（沒寫＝1）。bus＝audio.bus（清理前後都可以）。"""
    b2 = bus2_clean(bus)
    if b2: return b2
    return (bus_clean(bus) or {}).get('comp', 1)


CAL_TRIM = 6.0           # S1：每人音量微調 ±6 dB（疊在自動拉平之上）
CAL_DELAY = 24000        # 對齊最多挪 0.5 秒（樣本，48 kHz）


def cal_clean(x):
    """podcast.speakers[].audio_cal → {trim?: dB（0.5 一格）, inv?: True, delay?: 樣本（正＝往後、負＝往前）}；沒有可存的＝None。"""
    if not isinstance(x, dict): return None
    o = {}
    try: t = _q(min(CAL_TRIM, max(-CAL_TRIM, float(x.get('trim') or 0))), 2)
    except Exception: t = 0.0
    if t == t and abs(t) >= 0.5: o['trim'] = t
    if x.get('inv') is True: o['inv'] = True
    try: d = int(round(float(x.get('delay') or 0)))
    except Exception: d = 0
    if d: o['delay'] = min(CAL_DELAY, max(-CAL_DELAY, d))
    return o or None


def bus_on(spec):
    import common
    return (bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('on') is True


def bus_loud(spec):
    import common
    return (bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('loud') is True


def _talk_dir(proj):
    import common
    d = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3'); os.makedirs(d, exist_ok=True); return d


def talk_rows(spec, proj, ff):
    """[(名, 收音 {'file','channel','stream'}, audio_fx, 講者序號或 None)]、模式 'multi'／'single'。
    有分軌（每人一支麥，am_sources＝已對齊錄音機時間）＝multi；沒有＝主混音當一軌（single，處理存在 audio.bus.fx）。"""
    import common
    sps = common.get_path(spec, 'podcast.speakers', []) or []
    srcs = common.am_sources(spec, proj, ff, dn=True)           # dfn2：降噪開著且處理檔現成的軌，這裡拿處理後的檔（人聲優化鏈在它後面）
    if srcs:
        out = []
        for n, a in srcs:
            i = next((k for k, s in enumerate(sps) if (s.get('name') or '') == n), None)
            cal = cal_clean(sps[i].get('audio_cal')) if i is not None else None
            out.append((n, dict(a, cal=cal) if cal else a, (sps[i].get('audio_fx') if i is not None else None), i))
        return out, 'multi'
    m = common.main_audio(spec, proj, ff)
    if not m or not os.path.exists(m): return [], 'none'
    return [('', {'file': m, 'channel': None, 'stream': None}, (bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('fx'), None)], 'single'


def _probe_of(ff):
    """ff 對應的 ffprobe：同資料夾的 ffprobe（只換檔名；Windows 路徑可能整段含 ffmpeg，如 …\\AutoPod\\ffmpeg\\bin\\ffmpeg.exe）→ tools 設定的 ffprobe → PATH。"""
    d, b = os.path.split(ff or '')
    if d and b.lower().startswith('ffmpeg'):
        p = os.path.join(d, 'ffprobe' + b[6:])
        if os.path.isfile(p): return p
    import common
    return common.load_tools().get('ffprobe') or 'ffprobe'


def _dur_s(ff, a):
    r = subprocess.run([_probe_of(ff), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', a['file']], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except Exception: return 0.0


def talk_gate(ff, rows, proj, force=None):
    """R9 跨軌主導 gate：各軌 20 ms 功率 → am_analyze（自動混音的 gain-sharing，強度「標準」）→ 每軌一條包絡（1 kHz f32 原始檔，amultiply 用）。
    回 {'env':[路徑或 None…], 'own':[(F,) bool…], 'act', 'dominance', 'on'}；單軌回 on False。結果依來源簽章快取。"""
    import numpy as np, common
    n = len(rows); res = {'env': [None] * n, 'own': None, 'act': None, 'dominance': None, 'on': False}
    if n < 2: return res
    d = _talk_dir(proj); sig = 'gate|v%d|' % TALK_VER + '|'.join('%s#%s#%s' % (common.file_sig(a['file']), a.get('channel'), a.get('stream')) for _, a, _, _ in rows)
    npz = os.path.join(d, 'gate.npz')
    if common._valid(npz, sig):
        z = np.load(npz); own, act, dom = z['own'], z['act'], float(z['dom'])
    elif not common.am_available(): return res
    else:
        c = dict(common.AM); Ps = [common._am_levels(ff, a, None, c) for _, a, _, _ in rows]; F = max(len(p) for p in Ps)
        P = np.zeros((n, F)); [P.__setitem__((i, slice(0, len(p))), p) for i, p in enumerate(Ps)]
        r = common.am_call_analyze(P, common.AM_STRENGTH['標準'], c, proj)
        if r is None: return res                                    # 拆法 C：沒有自動混音（公開版又沒有 atro-alg）＝不做跨軌 gate
        own, act, dom, G = r['own'], r['act'], r['dominance'], r['G']
        for i in range(n): np.repeat(G[i].astype(np.float32), 20).tofile(os.path.join(d, 'gate_%d.f32' % i))
        np.savez(npz, own=own, act=act, dom=dom)
        for i in range(n): _f32wav(os.path.join(d, 'gate_%d.f32' % i))   # intaud2：監視器 EDL 用的 WAV 版
        open(npz + '.src', 'w', encoding='utf-8').write(sig)
    on = dom >= common.AM['dom_min'] if force is None else bool(force)
    res.update(own=own, act=act, dominance=round(dom, 3), on=on, auto=force is None)
    if on: res['env'] = [os.path.join(d, 'gate_%d.f32' % i) for i in range(n)]
    return res


def _f32wav(f32):
    """gate_N.f32（1 kHz 單聲道 float 原始檔）→ 同名 .wav（IEEE float 檔頭、樣本一模一樣）：監視器 EDL 要當音軌開（mpv 不吃原始 f32）。回 wav 路徑。
    fix52 Y6：Windows 上監視器（mpv）開著舊 WAV 時 os.replace 可能 PermissionError → 改寫成帶來源時間戳記的新檔名（gate_N.<ns>.wav，每次換新檔），回新路徑，量測不失敗；舊的盡力刪。"""
    import struct
    w = f32[:-4] + '.wav'
    if os.path.exists(w) and os.path.getmtime(w) >= os.path.getmtime(f32): return w
    alt = '%s.%d.wav' % (f32[:-4], os.stat(f32).st_mtime_ns)
    if os.path.exists(alt): return alt
    b = open(f32, 'rb').read(); tmp = w + '.tmp'
    with open(tmp, 'wb') as o:
        o.write(b'RIFF' + struct.pack('<I', 36 + len(b)) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 3, 1, 1000, 4000, 4, 32) + b'data' + struct.pack('<I', len(b))); o.write(b)
    try: os.replace(tmp, w); return w
    except OSError:
        os.replace(tmp, alt)
        import glob
        for old in glob.glob(f32[:-4] + '.*.wav'):
            if old != alt:
                try: os.remove(old)
                except OSError: pass
        return alt


def talk_main_lufs(spec, proj, ff=None, measure=True):
    """切換鈕等響度用：主混音（專案現用的主混音檔）整集響度 LUFS，依檔案簽章存 暫存/aud3/main_lufs.json。measure=False＝只讀快取（面板開啟時用）。
    沒有指定／推得出的主混音檔（自動混音不算「錄製原狀」）或量不到＝None（不對齊）。"""
    import common
    if not common.main_audio_src(spec): return None
    ff = ff or common.load_tools()['ffmpeg']
    try: m = common.main_audio(spec, proj, ff)
    except Exception: m = None
    if not m or not os.path.exists(m): return None
    d = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3'); jf = os.path.join(d, 'main_lufs.json'); sig = 'mainlufs|v1|' + common.file_sig(m)
    j = common.load_json(jf) if os.path.exists(jf) else {}
    if j.get('sig') == sig: return j.get('i')
    if not measure: return None
    v = _ebur_g(ff, ['-i', m], '[0:a]aformat=channel_layouts=stereo[aout]')
    os.makedirs(d, exist_ok=True); common.save_json(jf, {'sig': sig, 'i': v}, ensure_ascii=False)
    return v


def talk_dual_ready(proj):
    """切換鈕「多軌」那邊能不能聽：量過整集（暫存/aud3/state.json 有每軌增益）。EDL 依這個決定要不要帶 gate 包絡音軌（算過就帶；沒量過＝EDL 跟以前一字不差）。"""
    import common
    sj = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3', 'state.json')
    if not os.path.exists(sj): return False
    try: st = common.load_json(sj)
    except Exception: return False
    return bool(st.get('ok') and st.get('rows'))


def talk_mon_env(spec, proj, ff=None):
    """監視器「多軌」那邊（切換鈕；audio.bus.mon 或量過整集）edl_build 要多放的 gate 包絡音軌：[(講話者名, gate_N.wav)]（talk_rows 順序）。
    只讀快取（talk_gate 算過、簽章相同），開專案不做重運算；沒量過整集也沒開 mon／單軌／gate 關／沒算過＝[]（EDL 跟以前一字不差）。"""
    import common
    bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}
    if not (bus.get('mon') or talk_dual_ready(proj)) or bus.get('gate') is False: return []   # S0：量過整集（切換鈕多軌那邊聽得到）就帶，不再要 mon 開著
    ff = ff or common.load_tools()['ffmpeg']
    rows, mode = talk_rows(spec, proj, ff)
    if mode != 'multi' or len(rows) < 2: return []
    d = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3'); npz = os.path.join(d, 'gate.npz')
    sig = 'gate|v%d|' % TALK_VER + '|'.join('%s#%s#%s' % (common.file_sig(a['file']), a.get('channel'), a.get('stream')) for _, a, _, _ in rows)
    if not common._valid(npz, sig): return []
    import numpy as np
    if bus.get('gate') is None and float(np.load(npz)['dom']) < common.AM['dom_min']: return []
    out = []
    for i, (n, _, _, _) in enumerate(rows):
        f = os.path.join(d, 'gate_%d.f32' % i)
        if not os.path.exists(f): return []
        out.append((n, _f32wav(f)))
    return out


TALK_FMT = 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono'
CAL_INV = 'pan=mono|c0=-1*c0'                          # S1：極性反轉（逐樣本乘 -1）


def cal_shift(cal):
    """輸出端的校正延遲（樣本）→ 濾鏡清單：正＝前面補靜音、負＝切掉開頭。"""
    d = int((cal or {}).get('delay') or 0)
    return ['adelay=delays=%dS:all=1' % d] if d > 0 else (['atrim=start_sample=%d,asetpts=PTS-STARTPTS' % -d] if d < 0 else [])


def talk_pre(ch):
    """收音的哪一聲道 → 單聲道（同 common._am_in）。"""
    return 'pan=mono|c0=c%d' % int(ch) if ch is not None else 'aformat=channel_layouts=mono'


def talk_track_f(fx, g):
    """每軌（gate 之後）的濾鏡清單：fx_chain → 增益到 -14 → 限幅；g None＝量測用（不加增益、不限幅）。輸出 talk_graph 與監視器 talk_mon_graph／AUDFX.talkMon 共用。"""
    c = fx_chain(fx)
    return ([c] if c else []) + (['volume=%.3fdB' % g, 'alimiter=limit=%s:level=false:latency=1' % fx2_out(fx)[1]] if g is not None else [])   # W1：上限照這一軌的 out.ceil（舊格式＝FX_LIMIT）


def talk_bus_f(comp, bus_g, fast=False):
    """總線（加總之後、轉立體聲之前）：高通 90 → 壓縮 → 增益 → 4× 超取樣限幅（真峰值）；fast＝不做超取樣限幅（只量整合響度）。
    comp＝舊壓縮格 0／1／2（舊字串，一字不差）或 bus_fx 給的總線 v:2（W4：低切 → 選配降噪 → 壓縮數值 → 增益 → 上限）。"""
    if isinstance(comp, dict): return bus2_f(comp, bus_g, fast)
    b = ['highpass=f=%d:poles=2' % TALK_HP]
    if TALK_COMP[comp]: th, ra, at, rl = TALK_COMP[comp]; b.append('acompressor=threshold=%s:ratio=%s:attack=%s:release=%s:knee=6' % (th, ra, at, rl))
    b.append('volume=%.3fdB' % bus_g)
    if not fast: b += ['aresample=192000', 'alimiter=limit=%s:level=false:latency=1' % TALK_LIMIT, 'aresample=48000']
    return b


def comp_s(cp):
    """壓縮數值卡（每軌第 5 步與總線共用）→ acompressor 字串。"""
    return 'acompressor=threshold=%s:ratio=%s:attack=%s:release=%s:knee=%s:makeup=%s' % (_lin6(cp['th']), _num(cp['ratio'], 2), _num(cp['att'], 2), _num(cp['rel'], 2), _num(cp['knee'], 1), _num(10 ** (fx2_makeup(cp) / 20.0), 2))


def bus2_f(x, bus_g, fast=False):
    """總線 v:2 → 濾鏡列表（desktop/tlshared.js AUDFX.busF 逐字相同）。降噪的 25 ms 延遲照每軌做法在鏈裡切掉；監視器由 _mon_bus 拿掉、併進總延遲。"""
    c = (bus2_clean(x) or bus2_clean({'v': 2}))['chain']; b = []
    if c['hp']['on']: b.append(','.join(h % c['hp']['f'] for h in C2_HP[c['hp']['slope']]))
    nr = c['nr']['fft']
    if FX_NR[nr]: b += ['afftdn=nr=%s:nf=%s:tn=1' % FX_NR[nr] + FX_LAG_CUT, 'highshelf=f=12000:g=%s' % _g(FX_NR_HF[nr])]
    if c['comp']['on']: b.append(comp_s(c['comp']))
    b.append('volume=%.3fdB' % bus_g)
    if not fast: b += ['aresample=192000', 'alimiter=limit=%s:level=false:latency=1' % _lin6(c['out']['ceil'] - BUS_TP_PAD), 'aresample=48000']
    return b


def _mon_bus(comp, bus_g):
    """監視器用的總線：拿掉降噪延遲的 atrim（mpv seek 會卡，同 mon_split）→ (字串, 延遲秒)。舊格式延遲 0、字串不變。"""
    return mon_split(','.join(talk_bus_f(comp, float(bus_g or 0) + 0.0)))


MON_LAG_RE = re.compile(r',?atrim=start=([0-9.]+),asetpts=PTS-STARTPTS')


def mon_split(chain):
    """輸出鏈 → (監視器鏈, 延遲秒)：去噪／匹配 FIR 的固定延遲，輸出用「切掉開頭＋時間戳歸零」（atrim＋PTS-STARTPTS，ffmpeg 從 0 開始才對）；
    mpv 每次 seek 都重建 lavfi 圖，歸零＝播放位置跳回 0、seek 卡死（intaud2 實測 5 秒逾時）→ 監視器拿掉這段、回報延遲，由 talk_mon_graph 各軌補齊後在總線一次挪回。"""
    lag = sum(float(x) for x in MON_LAG_RE.findall(chain))
    return MON_LAG_RE.sub('', chain), lag


def _mon_b(tracks, comp, lab=None):
    """監視器「多軌」那一邊（talk_mon_graph 與 talk_mon_dual 共用）：回 (fc 列表＝到加總 [s] 為止, 延遲秒 L)。lab(音軌id)＝該音軌在圖裡的標籤（預設 [aidN]）。"""
    lab = lab or (lambda i: '[aid%d]' % i)
    fc, tl, lags, body = [], [], [], []
    for i, t in enumerate(tracks):
        fc.append('%s%s,%s%s[r%d]' % (lab(t['id']), talk_pre(t.get('ch')), TALK_FMT, ',' + CAL_INV if t.get('inv') else '', i)); cur = 'r%d' % i
        if t.get('env') is not None:
            fc.append('%s%s[e%d];[%s][e%d]amultiply[m%d]' % (lab(t['env']), TALK_FMT, i, cur, i, i)); cur = 'm%d' % i
        sp = [mon_split(x) for x in talk_track_f(t.get('fx'), float(t.get('g') or 0) + float(t.get('trim') or 0) + 0.0)]   # +0.0：-0.0 → 0.0（JS toFixed 不印負號）
        lags.append(sum(l for _, l in sp) - int(t.get('delay') or 0) / 48000.0); body.append(([c for c, _ in sp if c], cur, t.get('mute')))   # S1：校正的延遲併進同一套（往後挪＝比別人少欠）
    L = max([0.0] + lags)                                              # amix 不看時間戳、照樣本順序加 → 延遲短的軌先補 adelay 到一樣長，總線再一次往前挪 L
    for i, ((f, cur, mute), lag) in enumerate(zip(body, lags)):
        n = int(round((L - lag) * 48000))
        f = f + (['adelay=delays=%dS:all=1' % n] if n > 0 else []) + (['volume=0'] if mute else [])
        fc.append('[%s]%s[t%d]' % (cur, ','.join(f), i)); tl.append('[t%d]' % i)
    fc.append('%samix=inputs=%d:normalize=0:duration=longest[s]' % (''.join(tl), len(tl)) if len(tl) > 1 else '%sanull[s]' % tl[0])
    return fc, L


def talk_mon_graph(tracks, bus_g, comp=1):
    """訪談監視器（mpv lavfi-complex）的處理後聲音圖＝talk_graph 同一套公式，輸入換成 mpv 音軌標籤 [aidN]。
    tracks＝[{id（mpv 音軌 id）, env（gate 包絡音軌 id 或 None）, ch（聲道或 None）, fx, g（每軌增益 dB）, mute}]；輸出 [ao]（立體聲兩邊相同）。
    desktop/tlshared.js AUDFX.talkMon 逐字相同（tests/test_audio_fx.py 對拍）。"""
    fc, L = _mon_b(tracks, comp)
    bs, bl = _mon_bus(comp, bus_g); L += bl                            # W4：總線降噪的延遲併進同一次挪回
    fc.append('[s]%s,%span=stereo|c0=c0|c1=c0[ao]' % (bs, ('asetpts=PTS-%s/TB,' % _num(L, 6)) if L > 0 else ''))
    return ';'.join(fc)


def talk_mon_dual(atracks, tracks, bus_g, comp=1):
    """S0 切換鈕（多軌混音評估 §2.1 做法丙）：一張圖同時算「主混音」（A，跟 audioGraphA 同一套：每條音軌 volume v 再 amix）與「多軌」（B，talk_mon_graph 同一套），
    各佔立體聲兩個聲道合成 4 聲道 [ao]（0,1＝A；2,3＝B）；聽哪邊由後面 mpv af 的 talk_mon_sw 決定（只換 pan 係數，圖不重建、不 loadfile）。
    atracks＝[{id, ch, v(0/1)}]（D.audio 全部）；tracks 同 talk_mon_graph。
    時間對齊：B 的去噪／匹配延遲 L 在 B 這邊「實體切掉」（atrim=start_sample：數樣本、不看時間戳）再把時間戳挪回 L；A 完全不動。
    （不能像單邊圖那樣只挪時間戳：amerge 照時間戳配對，A 補 adelay 會讓 mpv 多墊靜音，實測兩邊都錯開 34 ms。）desktop/tlshared.js AUDFX.talkMonDual 逐字相同。"""
    both = sorted({t['id'] for t in atracks} & {t['id'] for t in tracks})
    fc = ['[aid%d]asplit=2[xa%d][xb%d]' % (i, i, i) for i in both]
    labB = lambda i: '[xb%d]' % i if i in both else '[aid%d]' % i
    bf, L = _mon_b(tracks, comp, labB); fc += bf
    bs, bl = _mon_bus(comp, bus_g); L += bl
    n = int(round(L * 48000))
    fc.append('[s]%s,pan=stereo|c0=c0|c1=c0%s,aformat=sample_fmts=fltp:channel_layouts=stereo[bs]' % (bs, (',atrim=start_sample=%d,asetpts=PTS-%s/TB' % (n, _num(L, 6))) if n > 0 else ''))   # amerge 兩個輸入都要釘死格式與聲道排法（不然 mpv 協商不出來）
    labA = lambda i: '[xa%d]' % i if i in both else '[aid%d]' % i
    pan = lambda a: 'pan=stereo|c0=c%d|c1=c%d,' % (a['ch'] | 0, a['ch'] | 0) if a.get('ch') is not None else ''
    N = len(atracks)
    for i, a in enumerate(atracks): fc.append('%s%svolume=%d[a%d]' % (labA(a['id']), pan(a), 1 if a.get('v') else 0, i))
    fc.append(('%samix=inputs=%d:normalize=0:dropout_transition=0[aa]' % (''.join('[a%d]' % i for i in range(N)), N)) if N > 1 else '[a0]anull[aa]')
    fc.append('[aa]aformat=sample_fmts=fltp:channel_layouts=stereo,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[as]')
    fc.append('[as][bs]amerge=inputs=2,channelmap=map=0|1|2|3:channel_layout=quad[ao]')
    return ';'.join(fc)


def _sw(v):
    return '%.5f' % v


def talk_mon_align(a_i, b_i):
    """等響度（只管監視器、只在比較時）：把大聲的那邊壓到跟小聲的一樣。a_i／b_i＝兩邊整集響度 LUFS（None＝量不到＝不對齊）→ (A 增益 dB, B 增益 dB)。"""
    if a_i is None or b_i is None: return 0.0, 0.0
    d = round(float(b_i) - float(a_i), 2)
    return (0.0, -d) if d > 0 else (d, 0.0)


def talk_mon_sw(side, a_db=0.0, b_db=0.0):
    """切換用的 mpv af（lavfi 包一層；接在 talk_mon_dual 的 4 聲道後面）：side 'a'＝聽主混音、'b'＝聽多軌；a_db／b_db＝等響度增益。標籤 @tms 同標籤原地換（同短片 @ksm）。"""
    ga = 10 ** (float(a_db) / 20) if side == 'a' else 0.0
    gb = 10 ** (float(b_db) / 20) if side == 'b' else 0.0
    return 'lavfi=[pan=stereo|c0=%s*c0+%s*c2|c1=%s*c1+%s*c3]' % (_sw(ga), _sw(gb), _sw(ga), _sw(gb))


def _fx_nomatch(fx):
    if not isinstance(fx, dict): return fx
    return {k: v for k, v in fx.items() if k not in ('match', 'eq')}


def talk_graph(rows, envs, gains, bus_g, comp=1, *, ch=2, ss=None, t=None, total=None, stems=0, only=None, nomatch=False, tail='', fast=False):
    """組 ffmpeg 輸入與 filter_complex。gains[i]＝每軌增益 dB（None＝量測用：不加增益、不限幅）；bus_g＝總線增益 dB（None＝只到加總，量每軌用）。
    only＝只做這一軌（量每軌響度）；stems＝多輸出每軌處理後（總線前）；回 (inputs, filter, 輸出標籤清單)。主輸出標籤 [aout]。"""
    import common
    ins, fc, k, outs = [], [], 0, []
    idx = [only] if only is not None else range(len(rows))
    tl = []
    for i in idx:
        n, a, fx, _ = rows[i]
        ins += (['-ss', '%.3f' % ss] if ss else []) + (['-t', '%.3f' % t] if t else []) + ['-i', a['file']]; src = k; k += 1   # 同 common._am_in，但多輸入時 stream 在圖裡選（-map 是輸出選項）
        cal = a.get('cal') or {}
        fc.append('[%d:a:%d]%s,%s%s[r%d]' % (src, int(a.get('stream') or 0), talk_pre(a.get('channel')), TALK_FMT, ',' + CAL_INV if cal.get('inv') else '', i)); cur = 'r%d' % i
        if envs and envs[i]:
            ins += ['-f', 'f32le', '-ar', '1000', '-ac', '1'] + (['-ss', '%.3f' % ss] if ss else []) + (['-t', '%.3f' % t] if t else []) + ['-i', envs[i]]
            fc.append('[%d:a]%s[e%d];[%s][e%d]amultiply[m%d]' % (k, TALK_FMT, i, cur, i, i)); k += 1; cur = 'm%d' % i
        tail_ = talk_track_f(_fx_nomatch(fx) if nomatch else fx, gains[i] + float(cal.get('trim') or 0) if gains is not None else None) + cal_shift(cal)   # intaud2：監視器 talk_mon_graph 同一個函式；S1：±6 dB 疊在自動拉平上、延遲放最後（gate 照原始時間乘完才挪）
        fc.append('[%s]%s[t%d]' % (cur, ','.join(tail_) or 'anull', i)); tl.append('t%d' % i)
    if stems:
        for i in idx:
            fc.append('[t%d]asplit=2[u%d][st%d]' % (i, i, i)); tl[tl.index('t%d' % i)] = 'u%d' % i; outs.append('st%d' % i)
    fc.append(('%samix=inputs=%d:normalize=0:duration=longest[s]' % (''.join('[%s]' % x for x in tl), len(tl))) if len(tl) > 1 else '[%s]anull[s]' % tl[0])
    if bus_g is None:
        fc.append('[s]anull' + (',' + tail if tail else '') + '[aout]')
        return ins, ';'.join(fc), outs
    b = talk_bus_f(comp, bus_g, fast)   # fast＝只量整合響度（超取樣限幅幾乎不動整合響度，省 60% 時間）
    if ch == 2: b.append('pan=stereo|c0=c0|c1=c0')
    if total: b.append('apad,atrim=end_sample=%d' % int(round(total * 48000)))
    if tail: b.append(tail)
    fc.append('[s]%s[aout]' % ','.join(b))
    return ins, ';'.join(fc), outs


def _ebur_g(ff, ins, fc):
    """只量整合響度（ebur128 不開真峰值：peak=true 要再超取樣一次，量測遍省一半時間）。回 LUFS 或 None。"""
    r = subprocess.run([ff, '-hide_banner', '-nostats', '-y'] + ins + ['-filter_complex', fc + ';[aout]ebur128[mo]', '-map', '[mo]', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    m = re.search(r'I:\s+(-?[\d.]+) LUFS', (r.stderr or '').split('Summary:')[-1])
    v = float(m.group(1)) if m else None
    return v if v is not None and v > -69 else None


def talk_sig(spec, rows, gate, comp):
    import common
    return 'talk|v%d|comp=%s|gate=%s|' % (TALK_VER, json.dumps(comp, sort_keys=True) if isinstance(comp, dict) else '%d' % comp, gate.get('on')) + '|'.join('%s#%s#%s#%s' % (common.file_sig(a['file']), a.get('channel'), a.get('stream'), json.dumps(fx_store(fx), sort_keys=True)) + ('#' + json.dumps(a['cal'], sort_keys=True) if a.get('cal') else '') for _, a, fx, _ in rows)


def talk_analyze(spec, proj, ff=None, progress=print):
    """算每軌增益、總線增益，產主檔 talk/main_proc.wav（立體聲兩邊相同、-14 LUFS、真峰值 ≤ -1）＋量最終檔。簽章沒變就沿用。
    回 state dict（也寫 暫存/aud3/state.json）：{ok, mode, rows:[{name, gain_db, track_i}], gate:{on,auto,dominance}, bus_db, file, final:{integrated,lra,true_peak}}。"""
    import common, time
    from concurrent.futures import ThreadPoolExecutor
    ff = ff or common.load_tools()['ffmpeg']; t0 = time.time()
    rows, mode = talk_rows(spec, proj, ff)
    if not rows: return {'ok': False, 'errors': ['沒有可處理的聲音：先在時間軸放講話者的收音或主混音']}
    bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}; comp = bus_fx(bus)   # W4：總線 v:2＝明確數值；舊格式＝壓縮格整數
    progress('▸ 跨軌主導 gate（%d 軌）' % len(rows))
    gate = talk_gate(ff, rows, proj, bus.get('gate'))
    sig = talk_sig(spec, rows, gate, comp)
    talk_main_lufs(spec, proj, ff)   # S0：主混音整集響度（切換鈕等響度；依檔案簽章快取）
    out = os.path.join(proj, 'talk', 'main_proc.wav'); sj = os.path.join(_talk_dir(proj), 'state.json')
    have = common.made_file(out, sig)
    if have and os.path.exists(sj):
        st = common.load_json(sj)
        if st.get('sig') == sig: st['cached'] = True; st['file'] = have; return st
    total = max(_dur_s(ff, a) for _, a, _, _ in rows)
    progress('▸ 每軌響度')
    def tr(i):
        ins, fc, _ = talk_graph(rows, gate['env'], None, None, only=i)
        return _ebur_g(ff, ins, fc)
    with ThreadPoolExecutor(max_workers=min(4, len(rows))) as ex: ti = list(ex.map(tr, range(len(rows))))
    gains = [round(min(MAX_NORM_GAIN, max(-MAX_NORM_GAIN, fx2_out(rows[i][2])[0] - v)), 2) if v is not None else 0.0 for i, v in enumerate(ti)]   # W1：每軌響度目標照 out.lufs（舊格式＝TALK_TRACK_LUFS）
    progress('▸ 總線響度')
    ins, fc, _ = talk_graph(rows, gate['env'], gains, 0.0, comp, ch=2, total=total, fast=True)
    r = _ebur_g(ff, ins, fc)
    if r is None: return {'ok': False, 'errors': ['量不到響度（可能整段都是靜音）']}
    G = round(TALK_LUFS - r, 2); fin = None
    os.makedirs(os.path.dirname(out), exist_ok=True)
    for k in range(3):
        progress('▸ 產生處理後的整集聲音' + ('（修正 %d）' % k if k else ''))
        ins, fc, _ = talk_graph(rows, gate['env'], gains, G, comp, ch=2, total=total)
        tmp = out + '.tmp.wav'
        rr = subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', '[aout]', '-c:a', 'pcm_s24le', tmp], capture_output=True, text=True, encoding='utf-8', errors='replace')
        if rr.returncode: return {'ok': False, 'errors': ['ffmpeg：' + ((rr.stderr or '').strip().splitlines() or ['失敗'])[-1][:300]]}
        fin = _ebur_full(ff, [], {'inputs': ['-i', tmp], 'filter': '[0:a]anull[aout]'})
        if not fin or abs(fin['integrated'] - TALK_LUFS) <= 0.2: break
        G = round(G + TALK_LUFS - fin['integrated'], 2)
    out = common.put_file(tmp, out, sig)
    st = {'ok': True, 'sig': sig, 'mode': mode, 'file': out, 'total_s': round(total, 3), 'bus_db': G, 'comp': comp,
          'rows': [dict({'name': n, 'speaker': si, 'track_i': ti[i], 'gain_db': gains[i], 'fx': fx_store(fx)}, **({'cal': a['cal']} if a.get('cal') else {})) for i, (n, a, fx, si) in enumerate(rows)],
          'gate': {'on': gate['on'], 'auto': gate.get('auto', True), 'dominance': gate['dominance']},
          'final': {k_: (round(fin[k_], 2) if fin and fin.get(k_) is not None else None) for k_ in ('integrated', 'lra', 'true_peak')},
          'took_s': round(time.time() - t0, 1)}
    st['pass'] = talk_pass(st['final'])
    common.save_json(sj, st, ensure_ascii=False, indent=1)
    return st


def talk_pass(m, lufs=TALK_LUFS):
    """驗收（R8／R13）：響度 ±0.3、真峰值 ≤ -1、LRA 5.5～7.5（LRA 只標黃不算失敗）。"""
    i, tp, l = (m or {}).get('integrated'), (m or {}).get('true_peak'), (m or {}).get('lra')
    return {'i': i is not None and abs(i - lufs) <= 0.3, 'tp': tp is not None and tp <= TALK_TP, 'lra': l is not None and TALK_LRA[0] <= l <= TALK_LRA[1]}


def talk_master(spec, proj, ff=None):
    """訪談 MP4 輸出用（export_mp4 build_audio）：audio.bus.on 時回處理後整集聲音路徑（錄音機時間、立體聲）；否則 ''（＝照舊用主混音）。"""
    if not bus_on(spec): return ''
    st = talk_analyze(spec, proj, ff, progress=lambda m: print(m, flush=True))
    if st.get('ok'): return st.get('file', '')
    print('⚠ 聲音處理沒套上，輸出改用原始主混音（%s）' % '；'.join(str(e) for e in (st.get('errors') or ['原因不明']))[:200], flush=True)   # rev1201 Y1：以前默默退回，輸出視窗讀不到
    return ''


def _talk_af(a, fx, nomatch=True):
    """分析用的單軌濾鏡（-af 一條鏈；不含 gate：獨講格 gate≈1）。"""
    pre = ['pan=mono|c0=c%d' % int(a['channel'])] if a.get('channel') is not None else ['aformat=channel_layouts=mono']
    c = fx_chain(_fx_nomatch(fx) if nomatch else {k: v for k, v in (fx or {}).items() if k != 'eq'})
    return ','.join(pre + ([c] if c else []))


def _tin(a):
    return ['-i', a['file'], '-map', '0:a:%d' % int(a.get('stream') or 0)]


def mt_solve(ff, in_args, af_of, fx, sel, tdb, rdb, ref, same):
    """目標頻段 tdb（壓縮後、不含匹配）與參考 rdb → 曲線；套上再量一次（af_of(套了匹配的 fx)＝分析濾鏡），護欄動過就修曲線重量（最多 3 輪）。
    訪談（talk_match）與短片（reel_match）共用。回 (match dict, 各頻段差 report, 護欄動過的頻段)。"""
    m = {'k': 'ref', 'curve': mt_curve(tdb, rdb), 'same': same, 'ref': ref}
    fx2 = dict(fx or {}, match=m)                                              # 匹配是相對於這一軌現在的設定（人聲優化開或關）量的
    t2, bp2, _ = mt_frames(ff, in_args, af_of(fx2)); k2 = min(len(t2), len(sel))
    a2 = mt_db(bp2[:k2], sel[:k2])
    rep = mt_report(a2, rdb); hits = []
    for _ in range(3):                                                          # 護欄動過＝套上修過的曲線再量（最多 3 輪；驗收數字用最後一次）
        cur2, hit = mt_guard(m['curve'], [x - y for x, y in zip(a2, rdb)])
        if not hit or cur2 == m['curve']: break
        hits = sorted(set(hits + hit)); m['curve'] = cur2; fx2 = dict(fx2, match=m)
        t3, bp3, _ = mt_frames(ff, in_args, af_of(fx2)); k3 = min(len(t3), len(sel)); a2 = mt_db(bp3[:k3], sel[:k3]); rep = mt_report(a2, rdb)
    return m, rep, hits


def talk_match(spec, proj, ref, ff=None, progress=print):
    """參考檔匹配（R3／R5／R6／R7／R10）：每一軌（壓縮後、不含匹配）只取獨講格，跟參考比 1/3 八度長期頻譜 → 曲線 → 套上再量一次修護欄。
    同集（mt_same）＝參考在對齊後的同一批獨講窗；不同集＝參考所有有聲格（目標音色）。回 {ok, same, rows:[{name, match, report, guard}]}（不寫檔）。"""
    import numpy as np, common
    ff = ff or common.load_tools()['ffmpeg']
    if not ref or not os.path.exists(ref): return {'ok': False, 'errors': ['找不到參考檔']}
    rows, mode = talk_rows(spec, proj, ff)
    if not rows: return {'ok': False, 'errors': ['沒有可處理的聲音']}
    progress('▸ 讀參考檔')
    c = dict(common.AM); rt, rbp, rpw = mt_frames(ff, ['-i', ref, '-map', '0:a:0'], 'aformat=channel_layouts=mono')
    if not len(rt): return {'ok': False, 'errors': ['參考檔讀不到聲音']}
    gate = talk_gate(ff, rows, proj, True) if len(rows) > 1 else {'own': None}
    env_r = 10 * np.log10(common._am_levels(ff, {'file': ref}, None, c) + 1e-12)
    if len(rows) > 1:
        Ps = [common._am_levels(ff, a, None, c) for _, a, _, _ in rows]; F = max(len(p) for p in Ps); P = np.zeros(F)
        for p in Ps: P[:len(p)] += p
    else: P = common._am_levels(ff, rows[0][1], None, c)
    sm = mt_same(10 * np.log10(P + 1e-12), env_r)
    progress('▸ 判斷參考：%s（相關 %.2f／對照 %.2f）' % ('同一集' if sm['same'] else '不同集', sm['corr'], sm['ctrl']))
    out = []
    for i, (n, a, fx, si) in enumerate(rows):
        progress('▸ 匹配 %s' % (n or '主混音'))
        t, bp, pw = mt_frames(ff, _tin(a), _talk_af(a, fx))
        sel = mt_cells(gate['own'][i], t) if gate.get('own') is not None else None
        sel = (sel & mt_active(pw)) if sel is not None else mt_active(pw)
        if sel.sum() < 20: out.append({'name': n, 'error': '獨講的段落太少（%d 格），不匹配' % int(sel.sum())}); continue
        if sm['same']:                                                          # 同集：只用落在參考時間範圍內的獨講格，參考取對齊後同一批時間
            sel = sel & (t + sm['lag_s'] >= rt[0]) & (t + sm['lag_s'] <= rt[-1])
            if sel.sum() < 20: out.append({'name': n, 'error': '參考檔裡這個人講的段落太少，不匹配'}); continue
            j = np.clip(np.searchsorted(rt, t[sel] + sm['lag_s']), 0, len(rt) - 1); rsel = np.zeros(len(rt), bool); rsel[j] = True
        else: rsel = mt_active(rpw)
        tdb, rdb = mt_db(bp, sel), mt_db(rbp, rsel)
        m, rep, hit = mt_solve(ff, _tin(a), lambda f2: _talk_af(a, f2, nomatch=False), fx, sel, tdb, rdb, ref, sm['same'])
        out.append({'name': n, 'speaker': si, 'match': mt_clean(m), 'report': rep, 'guard': hit, 'frames': int(sel.sum())})
    return {'ok': True, 'same': sm, 'mode': mode, 'rows': out}


REEL_MT_MIN = 10                                       # 短片片段短（常 2～4 秒）：至少 10 格（≈1.7 秒）有聲才分析；訪談獨講格要 20 格


def reel_match(file, ref, in_s=0.0, out_s=None, fx=None, ff=None, shift=0.0):
    """短片（片段／旁白）的參考檔匹配：這一段聲音（現在的人聲優化鏈、不含匹配／EQ＝壓縮後）只取有聲格，跟參考的有聲格比 1/3 八度長期頻譜（不同集做法）→ 曲線 → 套上再量一次修護欄。
    file＋[in_s, out_s]（素材秒；shift＝主混音相對素材的偏移，同 eq 抽屜）。回 {ok, match, report, guard, frames}（不寫檔）；match＝可直接放進 audio_fx.match。"""
    import common
    ff = ff or common.load_tools()['ffmpeg']
    if not file or not os.path.isfile(file): return {'ok': False, 'errors': ['找不到這段的聲音檔']}
    if not ref or not os.path.isfile(ref): return {'ok': False, 'errors': ['找不到參考檔']}
    a = max(0.0, float(in_s or 0) - float(shift or 0)); ia = ['-ss', '%.3f' % a] + (['-t', '%.3f' % max(0.1, float(out_s) - float(in_s or 0))] if out_s else []) + ['-i', file, '-map', '0:a:0']
    rt, rbp, rpw = mt_frames(ff, ['-i', ref, '-map', '0:a:0'], 'aformat=channel_layouts=mono')
    if not len(rt): return {'ok': False, 'errors': ['參考檔讀不到聲音']}
    af0 = ','.join(v for v in ('aformat=channel_layouts=mono', fx_chain(_fx_nomatch(fx))) if v)
    t, bp, pw = mt_frames(ff, ia, af0); sel = mt_active(pw)
    if sel.sum() < REEL_MT_MIN: return {'ok': False, 'errors': ['這一段有聲的部分太少（%d 格，至少 %d 格≈%.1f 秒），不匹配' % (int(sel.sum()), REEL_MT_MIN, REEL_MT_MIN * MT_NFFT / 48000.0)]}
    rsel = mt_active(rpw)
    if rsel.sum() < 20: return {'ok': False, 'errors': ['參考檔有聲的部分太少，不匹配']}
    pre = 'aformat=channel_layouts=mono'
    def af_of(f2):
        c = fx_chain({k: v for k, v in (f2 or {}).items() if k != 'eq'}); return ','.join(v for v in (pre, c) if v)
    m, rep, hit = mt_solve(ff, ia, af_of, fx, sel, mt_db(bp, sel), mt_db(rbp, rsel), ref, False)
    return {'ok': True, 'match': mt_clean(m), 'report': rep, 'guard': hit, 'frames': int(sel.sum())}


def talk_ab_window(own, act, total, win=60.0, step=5.0, cell=0.02):
    """R15：60 秒代表段——每人都講到（取各人自己講的秒數最小值最大）、其次交接最多；單軌＝有聲最多。回起點秒。"""
    import numpy as np
    if total <= win: return 0.0
    W, S = int(win / cell), int(step / cell); best, bt = None, 0.0
    if own is not None and len(own) > 1:
        dom = np.where(own.any(0), own.argmax(0), -1)
        for s0 in range(0, max(1, own.shape[1] - W), S):
            o = own[:, s0:s0 + W]; d = dom[s0:s0 + W]; d = d[d >= 0]
            sc = (round(o.sum(1).min() * cell, 0), int((np.diff(d) != 0).sum()) if len(d) > 1 else 0)
            if best is None or sc > best: best, bt = sc, s0 * cell
        return round(bt, 2)
    if act is not None and len(act):
        cs = np.r_[0, np.cumsum(act.astype(int))]; v = cs[W:] - cs[:-W]; return round(int(np.argmax(v[::S])) * S * cell, 2)
    return 0.0


def talk_ab(spec, proj, ff=None, progress=print, t0=None):
    """60 秒 A/B：A＝原本的主混音（音量拉到跟 B 一樣大，只比音色）、B＝處理後（同 talk_analyze 的增益）。回 {ok, t0, a, b, a_i, b_i}。"""
    import numpy as np, common
    ff = ff or common.load_tools()['ffmpeg']
    st = talk_analyze(spec, proj, ff, progress)
    if not st.get('ok'): return st
    rows, _ = talk_rows(spec, proj, ff); bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}
    gate = talk_gate(ff, rows, proj, bus.get('gate'))
    if t0 is None:
        own = gate.get('own')
        if own is None:
            c = dict(common.AM); P = common._am_levels(ff, rows[0][1], None, c); act = P > np.percentile(P[P > 0], 10) * 10 ** 0.8 if (P > 0).any() else None
        else: act = None
        t0 = talk_ab_window(own, act, st['total_s'])
    d = _talk_dir(proj); fb, fa = os.path.join(d, 'ab_b.wav'), os.path.join(d, 'ab_a.wav')
    dur = min(60.0, st['total_s'])
    progress('▸ A/B 60 秒（從 %s 開始）' % common._mmss(t0))
    ins, fc, _ = talk_graph(rows, gate['env'], [r['gain_db'] for r in st['rows']], st['bus_db'], st['comp'], ch=2, ss=t0, t=dur + 0.2, total=dur)
    r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', '[aout]', '-c:a', 'pcm_s16le', fb], capture_output=True, text=True)
    if r.returncode: return {'ok': False, 'errors': ['A/B 失敗：' + (r.stderr or '')[-200:]]}
    main = common.main_audio_src(spec) and common.main_audio(spec, proj, ff)
    bi = _ebur_g(ff, ['-i', fb], '[0:a]anull[aout]')
    if main and os.path.exists(main): ains, afc = ['-ss', '%.3f' % t0, '-t', '%.3f' % dur, '-i', main], '[0:a]aformat=channel_layouts=stereo[aout]'
    else:                                                                       # 沒有主混音（每人一支麥、沒開自動混音）：A＝各軌原樣相加
        ains, afc, _ = talk_graph(rows, None, None, None, ss=t0, t=dur, tail='pan=stereo|c0=c0|c1=c0')
    ai = _ebur_g(ff, ains, afc)
    g = (bi - ai) if (ai is not None and bi is not None) else 0.0
    r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + ains + ['-filter_complex', afc + ';[aout]volume=%.2fdB,alimiter=limit=%s:level=false:latency=1[ab]' % (g, FX_LIMIT), '-map', '[ab]', '-t', '%.3f' % dur, '-c:a', 'pcm_s16le', fa], capture_output=True, text=True)
    return {'ok': True, 't0': t0, 'dur': dur, 'a': fa if r.returncode == 0 else None, 'b': fb, 'a_i': ai, 'b_i': bi, 'a_gain': round(g, 2)}


def talk_export(spec, proj, target='-14', fmt='wav', stems=False, ff=None, progress=print):
    """聲音輸出（獨立於影片）：整集混音（-14／-16 立體聲、-19 單聲道；WAV 或 MP3）、每人分軌（處理後、總線前）、驗收報告 md＋json。
    都從主檔（-14 立體聲）純增益／取單聲道推出來，再量最終檔（R11）。回 {ok, files:[…], report:{…}}。"""
    import numpy as np, common, datetime
    ff = ff or common.load_tools()['ffmpeg']
    if target not in TALK_TARGETS: return {'ok': False, 'errors': ['不支援的響度 %s' % target]}
    st = talk_analyze(spec, proj, ff, progress)
    if not st.get('ok'): return st
    lufs, ch = TALK_TARGETS[target]
    name = os.path.basename(os.path.normpath(proj)).split('_', 1)[-1] or 'audio'
    ex = os.path.join(proj, 'exports'); os.makedirs(ex, exist_ok=True)
    base = os.path.join(ex, '%s_聲音_%sLUFS%s' % (name, target, '_單聲道' if ch == 1 else ''))
    g = lufs - TALK_LUFS + (3.0103 if ch == 1 else 0.0)                     # 單聲道取一邊＝量起來小 3 dB（R11）→ 補回
    af = ('pan=mono|c0=c0,' if ch == 1 else '') + 'volume=%.3fdB' % g + (',alimiter=limit=%s:level=false:latency=1' % TALK_LIMIT if g > 0 else '')
    enc = ['-c:a', 'libmp3lame', '-b:a', '192k'] if fmt == 'mp3' else ['-c:a', 'pcm_s24le']
    out = base + ('.mp3' if fmt == 'mp3' else '.wav'); files = [out]
    progress('▸ 輸出 %s' % os.path.basename(out))
    r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-i', st['file'], '-af', af] + enc + [out], capture_output=True, text=True)
    if r.returncode: return {'ok': False, 'errors': ['輸出失敗：' + (r.stderr or '')[-200:]]}
    fin = _ebur_full(ff, [], {'inputs': ['-i', out], 'filter': '[0:a]anull[aout]'}) or {}
    if stems:
        rows, _ = talk_rows(spec, proj, ff); bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}; gate = talk_gate(ff, rows, proj, bus.get('gate'))
        ins, fc, outs = talk_graph(rows, gate['env'], [x['gain_db'] for x in st['rows']], st['bus_db'], st['comp'], ch=2, total=st['total_s'], stems=1)
        maps = []
        for i, lab in enumerate(outs):
            f = '%s_分軌_%s.wav' % (base, re.sub(r'[\\/:*?"<>|\s]+', '_', rows[i][0] or str(i + 1))); files.append(f); maps += ['-map', '[%s]' % lab, '-c:a', 'pcm_s24le', f]
        progress('▸ 輸出每人分軌（%d 軌）' % len(outs))
        r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + ins + ['-filter_complex', fc] + maps + ['-map', '[aout]', '-f', 'null', '-'], capture_output=True, text=True)
        if r.returncode: return {'ok': False, 'errors': ['分軌輸出失敗：' + (r.stderr or '')[-200:]]}
    rep = {'made': datetime.datetime.now().isoformat(timespec='seconds'), 'target': lufs, 'channels': ch, 'file': os.path.basename(out),
           'final': {k: (round(fin[k], 2) if fin.get(k) is not None else None) for k in ('integrated', 'lra', 'true_peak')},
           'tracks': st['rows'], 'gate': st['gate'], 'bus_db': st['bus_db']}
    rep['pass'] = talk_pass(rep['final'], lufs)
    ref = (bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('ref')
    if ref and os.path.exists(ref):                                             # 與參考各頻段差（R13：±2 dB）
        t, bp, pw = mt_frames(ff, ['-i', st['file'], '-map', '0:a:0'], 'pan=mono|c0=c0'); rt, rbp, rpw = mt_frames(ff, ['-i', ref, '-map', '0:a:0'], 'aformat=channel_layouts=mono')
        rep['vs_ref'] = mt_report(mt_db(bp, mt_active(pw)), mt_db(rbp, mt_active(rpw))); rep['vs_ref']['ref'] = os.path.basename(ref)
    jf = base + '_驗收.json'; common.save_json(jf, rep, ensure_ascii=False, indent=1); files.append(jf)
    md = ['# 聲音驗收：%s' % os.path.basename(out), '', '| 項目 | 數值 | 目標 | 結果 |', '|---|---|---|---|',
          '| 整體響度 | %s LUFS | %.0f ±0.3 | %s |' % (rep['final']['integrated'], lufs, '✅' if rep['pass']['i'] else '❌'),
          '| 真峰值 | %s dBTP | ≤ %.0f | %s |' % (rep['final']['true_peak'], TALK_TP, '✅' if rep['pass']['tp'] else '❌'),
          '| 起伏 LRA | %s LU | %.1f～%.1f | %s |' % (rep['final']['lra'], TALK_LRA[0], TALK_LRA[1], '✅' if rep['pass']['lra'] else '⚠'), '',
          '跨軌主導 gate：%s（主導比例 %s）' % ('開' if st['gate']['on'] else '關', st['gate']['dominance']), '']
    md += ['| 軌 | 原本響度 | 增益 |', '|---|---|---|'] + ['| %s | %s LUFS | %+.1f dB |' % (x['name'] or '主混音', x['track_i'], x['gain_db']) for x in st['rows']]
    if rep.get('vs_ref'):
        md += ['', '與參考（%s）各頻段差（處理後 − 參考；8 kHz 以上已扣掉刻意加亮的 2.5 dB）：最大 %s dB' % (rep['vs_ref']['ref'], rep['vs_ref']['max_abs']), '',
               '| Hz | ' + ' | '.join(str(f) for f, _ in rep['vs_ref']['bands']) + ' |', '|---|' + '---|' * len(rep['vs_ref']['bands']),
               '| dB | ' + ' | '.join('%+.1f' % v for _, v in rep['vs_ref']['bands']) + ' |']
    mf = base + '_驗收.md'; open(mf, 'w', encoding='utf-8').write('\n'.join(md) + '\n'); files.append(mf)
    return {'ok': True, 'files': files, 'report': rep}


# ───────── auddet（2026-12-01）聲音偵測：削波／底噪／50-60 Hz 嗡聲。只讀、只給建議，不改聲音 ─────────
DET_VER = 1
DET_SR = 48000
DET_CLIP_T = 0.999          # 取樣值 ≥ 這個＝滿刻度（16 位元的 32767/32768＝0.99997 也算）
DET_CLIP_RUN = 3            # 連續幾個滿刻度樣本才算削波（單一個峰值是正常的）
DET_MERGE_S = 0.1           # 相距不到 0.1 秒的併成一處
DET_NOISE = (-50.0, -40.0)  # 靜音段 RMS：高於前者 warn、高於後者 bad（dBFS）
DET_NA_SPREAD = 8.0         # 最吵與最安靜差不到這麼多＝沒有靜音段可量（全程在講話），不下判斷
DET_HUM_MIN = 12.0          # 50／60 Hz 比周圍高出幾 dB 才算嗡聲；≥24 標 bad
DET_HUM_FLOOR = -70.0       # 嗡聲本身（峰值 dBFS）低於這個不報（聽不到）
DET_EV_MAX = 200
DET_CHUNK = DET_SR * 20     # 一塊 20 秒（整除 50 ms 與 0.5 秒的格子）


def _det_cluster(idx, gap):
    """遞增的樣本序號 → [[起, 止, 個數]…]（相距 ≤ gap 併起來）。"""
    import numpy as np
    if len(idx) == 0: return []
    cut = np.nonzero(np.diff(idx) > gap)[0]
    s = np.concatenate(([0], cut + 1)); e = np.concatenate((cut, [len(idx) - 1]))
    return [[int(idx[a]), int(idx[b]), int(b - a + 1)] for a, b in zip(s, e)]


def _det_tp_coefs():
    """4 倍超取樣（BS.1770 真峰值）的三組內插係數：y[4m+p] = Σ_j x[m+j]·sinc(p/4−j)·kaiser((j−p/4)/8)，j＝−8…8。"""
    import numpy as np
    j = np.arange(-8, 9); out = []
    for p in (1, 2, 3):
        u = (j - p / 4.0) / 8.0; w = np.i0(8.0 * np.sqrt(np.clip(1 - u * u, 0, None))) / np.i0(8.0)
        out.append((np.sinc(p / 4.0 - j) * w)[::-1])
    return out


def _det_read(ff, a, ss, t, err):
    """ffmpeg 解成單聲道 48 kHz float32，每塊 20 秒丟出來（長檔不吃記憶體）。err＝list，收 ffmpeg 的錯誤訊息。"""
    import numpy as np
    cmd = [ff, '-nostdin', '-v', 'error'] + (['-ss', '%.3f' % ss] if ss else []) + (['-t', '%.3f' % t] if t else []) + ['-i', a['file'], '-map', '0:a:%d' % int(a.get('stream') or 0)]
    cmd += (['-af', 'pan=mono|c0=c%d' % int(a['channel'])] if a.get('channel') is not None else ['-ac', '1']) + ['-ar', str(DET_SR), '-f', 'f32le', 'pipe:1']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL); n = DET_CHUNK * 4
    try:
        while True:
            b = p.stdout.read(n)
            while b and len(b) < n:
                m = p.stdout.read(n - len(b))
                if not m: break
                b += m
            if not b: break
            yield np.frombuffer(b[:len(b) // 4 * 4], dtype='<f4').astype(np.float64)
            if len(b) < n: break
    finally:
        p.stdout.close(); err.append(p.stderr.read().decode('utf-8', 'replace').strip()[-300:]); p.stderr.close(); p.wait()


def det_analyze(ff, a, ss=None, t=None, proj=None):
    """聲音偵測。a＝{'file','channel','stream'}；ss／t＝只看檔案的這段（回傳的時間仍是檔案時間）；proj＝給了就快取（暫存/aud_det）。
    回 {ok, dur, clip:{samples, n_events, events:[{t,d,n,k 'clip'|'over'}], tp_db}, noise:{floor_db, peak_db, spread, level 'ok'|'warn'|'bad'|'na', t}, hum:{hz 50|60|None, db, level}}。"""
    import numpy as np, common, hashlib
    f = a.get('file') or ''
    if not f or not os.path.isfile(f): return {'ok': False, 'errors': ['找不到檔案：%s' % f]}
    ss = float(ss) if ss else 0.0; t = float(t) if t and t > 0 else None
    cf = key = None
    if proj:
        key = '%s|%s|%s|%.3f|%s|v%d' % (common.file_sig(f), a.get('channel'), a.get('stream'), ss, t, DET_VER)
        cf = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud_det', hashlib.sha1(key.encode('utf-8')).hexdigest()[:16] + '.json')
        if os.path.exists(cf):
            try:
                z = common.load_json(cf)
                if z.get('sig') == key: r = z['res']; r['cached'] = True; return r
            except Exception: pass
    co = _det_tp_coefs(); win = np.hanning(24000)
    runs, over_pts, rms_l, hE, hS = [], [], [], [], []
    st_ = {'open': None, 'pos': 0, 'tp': 0.0, 'prev': np.zeros(0), 'first': True}

    def feed(x, last):
        n = len(x); ax = np.abs(x); pos = st_['pos']
        d = np.diff(np.concatenate(([0], (ax >= DET_CLIP_T).astype(np.int8), [0]))); st = np.nonzero(d == 1)[0]; en = np.nonzero(d == -1)[0]
        if st_['open'] and not (len(st) and st[0] == 0): runs.append(st_['open']); st_['open'] = None
        for s_, e_ in zip(st, en):
            g0, l_ = pos + int(s_), int(e_ - s_)
            if st_['open'] and s_ == 0: g0, l_ = st_['open'][0], st_['open'][1] + l_; st_['open'] = None
            if e_ == n and not last: st_['open'] = (g0, l_)
            else: runs.append((g0, l_))
        w = np.concatenate((st_['prev'], x)); lo = 0 if st_['first'] else 8; hi = len(w) - (0 if last else 8)   # 窗口兩端各 8 個點留給前後塊（內插要前後各 8 點）
        y = np.stack([np.abs(np.convolve(w, c, 'same')) for c in co])[:, lo:hi]
        if y.size:
            m = y.max(axis=0); st_['tp'] = max(st_['tp'], float(m.max())); k = np.nonzero(m > 1.0)[0]
            if k.size: over_pts.append(k + lo + pos - len(st_['prev']))
        if n: st_['tp'] = max(st_['tp'], float(ax.max()))
        st_['prev'] = x[-16:].copy(); st_['first'] = False
        nf = n // 2400
        if nf: rms_l.append(10 * np.log10(np.maximum(1e-12, (x[:nf * 2400].reshape(nf, 2400) ** 2).mean(axis=1))))
        nh = n // 24000   # 嗡聲：0.5 秒一格、2 Hz 解析度，只留 30～178 Hz 的功率
        if nh:
            F = x[:nh * 24000].reshape(nh, 24000); hE.append((F ** 2).mean(axis=1)); hS.append(np.abs(np.fft.rfft(F * win, axis=1)[:, 15:90]) ** 2)
        st_['pos'] = pos + n

    err, nxt = [], None
    for x in _det_read(ff, a, ss, t, err):
        if nxt is not None: feed(nxt, False)
        nxt = x
    if nxt is None or st_['pos'] + len(nxt) < 480: return {'ok': False, 'errors': ['沒有聲音可分析：%s' % ((err or [''])[-1] or f)]}
    feed(nxt, True)
    if st_['open']: runs.append(st_['open'])
    total, tp = st_['pos'], st_['tp']
    # 削波：連續 ≥3 個滿刻度樣本；真峰值（4 倍超取樣）>0 dBTP 但沒有連續滿刻度的另列 'over'
    g = int(DET_MERGE_S * DET_SR); ev = []; runs = [r for r in runs if r[1] >= DET_CLIP_RUN]; cl = []
    for s_, l_ in runs:
        if cl and s_ - cl[-1][1] <= g: cl[-1][1] = s_ + l_; cl[-1][2] += l_
        else: cl.append([s_, s_ + l_, l_])
    for s_, e_, n_ in cl: ev.append({'t': round(ss + s_ / DET_SR, 3), 'd': round((e_ - s_) / DET_SR, 3), 'n': int(n_), 'k': 'clip'})
    for s_, e_, n_ in (_det_cluster(np.concatenate(over_pts), g) if over_pts else []):
        if any(s_ <= c[1] + g and e_ >= c[0] - g for c in cl): continue
        ev.append({'t': round(ss + s_ / DET_SR, 3), 'd': round((e_ - s_) / DET_SR, 3), 'n': int(n_), 'k': 'over'})
    ev.sort(key=lambda e: e['t'])
    clip = {'samples': int(sum(r[1] for r in runs)), 'n_events': len(ev), 'events': ev[:DET_EV_MAX], 'tp_db': round(20 * float(np.log10(tp)), 2) if tp > 0 else None}
    # 底噪：50 ms 一格的 RMS，第 10 百分位＝靜音段的底噪；最吵（第 90）與它差不到 8 dB＝沒有靜音段，不判
    R = np.concatenate(rms_l) if rms_l else np.zeros(0); V = R[R > -90]
    nz = {'floor_db': None, 'peak_db': None, 'spread': None, 'level': 'na', 't': None}
    if len(V) >= 20:
        fl, pk = float(np.percentile(V, 10)), float(np.percentile(V, 90)); nz.update(floor_db=round(fl, 1), peak_db=round(pk, 1), spread=round(pk - fl, 1))
        if pk - fl >= DET_NA_SPREAD:
            nz['level'] = 'bad' if fl > DET_NOISE[1] else 'warn' if fl > DET_NOISE[0] else 'ok'
            k = min(10, len(R)); pw = np.convolve(10 ** (R / 10), np.ones(k) / k, 'valid'); nz['t'] = round(ss + int(np.argmin(pw)) * 0.05, 2)   # 最安靜的 0.5 秒
    r = {'ok': True, 'dur': round(total / DET_SR, 3), 'clip': clip, 'noise': nz, 'hum': _det_hum(hE, hS, win), 'ver': DET_VER, 'ss': ss}
    if cf:
        try: os.makedirs(os.path.dirname(cf), exist_ok=True); common.save_json(cf, {'sig': key, 'res': r}, ensure_ascii=False)
        except Exception: pass
    return r


def _det_hum(hE, hS, win):
    """50／60 Hz 嗡聲：最安靜的 30% 格平均功率譜；基頻或 2 倍頻比周圍 ±5～15 Hz 的中位數高 ≥12 dB、且本身 ≥ -70 dBFS 才報。"""
    import numpy as np
    res = {'hz': None, 'db': None, 'level': 'ok'}
    if not hE: return res
    E = np.concatenate(hE); S = np.concatenate(hS)
    if len(E) < 4: return res
    P = S[np.argsort(E)[:max(3, int(len(E) * 0.3))]].mean(axis=0); fr = 30 + 2 * np.arange(P.size); best = (0.0, None, -200.0)
    for f0 in (50, 60):
        sc, lv = -99.0, -200.0
        for h in (f0, 2 * f0):
            tone = P[np.abs(fr - h) <= 2]; bg = P[(np.abs(fr - h) <= 15) & (np.abs(fr - h) >= 5)]
            if not tone.size or not bg.size: continue
            pr = 10 * np.log10(max(1e-20, tone.max()) / max(1e-20, np.median(bg)))
            if pr > sc: sc = pr; lv = 20 * np.log10(max(1e-10, 2 * np.sqrt(tone.max()) / win.sum()))   # 峰值 dBFS（Hann 窗：正弦振幅 A → 峰值格 |X|＝A·Σw/2）
        if sc > best[0]: best = (sc, f0, lv)
    if best[1] and best[0] >= DET_HUM_MIN and best[2] >= DET_HUM_FLOOR:
        res = {'hz': best[1], 'db': round(best[0], 1), 'level': 'bad' if best[0] >= 2 * DET_HUM_MIN else 'warn'}
    return res


def det_advice(r):
    """偵測結果 → 建議鍵（UI 字串表 prev.det.adv.<鍵>／reel.det.adv.<鍵>）：clip＝降增益重錄、noise＝開去噪、hum＝開去噪＋拉高低頻。"""
    if not r or not r.get('ok'): return []
    o = []; c = r.get('clip') or {}
    if c.get('n_events') or (c.get('tp_db') is not None and c['tp_db'] > 0.05): o.append('clip')
    if (r.get('noise') or {}).get('level') in ('warn', 'bad'): o.append('noise')
    if (r.get('hum') or {}).get('hz'): o.append('hum')
    return o


def talk_detect(spec, proj, ff=None):
    """訪談〔調整 › 聲音〕：每軌（講者收音；單軌＝主混音）做偵測。回 {ok, mode, rows:[{name, speaker, det, advice}]}。結果依來源檔簽章快取。"""
    import common
    from concurrent.futures import ThreadPoolExecutor
    ff = ff or common.load_tools()['ffmpeg']
    rows, mode = talk_rows(spec, proj, ff)
    if not rows: return {'ok': False, 'errors': ['沒有可偵測的聲音']}
    with ThreadPoolExecutor(max_workers=min(2, len(rows))) as ex: ds = list(ex.map(lambda r: det_analyze(ff, r[1], proj=proj), rows))
    return {'ok': True, 'mode': mode, 'rows': [{'name': n, 'speaker': si, 'det': d, 'advice': det_advice(d)} for (n, a, fx, si), d in zip(rows, ds)]}


def talk_state(spec, proj, ff=None):
    """面板用（不做重運算）：每軌（名、處理設定）、總線設定、上次量測（簽章相同才算現在的）。"""
    import common
    ff = ff or common.load_tools()['ffmpeg']
    sps = common.get_path(spec, 'podcast.speakers', []) or []; bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}
    srcs = [(s.get('name') or '', i) for i, s in enumerate(sps) if (s.get('audio') or {}).get('file')]
    mode = 'multi' if srcs else ('single' if common.main_audio_src(spec) or common.automix_on(spec) else 'none')
    rows = [dict({'name': n, 'speaker': i, 'fx': fx_store(sps[i].get('audio_fx'))}, **({'cal': cal_clean(sps[i].get('audio_cal'))} if cal_clean(sps[i].get('audio_cal')) else {}), **({'dn': dn_row(spec, proj, sps[i], ff)} if common.dn_mode(sps[i]) else {})) for n, i in srcs] if srcs else ([{'name': '', 'speaker': None, 'fx': bus.get('fx')}] if mode == 'single' else [])
    sj = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3', 'state.json'); last = common.load_json(sj) if os.path.exists(sj) else None
    fresh = False
    if last and last.get('ok'):
        fx_now = [(r['fx'], r.get('cal')) for r in rows]; fx_then = [(r.get('fx'), r.get('cal')) for r in last.get('rows', [])]
        fresh = fx_now == fx_then and last.get('comp') == bus_fx(bus) and os.path.exists(last.get('file', ''))
    return {'ok': True, 'mode': mode, 'rows': rows, 'bus': bus, 'undo': len(_cal_undo(proj)), 'main_i': talk_main_lufs(spec, proj, ff, measure=False), 'last': last and {k: last.get(k) for k in ('final', 'pass', 'gate', 'rows', 'bus_db', 'took_s')}, 'fresh': fresh,
            'dn_bin': bool(common.dn_bin()), 'dn_job': dn_job_state(proj), 'mics': sorted(MIC_PROFILES), 'targets': sorted(TALK_TARGETS, key=lambda k: -TALK_TARGETS[k][0])}


# ---------- S1 聲音校正體檢（合併對時體檢、聲音偵測、每人響度、齒音）、一鍵套用、復原 ----------
SIB_FRAME = 1024
SIB_WARN = 0.03          # 有聲格裡「5～10 kHz 比 200 Hz～4 kHz 還強」超過 3%＝齒音偏多（夾具：刺的兩軌 11%／4.6%，其他 < 1%）
LOUD_WARN = 3.0          # 人跟人差超過 3 dB 才列
CHECK_VER = 1


def _row_levels(ff, a, fx, proj):
    """一軌：{raw_i：原始整合響度 LUFS, sib：齒音格比例（照目前處理鏈、不含去齒音）, sib_t：最刺那一刻（檔案秒）}。依來源與處理鏈快取。"""
    import numpy as np, common, hashlib
    fx0 = {k: v for k, v in fx.items() if k != 'deess'} if isinstance(fx, dict) else fx
    chain = mon_split(fx_chain(fx0))[0]
    key = '%s|%s|%s|%s|v%d' % (common.file_sig(a['file']), a.get('channel'), a.get('stream'), chain, CHECK_VER)
    cf = os.path.join(_talk_dir(proj), 'chk_%s.json' % hashlib.sha1(key.encode('utf-8')).hexdigest()[:16])
    if os.path.exists(cf):
        try:
            z = common.load_json(cf)
            if z.get('sig') == key: return z['res']
        except Exception: pass
    pre = talk_pre(a.get('channel')) + ',' + TALK_FMT
    ins = ['-i', a['file']]; sel = '[0:a:%d]' % int(a.get('stream') or 0)
    raw_i = _ebur_g(ff, ins, sel + pre + '[aout]')
    p = subprocess.Popen([ff, '-nostdin', '-v', 'error'] + ins + ['-filter_complex', sel + pre + (',' + chain if chain else '') + '[o]', '-map', '[o]', '-f', 'f32le', '-ar', '48000', '-ac', '1', 'pipe:1'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    fr = np.fft.rfftfreq(SIB_FRAME, 1 / 48000.0); hiB = (fr >= 5000) & (fr < 10000); midB = (fr >= 200) & (fr < 4000); win = np.hanning(SIB_FRAME)
    H, M, T, pos, rest = [], [], [], 0, b''
    try:
        while True:
            b = p.stdout.read(SIB_FRAME * 4 * 512)
            if not b: break
            b = rest + b; n = len(b) // (SIB_FRAME * 4); rest = b[n * SIB_FRAME * 4:]
            if not n: continue
            x = np.frombuffer(b[:n * SIB_FRAME * 4], dtype='<f4').reshape(n, SIB_FRAME).astype(np.float64)
            P = np.abs(np.fft.rfft(x * win, axis=1)) ** 2
            H.append(P[:, hiB].sum(1)); M.append(P[:, midB].sum(1)); T.append((x ** 2).mean(1)); pos += n
    finally:
        p.stdout.close(); p.wait()
    sib, st = 0.0, None
    if pos:
        H, M, T = np.concatenate(H), np.concatenate(M), np.concatenate(T)
        act = (T >= np.percentile(T, 60)) & (T > 1e-6)
        if act.sum() >= 50:
            bad = act & (H > M); sib = round(float(bad.sum()) / float(act.sum()), 4)
            if bad.any(): st = round(float(np.argmax(np.where(bad, H, -1))) * SIB_FRAME / 48000.0, 2)
    r = {'raw_i': raw_i, 'sib': sib, 'sib_t': st}
    common.save_json(cf, {'sig': key, 'res': r}, ensure_ascii=False)
    return r


def talk_check(spec, proj, ff=None, progress=print):
    """校正體檢表。回 {ok, mode, items:[{id, kind, speaker, name, value, t, auto, done, fix}]}。
    kind：polarity／delay（有分軌＋主混音；auto）、drop／length（只回報）、loud（人跟人響度差；auto＝開多軌重混）、mainloud（沒開重混時主混音離 -14 多遠；auto）、
    clip／noise（只回報）、hum／sib（聽感，只建議）。fix＝talk_apply 吃的修改；done＝已經照 fix 設好。只讀聲音檔；寫的只有快取與 talk/sync_check.json。"""
    import common
    from concurrent.futures import ThreadPoolExecutor
    ff = ff or common.load_tools()['ffmpeg']
    rows, mode = talk_rows(spec, proj, ff)
    if not rows: return {'ok': False, 'errors': ['沒有可檢查的聲音']}
    bus = bus_clean(common.get_path(spec, 'audio.bus')) or {}; items = []
    def add(kind, si, name, value=None, t=None, auto=False, done=False, fix=None):
        items.append({'id': '%s:%s:%d' % (kind, '' if si is None else si, sum(1 for x in items if x['kind'] == kind and x['speaker'] == si)), 'kind': kind, 'speaker': si, 'name': name, 'value': value, 't': t, 'auto': auto, 'done': bool(done), 'fix': fix})
    byname = {n: (a, fx, si) for n, a, fx, si in rows}
    if mode == 'multi':
        progress('▸ 對時體檢')
        sc = common.sync_check_run(spec, proj, ff)
        for r in sc.get('tracks') or []:
            if not r.get('speaker') or r.get('name') not in byname: continue
            a, fx, si = byname[r['name']]
            if si is None: continue
            cal = a.get('cal') or {}
            if 'polarity' in r.get('flags', []): add('polarity', si, r['name'], auto=True, done=cal.get('inv'), fix={'cal': {str(si): {'inv': True}}})
            if 'delay' in r.get('flags', []) and sc.get('mode') == 'mix':
                want = int(r['lag_samples'])                    # 體檢的偏移：負＝這一軌比主混音晚（要往前挪）、正＝比主混音早（往後挪）
                add('delay', si, r['name'], value=r.get('lag_ms'), auto=True, done=cal.get('delay') == want, fix={'cal': {str(si): {'delay': want}}})
            if 'length' in r.get('flags', []) and 'step' not in r.get('flags', []): add('length', si, r['name'], value=r.get('diff_ms'))
        for st in sc.get('steps') or []:
            si = byname.get(st.get('name'), (None, None, None))[2]
            add('drop', si, st.get('name') or '', value=st.get('lost_ms'), t=st.get('t'))
    progress('▸ 削波、底噪、嗡聲')
    with ThreadPoolExecutor(max_workers=min(2, len(rows))) as ex: dets = list(ex.map(lambda r: det_analyze(ff, r[1], proj=proj), rows))
    progress('▸ 每軌響度與齒音')
    with ThreadPoolExecutor(max_workers=min(2, len(rows))) as ex: lv = list(ex.map(lambda r: _row_levels(ff, r[1], r[2], proj), rows))
    def fxfix(si, key, val):
        return {'bus_fx': {key: val}} if si is None else {'fx': {str(si): {key: val}}}
    for (n, a, fx, si), d, l in zip(rows, dets, lv):
        fx = fx or {}
        if d.get('ok'):
            c = d.get('clip') or {}
            if c.get('n_events'): add('clip', si, n, value=c['n_events'], t=(c.get('events') or [{}])[0].get('t'))
            nz = d.get('noise') or {}
            if nz.get('level') in ('warn', 'bad'): add('noise', si, n, value=nz.get('floor_db'), t=nz.get('t'))
            h = d.get('hum') or {}
            if h.get('hz') and h.get('level') != 'ok': add('hum', si, n, value=h['hz'], done=fx.get('hum') == h['hz'], fix=fxfix(si, 'hum', h['hz']))
            elif fx.get('hum'): add('hum', si, n, value=fx['hum'], done=True, fix=fxfix(si, 'hum', fx['hum']))
        if l.get('sib', 0) >= SIB_WARN or fx.get('deess'):
            add('sib', si, n, value=round(l.get('sib', 0) * 100, 1), t=l.get('sib_t'), done=fx.get('deess'), fix=fxfix(si, 'deess', fx.get('deess') or 1))
    got = [(r, l['raw_i']) for r, l in zip(rows, lv) if l.get('raw_i') is not None]
    if mode == 'multi' and len(got) > 1:
        top = max(v for _, v in got)
        for (n, a, fx, si), v in got:
            if top - v >= LOUD_WARN: add('loud', si, n, value=round(top - v, 1), auto=True, done=bus.get('on'), fix={'bus': {'on': True}})
    if not bus.get('on') and common.main_audio_src(spec):
        progress('▸ 主混音響度')
        mi = talk_main_lufs(spec, proj, ff)
        if mi is not None and abs(mi - TALK_LUFS) > 1.0: add('mainloud', None, '', value=mi, auto=True, done=bus.get('loud'), fix={'bus': {'loud': True}})
    order = ('polarity', 'delay', 'drop', 'length', 'loud', 'mainloud', 'clip', 'hum', 'noise', 'sib')
    items.sort(key=lambda x: (x['done'], order.index(x['kind']), x['speaker'] if x['speaker'] is not None else -1))
    res = {'ok': True, 'mode': mode, 'items': items}
    common.save_json(os.path.join(_talk_dir(proj), 'check.json'), res, ensure_ascii=False)
    return res


def _cal_undo(proj):
    import common
    f = os.path.join(proj, common.REEL_DIRS['tmp'], 'aud3', 'cal_undo.json')
    try: v = common.load_json(f) if os.path.exists(f) else []
    except Exception: v = []
    return v if isinstance(v, list) else []


def talk_apply(proj, a):
    """套用體檢建議：a＝{fixes:[fix…]}（talk_check 的 fix：cal／fx／bus／bus_fx）。先把動到的欄位原值疊進 暫存/aud3/cal_undo.json（可復原），再寫 project.json。"""
    import common, copy
    P = common.load_json(os.path.join(proj, 'project.json')); sps = (P.get('podcast') or {}).get('speakers') or []
    bus = copy.deepcopy(bus_clean((P.get('audio') or {}).get('bus')) or {}); busfx = dict(bus.get('fx') or {})
    cal, fxs, bus_touch = {}, {}, False
    for f in a.get('fixes') or []:
        if not isinstance(f, dict): continue
        for k, v in (f.get('cal') or {}).items():
            i = int(k)
            if 0 <= i < len(sps): cal[str(i)] = dict(cal.get(str(i)) or sps[i].get('audio_cal') or {}, **v)
        for k, v in (f.get('fx') or {}).items():
            i = int(k)
            if 0 <= i < len(sps): fxs[str(i)] = dict(fxs.get(str(i)) or sps[i].get('audio_fx') or {}, **v)
        if f.get('bus'): bus.update(f['bus']); bus_touch = True
        if f.get('bus_fx'): busfx.update(f['bus_fx']); bus['fx'] = busfx; bus_touch = True
    if not (cal or fxs or bus_touch): return {'ok': True, 'n': 0}
    old = {'cal': {k: sps[int(k)].get('audio_cal') for k in cal}, 'speakers': {k: sps[int(k)].get('audio_fx') for k in fxs}}
    if bus_touch: old['bus'] = (P.get('audio') or {}).get('bus')
    st = (_cal_undo(proj) + [old])[-20:]
    common.save_json(os.path.join(_talk_dir(proj), 'cal_undo.json'), st, ensure_ascii=False, indent=1)
    arg = {'cal': cal, 'speakers': fxs}
    if bus_touch: arg['bus'] = bus
    talk_set(proj, arg)
    return {'ok': True, 'n': len(a.get('fixes') or []), 'undo': len(st)}


def talk_undo(proj):
    """退回上一次「套用」動到的欄位。"""
    import common
    st = _cal_undo(proj)
    if not st: return {'ok': False, 'errors': ['沒有可以復原的套用']}
    talk_set(proj, st.pop())
    common.save_json(os.path.join(_talk_dir(proj), 'cal_undo.json'), st, ensure_ascii=False, indent=1)
    return {'ok': True, 'undo': len(st)}


def talk_main_loud(spec, proj, ff=None, progress=print):
    """訪談輸出用（audio.bus.loud 且沒開多軌重混）：主混音整檔 → 純增益＋4 倍超取樣限幅到 -14 LUFS，產 talk/main_loud.wav（錄音機時間、立體聲）。簽章沒變沿用。量不到＝''。"""
    import common
    ff = ff or common.load_tools()['ffmpeg']
    m = common.main_audio(spec, proj, ff)
    if not m or not os.path.exists(m): return ''
    out = os.path.join(proj, 'talk', 'main_loud.wav'); sig = 'mainloud|v1|%s|%s' % (common.file_sig(m), TALK_LUFS)
    have = common.made_file(out, sig)
    if have: return have
    base = '[0:a]aformat=channel_layouts=stereo,aresample=48000'
    v = _ebur_g(ff, ['-i', m], base + '[aout]')
    if v is None: return ''
    G = TALK_LUFS - v; os.makedirs(os.path.dirname(out), exist_ok=True); tmp = out + '.tmp.wav'
    for k in range(3):
        progress('▸ 主混音調到 -14 LUFS' + ('（修正 %d）' % k if k else ''))
        r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-i', m, '-filter_complex', base + ',volume=%.3fdB,aresample=192000,alimiter=limit=%s:level=false:latency=1,aresample=48000[aout]' % (G, TALK_LIMIT), '-map', '[aout]', '-c:a', 'pcm_s24le', tmp], capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode: raise RuntimeError('ffmpeg：' + ((r.stderr or '').strip().splitlines() or ['失敗'])[-1][:300])
        got = _ebur_g(ff, ['-i', tmp], '[0:a]anull[aout]')
        if got is None or abs(got - TALK_LUFS) <= 0.2: break
        G += TALK_LUFS - got
    return common.put_file(tmp, out, sig)


def talk_set(proj, a):
    """寫 project.json：a＝{speakers:{序號: audio_fx 或 None}, bus:{…} 或 None}。沒動過的值不存（fx_store／bus_clean），空的刪欄位。"""
    import common
    pj = os.path.join(proj, 'project.json'); P = common.load_json(pj)
    sps = (P.get('podcast') or {}).get('speakers') or []
    for k, v in (a.get('speakers') or {}).items():
        i = int(k)
        if 0 <= i < len(sps):
            f = fx_store(v)
            if f: sps[i]['audio_fx'] = f
            else: sps[i].pop('audio_fx', None)
    for k, v in (a.get('cal') or {}).items():                # S1：{序號: {trim, inv, delay} 或 None}
        i = int(k)
        if 0 <= i < len(sps):
            c = cal_clean(v)
            if c: sps[i]['audio_cal'] = c
            else: sps[i].pop('audio_cal', None)
    if 'bus' in a:
        b = bus_clean(a['bus'])
        au = P.setdefault('audio', {})
        if b: au['bus'] = b
        else: au.pop('bus', None)
    common.save_json(pj, P, ensure_ascii=False, indent=1)
    return {'ok': True}


# ---------- dfn2 AI 降噪（每人一軌選配；背景處理、做完自動套用；common.dn_* 是核心）----------
# 資料：podcast.speakers[].audio_fx.dn＝1 一般（限 12 dB）／2 強力（全強度）。處理檔 母專案 talk/dn/<代號>_m<檔位>.wav（簽章同才沿用，設定改回去不重算）。
# 工作狀態 <專案>/暫存/aud3/dn_job.json：{state: running|done|cancel|error, t: 心跳, items: [{speaker, name, mode, state: wait|run|done|error, done, total, error}]}。
# 心跳超過 DN_STALE 秒沒更新＝行程已死（跨平台，不用 pid 判斷）。取消＝寫 dn_cancel 旗標檔，行程自己收掉 deep-filter／ffmpeg。
DN_STALE = 30.0


def _dn_paths(proj):
    d = _talk_dir(proj); return os.path.join(d, 'dn_job.json'), os.path.join(d, 'dn_cancel')


def dn_job_state(proj):
    import time, common
    jp, _ = _dn_paths(proj)
    if not os.path.exists(jp): return None
    try: j = common.load_json(jp)
    except Exception: return None
    if j.get('state') == 'running' and time.time() - float(j.get('t') or 0) > DN_STALE: j = dict(j, state='stale')
    return j


def dn_row(spec, proj, sp, ff=None):
    """每軌降噪狀態：{mode, ready}（ready＝處理檔現成，監視器與輸出已在用）。"""
    import common
    m, _, _, ready = common.dn_state_sp(spec, proj, sp, ff)
    return {'mode': m, 'ready': bool(ready)}


def dn_todo(spec, proj, ff=None):
    """要處理的講話者：[(序號, 名, 檔位)]（降噪開著、有收音、處理檔還沒好；同一個收音來源只做一次）。"""
    import common
    out, keys = [], []
    for i, sp in enumerate(common.get_path(spec, 'podcast.speakers', []) or []):
        k = common._audio_key(sp.get('audio') or {})
        if not common.dn_mode(sp) or not k or k in keys or not os.path.exists((sp.get('audio') or {}).get('file') or ''): continue
        keys.append(k)
        if not common.dn_state_sp(spec, proj, sp, ff)[3]: out.append((i, sp.get('name') or '', common.dn_mode(sp)))
    return out


def dn_pending(proj, ff=None):
    """N3：降噪開著、處理檔還沒好的軌 → {'items': [{speaker, name, pct}], 'running': 工作是否在跑}；沒有要等的＝items 空。沒有 deep-filter 執行檔＝不算（等不到，照原音）。只讀。"""
    import common
    if not common.dn_bin(): return {'items': [], 'running': False}
    spec = common.load_spec(proj); ff = ff or common.load_tools().get('ffmpeg', 'ffmpeg'); todo = dn_todo(spec, proj, ff)
    if not todo: return {'items': [], 'running': False}
    j = dn_job_state(proj); run = bool(j and j.get('state') == 'running'); its = {x.get('speaker'): x for x in ((j or {}).get('items') or [])} if run else {}
    out = []
    for i, n, m in todo:
        x = its.get(i) or {}; tot = int(x.get('total') or 0)
        out.append({'speaker': i, 'name': n, 'pct': 100 if x.get('state') == 'done' else (int(100 * int(x.get('done') or 0) / tot) if tot else 0)})
    return {'items': out, 'running': run}


def dn_wait(proj, say=None, poll=2.0, limit_s=6 * 3600):
    """N3：輸出前等降噪做完（輸出步驟、排隊執行用）。沒在跑又有東西要做＝先開背景處理；失敗／取消／逾時＝不再等，回 False（呼叫端照原音輸出並說明）。回 True＝已全部做完或本來就沒有要等的。"""
    import time
    t0 = time.time(); last = None; started = False
    while time.time() - t0 < limit_s:
        p = dn_pending(proj)
        if not p['items']: return True
        j = dn_job_state(proj)
        if not p['running']:
            if started or (j and j.get('state') == 'error'): return False            # 剛開過還是沒在跑（起不來／出錯）或上次就出錯＝放棄等，不要卡住輸出
            if j and j.get('state') == 'cancel' and not started: return False        # 使用者自己取消的降噪＝照原音
            r = dn_start(proj); started = True
            if not r.get('ok') or not r.get('started'): return False
        line = '、'.join('%s %d%%' % (x['name'], x['pct']) for x in p['items'])
        if say and line != last: say(line); last = line
        time.sleep(poll)
    return False


def dn_run(proj, seg_s=None, workers=None):
    """背景行程本體：把還沒好的軌一軌一軌處理完（每軌內的段平行）。進度寫 dn_job.json；每 5 秒心跳；看到 dn_cancel 就停。"""
    import common, threading, time
    jp, cf = _dn_paths(proj); spec = common.load_spec(proj); ff = common.load_tools().get('ffmpeg', 'ffmpeg')
    old = dn_job_state(proj)
    if old and old.get('state') == 'running': return {'ok': False, 'errors': ['已有降噪工作在跑']}
    if os.path.exists(cf): os.remove(cf)
    todo = dn_todo(spec, proj, ff); J = {'state': 'running', 't': time.time(), 'started': time.time(), 'items': [{'speaker': i, 'name': n, 'mode': m, 'state': 'wait', 'done': 0, 'total': 0} for i, n, m in todo]}
    lock = threading.Lock(); stop = threading.Event(); procs = []
    def save():
        with lock: J['t'] = time.time(); common.save_json(jp, J, ensure_ascii=False, indent=1)
    def beat():
        while not stop.wait(5.0): save()
    save(); th = threading.Thread(target=beat, daemon=True); th.start()
    cancelled = lambda: os.path.exists(cf)
    sps = common.get_path(spec, 'podcast.speakers', []) or []
    try:
        for it in J['items']:
            if cancelled(): break
            it['state'] = 'run'; save()
            def prog(d, n, it=it): it['done'], it['total'] = d, n; save()
            try:
                r = common.dn_make(spec, proj, sps[it['speaker']], ff, progress=prog, cancel=cancelled, seg_s=seg_s, workers=workers, procs=procs)
                if r.get('ok'): it['state'] = 'done'
                else: it['state'], it['error'] = 'error', r.get('error') or '?'
            except RuntimeError as e:
                if str(e) == 'cancel': it['state'] = 'wait'; break
                it['state'], it['error'] = 'error', str(e)[:300]
            save()
    finally:
        stop.set()
    J['state'] = 'cancel' if cancelled() else ('error' if any(x['state'] == 'error' for x in J['items']) else 'done')
    save()
    if os.path.exists(cf): os.remove(cf)
    return {'ok': True, 'job': J}


def dn_start(proj, wait=False):
    """開背景處理。已有工作在跑＝先取消它（設定改了，舊的作廢；等它收掉）再開新的。沒有要處理的＝不開行程。wait＝True 就在這個行程裡做完（測試／命令列）。"""
    import common, subprocess, time
    spec = common.load_spec(proj); ff = common.load_tools().get('ffmpeg', 'ffmpeg')
    if not common.dn_bin(): return {'ok': False, 'errors': ['nobin']}
    jp, cf = _dn_paths(proj); j = dn_job_state(proj)
    if j and j.get('state') == 'running':
        open(cf, 'w').write('1')
        for _ in range(100):
            time.sleep(0.1); j = dn_job_state(proj)
            if not j or j.get('state') != 'running': break
    if os.path.exists(cf): os.remove(cf)
    if not dn_todo(spec, proj, ff): return {'ok': True, 'started': False, 'job': dn_job_state(proj)}
    if wait: return dict(dn_run(proj), started=True)
    log = open(os.path.join(_talk_dir(proj), 'dn_job.log'), 'ab')
    kw = {'creationflags': 0x08000000 | 0x00000008 | 0x00000200} if os.name == 'nt' else {'start_new_session': True}
    subprocess.Popen([sys.executable, '-I', '-X', 'utf8', os.path.abspath(__file__), '--project', proj, 'talk', 'dn_run'], cwd=common.ZONE, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log, env=dict(os.environ, PYTHONUTF8='1'), **kw)
    for _ in range(50):                                                         # 等行程寫出第一筆工作檔（最多 5 秒），回傳才有 running 狀態
        time.sleep(0.1); j = dn_job_state(proj)
        if j and j.get('state') == 'running': break
    return {'ok': True, 'started': True, 'job': j}


def dn_cancel(proj):
    jp, cf = _dn_paths(proj); j = dn_job_state(proj)
    if j and j.get('state') == 'running': open(cf, 'w').write('1')
    return {'ok': True, 'job': j}


DN_AB_S = 20.0


def dn_ab(spec, proj, speaker, ff=None, t0=None):
    """某一軌的降噪 A/B：同一段 20 秒，A＝原音（對齊後的收音）、B＝降噪後；兩邊都不經過人聲優化鏈、不調音量。回 {ok, t0, dur, a, b}。"""
    import numpy as np, common
    ff = ff or common.load_tools()['ffmpeg']; sps = common.get_path(spec, 'podcast.speakers', []) or []
    if not (0 <= int(speaker) < len(sps)): return {'ok': False, 'errors': ['沒有這一軌']}
    m, dst, a, ready = common.dn_state_sp(spec, proj, sps[int(speaker)], ff)
    if not m: return {'ok': False, 'errors': ['這一軌沒開降噪']}
    if not ready: return {'ok': False, 'errors': ['降噪還沒處理完']}
    dur = _dur_s(ff, a)
    if t0 is None:
        P = common._am_levels(ff, a, None, dict(common.AM)); act = P > np.percentile(P[P > 0], 10) * 10 ** 0.8 if (P > 0).any() else None
        t0 = talk_ab_window(None, act, dur, win=DN_AB_S) if act is not None else 0.0
    d = _talk_dir(proj); fa, fb = os.path.join(d, 'ab_dn_a.wav'), os.path.join(d, 'ab_dn_b.wav'); L = min(DN_AB_S, dur)
    for src, out in ((a, fa), (dict(file=dst, channel=None, stream=None), fb)):
        args, pre = common._am_in(dict(src, ss=t0, t=L))
        r = subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + args + ['-af', ','.join(pre + ['aresample=48000']), '-ac', '2', '-c:a', 'pcm_s16le', out], capture_output=True, text=True)
        if r.returncode: return {'ok': False, 'errors': ['A/B 失敗：' + (r.stderr or '')[-200:]]}
    return {'ok': True, 't0': t0, 'dur': L, 'a': fa, 'b': fb}



def _talk_cli(proj, op, arg):
    import common
    spec = common.load_spec(proj); say = lambda m: print(m, flush=True)
    if op == 'state': return talk_state(spec, proj)
    if op == 'set': return talk_set(proj, arg)
    if op == 'check': return talk_check(spec, proj, progress=say)
    if op == 'apply': return talk_apply(proj, arg)
    if op == 'undo': return talk_undo(proj)
    if op == 'analyze':
        st = talk_analyze(spec, proj, progress=say); return {k: v for k, v in st.items() if k != 'sig'}
    if op == 'match':
        ref = arg.get('ref') or (bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('ref') or ''
        r = talk_match(spec, proj, ref, progress=say)
        if r.get('ok') and arg.get('save', True):                              # 匹配曲線存進每人的 audio_fx.match、參考檔存 audio.bus.ref
            sps = {}; P = common.load_json(os.path.join(proj, 'project.json')); cur = (P.get('podcast') or {}).get('speakers') or []
            busfx = None
            for x in r['rows']:
                if not x.get('match'): continue
                if x.get('speaker') is not None: sps[str(x['speaker'])] = dict(cur[x['speaker']].get('audio_fx') or {}, match=x['match'])
                else: busfx = dict((bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('fx') or {}, match=x['match'])
            b = dict(bus_clean(common.get_path(spec, 'audio.bus')) or {}, ref=ref)
            if busfx: b['fx'] = busfx
            talk_set(proj, {'speakers': sps, 'bus': b})
        return r
    if op == 'mic':                                                             # R14：這幾軌是 SM58 → 修成 SM7B（arg {speakers:[序號…], mic, on}）
        P = common.load_json(os.path.join(proj, 'project.json')); cur = (P.get('podcast') or {}).get('speakers') or []; sps = {}
        for i in arg.get('speakers') or []:
            fx = dict(cur[int(i)].get('audio_fx') or dict(FX_FIRST, on=True))   # 第一次開＝新每軌預設 ⑥
            if arg.get('on', True): fx['match'] = {'k': 'mic', 'mic': arg.get('mic', 'sm58_sm7b')}
            else: fx.pop('match', None)
            sps[str(i)] = fx
        return talk_set(proj, {'speakers': sps})
    if op == 'detect': return talk_detect(spec, proj)
    if op == 'dn_state': return dict(ok=True, bin=bool(common.dn_bin()), job=dn_job_state(proj), rows={str(i): dn_row(spec, proj, sp) for i, sp in enumerate(common.get_path(spec, 'podcast.speakers', []) or []) if common.dn_mode(sp)})
    if op == 'dn_start': return dn_start(proj)
    if op == 'dn_run': return dn_run(proj)
    if op == 'dn_cancel': return dn_cancel(proj)
    if op == 'dn_ab': return dn_ab(spec, proj, arg.get('speaker', 0), t0=arg.get('t0'))
    if op == 'ab': return talk_ab(spec, proj, progress=say, t0=arg.get('t0'))
    if op == 'export': return talk_export(spec, proj, str(arg.get('target', '-14')), arg.get('fmt', 'wav'), bool(arg.get('stems')), progress=say)
    return {'ok': False, 'errors': ['不認得的指令 %s' % op]}


if __name__ == '__main__':                                                      # 訪談頁〔調整 › 聲音〕：desktop/main.js talk_audio → pyJson('reel_audio.py', ['talk', op, '--arg', JSON])
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    av = sys.argv[1:]
    proj = av[av.index('--project') + 1] if '--project' in av else ''
    arg = json.loads(av[av.index('--arg') + 1]) if '--arg' in av else {}
    rest = [x for i, x in enumerate(av) if x not in ('--project', '--arg') and (i == 0 or av[i - 1] not in ('--project', '--arg'))]
    try: res = _talk_cli(proj, rest[1], arg) if len(rest) >= 2 and rest[0] == 'talk' else {'ok': False, 'errors': ['用法：reel_audio.py --project P talk <state|set|analyze|match|mic|ab|export|detect|dn_state|dn_start|dn_run|dn_cancel|dn_ab> [--arg JSON]']}
    except Exception as e:
        import traceback; traceback.print_exc(); res = {'ok': False, 'errors': [str(e)[:300]]}
    print(json.dumps(res, ensure_ascii=False))
