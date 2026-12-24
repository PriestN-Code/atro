/* N6 實驗功能（專案設定 → 系統設定 →「實驗功能」）：開關存 App 自己的設定檔（settings.json，不是專案），環境變數仍可覆蓋。預設都關（例外：機位切換看內容找斷口 2026-12-22 起預設開）。
   純函式、不碰 Electron，tests/test_exp_features.js 直接測。Python 端（core/common.py exp_switch_engine）讀同一份 settings.json 的 exp_switch_content。 */
const KEYS = { mon: 'exp_monembed', sw: 'exp_switch_content', ai: 'exp_ai_live', vs: 'exp_mon_vsync', anim: 'ai_anim', tw: 'exp_tw_hint', fast: 'exp_asr_fast' };

/* 監視器放法（A2 步 1，2026-11-26）：
   Mac 一律 under（影片放在網頁底下＝真 L2；挖洞版在 Mac 已拆掉）。唯一例外：EDITDESK_MONEMBED=off＝緊急退路（mpv 子視窗在網頁之上＋A0 避讓），只給除錯、不在設定頁出現，下一版連同舊路徑一起刪。
   Windows 不變：環境變數 EDITDESK_MONEMBED 有值就照它（'1'／'under'＝挖洞、其他＝關）；沒設才看設定檔（開＝挖洞）。
   mode：'off'｜'hole'｜'under'；src：'env'｜'setting'｜'default' */
function monMode(env, S, mac) {
  const e = env && env.EDITDESK_MONEMBED;
  if (mac) return e === 'off' ? { mode: 'off', src: 'env' } : { mode: 'under', src: 'default' };
  if (e !== undefined && e !== '') return { mode: e === '1' || e === 'under' ? 'hole' : 'off', src: 'env' };
  if (S && S[KEYS.mon] === true) return { mode: 'hole', src: 'setting' };
  return { mode: 'off', src: 'default' };
}

/* 機位切換引擎（桌面版只用來顯示狀態；實際選擇在 core/speaker_switch.py，同一套優先序：命令列 > 環境變數 EDITDESK_SWITCH_ENGINE > 專案明寫 > 設定檔（明確關＝rules） > content） */
function switchEngine(env, S) {
  const e = String((env && env.EDITDESK_SWITCH_ENGINE) || '').toLowerCase();
  if (e === 'content' || e === 'rules') return { engine: e, src: 'env' };
  if (S && S[KEYS.sw] === false) return { engine: 'rules', src: 'setting' };
  return { engine: 'content', src: S && S[KEYS.sw] === true ? 'setting' : 'default' };
}

/* AI 邊做邊演（A8，knowledge/設計_AI排片動畫_A8.md）：開＝AI／自動排片的結果一步一步在時間軸上演出來、不凍結畫面；關（預設）＝照舊（凍結＋事後重播）。環境變數 EDITDESK_AI_LIVE（1／0）有設就以它為準；改了馬上生效（不用重開） */
function aiLive(env, S) {
  const e = String((env && env.EDITDESK_AI_LIVE) || '');
  if (e === '1' || e === '0') return { on: e === '1', src: 'env' };
  if (S && S[KEYS.ai] === true) return { on: true, src: 'setting' };
  return { on: false, src: 'default' };
}

/* AI 操作動畫（aianim，2026-12-03 作者：AI 回合結束「像跑回歸測試那樣」一步步演出來，可在設定關掉）：預設開；設定檔存 false＝使用者關掉；環境變數 EDITDESK_AI_ANIM（1／0）有設就以它為準。改了馬上生效 */
function aiAnim(env, S) {
  const e = String((env && env.EDITDESK_AI_ANIM) || '');
  if (e === '1' || e === '0') return { on: e === '1', src: 'env' };
  if (S && S[KEYS.anim] === false) return { on: false, src: 'setting' };
  return { on: true, src: 'default' };
}

