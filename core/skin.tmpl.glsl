// core/skin.tmpl.glsl —— 磨皮 BETA（0.5.87）監視器 shader 範本。來源：~/Developer/kacha_skinlab（第二版 ab3f057）skinlab.tmpl.glsl＋common.glsl，
// 只留 A（高斯頻率分離）；core/skin.py build_glsl() 把 //@COMMON 展開到每個 pass、合成 pass 產生「有／無瑕疵修補」兩個變體、填入 SKL_FACES，
// 寫到 <專案>/reel/skin/skin_<簽章>.glsl，main.js 用 change-list glsl-shaders pre 載入（排在 kgrot.glsl 前面：MAIN 階段先磨皮、再調色，OUTPUT 才旋轉／縮放）。
//
// 核心公式（全部像素對位、對稱核，不位移任何像素）：
//   L  = 低頻（可分離高斯 σ，1/2 解析度）；H = I − L
//   分頻：G2 = L 再模糊到 σ·band_med、G3 = σ·band_large → 細 Df=I−L、中 Dm=L−G2、大 Dl=G2−G3
//   w_x = 1 − 強度·d_x·門檻(|Dx| 低於 d_thr 才磨)·(1 − 邊緣保護)
//   out = mix(I, tone(G3 + wl·Dl + wm·Dm) + wf·Df, 遮罩)  （強度 0 → out ≡ I）
// 瑕疵修補：DoG（1/2 解析度）找暗點/紅點 → 合成 pass 以周圍一圈較亮鄰居平均取代（I 與 L 一起換）。
//
// Kacha 版差異：mpv gpu-next 的 hook 拿不到 PTS（實測 shaderc「'PTS' : undeclared identifier」），臉資料不能逐格查表 →
//   每個片段一組（SKL_FACES 每 4 列＝一個片段：4 張臉），臉橢圓＝整段軌跡平滑後的聯集；sk_row＝目前片段（-1＝不處理，所有 pass 跳過）。
//   逐片段參數（強度、分頻、門檻、勻化、瑕疵、銳利、σ、膚色範圍…）也放在貼圖（第 8～11 欄），換片段只改 sk_row 一個值（edlcrop.lua 在段界提早換）。
//   拖強度／銳利拉桿＝sk_lr（哪一列）＋sk_la／sk_ls 即時覆寫，放開後重產 shader。
// fix871：MAIN 階段的 HOOKED 是「這一格看得到的那塊來源」（video-crop／zoom／pan 之後），不是整張。畫面被推出視窗時只剩 1px →
//   WIDTH／HEIGHT 的除法四捨五入成 0 → libplacebo get_fbo 斷言（w && h）整個 App 閃退。所有 pass 的 WHEN 都帶「HOOKED 寬高 > 15」，太小就整組跳過。
// 座標：HOOKED_pos 左上原點；SKL_FACES 用來源像素座標（未旋轉的貼圖方向），t1 帶參考寬高。

