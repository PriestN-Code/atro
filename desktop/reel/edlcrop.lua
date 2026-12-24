-- 短片 EDL 段界換構圖（#17，2026-11-11）：連續播放是一個 mpv EDL，mpv 不能逐段指定 video-crop；
-- App 收 time-pos 事件再換＝新段第一格已經用舊裁切顯示（不同尺寸的檔＝舊框不合法＝閃一格全畫面）。
-- 這支在 mpv 裡面跟著 time-pos 換，少掉 IPC 來回。App（reel/monitor.js）載入 EDL 後送段表：
--   script-message-to edlcrop segs '[{"a":EDL起點秒,"c":"zoom,pan-x,pan-y"或null}, ...]' <loadfile 回的 playlist_entry_id>
--   script-message-to edlcrop crop <段索引0起> <zoom,pan-x,pan-y>     （播放中改構圖）
-- P4（2026-11-17）：值從 video-crop 的 WxH+X+Y 改成 video-zoom,video-pan-x,video-pan-y。video-crop 是畫面參數，段界一換 VO 就整個 reconfig＝停格 100ms 以上；
--   zoom／pan 是 VO 選項、不 reconfig（monitor.js cropZP）。播放中 mpv 不重畫目前這格（下一格快到了），新值從下一格開始＝跟原本 video-crop 一樣在段界那格換好。
-- 換檔（start-file）清空段表，但段表若是給「正要開始的這個檔」（id 相同）就留著：App 在 loadfile 後立刻送段表，常比 start-file 先到（#26：被清掉＝段界不換構圖＝畫面置中）；mpv 沒有 Lua 時 App 照舊用事件換（user-data/edlcrop/ready 讀不到）。
-- 0.5.87 磨皮 BETA：段表每段可帶 k＝磨皮 shader 的片段列（core/skin.py rows；-1＝這段不磨），段界跟構圖同一時間（提早 1.5 格）
--   用 change-list glsl-shader-opts append sk_row=k 只改這一個鍵（其他 kgrot 參數不動）；App（monitor.js shSend）之後也會送同一個值。
-- compose（0.5.87 構圖重設計）：卡片／完整段走「拉伸路徑」——c 多兩個值 scale-x,scale-y（填滿段＝1,1）；段表每段可帶 f＝kgrot.glsl 的卡片參數
--   （{kz_x0=…, ks_x0=…, kf_r=…}；故事裡有拉伸段時每段都帶，填滿段＝預設值），段界跟 sk_row 合併成「一次」寫 glsl-shader-opts（change-list add 只換這幾個鍵），
--   其他鍵（旋轉、調色）不動。`crop` 訊息第三個參數＝這段新的 f（JSON）。
local utils = require 'mp.utils'
local segs, cur, sid, pid, skc = nil, nil, nil, nil, nil   -- sid＝段表給哪個 playlist entry；pid＝正在播的；skc＝上次寫的 sk_row
-- intcol（2026-11-30，訪談機位調色）：訪談的「目前剪輯」也是一條 EDL，換機位＝換段；網頁收事件再換調色＝新段第一、二格還是上一台的顏色。
--   段表每段可帶 m＝機位索引（0 起；-1＝黑畫面／沒有機位＝不調色）；調色表另外送（一小時訪談段表很大，拖拉桿時只改一台那一筆）：
--   script-message-to edlcrop colors '["kc_on=0", "kc_on=1,kn_on=1,…", …]'   每台一筆 kgrot.glsl 調色參數（＝TLSHARED.KC.forColor），索引＝m
--   script-message-to edlcrop color <m> <字串>                               拖動中只改那一台（正在播那台＝立刻寫）
--   段界（同樣提早 1.5 格）把 glsl-shader-opts 裡 kc_／kn_／kl_／kv_ 開頭的鍵換成那台的字串（其他 kgrot 參數不動）；跟上次寫的一樣就不寫（同一台連續段不送）。
--   短片的段表沒有 m、也不送 colors：行為不變。
local cols, cm = nil, nil   -- cols＝調色表（1 起）；cm＝上次寫進去的調色字串
local csw, cv, ccur = {}, nil, nil   -- 換調色紀錄（最後 64 筆 {t＝當時 time-pos, k＝段}；user-data/edlcrop/csw，測試讀）；ccur＝調色目前用的段
local CAHEAD = 1.5   -- 調色提早幾格（螢幕錄影量測後定，見 內部開發報告）

