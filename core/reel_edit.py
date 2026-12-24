"""Reels 故事存檔：驗證 → 寫 <專案>/reel/story.json → 同步 <專案>/cutlist.json（讓 export_timeline／harness 照用）。
python -I core/reel_edit.py --project <專案資料夾> --file <暫存 json>
暫存 json：{ op:'save', story:[…], music?:[…], beat_grid?:{…} }（也接受直接一個陣列）。op:'validate' 只驗證不寫檔。
其他 op：{op:'target', seconds}（改 project.json output.target_seconds，3～180，回 {ok, target}）；
{op:'settings', settings}（深合併寫 reel/settings.json，非法值退預設並列 warnings，回完整 settings）；{op:'audio_probe', file}（只看長度／波形，不寫檔）；
save 可帶 voice:[…]（旁白軌，寫 reel/voice.json；v0.5.21）、cards:[…]（字卡，寫 reel/cards.json；kacha-44，格式見 reel_text.clean_card）、layers:{tracks, items}（V2 以上疊加影像軌，寫 reel/layers.json；A5，格式見 core/reel_layers.py）；片段可帶 audio_src 'main'|'clip'（多機訪談：用對齊過的主混音或原音，沒有＝自動）；{op:'music_add', file}（ffprobe 驗證有音軌 → 加一條 music，回 {ok, music, music_all}）；{op:'music_remove', id}（回 {ok, music_all, beat_grid}）。
music／beat_grid 存 <專案>/reel/music.json（只存使用者欄位 id、file、start_s、in_s、gain_db、mute、fade_in、fade_out；節拍留在 reel/beats/ 快取）。
R7 新欄位（gain_db／fade_in／fade_out／caption_style／captions_auto／kb／trans_in）save 時驗證後原樣保留；dissolve 重疊會從 total_s／frames 扣掉。
最後一行輸出 { ok, story, total_s, frames, warnings, errors, story_file, cutlist_file }。
驗證：素材要存在、in<out、在素材長度內（照片不限）、速度 0.25～4、crop cx/cy 0～1、zoom 0.25～8（<1＝縮小露出背景）；能修的就夾住並列在 warnings，
修不了的（找不到素材、in≥out）列在 errors、ok:false、不寫任何檔。
cutlist.json：每段 source（相對 media.dir）、in_s、frames（成片幀數＝round(累積止×fps)−round(累積起×fps)，不累積捨入誤差）＋ out_s、speed、crop、mute、caption…
（舊程式只讀 source／in_s／frames，多的欄位不影響）。片段的間隙 gap_s（這段前面的空白秒數）不同步進 cutlist.json（舊程式沒有間隙的概念）。第一次覆寫既有的 cutlist.json 前先留一份 cutlist.before_reel.json。"""
import json, os, re, shutil, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import reel_data
import reel_text

SPEED = (0.25, 4.0)
ZOOM = (0.25, reel_text.ZOOM_MAX)   # fx86：zoom <1＝縮小（9:16 框比來源大，露出背景：模糊／黑，同 rot_bg）；上限同關鍵幀（reel_text.ZOOM_MAX＝8）
EPS = 0.05                   # 出點可超出素材長度的容許值（ffprobe 長度誤差）
STILL_MAX = 60.0             # 照片一段最長幾秒


def _f(x, d=None):
    try:
        v = float(x)
        return v if v == v else d
    except Exception: return d


def validate(story, media, fps):
    """回 (乾淨的故事, warnings, errors)。"""
    by_id = {m['id']: m for m in media}; by_rel = {m['rel']: m for m in media}
    out, warns, errs, seen = [], [], [], set()
    if not isinstance(story, list): return [], [], ['story 必須是陣列']
    for i, s in enumerate(story, 1):
        tag = '第 %d 段' % i
        if not isinstance(s, dict): errs.append('%s 格式不對' % tag); continue
        s = dict(s)
        m = by_id.get(s.get('media')) or by_rel.get(s.get('source') or '')
        if not m: errs.append('%s 找不到素材 %s' % (tag, s.get('media') or s.get('source'))); continue
        s['media'] = m['id']; s['source'] = m['rel']                       # 兩個都留（reel_render 用 media 或 source 找素材）
        sid = str(s.get('id') or '')
        if not sid or sid in seen:
            n = len(seen) + 1
            while 's%d' % n in seen: n += 1
            if sid: warns.append('%s id 重複（%s），改成 s%d' % (tag, sid, n))
            sid = 's%d' % n
        seen.add(sid); s['id'] = sid
        a, b = _f(s.get('in_s')), _f(s.get('out_s'))
        if a is None or b is None: errs.append('%s 入出點不是數字' % tag); continue
        if b <= a: errs.append('%s 入點 %.3f ≥ 出點 %.3f' % (tag, a, b)); continue
        lim = STILL_MAX if m['kind'] == 'image' else (m.get('dur') or 0)
        if a < 0: warns.append('%s 入點 <0，改成 0' % tag); a = 0.0
        if lim and b > lim + EPS:
            warns.append('%s 出點 %.3f 超過素材長度 %.3f，夾到結尾' % (tag, b, lim)); b = lim
        if lim and a >= lim - 1 / fps:
            errs.append('%s 入點 %.3f 已在素材結尾之後（長 %.3f）' % (tag, a, lim)); continue
        if b - a < 1 / fps:
            errs.append('%s 太短（不到 1 幀）' % tag); continue
        sp = _f(s.get('speed'), 1.0) or 1.0
        if 'curve' in s:                                              # W5 #20 變速曲線：照片不支援；speed＝曲線平均速度（超出 0.25～4× 就整條等比縮）
            import reel_text
            cv = reel_text.clean_curve(s.get('curve'), warns, tag) if m['kind'] != 'image' else None
            if cv:
                sp = reel_text.curve_speed(cv, round(a, 3), round(b, 3))
                if not SPEED[0] <= sp <= SPEED[1]:
                    k = min(SPEED[1], max(SPEED[0], sp)) / sp; cv['pts'] = [[u, round(min(reel_text.CURVE_V[1], max(reel_text.CURVE_V[0], v * k)), 3)] for u, v in cv['pts']]
                    warns.append('%s 變速曲線平均速度 %.2f× 超出範圍，整條等比調整' % (tag, sp)); sp = min(SPEED[1], max(SPEED[0], reel_text.curve_speed(cv, round(a, 3), round(b, 3))))
                s['curve'] = cv; sp = round(sp, 4)
            else: del s['curve']
        if not SPEED[0] <= sp <= SPEED[1]:
            nsp = min(SPEED[1], max(SPEED[0], sp)); warns.append('%s 速度 %s 超出範圍，改成 %s' % (tag, sp, nsp)); sp = nsp
        c = s.get('crop') if isinstance(s.get('crop'), dict) else {}
        cx, cy, z = _f(c.get('cx'), 0.5), _f(c.get('cy'), 0.5), _f(c.get('zoom'), 1.0)
        cx2, cy2, z2 = min(1.0, max(0.0, cx)), min(1.0, max(0.0, cy)), min(ZOOM[1], max(ZOOM[0], z))
        if (cx2, cy2, z2) != (cx, cy, z): warns.append('%s 構圖數值超出範圍，已夾住' % tag)
        s.update({'in_s': round(a, 3), 'out_s': round(b, 3), 'speed': round(sp, 4), 'mute': bool(s.get('mute', False)),
                  'crop': {**c, 'cx': round(cx2, 4), 'cy': round(cy2, 4), 'zoom': round(z2, 4)}})
        if 'gap_s' in s:                                              # reelgap：這段前面的空白秒數（第一段＝開頭留空）；0＝不帶
            g = round(min(3600.0, max(0.0, _f(s.get('gap_s'), 0.0))), 4)
            if g <= 1e-4: del s['gap_s']
            else: s['gap_s'] = g
        if 'rot' in s:                                                # kacha-54：片段旋轉（度，順時針為正；以 9:16 畫面中心轉、空出來補黑）
            r = _f(s.get('rot'), 0.0); r = ((r + 180.0) % 360.0) - 180.0
            if abs(r) < 0.05: del s['rot']
            else: s['rot'] = round(r, 2)
        if s.get('rot_bg') not in (None, 'blur', 'black'): warns.append('%s rot_bg「%s」不合法，改回模糊' % (tag, s.get('rot_bg'))); del s['rot_bg']   # kacha-59：旋轉空白 模糊（預設）／黑
        for k in ('caption', 'note', 'flags'): s[k] = str(s.get(k) or '')
        s.setdefault('score', None)
        _clean_r7(s, tag, (b - a) / sp, warns)
        out.append(s)
    for i in range(1, len(out)):                                      # dissolve 重疊不能超過相鄰兩段短的那段的一半（否則兩段互相吃光）
        ti = out[i].get('trans_in')
        if ti and ti['type'] == 'dissolve':
            cap = round(min(seg_seconds(out[i]), seg_seconds(out[i - 1])) * 0.5, 3)
            if ti['dur'] > cap:
                warns.append('第 %d 段 溶接 %.2f 秒超過相鄰段一半，改成 %.2f' % (i + 1, ti['dur'], cap)); ti['dur'] = cap
    return out, warns, errs


