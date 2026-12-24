/* fixmac（2026-12-07）：edlcrop.lua 寫 glsl-shader-opts 的競態測試（同 reeltest rot59 那一類）。
   以前 colApply（訪談機位調色）是「讀整張 glsl-shader-opts → 改調色鍵 → 整張寫回」：讀跟寫是兩次呼叫，
   中間別人（App 的 monitor.js shSend 送 kg_rot、卡片鍵）剛寫的值會被舊表蓋回。
   作法：開一個 CLI mpv（無畫面、無聲），載 edlcrop.lua＋一支驅動 Lua（mpv 每支腳本各自一條執行緒＝真的併發）：
     驅動端一邊連續送 `script-message-to edlcrop color 0 <字串>`（兩種鍵集合輪流＝每次都會換鍵、也會 remove），
     一邊自己 `change-list add kt_x=i`，寫完馬上讀回；讀到比 i 小＝被 edlcrop 用舊表蓋回（競態重現）。
   最後再查：kt_x＝最後的值、k[cnlv]_ 鍵剛好是最後那台的鍵（舊鍵拿乾淨）。
   用法：node tests/test_edlcrop_race.js [edlcrop.lua 路徑（預設 desktop/reel/edlcrop.lua；給舊版可看到重現，檔名必須是 edlcrop.lua＝mpv 腳本名）]
   修前實測（ca6659d1 版 colApply）：每輪 clobbered 9～14；修後 0。
   找不到 mpv＝跳過（tools.json 的 mpv，或環境變數 MPV）。 */
const fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const root = path.join(__dirname, '..');
const lua = path.resolve(process.argv[2] || path.join(root, 'desktop', 'reel', 'edlcrop.lua'));
let mpv = process.env.MPV || '';
if (!mpv) { try { const T = JSON.parse(fs.readFileSync(path.join(root, 'tools.json'), 'utf8')); const P = T.profiles || {}; for (const k of Object.keys(P)) { const m = P[k] && P[k].mpv; if (m && fs.existsSync(m.replace(/^~/, os.homedir()))) { mpv = m.replace(/^~/, os.homedir()); break; } } } catch (e) {} }
if (!mpv) mpv = 'mpv';
const N = 8000;   /* 40×200 批：最後一批（c＝199，單數）送的是 A */
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'edlrace-'));
const drv = path.join(tmp, 'edlrace.lua');
fs.writeFileSync(drv, `
local utils = require 'mp.utils'
local A = 'kc_on=1,kc_rs=0.1,kn_on=1,kn_gr=1.2,kv_k=0.5'
local B = 'kc_on=1,kc_rs=0.2,kl_ext=1'
local function keys(s) local t = {} for k in string.gmatch(s, '([^,=]+)=') do t[k] = true end return t end
local started = false
local function out(r) print('RESULT ' .. utils.format_json(r)); mp.commandv('quit', r.ok and 0 or 3) end
local function run()
  -- 段表（一段、機位 0）＋調色表，讓 edlcrop 的 ccur 指到機位 0；之後 color 0 <字串> 會直接 colApply
  mp.commandv('script-message-to', 'edlcrop', 'colors', '["kc_on=0"]')
  mp.commandv('script-message-to', 'edlcrop', 'segs', '[{"a":0,"m":0}]')
  local clob, minSeen, i = 0, nil, 0
  local function chunk()   -- 每批：送一次換調色（A／B 輪流）＋自己連寫 40 次 kt_x；分批＝edlcrop 的事件佇列不會滿（滿了 mpv 會丟訊息）
    local c = math.floor(i / 40)
    mp.commandv('script-message-to', 'edlcrop', 'color', '0', (c % 2 == 1) and A or B)
    for _ = 1, 40 do
      i = i + 1
      mp.commandv('change-list', 'glsl-shader-opts', 'add', 'kt_x=' .. i)
      local o = mp.get_property_native('glsl-shader-opts') or {}
      local v = tonumber(o.kt_x) or 0
      if v < i then clob = clob + 1; if not minSeen or (i - v) > minSeen then minSeen = i - v end end
    end
    if i < ${N} then mp.add_timeout(0, chunk); return end
    local last, same, waited = nil, 0, 0
    local function fin()   -- 等 edlcrop 把排隊的訊息做完（表連續 0.5 秒不變，最多 15 秒）
      local o = mp.get_property_native('glsl-shader-opts') or {}
      local s = utils.format_json(o)
      if s == last then same = same + 1 else same = 0; last = s end
      waited = waited + 1
      if same < 5 and waited < 150 then mp.add_timeout(0.1, fin); return end
      local want = keys(A)
      local extra, miss = {}, {}
      for k in pairs(o) do if k:match('^k[cnlv]_') and not want[k] then extra[#extra + 1] = k end end
      for k in pairs(want) do if o[k] == nil then miss[#miss + 1] = k end end
      local fin = tonumber(o.kt_x) or 0
      out({ ok = clob == 0 and fin == ${N} and #extra == 0 and #miss == 0, clobbered = clob, maxBack = minSeen, final = fin, extra = extra, miss = miss })
    end
    fin()
  end
  mp.add_timeout(0.3, chunk)
end
mp.register_event('file-loaded', function() if not started then started = true; mp.set_property_bool('pause', true); mp.add_timeout(0.2, run) end end)
mp.add_timeout(30, function() out({ ok = false, error = 'timeout' }) end)
`);
const r = cp.spawnSync(mpv, ['--no-config', '--idle=no', '--vo=null', '--ao=null', '--mute=yes', '--really-quiet=no', '--msg-level=all=warn,edlrace=info',
  '--script=' + lua, '--script=' + drv, 'av://lavfi:testsrc=s=64x64:r=30:d=600'], { encoding: 'utf8', timeout: 60000 });
fs.rmSync(tmp, { recursive: true, force: true });
if (r.error && r.error.code === 'ENOENT') { console.log('跳過：找不到 mpv'); process.exit(0); }
const line = String(r.stdout || '').split('\n').find(l => l.includes('RESULT '));
if (!line) { console.error('✗ 沒有結果', r.status, String(r.stdout).slice(-400), String(r.stderr).slice(-400)); process.exit(1); }
const res = JSON.parse(line.slice(line.indexOf('RESULT ') + 7));
const pass = !!res.ok;
console.log((pass ? '✓' : '✗') + ' edlcrop 調色換鍵不蓋掉別人的 glsl-shader-opts（' + N + ' 次）：' + JSON.stringify(res));
process.exit(pass ? 0 : 1);