/* 台語句子提示（twimpl，2026-12-07 作者核准；core/tw_hint.py）：開＝逐字稿跑完再用 Breeze-ASR-26 逐句聽一次，像台語的句子標「台語・待確認」並給華語建議；關（預設）＝完全不走新程式。
   環境變數 EDITDESK_TW_HINT（1／0）有設就以它為準；下次跑逐字稿生效（不用重開）。Python 端 core/common.py exp_tw_hint 同一套。這版只有 Mac（Windows 晚一版） */
function twHint(env, S) {
  const e = String((env && env.EDITDESK_TW_HINT) || '');
  if (e === '1' || e === '0') return { on: e === '1', src: 'env' };
  if (S && S[KEYS.tw] === true) return { on: true, src: 'setting' };
  return { on: false, src: 'default' };
}

/* 快速辨識（asrfast，2026-12-07 作者同意 asrpick 報告方案 ③；core/asr_qwen.py FAST_REPO）：開＝逐字稿改用小顆 Qwen3-ASR-0.6B、60 秒一段、8 段一起辨識（快約三倍、錯字多一些）；關（預設）＝完全不走新程式。
   環境變數 EDITDESK_ASR_FAST（1／0）有設就以它為準；下次跑逐字稿生效（不用重開）。Python 端 core/common.py exp_asr_fast 同一套。這版只有 Mac（Windows 晚一版） */
function asrFast(env, S) {
  const e = String((env && env.EDITDESK_ASR_FAST) || '');
  if (e === '1' || e === '0') return { on: e === '1', src: 'env' };
  if (S && S[KEYS.fast] === true) return { on: true, src: 'setting' };
  return { on: false, src: 'default' };
}

/* 監視器 vsync 送格：Mac＝swift2（內部開發報告）；Windows＝wa1 路 A（mpvhost＋共享貼圖，內部開發報告，同一個開關）。Mac：開＝載自編 libmpv（runtime/mon_vsync，mpv master＋libplacebo patch）＋MonVsync dylib，
   照影格顯示時間挑 vsync、CAMetalLayer 指定那一次 vsync 上屏（D1：2026-11 起預設開）；關＝Homebrew libmpv、mpv 自己的視窗（完全不變）。啟動時決定（要重開）。
   環境變數 EDITDESK_MON_VSYNC（1／0）有設就以它為準（測試用）；設定檔存 false＝使用者關掉。溶接 B（XF2）另有退路 EDITDESK_XF2=off */
function monVsync(env, S, mac) {
  const e = String((env && env.EDITDESK_MON_VSYNC) || '');
  if (e === '1' || e === '0') return { on: e === '1', src: 'env' };
  if (S && S[KEYS.vs] === false) return { on: false, src: 'setting' };   /* D1 改預設：沒存＝開；使用者關過才存 false；舊版存的 true 照舊算開 */
  if (S && S[KEYS.vs] === true) return { on: true, src: 'setting' };
  return { on: true, src: 'default' };
}

/* mvfix（2026-12-01）：Mac 挑 libmpv。vsync 開＋有 mon_vsync 資料夾＝先試載自編 libmpv（load 丟例外＝相依缺，例如沒裝 Homebrew 而舊版 mon_vsync 寫死 /opt/homebrew）；
   載不起來＝回 fail（原因，短句給設定頁）＋改用一般 libmpv（others：全包版 Resources/bundle、Homebrew…）＝這次走 W 路、不走溶接 B。純函式：load／exists 由呼叫端給（main.js 用 koffi.load、fs.existsSync），測試可替換。
   fail 已有值（同一次執行已失敗過）就不再試。回 { path, vs:這次是否走 mon_vsync, fail, err:完整錯誤（記 log） } */