//@COMMON_BEGIN（build_glsl 拿掉這一段，把它內嵌到每個 pass 的 //@COMMON）
// ---- skin common（每個 pass 都內嵌一份；mpv 沒有 #include）----
// 逐片段參數：SKL_FACES 列區塊 sk_row*4 起的第 8～11 欄（core/skin.py ROWP 同一張表）
int SKB() { return sk_row * 4; }
vec4 skP(int c, int r) { return texelFetch(SKL_FACES, ivec2(c, SKB() + r), 0); }
bool skLive() { return sk_lr >= 0 && sk_lr == sk_row; }
// fix871：MAIN 階段的 HOOKED 只有看得到的那塊來源 → 用 SKL_CROP 換回整張來源的比例座標（xy＝原點、zw＝可見範圍占整張的比例）
vec4 skCrop() { vec4 c = SKL_CROP_mul * texelFetch(SKL_CROP_raw, ivec2(0, 0), 0); return vec4(c.xy, HOOKED_size / max(floor(c.zw * 65536.0 + 0.5), vec2(1.0))); }
vec2 skPos(vec2 p) { vec4 c = skCrop(); return c.xy + p * c.zw; }
#define amount (skLive() ? sk_la : skP(8, 0).x)
#define d_fine (skP(8, 0).y)
#define d_med (skP(8, 0).z)
#define d_large (skP(8, 0).w)
#define d_thr (skP(9, 0).x)
#define tone (skP(9, 0).y)
#define tone_luma (skP(9, 0).z)
#define edge_protect (skP(9, 0).w)
#define blem_amt (skLive() && sk_lb >= 0.0 ? sk_lb : skP(10, 0).x)
#define enh_sharp (skLive() ? sk_ls : skP(10, 0).y)
#define enh_soft (skP(10, 0).z)
#define excl_on (int(skP(10, 0).w + 0.5))
// σ 是來源像素（參考寬 t1.y）；監視器播代理檔（例：540p）時貼圖比較小 → 依 HOOKED 寬換算，效果跟原檔一樣
float skScale() { return HOOKED_size.x / max(texelFetch(SKL_FACES, ivec2(1, SKB()), 0).y * skCrop().z, 1.0); }
// 代理檔補償（cm1 §3.1，decisions 2026-11-27）：代理檔（例 960 寬）細節頻段本來就少 → 同樣強度磨掉的細節只有輸出的 1/3；只加強細頻（中／大頻兩邊一致）。
// 係數 ＝ 1/√(σ縮放)（實測 960→2.0、1280→1.7、640→2.9 對齊輸出細節保留），1～3 封頂；播原檔解析度（縮放≥1）＝1，輸出（skin.py）不受影響。
float skProxyK() { return clamp(inversesqrt(max(skScale(), 1e-3)), 1.0, 3.0); }
#define sigma (skP(11, 0).x * skScale())
#define blem_sigma (skP(11, 0).y * skScale())
#define skin_lat (skP(11, 0).z)
#define skin_cb (skP(8, 1).x)
#define skin_cr (skP(8, 1).y)
#define skin_rcb (skP(8, 1).z)
#define skin_rcr (skP(8, 1).w)
#define skin_mode (int(skP(9, 1).x + 0.5))
#define skin_hue (skP(9, 1).y)
#define skin_hue_r (skP(9, 1).z)
#define skin_sat (skP(9, 1).w)
#define skin_sat_r (skP(10, 1).x)
#define skin_lum (skP(10, 1).y)
#define skin_lum_r (skP(10, 1).z)
bool rowOn() { return sk_row >= 0 && skP(11, 0).w > 0.5; }
float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec3 rgb2ycc(vec3 c) { float y = luma(c); return vec3(y, (c.b - y) / 1.8556, (c.r - y) / 1.5748); }
vec3 ycc2rgb(vec3 v) { float r = v.x + 1.5748 * v.z; float b = v.x + 1.8556 * v.y; return vec3(r, (v.x - 0.2126 * r - 0.0722 * b) / 0.7152, b); }
float ellD(vec2 p, vec4 e, float ang) {
    vec2 d = p - e.xy; float c = cos(ang), s = sin(ang);
    return length(vec2(c * d.x + s * d.y, -s * d.x + c * d.y) / max(e.zw, vec2(1e-3)));
}
// 臉橢圓（羽化）× 五官排除；SKL_FACES 每列一張臉：t0=(cx,cy,rx,ry) t1=(角度,參考寬,參考高,啟用) t2..t7=排除橢圓
float regionMask(vec2 pos) {
    pos = skPos(pos);
    float m = use_face == 1 ? 0.0 : 1.0;
    for (int f = 0; f < 4; f++) {
        vec4 t1 = texelFetch(SKL_FACES, ivec2(1, SKB() + f), 0);
        if (t1.w < 0.5) continue;
        vec2 p = pos * t1.yz;
        float w = 1.0;
        if (use_face == 1)
            w = 1.0 - smoothstep(1.0 - face_feather, 1.0, ellD(p, texelFetch(SKL_FACES, ivec2(0, SKB() + f), 0), t1.x));
        if (excl_on == 1 && w > 0.0)
            for (int i = 2; i < 8; i++) {
                vec4 x = texelFetch(SKL_FACES, ivec2(i, SKB() + f), 0);
                if (x.z > 0.0) w *= smoothstep(1.0, 1.0 + excl_feather, ellD(p, x, t1.x));
            }
        m = use_face == 1 ? max(m, w) : m * w;
    }
    return m;
}
// ROI 早退：臉橢圓外擴（1.3 倍＋濾波半徑）以外的像素整個 pass 直接跳過
bool roi(vec2 pos) {
    if (!rowOn()) return false;
    if (use_face == 0) return true;
    pos = skPos(pos);
    for (int f = 0; f < 4; f++) {
        vec4 t1 = texelFetch(SKL_FACES, ivec2(1, SKB() + f), 0);
        if (t1.w < 0.5) continue;
        vec4 e = texelFetch(SKL_FACES, ivec2(0, SKB() + f), 0);
        e.zw = e.zw * 1.3 + vec2(6.0 * max(sigma, blem_sigma) + 8.0);
        if (ellD(pos * t1.yz, e, t1.x) < 1.0) return true;
    }
    return false;
}
// 分頻 G2/G3 pass 的 ROI（之後增強的全畫面柔焦也要用到）
bool enhOn() { return enh_sharp > 0.0 || enh_soft > 0.0 || enh_warm != 0.0 || enh_tint != 0.0 || enh_bright != 0.0 || enh_contrast != 0.0; }
bool roiG(vec2 pos) { return roi(pos) || (enh_scope == 1 && enh_soft > 0.0); }
// 臉橢圓（羽化、不扣五官）：銳利度「只在遮罩內」模式＝臉內非皮膚（眼、眉、唇、睫毛）
float faceRegion(vec2 pos) {
    if (use_face == 0) return 1.0;
    pos = skPos(pos);
    float m = 0.0;
    for (int f = 0; f < 4; f++) {
        vec4 t1 = texelFetch(SKL_FACES, ivec2(1, SKB() + f), 0);
        if (t1.w < 0.5) continue;
        m = max(m, 1.0 - smoothstep(1.0 - face_feather, 1.0, ellD(pos * t1.yz, texelFetch(SKL_FACES, ivec2(0, SKB() + f), 0), t1.x)));
    }
    return m;
}
// 色相（度）、HSV 飽和度、Rec.709 亮度
vec3 hsy(vec3 c) {
    float mx = max(c.r, max(c.g, c.b)), mn = min(c.r, min(c.g, c.b)), d = mx - mn, h = 0.0;
    if (d > 1e-5) {
        if (mx == c.r) h = mod((c.g - c.b) / d, 6.0);
        else if (mx == c.g) h = (c.b - c.r) / d + 2.0;
        else h = (c.r - c.g) / d + 4.0;
    }
    return vec3(h * 60.0, mx > 1e-5 ? d / mx : 0.0, luma(c));
}
float softBand(float d, float r) { return 1.0 - smoothstep(r, r * (1.0 + max(skin_feather, 1e-3)), d); }
float skinMask(vec3 c) {
    float lat = max(1.0 + skin_lat, 0.05);
    if (skin_mode == 1) {
        vec3 h = hsy(c);
        float dh = abs(mod(h.x - skin_hue + 540.0, 360.0) - 180.0);
        return softBand(dh, skin_hue_r * lat) * softBand(abs(h.y - skin_sat), skin_sat_r * lat) * softBand(abs(h.z - skin_lum), skin_lum_r * lat);
    }
    vec3 y = rgb2ycc(c);
    float wc = 1.0 - smoothstep(1.0, 1.0 + skin_feather, length((y.yz - vec2(skin_cb, skin_cr)) / (vec2(skin_rcb, skin_rcr) * lat)));
    float wl = smoothstep(luma_lo - 0.08, luma_lo, y.x) * (1.0 - smoothstep(luma_hi, luma_hi + 0.03, y.x));
    return wc * wl;
}
float LR() { return float(lowres); }
float lowSigma() { return max(sigma / float(lowres), 0.4); }            // 低頻 pass 內（低解析度像素）的 σ
vec4 withMask(vec3 L) { return vec4(L, skinMask(L) * regionMask(HOOKED_pos)); }
// ---- end skin common ----
//@COMMON_END