def seg_seconds(s):
    return (s['out_s'] - s['in_s']) / s['speed']


KB_MODES = ('none', 'in', 'out', 'left', 'right', 'up', 'down'); TRANS = ('cut', 'fade', 'dissolve', 'flashw', 'flashb', 'pushl', 'pushr', 'pushu', 'pushd', 'zoomin', 'zoomout', 'wipel', 'wiper', 'wipeu', 'wiped', 'circle', 'shake')   # kacha-50：16 種（dissolve＝兩段重疊；其餘＝接點置中、總長不變）
import reel_text as _RT                                                # col1：調色範圍＝core/color_params.json（reel_text.color_params，監視器／右欄同一份）
COLOR_PRESETS = tuple(_RT.color_params()['presets'])
COLOR_RANGE = {k: tuple(v['range']) + (v['def'],) for k, v in _RT.color_params()['params'].items()}
GAIN = (-40.0, 20.0); KB_AMOUNT = (0.0, 0.5); TRANS_DUR = (0.0, 3.0)


def _clean_r7(s, tag, dur, warns):
    """R7 新欄位：合法的原樣保留、超範圍夾住、非法值丟掉並記 warns（欄位都可省略＝預設）。"""
    if 'audio_src' in s and s['audio_src'] not in ('main', 'clip'):   # v0.5.21：聲音來源（沒有＝自動：對得上主混音就用主混音）
        warns.append('%s audio_src「%s」不合法（main／clip），改回自動' % (tag, s['audio_src'])); del s['audio_src']
    for k in ('gain_db', 'fade_in', 'fade_out'):
        if k not in s: continue
        v = _f(s[k])
        if v is None: warns.append('%s %s 不是數字，略過' % (tag, k)); del s[k]; continue
        lo, hi = GAIN if k == 'gain_db' else (0.0, dur)
        c = min(hi, max(lo, v))
        if c != v: warns.append('%s %s=%g 超出範圍 %g～%g，改成 %g' % (tag, k, v, lo, hi, c))
        s[k] = round(c, 3)
    import reel_audio
    if 'audio_fx' in s:                             # aud1：一鍵人聲優化（沒動過＝沒有欄位；全預設又關著＝刪欄位）
        fx = reel_audio.fx_store(s['audio_fx'])
        if fx: s['audio_fx'] = fx
        else: del s['audio_fx']
    for k in ('fade_in_curve', 'fade_out_curve'):   # fx3 #24：淡入淡出曲線（ffmpeg afade curve=）；tri＝線性＝預設不存
        if k in s and s[k] not in reel_audio.FADE_CURVES: warns.append('%s %s「%s」不合法（%s），改回線性' % (tag, k, s[k], '／'.join(reel_audio.FADE_CURVES))); del s[k]
        elif s.get(k) == 'tri': del s[k]
    if 'kf' in s:   # kacha-56 關鍵幀：構圖 cx／cy／zoom、音量 gain_db；t 夾在 0～片段長（輸出秒），非法的點丟掉，全空就刪欄位
        import reel_text
        kf = reel_text.clean_kf(s['kf'], reel_text.KF_STORY, warns, tag)
        if isinstance(kf, dict): kf.pop('gain_db', None)   # 音量不做關鍵幀（2026-11-17 作者），舊檔的忽略
        if kf:
            for L in kf.values():
                for p in L: p['t'] = round(min(p['t'], max(0.0, dur)), 3)
            s['kf'] = kf
        else: del s['kf']
    if 'caption_style' in s:
        cs = reel_data.clean_style(s['caption_style'], warns, tag + ' caption_style')
        if cs: s['caption_style'] = cs
        else: del s['caption_style']
    if 'captions_auto' in s:
        ca, bad = [], 0
        for c in s['captions_auto'] if isinstance(s['captions_auto'], list) else []:
            t0, t1 = (_f(c.get('t0')), _f(c.get('t1'))) if isinstance(c, dict) else (None, None)
            tx = str(c.get('text') or '').strip() if isinstance(c, dict) else ''
            if t0 is None or t1 is None or t1 <= t0 or t0 < 0 or not tx: bad += 1; continue
            d = {**c, 't0': round(t0, 3), 't1': round(t1, 3), 'text': tx}
            if d.get('hide') is not True: d.pop('hide', None)          # 隱藏字幕（監視器與輸出不畫、句子留著）：只存 True
            if not (isinstance(d.get('card'), str) and d['card'].strip()): d.pop('card', None); d.pop('card_dt', None)   # reelcard：這句已轉成字卡 card（字卡 id）；card_dt＝字卡起點−這句起點（成片秒）
            elif 'card_dt' in d: d['card_dt'] = round(_f(d.get('card_dt'), 0.0) or 0.0, 3)
            ca.append(d)
        if bad: warns.append('%s captions_auto 有 %d 句格式不對（t0／t1／text），已略過' % (tag, bad))
        s['captions_auto'] = sorted(ca, key=lambda c: c['t0'])
    if 'kb' in s:
        kb = s['kb'] if isinstance(s['kb'], dict) else {}
        if kb.get('mode') in KB_MODES:
            am = _f(kb.get('amount'), 0.12); c = min(KB_AMOUNT[1], max(KB_AMOUNT[0], am))
            if c != am: warns.append('%s kb.amount=%g 超出範圍 %g～%g，改成 %g' % (tag, am, KB_AMOUNT[0], KB_AMOUNT[1], c))
            s['kb'] = {**kb, 'mode': kb['mode'], 'amount': round(c, 3)}
        else: warns.append('%s kb.mode「%s」不合法（%s），略過' % (tag, kb.get('mode'), '／'.join(KB_MODES))); del s['kb']
    if 'color' in s:
        co = s['color'] if isinstance(s['color'], dict) else {}
        pr = co.get('preset', 'none')
        if pr not in COLOR_PRESETS: warns.append('%s color.preset「%s」不合法（%s），改成 none' % (tag, pr, '／'.join(COLOR_PRESETS))); pr = 'none'
        nc = {'preset': pr}
        for k, (lo, hi, d) in COLOR_RANGE.items():
            if k in _RT.OPT_KEYS and k not in co: continue                   # col1：新欄位沒寫＝不帶（舊專案存檔位元組不變）；color2 暈影同
            v = _f(co.get(k), d); c = min(hi, max(lo, v))
            if c != v: warns.append('%s color.%s=%g 超出範圍 %g～%g，改成 %g' % (tag, k, v, lo, hi, c))
            if k in _RT.OPT_KEYS and abs(c) < 1e-4: continue
            nc[k] = round(c, 3)
        if co.get('on') is False: nc['on'] = False
        lk = co.get('look')
        if isinstance(lk, dict) and isinstance(lk.get('lut'), str) and lk['lut'].strip():
            mx = _f(lk.get('mix'), 1.0); m2 = min(1.0, max(0.0, mx))
            if m2 != mx: warns.append('%s color.look.mix=%g 超出範圍 0～1，改成 %g' % (tag, mx, m2))
            nc['look'] = {'lut': os.path.basename(lk['lut'].strip()), 'mix': round(m2, 3)}
        elif lk is not None: warns.append('%s color.look 格式不對（{lut, mix}），略過' % tag)
        s['color'] = nc
    if 'frame' in s:
        fr = reel_data.clean_frame(s['frame'], warns, tag + ' frame')
        if fr is None: warns.append('%s frame 格式不對，略過' % tag); del s['frame']
        else: s['frame'] = fr
    if 'trans_in' in s:
        ti = s['trans_in'] if isinstance(s['trans_in'], dict) else {}
        if ti.get('type') in TRANS:
            d = _f(ti.get('dur'), 0.3); c = min(TRANS_DUR[1], max(TRANS_DUR[0], d))
            if c != d: warns.append('%s trans_in.dur=%g 超出範圍 %g～%g，改成 %g' % (tag, d, TRANS_DUR[0], TRANS_DUR[1], c))
            s['trans_in'] = {**ti, 'type': ti['type'], 'dur': 0.0 if ti['type'] == 'cut' else round(c, 3)}
        else: warns.append('%s trans_in.type「%s」不合法（%s），略過' % (tag, ti.get('type'), '／'.join(TRANS))); del s['trans_in']


