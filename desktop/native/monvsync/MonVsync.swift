// swift2：監視器 vsync 送格（實驗開關 exp_mon_vsync；Mac 限定）。
// main.js 用 koffi 載入本 dylib：mpv 核心照舊由 main.js 建（vo=libmpv），這裡建 libmpv render context（gpu-next）、
// 一個標題 editdesk-monitor 的代理視窗＋CAMetalLayer View（＝原本 mpv 自己的視窗與 View；attachMon／monUnder 找的就是它），
// 由 CVDisplayLink 照影格的顯示時間挑 vsync（pts 排程），CAMetalLayer present(atTime:) 指定那一次 vsync 上屏（swift1 原型的做法）。
// 依據：內部開發報告、內部開發報告。
//
// C 介面（全部在主執行緒呼叫）：
//   int32  am_create(mpv_handle*, libmpv 路徑, 視窗標題)   0＝成功；負＝失敗（am_error() 讀原因）
//   void   am_hdr(int32 on)                                 1＝HDR（RGBA16F＋PQ 圖層＋EDR）；0＝SDR（BGRA8＋sRGB）
//   void   am_mode(const char*)                             pts（預設）｜latest（對照用）
//   const char* am_stats()                                  JSON 診斷
//   const char* am_error()
//   void   am_link(int32 on)                                測試用：0／1 停／開 CVDisplayLink（模擬鎖屏）；2 發螢幕醒來通知；3 停主路＋M2 兩條 link
//   void   am_destroy()                                     結束 App 前（mpv quit 之前）呼叫
//   xf2s2 溶接第二路（設計 內部開發報告 方案 B；S0 修正見 內部開發報告）：
//   int32  am_xf_create(mpv_handle* M2)                     M2＝main.js 建的第二個 mpv 核心（vo=libmpv、沒聲音、vd-queue 關）；這裡建它的 render context（同 share group）＋自己的執行緒（CVDisplayLink）。常駐不毀
//   void   am_xf_plan(const char* json)                     {"fps":30,"x":[{"n":n,"fr":[[k/n,主路EDL秒,M2 EDL秒]…],"sh":"B 的 glsl-shader-opts"}]}；空 x＝沒有溶接
//   void   am_xf_on(int32)                                  開／關混色（關＝M2 暫停、主路照舊 blit）
//   const char* am_xf_stats()                               JSON 診斷
//   int32  am_xf_snap(const char* png)                      測試用：最後一次上屏的畫面（主路＋混色）存 PNG（SDR）
import AppKit
import CoreVideo
import Darwin
import IOSurface
import ImageIO
import Metal
import OpenGL.GL3
import QuartzCore

// ---------- libmpv 函式（dlsym：用 main.js 已載入的同一份 libmpv） ----------
typealias FnCreate = @convention(c) (UnsafeMutablePointer<OpaquePointer?>, OpaquePointer, UnsafeMutablePointer<mpv_render_param>) -> Int32
typealias FnSetCb = @convention(c) (OpaquePointer, mpv_render_update_fn?, UnsafeMutableRawPointer?) -> Void
typealias FnUpdate = @convention(c) (OpaquePointer) -> UInt64
typealias FnRender = @convention(c) (OpaquePointer, UnsafeMutablePointer<mpv_render_param>) -> Int32
typealias FnGetInfo = @convention(c) (OpaquePointer, mpv_render_param) -> Int32
typealias FnVoid = @convention(c) (OpaquePointer) -> Void
typealias FnTime = @convention(c) (OpaquePointer) -> Int64
typealias FnErr = @convention(c) (Int32) -> UnsafePointer<CChar>
typealias FnPresented = @convention(c) (OpaquePointer, Int64, Int64, Int64) -> Void
typealias FnClient = @convention(c) (OpaquePointer, UnsafePointer<CChar>?) -> OpaquePointer?
typealias FnCmdAsync = @convention(c) (OpaquePointer, UInt64, UnsafeMutablePointer<UnsafePointer<CChar>?>) -> Int32
typealias FnObserve = @convention(c) (OpaquePointer, UInt64, UnsafePointer<CChar>, mpv_format) -> Int32
typealias FnWait = @convention(c) (OpaquePointer, Double) -> UnsafeMutablePointer<mpv_event>?
typealias FnWake = @convention(c) (OpaquePointer) -> Void
let PARAM_FRAME_PTS = mpv_render_param_type(rawValue: 100)   // xf2s2 patch（mpv-render-frame-pts.patch）：render 回報這次畫的那格 pts（double；沒 patch＝不寫、維持 -1e300）
let NOPTS = -1e300

struct MpvFns {
  let create: FnCreate, setCb: FnSetCb, update: FnUpdate, render: FnRender, getInfo: FnGetInfo, swap: FnVoid, free: FnVoid, timeNs: FnTime, err: FnErr
  let presented: FnPresented?   // swift3 patch（mpv-render-present-feedback.patch）：回報實際上屏時間；沒有＝舊行為
  let client: FnClient?, cmdAsync: FnCmdAsync?, observe: FnObserve?, wait: FnWait?, wake: FnWake?   // xf2s2：M2 控制用（client API，一定有）
  init?(_ h: UnsafeMutableRawPointer) {
    func f<T>(_ n: String, _ t: T.Type) -> T? { guard let p = dlsym(h, n) else { return nil }; return unsafeBitCast(p, to: t) }
    guard let a = f("mpv_render_context_create", FnCreate.self), let b = f("mpv_render_context_set_update_callback", FnSetCb.self),
          let c = f("mpv_render_context_update", FnUpdate.self), let d = f("mpv_render_context_render", FnRender.self),
          let e = f("mpv_render_context_get_info", FnGetInfo.self), let g = f("mpv_render_context_report_swap", FnVoid.self),
          let i = f("mpv_render_context_free", FnVoid.self), let j = f("mpv_get_time_ns", FnTime.self), let k = f("mpv_error_string", FnErr.self) else { return nil }
    create = a; setCb = b; update = c; render = d; getInfo = e; swap = g; free = i; timeNs = j; err = k
    presented = f("mpv_render_context_report_presented", FnPresented.self)
    client = f("mpv_create_client", FnClient.self); cmdAsync = f("mpv_command_async", FnCmdAsync.self); observe = f("mpv_observe_property", FnObserve.self)
    wait = f("mpv_wait_event", FnWait.self); wake = f("mpv_wakeup", FnWake.self)
  }
}

var tb = mach_timebase_info_data_t()
@inline(__always) func machNs(_ t: UInt64) -> Int64 { Int64(t &* UInt64(tb.numer) / UInt64(tb.denom)) }
@inline(__always) func nowNs() -> Int64 { machNs(mach_absolute_time()) }

// ---------- 監視器 View：layer＝CAMetalLayer（monUnder 靠 className 含 MetalLayer 找它） ----------
final class MonView: NSView {
  weak var owner: MonVsync?
  override init(frame: NSRect) { super.init(frame: frame) }
  required init?(coder: NSCoder) { fatalError() }
  override var isOpaque: Bool { true }
  override func hitTest(_ point: NSPoint) -> NSView? { nil }   // 不吃滑鼠（同 mpv 視窗 setIgnoresMouseEvents）
  override func setFrameSize(_ s: NSSize) { super.setFrameSize(s); owner?.sizeChanged() }
  override func viewDidChangeBackingProperties() { super.viewDidChangeBackingProperties(); owner?.sizeChanged() }
  override func viewDidMoveToWindow() { super.viewDidMoveToWindow(); owner?.windowChanged() }
  override func viewDidHide() { super.viewDidHide(); owner?.visChanged() }
  override func viewDidUnhide() { super.viewDidUnhide(); owner?.visChanged() }
}

struct Surf { var io: IOSurface; var tex: GLuint; var fbo: GLuint; var mtl: MTLTexture }