//!PARAM sk_row
//!DESC 目前片段在 SKL_FACES 的列區塊（-1＝不處理）
//!TYPE DYNAMIC int
//!MINIMUM -1
//!MAXIMUM 4095
-1

//!PARAM sk_lr
//!DESC 拖拉桿即時覆寫的片段列（-1＝不覆寫）
//!TYPE DYNAMIC int
//!MINIMUM -1
//!MAXIMUM 4095
-1

//!PARAM sk_la
//!DESC 即時覆寫：強度（0..1）
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM sk_ls
//!DESC 即時覆寫：銳利（0..1）
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM sk_lb
//!DESC 即時覆寫：修瑕疵量（-1＝用片段本身的值；開關即時切換用 0／1）
//!TYPE DYNAMIC float
//!MINIMUM -1.0
//!MAXIMUM 1.0
-1.0

//!PARAM lowres
//!DESC 低頻層計算解析度除數（1=原解析度、2=1/2：低頻本來就平滑，省 4 倍頻寬）
//!TYPE DYNAMIC int
//!MINIMUM 1
//!MAXIMUM 4
2

//!PARAM band_med
//!DESC 中尺度 σ = σ × 此倍數（G2）
//!TYPE DYNAMIC float
//!MINIMUM 1.5
//!MAXIMUM 6.0
3.0