def overlap_frames(story, fps):
    """dissolve 兩段重疊的總幀數（第一段的 trans_in 忽略）。"""
    return sum(int(round(s['trans_in']['dur'] * fps)) for s in story[1:] if s.get('trans_in') and s['trans_in']['type'] == 'dissolve' and not s.get('gap_s'))


def gap_frames(story, fps):
    """間隙（含開頭留空）的總幀數。"""
    return sum(int(round(float(s.get('gap_s') or 0) * fps)) for s in story)


def frames_list(story, fps):
    """每段成片幀數＝round(累積止×fps) − round(累積起×fps)：跟前端連續秒、reel_render 同一算法，捨入誤差不累積（逐段各自取整 30 段會差好幾幀）。"""
    out, t = [], 0.0
    for s in story:
        t1 = t + (s['out_s'] - s['in_s']) / s['speed']; out.append(max(1, int(round(t1 * fps)) - int(round(t * fps)))); t = t1
    return out


def to_cutlist(story, media, fps):
    by_id = {m['id']: m for m in media}; clips = []; fl = frames_list(story, fps)
    for i, s in enumerate(story, 1):
        m = by_id[s['media']]
        c = {'id': i, 'source': m['rel'], 'in_s': s['in_s'], 'frames': fl[i - 1], 'out_s': s['out_s'], 'speed': s['speed'],
             'crop': s['crop'], 'mute': s['mute'], 'kind': m['kind'], 'story_id': s['id']}
        for k in ('src_id', 'score', 'flags', 'note', 'caption'):
            if s.get(k) not in (None, ''): c[k] = s[k]
        clips.append(c)
    return {'version': 1, 'label': 'Reels 故事（由 reel_edit.py 從 reel/story.json 同步）', 'source': 'reel/story.json', 'clips': clips}


def _write(path, obj):
    common.save_json(path, obj, ensure_ascii=False, indent=1)   # 原子寫檔（.tmp＋fsync＋replace）


TARGET = (3.0, 180.0)


LIC_KEYS = (('src', 40), ('title', 200), ('artist', 200), ('code', 200), ('url', 500))


def clean_lic(x):
    """F7 授權資訊（Artlist 等）：歌名、作者、授權碼、網址（只存字串、截長、去控制字元）；全空＝None。授權歸使用者，只記錄。"""
    if not isinstance(x, dict): return None
    out = {k: re.sub(r'[\x00-\x1f]', ' ', str(x.get(k) or '')).strip()[:n] for k, n in LIC_KEYS}
    return out if any(out[k] for k in ('title', 'artist', 'code', 'url')) else None


def clean_music(music, proj):
    """前端送來的 music（完整或只有使用者欄位）→ 只留可存的欄位；回 (清單, warnings, errors)。"""
    out, warns, errs, seen = [], [], [], set()
    if not isinstance(music, list): return [], [], ['music 必須是陣列']
    for i, m in enumerate(music, 1):
        if not isinstance(m, dict) or not m.get('file'): errs.append('第 %d 條音樂缺 file' % i); continue
        mid = str(m.get('id') or '')
        if not mid or mid in seen:
            n = 1
            while 'a%d' % n in seen or any(str(x.get('id')) == 'a%d' % n for x in music if isinstance(x, dict)): n += 1
            mid = 'a%d' % n
        seen.add(mid)
        f = m['file'] if os.path.isabs(m['file']) else os.path.normpath(os.path.join(proj, m['file']))
        if not os.path.exists(f): warns.append('音樂 %s 檔案不存在：%s' % (mid, f))
        out.append({'id': mid, 'file': f, 'start_s': round(max(0.0, _f(m.get('start_s'), 0.0)), 3),
                    'in_s': round(max(0.0, _f(m.get('in_s'), 0.0)), 3),
                    'gain_db': round(min(24.0, max(-60.0, _f(m.get('gain_db'), 0.0))), 2), 'mute': bool(m.get('mute', False))})
        lic = clean_lic(m.get('lic'))                                              # F7：授權資訊
        if lic: out[-1]['lic'] = lic
        if m.get('kind') == 'sfx': out[-1]['kind'] = 'sfx'                       # ui87：聲音庫的音效（放在播放頭、不當節拍格）；沒有＝音樂（舊專案照舊）
        for k in ('fade_in', 'fade_out'):                                         # W10：時間軸音樂片段的淡入淡出（秒）；沒設＝舊做法（淡入 settings.audio.music_fade_in、淡出 0.5）
            if m.get(k) is not None: out[-1][k] = round(min(10.0, max(0.0, _f(m.get(k), 0.0))), 2)
            import reel_audio
            if m.get(k + '_curve') in reel_audio.FADE_CURVES and m.get(k + '_curve') != 'tri': out[-1][k + '_curve'] = m[k + '_curve']   # fx3 #24
        bu = m.get('beats_user')
        if isinstance(bu, dict) and isinstance(bu.get('beats'), list):             # BPM ×2／÷2 手動修正：原樣存（只檢查是數字）
            try:
                out[-1]['beats_user'] = {**bu, 'beats': [float(x) for x in bu['beats']], 'downbeats': [float(x) for x in bu.get('downbeats') or []]}
            except Exception: warns.append('音樂 %s 的 beats_user 格式不對，沒存' % mid)
    return out, warns, errs


def clean_grid(g, music):
    g = g if isinstance(g, dict) else {}
    ids = {m['id'] for m in music}
    ev = int(_f(g.get('every'), 2) or 2); ev = min(16, max(1, ev))
    return {'music': g.get('music') if g.get('music') in ids else None, 'every': ev, 'offset': int(_f(g.get('offset'), 0) or 0)}