final class MonVsync {
  let mpv: OpaquePointer
  let F: MpvFns
  var rc: OpaquePointer?
  let cgl: CGLContextObj
  let ns: NSOpenGLContext
  let dev: MTLDevice
  let queue: MTLCommandQueue
  let layer = CAMetalLayer()
  var window: NSWindow!
  var view: MonView!
  var link: CVDisplayLink?
  var fallback: DispatchSourceTimer?
  let lock = NSLock()          // render 鎖：只有 render 路徑（CVDisplayLink 執行緒、備援計時器、destroy）拿；持鎖時會等 GPU／nextDrawable
  let pl = NSLock()            // 小鎖：參數與統計（主執行緒、Metal presented 回呼也會拿）——絕不在持 pl 時做會等待的事
  // 死鎖教訓（swift2 實測）：presented 回呼若拿 render 鎖，render 執行緒在 nextDrawable() 等 drawable、drawable 要等回呼跑完才還＝互等
  var periodNs: Int64 = 16_666_667
  var mode = "pts"
  var ahead: Int64 = 1         // swift3（實測 4K 要提前 1 個 vsync 才趕得上，見 內部開發報告）：mpv 給了 vsync（VSYNC_DUE）時，提前幾個 vsync 先畫好（present 仍指定在那個 vsync）
  // 主執行緒寫、render 執行緒讀（持 pl）
  var wantW = 0, wantH = 0, wantHdr = false, wantRedraw = true
  var visible = false          // 看不見（不在視窗裡、自己或上層 hidden）＝只 render 不上屏：nextDrawable() 在看不見的圖層可能每次等 1 秒
  var curW = 0, curH = 0, curHdr = false
  var surfs: [Surf] = []; var si = 0
  var forceDraw = true
  // 統計
  var vsyncs = 0, draws = 0, fbDraws = 0, presented = 0, late = 0, dropNoDrawable = 0
  var newReq: [Int64] = []     // 新影格「要求」上屏時間（outNs）：跟 newPres 對照＝挑格不穩還是上屏不穩
  var presZero = 0             // presented 回呼但 presentedTime＝0（沒真的上屏：被擋／被取代）
  var newPres: [Int64] = []    // 新影格實際上屏時間（presentedTime，ns）：節奏統計（相鄰間隔幾個 vsync）
  var lastVsyncNs: Int64 = 0, lastRenderMs = 0.0, maxRenderMs = 0.0
  // swift3 逐格追蹤（新影格）：seen＝render 端第一次看到這格、tgt＝mpv target_time（換成本機 ns）、out＝畫在哪個 vsync、at＝畫的當下、pres＝實際上屏
  struct Tr { var seen: Int64; var tgt: Int64; var out: Int64; var at: Int64; var pres: Int64; var due: Bool }
  var trace: [Tr] = []; var trBase = 0   // trBase＝trace[0] 的序號（presented 回呼用序號回填）
  var seenTgt: Int64 = 0, seenAt: Int64 = 0
  var displayID: CGDirectDisplayID = 0
  var xf: Xf?                  // xf2s2：溶接第二路（main 執行緒設、render 執行緒讀；持 pl）
  var lastPts: Double = NOPTS  // 最後畫的那格 pts（主路 EDL 秒；patch 回報）
  var lastShow: (MTLTexture, MTLTexture?, Double)?   // 最後一次上屏：主路貼圖、M2 貼圖、k（am_xf_snap 用）
  var pipes: [UInt: MTLRenderPipelineState] = [:]
  func mixPipe(_ f: MTLPixelFormat) -> MTLRenderPipelineState? {   // render 執行緒
    if let p = pipes[f.rawValue] { return p }
    let src = """
    #include <metal_stdlib>
    using namespace metal;
    struct V { float4 p [[position]]; float2 uv; };
    vertex V vs(uint i [[vertex_id]]) { float2 q[3] = { float2(-1, -1), float2(3, -1), float2(-1, 3) }; V o; o.p = float4(q[i], 0, 1); o.uv = float2((q[i].x + 1) * 0.5, 1 - (q[i].y + 1) * 0.5); return o; }
    fragment float4 fs(V v [[stage_in]], texture2d<float> a [[texture(0)]], texture2d<float> b [[texture(1)]], constant float &k [[buffer(0)]]) {
      uint2 c = uint2(v.p.xy); return mix(a.read(c), b.read(c), k); }
    """
    guard let lib = try? dev.makeLibrary(source: src, options: nil), let vf = lib.makeFunction(name: "vs"), let ff = lib.makeFunction(name: "fs") else { return nil }
    let d = MTLRenderPipelineDescriptor(); d.vertexFunction = vf; d.fragmentFunction = ff; d.colorAttachments[0].pixelFormat = f
    guard let p = try? dev.makeRenderPipelineState(descriptor: d) else { return nil }
    pipes[f.rawValue] = p; return p
  }
  func requestRedraw() { pl.lock(); wantRedraw = true; pl.unlock() }
  var observers: [NSObjectProtocol] = []
  var dead = false
  // lockmon：鎖屏／螢幕睡眠／外接螢幕重接回來後，CVDisplayLink 可能還綁在舊的（已經不在的）顯示器上、或停了不再回呼——以前只有「視窗換螢幕且編號不同」才重綁，
  // 同一個編號的螢幕醒來＝不重綁＝只剩備援計時器空轉 render 不上屏＝監視器停在最後一格（主路與 M2 都是）。醒來／解鎖／螢幕參數變＝強制重綁＋重啟兩條 link；
  // 另外備援計時器發現「視窗看得見、卻超過 1 秒沒有 vsync」也重綁一次（最多每 2 秒一次；不是定時重載，link 正常時永遠不會觸發）
  var sysObs: [(NotificationCenter, NSObjectProtocol)] = []
  var relinks = 0, relinkWhy = "", lastRelinkNs: Int64 = 0

