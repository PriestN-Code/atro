// kgrot.glsl（kacha-54／59）：短片監視器「片段旋轉」即時預覽。OUTPUT 階段（構圖裁切、縮放、Ken Burns 的 video-zoom／pan 之後）
// 以畫面中心順時針轉 kg_rot 弧度；轉出去的空白：kg_bg＝1 模糊背景（同一格畫面模糊＋壓暗 0.4，＝輸出 reel_render 的 gblur＋lutyuv）、0＝黑。
// 旋轉片段遇到推／縮放類轉場：轉場的縮放／位移（kg_tz 倍、kg_tx／kg_ty＝畫面寬高的比例）在旋轉之後套（＝輸出：rotate 之後才 trans_fx）。
// OSD 疊圖（字幕、字卡、變形框）在這之後畫，不跟著轉。參數用 glsl-shader-opts 改（不重建濾鏡、不重新解碼，拖動即時）。
// fx86：帶旋轉中繼資料的素材（iPhone 直拍 rotate 90／270、倒拿 180）在 Mac（libmpv 預設 vo＝gpu-next）的 OUTPUT 階段貼圖是「鏡像」的：
// 實測 rotate 90＝左右反、270＝上下反、180＝兩個都反（mpv 最後畫上螢幕才翻回來；HOOKED_rot 在這裡是單位矩陣，幫不上）→
// 單軸反＝在貼圖上順時針轉，螢幕上變逆時針（作者回報「旋轉方向反了」），推入轉場的方向也跟著反。
// kg_fx／kg_fy（±1）＝貼圖 x／y 對螢幕的方向，monitor.js shFlip() 依 video-params/rotate 與 current-vo 算好送來；位置一律在螢幕座標算，取樣前再乘回去。
// fx86 縮小（構圖 zoom <1）：kz_x0,y0,x1,y1＝來源在 9:16 畫布上的範圍（畫布比例；0,0,1,1＝蓋滿＝不處理）。範圍外＝背景：
// 範圍內那塊放大到蓋滿畫布、置中、模糊＋壓暗 0.4（＝輸出 reel_render.py zoom_small_chain）；kg_bg＝0＝黑。動態／轉場的縮放沒算進範圍（只是近似）。
// compose（0.5.87 構圖重設計，畫面框併入構圖）：「完整」（zoom <1）與「卡片」共用同一條路——monitor.js 用 video-scale-x／y＋pan 把「要擺的那塊」拉滿整個視窗
// （只改 VO 選項、不 reconfig、不用 video-crop），這裡再把它縮回畫布上的 kz 範圍：
//   ks_x0,y0,x1,y1＝貼圖上的哪一塊對到 kz 範圍（平常 0,0,1,1＝整張貼圖；「選範圍」時貼圖＝整張來源，ks＝範圍）。
//   kf_r＝卡片圓角（畫布高的比例；0＝直角）；kf_sh＝卡片陰影（下移 12、σ 18、不透明 0.67，＝reel_render frame_pngs）；
//   kf_gh＝選範圍時卡片外露出同一支素材其他部分的亮度（0＝不露）。背景＝kz 那塊放大蓋滿畫布、模糊＋壓暗 0.4（卡片／完整同一個公式，＝輸出）。
//!PARAM kz_x0
//!TYPE float
0.0
//!PARAM kz_y0
//!TYPE float
0.0
//!PARAM kz_x1
//!TYPE float
1.0
//!PARAM kz_y1
//!TYPE float
1.0
//!PARAM ks_x0
//!TYPE float
0.0
//!PARAM ks_y0
//!TYPE float
0.0
//!PARAM ks_x1
//!TYPE float
1.0
//!PARAM ks_y1
//!TYPE float
1.0
//!PARAM kf_r
//!TYPE float
0.0
//!PARAM kf_sh
//!TYPE float
0.0
//!PARAM kf_gh
//!TYPE float
0.0
//!PARAM kg_rot
//!TYPE float
0.0
//!PARAM kg_bg
//!TYPE float
1.0
//!PARAM kg_tz
//!TYPE float
1.0
//!PARAM kg_tx
//!TYPE float
0.0
//!PARAM kg_ty
//!TYPE float
0.0
//!PARAM kg_fx
//!TYPE float
1.0
//!PARAM kg_fy
//!TYPE float
1.0
//!PARAM kg_pq
//!TYPE float
0.0
//!PARAM kv_k
//!TYPE float
0.0
//!PARAM kv_in
//!TYPE float
0.3
//!PARAM kv_out
//!TYPE float
1.0
//!PARAM kv_sc
//!TYPE float
-1.0
//!PARAM kc_on
//!TYPE float
0.0
//!PARAM kc_rs
//!TYPE float
0.0
//!PARAM kc_rm
//!TYPE float
0.0
//!PARAM kc_rh
//!TYPE float
0.0
//!PARAM kc_bs
//!TYPE float
0.0
//!PARAM kc_bm
//!TYPE float
0.0
//!PARAM kc_bh
//!TYPE float
0.0
//!PARAM kc_cv
//!TYPE float
0.0
//!PARAM kc_bw
//!TYPE float
0.0
//!PARAM kc_cy1
//!TYPE float
4096.0
//!PARAM kc_by1
//!TYPE float
0.0
//!PARAM kc_cc1
//!TYPE float
4096.0
//!PARAM kc_bc1
//!TYPE float
0.0
//!PARAM kc_cy2
//!TYPE float
4096.0
//!PARAM kc_by2
//!TYPE float
0.0
//!PARAM kc_cc2
//!TYPE float
4096.0
//!PARAM kc_bc2
//!TYPE float
0.0
//!PARAM kc_ol
//!TYPE float
1.0
//!PARAM kc_hx
//!TYPE float
0.0
//!PARAM kl_ext
//!TYPE float
0.0
//!PARAM kn_on
//!TYPE float
0.0
//!PARAM kn_gr
//!TYPE float
1.0
//!PARAM kn_gg
//!TYPE float
1.0
//!PARAM kn_gb
//!TYPE float
1.0
//!PARAM kn_lo
//!TYPE float
0.0
//!PARAM kn_hi
//!TYPE float
1.0
//!PARAM kn_sh
//!TYPE float
0.0
//!PARAM kn_hl
//!TYPE float
0.0
//!PARAM kn_vb
//!TYPE float
0.0
//!PARAM kl_lg
//!TYPE float
-1.0
//!PARAM kl_lk
//!TYPE float
-1.0
//!PARAM kl_mx
//!TYPE float
1.0
//!PARAM kc_sp
//!TYPE float
-1.0
//!PARAM kc_sd
//!TYPE float
1.0
//!HOOK OUTPUT
//!BIND HOOKED
//!DESC kacha color
// col1（2026-11-29）：調色 pass 從 MAIN 搬到 OUTPUT、排在旋轉 pass 前面（同一階段照檔案順序跑）。MAIN 在 mpv 色調映射之前＝HDR 片段拿到的是 HLG／PQ 碼值，
//   實測合成色卡對比／飽和 +50：HLG 平均 ΔE00 0.97～1.50、PQ 3.6～5.7（最大 31）；OUTPUT＝色調映射後的 SDR 709＝輸出「先轉 709 再調色」，三組都 ≤0.5。SDR 0.09→0.17（仍 <1）。
//   旋轉／縮小／卡片背景讀的 HOOKED 已是調色後的畫面（＝輸出：調色在構圖之後、旋轉之前）。磨皮仍在 MAIN（先磨皮再調色，順序不變）。
// 0.5.85 #34＋fx1 ③：調色整段在這裡畫（暖／冷／底片的 RGB 段＋預設與使用者的 eq），＝輸出 core/reel_text.py color_filter：
//   RGB 段：ffmpeg vf_colorbalance（l＝max+min、a=4、b=0.333、scale=0.7，不保亮度；對拍 0 差）、curves 'all=0/0.06 0.5/0.52 1/0.96' 自然三次樣條（≤1 階）。
//   eq 段：轉回 BT.709 limited 8 位元 YCbCr，照 ffmpeg vf_eq 的定點算法（gamma 1）：Y'＝((Y×C)>>12)＋B、Cb／Cr 同式（C、B 由 monitor.js 依 float32 參數算好），
//   最多兩段（預設 eq → 使用者 eq），恆等段傳 C＝4096、B＝0；黑白＝hue=s=0（色度歸 128）。對拍 ffmpeg 平均差 ≤0.8 階（鮮豔 0.25）。
// shader 畫調色時 mpv 的 brightness／contrast／saturation／gamma 一律 0。kc_on＝0 原樣輸出（不做 YCbCr 來回，無損）。
// col1 新段與 LUT（參數表 core/color_params.json；輸出＝reel_text.color_chain 同一串式子烘成 cube）：
//   順序＝[Log 還原 LUT kl_lg] → 新浮點段 knSect（kn_*，monitor.js knVals 算好：三個增益（色溫／色調／曝光）、黑白點、陰影／亮部、自然飽和）→ 舊段 kcOld（kc_ol＝1 才跑）
//   → [風格 LUT kl_lk × 強度 kl_mx]。LUT 貼圖只在產生檔有（hdr_lut.color_glsl 把 >>> kcolor～<<< kcolor 這段抄過去、打開 //@KL 行、前面加貼圖）；
//   產生檔載好後 monitor.js 送 kl_ext=1：這裡的調色 pass 跳過、改由產生檔（排在 kgrot.glsl 前面）畫。kc_hx＝EDR：超過 1 的亮部原樣帶過（不夾掉；EDR 下調色頁標「以成片為準」）。
// （hdr_lut.color_glsl 從 kc_on 那個 PARAM 抄到 <<< kcolor。注意：PARAM 的值後面不能接註解（libplacebo 當成資料）、註解裡不能出現兩斜線加驚嘆號（當成新區塊）
float kcComp(float v, float l, float s, float m, float h) {
    s *= clamp((0.333 - l) * 4.0 + 0.5, 0.0, 1.0) * 0.7;
    m *= clamp((l - 0.333) * 4.0 + 0.5, 0.0, 1.0) * clamp((1.0 - l - 0.333) * 4.0 + 0.5, 0.0, 1.0) * 0.7;
    h *= clamp((l + 0.333 - 1.0) * 4.0 + 0.5, 0.0, 1.0) * 0.7;
    return clamp(v + s + m + h, 0.0, 1.0);
}
float kcCurve(float x) {   // 自然三次樣條過 (0,0.06) (0.5,0.52) (1,0.96)：M1＝-0.12、h＝0.5
    x = clamp(x, 0.0, 1.0);
    if (x < 0.5) { float t = x, u = 0.5 - x; return clamp(-0.12 * t * t * t / 3.0 + 0.12 * u + 1.05 * t, 0.0, 1.0); }
    float t = x - 0.5, u = 1.0 - x; return clamp(-0.12 * u * u * u / 3.0 + 1.05 * u + 1.92 * t, 0.0, 1.0);
}
float kcEq(float v, float c, float b) { return clamp(floor(v * c / 4096.0) + b, 0.0, 255.0); }   // ffmpeg vf_eq process_c
vec3 kcOld(vec3 p) {
    if (kc_cv > 0.5) p = vec3(kcCurve(p.r), kcCurve(p.g), kcCurve(p.b));
    float l = max(max(p.r, p.g), p.b) + min(min(p.r, p.g), p.b);
    p = vec3(kcComp(p.r, l, kc_rs, kc_rm, kc_rh), p.g, kcComp(p.b, l, kc_bs, kc_bm, kc_bh));
    float yp = dot(p, vec3(0.2126, 0.7152, 0.0722));
    float Y = floor(16.0 + 219.0 * yp + 0.5), U = floor(128.0 + 224.0 * (p.b - yp) / 1.8556 + 0.5), V = floor(128.0 + 224.0 * (p.r - yp) / 1.5748 + 0.5);
    if (kc_bw > 0.5) { U = 128.0; V = 128.0; }
    Y = kcEq(Y, kc_cy1, kc_by1); U = kcEq(U, kc_cc1, kc_bc1); V = kcEq(V, kc_cc1, kc_bc1);
    Y = kcEq(Y, kc_cy2, kc_by2); U = kcEq(U, kc_cc2, kc_bc2); V = kcEq(V, kc_cc2, kc_bc2);
    yp = (Y - 16.0) / 219.0; float pb = (U - 128.0) / 224.0, pr = (V - 128.0) / 224.0;
    return clamp(vec3(yp + 1.5748 * pr, yp - 0.1873 * pb - 0.4681 * pr, yp + 1.8556 * pb), 0.0, 1.0);
}
vec3 knSect(vec3 p) {   // ＝reel_text.kn_apply
    const vec3 W = vec3(0.2126, 0.7152, 0.0722);
    p = p * vec3(kn_gr, kn_gg, kn_gb);
    p = kn_lo + p * (kn_hi - kn_lo);
    float y = dot(p, W), yc = clamp(y, 0.0, 1.0), u = 1.0 - yc;
    float y2 = y + kn_sh * yc * u * u * u + kn_hl * yc * yc * yc * u;
    p = y > 1e-4 ? p * (y2 / y) : p + (y2 - y);
    float s = clamp(max(max(p.r, p.g), p.b) - min(min(p.r, p.g), p.b), 0.0, 1.0); y = dot(p, W);
    return clamp(vec3(y) + (p - vec3(y)) * (1.0 + kn_vb * (1.0 - s)), 0.0, 1.0);
}
//@KL vec3 klS(sampler3D t, float i, vec3 p) { vec3 s = vec3(textureSize(t, 0)); vec3 q = clamp(p, 0.0, 1.0) * (s.x - 1.0) + 0.5; q.z += i * s.x; return texture(t, q / s).rgb; }   // 第 i 顆（z 方向疊）三線性取樣
vec4 hook() {
    vec4 c = HOOKED_tex(HOOKED_pos);
    bool ext = kl_ext > 0.5;
//@KL ext = !ext;
    if (kc_on < 0.5 || ext) return c;
    if (kc_sp > -0.5 && (HOOKED_pos.x - kc_sp) * kc_sd < 0.0) return c;   // color2 分割比對：kc_sp＝分割線在貼圖上的 x（monitor.js 從畫布位置換算：卡片／縮小走 ks／kz、鏡像走 kg_fx）、kc_sd＝原圖在哪一側（±1）
    vec3 ex = kc_hx > 0.5 ? max(c.rgb - 1.0, vec3(0.0)) : vec3(0.0);
    vec3 p = clamp(c.rgb, 0.0, 1.0);
//@KL if (kl_lg > -0.5) p = klS(kl_log, kl_lg, p);
    if (kn_on > 0.5) p = knSect(p);
    if (kc_ol > 0.5) p = kcOld(p);
//@KL if (kl_lk > -0.5) p = mix(p, klS(kl_look, kl_lk, p), kl_mx);
    return vec4(p + ex, c.a);
}
// <<< kcolor