def write_music(proj, music, grid):
    f = reel_data.music_path(proj)
    _write(f, {'version': 1, 'saved_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'music': music, 'beat_grid': grid})
    return f


def full_music(proj, music):
    FP = reel_data.tools()[1]; bidx = reel_data._beat_cache_index(proj)
    return [reel_data.music_entry(proj, m, FP, bidx) for m in music]


def op_target(proj, req):
    sec = _f(req.get('seconds'))
    if sec is None: return {'ok': False, 'op': 'target', 'errors': [common.msg('ex.210')]}
    if not TARGET[0] <= sec <= TARGET[1]: return {'ok': False, 'op': 'target', 'errors': [common.msg('ex.211') % (TARGET[0], TARGET[1], sec)]}
    sec = round(sec, 3)
    pf = os.path.join(proj, 'project.json'); spec = common.load_json(pf)
    spec.setdefault('output', {})['target_seconds'] = sec
    if spec.get('parent'): spec['output']['target_enabled'] = True                       # 子專案：設了目標才顯示
    _write(pf, spec)
    lf = os.path.join(proj, 'logic.json')                    # logic.json 的參數覆蓋會蓋過 project.json：有就一起改
    if os.path.exists(lf):
        try:
            lg = common.load_json(lf)
            if 'output.target_seconds' in (lg.get('params') or {}): lg['params']['output.target_seconds'] = sec; _write(lf, lg)
        except Exception: pass
    sp = common.load_spec(proj); o = sp.get('output', {})
    fps = o.get('fps_num', 30) / (o.get('fps_den', 1) or 1)
    return {'ok': True, 'op': 'target', 'target': {'w': o.get('width', 1080), 'h': o.get('height', 1920), 'fps': round(fps, 3),
            'seconds': o.get('target_seconds', sec), 'tolerance': o.get('duration_tolerance_s', 0.1)}, 'errors': [], 'warnings': []}


def orient_size(w, h, to):
    """切直式／橫式後的輸出寬高：短邊保留（1080→1920×1080、2160→3840×2160）、長邊＝16:9；回偶數。"""
    s = min(int(w or 1080), int(h or 1920)) or 1080; s -= s % 2; l = int(round(s * 16 / 9.0 / 2)) * 2
    return (l, s) if to == 'h' else (s, l)


def _remap_cards(proj, ob, nb):
    """字卡中心與關鍵影格 x／y 依舊畫布→新畫布按比例換算（其他欄位不動）。"""
    f = common.rpath(proj, 'cards.json')
    if not os.path.exists(f): return
    j = common.load_json(f); L = j if isinstance(j, list) else j.get('cards') or []
    kx, ky = nb[0] / float(ob[0]), nb[1] / float(ob[1])
    def mv(v, k, d):
        try: return round(float(v) * k, 1)
        except (TypeError, ValueError): return d
    for c in L:
        if not isinstance(c, dict): continue
        c['x'] = mv(c.get('x', ob[0] / 2.0), kx, nb[0] / 2.0); c['y'] = mv(c.get('y', ob[1] * 700 / 1920.0), ky, nb[1] * 700 / 1920.0)
        kf = c.get('kf') if isinstance(c.get('kf'), dict) else {}
        for p, k in (('x', kx), ('y', ky)):
            for q in kf.get(p) or []:
                if isinstance(q, dict) and 'v' in q: q['v'] = mv(q['v'], k, q['v'])
    shutil.copyfile(f, f + '.bak_orient_' + time.strftime('%Y%m%d%H%M%S'))
    _write(f, j)


def _remap_caption_pos(proj, ob, nb):
    f = reel_data.settings_path(proj)
    if not os.path.exists(f): return
    j = common.load_json(f); st = ((j.get('captions') or {}) if isinstance(j, dict) else {}).get('style')
    if not isinstance(st, dict) or ('x' not in st and 'y' not in st): return
    for k, i in (('x', 0), ('y', 1)):
        try: st[k] = round(float(st[k]) * nb[i] / float(ob[i]), 1)
        except (KeyError, TypeError, ValueError): pass
    shutil.copyfile(f, f + '.bak_orient_' + time.strftime('%Y%m%d%H%M%S'))
    _write(f, j)


def op_orient(proj, req):
    """{op:'orient', orient:'v'|'h'}：專案畫面方向（H1）。改 project.json output 寬高（＋output_reel＝這個專案的影片剪輯預設，切版面不會改回）、
    清掉 logic.json 的寬高覆蓋、字卡與字幕自訂位置按比例換到新畫布。幀率不動。回 {ok, target, changed}。"""
    to = req.get('orient')
    if to not in ('v', 'h'): return {'ok': False, 'op': 'orient', 'errors': [common.msg('ex.212')]}
    eff = common.load_spec(proj).get('output') or {}; ow, oh = int(eff.get('width') or 1080), int(eff.get('height') or 1920)
    nw, nh = orient_size(ow, oh, to); changed = (ow > oh) != (to == 'h')
    if changed:
        pf = os.path.join(proj, 'project.json'); spec = common.load_json(pf)
        shutil.copyfile(pf, pf + '.bak_orient_' + time.strftime('%Y%m%d%H%M%S'))
        o = spec.setdefault('output', {}); o['width'], o['height'] = nw, nh; spec['output_reel'] = {'width': nw, 'height': nh}
        _write(pf, spec)
        lf = os.path.join(proj, 'logic.json')
        if os.path.exists(lf):
            lg = common.load_json(lf); lp = lg.get('params') or {}
            if any(k in lp for k in ('output.width', 'output.height')):
                for k in ('output.width', 'output.height'): lp.pop(k, None)
                _write(lf, lg)
        ob, nb = _RT.canvas_for(ow, oh), _RT.canvas_for(nw, nh)
        _remap_cards(proj, ob, nb); _remap_caption_pos(proj, ob, nb)
        _RT.use_project(proj)
    o = common.load_spec(proj).get('output') or {}; fps = o.get('fps_num', 30) / (o.get('fps_den', 1) or 1)
    return {'ok': True, 'op': 'orient', 'changed': changed, 'errors': [], 'warnings': [],
            'target': {'w': o.get('width', 1080), 'h': o.get('height', 1920), 'fps': round(fps, 3), 'seconds': o.get('target_seconds', 20), 'tolerance': o.get('duration_tolerance_s', 0.1)}}


def op_music_add(proj, req):
    f = str(req.get('file') or '')
    if not f or not os.path.isfile(f): return {'ok': False, 'op': 'music_add', 'errors': [common.msg('ex.213') % f]}
    f = os.path.abspath(f)
    pa = reel_data.probe_audio(f)
    if not pa['has_audio'] or not pa['dur']: return {'ok': False, 'op': 'music_add', 'errors': [common.msg('ex.214') % (pa.get('error') or os.path.basename(f))]}
    music, grid = reel_data.read_music_doc(proj)
    music, _, _ = clean_music(music, proj)
    ids = {m['id'] for m in music}; n = 1
    while 'a%d' % n in ids: n += 1
    sfx = req.get('kind') == 'sfx'                                 # ui87：音效＝放在 start_s（播放頭）、不淡入淡出、不自動當剪輯格
    st0 = _f(req.get('start_s'), 0.0) or 0.0
    if not sfx and req.get('start_s') is None:                     # 作者習慣：挑句 Reel 的配樂在鉤子講完才進（common.pick_habits 記的 parent.hook_end_s）
        try: st0 = float((common.load_spec(proj).get('parent') or {}).get('hook_end_s') or 0.0)
        except Exception: st0 = 0.0
    e = {'id': 'a%d' % n, 'file': f, 'start_s': round(max(0.0, st0), 3), 'in_s': 0.0, 'gain_db': 0.0, 'mute': False}
    if sfx: e.update({'kind': 'sfx', 'fade_in': 0.0, 'fade_out': 0.0})
    lic = clean_lic(req.get('lic'))
    if lic: e['lic'] = lic
    music.append(e)
    grid = clean_grid(grid, music)
    if not grid['music'] and not sfx: grid['music'] = 'a%d' % n    # 第一條音樂自動當剪輯格來源
    mf = write_music(proj, music, grid)
    allm = full_music(proj, music)
    return {'ok': True, 'op': 'music_add', 'music': allm[-1], 'music_all': allm, 'beat_grid': grid, 'music_file': mf, 'errors': [], 'warnings': []}


def op_music_remove(proj, req):
    mid = str(req.get('id') or '')
    music, grid = reel_data.read_music_doc(proj)
    music, _, _ = clean_music(music, proj)
    if mid not in {m['id'] for m in music}: return {'ok': False, 'op': 'music_remove', 'errors': [common.msg('ex.215') % mid]}
    music = [m for m in music if m['id'] != mid]
    grid = clean_grid(grid, music)
    if not grid['music'] and music: grid['music'] = music[0]['id']   # 剪輯格那條被移除：改用剩下的第一條
    mf = write_music(proj, music, grid)
    return {'ok': True, 'op': 'music_remove', 'id': mid, 'music_all': full_music(proj, music), 'beat_grid': grid, 'music_file': mf, 'errors': [], 'warnings': []}


def clean_voice(voice, proj):
    """前端送來的旁白清單 → 只留可存的欄位；回 (清單, warnings, errors)。"""
    out, warns, errs, seen = [], [], [], set()
    if not isinstance(voice, list): return [], [], ['voice 必須是陣列']
    for i, v in enumerate(voice, 1):
        if not isinstance(v, dict) or not v.get('file'): errs.append('第 %d 段旁白缺 file' % i); continue
        vid = str(v.get('id') or '')
        if not vid or vid in seen:
            n = 1
            while 'v%d' % n in seen or any(isinstance(x, dict) and str(x.get('id')) == 'v%d' % n for x in voice): n += 1
            vid = 'v%d' % n
        seen.add(vid)
        f = v['file'] if os.path.isabs(v['file']) else os.path.normpath(os.path.join(proj, v['file']))
        if not os.path.exists(f): warns.append('旁白 %s 檔案不存在：%s' % (vid, f))
        a0 = round(max(0.0, _f(v.get('in_s'), 0.0)), 3); a1 = _f(v.get('out_s'))
        e = {'id': vid, 'file': f, 'start_s': round(max(0.0, _f(v.get('start_s'), 0.0)), 3), 'in_s': a0,
             'gain_db': round(min(24.0, max(-60.0, _f(v.get('gain_db'), 0.0))), 2), 'mute': bool(v.get('mute', False))}
        tk = int(min(7, max(0, _f(v.get('track'), 0.0) or 0)))
        if tk: e['track'] = tk   # W6：第幾條旁白軌（0＝第一條；輸出照樣全部混在一起）
        import reel_audio; fx = reel_audio.fx_store(v.get('audio_fx'))   # aud1：旁白的人聲優化（沒動過不寫欄位）
        if fx: e['audio_fx'] = fx
        if a1 is not None:
            if a1 <= a0: errs.append('旁白 %s 入點 %.3f ≥ 出點 %.3f' % (vid, a0, a1)); continue
            e['out_s'] = round(a1, 3)
        out.append(e)
    return out, warns, errs


def write_voice(proj, voice):
    f = reel_data.voice_path(proj)
    _write(f, {'version': 1, 'saved_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'voice': voice})
    return f


def op_audio_probe(proj, req):
    """{op:'audio_probe', file}：只看檔案（不寫檔）→ {ok, file, name, dur, peaks}（加旁白前先拿長度，前端再走 save 進復原）。"""
    f = str(req.get('file') or '')
    if not f or not os.path.isfile(f): return {'ok': False, 'op': 'audio_probe', 'errors': [common.msg('ex.213') % f]}
    f = os.path.abspath(f); pa = reel_data.probe_audio(f)
    if not pa['has_audio'] or not pa['dur']: return {'ok': False, 'op': 'audio_probe', 'errors': [common.msg('ex.214') % (pa.get('error') or os.path.basename(f))]}
    r = {'ok': True, 'op': 'audio_probe', 'file': f, 'name': os.path.splitext(os.path.basename(f))[0], 'rel': os.path.basename(f), 'dur': pa['dur'], 'errors': [], 'warnings': []}
    pk = reel_data.music_peaks(proj, f)
    if pk: r['peaks'] = pk
    return r


def op_spectrum(proj, req):
    """{op:'spectrum', file}：aud2 EQ 抽屜的背景頻譜（reel_data.audio_spectrum；快取在 暫存/spec）→ {ok, fps, bands, f0, per_oct, n, avg, db0, k, data（base64 的 uint8，n×bands）}。不寫專案檔。"""
    import base64
    f = str(req.get('file') or '')
    if not f or not os.path.isfile(f): return {'ok': False, 'op': 'spectrum', 'errors': [common.msg('ex.213') % f]}
    meta, data = reel_data.audio_spectrum(proj, os.path.abspath(f))
    if not meta: return {'ok': False, 'op': 'spectrum', 'errors': [common.msg('ex.216') % data]}
    meta = {k: v for k, v in meta.items() if k != 'key'}
    return dict(meta, ok=True, op='spectrum', data=base64.b64encode(data).decode('ascii'), errors=[])


def op_audio_match(proj, req):
    """{op:'audio_match', file, ref, in_s?, out_s?, shift?, fx?}：短片片段／旁白的參考檔匹配分析（reel_audio.reel_match：壓縮後才比、只比有聲格）→ {ok, match, report, guard, frames}。不寫專案檔（曲線由前端放進 audio_fx.match 走復原點）。"""
    import reel_audio
    try: r = reel_audio.reel_match(str(req.get('file') or ''), str(req.get('ref') or ''), req.get('in_s') or 0, req.get('out_s'), req.get('fx') if isinstance(req.get('fx'), dict) else None, shift=req.get('shift') or 0)
    except Exception as e: r = {'ok': False, 'errors': [common.msg('ex.217') % str(e)[:200]]}
    r['op'] = 'audio_match'; r.setdefault('errors', [])
    return r


def op_settings(proj, req):
    """{op:'settings', settings:{…}}：深合併進 reel/settings.json（驗證後寫回，回完整 settings）。"""
    st = req.get('settings')
    if not isinstance(st, dict): return {'ok': False, 'op': 'settings', 'errors': [common.msg('ex.218')]}
    warns = []
    merged = reel_data.clean_settings(reel_data.deep_merge(reel_data.read_settings(proj), st), warns)
    _write(reel_data.settings_path(proj), merged)
    return {'ok': True, 'op': 'settings', 'settings': merged, 'settings_file': reel_data.settings_path(proj), 'errors': [], 'warnings': warns}


def op_loudness(proj, req):
    """{op:'loudness', no_norm?}：量目前成片聲音的響度（只跑聲音、不產影像）→ {ok, integrated, true_peak, lra, max_short, max_short_t, target, pass, took_ms, mode}。"""
    import reel_audio
    spec = common.load_spec(proj); o = spec.get('output', {}); fps = o.get('fps_num', 30) / (o.get('fps_den', 1) or 1)
    media, _ = reel_data.load_media(proj, spec, thumbs=False)
    story = req.get('story')
    if not isinstance(story, list): story, _src = reel_data.load_story(proj, media, fps)
    story, warns, errs = validate(story, media, fps)
    if errs: return {'ok': False, 'op': 'loudness', 'errors': errs}
    if not story: return {'ok': False, 'op': 'loudness', 'errors': [common.msg('ex.219')]}
    settings = reel_data.read_settings(proj)
    import reel_text
    story = reel_text.fill_lead(story, reel_text.load_settings(proj))   # reelgap：成片時間軸同 reel_render＝從輸出原點起、含中間空白
    org = reel_text.origin_of(story, reel_text.load_settings(proj)); story = reel_text.rebase_story(story, org)
    ov = overlap_frames(story, fps); tot = sum(frames_list(story, fps)) - ov + gap_frames(story, fps)
    mraw = req.get('music') if isinstance(req.get('music'), list) else reel_data.read_music_doc(proj)[0]
    music = clean_music(mraw, proj)[0]
    vraw = req.get('voice') if isinstance(req.get('voice'), list) else reel_data.read_voice_doc(proj)
    voice = clean_voice(vraw, proj)[0]
    music = reel_text.shift_items(music, org, True); voice = reel_text.shift_items(voice, org, True)
    res = reel_audio.loudness(story, music, settings, media, tot / fps, fps=fps, no_norm=bool(req.get('no_norm')), proj=proj, voice=voice, spec=spec)
    res['op'] = 'loudness'; res['warnings'] = warns; res['total_s'] = round(tot / fps, 3)
    return res


def _local_backup(proj, req):
    """本機未存的編輯另存（story／music／voice／cards／layers／beat_grid）；回備份檔路徑。"""
    keep = {k: req[k] for k in ('story', 'music', 'voice', 'cards', 'layers', 'beat_grid') if k in req}
    base = time.strftime('%Y%m%d_%H%M%S'); f = common.rpath(proj, 'story.local_%s.json' % base); n = 1
    while os.path.exists(f):
        n += 1; f = common.rpath(proj, 'story.local_%s_%d.json' % (base, n))
    os.makedirs(os.path.dirname(f), exist_ok=True)
    _write(f, dict(keep, saved_at=time.strftime('%Y-%m-%dT%H:%M:%S'), note=common.msg('ex.220')))
    _prune_local_backups(os.path.dirname(f))
    return f


LOCAL_BACKUP_KEEP = 10   # sgclean：每個專案只留最近 10 份 story.local_*.json（總管定）


def _prune_local_backups(d, keep=LOCAL_BACKUP_KEEP):
    """新寫一份備份之後才清：只刪符合 story.local_*.json 的檔，依檔名時間排序，超出 keep 份的最舊者刪掉（刪不掉就略過，不影響存檔）。"""
    try:
        rx = re.compile(r'story\.local_(\d{8}_\d{6})(?:_(\d+))?\.json')
        fs = sorted((x for x in os.listdir(d) if rx.fullmatch(x)), key=lambda x: (rx.fullmatch(x).group(1), int(rx.fullmatch(x).group(2) or 1)))   # 同一秒的 _2、_3 排在無後綴之後
        for x in fs[:-keep] if keep > 0 else fs:
            try: os.remove(os.path.join(d, x))
            except OSError: pass
    except OSError: pass


class _StoryLock:
    """sgclean：故事檔「比簽章→換檔」的互斥（flock 鎖檔 <故事檔>.lock；沒有 fcntl 的平台＝不鎖，只剩 recheck）。reel_edit 之間完全互斥；別的程式不鎖＝見 _write_story_guarded 的殘留視窗。"""
    def __init__(self, sf): self.p = sf + '.lock'; self.f = None
    def __enter__(self):
        try:
            import fcntl
            self.f = open(self.p, 'a'); fcntl.flock(self.f, fcntl.LOCK_EX)
        except Exception: self.f = None
        return self
    def __exit__(self, *a):
        if self.f:
            try: self.f.close()
            except Exception: pass


def _write_story_guarded(proj, sf, obj, base_sig):
    """寫 story.json：先把新內容寫成 .tmp（fsync）→ 取鎖 → 再比一次簽章 → 才 os.replace。回寫出內容的簽章（sha1）；None＝rename 前發現被外部改過（沒寫、.tmp 已刪）。
    base_sig=None（CLI／AI 不帶）＝不比對，照舊直接換。殘留視窗：recheck 讀檔到 os.replace 之間（微秒～亞毫秒，一次 sha1＋一次 rename）；
    外部寫入者不吃我們的鎖，POSIX 沒有「內容沒變才換」的原子操作，所以不可能 100% 消除。"""
    tmp = '%s.%s.tmp' % (sf, os.urandom(4).hex()); os.makedirs(os.path.dirname(os.path.abspath(sf)), exist_ok=True)   # 專屬 tmp 名：不跟 common.save_json 的 <檔>.tmp 互踩
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1); f.flush(); os.fsync(f.fileno())
    import hashlib
    with open(tmp, 'rb') as f: wsig = hashlib.sha1(f.read()).hexdigest()   # 回傳的簽章＝自己寫出去的位元組（不重讀磁碟：之後外部再寫也不會被誤當成自己的基準）
    with _StoryLock(sf):
        if base_sig is not None and reel_data.story_sig(proj) != base_sig:
            try: os.remove(tmp)
            except OSError: pass
            return None
        _SG_HOOK_BEFORE_REPLACE()
        os.replace(tmp, sf)
    return wsig


def _SG_HOOK_BEFORE_REPLACE(): pass   # 測試掛鉤（tests/test_saveguard.py 替換它，在 recheck 與 replace 之間插入外部寫；產品不用）


def _conflict(proj, req, op):
    try: bf = _local_backup(proj, req)
    except Exception as e: return {'ok': False, 'op': op, 'errors': [common.msg('ex.221') % e], 'warnings': []}
    cres = {'ok': False, 'op': op, 'conflict': True, 'backup_file': bf, 'warnings': [], 'story_sig': reel_data.story_sig(proj)}
    try:   # 衝突只擋「故事檔」；音樂／旁白／字卡／疊加是各自的檔（沒被外部改的依據），照舊存，不然這些編輯會跟著被丟
        if 'music' in req or 'beat_grid' in req: cres.update(save_music_only(proj, req, cres))
        if 'voice' in req: _save_voice(proj, req, cres)
        if 'cards' in req: _save_cards(proj, req, cres)
        if 'layers' in req: _save_layers(proj, req, cres, None)
    except Exception as e: cres['warnings'].append('衝突時其他軌沒存到：%s' % e)
    cres['errors'] = [common.msg('ex.222') + os.path.basename(bf)]
    return cres


def op_detect(proj, req):
    """{op:'detect', file, in_s?, out_s?}：auddet 聲音偵測（削波／底噪／50-60 Hz 嗡聲；reel_audio.det_analyze，快取在 暫存/aud_det）。回 {ok, clip, noise, hum, advice}，時間是素材檔時間。只讀，不寫專案檔。"""
    import reel_audio
    f = str(req.get('file') or '')
    if not f or not os.path.isfile(f): return {'ok': False, 'op': 'detect', 'errors': [common.msg('ex.213') % f]}
    try: a, b = float(req.get('in_s') or 0), float(req.get('out_s') or 0)
    except Exception: a = b = 0.0
    r = reel_audio.det_analyze(common.load_tools()['ffmpeg'], {'file': os.path.abspath(f), 'channel': req.get('channel'), 'stream': req.get('stream')}, ss=a if a > 0 else None, t=(b - a) if b > a else None, proj=proj)
    if not r.get('ok'): return dict(r, op='detect')
    return dict(r, op='detect', advice=reel_audio.det_advice(r), errors=[])


def op_card_sense(proj, req):
    """cardb2 看畫面挑變體：{op:'card_sense', items:[{id, t（成片秒）, w, h（字卡範圍，畫布座標）, canvas:[W,H], places:[{x,y}…], tones:[…], cur}]}
    → {ok, results:[{id, place, pal, lum, busy, subj}]}。每個時間點用 reel_render --cover --preview 取一格成片畫面（含構圖），量亮度／雜亂度／主體位置（reel_text.card_pick）。只讀，不寫專案檔。"""
    import subprocess, tempfile
    from PIL import Image
    rr = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_render.py'); items = [x for x in (req.get('items') or []) if isinstance(x, dict)][:12]
    frames = {}; res = []; tmp = tempfile.mkdtemp(prefix='cardsense_')
    try:
        for it in items:
            try: t = round(max(0.0, float(it.get('t') or 0)), 2); cv = [float(it['canvas'][0]), float(it['canvas'][1])]; bw, bh = float(it.get('w') or 400), float(it.get('h') or 200)
            except Exception: res.append({'id': it.get('id'), 'error': '參數不對'}); continue
            if t not in frames:
                jp = os.path.join(tmp, 'f%d.jpg' % len(frames))
                subprocess.run([sys.executable, '-I', '-X', 'utf8', rr, '--project', proj, '--cover', '--preview', '--t', str(t), '--out', jp], capture_output=True, env=dict(os.environ, PYTHONUTF8='1'))
                try: im = Image.open(jp); im.load(); frames[t] = im
                except Exception: frames[t] = None
            if frames[t] is None: res.append({'id': it.get('id'), 'error': '取不到畫面'}); continue
            places = [{'x': float(p['x']), 'y': float(p['y'])} for p in (it.get('places') or []) if isinstance(p, dict) and 'x' in p and 'y' in p][:8]
            r = _RT.card_pick(frames[t], (cv[0], cv[1]), (bw, bh), places, [str(x) for x in (it.get('tones') or [])][:8], int(it.get('cur') or 0))
            res.append({'id': it.get('id'), 'place': r['place'], 'pal': r['pal'], 'lum': r['lum'], 'busy': r['busy'], 'subj': r['subj']})
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return {'ok': True, 'op': 'card_sense', 'results': res, 'errors': []}


def _iso6709(v):
    """'+25.0330+121.5654+012.000/' → '25.033°N 121.565°E'；讀不出來＝''。"""
    m = re.match(r'^\s*([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)', str(v or ''))
    if not m: return ''
    la, lo = float(m.group(1)), float(m.group(2))
    if abs(la) > 90 or abs(lo) > 180: return ''
    return '%.3f°%s %.3f°%s' % (abs(la), 'N' if la >= 0 else 'S', abs(lo), 'E' if lo >= 0 else 'W')


def op_card_facts(proj, req):
    """cardb2 自動填字（第 1 層，不用 AI）：用到的素材依故事順序讀拍攝日期、GPS 座標 → {ok, facts:[{kind:'date'|'place'|'name', text, t（成片秒，該素材第一次出現的位置）, media}]}。
    故事片段有 speaker 欄位才給名牌（交棒專案帶過來的）。同一天只給一次；沒有標籤就沒有（不猜）。只讀。"""
    import datetime, subprocess
    FF, FP = reel_data.tools(); sf = common.rpath(proj, 'story.json')
    try: j = common.load_json(sf)
    except Exception: return {'ok': False, 'op': 'card_facts', 'errors': ['讀不到 story.json']}
    media = {m['id']: m for m in (j.get('media') or []) if isinstance(m, dict)}; t = 0.0; seen = set(); days = set(); out = []; names = set()
    for it in j.get('story') or []:
        d = max(0.0, (float(it.get('out_s') or 0) - float(it.get('in_s') or 0)) / (float(it.get('speed') or 1) or 1)); mid = it.get('media'); m = media.get(mid)
        sp = str(it.get('speaker') or '').strip()
        if sp and sp not in names: names.add(sp); out.append({'kind': 'name', 'text': sp, 't': round(t, 3), 'media': mid})
        if m and mid not in seen and m.get('abs') and os.path.isfile(m['abs']):
            seen.add(mid)
            try: tg = (json.loads(subprocess.run([FP, '-v', 'error', '-show_entries', 'format_tags:stream_tags', '-of', 'json', m['abs']], capture_output=True, timeout=30).stdout.decode('utf-8', 'replace') or '{}').get('format') or {}).get('tags') or {}
            except Exception: tg = {}
            low = {str(k).lower(): v for k, v in tg.items()}; raw = low.get('com.apple.quicktime.creationdate') or low.get('creation_time') or ''
            try: dt = datetime.datetime.fromisoformat(str(raw).split(';')[0].strip().replace('Z', '+00:00')); dt = dt if low.get('com.apple.quicktime.creationdate') else dt.astimezone()
            except Exception: dt = None
            if dt and dt.year >= 2000 and dt.date() not in days: days.add(dt.date()); out.append({'kind': 'date', 'text': dt.strftime('%Y.%m.%d'), 't': round(t, 3), 'media': mid})
            pl = _iso6709(low.get('com.apple.quicktime.location.iso6709') or low.get('location'))
            if pl: out.append({'kind': 'place', 'text': pl, 't': round(t, 3), 'media': mid})
        t += d
    return {'ok': True, 'op': 'card_facts', 'facts': out, 'errors': []}


def run(proj, req):
    _RT.use_project(proj)   # H1：版面座標畫布依輸出規格（字卡／字幕自訂位置的範圍）
    spec = common.load_spec(proj)
    o = spec.get('output', {}); fps = o.get('fps_num', 30) / (o.get('fps_den', 1) or 1)
    if isinstance(req, list): req = {'op': 'save', 'story': req}
    op = req.get('op', 'save')
    if op == 'target': return op_target(proj, req)
    if op == 'orient': return op_orient(proj, req)
    if op == 'settings': return op_settings(proj, req)
    if op == 'shape_import':                                            # pipshape：匯入自訂形狀遮罩（PNG alpha／SVG）→ <專案>/專案檔/遮罩/；回 {mask: 檔名}
        import reel_shapes
        r = reel_shapes.import_mask(proj, req.get('file') or '')
        return dict(r, op='shape_import', errors=[r['err']] if not r.get('ok') else [], warnings=[r['warn']] if r.get('warn') else [])
    if op == 'music_add': return op_music_add(proj, req)
    if op == 'music_remove': return op_music_remove(proj, req)
    if op == 'loudness': return op_loudness(proj, req)
    if op == 'audio_probe': return op_audio_probe(proj, req)
    if op == 'spectrum': return op_spectrum(proj, req)
    if op == 'audio_match': return op_audio_match(proj, req)
    if op == 'detect': return op_detect(proj, req)
    if op == 'card_sense': return op_card_sense(proj, req)
    if op == 'card_facts': return op_card_facts(proj, req)
    if op == 'local_backup': return {'ok': True, 'op': op, 'backup_file': _local_backup(proj, req)}
    if op == 'save' and 'story' not in req and ('music' in req or 'beat_grid' in req or 'voice' in req or 'cards' in req or 'layers' in req):   # 只存音樂／旁白／字卡／疊加
        r = save_music_only(proj, req) if ('music' in req or 'beat_grid' in req) else {'ok': True, 'op': 'save', 'errors': [], 'warnings': []}
        if 'voice' in req: _save_voice(proj, req, r)
        if 'cards' in req: _save_cards(proj, req, r)
        if 'layers' in req: _save_layers(proj, req, r, None)
        return r
    if op == 'save' and req.get('base_sig') is not None and reel_data.story_sig(proj) != req.get('base_sig'):   # saveguard：前端讀入／上次寫出之後，故事檔被外部改過 → 不覆蓋；本機未存的編輯另存備份，兩邊資料都留
        return _conflict(proj, req, op)
    media, _ = reel_data.load_media(proj, spec, thumbs=False)
    story, warns, errs = validate(req.get('story'), media, fps)
    ov = overlap_frames(story, fps)                                   # 溶接重疊讓總長變短
    nfr = max(0, sum(frames_list(story, fps)) - ov + gap_frames(story, fps))
    tot = round(sum((s['out_s'] - s['in_s']) / s['speed'] + (s.get('gap_s') or 0) for s in story) - ov / fps, 3)   # reelgap：時間軸長度（含空白）
    res = {'ok': not errs, 'op': op, 'story': story, 'total_s': tot, 'frames': nfr, 'fps': round(fps, 3),
           'warnings': warns, 'errors': errs, 'story_file': None, 'cutlist_file': None}
    if errs or op != 'save': return res
    try:   # reelcard：字幕轉字卡的連結（AI／命令列只改 story 也對得上：字卡跟著那句走、連到不存在字卡的句子恢復顯示）
        own = isinstance(req.get('cards'), list); cl = req['cards'] if own else reel_data.load_cards(proj)
        if any(q.get('card') for s in story for q in s.get('captions_auto') or []):
            ns, nm = cap_card_sync(story, cl)
            if ns: warns.append('%d 句字幕連到不存在的字卡，已恢復成一般字幕' % ns)
            if nm and not own: req['cards'] = cl   # 只存 story 的呼叫：字卡位置跟著改，一起寫回 cards.json
    except Exception as e: warns.append('字幕轉字卡連結沒對到：%s' % e)
    used = {s['media'] for s in story}
    sf = common.rpath(proj, 'story.json')
    try: old = {str(x.get('id')): x for x in (common.load_json(sf).get('story') or []) if isinstance(x, dict)} if os.path.exists(sf) else {}
    except Exception: old = {}
    wsig = _write_story_guarded(proj, sf, {'version': 1, 'saved_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'fps': round(fps, 3), 'total_s': tot, 'story': story,
                'media': [{'id': m['id'], 'rel': m['rel'], 'abs': m['abs'], 'kind': m['kind']} for m in media if m['id'] in used]}, req.get('base_sig') if op == 'save' else None)
    if wsig is None:
        return _conflict(proj, req, op)   # sgclean：第一次比對之後、換檔之前又被外部改了 → 同衝突處理
    cf = os.path.join(proj, 'cutlist.json'); bak = os.path.join(proj, 'cutlist.before_reel.json')
    if os.path.exists(cf) and not os.path.exists(bak):
        try:
            if common.load_json(cf).get('source') != 'reel/story.json': shutil.copy2(cf, bak)
        except Exception: shutil.copy2(cf, bak)
    reel_data.drop_lead(proj)   # reelgap：story.json 已經是準的，舊的 settings.lead_s 拿掉
    res['story_sig'] = wsig   # 寫完立刻記：後段出例外也帶得回（否則前端簽章過期、下一次存檔誤判外部改過）
    try:
        _write(cf, to_cutlist(story, media, fps))
        res.update(story_file=sf, cutlist_file=cf)
        try:   # 剪輯習慣（2026-11-12）：同一片段（id、素材相同）入出點改了 → 記一筆 reel_trim（＋入點往後／出點往後，秒）；記錄失敗不影響存檔
            for x in story:
                o = old.get(str(x['id']))
                if not o or o.get('source') != x['source']: continue
                di, do = round(x['in_s'] - float(o.get('in_s', 0)), 3), round(x['out_s'] - float(o.get('out_s', 0)), 3)
                if abs(di) >= 0.02 or abs(do) >= 0.02:
                    common.hab_append_event(proj, {'mode': 'reel', 'kind': 'reel_trim', 'id': str(x['id']), 'text': os.path.basename(x['source']), 'in0': round(float(o['in_s']), 3), 'out0': round(float(o['out_s']), 3),
                                                     'in1': round(x['in_s'], 3), 'out1': round(x['out_s'], 3), 'd_in': di, 'd_out': do})
        except Exception as e:
            res['warnings'] = (res.get('warnings') or []) + ['剪輯習慣沒記到：%s' % e]
        if 'music' in req or 'beat_grid' in req: res.update(save_music_only(proj, req, res))
        if 'voice' in req: _save_voice(proj, req, res)
        if 'cards' in req: _save_cards(proj, req, res)
        if 'layers' in req: _save_layers(proj, req, res, story)
    except Exception as e:
        res['ok'] = False; res['errors'] = (res.get('errors') or []) + [common.msg('ex.223') % e]
    return res


def _save_layers(proj, req, res, story):
    """A5 疊加影像軌：layers → reel/layers.json（reel_layers.clean_layers；anchor 依這次存的故事重算 start_s，片段不在了就改接）。沒有東西也寫空文件。"""
    import reel_layers
    warns = []
    doc = reel_layers.clean_layers(req['layers'], warns)
    if story is None:
        sf = common.rpath(proj, 'story.json')
        try: story = (common.load_json(sf).get('story') or []) if os.path.exists(sf) else []
        except Exception: story = []
    doc = reel_layers.abs_times(story, doc, warns)
    f = common.rpath(proj, 'layers.json')
    _write(f, dict(doc, saved_at=time.strftime('%Y-%m-%dT%H:%M:%S')))
    res['layers_file'] = f; res['layers'] = doc; res['warnings'] = (res.get('warnings') or []) + warns


def _save_voice(proj, req, res):
    voice, vw, ve = clean_voice(req['voice'], proj)
    if ve: res['warnings'] = (res.get('warnings') or []) + [common.msg('ex.224') + common.msg('ex.010').join(ve)]; res['voice_errors'] = ve; return
    res['voice_file'] = write_voice(proj, voice); res['warnings'] = (res.get('warnings') or []) + vw


def cap_card_sync(story, cards):
    """reelcard 字幕轉字卡（captions_auto[].card＝字卡 id、card_dt＝字卡起點−那句起點，成片秒）：
    ①連到不存在字卡的句子拿掉連結 ②有連結的字卡起點＝那句（故事順序第一個看得到的）在成片的起點＋card_dt。
    = desktop/reel/shell.js capLinks／capLinkSync（tests/test_cap_card.py 對拍）。就地改 story、cards → (拿掉幾句連結, 動了幾張字卡)。"""
    import reel_layers
    ids = {str(c.get('id')) for c in cards or [] if isinstance(c, dict)}
    pos = {cid: t for cid, t, _ in reel_layers.layout(story)}; anc, strip = {}, 0
    for s in story:
        sp = _f(s.get('speed'), 1.0) or 1.0; a0, b0 = _f(s.get('in_s'), 0.0), _f(s.get('out_s'), 0.0)
        for q in s.get('captions_auto') or []:
            k = q.get('card') if isinstance(q, dict) else None
            if not k: continue
            if k not in ids: q.pop('card', None); q.pop('card_dt', None); strip += 1; continue
            a, b = max(a0, _f(q.get('t0'), 0.0)), min(b0, _f(q.get('t1'), 0.0))
            if b > a + 1e-6 and k not in anc: anc[k] = pos.get(str(s.get('id')), 0.0) + (a - a0) / sp + (_f(q.get('card_dt'), 0.0) or 0.0)
    moved = 0
    for c in cards or []:
        k = str(c.get('id')) if isinstance(c, dict) else ''
        if k in anc and abs(_f(c.get('start_s'), 0.0) - anc[k]) > 1e-3: c['start_s'] = round(max(0.0, anc[k]), 3); moved += 1
    return strip, moved


def _save_cards(proj, req, res):
    """字卡（kacha-44）：清單 → reel/cards.json（每張 reel_text.clean_card；id 重複或空的補 k 數字）。沒有字卡也寫空清單（刪光要能存）。"""
    import reel_text
    raw = req['cards'] if isinstance(req['cards'], list) else []
    warns, out, seen = [], [], set()
    for i, c in enumerate(raw, 1):
        x = reel_text.clean_card(c, warns, '第 %d 張字卡' % i)
        if not x: continue
        if not x['id'] or x['id'] in seen:
            n = 1
            while 'k%d' % n in seen or any(isinstance(y, dict) and str(y.get('id')) == 'k%d' % n for y in raw): n += 1
            x['id'] = 'k%d' % n
        seen.add(x['id']); out.append(x)
    f = common.rpath(proj, 'cards.json')
    _write(f, {'version': 1, 'saved_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'cards': out})
    res['cards_file'] = f; res['cards'] = out; res['warnings'] = (res.get('warnings') or []) + warns


def save_music_only(proj, req, res=None):
    old, oldg = reel_data.read_music_doc(proj)
    music, mw, me = clean_music(req['music'] if 'music' in req else old, proj)
    r = {'ok': True, 'op': 'save'} if res is None else {}
    if me:
        w = (res or {}).get('warnings', []) + ['音樂沒存：' + '；'.join(me)]
        r.update(warnings=w, music_errors=me); return r
    grid = clean_grid(req['beat_grid'] if 'beat_grid' in req else oldg, music)
    r.update(music_file=write_music(proj, music, grid), beat_grid=grid, warnings=(res or {}).get('warnings', []) + mw)
    if res is None: r.update(errors=[], music_all=full_music(proj, music))
    return r


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    PROJ, args = common.parse_project()
    if '--file' not in args: sys.exit(common.msg('ex.225'))
    try:
        req = common.load_json(args[args.index('--file') + 1])
        res = run(PROJ, req)
    except Exception as e:
        res = {'ok': False, 'errors': ['%s: %s' % (type(e).__name__, e)], 'story': [], 'total_s': 0, 'warnings': []}
    print(json.dumps(res, ensure_ascii=False))