  init?(mpv: OpaquePointer, fns: MpvFns, title: String, err: inout String) {
    self.mpv = mpv; F = fns
    guard let d = MTLCreateSystemDefaultDevice(), let q = d.makeCommandQueue() else { err = "沒有 Metal 裝置"; return nil }
    dev = d; queue = q
    let pfa: [NSOpenGLPixelFormatAttribute] = [UInt32(NSOpenGLPFAOpenGLProfile), UInt32(NSOpenGLProfileVersion3_2Core), UInt32(NSOpenGLPFAAccelerated), UInt32(NSOpenGLPFAColorSize), 24, UInt32(NSOpenGLPFAAlphaSize), 8, 0]
    guard let pf = NSOpenGLPixelFormat(attributes: pfa), let c = NSOpenGLContext(format: pf, share: nil), let co = c.cglContextObj else { err = "OpenGL context 建不起來"; return nil }
    ns = c; cgl = co
    // render context（OpenGL 後端、gpu-next 繪圖器）：要在 VO 建立前（main.js 在這之後才打開 force-window）
    CGLLockContext(cgl); CGLSetCurrentContext(cgl)
    let glLib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_LAZY)
    var glInit = mpv_opengl_init_params(get_proc_address: { ctx, name in dlsym(ctx, name!) }, get_proc_address_ctx: glLib)
    var api = Array(MPV_RENDER_API_TYPE_OPENGL.utf8CString), rn = Array("gpu-next".utf8CString)
    var adv: Int32 = 1
    var out: OpaquePointer?
    let r: Int32 = api.withUnsafeMutableBufferPointer { ap in rn.withUnsafeMutableBufferPointer { rp in
      var p = [mpv_render_param(type: MPV_RENDER_PARAM_API_TYPE, data: ap.baseAddress),
               mpv_render_param(type: MPV_RENDER_PARAM_OPENGL_INIT_PARAMS, data: &glInit),
               mpv_render_param(type: MPV_RENDER_PARAM_ADVANCED_CONTROL, data: &adv),
               mpv_render_param(type: mpv_render_param_type(rawValue: 23), data: rp.baseAddress),   // MPV_RENDER_PARAM_RENDERER（mpv master 2026-11-22）
               mpv_render_param(type: MPV_RENDER_PARAM_INVALID, data: nil)]
      return fns.create(&out, mpv, &p) } }
    CGLSetCurrentContext(nil); CGLUnlockContext(cgl)
    if r < 0 || out == nil { err = "mpv_render_context_create：" + String(cString: fns.err(r)); return nil }
    rc = out
    fns.setCb(out!, { _ in }, nil)   // 不靠回呼：每個 vsync 自己問 update
    // 代理視窗＋View（不 order：attachMon 的 addChildWindow 會把它排進來）
    layer.device = dev; layer.pixelFormat = .bgra8Unorm; layer.framebufferOnly = false
    layer.maximumDrawableCount = 3; layer.displaySyncEnabled = true; layer.isOpaque = true
    layer.colorspace = CGColorSpace(name: CGColorSpace.sRGB)
    layer.backgroundColor = CGColor(gray: 0, alpha: 1)
    window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 320, height: 180), styleMask: [.borderless], backing: .buffered, defer: false)
    window.title = title; window.isReleasedWhenClosed = false; window.alphaValue = 0; window.hasShadow = false
    window.ignoresMouseEvents = true; window.backgroundColor = .black; window.collectionBehavior = [.transient, .ignoresCycle]
    let cv = NSView(frame: window.contentView!.bounds); cv.autoresizesSubviews = true; window.contentView = cv
    view = MonView(frame: cv.bounds); view.owner = self; view.autoresizingMask = [.width, .height]
    view.layer = layer; view.wantsLayer = true   // layer-hosting：View 的 layer 就是我們的 CAMetalLayer
    cv.addSubview(view)
    if CVDisplayLinkCreateWithActiveCGDisplays(&link) != kCVReturnSuccess { err = "CVDisplayLink 建不起來"; return nil }
    let me = Unmanaged.passUnretained(self).toOpaque()
    CVDisplayLinkSetOutputCallback(link!, { _, _, out, _, _, ctx in
      Unmanaged<MonVsync>.fromOpaque(ctx!).takeUnretainedValue().onVsync(out); return kCVReturnSuccess }, me)
    windowChanged(); sizeChanged()
    CVDisplayLinkStart(link!)
    // 備援：螢幕睡著／鎖屏時 CVDisplayLink 不再回呼，vo_libmpv 每格會等 render 200 ms＝播放／指令變慢（W8 同類）→ 改由計時器空轉 render（不上屏）
    let t = DispatchSource.makeTimerSource(queue: DispatchQueue.global(qos: .userInteractive))
    t.schedule(deadline: .now() + 0.2, repeating: .milliseconds(20))
    t.setEventHandler { [weak self] in self?.onFallback() }
    t.resume(); fallback = t
    let ws = NSWorkspace.shared.notificationCenter, nc = NotificationCenter.default
    for (c, n, why) in [(ws, NSWorkspace.screensDidWakeNotification, "screens-wake"), (ws, NSWorkspace.didWakeNotification, "wake"), (ws, NSWorkspace.sessionDidBecomeActiveNotification, "session-active"),
                        (nc, NSApplication.didChangeScreenParametersNotification, "screen-params"), (DistributedNotificationCenter.default(), Notification.Name("com.apple.screenIsUnlocked"), "unlocked")] as [(NotificationCenter, Notification.Name, String)] {
      sysObs.append((c, c.addObserver(forName: n, object: nil, queue: .main) { [weak self] _ in self?.relink(why) }))
    }
  }

  // 主執行緒：照視窗現在所在的螢幕重綁兩條 CVDisplayLink 並重啟（link 執行緒可能正卡在 nextDrawable，Stop 會等它回呼結束 → 放到背景佇列做，不卡主執行緒）
  func relink(_ why: String) {
    guard !dead, let link = link else { return }
    let scr = view?.window?.screen ?? NSScreen.main
    let id = (scr?.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? displayID
    pl.lock(); edrMax = Double(scr?.maximumPotentialExtendedDynamicRangeColorComponentValue ?? 1); relinks += 1; relinkWhy = why; lastRelinkNs = nowNs(); let l2 = xf?.link; pl.unlock()
    displayID = id
    DispatchQueue.global(qos: .userInitiated).async { [weak self] in
      for l in [link, l2].compactMap({ $0 }) { CVDisplayLinkStop(l); if id != 0 { CVDisplayLinkSetCurrentCGDisplay(l, id) }; CVDisplayLinkStart(l) }
      let p = CVDisplayLinkGetNominalOutputVideoRefreshPeriod(link)
      guard let s = self else { return }
      s.pl.lock(); if p.timeValue > 0 && p.timeScale > 0 { s.periodNs = Int64(Double(p.timeValue) / Double(p.timeScale) * 1e9) }; s.wantRedraw = true; s.pl.unlock()
    }
  }

  // ---------- 主執行緒 ----------
  func sizeChanged() {
    guard let v = view else { return }
    let b = v.convertToBacking(v.bounds)
    let scale = v.window?.backingScaleFactor ?? 2
    layer.contentsScale = scale
    pl.lock(); wantW = max(1, Int(b.width.rounded())); wantH = max(1, Int(b.height.rounded())); wantRedraw = true; pl.unlock()
  }
  func windowChanged() {
    for o in observers { NotificationCenter.default.removeObserver(o) }; observers = []
    if let w = view?.window {
      observers.append(NotificationCenter.default.addObserver(forName: NSWindow.didChangeScreenNotification, object: w, queue: .main) { [weak self] _ in self?.screenChanged() })
      observers.append(NotificationCenter.default.addObserver(forName: NSWindow.didChangeOcclusionStateNotification, object: w, queue: .main) { [weak self] _ in self?.visChanged() })
      observers.append(NotificationCenter.default.addObserver(forName: NSWindow.didChangeBackingPropertiesNotification, object: w, queue: .main) { [weak self] _ in self?.sizeChanged() })
    }
    screenChanged(); sizeChanged(); visChanged()
  }
  func visChanged() {
    let v = view.map { $0.window != nil && !$0.isHiddenOrHasHiddenAncestor } ?? false
    let ov = view?.window.map { $0.occlusionState.contains(.visible) ? 1 : 0 } ?? -1
    pl.lock(); visible = v; occlVis = ov; if v { wantRedraw = true }; pl.unlock()
  }
  var edrMax: Double = 1
  var occlVis = -1             // 視窗 occlusionState 有 .visible（主執行緒更新）
  func screenChanged() {
    guard let link = link else { return }
    let scr = view?.window?.screen ?? NSScreen.main
    pl.lock(); edrMax = Double(scr?.maximumPotentialExtendedDynamicRangeColorComponentValue ?? 1); pl.unlock()
    guard let n = scr?.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else { return }
    let id = n.uint32Value; if id == displayID { return }
    displayID = id
    CVDisplayLinkSetCurrentCGDisplay(link, id)
    if let l2 = xf?.link { CVDisplayLinkSetCurrentCGDisplay(l2, id) }
    let p = CVDisplayLinkGetNominalOutputVideoRefreshPeriod(link)
    if p.timeValue > 0 && p.timeScale > 0 { pl.lock(); periodNs = Int64(Double(p.timeValue) / Double(p.timeScale) * 1e9); pl.unlock() }
  }
  func setHdr(_ on: Bool) {
    pl.lock(); wantHdr = on; wantRedraw = true; pl.unlock()
  }

  // ---------- render（持 lock） ----------
  func rebuild(_ w: Int, _ h: Int, _ hdrWant: Bool) {
    // GL 端：刪舊的
    for s in surfs { var t = s.tex, f = s.fbo; glDeleteFramebuffers(1, &f); glDeleteTextures(1, &t) }
    surfs = []; si = 0
    curW = w; curH = h; curHdr = hdrWant
    let hdr = curHdr
    for _ in 0..<3 {
      let props: [IOSurfacePropertyKey: Any] = [.width: curW, .height: curH, .bytesPerElement: hdr ? 8 : 4,
                                                .pixelFormat: hdr ? 0x52476841 /* 'RGhA' */ : 0x42475241 /* 'BGRA' */]
      guard let io = IOSurface(properties: props) else { continue }
      var t: GLuint = 0; glGenTextures(1, &t); glBindTexture(GLenum(GL_TEXTURE_RECTANGLE), t)
      if hdr {
        CGLTexImageIOSurface2D(cgl, GLenum(GL_TEXTURE_RECTANGLE), GLenum(GL_RGBA16F), GLsizei(curW), GLsizei(curH), GLenum(GL_RGBA), GLenum(GL_HALF_FLOAT), unsafeBitCast(io, to: IOSurfaceRef.self), 0)
      } else {
        CGLTexImageIOSurface2D(cgl, GLenum(GL_TEXTURE_RECTANGLE), GLenum(GL_RGBA), GLsizei(curW), GLsizei(curH), GLenum(GL_BGRA), GLenum(GL_UNSIGNED_INT_8_8_8_8_REV), unsafeBitCast(io, to: IOSurfaceRef.self), 0)
      }
      var f: GLuint = 0; glGenFramebuffers(1, &f); glBindFramebuffer(GLenum(GL_FRAMEBUFFER), f)
      glFramebufferTexture2D(GLenum(GL_FRAMEBUFFER), GLenum(GL_COLOR_ATTACHMENT0), GLenum(GL_TEXTURE_RECTANGLE), t, 0)
      let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: hdr ? .rgba16Float : .bgra8Unorm, width: curW, height: curH, mipmapped: false)
      d.usage = [.shaderRead]; d.storageMode = .shared
      guard let m = dev.makeTexture(descriptor: d, iosurface: unsafeBitCast(io, to: IOSurfaceRef.self), plane: 0) else { continue }
      surfs.append(Surf(io: io, tex: t, fbo: f, mtl: m))
    }
    glBindFramebuffer(GLenum(GL_FRAMEBUFFER), 0)
    // 圖層：HDR＝半浮點＋extended linear BT.2020＋EDR（1.0＝SDR 白，>1＝EDR 餘裕；mpv 輸出 target-trc=linear）；SDR＝BGRA8＋sRGB（＝合成器當 sRGB 轉到螢幕，同現在 under 模式，cm1 §1.1）
    // swift2 實測：半浮點配 itur_2100_PQ 時 macOS 不照 PQ 解（HLG 50% 灰就 255），改線性
    CATransaction.begin(); CATransaction.setDisableActions(true)
    layer.pixelFormat = hdr ? .rgba16Float : .bgra8Unorm
    layer.colorspace = CGColorSpace(name: hdr ? CGColorSpace.extendedLinearITUR_2020 : CGColorSpace.sRGB)
    layer.wantsExtendedDynamicRangeContent = hdr
    layer.drawableSize = CGSize(width: curW, height: curH)
    CATransaction.commit()
  }

  // 畫一格：mpv → IOSurface（GL），present＝是否送上屏（備援模式不送）
  struct Key { var mpvT: Int64 = 0; var due = false }   // mpvT＝NEXT_FRAME_INFO 的 target_time（mpv 時鐘）：回報上屏時間用的識別
  func draw(_ outNs: Int64, present: Bool, isNew: Bool = false, key: Key = Key()) {
    if surfs.isEmpty { return }
    CGLSetCurrentContext(cgl)
    var fbo = mpv_opengl_fbo(fbo: Int32(surfs[si].fbo), w: Int32(curW), h: Int32(curH), internal_format: curHdr ? Int32(GL_RGBA16F) : 0)
    var flip: Int32 = 0, block: Int32 = 0, pts: Double = NOPTS
    var p = [mpv_render_param(type: MPV_RENDER_PARAM_OPENGL_FBO, data: &fbo),
             mpv_render_param(type: MPV_RENDER_PARAM_FLIP_Y, data: &flip),
             mpv_render_param(type: MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, data: &block),
             mpv_render_param(type: PARAM_FRAME_PTS, data: &pts),
             mpv_render_param(type: MPV_RENDER_PARAM_INVALID, data: nil)]
    let a = nowNs()
    _ = F.render(rc!, &p)
    glFinish()   // GL 畫完才交給 Metal（IOSurface 共用記憶體；最簡單的同步）
    let ms = Double(nowNs() - a) / 1e6; pl.lock(); lastRenderMs = ms; maxRenderMs = max(maxRenderMs, ms); lastPts = pts; let x2 = xf; pl.unlock()
    if present {
      if let dr = layer.nextDrawable(), let cb = queue.makeCommandBuffer() {
        let src = surfs[si].mtl
        // xf2s2：溶接重疊中＝主路這格（A）的 pts 查 M2 的表得 k/n，跟 M2 已畫好的那格（B）在編碼值上線性混（＝輸出 xfade=fade）；其他時候照舊 blit
        let mx = x2?.mixFor(pts, dr.texture)
        if let (tb, k) = mx, dr.texture.width == src.width && dr.texture.height == src.height && dr.texture.pixelFormat == src.pixelFormat, let pipe = mixPipe(dr.texture.pixelFormat) {
          let rp = MTLRenderPassDescriptor(); rp.colorAttachments[0].texture = dr.texture; rp.colorAttachments[0].loadAction = .dontCare; rp.colorAttachments[0].storeAction = .store
          if let en = cb.makeRenderCommandEncoder(descriptor: rp) {
            var kk = Float(k); en.setRenderPipelineState(pipe); en.setFragmentTexture(src, index: 0); en.setFragmentTexture(tb, index: 1); en.setFragmentBytes(&kk, length: 4, index: 0)
            en.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3); en.endEncoding() }
          pl.lock(); lastShow = (src, tb, k); pl.unlock(); x2?.noteShow(k)
        } else if let bl = cb.makeBlitCommandEncoder() {
        if dr.texture.width == src.width && dr.texture.height == src.height && dr.texture.pixelFormat == src.pixelFormat {
          bl.copy(from: src, to: dr.texture)
        } else {   // 大小／格式剛換、還沒對上：只拷重疊的部分
          let w = min(dr.texture.width, src.width), h = min(dr.texture.height, src.height)
          if dr.texture.pixelFormat == src.pixelFormat && w > 0 && h > 0 {
            bl.copy(from: src, sourceSlice: 0, sourceLevel: 0, sourceOrigin: MTLOrigin(x: 0, y: 0, z: 0), sourceSize: MTLSize(width: w, height: h, depth: 1), to: dr.texture, destinationSlice: 0, destinationLevel: 0, destinationOrigin: MTLOrigin(x: 0, y: 0, z: 0))
          }
        }
        bl.endEncoding()
        pl.lock(); lastShow = (src, nil, 0); pl.unlock(); x2?.noteShow(0)
        }
        let want = outNs
        var trIdx = -1
        if isNew { pl.lock(); newReq.append(outNs); if newReq.count > 1200 { newReq.removeFirst(newReq.count - 1200) }
          trace.append(Tr(seen: seenAt, tgt: seenTgt, out: outNs, at: nowNs(), pres: 0, due: key.due)); if trace.count > 2400 { trace.removeFirst(600); trBase += 600 }; trIdx = trBase + trace.count - 1; pl.unlock() }
        let rcp = rc!, fb = isNew && key.mpvT > 0 ? F.presented : nil, mpvH = mpv, tNs = F.timeNs
        dr.addPresentedHandler { [weak self] d in guard let s = self else { return }; if d.presentedTime <= 0 { s.pl.lock(); s.presZero += 1; s.pl.unlock(); return }
          let ns = Int64(d.presentedTime * 1e9)
          if let fb = fb, !s.dead { s.pl.lock(); let per = s.periodNs; s.pl.unlock(); fb(rcp, key.mpvT, ns + (tNs(mpvH) - nowNs()), per) }   // 換成 mpv 時鐘
 s.pl.lock(); s.presented += 1; if ns - want > 8_000_000 { s.late += 1 }
          if isNew { s.newPres.append(ns); if s.newPres.count > 1200 { s.newPres.removeFirst(s.newPres.count - 1200) } }
          let k = trIdx - s.trBase; if k >= 0 && k < s.trace.count { s.trace[k].pres = ns }; s.pl.unlock() }
        cb.present(dr, atTime: Double(outNs) / 1e9)   // 指定在這次 vsync 上屏（CACurrentMediaTime 與 mach 同一時鐘）
        cb.commit()
      } else { pl.lock(); dropNoDrawable += 1; pl.unlock() }
    }
    si = (si + 1) % surfs.count
    F.swap(rc!)
  }

  func step(_ outNs: Int64, present: Bool) {
    guard let rc = rc, !dead else { return }
    pl.lock(); let ww = wantW, wh = wantH, whdr = wantHdr, per = periodNs, md = mode, vis = visible; if wantRedraw { forceDraw = true; wantRedraw = false }; pl.unlock()
    let present = present && vis
    // segv1：update 會在這條執行緒跑 mpv 排給 render 執行緒的工作（截圖＝建貼圖等 GL 呼叫）→ 先把 context 設成目前的。
    // 備援計時器跑在 GCD 共用池，換到沒設過 context 的執行緒＝glGenTextures 讀空 context（0x318）SIGSEGV（12/05 短片測試）
    CGLSetCurrentContext(cgl)
    if ww != curW || wh != curH || whdr != curHdr || surfs.isEmpty { rebuild(ww, wh, whdr); forceDraw = true }
    let flags = F.update(rc)
    let hasFrame = (flags & UInt64(MPV_RENDER_UPDATE_FRAME.rawValue)) != 0
    if md == "pts" {
      var info = mpv_render_frame_info(flags: 0, target_time: 0)
      let gp = mpv_render_param(type: MPV_RENDER_PARAM_NEXT_FRAME_INFO, data: &info)
      if F.getInfo(rc, gp) >= 0 && (info.flags & UInt64(MPV_RENDER_FRAME_INFO_PRESENT.rawValue)) != 0 {
        let isNew = (info.flags & UInt64(MPV_RENDER_FRAME_INFO_REDRAW.rawValue)) == 0
        let tgtL = info.target_time - (F.timeNs(mpv) - nowNs())
        if isNew && abs(tgtL - seenTgt) > 1_000_000 { seenTgt = tgtL; seenAt = nowNs() }
        // 新影格：目標顯示時間落在「這次 vsync ＋半個 vsync」之前才畫，否則等下一個 vsync（＝照顯示時間挑 vsync）
        // mpv 0.41＋ target_time 單位是 ns（render.h 註解寫 us 是舊的，swift1 實測）
        // swift3：mpv 有上屏回報後，vo.c 用 vsync 格線（含遲滯）替每格挑好 vsync（VSYNC_DUE，target_time＝那個 vsync 的顯示時間）→ 照它上屏；可提前 ahead 個 vsync 先畫
        let vdue = isNew && (info.flags & (1 << 4)) != 0
        pl.lock(); let ah = vdue ? ahead : 0; pl.unlock()
        let due = info.target_time <= 0 || tgtL <= outNs + per / 2 + ah * per
        let presAt = vdue && tgtL > outNs + per / 2 ? tgtL : outNs
        if due || !present { forceDraw = false; draw(presAt, present: present, isNew: isNew, key: Key(mpvT: isNew ? info.target_time : 0, due: vdue)); pl.lock(); draws += 1; pl.unlock() }
        return
      }
    }
    if hasFrame || forceDraw { forceDraw = false; draw(outNs, present: present); pl.lock(); draws += 1; pl.unlock() }
  }

  func onVsync(_ out: UnsafePointer<CVTimeStamp>) {
    pl.lock(); vsyncs += 1; lastVsyncNs = nowNs(); let x2 = xf; pl.unlock()
    autoreleasepool {   // xf2s2（S0 坑 8）：CVDisplayLink 執行緒沒有自己的 pool，Metal 每格的 command buffer／encoder 是 autorelease 物件
      lock.lock(); defer { lock.unlock() }
      CGLLockContext(cgl); defer { CGLUnlockContext(cgl) }
      step(machNs(out.pointee.hostTime), present: true)
    }
    if let x2 = x2 { pl.lock(); let p = lastPts; pl.unlock(); x2.control(p) }   // M2 起播／對齊／拉速度（只送非同步指令，不等）
  }
  func onFallback() {
    pl.lock(); let now = nowNs(), quiet = now - lastVsyncNs >= 150_000_000, before = draws
    let stall = now - lastVsyncNs >= 1_000_000_000 && now - lastRelinkNs >= 2_000_000_000 && visible && occlVis == 1 && !dead; if stall { lastRelinkNs = now }; pl.unlock()
    if stall { DispatchQueue.main.async { [weak self] in self?.relink("stall") } }
    if !quiet || !lock.try() { return }   // render 執行緒正在畫（vsync 回來了）＝不用備援
    defer { lock.unlock() }
    if dead { return }
    CGLLockContext(cgl); defer { CGLUnlockContext(cgl) }
    autoreleasepool { step(nowNs(), present: false) }
    CGLSetCurrentContext(nil)   // segv1：GCD 共用執行緒不留我們的 context（下一個借用這條執行緒的工作不會誤用）
    pl.lock(); if draws != before { fbDraws += 1 }; pl.unlock()
  }

  func stats() -> String {
    pl.lock(); defer { pl.unlock() }
    let age = lastVsyncNs > 0 ? (nowNs() - lastVsyncNs) / 1_000_000 : -1
    let H = { (L: [Int64]) -> String in var hist: [Int: Int] = [:]
      for i in 1..<max(1, L.count) { let k = Int((Double(L[i] - L[i - 1]) / Double(self.periodNs)).rounded()); if k <= 8 { hist[k, default: 0] += 1 } }
      return hist.keys.sorted().map { "\"\($0)\":\(hist[$0]!)" }.joined(separator: ",") }
    let hs = H(newPres), hr = H(newReq)
    return "{\"mode\":\"\(mode)\",\"ahead\":\(ahead),\"feedback\":\(F.presented != nil),\"w\":\(curW),\"h\":\(curH),\"hdr\":\(curHdr),\"vsyncs\":\(vsyncs),\"draws\":\(draws),\"fallback_draws\":\(fbDraws),\"presented\":\(presented),\"late\":\(late),\"no_drawable\":\(dropNoDrawable),\"vsync_age_ms\":\(age),\"relinks\":\(relinks),\"relink_why\":\"\(relinkWhy)\",\"period_ms\":\(String(format: "%.3f", Double(periodNs) / 1e6)),\"render_ms\":\(String(format: "%.2f", lastRenderMs)),\"render_ms_max\":\(String(format: "%.2f", maxRenderMs)),\"display\":\(displayID),\"visible\":\(visible),\"edr_max\":\(String(format: "%.2f", edrMax)),\"pres_zero\":\(presZero),\"occl_vis\":\(occlVis),\"new_iv_vsyncs\":{\(hs)},\"new_req_vsyncs\":{\(hr)}}"
  }

  func destroy() {
    xf?.destroy()
    if let t = fallback { t.cancel(); fallback = nil }
    if let l = link { CVDisplayLinkStop(l) }
    lock.lock(); dead = true
    CGLLockContext(cgl); CGLSetCurrentContext(cgl)
    if let r = rc { F.free(r); rc = nil }
    for s in surfs { var t = s.tex, f = s.fbo; glDeleteFramebuffers(1, &f); glDeleteTextures(1, &t) }; surfs = []
    CGLSetCurrentContext(nil); CGLUnlockContext(cgl)
    lock.unlock()
    for o in observers { NotificationCenter.default.removeObserver(o) }; observers = []
    for (c, o) in sysObs { c.removeObserver(o) }; sysObs = []
  }
}