//!HOOK OUTPUT
//!BIND HOOKED
//!DESC kacha rotate
// hdr1（2026-11-27）：OUTPUT 在輸出空間跑——HDR 節目走 EDR 時是 PQ（main.js monHdrSet → monitor.js 送 kg_pq=1）。「壓暗 ×f」直接乘 PQ 碼值會暗很多（×0.4 背景實測 82→49），
// 改在線性光乘 f^3.0 再轉回 PQ（指數實測校準：×0.4 模糊背景 f^2.2＝117、f^3.0＝88＝SDR 同場景 88、色調映射 82；macOS EDR 對 PQ 低亮度不是線性比例）；SDR（kg_pq=0）照舊直接乘。
vec3 pqLin(vec3 v) { vec3 p = pow(max(v, vec3(0.0)), vec3(1.0 / 78.84375)); return pow(max(p - 0.8359375, vec3(0.0)) / (18.8515625 - 18.6875 * p), vec3(1.0 / 0.1593017578125)); }
vec3 linPq(vec3 l) { vec3 p = pow(max(l, vec3(0.0)), vec3(0.1593017578125)); return pow((0.8359375 + 18.8515625 * p) / (1.0 + 18.6875 * p), vec3(78.84375)); }
vec3 kdim(vec3 c, float f) { return kg_pq > 0.5 ? linPq(pqLin(c) * pow(max(f, 0.0), 3.0)) : c * f; }
vec4 texAt(vec2 q, vec2 sz) { return HOOKED_tex(clamp(q * vec2(kg_fx, kg_fy) / sz + 0.5, vec2(0.0), vec2(1.0))); }   // 螢幕座標 q（像素，中心為原點）那一點
vec4 bgAt(vec2 q, vec2 sz) {   // 模糊背景：螢幕座標 q 那一點的模糊＋壓暗（σ≈畫面寬 28/1080）
    if (abs(q.x) > sz.x * 0.5 || abs(q.y) > sz.y * 0.5) return vec4(0.0, 0.0, 0.0, 1.0);
    float sg = sz.x * 28.0 / 1080.0; vec3 acc = vec3(0.0); float wsum = 0.0;
    for (int i = -3; i <= 3; i++) for (int j = -3; j <= 3; j++) {
        vec2 o = vec2(float(i), float(j)) * sg * 0.7; float w = exp(-dot(o, o) / (2.0 * sg * sg));
        acc += texAt(q + o, sz).rgb * w; wsum += w;
    }
    return vec4(kdim(acc / wsum, 0.4), 1.0);
}
bool ksOn() { return ks_x0 > 0.0005 || ks_y0 > 0.0005 || ks_x1 < 0.9995 || ks_y1 < 0.9995; }
bool zOn() { return kz_x0 > 0.0005 || kz_y0 > 0.0005 || kz_x1 < 0.9995 || kz_y1 < 0.9995 || ksOn(); }
vec4 texN(vec2 t, vec2 sz) { return texAt((t - 0.5) * sz, sz); }   // 貼圖比例座標 t（0～1）那一點
vec4 zbg(vec2 q, vec2 sz) {   // 背景：螢幕座標 q。kz 範圍那塊（＝貼圖的 ks 那塊）放大到蓋滿畫布、置中、模糊＋壓暗 0.4（＝輸出 zoom_small_chain／卡片背景）
    if (kg_bg < 0.5) return vec4(0.0, 0.0, 0.0, 1.0);
    vec2 rs = max(vec2(kz_x1 - kz_x0, kz_y1 - kz_y0), vec2(0.001)) * sz;   // 那塊在畫布上的像素大小
    vec2 kc = vec2(ks_x0 + ks_x1, ks_y0 + ks_y1) * 0.5, ksz = vec2(ks_x1 - ks_x0, ks_y1 - ks_y0);
    float k = max(sz.x / rs.x, sz.y / rs.y), sg = sz.x * 28.0 / 1080.0; vec3 acc = vec3(0.0); float wsum = 0.0;   // k＝放大到蓋滿畫布
    vec2 jt = (fract(sin(vec2(dot(q, vec2(12.9898, 78.233)), dot(q, vec2(39.3468, 11.1351)))) * 43758.5453) - 0.5) * sg * 0.7;   // compose：每個像素錯開取樣格（固定、不閃），7×7 格點紋變成細顆粒
    for (int i = -3; i <= 3; i++) for (int j = -3; j <= 3; j++) {
        vec2 o = vec2(float(i), float(j)) * sg * 0.7 + jt; float w = exp(-dot(o, o) / (2.0 * sg * sg));
        vec2 u = clamp((q + o) / k / rs, vec2(-0.5), vec2(0.5));   // 那塊上（中心為原點、比例）
        acc += texN(kc + u * ksz, sz).rgb * w; wsum += w;
    }
    return vec4(kdim(acc / wsum, 0.4), 1.0);
}
float rbox(vec2 p, vec2 b, float r) { vec2 d = abs(p) - b + r; return length(max(d, vec2(0.0))) + min(max(d.x, d.y), 0.0) - r; }   // 圓角矩形距離（外正內負，像素）
float erfA(float x) { float s = sign(x); x = abs(x); float t = 1.0 / (1.0 + 0.3275911 * x);
    return s * (1.0 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * exp(-x * x)); }