//!PARAM band_large
//!DESC 大尺度 σ = σ × 此倍數（G3）
//!TYPE DYNAMIC float
//!MINIMUM 4.0
//!MAXIMUM 20.0
9.0

//!PARAM edge_thr
//!DESC 邊緣門檻（低頻亮度梯度）
//!TYPE DYNAMIC float
//!MINIMUM 0.005
//!MAXIMUM 0.3
0.06

//!PARAM tone_scale
//!DESC 勻化半徑 = σ × 此倍數
//!TYPE DYNAMIC float
//!MINIMUM 2.0
//!MAXIMUM 12.0
5.0

//!PARAM blemish
//!DESC 有任何片段開瑕疵修補（>0 才建瑕疵 pass；逐片段的量在貼圖）
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.0

//!PARAM blem_thr
//!DESC 瑕疵門檻（DoG 響應）
//!TYPE DYNAMIC float
//!MINIMUM 0.002
//!MAXIMUM 0.1
0.015

//!PARAM use_face
//!DESC 遮罩限定臉部橢圓（0=全畫面只看膚色）
//!TYPE DYNAMIC int
//!MINIMUM 0
//!MAXIMUM 1
1

//!PARAM face_feather
//!DESC 臉橢圓羽化（橢圓半徑比例）
//!TYPE DYNAMIC float
//!MINIMUM 0.01
//!MAXIMUM 0.8
0.25

//!PARAM excl_feather
//!DESC 五官排除羽化
//!TYPE DYNAMIC float
//!MINIMUM 0.01
//!MAXIMUM 1.5
0.45

//!PARAM skin_feather
//!DESC 膚色範圍羽化（半徑比例）
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 3.0
0.8

//!PARAM luma_lo
//!DESC 膚色亮度下限
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.12

//!PARAM luma_hi
//!DESC 膚色亮度上限
//!TYPE DYNAMIC float
//!MINIMUM 0.0
//!MAXIMUM 1.0
0.97

//!PARAM enh_scope
//!DESC 增強範圍 0=只在遮罩內（銳利只對臉內五官） 1=全畫面（銳利對所有非皮膚）
//!TYPE DYNAMIC int
//!MINIMUM 0
//!MAXIMUM 1
0

//!PARAM enh_warm
//!DESC 增強：暖色（+暖 −冷）
//!TYPE DYNAMIC float
//!MINIMUM -1.0
//!MAXIMUM 1.0
0.0

//!PARAM enh_tint
//!DESC 增強：色調（+洋紅 −綠）
//!TYPE DYNAMIC float
//!MINIMUM -1.0
//!MAXIMUM 1.0
0.0

//!PARAM enh_bright
//!DESC 增強：亮度
//!TYPE DYNAMIC float
//!MINIMUM -1.0
//!MAXIMUM 1.0
0.0

//!PARAM enh_contrast
//!DESC 增強：對比
//!TYPE DYNAMIC float
//!MINIMUM -1.0
//!MAXIMUM 1.0
0.0

//!PARAM view
//!DESC 顯示 0=結果 1=低頻 2=細頻 3=遮罩 4=瑕疵圖 5=邊緣保護 6=差異×8 7=中頻 8=大頻 9=遮罩黑白
//!TYPE DYNAMIC int
//!MINIMUM 0
//!MAXIMUM 9
0

//!PARAM high_gain
//!DESC 高頻顯示增益（只影響 view=2）
//!TYPE DYNAMIC float
//!MINIMUM 1.0
//!MAXIMUM 8.0
1.0

//@FACES