// ---------- xf2s2：溶接第二路 M2（第二個 mpv 核心＋第二個 render context，同 share group；自己的 CVDisplayLink 執行緒） ----------
// M2 載「早切」EDL（monitor.js xfPlan）：同一個成片秒，主路畫前一段 A、M2 畫後一段 B 的第 k 格。主機拿主路「真的畫的那格」pts（patch）查 fr 表得 k/n，
// M2 的 pts 也由 patch 回報 → 對齊、拉速度都用上屏格，不用 time-pos（S0 坑 1：播放中 time-pos 比上屏格早 1～3 格）。
// 播放：重疊前約 1 秒（EDL 秒×A 的速度）把 M2 seek 到「主路 0.25 秒後」的位置暫停，主路到了就起播（≥重疊前 0.5 秒＝S0 的提前起播）；之後每格比兩路的格差，>0.5 格拉 ±5%、<0.2 格放掉（S0 坑 2）；>4 格重新對。
// 暫停／逐格：M2 精準 seek 到表上那格（paused）。M2 那格沒對上（還沒 seek 好、偏 >1.5 格）＝不混（只看到 A，不閃黑）。
final class Xf {
  unowned let h: MonVsync
  let m2: OpaquePointer
  var rc: OpaquePointer?
  let ns: NSOpenGLContext, cgl: CGLContextObj
  var link: CVDisplayLink?
  let lock = NSLock()          // M2 render 鎖（M2 執行緒、destroy）
  let xl = NSLock()            // 小鎖：已畫好的格、表、控制狀態（主路 render 執行緒、M2 執行緒、主執行緒）；持鎖時不等任何東西
  var surfs: [Surf] = []; var curW = 0, curH = 0, curHdr = false; var wi = 0
  var pubTex: MTLTexture?; var pubPts = NOPTS; var pubSeq = 0
  var ctl: OpaquePointer?, obs: OpaquePointer?   // ctl＝M2 的 client（送非同步指令）；obs＝主路的 client（看 pause／speed）
  var mainPaused = true, mainSpeed = 1.0, mainTpos = NOPTS   // mainTpos＝主路 time-pos（暫停中＝seek 的目標＝頁面播放頭，W 也用它；播放中不用＝比上屏格早）
  struct D { var n: Int; var fr: [[Double]]; var sh: String; var sd: Double }   // sd＝B 的來源一格（EDL 秒）：專案 30p、素材 23.976p 時兩路的格對不上故事格線，容許差一個來源格
  var plan: [D] = []; var on = false; var fps = 30.0
  var armed = -1, started = false, waitAt = NOPTS, seekTo = NOPTS, pull = 0.0, lastP = NOPTS, measP = NOPTS, ema = 0.0, emaN = 0, m2Playing = false, curSpeed = 1.0
  var mixes = 0, miss = 0, seeks = 0, starts = 0, pulls = 0, resync = 0, m2draws = 0, lastK = 0.0, dHist: [Int: Int] = [:], lastD = 0.0, maxRenderMs = 0.0
  var dead = false, evThread: Thread?, idle = 0