vec4 canvasAt(vec2 q, vec2 sz) {   // 畫布（旋轉前）上螢幕座標 q 那一點：範圍內＝貼圖 ks 那塊線性縮進 kz 範圍（卡片＝圓角）、範圍外＝背景（＋卡片陰影／選範圍露出）
    if (!zOn()) return texAt(q, sz);
    vec2 n = q / sz + 0.5, a = vec2(kz_x0, kz_y0), b = vec2(kz_x1, kz_y1), hb = max(b - a, vec2(0.0005)) * 0.5 * sz, cp = ((a + b) * 0.5 - 0.5) * sz;
    vec2 t = vec2(ks_x0, ks_y0) + (n - a) / max(b - a, vec2(0.001)) * vec2(ks_x1 - ks_x0, ks_y1 - ks_y0);
    float d = rbox(q - cp, hb, min(kf_r * sz.y, min(hb.x, hb.y)));
    float ins = kf_r > 0.0 || kf_sh > 0.5 || kf_gh > 0.0 ? clamp(0.5 - d, 0.0, 1.0) : (d <= 0.0 ? 1.0 : 0.0);   // 卡片邊 1px 抗鋸齒；完整＝硬邊（＝輸出）
    vec4 fg = texN(clamp(t, vec2(0.0), vec2(1.0)), sz);
    if (ins >= 1.0) return fg;
    vec4 bg = zbg(q, sz);
    if (kf_sh > 0.5) { float s2 = sz.y * 18.0 / 1920.0 * 1.41421356; vec2 p = q - cp - vec2(0.0, sz.y * 12.0 / 1920.0);
        float ax = 0.5 * (erfA((p.x + hb.x) / s2) - erfA((p.x - hb.x) / s2)), ay = 0.5 * (erfA((p.y + hb.y) / s2) - erfA((p.y - hb.y) / s2));
        bg.rgb = kdim(bg.rgb, 1.0 - 0.667 * clamp(ax * ay, 0.0, 1.0)); }
    if (kf_gh > 0.0 && t.x >= 0.0 && t.y >= 0.0 && t.x <= 1.0 && t.y <= 1.0) bg = vec4(kdim(texN(t, sz).rgb, kf_gh), 1.0);
    return mix(bg, fg, ins);
}
vec4 rotAt(vec2 p, vec2 sz) {   // 畫布（旋轉後、轉場前）上螢幕座標 p 那一點
    float c = cos(kg_rot), s = sin(kg_rot);
    vec2 q = vec2(c * p.x + s * p.y, -s * p.x + c * p.y);   // 螢幕上（y 向下）順時針轉 kg_rot
    if (abs(q.x) <= sz.x * 0.5 && abs(q.y) <= sz.y * 0.5) return canvasAt(q, sz);
    if (kg_bg < 0.5) return vec4(0.0, 0.0, 0.0, 1.0);
    return zOn() ? zbg(p, sz) : bgAt(p, sz);
}
// color2 暈影（＝reel_text.vig_alpha；參數 color_params.json vig，monitor.js kvStr 算好）：畫布像素中心 → r＝√((u²+v²)/2)、m＝smoothstep(kv_in, kv_out, r)，
//   不透明度 |kv_k|×m 先量化成 8 位元（＝輸出 PNG 的 alpha），kv_k<0 疊黑、>0 疊白；在旋轉之後、轉場位移之前（＝輸出：旋轉 → 暈影 → 字幕 → 轉場）。kv_sc＝分割比對的線（畫布比例，左邊＝原圖不畫）。
vec4 kvAt(vec4 col, vec2 p, vec2 sz) {
    if (kv_k == 0.0 || (kv_sc > -0.5 && p.x / sz.x + 0.5 < kv_sc)) return col;
    vec2 uv = (floor(p + sz * 0.5) + 0.5) / sz * 2.0 - 1.0;
    float r = sqrt(dot(uv, uv) * 0.5), t = clamp((r - kv_in) / max(kv_out - kv_in, 1e-4), 0.0, 1.0);
    float a = floor(255.0 * abs(kv_k) * t * t * (3.0 - 2.0 * t) + 0.5) / 255.0;
    if (kv_k < 0.0) return vec4(kdim(col.rgb, 1.0 - a), col.a);
    return vec4(col.rgb + (vec3(kg_pq > 0.5 ? 0.58 : 1.0) - col.rgb) * a, col.a);   // EDR（PQ）往 203 nit 白混（近似；EDR 下調色頁本來就標「以成片為準」）
}
vec4 hook() {
    vec2 sz = HOOKED_size;
    if (kg_rot == 0.0 && kg_tz == 1.0 && kg_tx == 0.0 && kg_ty == 0.0 && !zOn()) {
        if (kv_k == 0.0) return HOOKED_tex(HOOKED_pos);
        return kvAt(HOOKED_tex(HOOKED_pos), (HOOKED_pos * sz - sz * 0.5) * vec2(kg_fx, kg_fy), sz);
    }
    vec2 p = (HOOKED_pos * sz - sz * 0.5) * vec2(kg_fx, kg_fy);   // 貼圖 → 螢幕座標
    p = (p - vec2(kg_tx, kg_ty) * sz * kg_tz) / kg_tz;   // 先拿掉轉場的縮放／位移（輸出是轉完才做轉場）
    if (abs(p.x) > sz.x * 0.5 || abs(p.y) > sz.y * 0.5) return vec4(0.0, 0.0, 0.0, 1.0);   // 轉場推開／縮小後畫布外＝黑（＝輸出）
    return kvAt(rotAt(p, sz), p, sz);
}
//!PARAM kgl1_x0
//!TYPE float
0.0
//!PARAM kgl1_y0
//!TYPE float
0.0
//!PARAM kgl1_x1
//!TYPE float
0.0
//!PARAM kgl1_y1
//!TYPE float
0.0
//!PARAM kgl1_r
//!TYPE float
0.0
//!PARAM kgl1_s
//!TYPE float
0.0
//!PARAM kgl1_a
//!TYPE float
0.0
//!PARAM kgl2_x0
//!TYPE float
0.0
//!PARAM kgl2_y0
//!TYPE float
0.0
//!PARAM kgl2_x1
//!TYPE float
0.0
//!PARAM kgl2_y1
//!TYPE float
0.0
//!PARAM kgl2_r
//!TYPE float
0.0
//!PARAM kgl2_s
//!TYPE float
0.0
//!PARAM kgl2_a
//!TYPE float
0.0
//!HOOK OUTPUT
//!BIND HOOKED
//!DESC kacha glass
// cardb2 霧面玻璃預覽（＝輸出 reel_render glass_parts：字卡玻璃形狀底下的畫面模糊）。OUTPUT 階段、旋轉／調色之後、OSD／網頁字卡之前：
// 字卡的染色／高光／顆粒／邊光由字卡點陣自己畫在這之上；這裡只把「玻璃那塊」底下的畫面模糊。形狀＝圓角矩形近似（monitor.js 從字卡遮罩量出範圍與圓角）。
// kglN_x0,y0,x1,y1＝範圍（視窗寬高比例，y 向下）；kglN_r＝圓角（視窗寬比例）；kglN_s＝模糊σ（視窗寬比例）；kglN_a＝強度（0～1＝字卡當下不透明度；0＝不處理）。
float glRbox(vec2 p, vec2 b, float r) { vec2 d = abs(p) - b + r; return length(max(d, vec2(0.0))) + min(max(d.x, d.y), 0.0) - r; }
vec4 glassOne(vec4 col, vec2 q, vec2 sz, float x0, float y0, float x1, float y1, float r, float s, float a) {
    if (a <= 0.001 || x1 <= x0 || y1 <= y0) return col;
    vec2 c = (vec2(x0 + x1, y0 + y1) * 0.5 - 0.5) * sz, h = vec2(x1 - x0, y1 - y0) * 0.5 * sz;
    float rr = min(r * sz.x, min(h.x, h.y)), d = glRbox(q - c, h, rr);
    if (d > 0.5) return col;
    float ins = clamp(0.5 - d, 0.0, 1.0) * clamp(a, 0.0, 1.0), sg = max(s * sz.x, 0.5); vec3 acc = vec3(0.0); float wsum = 0.0;
    for (int i = -4; i <= 4; i++) for (int j = -4; j <= 4; j++) {
        vec2 o = vec2(float(i), float(j)) * sg * 0.5; float w = exp(-dot(o, o) / (2.0 * sg * sg));
        vec2 u = clamp((q + o) * vec2(kg_fx, kg_fy) / sz + 0.5, vec2(0.0), vec2(1.0));
        acc += HOOKED_tex(u).rgb * w; wsum += w;
    }
    return vec4(mix(col.rgb, acc / wsum, ins), col.a);
}
vec4 hook() {
    vec4 col = HOOKED_tex(HOOKED_pos);
    if (kgl1_a <= 0.001 && kgl2_a <= 0.001) return col;
    vec2 sz = HOOKED_size, q = (HOOKED_pos * sz - sz * 0.5) * vec2(kg_fx, kg_fy);   // 貼圖 → 螢幕座標（同 kacha rotate）
    col = glassOne(col, q, sz, kgl1_x0, kgl1_y0, kgl1_x1, kgl1_y1, kgl1_r, kgl1_s, kgl1_a);
    return glassOne(col, q, sz, kgl2_x0, kgl2_y0, kgl2_x1, kgl2_y1, kgl2_r, kgl2_s, kgl2_a);
}