local function colApply(s, k)
    s = s or 'kc_on=0'
    if s == cm then return end
    cm = s
    if k then csw[#csw + 1] = {t = cv, k = k}; if #csw > 64 then table.remove(csw, 1) end; mp.set_property('user-data/edlcrop/csw', utils.format_json(csw)) end
    -- fixmac（2026-12-07）：同 rot59，不再「讀整張→改→整張寫回」（中間 App 送的 kg_rot／卡片鍵會被舊表蓋回）。
    --   先 change-list add 寫這台的鍵（一個指令、其他鍵不動），再把「上一台有、這台沒有」的 kc_／kn_／kl_／kv_ 鍵逐一 remove（只動調色鍵）。
    --   讀表只用來找要拿掉的舊鍵，不寫回。mpv 太舊不支援 remove（＜0.36）才退回舊寫法。
    local new, kv = {}, {}
    for kk, vv in string.gmatch(s, '([^,=]+)=([^,]*)') do new[kk] = true; kv[#kv + 1] = kk .. '=' .. vv end
    if #kv > 0 then mp.commandv('change-list', 'glsl-shader-opts', 'add', table.concat(kv, ',')) end
    local o = mp.get_property_native('glsl-shader-opts') or {}
    for kk in pairs(o) do
        if kk:match('^k[cnlv]_') and not new[kk] and not mp.commandv('change-list', 'glsl-shader-opts', 'remove', kk) then
            local o2 = mp.get_property_native('glsl-shader-opts') or {}
            for k2 in pairs(o2) do if k2:match('^k[cnlv]_') and not new[k2] then o2[k2] = nil end end
            mp.set_property_native('glsl-shader-opts', o2)
            break
        end
    end
end
local function colOf(k)
    local m = segs and segs[k] and segs[k].m
    if type(m) ~= 'number' or not cols then return nil end
    return cols[math.floor(m) + 1] or 'kc_on=0'
end

local function apply(v)
    if not segs or type(v) ~= 'number' or (sid and sid ~= pid) then return end
    local fps = mp.get_property_number('container-fps') or 30
    -- 播放中提早 1.5 格換：time-pos 更新時那一格已經畫好，等看到新段才換一定晚一格（實測 0.5 格／不提早＝接點 2～5 張錯框，1.5 格＝0）。
    -- 舊段最後一格已畫好，換裁切不會重畫它（下一格已在 VO 佇列）。暫停（逐格）不提早：停在舊段最後一格要是舊構圖。
    local paused = mp.get_property_bool('pause')
    local ahead = paused and 0 or (fps > 0 and 1 / fps or 0.033) * 1.5
    if cols then   -- intcol：調色有自己的提早量（cahead 格；user-data/edlcrop/cahead 可改，測試用）
        local ca = tonumber(mp.get_property('user-data/edlcrop/cahead') or '') or CAHEAD
        local kc = 1
        for i = 2, #segs do if v >= segs[i].a - (paused and 0 or (fps > 0 and 1 / fps or 0.033) * ca) - 0.0001 then kc = i else break end end
        if kc ~= ccur then ccur = kc; local cs = colOf(kc); if cs then cv = v; colApply(cs, kc) end end
    end
    local k = 1
    for i = 2, #segs do
        if v >= segs[i].a - ahead - 0.0001 then k = i else break end
    end
    if k == cur then return end
    cur = k
    local sk, f = segs[k].k, segs[k].f
    if type(f) == 'table' then
        -- redtriage（2026-12-06）：不再「讀整張→改→整張寫回」：讀跟寫是兩次呼叫，中間 App 剛送的 kg_rot（monitor.js shSend）會被舊表蓋回，
        -- App 又有 shKey 快取不重送＝卡片段旋轉偶發整個不見（reeltest rot59 frame 雙峰：13.6／30.2）。change-list add＝一個指令只換這幾個鍵、其他鍵不動。
        local kv = {}
        for kk, vv in pairs(f) do kv[#kv + 1] = kk .. '=' .. tostring(vv) end
        if type(sk) == 'number' then skc = sk; kv[#kv + 1] = 'sk_row=' .. math.floor(sk) end
        if #kv > 0 then mp.commandv('change-list', 'glsl-shader-opts', 'add', table.concat(kv, ',')) end
    elseif type(sk) == 'number' and sk ~= skc then skc = sk; mp.commandv('change-list', 'glsl-shader-opts', 'append', 'sk_row=' .. math.floor(sk)) end
    local c = segs[k].c
    if type(c) ~= 'string' then return end
    local z, x, y, rest = c:match('^([^,]+),([^,]+),([^,]+),?(.*)$')
    if not z then return end
    local sx, sy = rest:match('^([^,]+),([^,]+)$')
    mp.set_property('video-zoom', z); mp.set_property('video-pan-x', x); mp.set_property('video-pan-y', y)
    if sx then mp.set_property('video-scale-x', sx); mp.set_property('video-scale-y', sy) end
end

mp.register_script_message('segs', function(j, id)
    local t = utils.parse_json(j or '')
    segs = (type(t) == 'table' and #t > 0) and t or nil
    sid = tonumber(id)
    cur = nil; skc = nil; cm = nil; ccur = nil
    apply(mp.get_property_number('time-pos'))
end)
mp.register_script_message('colors', function(j)
    local t = utils.parse_json(j or '')
    cols = type(t) == 'table' and t or nil; cm = nil
    if ccur then local cs = colOf(ccur); if cs then colApply(cs) end end
end)
mp.register_script_message('color', function(i, s)
    i = tonumber(i); if not cols or not i then return end
    cols[i + 1] = s
    if ccur and segs and segs[ccur] and segs[ccur].m == i then colApply(s) end
end)
mp.register_script_message('crop', function(i, c, f)
    local s = segs and segs[(tonumber(i) or -1) + 1]
    if s then s.c = c; if f and f ~= '' then local t = utils.parse_json(f); if type(t) == 'table' then s.f = t end end end
end)
mp.register_event('start-file', function(e)
    pid = e and e.playlist_entry_id
    cur = nil; cm = nil; ccur = nil
    if not (sid and sid == pid) then segs, sid = nil, nil end
end)
mp.observe_property('time-pos', 'number', function(_, v) apply(v) end)
mp.set_property('user-data/edlcrop/ready', 'yes')