  init?(host: MonVsync, m2: OpaquePointer, err: inout String) {
    h = host; self.m2 = m2
    let pfa: [NSOpenGLPixelFormatAttribute] = [UInt32(NSOpenGLPFAOpenGLProfile), UInt32(NSOpenGLProfileVersion3_2Core), UInt32(NSOpenGLPFAAccelerated), UInt32(NSOpenGLPFAColorSize), 24, UInt32(NSOpenGLPFAAlphaSize), 8, 0]
    guard let pf = NSOpenGLPixelFormat(attributes: pfa), let c = NSOpenGLContext(format: pf, share: host.ns), let co = c.cglContextObj else { err = "M2 OpenGL context 建不起來"; return nil }
    ns = c; cgl = co
    let F = host.F
    guard let mkC = F.client, F.cmdAsync != nil, let obsF = F.observe, F.wait != nil else { err = "libmpv 少了 client API"; return nil }
    CGLLockContext(cgl); CGLSetCurrentContext(cgl)
    let glLib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_LAZY)
    var glInit = mpv_opengl_init_params(get_proc_address: { ctx, name in dlsym(ctx, name!) }, get_proc_address_ctx: glLib)
    var api = Array(MPV_RENDER_API_TYPE_OPENGL.utf8CString), rn = Array("gpu-next".utf8CString)
    var adv: Int32 = 1
    var out: OpaquePointer?
    let r: Int32 = api.withUnsafeMutableBufferPointer { ap in rn.withUnsafeMutableBufferPointer { rp in
      var p = [mpv_render_param(type: MPV_RENDER_PARAM_API_TYPE, data: ap.baseAddress),
               mpv_render_param(type: MPV_RENDER_PARAM_OPENGL_INIT_PARAMS, data: &glInit),
               mpv_render_param(type: MPV_RENDER_PARAM_ADVANCED_CONTROL, data: &adv),
               mpv_render_param(type: mpv_render_param_type(rawValue: 23), data: rp.baseAddress),
               mpv_render_param(type: MPV_RENDER_PARAM_INVALID, data: nil)]
      return F.create(&out, m2, &p) } }
    CGLSetCurrentContext(nil); CGLUnlockContext(cgl)
    if r < 0 || out == nil { err = "M2 mpv_render_context_create：" + String(cString: F.err(r)); return nil }
    rc = out; F.setCb(out!, { _ in }, nil)
    ctl = mkC(m2, "xf2ctl"); obs = mkC(host.mpv, "xf2obs")
    if let o = obs { _ = obsF(o, 1, "pause", MPV_FORMAT_FLAG); _ = obsF(o, 2, "speed", MPV_FORMAT_DOUBLE); _ = obsF(o, 3, "time-pos", MPV_FORMAT_DOUBLE) }
    let t = Thread { [weak self] in self?.events() }; t.name = "xf2-events"; t.start(); evThread = t
    if CVDisplayLinkCreateWithActiveCGDisplays(&link) != kCVReturnSuccess { err = "M2 CVDisplayLink 建不起來"; return nil }
    if host.displayID != 0 { CVDisplayLinkSetCurrentCGDisplay(link!, host.displayID) }
    let me = Unmanaged.passUnretained(self).toOpaque()
    CVDisplayLinkSetOutputCallback(link!, { _, _, out, _, _, ctx in
      let x = Unmanaged<Xf>.fromOpaque(ctx!).takeUnretainedValue(); autoreleasepool { x.onVsync(machNs(out.pointee.hostTime)) }; return kCVReturnSuccess }, me)
    CVDisplayLinkStart(link!)
  }

  func events() {   // 主路 pause／speed（obs）＋排掉 M2 client 的指令回覆（ctl）
    guard let W = h.F.wait else { return }
    while !dead {
      autoreleasepool {
        if let o = obs, let ev = W(o, 0.05) {
          var e = ev
          while e.pointee.event_id != MPV_EVENT_NONE {
            if e.pointee.event_id == MPV_EVENT_PROPERTY_CHANGE, let d = e.pointee.data {
              let pr = d.assumingMemoryBound(to: mpv_event_property.self).pointee
              if let v = pr.data, let nm = pr.name {
                let n = String(cString: nm)
                if n == "pause" && pr.format == MPV_FORMAT_FLAG { let f = v.assumingMemoryBound(to: Int32.self).pointee != 0; xl.lock(); mainPaused = f; xl.unlock() }
                else if n == "speed" && pr.format == MPV_FORMAT_DOUBLE { let f = v.assumingMemoryBound(to: Double.self).pointee; xl.lock(); mainSpeed = f; xl.unlock() }
                else if n == "time-pos" && pr.format == MPV_FORMAT_DOUBLE { let f = v.assumingMemoryBound(to: Double.self).pointee; xl.lock(); let ch = mainPaused && abs(f - mainTpos) > 1e-6 && armed >= 0; mainTpos = f; xl.unlock(); if ch { h.requestRedraw() } } }
              else if let nm = pr.name, String(cString: nm) == "time-pos" { xl.lock(); mainTpos = NOPTS; xl.unlock() } }
            guard let n2 = W(o, 0) else { break }; e = n2 } }
        if let c = ctl { for _ in 0..<64 { guard let e = W(c, 0), e.pointee.event_id != MPV_EVENT_NONE else { break } } }
      }
    }
  }

  // ---------- M2 執行緒：照 M2 自己的 target_time 挑 vsync（提前 1 個 vsync 畫好），畫進自己的 IOSurface 環，發布「最新一格」 ----------
  func onVsync(_ outNs: Int64) {
    xl.lock(); let act = on && armed >= 0 && !dead; xl.unlock()
    if !act { xl.lock(); idle += 1; xl.unlock(); return }   // 沒有溶接在附近：不碰 GL（同 share group 的另一個 context 每個 vsync 動一次＝主路變慢，實測 kf56 拖動 10→300 ms）
    lock.lock(); defer { lock.unlock() }
    if dead { return }
    CGLLockContext(cgl); defer { CGLUnlockContext(cgl) }
    CGLSetCurrentContext(cgl)
    guard let rc = rc else { return }
    h.pl.lock(); let ww = h.wantW, wh = h.wantH, whdr = h.wantHdr, per = h.periodNs; h.pl.unlock()
    if ww != curW || wh != curH || whdr != curHdr || surfs.isEmpty { rebuild(ww, wh, whdr) }
    let F = h.F
    let flags = F.update(rc)
    let hasFrame = (flags & UInt64(MPV_RENDER_UPDATE_FRAME.rawValue)) != 0
    var info = mpv_render_frame_info(flags: 0, target_time: 0)
    let gp = mpv_render_param(type: MPV_RENDER_PARAM_NEXT_FRAME_INFO, data: &info)
    if F.getInfo(rc, gp) >= 0 && (info.flags & UInt64(MPV_RENDER_FRAME_INFO_PRESENT.rawValue)) != 0 {
      let tgtL = info.target_time - (F.timeNs(m2) - nowNs())
      if info.target_time <= 0 || tgtL <= outNs + per / 2 + per { render() }
    } else if hasFrame { render() }
  }
  func render() {
    if surfs.isEmpty { return }
    let F = h.F
    var fbo = mpv_opengl_fbo(fbo: Int32(surfs[wi].fbo), w: Int32(curW), h: Int32(curH), internal_format: curHdr ? Int32(GL_RGBA16F) : 0)
    var flip: Int32 = 0, block: Int32 = 0, pts: Double = NOPTS
    var p = [mpv_render_param(type: MPV_RENDER_PARAM_OPENGL_FBO, data: &fbo),
             mpv_render_param(type: MPV_RENDER_PARAM_FLIP_Y, data: &flip),
             mpv_render_param(type: MPV_RENDER_PARAM_BLOCK_FOR_TARGET_TIME, data: &block),
             mpv_render_param(type: PARAM_FRAME_PTS, data: &pts),
             mpv_render_param(type: MPV_RENDER_PARAM_INVALID, data: nil)]
    let a = nowNs()
    _ = F.render(rc!, &p); glFinish(); F.swap(rc!)
    let ms = Double(nowNs() - a) / 1e6
    xl.lock(); pubTex = surfs[wi].mtl; pubPts = pts; pubSeq += 1; m2draws += 1; maxRenderMs = max(maxRenderMs, ms); let redraw = on && mainPaused && armed >= 0; xl.unlock()
    wi = (wi + 1) % surfs.count
    if redraw { h.requestRedraw() }   // 暫停中 M2 seek 好了：主路重畫一次（混上 B）
  }
  func rebuild(_ w: Int, _ hh: Int, _ hdr: Bool) {
    for s in surfs { var t = s.tex, f = s.fbo; glDeleteFramebuffers(1, &f); glDeleteTextures(1, &t) }
    var ns2: [Surf] = []
    for _ in 0..<3 {
      let props: [IOSurfacePropertyKey: Any] = [.width: w, .height: hh, .bytesPerElement: hdr ? 8 : 4, .pixelFormat: hdr ? 0x52476841 : 0x42475241]
      guard let io = IOSurface(properties: props) else { continue }
      var t: GLuint = 0; glGenTextures(1, &t); glBindTexture(GLenum(GL_TEXTURE_RECTANGLE), t)
      if hdr { CGLTexImageIOSurface2D(cgl, GLenum(GL_TEXTURE_RECTANGLE), GLenum(GL_RGBA16F), GLsizei(w), GLsizei(hh), GLenum(GL_RGBA), GLenum(GL_HALF_FLOAT), unsafeBitCast(io, to: IOSurfaceRef.self), 0) }
      else { CGLTexImageIOSurface2D(cgl, GLenum(GL_TEXTURE_RECTANGLE), GLenum(GL_RGBA), GLsizei(w), GLsizei(hh), GLenum(GL_BGRA), GLenum(GL_UNSIGNED_INT_8_8_8_8_REV), unsafeBitCast(io, to: IOSurfaceRef.self), 0) }
      var f: GLuint = 0; glGenFramebuffers(1, &f); glBindFramebuffer(GLenum(GL_FRAMEBUFFER), f)
      glFramebufferTexture2D(GLenum(GL_FRAMEBUFFER), GLenum(GL_COLOR_ATTACHMENT0), GLenum(GL_TEXTURE_RECTANGLE), t, 0)
      let d = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: hdr ? .rgba16Float : .bgra8Unorm, width: w, height: hh, mipmapped: false)
      d.usage = [.shaderRead]; d.storageMode = .shared
      guard let m = h.dev.makeTexture(descriptor: d, iosurface: unsafeBitCast(io, to: IOSurfaceRef.self), plane: 0) else { continue }
      ns2.append(Surf(io: io, tex: t, fbo: f, mtl: m))
    }
    glBindFramebuffer(GLenum(GL_FRAMEBUFFER), 0)
    xl.lock(); surfs = ns2; wi = 0; pubTex = nil; pubPts = NOPTS; xl.unlock()
    curW = w; curH = hh; curHdr = hdr
    // 大小變了：M2 要重畫目前那格（暫停中不會自己出新格）
    cmd(["seek", "0", "relative+exact"])
  }

  // ---------- 表 ----------
  func mainStep(_ d: D) -> Double { d.n > 1 ? max(1e-4, abs(d.fr[1][1] - d.fr[0][1])) : 1 / fps }
  func m2Step(_ d: D, _ k: Int) -> Double { if d.n < 2 { return 1 / fps }; let a = max(0, min(d.n - 2, k)); return max(1e-4, abs(d.fr[a + 1][2] - d.fr[a][2])) }
  func idx(_ d: D, _ p: Double) -> Int? {   // 主路 EDL 秒 p 落在第幾格（故事格線，往下取整：第 k 格＝[fr[k], fr[k+1])）
    if p < d.fr[0][1] - 1e-6 || p >= d.fr[d.n - 1][1] + mainStep(d) - 1e-6 { return nil }
    var k = 0; while k < d.n - 1 && p >= d.fr[k + 1][1] - 1e-6 { k += 1 }; return k }
  func holdTarget(_ d: D, _ p: Double) -> Double {   // 暫停：M2 seek 到輸出那格用的來源格（輸出 fps 濾鏡取「離故事格起點最近」的來源格；mpv 精準 seek 顯示「≥ 目標的第一格」→ 目標往前半格）
    guard let k = idx(d, p) else { return target(d, p) }; return target(d, d.fr[k][1]) - 0.49 * d.sd }
  func eff(_ p: Double) -> Double { mainPaused && mainTpos > NOPTS ? mainTpos : p }   // 持 xl
  func target(_ d: D, _ p: Double) -> Double {   // 主路 EDL 秒 p → M2 該在的 EDL 秒
    if p <= d.fr[0][1] { return d.fr[0][2] - (d.fr[0][1] - p) }   // 重疊前：M2 也在 A（同一段素材、同速）
    for k in 0..<(d.n - 1) where p < d.fr[k + 1][1] { let f = (p - d.fr[k][1]) / max(1e-9, d.fr[k + 1][1] - d.fr[k][1]); return d.fr[k][2] + f * (d.fr[k + 1][2] - d.fr[k][2]) }
    let k = d.n - 1, r = d.n > 1 ? (d.fr[k][2] - d.fr[k - 1][2]) / max(1e-9, d.fr[k][1] - d.fr[k - 1][1]) : 1
    return d.fr[k][2] + (p - d.fr[k][1]) * r
  }
  func rateAt(_ d: D, _ p: Double) -> Double {   // M2 的速度＝主路速度 ×（M2 EDL 秒／主路 EDL 秒）（B 變速／曲線都從表推）
    if p < d.fr[0][1] - 1e-6 || d.n < 2 { return mainSpeed }
    var k = 0; while k < d.n - 2 && p >= d.fr[k + 1][1] { k += 1 }
    return mainSpeed * (d.fr[k + 1][2] - d.fr[k][2]) / max(1e-9, d.fr[k + 1][1] - d.fr[k][1])
  }

  // 主路 render 執行緒：這一格要不要混、混哪一張
  func mixFor(_ p0: Double, _ dst: MTLTexture) -> (MTLTexture, Double)? {
    xl.lock(); defer { xl.unlock() }
    let p = eff(p0)
    guard on, p > NOPTS, armed >= 0, armed < plan.count else { return nil }
    let d = plan[armed]
    guard let k = idx(d, p), k > 0 else { return nil }
    guard let t = pubTex, t.width == dst.width, t.height == dst.height, t.pixelFormat == dst.pixelFormat else { miss += 1; return nil }
    if mainPaused { let st = holdTarget(d, p); if abs(seekTo - st) > 1e-5 || pubPts < st - d.sd * 0.25 || pubPts > st + d.sd * 1.05 { miss += 1; return nil } }   // mpv 精準 seek 會收目標前幾 ms 的格（曲線段實測早 3 ms）
    else if abs(pubPts - target(d, p)) > 1.5 * max(d.sd, m2Step(d, k)) + 1e-6 { miss += 1; return nil }
    return (t, d.fr[k][0])
  }
  func noteShow(_ k: Double) { xl.lock(); if k > 0 { mixes += 1 }; lastK = k; xl.unlock() }

  // ---------- 控制（主路 render 執行緒每個 vsync 呼叫；只送非同步指令） ----------
  func cmd(_ w: [String]) {
    guard let c = ctl, let A = h.F.cmdAsync else { return }
    var cs = w.map { strdup($0) }; defer { cs.forEach { free($0) } }
    var arr: [UnsafePointer<CChar>?] = cs.map { UnsafePointer($0) }; arr.append(nil)
    _ = arr.withUnsafeMutableBufferPointer { A(c, 0, $0.baseAddress!) }
  }
  func setSpeed(_ v: Double) { if abs(v - curSpeed) > 1e-5 { curSpeed = v; cmd(["set", "speed", String(format: "%.6f", v)]) } }
  func seek(_ t: Double) { seekTo = t; seeks += 1; if m2Playing { cmd(["set", "pause", "yes"]); m2Playing = false }; cmd(["seek", String(format: "%.6f", max(0, t)), "absolute+exact"]) }
  func disarm() { if m2Playing { cmd(["set", "pause", "yes"]); m2Playing = false }; armed = -1; started = false; waitAt = NOPTS; seekTo = NOPTS; pull = 0; emaN = 0 }
  func control(_ p0: Double) {
    xl.lock(); defer { xl.unlock() }
    if dead { return }
    let p = eff(p0)
    guard on, !plan.isEmpty, p > NOPTS else { if armed >= 0 { disarm() }; lastP = p; return }
    if lastP > NOPTS && abs(p - lastP) > 0.6 && armed >= 0 { disarm() }   // 主路跳了（seek）
    lastP = p
    var di = -1
    for (i, d) in plan.enumerated() { let lead = max(0.5, mainSpeed) * 1.0; if p >= d.fr[0][1] - lead - 1e-6 && p <= d.fr[d.n - 1][1] + 2 * mainStep(d) { di = i; break } }
    if di < 0 { if armed >= 0 { disarm() }; return }
    let d = plan[di]
    if armed != di { disarm(); armed = di; if !d.sh.isEmpty { cmd(["set", "glsl-shader-opts", d.sh]) } }
    let tgt = target(d, p)
    if mainPaused {   // 暫停／逐格：精準 seek 到這格
      if m2Playing { cmd(["set", "pause", "yes"]); m2Playing = false }
      started = false; waitAt = NOPTS
      let st = holdTarget(d, p); if seekTo <= NOPTS || abs(seekTo - st) > 1e-5 { seek(st) }
      return
    }
    if !started {
      let st = mainStep(d)
      if waitAt <= NOPTS || p > waitAt + st * 2 {   // 還沒擺好（或錯過）：擺到主路 0.25 秒（成片）之後的位置、暫停等主路到
        waitAt = p + 0.25 * max(0.25, mainSpeed); seek(target(d, waitAt)); return }
      if p >= waitAt - st * 0.5 && pubPts > NOPTS && pubPts >= seekTo - d.sd * 0.25 && pubPts <= seekTo + d.sd * 1.05 {
        started = true; starts += 1; emaN = 0; pull = 0; measP = p; curSpeed = -1; setSpeed(rateAt(d, p)); cmd(["set", "pause", "no"]); m2Playing = true }
      return
    }
    if p == measP { return }   // 主路沒換格
    measP = p
    let k = idx(d, p) ?? 0, df = (pubPts - tgt) / max(d.sd, m2Step(d, k))   // 格差以來源格為單位（兩邊都是來源格線上的 pts）
    ema = emaN == 0 ? df : ema * 0.6 + df * 0.4; emaN += 1; lastD = df
    if d.fr[0][1] <= p { let b = Int(df.rounded()); dHist[max(-5, min(5, b)), default: 0] += 1 }
    if abs(ema) > 4 && emaN > 3 { resync += 1; started = false; waitAt = NOPTS; return }
    if pull == 0 && abs(ema) > 0.5 { pull = ema > 0 ? -1 : 1; pulls += 1 } else if pull != 0 && abs(ema) < 0.2 { pull = 0 }
    setSpeed(rateAt(d, p) * (1 + 0.05 * pull))
  }

  func setPlan(_ j: String) {
    var P: [D] = [], fp = 30.0
    if let data = j.data(using: .utf8), let o = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
      fp = (o["fps"] as? Double) ?? 30
      for x in (o["x"] as? [[String: Any]]) ?? [] {
        let fr = ((x["fr"] as? [[Any]]) ?? []).map { $0.map { ($0 as? Double) ?? Double(($0 as? Int) ?? 0) } }.filter { $0.count >= 3 }
        if fr.isEmpty { continue }
        P.append(D(n: fr.count, fr: fr, sh: (x["sh"] as? String) ?? "", sd: max(1e-3, (x["sd"] as? Double) ?? (1 / fp))))
      }
    }
    xl.lock(); defer { xl.unlock() }
    if P.count == plan.count && zip(P, plan).allSatisfy({ $0.fr == $1.fr && $0.sd == $1.sd }) {   // 只換了 shader 參數（拖調色／構圖）：不重新對齊，正在用的那段直接改
      for i in 0..<P.count where P[i].sh != plan[i].sh { plan[i].sh = P[i].sh; if i == armed && !P[i].sh.isEmpty { cmd(["set", "glsl-shader-opts", P[i].sh]) } }
      return }
    disarm(); plan = P; fps = fp > 0 ? fp : 30
  }
  func setOn(_ v: Bool) { xl.lock(); if !v { disarm() }; on = v; xl.unlock() }
  func stats() -> String {
    xl.lock(); defer { xl.unlock() }
    let hs = dHist.keys.sorted().map { "\"\($0)\":\(dHist[$0]!)" }.joined(separator: ",")
    return "{\"on\":\(on),\"plan\":\(plan.count),\"armed\":\(armed),\"started\":\(started),\"m2_playing\":\(m2Playing),\"main_paused\":\(mainPaused),\"main_speed\":\(mainSpeed),\"speed\":\(curSpeed),\"mixes\":\(mixes),\"miss\":\(miss),\"last_k\":\(lastK),\"seeks\":\(seeks),\"starts\":\(starts),\"pulls\":\(pulls),\"resync\":\(resync),\"m2_draws\":\(m2draws),\"m2_pts\":\(pubPts > NOPTS ? pubPts : -1),\"seek_to\":\(seekTo > NOPTS ? seekTo : -1),\"last_df\":\(String(format: "%.3f", lastD)),\"w\":\(curW),\"h\":\(curH),\"hdr\":\(curHdr),\"idle\":\(idle),\"render_ms_max\":\(String(format: "%.2f", maxRenderMs)),\"df_hist\":{\(hs)}}"
  }
  func destroy() {
    if let l = link { CVDisplayLinkStop(l) }
    lock.lock(); xl.lock(); dead = true; xl.unlock()
    CGLLockContext(cgl); CGLSetCurrentContext(cgl)
    if let r = rc { h.F.free(r); rc = nil }
    for s in surfs { var t = s.tex, f = s.fbo; glDeleteFramebuffers(1, &f); glDeleteTextures(1, &t) }; surfs = []
    CGLSetCurrentContext(nil); CGLUnlockContext(cgl)
    lock.unlock()
    if let o = obs, let wk = h.F.wake { wk(o) }
  }
}

