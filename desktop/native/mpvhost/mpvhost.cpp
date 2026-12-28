// mpvhost：Windows 監視器路 A（wa1，實驗開關 exp_mon_vsync／EDITDESK_MON_VSYNC）。
// 獨立程序（mpv 當掉不拖垮 App）：載 libmpv，render API（D3D11＋gpu-next）畫進共享貼圖（NT handle，複製進 Electron 主程序），
// Electron sharedTexture 匯入後送到網頁的 <canvas>＝監視器變成一般 DOM（真 L2，浮層不再被蓋）。
// 指令／屬性照舊走 mpv 的 JSON IPC（選項 --input-ipc-server），App 的 mpvCmd 不用改。
//
// 用法：mpvhost.exe <electronPid> [mpv 選項 --k=v | --k | --no-k ...]
//   --wid／--vo／--force-window／--input-ipc-server 由本程式處理（vo=libmpv；render context 建好才開 force-window 與 IPC）。
// stdout（一行一個 JSON）：
//   {"tex":g,"w":W,"h":H,"fmt":"rgba|bgra","handles":[...]}   新一組貼圖（第 g 代；handle 已複製進 electronPid）
//   {"f":n,"g":g,"s":slot,"tt":epochMs}                   第 n 格畫好在第 g 代第 slot 格；tt＝mpv 目標顯示時間（epoch ms，0＝沒有／重畫）
//   {"log":"..."}  {"err":"..."}  {"bye":1}
// stdin：rel <g> <slot>（網頁用完還格）｜size <W> <H>（監視器像素大小變了）｜redraw｜quit
// 熱路徑不同步呼叫 mpv_get_property（要拿核心鎖，核心忙時卡幾 ms＝晚送；wa1 段 1）。
//
// s3win 溶接第二路（方案 B；設計 內部開發報告、Mac 版 desktop/native/monvsync/MonVsync.swift 的 Xf 類、Windows spike 內部開發報告）：
//   選項 --xf2-ipc=<pipe> 才建 M2（第二個 mpv 核心＋第二個 render context，同一個 D3D11 device、同一條 render 執行緒；常駐不毀）；
//   --xf2-opt=k=v（可多個）＝M2 的 mpv 選項（main.js 給：沒聲音、vd-queue 關…）。沒給 --xf2-ipc＝跟以前逐字一樣。
//   M2 載 monitor.js 的「早切」EDL（main.js 經 M2 自己的 IPC 送 loadfile／edlcrop 段表）；混色在這裡：主路畫好那格（pts＝mpv-render-frame-pts.patch）
//   查表得 k/n，跟 M2 畫好的那格在編碼值上線性混（＝輸出 xfade=fade），混好的就是送給網頁那張共享貼圖（彈出也有）。
//   stdin 多：xfplan <fps> <件數> ＋ 每件一行 xfd <sd> <n> <k/n 主路秒 M2秒 ×n> |<glsl-shader-opts> ＋ xfend｜xfon 0|1｜xfstats｜xfsnap <png 路徑>
//   stdout 多：{"xf2":1}（M2 好了）｜{"xf2":0,"err":..}｜{"xfstats":{...}}｜{"xfsnap":code,"file":..}
//
// winfix69（2026-12-07，patha68 建議）卡住自動紀錄：播放中（pause=no、沒到結尾）time-pos N 秒沒動 → 印一次 {"stall":{...}}（render 執行緒狀態、
//   最後一格的 target_time／VSYNC_DUE、上屏回報格線〔網頁回報的 shown 格號／上屏時間／vsync 週期〕、格數計數），再非同步問 mpv vo 統計 → {"stall_vo":{...}}。
//   同一次卡住只印一次（time-pos 再動才重新武裝）。只記錄，不改播放。選項 --stall-dump=<秒>（預設 10；0＝關）。
//   監看在另一條執行緒、不同步呼叫 mpv（核心卡住也照樣印得出來）；vo 統計用 async，render 執行緒卡住時就只有 {"stall"}（＝卡在 render 那邊）。
//   自編 libmpv vo.c 內部的 vsync_grid 沒有對外屬性，這裡記的是主機端看得到的同一組輸入（target_time／due／上屏回報）。
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d11_1.h>
#include <dxgi1_2.h>
#include <cstdio>
#include <cstdarg>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <atomic>
#include <thread>
#include <mutex>
#include <map>
#include <array>
#include <cmath>
#include <d3dcompiler.h>
#include <wincodec.h>
#include <mpv/client.h>
#include <mpv/render.h>
#include <mpv/render_d3d11.h>

static HANDLE g_ev;
static void on_wakeup(void*) { SetEvent(g_ev); }
static std::string u8(const wchar_t* w) {
    int n = WideCharToMultiByte(CP_UTF8, 0, w, -1, nullptr, 0, nullptr, nullptr);
    std::string s(n ? n - 1 : 0, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w, -1, s.data(), n, nullptr, nullptr);
    return s;
}
static double now_ms() {  // epoch ms（＝Chromium performance.timeOrigin+now()）
    FILETIME ft; GetSystemTimePreciseAsFileTime(&ft);
    ULARGE_INTEGER u; u.LowPart = ft.dwLowDateTime; u.HighPart = ft.dwHighDateTime;
    return (double)(u.QuadPart - 116444736000000000ULL) / 10000.0;
}
static std::mutex g_out;
static void out(const char* fmt, ...) {
    std::lock_guard<std::mutex> lk(g_out);
    va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); fflush(stdout);
}
static std::string jesc(std::string t) {
    std::string o; for (char c : t) { if (c == '"' || c == '\\') o += '\''; else if (c == '\n' || c == '\r' || c == '\t') o += ' '; else o += c; } return o;
}

struct Ring {
    int gen = 0, W = 0, H = 0;
    std::vector<ID3D11Texture2D*> tex;
    std::vector<std::atomic<int>*> busy;
};
static const int NS = 4;
static ID3D11Device* dev; static ID3D11DeviceContext* ctx; static HANDLE tproc;
static ID3D11Texture2D* scratch; static int scratchW, scratchH;
// 貼圖格式：RGBA8＋UAV（libplacebo 在沒有影片時要「清畫面」＝blit_dst，D3D11 包裝時 BGRA 沒有 UAV 就不給 blit_dst；RGBA8 typed UAV 每張卡都支援）；建不起來才退回 BGRA
static bool g_rgba = true;
static int g_block = 0;   // BLOCK_FOR_TARGET_TIME（預設 0：網頁端照目標時間挑 vsync）
// 上屏回報（兩平台共用 patch desktop/native/monvsync/mpv-render-present-feedback.patch）：網頁算出每格實際上屏的 vsync 時間回報過來，
// 主機轉成 mpv 時鐘呼叫 mpv_render_context_report_presented → VO 建 vsync 格線、target_time 變成該上屏的 vsync（VSYNC_DUE）、display-fps 有值。
// 用 GetProcAddress 取：沒套 patch 的 libmpv 沒有這支＝不回報，其餘照舊。
typedef void (*rp_fn)(mpv_render_context*, int64_t, int64_t, int64_t);
static rp_fn g_rp = nullptr;
static std::mutex g_km; static int64_t g_key[64];   // 第 f 格（f%64）送出時的原始 target_time（回報用的鍵）
// winfix69 卡住紀錄（監看執行緒只讀這些 atomic，不碰 mpv 同步 API）
static double g_stallSec = 10;
static const double NOPTS0 = -1e300;
static std::atomic<int> g_rs{ 0 }; static std::atomic<double> g_rsAt{ 0 };   // render 執行緒：0 等喚醒 1 處理 mpv 事件 2 render() 3 等 GPU 4 report_swap 5 其他（畫格前準備）
static inline void rstate(int v) { g_rs = v; g_rsAt = now_ms(); }
static std::atomic<double> g_tpos{ NOPTS0 }, g_tposAt{ 0 }; static std::atomic<bool> g_paused{ true }, g_eof{ false };
static std::atomic<long> g_frames{ 0 }, g_renders{ 0 }, g_scratchN{ 0 };
static std::atomic<double> g_lastTT{ 0 }, g_lastAt{ 0 }, g_lastRm{ 0 }, g_lastGm{ 0 }; static std::atomic<int> g_lastDue{ 0 }; static std::atomic<long long> g_lastRawTT{ 0 };
static std::atomic<int> g_shownF{ -1 }; static std::atomic<double> g_shownT{ 0 }, g_shownV{ 0 }, g_shownAt{ 0 };
static std::mutex g_mm;   // 監看執行緒送 async 要求時拿著；結束時先拿到它再設 quit 才釋放 mpv
static const char* VO_PROPS[] = { "frame-drop-count", "decoder-frame-drop-count", "vo-delayed-frame-count", "mistimed-frame-count", "vsync-ratio", "vsync-jitter",
    "display-fps", "estimated-display-fps", "estimated-vf-fps", "container-fps", "avsync", "total-avsync-change", "video-sync", "core-idle", "paused-for-cache", "seeking",
    "demuxer-cache-duration", "audio-pts", "playback-time", "time-pos", "pause", "eof-reached" };