//!HOOK LUMA
//!HOOK RGB
//!HOOK XYZ
//!BIND HOOKED
//!SAVE SKL_CROP
//!WIDTH 2
//!HEIGHT 2
//!WHEN sk_row 1 +
//!DESC skin 來源可見範圍（xy＝裁切原點／整張大小、zw＝整張大小／65536）
vec4 hook() { return vec4(HOOKED_off / HOOKED_size, HOOKED_size / 65536.0); }

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_BLMH
//!WIDTH HOOKED.w lowres /
//!HEIGHT HOOKED.h lowres /
//!WHEN blemish 0 > sk_row 1 + * HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 瑕疵 DoG 橫向
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return vec4(0.0);
    float s1 = max(blem_sigma / LR(), 0.4), s2 = 3.0 * s1;
    int n = int(ceil(3.0 * s2));
    vec4 acc = vec4(0.0); vec2 ws = vec2(0.0);
    for (int i = -n; i <= n; i++) {
        float x = float(i);
        vec2 w = exp(-0.5 * x * x / vec2(s1 * s1, s2 * s2));
        vec3 y = rgb2ycc(HOOKED_tex(HOOKED_pos + vec2(x * LR(), 0.0) * HOOKED_pt).rgb);
        acc += vec4(w.x * y.x, w.x * y.z, w.y * y.x, w.y * y.z);
        ws += w;
    }
    return acc / vec4(ws.x, ws.x, ws.y, ws.y);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_BLMH
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_BLM
//!WIDTH HOOKED.w lowres /
//!HEIGHT HOOKED.h lowres /
//!WHEN blemish 0 > sk_row 1 + * HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 瑕疵 DoG 縱向
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return vec4(0.0);
    float s1 = max(blem_sigma / LR(), 0.4), s2 = 3.0 * s1;
    int n = int(ceil(3.0 * s2));
    vec4 acc = vec4(0.0); vec2 ws = vec2(0.0);
    for (int i = -n; i <= n; i++) {
        float x = float(i);
        vec2 w = exp(-0.5 * x * x / vec2(s1 * s1, s2 * s2));
        vec4 v = SKL_BLMH_texOff(vec2(0.0, x));
        acc += vec4(w.x * v.xy, w.y * v.zw);
        ws += w;
    }
    return acc / vec4(ws.x, ws.x, ws.y, ws.y);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_LOWH