// 測試用：最後一次上屏的畫面（主路貼圖，混色時＝CPU 照同一公式混）存 PNG（只支援 SDR BGRA8）
func snapPNG(_ a: MTLTexture, _ b: MTLTexture?, _ k: Double, _ path: String) -> Int32 {
  if a.pixelFormat != .bgra8Unorm { return -2 }
  let w = a.width, hh = a.height, row = w * 4
  var A = [UInt8](repeating: 0, count: row * hh); a.getBytes(&A, bytesPerRow: row, from: MTLRegionMake2D(0, 0, w, hh), mipmapLevel: 0)
  if let b = b, k > 0, b.width == w, b.height == hh, b.pixelFormat == .bgra8Unorm {
    var B = [UInt8](repeating: 0, count: row * hh); b.getBytes(&B, bytesPerRow: row, from: MTLRegionMake2D(0, 0, w, hh), mipmapLevel: 0)
    let kf = Float(k); for i in 0..<A.count { A[i] = UInt8(max(0, min(255, (Float(A[i]) * (1 - kf) + Float(B[i]) * kf).rounded()))) }
  }
  for i in stride(from: 3, to: A.count, by: 4) { A[i] = 255 }
  guard let cs = CGColorSpace(name: CGColorSpace.sRGB), let ctx = CGContext(data: &A, width: w, height: hh, bitsPerComponent: 8, bytesPerRow: row, space: cs, bitmapInfo: CGImageAlphaInfo.noneSkipFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue), let img = ctx.makeImage() else { return -3 }
  guard let dst = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, "public.png" as CFString, 1, nil) else { return -4 }
  CGImageDestinationAddImage(dst, img, nil); return CGImageDestinationFinalize(dst) ? 0 : -5
}