static const int NVO = (int)(sizeof VO_PROPS / sizeof VO_PROPS[0]);
#ifndef MPV_RENDER_FRAME_INFO_VSYNC_DUE
#define MPV_RENDER_FRAME_INFO_VSYNC_DUE (1 << 4)
#endif

static bool makeRing(Ring& r, int gen, int W, int H) {
    r.gen = gen; r.W = W; r.H = H; std::string hs;
    for (int i = 0; i < NS; i++) {
        D3D11_TEXTURE2D_DESC td{}; td.Width = W; td.Height = H; td.MipLevels = 1; td.ArraySize = 1;
        td.Format = g_rgba ? DXGI_FORMAT_R8G8B8A8_UNORM : DXGI_FORMAT_B8G8R8A8_UNORM; td.SampleDesc.Count = 1; td.Usage = D3D11_USAGE_DEFAULT;
        td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE | (g_rgba ? D3D11_BIND_UNORDERED_ACCESS : 0);
        td.MiscFlags = D3D11_RESOURCE_MISC_SHARED | D3D11_RESOURCE_MISC_SHARED_NTHANDLE;
        ID3D11Texture2D* t = nullptr; HRESULT hr = dev->CreateTexture2D(&td, nullptr, &t);
        if (FAILED(hr) && g_rgba && i == 0) { g_rgba = false; out("{\"log\":\"RGBA8+UAV 共享貼圖建不起來（0x%08lx），改 BGRA\"}\n", hr); return makeRing(r, gen, W, H); }
        if (FAILED(hr)) { out("{\"err\":\"CreateTexture2D 0x%08lx %dx%d\"}\n", hr, W, H); return false; }
        IDXGIResource1* r1 = nullptr; t->QueryInterface(__uuidof(IDXGIResource1), (void**)&r1);
        HANDLE h = nullptr; hr = r1->CreateSharedHandle(nullptr, DXGI_SHARED_RESOURCE_READ | DXGI_SHARED_RESOURCE_WRITE, nullptr, &h); r1->Release();
        if (FAILED(hr)) { out("{\"err\":\"CreateSharedHandle 0x%08lx\"}\n", hr); t->Release(); return false; }
        HANDLE h2 = nullptr;
        if (!DuplicateHandle(GetCurrentProcess(), h, tproc, &h2, 0, FALSE, DUPLICATE_SAME_ACCESS)) { out("{\"err\":\"DuplicateHandle %lu\"}\n", GetLastError()); CloseHandle(h); t->Release(); return false; }
        CloseHandle(h);   // 我們這邊的 handle 用完即關；Electron 匯入時自己再複製一份，h2 這份它不會關：匯入後由主程序 CloseHandle（montex.js closeHandle），少了這步就會一直漏
        r.tex.push_back(t); r.busy.push_back(new std::atomic<int>(0));
        hs += (i ? "," : "") + std::to_string((unsigned long long)(uintptr_t)h2);
    }
    out("{\"tex\":%d,\"w\":%d,\"h\":%d,\"fmt\":\"%s\",\"handles\":[%s]}\n", gen, W, H, g_rgba ? "rgba" : "bgra", hs.c_str());
    return true;
}
static void freeRing(Ring& r) { for (auto t : r.tex) t->Release(); for (auto b : r.busy) delete b; r.tex.clear(); r.busy.clear(); }
static ID3D11Texture2D* getScratch(int W, int H) {   // 四格都被網頁占著（網頁卡住／藏起來）：畫到這張不共享的，mpv 照樣往前走
    if (scratch && scratchW == W && scratchH == H) return scratch;
    if (scratch) scratch->Release(); scratch = nullptr;
    D3D11_TEXTURE2D_DESC td{}; td.Width = W; td.Height = H; td.MipLevels = 1; td.ArraySize = 1; td.Format = g_rgba ? DXGI_FORMAT_R8G8B8A8_UNORM : DXGI_FORMAT_B8G8R8A8_UNORM;
    td.SampleDesc.Count = 1; td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE | (g_rgba ? D3D11_BIND_UNORDERED_ACCESS : 0);
    dev->CreateTexture2D(&td, nullptr, &scratch); scratchW = W; scratchH = H; return scratch;
}

// ---------- s3win：溶接第二路 M2 ----------
#ifndef MPV_RENDER_PARAM_FRAME_PTS
#define MPV_RENDER_PARAM_FRAME_PTS ((mpv_render_param_type)100)   // mpv-render-frame-pts.patch：render 回報這次畫的那格 pts（沒 patch＝不寫）
#endif
static const double NOPTS = -1e300;
static ID3D11Texture2D* mkTex(int W, int H, bool share) {   // 跟環形貼圖同格式（mpv 要 UAV 才能清畫面）
    D3D11_TEXTURE2D_DESC td{}; td.Width = W; td.Height = H; td.MipLevels = 1; td.ArraySize = 1; td.Format = g_rgba ? DXGI_FORMAT_R8G8B8A8_UNORM : DXGI_FORMAT_B8G8R8A8_UNORM;
    td.SampleDesc.Count = 1; td.Usage = D3D11_USAGE_DEFAULT; td.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE | (g_rgba ? D3D11_BIND_UNORDERED_ACCESS : 0);
    ID3D11Texture2D* t = nullptr; dev->CreateTexture2D(&td, nullptr, &t); (void)share; return t;
}
static const char* XF_HLSL = R"(
Texture2D A : register(t0); Texture2D B : register(t1);
cbuffer C : register(b0) { float k; float3 pad; };
float4 vs(uint id : SV_VertexID) : SV_Position { float2 p = float2((id << 1) & 2, id & 2); return float4(p * float2(2, -2) + float2(-1, 1), 0, 1); }
float4 ps(float4 pos : SV_Position) : SV_Target { int3 c = int3(pos.xy, 0); float4 v = lerp(A.Load(c), B.Load(c), k); return float4(v.rgb, 1); }
)";
// 照 MonVsync.swift 的 Xf 類（同一套規則；Mac 是兩條執行緒，這裡全在 render 執行緒，stdin 執行緒只排隊）
struct Xf {
    mpv_handle* m2 = nullptr; mpv_render_context* rc = nullptr;
    struct D { int n; std::vector<std::array<double, 3>> fr; std::string sh; double sd; };
    std::vector<D> plan; bool on = false; double fps = 30;
    bool mainPaused = true; double mainSpeed = 1.0, mainTpos = NOPTS;
    int armed = -1; bool started = false, m2Playing = false; double waitAt = NOPTS, seekTo = NOPTS, pull = 0, lastP = NOPTS, measP = NOPTS, ema = 0, curSpeed = 1.0; int emaN = 0;
    long mixes = 0, miss = 0, seeks = 0, starts = 0, pulls = 0, resync = 0, m2draws = 0, idle = 0; double lastK = 0, lastD = 0, maxRenderMs = 0, mainPts = NOPTS; std::map<int, long> dHist;
    // M2 畫好的格：三張貼圖環＋各自的 pts／目標時間（epoch ms，0＝暫停中的重畫）
    static const int NB = 3; ID3D11Texture2D* bt[NB] = {}; ID3D11ShaderResourceView* bs[NB] = {}; double bpts[NB], btt[NB]; long bseq[NB]; int wi = 0, W = 0, H = 0; long seq = 0; bool redrawB = false;
    double pubPts = NOPTS; int pubI = -1;   // pick() 挑到的那格（混色、對齊都用它）
    ID3D11Texture2D* ta = nullptr; ID3D11ShaderResourceView* sa = nullptr;   // 混色時主路那格先拷一份（混好寫回共享貼圖）
    ID3D11VertexShader* vs = nullptr; ID3D11PixelShader* ps = nullptr; ID3D11Buffer* cb = nullptr; std::map<ID3D11Texture2D*, ID3D11RenderTargetView*> rtv;
    bool wantRedrawMain = false;