//!WIDTH HOOKED.w lowres /
//!HEIGHT HOOKED.h lowres /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab A 高斯 橫向
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return HOOKED_tex(HOOKED_pos);
    float s = lowSigma();
    float R = ceil(3.0 * s);
    float st = max(1.0, R / 24.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st;
        float w = exp(-0.5 * x * x / (s * s));
        acc += w * HOOKED_tex(HOOKED_pos + vec2(x * LR(), 0.0) * HOOKED_pt); ws += w;
    }
    return acc / ws;
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_LOWH
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_LOW
//!WIDTH HOOKED.w lowres /
//!HEIGHT HOOKED.h lowres /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab A 高斯 縱向（alpha＝遮罩）
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return vec4(HOOKED_tex(HOOKED_pos).rgb, 0.0);
    float s = lowSigma();
    float R = ceil(3.0 * s);
    float st = max(1.0, R / 24.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st;
        float w = exp(-0.5 * x * x / (s * s));
        acc += w * SKL_LOWH_texOff(vec2(0.0, x)); ws += w;
    }
    return withMask(acc.rgb / ws);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_LOW
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_TONEH
//!WIDTH HOOKED.w 4 /
//!HEIGHT HOOKED.h 4 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 膚色勻化 大半徑低頻 橫向（1/4 解析度，只平均皮膚：遮罩加權正規化卷積）
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return vec4(0.0);
    float s = max(sigma, 0.3) * tone_scale;
    float st = 3.0 * s / 12.0;
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -12; i <= 12; i++) {
        float x = float(i) * st;
        vec2 p = HOOKED_pos + vec2(x, 0.0) * HOOKED_pt;
        vec4 c = SKL_LOW_tex(p);
        float w = exp(-0.5 * x * x / (s * s));
        float m = c.a + 1e-4;
        acc += w * vec4(m * c.rgb, m); ws += w;
    }
    return acc / ws;   // rgb 已乘遮罩權重、a = 權重
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_TONEH
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_TONE
//!WIDTH HOOKED.w 4 /
//!HEIGHT HOOKED.h 4 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 膚色勻化 大半徑低頻 縱向（1/4 解析度）
//@COMMON
vec4 hook() {
    if (!roi(HOOKED_pos)) return vec4(0.0);
    float s = max(sigma, 0.3) * tone_scale;
    float st = 3.0 * s / 12.0;
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -12; i <= 12; i++) {
        float y = float(i) * st;
        float w = exp(-0.5 * y * y / (s * s));
        acc += w * SKL_TONEH_tex(HOOKED_pos + vec2(0.0, y) * HOOKED_pt); ws += w;
    }
    return acc / ws;
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_LOW
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_G2H
//!WIDTH HOOKED.w 4 /
//!HEIGHT HOOKED.h 2 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 分頻 中尺度 G2 橫向（1/4×1/2）
//@COMMON
vec4 hook() {
    if (!roiG(HOOKED_pos)) return vec4(SKL_LOW_tex(HOOKED_pos).rgb, 1.0);
    // L 已是 σ 的高斯（或保邊版）→ 再疊 σ·√(bm²−1) 得到總 σ·bm
    float s = max(sigma, 0.3) * sqrt(band_med * band_med - 1.0) * SKL_LOW_size.x / HOOKED_size.x;
    s = max(s, 0.3);
    float R = ceil(3.0 * s), st = max(1.0, R / 12.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st, w = exp(-0.5 * x * x / (s * s));
        acc += w * SKL_LOW_tex(HOOKED_pos + vec2(x, 0.0) * SKL_LOW_pt); ws += w;
    }
    return vec4(acc.rgb / ws, 1.0);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_G2H
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_G2
//!WIDTH HOOKED.w 4 /
//!HEIGHT HOOKED.h 4 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 分頻 中尺度 G2 縱向（1/4）
//@COMMON
vec4 hook() {
    if (!roiG(HOOKED_pos)) return SKL_G2H_tex(HOOKED_pos);
    float s = max(sigma, 0.3) * sqrt(band_med * band_med - 1.0) * SKL_G2H_size.y / HOOKED_size.y;
    s = max(s, 0.3);
    float R = ceil(3.0 * s), st = max(1.0, R / 12.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st, w = exp(-0.5 * x * x / (s * s));
        acc += w * SKL_G2H_tex(HOOKED_pos + vec2(0.0, x) * SKL_G2H_pt); ws += w;
    }
    return vec4(acc.rgb / ws, 1.0);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_G2
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_G3H
//!WIDTH HOOKED.w 8 /
//!HEIGHT HOOKED.h 4 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 分頻 大尺度 G3 橫向（1/8×1/4）
//@COMMON
vec4 hook() {
    if (!roiG(HOOKED_pos)) return SKL_G2_tex(HOOKED_pos);
    float s = max(sigma, 0.3) * sqrt(max(band_large * band_large - band_med * band_med, 1.0)) * SKL_G2_size.x / HOOKED_size.x;
    s = max(s, 0.3);
    float R = ceil(3.0 * s), st = max(1.0, R / 12.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st, w = exp(-0.5 * x * x / (s * s));
        acc += w * SKL_G2_tex(HOOKED_pos + vec2(x, 0.0) * SKL_G2_pt); ws += w;
    }
    return vec4(acc.rgb / ws, 1.0);
}

//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_G3H
//!BIND SKL_FACES
//!BIND SKL_CROP
//!SAVE SKL_G3
//!WIDTH HOOKED.w 8 /
//!HEIGHT HOOKED.h 8 /
//!WHEN sk_row 1 + HOOKED.w 15 > * HOOKED.h 15 > *
//!DESC skinlab 分頻 大尺度 G3 縱向（1/8）
//@COMMON
vec4 hook() {
    if (!roiG(HOOKED_pos)) return SKL_G3H_tex(HOOKED_pos);
    float s = max(sigma, 0.3) * sqrt(max(band_large * band_large - band_med * band_med, 1.0)) * SKL_G3H_size.y / HOOKED_size.y;
    s = max(s, 0.3);
    float R = ceil(3.0 * s), st = max(1.0, R / 12.0);
    int n = int(ceil(R / st));
    vec4 acc = vec4(0.0); float ws = 0.0;
    for (int i = -n; i <= n; i++) {
        float x = float(i) * st, w = exp(-0.5 * x * x / (s * s));
        acc += w * SKL_G3H_tex(HOOKED_pos + vec2(0.0, x) * SKL_G3H_pt); ws += w;
    }
    return vec4(acc.rgb / ws, 1.0);
}

//@COMPOSITE_BEGIN
//!HOOK MAIN
//!BIND HOOKED
//!BIND SKL_LOW
//!BIND SKL_TONE
//!BIND SKL_G2
//!BIND SKL_G3
//!BIND SKL_FACES
//!BIND SKL_CROP
//@BLEM_HDR
//!DESC skinlab 合成：分頻衰減＋勻化，遮罩混回
//@COMMON
//@BLEM_DEF
float gate(vec3 D) { return 1.0 - smoothstep(d_thr, 2.0 * d_thr, abs(luma(D))); }   // 反差低於門檻 → 1（磨）
vec4 hook() {
    vec4 I = HOOKED_tex(HOOKED_pos);
    vec3 I0 = I.rgb;                               // 原圖（瑕疵修補會改 I）
    bool inRoi = roi(HOOKED_pos);
    if (view == 4 && (HAS_BLEM == 0 || !inRoi)) return HAS_BLEM == 1 ? vec4(0.0, 0.0, 0.0, 1.0) : I;
    bool enh = enhOn();
    if (!inRoi && !(enh && enh_scope == 1)) return view == 0 ? I : (view == 6 || view == 9 ? vec4(0.0, 0.0, 0.0, 1.0) : I * 0.25);
    vec3 o = I.rgb;
    float m = 0.0, e = 0.0;
    if (inRoi) {
        vec4 L4 = SKL_LOW_tex(HOOKED_pos);
        vec3 L = L4.rgb;
#if HAS_BLEM
        // 小瑕疵修補（併在合成 pass，省一個 4K pass）：DoG 找暗點／紅點 → 8 方向都比中心亮才算點
        // （排除皺紋、眼皮、鼻翼、唇線這種線）→ 以周圍一圈「不比平均暗」的鄰居平均取代 I，L 也換成同值（瑕疵的暗度不留在低頻）
        float mb = 0.0;
        {
            vec4 d = SKL_BLM_tex(HOOKED_pos);
            float resp = (d.z - d.x) + 0.6 * (d.y - d.w);
            mb = smoothstep(blem_thr, 2.0 * blem_thr, resp) * L4.a * blem_amt * min(1.0, amount * 4.0);
            if (mb > 0.0) {
                float rr = 2.5 * blem_sigma + 1.0;
                vec3 ring[8]; float ym = 0.0, cnt = 0.0;
                for (int i = 0; i < 8; i++) {
                    float an = float(i) * 0.785398;
                    ring[i] = HOOKED_texOff(rr * vec2(cos(an), sin(an))).rgb;
                    float y = luma(ring[i]); ym += y; cnt += step(d.x + 0.5 * blem_thr, y);
                }
                ym /= 8.0;
                mb *= smoothstep(6.5, 7.8, cnt);
                vec4 acc = vec4(0.0);
                for (int i = 0; i < 8; i++) { float w = step(ym - 0.004, luma(ring[i])); acc += vec4(ring[i] * w, w); }
                vec3 med = acc.rgb / max(acc.a, 1.0);
                I.rgb = mix(I.rgb, med, mb);
                L = mix(L, med, mb);
            }
        }
        if (view == 4) return vec4(vec3(mb), 1.0);
#endif
        vec3 G2 = SKL_G2_tex(HOOKED_pos).rgb, G3 = SKL_G3_tex(HOOKED_pos).rgb;
        vec3 Df = I.rgb - L, Dm = L - G2, Dl = G2 - G3;
        vec4 T4 = SKL_TONE_tex(HOOKED_pos);
        vec3 T = T4.a > 1e-3 ? T4.rgb / T4.a : L;      // 正規化卷積：只有皮膚參與平均
        float a = amount;
        // 邊緣保護：低頻亮度梯度（跨 ±σ）大的地方各頻帶都不磨
        float s = max(sigma, 0.5);
        float gx = luma(SKL_LOW_tex(HOOKED_pos + vec2(s, 0.0) * HOOKED_pt).rgb) - luma(SKL_LOW_tex(HOOKED_pos - vec2(s, 0.0) * HOOKED_pt).rgb);
        float gy = luma(SKL_LOW_tex(HOOKED_pos + vec2(0.0, s) * HOOKED_pt).rgb) - luma(SKL_LOW_tex(HOOKED_pos - vec2(0.0, s) * HOOKED_pt).rgb);
        e = smoothstep(0.5 * edge_thr, 1.5 * edge_thr, length(vec2(gx, gy))) * edge_protect;
        float ae = a * (1.0 - e);
        float wf = max(0.0, 1.0 - ae * d_fine * skProxyK() * gate(Df));
        float wm = 1.0 - ae * d_med * gate(Dm);
        float wl = 1.0 - ae * d_large * gate(Dl);
        vec3 low = G3 + wl * Dl + wm * Dm;             // wl = wm = 1 → low ≡ L
        // 低頻層推勻：色度往大半徑低頻靠，亮度只靠一點（避免臉變扁平）
        vec3 yl = rgb2ycc(low), yt = rgb2ycc(T);
        float tt = tone * a;
        vec3 Lt = ycc2rgb(vec3(mix(yl.x, yt.x, tt * tone_luma), mix(yl.yz, yt.yz, tt)));
        vec3 sm = Lt + wf * Df;
        m = L4.a;   // 遮罩＝低頻 pass 算好的（膚色用低頻色判斷，避免雜點；上採樣後自然平滑）
        o = clamp(mix(I.rgb, sm, m), 0.0, 1.0);
        if (view == 1) return vec4(Lt, 1.0);
        if (view == 2) return vec4(clamp(Df * 0.5 * high_gain + 0.5, 0.0, 1.0), 1.0); // = PS Scale2 Offset128 的樣子
        if (view == 7) return vec4(clamp(Dm * 0.5 * high_gain + 0.5, 0.0, 1.0), 1.0);
        if (view == 8) return vec4(clamp(Dl * 0.5 * high_gain + 0.5, 0.0, 1.0), 1.0);
    }
    if (view == 3) return vec4(mix(I.rgb * 0.3, vec3(1.0, 0.85, 0.6), m), 1.0);
    if (view == 9) return vec4(vec3(m), 1.0);
    if (view == 5) return vec4(mix(I.rgb * 0.3, vec3(0.3, 0.8, 1.0), e * m), 1.0);
    // ---- 增強（磨皮後）：全部是逐像素運算＋對稱核，不位移 ----
    if (enh) {
        float wc = enh_scope == 1 ? 1.0 : m;                       // 色彩／光暈作用範圍
        if (enh_sharp > 0.0) {
            // 3×3 帳篷模糊（4 個雙線性取樣）→ 反銳化；只加在非皮膚：遮罩內模式 = 臉橢圓內的五官，全畫面 = 所有非膚色
            vec3 b = 0.25 * (HOOKED_texOff(vec2(-0.5, -0.5)).rgb + HOOKED_texOff(vec2(0.5, -0.5)).rgb +
                             HOOKED_texOff(vec2(-0.5, 0.5)).rgb + HOOKED_texOff(vec2(0.5, 0.5)).rgb);
            float ws = enh_scope == 1 ? 1.0 - (inRoi ? m : skinMask(b)) : faceRegion(HOOKED_pos) * (1.0 - m);
            o += enh_sharp * 2.0 * ws * (I.rgb - b);
        }
        if (enh_soft > 0.0) {
            vec3 G = SKL_G2_tex(HOOKED_pos).rgb;
            vec3 scr = 1.0 - (1.0 - o) * (1.0 - G);                // 濾色＝光暈
            o = mix(o, mix(o, scr, 0.6) * (1.0 - 0.15 * enh_soft) + 0.15 * enh_soft * G, enh_soft * wc);
        }
        vec3 c = o;
        c += vec3(0.06, 0.0, -0.06) * enh_warm;                    // 暖：R 上 B 下
        c += vec3(0.012, -0.025, 0.012) * enh_tint;                   // 洋紅：G 下；綠：G 上
        c = (c - 0.5) * (1.0 + 0.5 * enh_contrast) + 0.5 + 0.15 * enh_bright;
        o = clamp(mix(o, c, wc), 0.0, 1.0);
    }
    if (view == 6) return vec4(abs(o - I0) * 8.0, 1.0);
    return vec4(o, I.a);
}
//@COMPOSITE_END