// ---------- C 介面 ----------
var AM: MonVsync?
var amErr = ""
var amBuf: [CChar] = [0]
func cstr(_ s: String) -> UnsafePointer<CChar> { amBuf = Array(s.utf8CString); return amBuf.withUnsafeBufferPointer { $0.baseAddress! } }

@_cdecl("am_create")
public func am_create(_ mpv: UnsafeMutableRawPointer?, _ lib: UnsafePointer<CChar>?, _ title: UnsafePointer<CChar>?) -> Int32 {
  mach_timebase_info(&tb)
  if AM != nil { amErr = "已經建立過"; return -1 }
  guard let mpv = mpv, let lib = lib else { amErr = "參數是空的"; return -2 }
  guard let h = dlopen(lib, RTLD_NOW | RTLD_NOLOAD) ?? dlopen(lib, RTLD_NOW) else { amErr = "dlopen 失敗：" + String(cString: dlerror()); return -3 }
  guard let fns = MpvFns(h) else { amErr = "libmpv 少了 render API 函式"; return -4 }
  var e = ""
  guard let m = MonVsync(mpv: OpaquePointer(mpv), fns: fns, title: title.map { String(cString: $0) } ?? "editdesk-monitor", err: &e) else { amErr = e; return -5 }
  AM = m; amErr = ""; return 0
}
@_cdecl("am_hdr") public func am_hdr(_ on: Int32) { AM?.setHdr(on != 0) }
@_cdecl("am_mode") public func am_mode(_ m: UnsafePointer<CChar>?) {   // pts（預設）｜latest（對照）｜ahead0／ahead1／ahead2（swift3：VSYNC_DUE 時提前幾個 vsync 畫）
  guard let a = AM, let m = m else { return }; let v = String(cString: m); a.pl.lock()
  if v.hasPrefix("ahead"), let n = Int64(v.dropFirst(5)) { a.ahead = max(0, min(2, n)) } else { a.mode = v == "latest" ? "latest" : "pts" }; a.pl.unlock() }