    void cmd(std::vector<std::string> w) {
        std::vector<const char*> a; for (auto& s : w) a.push_back(s.c_str()); a.push_back(nullptr);
        mpv_command_async(m2, 0, a.data());
    }
    void setSpeed(double v) { if (std::fabs(v - curSpeed) > 1e-5) { curSpeed = v; char b[32]; snprintf(b, sizeof b, "%.6f", v); cmd({ "set", "speed", b }); } }
    void seek(double t) { seekTo = t; seeks++; if (m2Playing) { cmd({ "set", "pause", "yes" }); m2Playing = false; } char b[32]; snprintf(b, sizeof b, "%.6f", t > 0 ? t : 0); cmd({ "seek", b, "absolute+exact" }); }
    void disarm() { if (m2Playing) { cmd({ "set", "pause", "yes" }); m2Playing = false; } armed = -1; started = false; waitAt = NOPTS; seekTo = NOPTS; pull = 0; emaN = 0; }
    bool active() const { return on && armed >= 0; }

    // ---------- 表（同 Swift） ----------
    double mainStep(const D& d) const { return d.n > 1 ? max(1e-4, std::fabs(d.fr[1][1] - d.fr[0][1])) : 1 / fps; }
    double m2Step(const D& d, int k) const { if (d.n < 2) return 1 / fps; int a = max(0, min(d.n - 2, k)); return max(1e-4, std::fabs(d.fr[a + 1][2] - d.fr[a][2])); }
    int idx(const D& d, double p) const {
        if (p < d.fr[0][1] - 1e-6 || p >= d.fr[d.n - 1][1] + mainStep(d) - 1e-6) return -1;
        int k = 0; while (k < d.n - 1 && p >= d.fr[k + 1][1] - 1e-6) k++; return k; }
    double target(const D& d, double p) const {
        if (p <= d.fr[0][1]) return d.fr[0][2] - (d.fr[0][1] - p);
        for (int k = 0; k < d.n - 1; k++) if (p < d.fr[k + 1][1]) { double f = (p - d.fr[k][1]) / max(1e-9, d.fr[k + 1][1] - d.fr[k][1]); return d.fr[k][2] + f * (d.fr[k + 1][2] - d.fr[k][2]); }
        int k = d.n - 1; double r = d.n > 1 ? (d.fr[k][2] - d.fr[k - 1][2]) / max(1e-9, d.fr[k][1] - d.fr[k - 1][1]) : 1;
        return d.fr[k][2] + (p - d.fr[k][1]) * r; }
    double holdTarget(const D& d, double p) const { int k = idx(d, p); if (k < 0) return target(d, p); return target(d, d.fr[k][1]) - 0.49 * d.sd; }
    double eff(double p) const { return mainPaused && mainTpos > NOPTS ? mainTpos : p; }
    double rateAt(const D& d, double p) const {
        if (p < d.fr[0][1] - 1e-6 || d.n < 2) return mainSpeed;
        int k = 0; while (k < d.n - 2 && p >= d.fr[k + 1][1]) k++;
        return mainSpeed * (d.fr[k + 1][2] - d.fr[k][2]) / max(1e-9, d.fr[k + 1][1] - d.fr[k][1]); }

    // 主路這格（目標時間 tt，epoch ms；0＝重畫）配 M2 的哪一格：播放中＝目標時間最接近的（M2 也是照自己的 target 提前畫好）；暫停＝最新的
    void pick(double tt) {
        int best = -1; double bd = 1e300; long bsq = -1;
        for (int i = 0; i < NB; i++) { if (!bt[i] || bpts[i] <= NOPTS || bseq[i] <= 0) continue;
            if (tt > 0 && btt[i] > 0) { double d = std::fabs(btt[i] - tt); if (d < bd - 0.5 || (std::fabs(d - bd) <= 0.5 && bseq[i] > bsq)) { bd = d; best = i; bsq = bseq[i]; } }
            else if (bseq[i] > bsq && bd >= 1e300) { best = i; bsq = bseq[i]; } }
        pubI = best; pubPts = best >= 0 ? bpts[best] : NOPTS;
    }
    // 這一格要不要混：回 k（≤0＝不混）
    double mixFor(double p0) {
        double p = eff(p0);
        if (!on || p <= NOPTS || armed < 0 || armed >= (int)plan.size()) return 0;
        const D& d = plan[armed]; int k = idx(d, p); if (k <= 0) return 0;
        if (pubI < 0) { miss++; return 0; }
        if (mainPaused) { double st = holdTarget(d, p); if (std::fabs(seekTo - st) > 1e-5 || pubPts < st - d.sd * 0.25 || pubPts > st + d.sd * 1.05) { miss++; return 0; }
            // s3win：暫停中 seek 還沒畫好時 time-pos 已是目標、主路畫的卻還是舊格（card 那格實測停在舊格好幾秒）→ 主路這格的 pts 跟 time-pos 對上（≤半格）才混，不然混到舊的 A
            if (p0 <= NOPTS || std::fabs(p0 - p) > 0.5 * mainStep(d) + 1e-6) { miss++; return 0; } }
        else if (std::fabs(pubPts - target(d, p)) > 1.5 * max(d.sd, m2Step(d, k)) + 1e-6) { miss++; return 0; }
        return d.fr[k][0];
    }
    void control(double p0) {
        double p = eff(p0);
        if (!on || plan.empty() || p <= NOPTS) { if (armed >= 0) disarm(); lastP = p; return; }
        if (lastP > NOPTS && std::fabs(p - lastP) > 0.6 && armed >= 0) disarm();
        lastP = p;
        int di = -1;
        for (int i = 0; i < (int)plan.size(); i++) { const D& d = plan[i]; double lead = max(0.5, mainSpeed) * 1.0; if (p >= d.fr[0][1] - lead - 1e-6 && p <= d.fr[d.n - 1][1] + 2 * mainStep(d)) { di = i; break; } }
        if (di < 0) { if (armed >= 0) disarm(); return; }
        const D& d = plan[di];
        if (armed != di) { disarm(); armed = di; if (!d.sh.empty()) cmd({ "set", "glsl-shader-opts", d.sh }); }
        double tgt = target(d, p);
        if (mainPaused) {
            if (m2Playing) { cmd({ "set", "pause", "yes" }); m2Playing = false; }
            started = false; waitAt = NOPTS;
            double st = holdTarget(d, p); if (seekTo <= NOPTS || std::fabs(seekTo - st) > 1e-5) seek(st);
            return;
        }
        if (!started) {
            double st = mainStep(d);
            if (waitAt <= NOPTS || p > waitAt + st * 2) { waitAt = p + 0.25 * max(0.25, mainSpeed); seek(target(d, waitAt)); return; }
            if (p >= waitAt - st * 0.5 && pubPts > NOPTS && pubPts >= seekTo - d.sd * 0.25 && pubPts <= seekTo + d.sd * 1.05) {
                started = true; starts++; emaN = 0; pull = 0; measP = p; curSpeed = -1; setSpeed(rateAt(d, p)); cmd({ "set", "pause", "no" }); m2Playing = true; }
            return;
        }
        if (p == measP) return;
        measP = p;
        int k = max(0, idx(d, p)); double df = (pubPts - tgt) / max(d.sd, m2Step(d, k));
        ema = emaN == 0 ? df : ema * 0.6 + df * 0.4; emaN++; lastD = df;
        if (d.fr[0][1] <= p) { int b = (int)std::lround(df); dHist[max(-5, min(5, b))]++; }
        if (std::fabs(ema) > 4 && emaN > 3) { resync++; started = false; waitAt = NOPTS; return; }
        if (pull == 0 && std::fabs(ema) > 0.5) { pull = ema > 0 ? -1 : 1; pulls++; } else if (pull != 0 && std::fabs(ema) < 0.2) pull = 0;
        setSpeed(rateAt(d, p) * (1 + 0.05 * pull));
    }
    void setPlan(std::vector<D>&& P, double fp) {
        bool same = P.size() == plan.size();
        for (size_t i = 0; same && i < P.size(); i++) same = P[i].fr == plan[i].fr && P[i].sd == plan[i].sd;
        if (same) { for (size_t i = 0; i < P.size(); i++) if (P[i].sh != plan[i].sh) { plan[i].sh = P[i].sh; if ((int)i == armed && !P[i].sh.empty()) cmd({ "set", "glsl-shader-opts", P[i].sh }); } return; }
        disarm(); plan = std::move(P); fps = fp > 0 ? fp : 30;
    }
    void setOn(bool v) { if (!v) disarm(); on = v; }