function monVsLib(o) {
  o = o || {}; let fail = o.fail || '', err = '';
  if (o.want && o.dir && !fail) {
    const p = String(o.dir).replace(/\/+$/, '') + '/libmpv.2.dylib';
    try { o.load(p); return { path: p, vs: true, fail: '', err: '' }; } catch (e) {
      err = String((e && e.message) || e); const m = /Library not loaded: ?(\S+)/.exec(err);
      fail = m ? '缺少相依函式庫 ' + m[1].split('/').pop() + '（' + m[1] + '）' : err.split('\n')[0].slice(0, 160);
    }
  }
  for (const x of o.others || []) { try { if (x && o.exists(x)) return { path: x, vs: false, fail, err }; } catch (e) {} }
  return { path: '', vs: false, fail, err };
}

/* 給設定頁（Mac 不顯示監視器這一列：Mac 固定 under）：on＝開關目前的值（設定檔）、env＝被環境變數蓋住（開關仍可存，但這次執行以環境變數為準）、active＝這次實際生效、restart＝改了要重開才生效 */
function state(env, S, mac, started) {
  const m = monMode(env, S, mac), sw = switchEngine(env, S), ai = aiLive(env, S), vs = monVsync(env, S, mac);
  const monWant = monMode({}, S, mac).mode !== 'off';
  return {
    mac: !!mac,
    mon: { on: !!(S && S[KEYS.mon] === true), env: m.src === 'env', active: m.mode, restart: started ? ((started.mon !== m.mode)) : false, want: monWant },
    sw: { on: !(S && S[KEYS.sw] === false), env: sw.src === 'env', active: sw.engine },
    anim: { on: aiAnim({}, S).on, env: aiAnim(env, S).src === 'env', active: aiAnim(env, S).on },
    ai: { on: !!(S && S[KEYS.ai] === true), env: ai.src === 'env', active: ai.on },
    tw: { on: !!(S && S[KEYS.tw] === true), env: twHint(env, S).src === 'env', active: twHint(env, S).on },
    fast: { on: !!(S && S[KEYS.fast] === true), env: asrFast(env, S).src === 'env', active: asrFast(env, S).on },
    vs: { on: monVsync({}, S, mac).on, env: vs.src === 'env', active: started && started.vs != null ? !!started.vs : vs.on, restart: started && started.vs != null ? (!!started.vs !== vs.on) : false, fail: (started && started.vsFail) || '' },   /* mvfix：fail＝這次 mon_vsync 的 libmpv 載不起來的原因（設定頁顯示） */
  };
}

function setFlag(S, which, on) {
  if (!KEYS[which]) return false;
  if (which === 'vs' || which === 'anim') { if (on) delete S[KEYS[which]]; else S[KEYS[which]] = false; return true; }   /* vs／anim 預設開：開＝刪鍵（回預設）、關＝存 false */
  if (on) S[KEYS[which]] = true; else delete S[KEYS[which]];
  return true;
}

/* 還沒開放的功能（eqsel 第三部分，作者 2026-11-29「外掛還沒開放」「Artlist 目前還不接入，先隱藏」）：關＝介面不顯示、背景不啟動（外掛：左欄／直式分頁／訪談分頁的入口、AI 操作指南的外掛段；
   Artlist：聲音面板頂端那列、右欄 Claude 不掛 Artlist MCP、下載資料夾監看不啟動）。程式都不刪：之後開放＝把這裡改 true（一處）。
   測試用環境變數 EDITDESK_UNRELEASED＝逗號分隔（plugin,artlist）或 all：打開後照常跑外掛／Artlist 的測試 */
const UNRELEASED = { plugin: false, artlist: false };
function feat(env) {
  const e = String((env && env.EDITDESK_UNRELEASED) || '').toLowerCase().split(/[,\s]+/).filter(Boolean), out = {};
  for (const k of Object.keys(UNRELEASED)) out[k] = UNRELEASED[k] === true || e.includes(k) || e.includes('all');
  return out;
}

module.exports = { KEYS, UNRELEASED, feat, monMode, switchEngine, aiLive, aiAnim, twHint, asrFast, monVsync, monVsLib, state, setFlag };