@_cdecl("am_stats") public func am_stats() -> UnsafePointer<CChar> { cstr(AM?.stats() ?? "null") }
@_cdecl("am_error") public func am_error() -> UnsafePointer<CChar> { cstr(amErr) }
@_cdecl("am_link") public func am_link(_ on: Int32) {   // 測試用：0／1＝停／開 CVDisplayLink（模擬鎖屏、螢幕睡著；備援計時器接手）；2＝發「螢幕醒來」通知（lockmon：模擬解鎖回來）；3＝停主路＋M2 兩條（模擬 link 被系統停掉）
  guard let a = AM, let l = a.link else { return }
  if on == 2 { NSWorkspace.shared.notificationCenter.post(name: NSWorkspace.screensDidWakeNotification, object: NSWorkspace.shared); return }
  if on == 3 { a.pl.lock(); let l2 = a.xf?.link; a.pl.unlock(); CVDisplayLinkStop(l); if let l2 = l2 { CVDisplayLinkStop(l2) }; return }
  if on != 0 { CVDisplayLinkStart(l) } else { CVDisplayLinkStop(l) }
}
@_cdecl("am_reset_cad") public func am_reset_cad() { guard let a = AM else { return }; a.pl.lock(); a.newPres = []; a.newReq = []; a.trBase += a.trace.count; a.trace = []; a.pl.unlock() }
@_cdecl("am_trace") public func am_trace() -> UnsafePointer<CChar> {   // 測試用：逐格追蹤（新影格），[seen,tgt,out,at,pres]，ns
  guard let a = AM else { return cstr("[]") }; a.pl.lock(); let t = a.trace; a.pl.unlock()
  return cstr("[" + t.map { "[\($0.seen),\($0.tgt),\($0.out),\($0.at),\($0.pres),\($0.due ? 1 : 0)]" }.joined(separator: ",") + "]") }   // 測試用：清節奏統計
@_cdecl("am_destroy") public func am_destroy() { AM?.destroy() }   // 物件留著不釋放（視窗可能還掛在主視窗上；App 正在結束）
@_cdecl("am_xf_create") public func am_xf_create(_ m2: UnsafeMutableRawPointer?) -> Int32 {
  guard let a = AM else { amErr = "主路還沒建"; return -1 }; guard let m2 = m2 else { amErr = "M2 是空的"; return -2 }
  a.pl.lock(); let had = a.xf != nil; a.pl.unlock(); if had { amErr = "M2 已經建立過（常駐）"; return -3 }
  var e = ""; guard let x = Xf(host: a, m2: OpaquePointer(m2), err: &e) else { amErr = e; return -4 }
  a.pl.lock(); a.xf = x; a.pl.unlock(); amErr = ""; return 0 }
@_cdecl("am_xf_plan") public func am_xf_plan(_ j: UnsafePointer<CChar>?) { guard let a = AM, let j = j else { return }; a.pl.lock(); let x = a.xf; a.pl.unlock(); x?.setPlan(String(cString: j)); a.requestRedraw() }
@_cdecl("am_xf_on") public func am_xf_on(_ on: Int32) { guard let a = AM else { return }; a.pl.lock(); let x = a.xf; a.pl.unlock(); x?.setOn(on != 0); a.requestRedraw() }
@_cdecl("am_xf_stats") public func am_xf_stats() -> UnsafePointer<CChar> { guard let a = AM else { return cstr("null") }; a.pl.lock(); let x = a.xf; a.pl.unlock(); return cstr(x?.stats() ?? "null") }
@_cdecl("am_xf_snap") public func am_xf_snap(_ p: UnsafePointer<CChar>?) -> Int32 {
  guard let a = AM, let p = p else { return -1 }; a.pl.lock(); let ls = a.lastShow; a.pl.unlock()
  guard let (ta, tb, k) = ls else { return -6 }; return snapPNG(ta, tb, k, String(cString: p)) }