    // ---------- 貼圖 ----------
    void freeTex() {
        for (int i = 0; i < NB; i++) { if (bs[i]) bs[i]->Release(); if (bt[i]) bt[i]->Release(); bs[i] = nullptr; bt[i] = nullptr; bseq[i] = 0; bpts[i] = NOPTS; btt[i] = 0; }
        if (sa) sa->Release(); if (ta) ta->Release(); sa = nullptr; ta = nullptr; W = H = 0; pubI = -1; pubPts = NOPTS;
    }
    void ensure(int w, int h) {
        if (w == W && h == H && bt[0]) return;
        freeTex();
        for (int i = 0; i < NB; i++) { bt[i] = mkTex(w, h, false); if (bt[i]) dev->CreateShaderResourceView(bt[i], nullptr, &bs[i]); }
        ta = mkTex(w, h, false); if (ta) dev->CreateShaderResourceView(ta, nullptr, &sa);
        W = w; H = h; wi = 0; redrawB = true;   // 大小變了：M2 重畫目前那格（暫停中不會自己出新格）
    }
    ID3D11RenderTargetView* rtvOf(ID3D11Texture2D* t) { auto it = rtv.find(t); if (it != rtv.end()) return it->second; ID3D11RenderTargetView* v = nullptr; dev->CreateRenderTargetView(t, nullptr, &v); rtv[t] = v; return v; }
    void dropRtv(ID3D11Texture2D* t) { auto it = rtv.find(t); if (it != rtv.end()) { if (it->second) it->second->Release(); rtv.erase(it); } }
    bool shaders() {
        if (vs && ps && cb) return true;
        ID3DBlob *bv = nullptr, *bp = nullptr, *be = nullptr;
        if (FAILED(D3DCompile(XF_HLSL, strlen(XF_HLSL), nullptr, nullptr, nullptr, "vs", "vs_5_0", 0, 0, &bv, &be)) || FAILED(D3DCompile(XF_HLSL, strlen(XF_HLSL), nullptr, nullptr, nullptr, "ps", "ps_5_0", 0, 0, &bp, &be))) {
            out("{\"err\":\"xf2 hlsl %s\"}\n", be ? jesc((char*)be->GetBufferPointer()).c_str() : ""); return false; }
        dev->CreateVertexShader(bv->GetBufferPointer(), bv->GetBufferSize(), nullptr, &vs); dev->CreatePixelShader(bp->GetBufferPointer(), bp->GetBufferSize(), nullptr, &ps);
        bv->Release(); bp->Release();
        D3D11_BUFFER_DESC bd{}; bd.ByteWidth = 16; bd.Usage = D3D11_USAGE_DEFAULT; bd.BindFlags = D3D11_BIND_CONSTANT_BUFFER; dev->CreateBuffer(&bd, nullptr, &cb);
        return vs && ps && cb;
    }
    // M2 畫一格（只在有溶接在附近時；S2 坑 4：沒溶接時完全不碰 M2 的 render context）
    void step(double nowEpoch) {
        if (!active()) { idle++; return; }
        uint64_t fl = mpv_render_context_update(rc);
        bool has = (fl & MPV_RENDER_UPDATE_FRAME) != 0;
        if (!has && !redrawB) return;
        redrawB = false;
        double tt = 0;
        { mpv_render_frame_info fi{}; mpv_render_param ip2 = { MPV_RENDER_PARAM_NEXT_FRAME_INFO, &fi };
          if (mpv_render_context_get_info(rc, ip2) >= 0 && (fi.flags & MPV_RENDER_FRAME_INFO_PRESENT) && !(fi.flags & MPV_RENDER_FRAME_INFO_REDRAW) && fi.target_time > 0)
              tt = nowEpoch + (double)(fi.target_time - mpv_get_time_ns(m2)) / 1e6; }
        int i = wi; double pts = NOPTS; int block = 0;
        mpv_d3d11_fbo fbo{ bt[i] };
        mpv_render_param rp[] = { { MPV_RENDER_PARAM_D3D11_FBO, &fbo }, { MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, &block }, { MPV_RENDER_PARAM_FRAME_PTS, &pts }, { MPV_RENDER_PARAM_INVALID, nullptr } };
        double r0 = now_ms(); mpv_render_context_render(rc, rp); mpv_render_context_report_swap(rc); double ms = now_ms() - r0;
        maxRenderMs = max(maxRenderMs, ms);
        bpts[i] = pts; btt[i] = tt; bseq[i] = ++seq; m2draws++; wi = (wi + 1) % NB;
        if (on && mainPaused && armed >= 0) wantRedrawMain = true;   // 暫停中 M2 seek 好了：主路重畫一次（混上 B）
    }
    // 主路已畫進 dst：k>0 就把 dst 換成 A×(1−k)＋B×k（同一個 immediate context，同一條執行緒）
    bool mix(ID3D11Texture2D* dst, double k) {
        if (pubI < 0 || !ta || !shaders()) return false;
        D3D11_TEXTURE2D_DESC a{}, b{}; dst->GetDesc(&a); bt[pubI]->GetDesc(&b); if (a.Width != b.Width || a.Height != b.Height || a.Format != b.Format) { miss++; return false; }
        ctx->CopyResource(ta, dst);
        float c[4] = { (float)k, 0, 0, 0 }; ctx->UpdateSubresource(cb, 0, nullptr, c, 0, 0);
        ID3D11RenderTargetView* o = rtvOf(dst); if (!o) return false;
        D3D11_VIEWPORT vp{ 0, 0, (float)a.Width, (float)a.Height, 0, 1 };
        ctx->OMSetRenderTargets(1, &o, nullptr); ctx->RSSetViewports(1, &vp); ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST); ctx->IASetInputLayout(nullptr);
        ctx->OMSetBlendState(nullptr, nullptr, 0xffffffff); ctx->RSSetState(nullptr); ctx->OMSetDepthStencilState(nullptr, 0);
        ctx->VSSetShader(vs, nullptr, 0); ctx->PSSetShader(ps, nullptr, 0); ID3D11ShaderResourceView* sr[2] = { sa, bs[pubI] }; ctx->PSSetShaderResources(0, 2, sr); ctx->PSSetConstantBuffers(0, 1, &cb);
        ctx->Draw(3, 0);
        ID3D11ShaderResourceView* nul[2] = {}; ctx->PSSetShaderResources(0, 2, nul); ID3D11RenderTargetView* nr = nullptr; ctx->OMSetRenderTargets(1, &nr, nullptr);
        return true;
    }
    std::string stats() {
        std::string hs; for (auto& kv : dHist) { if (!hs.empty()) hs += ","; hs += "\"" + std::to_string(kv.first) + "\":" + std::to_string(kv.second); }
        char b[1400];
        snprintf(b, sizeof b, "{\"on\":%s,\"plan\":%d,\"armed\":%d,\"started\":%s,\"m2_playing\":%s,\"main_paused\":%s,\"main_speed\":%g,\"speed\":%g,\"mixes\":%ld,\"miss\":%ld,\"last_k\":%g,\"seeks\":%ld,\"starts\":%ld,\"pulls\":%ld,\"resync\":%ld,\"m2_draws\":%ld,\"m2_pts\":%.6f,\"seek_to\":%.6f,\"last_df\":%.3f,\"w\":%d,\"h\":%d,\"hdr\":false,\"idle\":%ld,\"render_ms_max\":%.2f,\"main_tpos\":%.6f,\"main_pts\":%.6f,\"df_hist\":{%s}}",
            on ? "true" : "false", (int)plan.size(), armed, started ? "true" : "false", m2Playing ? "true" : "false", mainPaused ? "true" : "false", mainSpeed, curSpeed, mixes, miss, lastK, seeks, starts, pulls, resync, m2draws,
            pubPts > NOPTS ? pubPts : -1.0, seekTo > NOPTS ? seekTo : -1.0, lastD, W, H, idle, maxRenderMs, mainTpos > NOPTS ? mainTpos : -1.0, mainPts > NOPTS ? mainPts : -1.0, hs.c_str());
        return b;
    }
};
static Xf* XF = nullptr;
// 測試用（am_xf_snap 的 Windows 版）：剛送出去那格（含混色）存 PNG
static int snapPNG(ID3D11Texture2D* src, const std::wstring& path) {
    D3D11_TEXTURE2D_DESC d{}; src->GetDesc(&d); d.Usage = D3D11_USAGE_STAGING; d.BindFlags = 0; d.MiscFlags = 0; d.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Texture2D* st = nullptr; if (FAILED(dev->CreateTexture2D(&d, nullptr, &st))) return -2;
    ctx->CopyResource(st, src); D3D11_MAPPED_SUBRESOURCE mp{}; if (FAILED(ctx->Map(st, 0, D3D11_MAP_READ, 0, &mp))) { st->Release(); return -3; }
    std::vector<BYTE> px((size_t)d.Width * d.Height * 4);
    for (UINT y = 0; y < d.Height; y++) { memcpy(&px[(size_t)y * d.Width * 4], (BYTE*)mp.pData + (size_t)y * mp.RowPitch, d.Width * 4); }
    ctx->Unmap(st, 0); st->Release();
    for (size_t i = 3; i < px.size(); i += 4) px[i] = 255;
    IWICImagingFactory* f = nullptr; if (FAILED(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f)))) return -4;
    IWICStream* s = nullptr; IWICBitmapEncoder* e = nullptr; IWICBitmapFrameEncode* fr = nullptr; int rc = -5;
    if (SUCCEEDED(f->CreateStream(&s)) && SUCCEEDED(s->InitializeFromFilename(path.c_str(), GENERIC_WRITE)) && SUCCEEDED(f->CreateEncoder(GUID_ContainerFormatPng, nullptr, &e)) && SUCCEEDED(e->Initialize(s, WICBitmapEncoderNoCache))
        && SUCCEEDED(e->CreateNewFrame(&fr, nullptr)) && SUCCEEDED(fr->Initialize(nullptr)) && SUCCEEDED(fr->SetSize(d.Width, d.Height))) {
        WICPixelFormatGUID pf = GUID_WICPixelFormat32bppBGRA; fr->SetPixelFormat(&pf);   // PNG 編碼器只收 BGRA（給 RGBA 會被改成 BGRA、資料不轉＝紅藍對調）
        if (g_rgba) for (size_t i = 0; i + 2 < px.size(); i += 4) std::swap(px[i], px[i + 2]);
        if (SUCCEEDED(fr->WritePixels(d.Height, d.Width * 4, (UINT)px.size(), px.data())) && SUCCEEDED(fr->Commit()) && SUCCEEDED(e->Commit())) rc = 0;
    }
    if (fr) fr->Release(); if (e) e->Release(); if (s) s->Release(); f->Release();
    return rc;
}
static std::wstring w16(const std::string& s) { int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0); std::wstring w(n ? n - 1 : 0, L'\0'); MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, w.data(), n); return w; }

int wmain(int argc, wchar_t** argv) {
    SetConsoleOutputCP(CP_UTF8);
    if (argc < 2) { printf("usage: mpvhost <electronPid> [--mpv-option=value ...]\n"); return 2; }
    DWORD tpid = (DWORD)_wtoi(argv[1]);
    tproc = OpenProcess(PROCESS_DUP_HANDLE, FALSE, tpid);
    if (!tproc) { out("{\"err\":\"OpenProcess %lu\"}\n", GetLastError()); return 6; }

    HRESULT hr = D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT | D3D11_CREATE_DEVICE_VIDEO_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, &dev, nullptr, &ctx);
    if (FAILED(hr)) { out("{\"err\":\"D3D11CreateDevice 0x%08lx\"}\n", hr); return 3; }
    { ID3D10Multithread* mt = nullptr; if (SUCCEEDED(ctx->QueryInterface(__uuidof(ID3D10Multithread), (void**)&mt))) { mt->SetMultithreadProtected(TRUE); mt->Release(); } }

    g_ev = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    mpv_handle* m = mpv_create();
    if (!m) { out("{\"err\":\"mpv_create\"}\n"); return 4; }
    bool forceWin = false; std::string ipc, xfIpc; std::vector<std::pair<std::string, std::string>> xfOpt;
    mpv_set_option_string(m, "vo", "libmpv");
    for (int i = 2; i < argc; i++) {
        std::string a = u8(argv[i]); if (a.rfind("--", 0) != 0) continue; a = a.substr(2);
        std::string k, v; auto p = a.find('=');
        if (p != std::string::npos) { k = a.substr(0, p); v = a.substr(p + 1); }
        else if (a.rfind("no-", 0) == 0) { k = a.substr(3); v = "no"; }
        else { k = a; v = "yes"; }
        if (k == "wid" || k == "vo") continue;
        if (k == "force-window") { forceWin = v != "no"; continue; }
        if (k == "input-ipc-server") { ipc = v; continue; }   // render context 建好才開（見下）
        if (k == "wa1-block") { g_block = atoi(v.c_str()); continue; }
        if (k == "stall-dump") { g_stallSec = atof(v.c_str()); continue; }   // winfix69：time-pos 幾秒沒動就記錄（0＝關）   // 診斷：render 是否等目標時間
        if (k == "xf2-ipc") { xfIpc = v; continue; }   // s3win：建 M2（溶接第二路）
        if (k == "xf2-opt") { auto q = v.find('='); if (q != std::string::npos) xfOpt.push_back({ v.substr(0, q), v.substr(q + 1) }); continue; }
        int r = mpv_set_option_string(m, k.c_str(), v.c_str());
        if (r < 0) out("{\"log\":\"option %s: %s\"}\n", jesc(k).c_str(), mpv_error_string(r));
    }
    if (mpv_initialize(m) < 0) { out("{\"err\":\"mpv_initialize\"}\n"); return 4; }
    mpv_request_log_messages(m, "error");   // 同現行 mpv.exe 路徑（fix871 只訂 error）；完整紀錄在 --log-file（mpv.log）
    mpv_set_wakeup_callback(m, on_wakeup, nullptr);
    if (g_stallSec > 0) { mpv_observe_property(m, 9101, "pause", MPV_FORMAT_FLAG); mpv_observe_property(m, 9103, "time-pos", MPV_FORMAT_DOUBLE); mpv_observe_property(m, 9104, "eof-reached", MPV_FORMAT_FLAG); }   // winfix69

    mpv_d3d11_init_params ip{ dev };
    mpv_render_param cp[] = { { MPV_RENDER_PARAM_API_TYPE, (void*)MPV_RENDER_API_TYPE_D3D11 },
        { MPV_RENDER_PARAM_D3D11_INIT_PARAMS, &ip }, { MPV_RENDER_PARAM_RENDERER, (void*)MPV_RENDER_RENDERER_GPU_NEXT }, { MPV_RENDER_PARAM_INVALID, nullptr } };
    mpv_render_context* rc = nullptr;
    int r = mpv_render_context_create(&rc, m, cp);
    if (r < 0) { out("{\"err\":\"render_context_create %s\"}\n", mpv_error_string(r)); return 5; }
    mpv_render_context_set_update_callback(rc, on_wakeup, nullptr);
    g_rp = (rp_fn)GetProcAddress(GetModuleHandleW(L"libmpv-2.dll"), "mpv_render_context_report_presented");
    out("{\"log\":\"present feedback %s\"}\n", g_rp ? "on" : "off (libmpv 沒有 report_presented)");
    if (forceWin) mpv_set_property_string(m, "force-window", "yes");
    // IPC 最後才開：render context 建立要幾百 ms，IPC 若在 mpv_initialize 就開，App 的 loadfile 會比它早到 → vo_libmpv「No render context set」（偶發，wa1 實測）
    if (!ipc.empty()) { int ri = mpv_set_property_string(m, "input-ipc-server", ipc.c_str()); if (ri < 0) out("{\"err\":\"input-ipc-server %s\"}\n", mpv_error_string(ri)); }
    // s3win：M2（同一個 device、同一條 render 執行緒；S0 實測 10 分鐘穩定）。起不來＝{"xf2":0}，App 溶接照舊 W，主路不受影響
    if (!xfIpc.empty()) {
        std::string why; Xf* x = new Xf(); x->m2 = mpv_create();
        if (!x->m2) why = "mpv_create";
        else {
            mpv_set_option_string(x->m2, "vo", "libmpv");
            for (auto& kv : xfOpt) { int r2 = mpv_set_option_string(x->m2, kv.first.c_str(), kv.second.c_str()); if (r2 < 0) out("{\"log\":\"xf2 option %s: %s\"}\n", jesc(kv.first).c_str(), mpv_error_string(r2)); }
            if (mpv_initialize(x->m2) < 0) why = "mpv_initialize";
            else {
                mpv_request_log_messages(x->m2, "error"); mpv_set_wakeup_callback(x->m2, on_wakeup, nullptr);
                int r2 = mpv_render_context_create(&x->rc, x->m2, cp);
                if (r2 < 0) why = std::string("render_context_create ") + mpv_error_string(r2);
                else { mpv_render_context_set_update_callback(x->rc, on_wakeup, nullptr);
                    int ri = mpv_set_property_string(x->m2, "input-ipc-server", xfIpc.c_str()); if (ri < 0) why = std::string("input-ipc-server ") + mpv_error_string(ri); }
            }
        }
        if (why.empty()) {
            mpv_observe_property(m, 9001, "pause", MPV_FORMAT_FLAG); mpv_observe_property(m, 9002, "speed", MPV_FORMAT_DOUBLE); mpv_observe_property(m, 9003, "time-pos", MPV_FORMAT_DOUBLE);
            CoInitializeEx(nullptr, COINIT_MULTITHREADED);   // xfsnap 的 WIC
            XF = x; out("{\"xf2\":1}\n");
        } else { out("{\"xf2\":0,\"err\":\"%s\"}\n", jesc(why).c_str()); if (x->rc) mpv_render_context_free(x->rc); if (x->m2) mpv_terminate_destroy(x->m2); delete x; }
    }

    Ring ring; std::vector<Ring> oldRings; int gen = 0;
    std::mutex mq; int wantW = 1280, wantH = 720; bool wantSize = true, wantRedraw = false;
    std::atomic<bool> quit{ false };
    // s3win：xf 指令（stdin 執行緒只排隊，render 執行緒套用）
    std::vector<Xf::D> xfPend, xfBuild; double xfPendFps = 30, xfBuildFps = 30; int xfBuildN = -1; bool xfHavePlan = false; int xfPendOn = -1; bool xfWantStats = false; std::string xfSnapPath;
    std::thread rd([&] {
        static char line[1 << 20];
        while (!quit && fgets(line, sizeof line, stdin)) {
            int g, s, w, h;
            if (!strncmp(line, "xf", 2)) {   // s3win
                std::lock_guard<std::mutex> lk(mq);
                if (!strncmp(line, "xfplan ", 7)) { xfBuild.clear(); xfBuildFps = 30; xfBuildN = 0; sscanf(line + 7, "%lf %d", &xfBuildFps, &xfBuildN); }
                else if (!strncmp(line, "xfd ", 4) && xfBuildN >= 0) {
                    Xf::D d{}; char* p = line + 4; char* e = nullptr; d.sd = strtod(p, &e); p = e; d.n = (int)strtol(p, &e, 10); p = e;
                    for (int k = 0; k < d.n && k < 100000; k++) { std::array<double, 3> v{}; for (int c = 0; c < 3; c++) { v[c] = strtod(p, &e); if (e == p) break; p = e; } d.fr.push_back(v); }
                    char* bar = strchr(p, '|'); if (bar) { std::string sh(bar + 1); while (!sh.empty() && (sh.back() == '\n' || sh.back() == '\r')) sh.pop_back(); d.sh = sh; }
                    d.n = (int)d.fr.size(); if (d.sd < 1e-3) d.sd = 1e-3; if (d.n > 0) xfBuild.push_back(std::move(d));
                }
                else if (!strncmp(line, "xfend", 5) && xfBuildN >= 0) { xfPend = std::move(xfBuild); xfBuild.clear(); xfPendFps = xfBuildFps; xfHavePlan = true; xfBuildN = -1; }
                else if (!strncmp(line, "xfon ", 5)) xfPendOn = atoi(line + 5) ? 1 : 0;
                else if (!strncmp(line, "xfstats", 7)) xfWantStats = true;
                else if (!strncmp(line, "xfsnap ", 7)) { std::string p(line + 7); while (!p.empty() && (p.back() == '\n' || p.back() == '\r')) p.pop_back(); xfSnapPath = p.empty() ? "-" : p; }
                SetEvent(g_ev); continue;
            }
            if (sscanf(line, "rel %d %d", &g, &s) == 2) {
                std::lock_guard<std::mutex> lk(mq);
                if (g == ring.gen && s >= 0 && s < (int)ring.busy.size()) *ring.busy[s] = 0;
            } else if (sscanf(line, "size %d %d", &w, &h) == 2) {
                std::lock_guard<std::mutex> lk(mq);
                w = max(16, min(w, 7680)); h = max(16, min(h, 4320)); if (w != wantW || h != wantH || !ring.tex.size()) { wantW = w; wantH = h; wantSize = true; }
            } else if (!strncmp(line, "shown ", 6)) {   // shown <f> <上屏時間 epoch ms> <vsync 週期 ms>
                int fi = 0; double tms = 0, vms = 0;
                if (sscanf(line, "shown %d %lf %lf", &fi, &tms, &vms) == 3) { g_shownF = fi; g_shownT = tms; g_shownV = vms; g_shownAt = now_ms(); }   // winfix69：上屏回報格線（卡住紀錄用）
                if (sscanf(line, "shown %d %lf %lf", &fi, &tms, &vms) == 3 && g_rp && rc && fi >= 0) {
                    int64_t key; { std::lock_guard<std::mutex> lk(g_km); key = g_key[fi % 64]; }
                    if (key > 0) g_rp(rc, key, mpv_get_time_ns(m) + (int64_t)((tms - now_ms()) * 1e6), (int64_t)(vms * 1e6));
                }
                continue;
            } else if (!strncmp(line, "redraw", 6)) { std::lock_guard<std::mutex> lk(mq); wantRedraw = true; }
            else if (!strncmp(line, "quit", 4)) break;
            SetEvent(g_ev);
        }
        quit = true; SetEvent(g_ev);   // stdin 關了＝App 不在了
    });
    rd.detach();
    // winfix69：卡住監看（每 0.5 秒看一次 atomic；不同步呼叫 mpv）
    std::atomic<int> voPend{ 0 }; std::string voAcc; std::mutex voM;
    if (g_stallSec > 0) std::thread([&, m] {
        double armedAt = -1;   // 這次卡住（以 time-pos 最後變動時間為鍵）已記錄
        while (!quit) {
            Sleep(500);
            double now = now_ms(), since = g_tposAt.load(), tp = g_tpos.load();
            if (g_paused || g_eof || tp <= NOPTS0 / 2 || since <= 0 || now - since < g_stallSec * 1000) continue;
            if (armedAt == since) continue;
            armedAt = since;
            static const char* RS[] = { "wait", "events", "render", "gpu_wait", "report_swap", "prep" };
            int rsv = g_rs.load(); double rsAt = g_rsAt.load(), la = g_lastAt.load(), sa = g_shownAt.load();
            out("{\"stall\":{\"sec\":%.1f,\"time_pos\":%.3f,\"render_state\":\"%s\",\"render_state_ms\":%.0f,\"frames\":%ld,\"renders\":%ld,\"scratch\":%ld,"
                "\"last_frame_ago_ms\":%.0f,\"last_tt\":%.3f,\"last_due\":%d,\"last_target_ns\":%lld,\"last_rm\":%.1f,\"last_gm\":%.1f,"
                "\"shown_f\":%d,\"shown_t\":%.3f,\"shown_vsync_ms\":%.4f,\"shown_ago_ms\":%.0f,\"present_feedback\":%s}}\n",
                (now - since) / 1000, tp, (rsv >= 0 && rsv < 6) ? RS[rsv] : "?", now - rsAt, g_frames.load(), g_renders.load(), g_scratchN.load(),
                la > 0 ? now - la : -1.0, g_lastTT.load(), g_lastDue.load(), (long long)g_lastRawTT.load(), g_lastRm.load(), g_lastGm.load(),
                g_shownF.load(), g_shownT.load(), g_shownV.load(), sa > 0 ? now - sa : -1.0, g_rp ? "true" : "false");
            std::lock_guard<std::mutex> lk(g_mm);
            if (quit || voPend > 0) continue;   // 上一批還沒回（render 執行緒卡住＝事件沒人收）就不再堆
            { std::lock_guard<std::mutex> lv(voM); voAcc.clear(); }
            voPend = NVO;
            for (int i = 0; i < NVO; i++) mpv_get_property_async(m, 9200 + i, VO_PROPS[i], MPV_FORMAT_STRING);
            SetEvent(g_ev);
        }
    }).detach();

    D3D11_QUERY_DESC qd{ D3D11_QUERY_EVENT, 0 }; ID3D11Query* q = nullptr; dev->CreateQuery(&qd, &q);
    int frame = 0, slot = 0; bool alive = true; double lastPts = NOPTS;   // lastPts：s3win 主路最後畫的那格 pts
    while (alive) {
        rstate(0);
        WaitForSingleObject(g_ev, 5);   // wa1：VO 重設（例：逐格改 video-crop）時 libmpv 不一定叫 update 回呼，等太久＝mpv 核心卡在等 render 執行緒（100 ms 時 time-pos p90 110 ms）
        rstate(1);
        for (;;) {
            mpv_event* e = mpv_wait_event(m, 0);
            if (e->event_id == MPV_EVENT_NONE) break;
            if (e->event_id == MPV_EVENT_LOG_MESSAGE) { auto* l = (mpv_event_log_message*)e->data; out("{\"log\":\"%s/%s: %s\"}\n", l->prefix, l->level, jesc(l->text).c_str()); }
            else if (e->event_id == MPV_EVENT_SHUTDOWN) alive = false;
            else if (e->event_id == MPV_EVENT_PROPERTY_CHANGE && e->reply_userdata >= 9101 && e->reply_userdata <= 9104) {   // winfix69：卡住監看用（暫停／結尾／time-pos 變動時間）
                auto* pr = (mpv_event_property*)e->data; double t = now_ms();
                if (e->reply_userdata == 9101) { g_paused = pr->format == MPV_FORMAT_FLAG && *(int*)pr->data != 0; g_tposAt = t; }
                else if (e->reply_userdata == 9104) { g_eof = pr->format == MPV_FORMAT_FLAG && *(int*)pr->data != 0; g_tposAt = t; }
                else { double f = pr->format == MPV_FORMAT_DOUBLE ? *(double*)pr->data : NOPTS0; if (f != g_tpos.load()) { g_tpos = f; g_tposAt = t; } }
            }
            else if (e->event_id == MPV_EVENT_GET_PROPERTY_REPLY && e->reply_userdata >= 9200 && e->reply_userdata < 9200 + (uint64_t)NVO) {   // winfix69：vo 統計回來了，湊齊一次印
                auto* pr = (mpv_event_property*)e->data; std::string v = (e->error >= 0 && pr->format == MPV_FORMAT_STRING && pr->data) ? "\"" + jesc(*(char**)pr->data) + "\"" : "null";
                std::lock_guard<std::mutex> lv(voM); voAcc += std::string(voAcc.empty() ? "" : ",") + "\"" + VO_PROPS[e->reply_userdata - 9200] + "\":" + v;
                if (--voPend == 0) out("{\"stall_vo\":{%s}}\n", voAcc.c_str());
            }
            else if (e->event_id == MPV_EVENT_PROPERTY_CHANGE && XF) {   // s3win：主路 pause／speed／time-pos（給 M2 控制）
                auto* pr = (mpv_event_property*)e->data;
                if (e->reply_userdata == 9001 && pr->format == MPV_FORMAT_FLAG) XF->mainPaused = *(int*)pr->data != 0;
                else if (e->reply_userdata == 9002 && pr->format == MPV_FORMAT_DOUBLE) XF->mainSpeed = *(double*)pr->data;
                else if (e->reply_userdata == 9003) { double f = pr->format == MPV_FORMAT_DOUBLE ? *(double*)pr->data : NOPTS; bool ch = XF->mainPaused && std::fabs(f - XF->mainTpos) > 1e-6 && XF->armed >= 0; XF->mainTpos = f; if (ch) XF->wantRedrawMain = true; }
            }
        }
        if (XF) for (;;) { mpv_event* e = mpv_wait_event(XF->m2, 0); if (e->event_id == MPV_EVENT_NONE) break;
            if (e->event_id == MPV_EVENT_LOG_MESSAGE) { auto* l = (mpv_event_log_message*)e->data; out("{\"log\":\"xf2 %s/%s: %s\"}\n", l->prefix, l->level, jesc(l->text).c_str()); } }
        if (quit) break;
        if (!alive) break;
        rstate(5);
        bool force = false; std::string snapNow;
        {
            std::lock_guard<std::mutex> lk(mq);
            if (wantSize) {
                wantSize = false; Ring nr;
                if (makeRing(nr, ++gen, wantW, wantH)) { if (ring.tex.size()) oldRings.push_back(std::move(ring)); ring = std::move(nr); slot = 0; force = true; }
                while (oldRings.size() > 2) { if (XF) for (auto t : oldRings.front().tex) XF->dropRtv(t); freeRing(oldRings.front()); oldRings.erase(oldRings.begin()); }   // 舊代留兩組：網頁可能還在畫最後一格（Electron 那邊匯入的是自己的參考，這裡釋放不影響它）
            }
            if (wantRedraw) { wantRedraw = false; force = true; }
            if (XF) {   // s3win：套用 stdin 排隊的 xf 指令
                if (xfHavePlan) { xfHavePlan = false; XF->setPlan(std::move(xfPend), xfPendFps); xfPend.clear(); force = true; }
                if (xfPendOn >= 0) { XF->setOn(xfPendOn == 1); xfPendOn = -1; force = true; }
                if (xfWantStats) { xfWantStats = false; out("{\"xfstats\":%s}\n", XF->stats().c_str()); }
                if (!xfSnapPath.empty()) { snapNow = xfSnapPath; xfSnapPath.clear(); force = true; }
            } else if (xfWantStats || !xfSnapPath.empty()) { if (xfWantStats) out("{\"xfstats\":null}\n"); if (!xfSnapPath.empty()) out("{\"xfsnap\":-1,\"file\":\"%s\"}\n", jesc(xfSnapPath).c_str()); xfWantStats = false; xfSnapPath.clear(); }
        }
        if (!ring.tex.size()) continue;
        if (XF) {   // s3win：M2 畫格（有溶接在附近才碰）→ 起播／對齊／拉速度（只送非同步指令）
            XF->ensure(ring.W, ring.H); XF->step(now_ms()); XF->control(lastPts);
            if (XF->wantRedrawMain) { XF->wantRedrawMain = false; force = true; }
        }
        uint64_t fl = mpv_render_context_update(rc);
        if (!(fl & MPV_RENDER_UPDATE_FRAME) && !force) continue;
        int s = -1;
        { std::lock_guard<std::mutex> lk(mq); for (int k = 0; k < NS; k++) { int c = (slot + k) % NS; if (!*ring.busy[c]) { s = c; break; } } }
        double tt = 0; int64_t rawtt = 0; int due = 0;
        { mpv_render_frame_info fi{}; mpv_render_param ip2 = { MPV_RENDER_PARAM_NEXT_FRAME_INFO, &fi };
          if (mpv_render_context_get_info(rc, ip2) >= 0 && (fi.flags & MPV_RENDER_FRAME_INFO_PRESENT) && !(fi.flags & MPV_RENDER_FRAME_INFO_REDRAW) && fi.target_time > 0) {
              rawtt = fi.target_time; due = (fi.flags & MPV_RENDER_FRAME_INFO_VSYNC_DUE) ? 1 : 0;
              tt = now_ms() + (double)(fi.target_time - mpv_get_time_ns(m)) / 1e6; } }   // target_time 與 mpv_get_time_ns 同單位（ns），標頭寫 us 是錯的（w48c）
        ID3D11Texture2D* target = s >= 0 ? ring.tex[s] : getScratch(ring.W, ring.H);
        mpv_d3d11_fbo fbo{ target }; int block = g_block;
        double pts = NOPTS;
        mpv_render_param rp[] = { { MPV_RENDER_PARAM_D3D11_FBO, &fbo }, { MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, &block }, { XF ? MPV_RENDER_PARAM_FRAME_PTS : MPV_RENDER_PARAM_INVALID, &pts }, { MPV_RENDER_PARAM_INVALID, nullptr } };
        rstate(2); double r0 = now_ms(); mpv_render_context_render(rc, rp); double r1 = now_ms(); g_renders++; if (s < 0) g_scratchN++;
        if (XF) {   // s3win：溶接重疊中＝主路這格（A）的 pts 查表得 k/n，跟 M2 那格（B）混（＝輸出 xfade=fade）；其他時候照舊
            lastPts = pts; XF->mainPts = pts; XF->pick(tt); double k = s >= 0 ? XF->mixFor(pts) : 0;
            if (k > 0 && XF->mix(target, k)) XF->mixes++; else k = 0;
            if (s >= 0) XF->lastK = k;
            if (!snapNow.empty()) { int sr = s >= 0 ? (snapNow == "-" ? -7 : snapPNG(target, w16(snapNow))) : -8; out("{\"xfsnap\":%d,\"file\":\"%s\",\"k\":%g}\n", sr, jesc(snapNow).c_str(), k); }
        }
        rstate(3); ctx->End(q); ctx->Flush();
        while (ctx->GetData(q, nullptr, 0, 0) == S_FALSE) YieldProcessor();   // 等 GPU 畫完才通知（不用 keyed mutex）
        double r2 = now_ms();
        rstate(4); mpv_render_context_report_swap(rc); rstate(5);
        g_lastTT = tt; g_lastDue = due; g_lastRawTT = rawtt; g_lastRm = r1 - r0; g_lastGm = r2 - r1; g_lastAt = r2; g_frames++;
        if (s < 0) continue;
        { std::lock_guard<std::mutex> lk(mq); *ring.busy[s] = 1; }
        slot = (s + 1) % NS;
        { std::lock_guard<std::mutex> lk(g_km); g_key[frame % 64] = rawtt; }
        out("{\"f\":%d,\"g\":%d,\"s\":%d,\"tt\":%.3f,\"due\":%d,\"rm\":%.1f,\"gm\":%.1f}\n", frame++, ring.gen, s, tt, due, r1 - r0, r2 - r1);   // rm＝render 呼叫耗時、gm＝等 GPU 畫完（診斷）
    }
    { std::lock_guard<std::mutex> lk(g_mm); quit = true; }   // winfix69：監看執行緒送 async 前會拿 g_mm＋看 quit → 之後不會再碰 m
    if (XF) { mpv_render_context_free(XF->rc); mpv_terminate_destroy(XF->m2); }   // s3win：M2 的 render context 也要在核心結束前釋放
    mpv_render_context_free(rc);
    mpv_terminate_destroy(m);
    out("{\"bye\":1}\n");
    ExitProcess(0);
}
