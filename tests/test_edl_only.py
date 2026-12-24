# ④（研究_監視器 難題 3-C／路線圖第 4 階段④，2026-11-28 edl）：短片監視器只剩 EDL 一種來源——對拍與回歸
# 跑法：python3 -I -X utf8 tests/test_edl_only.py（要 node、ffmpeg、mpv；工具路徑照 tools.json；缺 mpv＝略過聲音對拍）
#   1. 靜態：monitor.js 不再叫 reel_render（預覽檔）、不再認 reel_preview.mp4、沒有 burnNeed／openRender
#   2. 聲音對拍：同一個故事（3 段不同音高、片段 gain＋淡入淡出、旁白、音樂（淡入淡出曲線）、音效、人聲閃避）
#      監視器＝monitor.js 的 edlBuild＋audGraph（node 直接跑原始碼）→ mpv CLI --ao=pcm；輸出＝core/reel_audio.build（norm=False）→ ffmpeg。
#      每 50 ms 的 RMS（dB）比：中位數差 ≤0.5 dB、95% ≤2 dB（volume 每 1 ms 一階、靜音段取樣率造成的幾 ms 偏移都在這裡面）
#      edl2：只有原音一條＝包絡走 af 鏈（不開 lavfi-complex），同樣對拍
#   3. 幾何：溶接在中點切（EDL 總長＝成片總長、段界故事秒連續）；變速曲線段 EDL 秒→成片秒＝TLSHARED.SPEEDCURVE（＝reel_text.curve_pieces）
import array, json, math, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common, reel_audio, reel_layers, reel_text  # noqa: E402

bad, n_ok = [], [0]
def ok(c, msg):
    if c: n_ok[0] += 1; print('PASS ' + msg)
    else: bad.append(msg); print('FAIL ' + msg)

T = common.load_tools(); FF = T.get('ffmpeg', 'ffmpeg'); FP = T.get('ffprobe', 'ffprobe'); MPV = T.get('mpv') or shutil.which('mpv')
SR, FPS = 48000, 30
def merged(I):
    """[[a,b],…] 合併相接的區間，四捨五入到 ms（winstall：原音拆道後各道閘門合起來看）"""
    out = []
    for a, b in sorted((round(a, 3), round(b, 3)) for a, b in I if b - a > 1e-4):
        if out and a - out[-1][1] < 2e-3: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return out
KSM = {}   # solob 丙：混音圖字串 → 後面的 @ksm（各組音量全 1＝沒有 S／M）；監視器聽到的＝兩個接起來
def lavarg(v):
    """--lavfi-complex 參數；太長（Windows 命令列上限 32K）改寫進 mpv 設定檔用 --include（%位元組數% 跳脫）。"""
    if KSM.get(v): return lavarg_(v) + ['--af=@ksm:' + KSM[v]]
    return lavarg_(v)
def lavarg_(v):
    if len(v) < 6000: return ['--lavfi-complex=' + v]
    fd, cf = tempfile.mkstemp(suffix='.conf'); b = v.encode('utf-8')
    with os.fdopen(fd, 'wb') as fh: fh.write(b'lavfi-complex=%' + str(len(b)).encode() + b'%' + b + bytes([10]))
    return ['--include=' + cf]


# ---------- 1. 靜態 ----------
MON = open(os.path.join(ROOT, 'desktop', 'reel', 'monitor.js'), encoding='utf-8').read()
ok("call('reel_render'" not in MON and 'reel_preview\\.mp4' not in MON, 'monitor.js 不再做／換整支預覽檔（沒有 reel_render 呼叫、不認 reel_preview.mp4）')
ok(all(k not in MON for k in ('function burnNeed', 'function openRender', 'function renderStory', 'previewFresh')), '預覽檔模式的函式都拿掉了')

# ---------- node：直接跑 monitor.js 的 edlBuild／audGraph ----------
JS = r'''
const fs = require('fs'), path = require('path'), ROOT = process.env.ROOT, spec = JSON.parse(fs.readFileSync(process.env.SPEC, 'utf8'));
const src = fs.readFileSync(path.join(ROOT, 'desktop', 'reel', 'monitor.js'), 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); if (i < 0 || j < 0) throw new Error('找不到 ' + a); return src.slice(i, j); };
const grabFn = name => { const i = src.indexOf('function ' + name + '('); let d = 0, j = src.indexOf('{', i); for (; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) break; } return src.slice(i, j + 1); };
const tl = fs.readFileSync(path.join(ROOT, 'desktop', 'tlshared.js'), 'utf8'), i0 = tl.indexOf('const SPEEDCURVE = (() => {'), i1 = tl.indexOf('})();', i0) + 5;
const SPEEDCURVE = new Function('LC', tl.slice(i0, i1) + '\nreturn SPEEDCURVE;')({ t: k => k });
const AUDFX = new Function(tl.match(/const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n/s)[0] + '\nreturn AUDFX;')();   // aud1：人聲優化（audio_fx）的濾鏡串
const window = { TLSHARED: { SPEEDCURVE, AUDFX }, ReelOverlay: require(path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')) };
const media = spec.media, store = { story: spec.story, data: { media, music: spec.music || [], voice: spec.voice || [], main_audio: null, target: { fps: 30 } }, media: id => media.find(m => m.id === id), settings: () => spec.settings || {}, tracks: () => null, layers: () => spec.layers || null, audioSrc: () => 'clip',
  layoutOf: list => { let pt = 0, pd = 0; return list.map((c, i) => { const d = (c.out_s - c.in_s) / (c.speed || 1), tr = c.trans_in; const ov = i && tr && tr.type === 'dissolve' ? Math.max(0, Math.min(+tr.dur > 0 ? +tr.dur : 0.3, Math.min(pd, d) * 0.5)) : 0; const t = i ? pt + pd - ov : 0; pt = t; pd = d; return { c, t, d, ov }; }); } };
const M = { store, stills: {}, edl: null, xf2: !!spec.xf2 };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), LO = () => store.layoutOf(store.story), storyTotal = () => { const L = LO(); return L.length ? L[L.length - 1].t + L[L.length - 1].d : 0; };
const body = 'let SIL = "";\n' + grabFn('silence') + '\n' + cut('  const edlEsc = ', '\n') + '\n' + cut('  function edlSig() {', '  function edlSegAt(p)') + '\nreturn { edlBuild, audGraph, ksAf, edlStoryAt, edlAtStory, cvRate, confSplit, xfPlan, xfWhy, xfMode };';
const F = new Function('M', 'LO', 'storyTotal', 'fps', 'trackHeard', 'srcOf', 'edlFile', 'clamp', 'window', 'inEdl', 'mpv', 'applyGain', 'edlOk', 'ovCan', 'ovSrc', 'cardOn', 'cropSmall', body)(M, LO, storyTotal, () => 30, () => true, () => 'clip', m => m.proxy || m.abs, clamp, window, () => false, () => null, () => null, () => true, () => !!spec.xf, o => ((spec.noweb || []).includes(o.media) ? null : { url: 'x' }), s => !!(s && s.frame && s.frame.on), c => (+(c || {}).zoom || 1) < 0.9999);
const main = async () => {
let EX = F.edlBuild();
if (spec.conf) {   // edl2 ②：對時檔用 main.js 的 reelConf 真的做出來（抽原始碼跑），再重建 EDL
  const ms = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8'), i = ms.indexOf('let confQ = Promise.resolve();'); let d = 0, j = ms.indexOf('{', ms.indexOf('function reelConf(a)', i)); for (; j < ms.length; j++) { if (ms[j] === '{') d++; else if (ms[j] === '}' && --d === 0) break; }
  const reelConf = new Function('fs', 'path', 'spawn', 'PROJECT', 'rp', 'home', 'TOOLS', 'log', ms.slice(i, j + 1) + '\nreturn reelConf;')(fs, path, require('child_process').spawn, 'x', () => spec.conf.dir, x => x, { ffmpeg: spec.conf.ff }, () => {});
  M.conf = {}; for (const c of EX.confWant) { const r = await reelConf({ key: c.key, rate: c.rate, pieces: c.pieces, keep: [] }); if (!r.ok) throw new Error('reelConf: ' + r.error); M.conf[c.key] = { file: r.file, dur: r.dur }; }
  EX = F.edlBuild();
}
const own = true, ids = EX.lanes.map((_, k) => k + (own ? 2 : 1)), G = F.audGraph(EX, ids);
const probe = (spec.probe || []).map(([k, v]) => { const g = EX.segs[k]; return F.edlStoryAt(g, g.a + v); });   // v＝這段開頭起的 EDL 秒
console.log(JSON.stringify({ file: EX.file, lavfi: G.f, ksm: G.f ? F.ksAf(EX).replace(/%V\d+%/g, '1') : '', kst: G.f ? F.ksAf(EX) : '', af: G.af, bake: G.bake, lanes: EX.lanes.map(l => l.role), total: EX.total, story_total: storyTotal(), conf: !!EX.conf, rate: EX.rate, want: (EX.confWant || []).map(c => [c.role, c.pieces.length]), gates: EX.lanes.map(l => l.gate || null),
  warp: [].concat(...EX.segs.map(g => F.confSplit(g, 0, g.len).map(([a, b, r]) => [g.a + a, g.a + b, r]))),
  segs: EX.segs.map(g => ({ id: g.id, a: g.a, len: g.len, in_s: g.in_s, t: g.t, d: g.d, sp: g.sp, cv: !!g.cv, end_story: F.edlStoryAt(g, g.a + g.len), back: F.edlAtStory(g, F.edlStoryAt(g, g.a + g.len * 0.37)) - g.a })), probe,
  xfWhy: (() => { const L = LO(); return L.map((o, i) => [o.c.id, F.xfMode(L, i), F.xfWhy(L, i)]); })(),   // xfmac
  xf2: (() => { const X = F.xfPlan(); return { file: X.file, total: X.segs.reduce((x, g) => x + g.len, 0), plan: X.plan.map(r => Object.assign({}, r, { back: Math.max(0, ...r.fr.map(([, , e], k) => Math.abs(F.edlStoryAt(X.segs[r.i], e) - (r.f0 + k) / 30))) })),
    segs: X.segs.map(g => ({ id: g.id, a: g.a, len: g.len, in_s: g.in_s, t: g.t, d: g.d, cv: !!g.cv, end_story: F.edlStoryAt(g, g.a + g.len) })) }; })() }));
};
main().catch(e => { console.error(e && e.stack || e); process.exit(1); });
'''

def run_js(spec, d):
    sp = os.path.join(d, 'spec.json'); json.dump(spec, open(sp, 'w', encoding='utf-8'))
    r = subprocess.run(['node', '-e', JS], capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'ROOT': ROOT, 'SPEC': sp})
    if r.returncode: raise RuntimeError(r.stderr[-2000:])
    J = json.loads(r.stdout.strip().splitlines()[-1]); KSM[J['lavfi']] = J.get('ksm') or ''
    return J

def ff(*a): subprocess.run([FF, '-v', 'error', '-y'] + list(a), check=True)

def pcm(p):
    d = subprocess.run([FF, '-v', 'error', '-i', p, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True, check=True).stdout
    a = array.array('f'); a.frombytes(d); return a

def rms_db(a, w):
    out = []
    for i in range(0, len(a) - w + 1, w):
        s = sum(x * x for x in a[i:i + w]) / w; out.append(10 * math.log10(max(s, 1e-12)))
    return out

def probe_dur(f):
    r = subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', f], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)

d = tempfile.mkdtemp(prefix='edlonly-')
try:
    # ---------- 素材 ----------
    clips = []
    for k, hz in enumerate((220, 330, 440)):
        p = os.path.join(d, 'c%d.mp4' % k)
        ff('-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=6', '-f', 'lavfi', '-i', 'sine=f=%d:r=48000:d=6' % hz, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '15', '-c:a', 'aac', '-b:a', '192k', '-shortest', p)
        clips.append(p)
    mus = os.path.join(d, 'music.wav'); ff('-f', 'lavfi', '-i', 'anoisesrc=d=20:c=pink:r=48000:a=0.3', '-ac', '2', mus)
    sfx = os.path.join(d, 'sfx.wav'); ff('-f', 'lavfi', '-i', 'sine=f=1200:r=48000:d=0.8', '-ac', '2', sfx)
    vo = os.path.join(d, 'vo.wav'); ff('-f', 'lavfi', '-i', 'sine=f=660:r=48000:d=4', '-af', 'volume=0.6', '-ac', '2', vo)
    media = [{'id': 'm%d' % k, 'kind': 'video', 'abs': p, 'has_audio': True, 'r_fps': 30, 'fps': 30, 'w': 320, 'h': 240, 'dur': 6} for k, p in enumerate(clips)]
    story = [{'id': 's0', 'media': 'm0', 'in_s': 1.0, 'out_s': 3.0, 'speed': 1, 'gain_db': -6, 'fade_in': 0.3, 'fade_in_curve': 'qsin'},
             {'id': 's1', 'media': 'm1', 'in_s': 0.5, 'out_s': 2.5, 'speed': 1, 'fade_out': 0.4, 'fade_out_curve': 'exp'},
             {'id': 's2', 'media': 'm2', 'in_s': 2.0, 'out_s': 4.0, 'speed': 1, 'gain_db': 3, 'fade_in': 0.2, 'fade_out': 0.5, 'fade_out_curve': 'hsin'}]
    music = [{'id': 'mu1', 'file': mus, 'dur': 20, 'start_s': 0.5, 'in_s': 1.0, 'gain_db': -4, 'fade_in': 0.8, 'fade_in_curve': 'log', 'fade_out': 1.0},
             {'id': 'fx1', 'file': sfx, 'dur': 0.8, 'start_s': 4.2, 'in_s': 0, 'gain_db': -2, 'kind': 'sfx', 'fade_in': 0, 'fade_out': 0.2}]
    voice = [{'id': 'v1', 'file': vo, 'dur': 4, 'start_s': 1.5, 'in_s': 0.5, 'out_s': 3.0, 'gain_db': 2}]
    settings = {'audio': {'duck': True, 'duck_db': -12, 'music_fade_in': 0.3}}
    def scenario(tag, story, music, voice, want_lanes, layers=None):
        J = run_js({'media': media, 'story': story, 'music': music, 'voice': voice, 'settings': settings, 'layers': layers}, d)
        ok(J['file'].startswith('edl://') and J['lanes'] == want_lanes, tag + '聲音軌：%s' % J['lanes'])
        single = len(want_lanes) == 1
        if single:
            ok(J['lavfi'] == '' and J['bake'] is None and (J['af'].startswith('lavfi=[asetnsamples=n=240:p=0,volume=eval=frame') or J['af'].startswith('lavfi=[asetnsamples=n=48:p=0,volume=eval=frame')), tag + '只有一條聲音軌：不開 lavfi-complex，包絡在 af 鏈（主包絡每 5 ms、接點微淡化每 1 ms）；片段音量不烤（主音量 gainDb）')
        else:
            ok(J['af'] == '' and J['lavfi'].count('asetnsamples=n=240:p=0,volume=eval=frame') == len(want_lanes) and (('sidechaincompress' in J['lavfi'] + J['ksm']) == ('mus' in want_lanes)), tag + 'lavfi-complex：每條都有音量式（每 1 ms）、有音樂＝人聲閃避')
            ok(J['bake'] == {s['id']: s.get('gain_db', 0) for s in story}, tag + '片段音量烤進 lavfi（gainDb 只乘差值）：%s' % J['bake'])
            st_ = J['file'][len('edl://'):].split(';!new_stream;')[1:]; fo = [sorted({x.split('%')[2].split(',start=')[0] for x in st_[i].split(';') if x.startswith('%')}) for i, l in enumerate(J['lanes']) if l == 'orig']
            ok(all(len(f) == 1 for f in fo), tag + '混音的原音道每條只放一個檔（換檔＝換格式 mpv 重建 lavfi-complex 會停住，winstall）：%s' % [len(f) for f in fo])
        ok(abs(J['total'] - 6.0) < 1e-6 and abs(J['story_total'] - 6.0) < 1e-6, tag + 'EDL 總長＝成片總長 6 秒')
        if os.environ.get('EDL_KEEP'): json.dump(J, open(os.path.join(d, 'mon.json'), 'w')); print('EDL_KEEP：' + d)   # 偵錯：留下暫存資料夾
        # 輸出：reel_audio.build（跟 reel_render 同一個呼叫，norm=False＝不標準化不限幅）；片段靜音＝那段原音是靜音（reel_render 同）
        bounds = reel_audio.seg_bounds(story, FPS); total = bounds[-1][1]
        cat = os.path.join(d, 'cat.wav'); parts = []; fc = []
        for k, s in enumerate(story):
            parts += ['-i', clips[k]]; fc.append('[%d:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo%s[a%d]' % (k, s['in_s'], s['out_s'], ',volume=0' if s.get('mute') else '', k))
        ff(*parts, '-filter_complex', ';'.join(fc) + ';' + ''.join('[a%d]' % k for k in range(len(story))) + 'concat=n=%d:v=0:a=1[o]' % len(story), '-map', '[o]', cat)
        ov = []
        for o in (layers or {}).get('items', []):   # ＝reel_render.ov_audio
            a = reel_layers.ov_audio(o, FPS, int(round(total * FPS)), True)
            if a: a['file'] = media[int(o['media'][1:])]['abs']; ov.append(a)
        B = reel_audio.build(story, music, settings, total, fps=FPS, sr=SR, voice_in=0, bounds=bounds, norm=False, voice=voice, probe=probe_dur, ov=ov)
        ref = os.path.join(d, 'ref.wav'); ff('-i', cat, *B['inputs'], '-filter_complex', B['filter'], '-map', B['out'], ref)
        if not MPV or not os.path.exists(MPV): print('SKIP 沒有 mpv：聲音對拍略過'); return
        mon = os.path.join(d, 'mon.wav')
        r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + mon, '--audio-samplerate=48000', '--audio-channels=stereo'] + (['--aid=2', '--af=' + J['af']] if single else lavarg(J['lavfi'])) + [J['file']], capture_output=True, text=True)
        ok(r.returncode == 0 and os.path.exists(mon), tag + 'mpv 照監視器的 EDL＋lavfi-complex 播得起來' + ('' if r.returncode == 0 else '：' + r.stderr[-500:]))
        a, b = pcm(ref), pcm(mon); w = SR // 20; n = min(len(a), len(b)) // w * w
        ok(abs(len(a) - len(b)) < SR * 0.02, tag + '長度一樣（輸出 %.3f 秒、監視器 %.3f 秒；混音軌裡換格式會多出時間）' % (len(a) / SR, len(b) / SR))
        ra, rb = rms_db(a[:n], w), rms_db(b[:n], w)
        diff = sorted(abs(x - y) for x, y in zip(ra, rb) if x > -50)
        med = diff[len(diff) // 2] if diff else 99; p95 = diff[int(len(diff) * 0.95)] if diff else 99
        ok(med <= 0.5 and p95 <= 2.0, tag + '每 50 ms RMS 對拍：中位數差 %.2f dB（≤0.5）、95%% %.2f dB（≤2）、%d 格' % (med, p95, len(diff)))
        if p95 > 2.0: print('  輸出 dB：', ' '.join('%.0f' % x for x in ra)); print('  監視器 dB：', ' '.join('%.0f' % x for x in rb))
        if not single and 'vo' in want_lanes and not layers:   # winsolo：各組真的接到自己那顆音量（只開旁白＝聽得到；只開沒東西的疊加＝安靜）
            lv = []
            for k in (2, 3):
                one = os.path.join(d, 'solo%d.wav' % k); af = re.sub(r'%V(\d+)%', lambda m: '1' if int(m.group(1)) == k else '0', J['kst'])
                subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + one, '--audio-samplerate=48000', '--audio-channels=stereo', *lavarg_(J['lavfi']), '--af=@ksm:' + af, J['file']], capture_output=True)
                lv.append(max(rms_db(pcm(one), SR // 20)))
            ok(lv[0] > -45 and lv[1] < -70, tag + '@ksm 聲道對位：只開旁白 %.0f dB（聽得到）、只開疊加（沒東西）%.0f dB（安靜）' % tuple(lv))
    scenario('[全部] ', story, music, voice, ['orig', 'vo', 'mus', 'sfx', 'orig', 'orig'])   # winstall：原音每個檔一道（3 段 3 個檔＝多 2 條 orig；混音的聲音軌不能換格式）
    st_m = [dict(story[0]), dict(story[1], mute=True), dict(story[2])]
    scenario('[中段靜音、只有音樂] ', st_m, music[:1], [], ['orig', 'mus', 'orig'])
    lay = {'tracks': [{'id': 'v2'}], 'items': [{'id': 'o1', 'track': 'v2', 'media': 'm1', 'start_s': 1.2, 'dur': 2.5, 'in_s': 1.0, 'speed': 1, 'mute': False, 'gain_db': -3, 'fade': {'in': 0.3, 'out': 0.4}}]}
    scenario('[疊加片段聲音＋音樂] ', story, music[:1], [], ['orig', 'ov', 'mus', 'orig', 'orig'], lay)

    st_f = [{k: v for k, v in s.items() if k != 'gain_db'} for s in story]   # 片段音量走主音量（對拍不含），只比淡入淡出
    scenario('[只有原音、淡入淡出] ', st_f, [], [], ['orig'])
    J1 = run_js({'media': media, 'story': [{k: v for k, v in s.items() if not k.startswith('fade')} for s in story], 'music': [], 'voice': [], 'settings': settings}, d)
    ok(J1['lanes'] == ['orig'] and J1['lavfi'] == '' and J1['af'] != '' and J1['bake'] is None, '只有原音一條、只有片段音量（沒淡入淡出）：audcut1 起硬接接點有 8 ms 微淡化＝掛 af 包絡、不開 lavfi-complex')
    J0 = run_js({'media': media, 'story': [{k: v for k, v in story[0].items() if not k.startswith('fade')}], 'music': [], 'voice': [], 'settings': settings}, d)
    ok(J0['lanes'] == ['orig'] and J0['lavfi'] == '' and J0['af'] == '', '只有一段（沒有接點）、沒淡入淡出：lavfi-complex 與 af 都不掛')
    st_n = [{k: v for k, v in s.items() if k != 'gain_db' and not k.startswith('fade')} for s in story]
    scenario('[只有原音、無手動淡入淡出（只有接點微淡化）] ', st_n, [], [], ['orig'])
    # audcut1：輸出端接點微淡化（純 reel_audio.build＋ffmpeg）——兩段直流 +0.5／−0.5 硬接＝接點跳 1.0；加了 8 ms 等功率淡化後接點兩側各降到 0、接點 ±8 ms 以外位元組不變；溶接接點不加
    def dc_join(story_):
        bd = reel_audio.seg_bounds(story_, FPS); tot = bd[-1][1]; n_ = len(story_)
        cat_ = os.path.join(d, 'dc.wav'); ff('-f', 'lavfi', '-i', 'aevalsrc=%s:s=48000:d=%.4f' % ('|'.join(['if(lt(t\\,%.4f)\\,0.5\\,-0.5)' % bd[1][0]] * 2), tot), '-c:a', 'pcm_f32le', cat_)
        B_ = reel_audio.build(story_, [], {'audio': {'loudnorm': False}}, tot, fps=FPS, sr=SR, voice_in=0, bounds=bd, norm=False)
        if B_ is None: return pcm(cat_), int(round(bd[1][0] * SR)), bd   # 沒有要做的濾鏡＝原音照過（溶接只有交叉淡化）
        o_ = os.path.join(d, 'dco.wav'); ff('-i', cat_, '-filter_complex', B_['filter'], '-map', B_['out'], '-c:a', 'pcm_f32le', o_)
        return pcm(o_), int(round(bd[1][0] * SR)), bd
    V = 0.5 * math.sqrt(2)   # pcm() 轉單聲道（左右各 0.5 → 0.7071）
    st2 = [{'id': 'a', 'in_s': 0, 'out_s': 2, 'speed': 1}, {'id': 'b', 'in_s': 0, 'out_s': 2, 'speed': 1}]
    y2, j2, bd2 = dc_join(st2); h2 = int(0.008 * SR)
    ok(max(abs(y2[i] - y2[i - 1]) for i in range(j2 - 400, j2 + 400)) < 0.05 * 2 and abs(y2[j2 - h2 - 5] - V) < 1e-6 and abs(y2[j2 + h2 + 5] + V) < 1e-6 and abs(y2[j2 - 1]) < 0.01 and abs(y2[j2]) < 0.01 and abs(y2[1000] - V) < 1e-6 and abs(y2[len(y2) - 1000] + V) < 1e-6,
       'audcut1 輸出：硬接接點 8 ms 等功率微淡化（接點最大樣本跳變 <0.1（硬接＝1.41）、前後 8 ms 以外不變、頭尾不加）')
    sd = [dict(st2[0]), dict(st2[1], trans_in={'type': 'dissolve', 'dur': 0.3})]
    y3, j3, _ = dc_join(sd); j3 = int(round(reel_audio.seg_bounds(sd, FPS)[1][0] * SR))
    ok(abs(y3[j3 - 3] - V) < 1e-6 and abs(y3[j3 + 3] + V) < 1e-6, 'audcut1 輸出：溶接接點不重複淡化（trans_in dissolve；測試輸入沒做交叉淡化，所以接點仍硬＝證明沒加）')
    y4, j4, _ = dc_join([dict(st2[0], fade_out=0.05), dict(st2[1])])
    ok(abs(y4[j4 - 1]) < 1e-3 and abs(y4[j4 + 2]) < 0.1 and abs(y4[j4 + h2 + 5] + V) < 1e-6, 'audcut1 輸出：前段有手動淡出＝那邊照手動（淡到 0）、後段頭仍微淡入，8 ms 後不變')
    mic = reel_audio.MICRO_S; ok(abs(mic - 0.008) < 1e-9 and "const MICRO = 0.008" in MON, 'audcut1：微淡化長度輸出 reel_audio.MICRO_S＝監視器 MICRO＝8 ms')
    ok("M.edl.lavfi || M.edl.af" in MON and "mpv('af', 'pre', '@kfade:'" in MON and MON.count("setAf('')") >= 2, 'af 包絡：標籤 kfade、排在音量表前面；離開 EDL 的載入會清掉；掛上後 fadeNow 不再乘')
    # ---------- 4. edl2 ②：變速段上的旁白／音樂（對時檔）----------
    # 監視器＝EDL＋lavfi-complex 用 mpv 等速算出「EDL 秒」的混音，再照每段速度重取樣回成片秒（＝mpv audio-pitch-correction=no 的變速，另有研究實測）；對輸出 reel_audio.build（原音先照 reel_render.aspeed 變速）
    RR = open(os.path.join(ROOT, 'core', 'reel_render.py'), encoding='utf-8').read(); ns_rr = {'reel_text': reel_text, 'SR': SR}
    exec(RR[RR.index('def atempo(s):'):RR.index('def vspeed(s):')] + RR[RR.index('def aspeed(s, inp):'):RR.index('def crop_expr(c):')], ns_rr)
    cu4 = reel_text.clean_curve({'pts': [[0, 0.6], [0.5, 2.2], [1, 1]]})
    st4 = [{'id': 'p0', 'media': 'm0', 'in_s': 1.0, 'out_s': 3.0, 'speed': 1},
           {'id': 'p1', 'media': 'm1', 'in_s': 0.5, 'out_s': 4.5, 'speed': 2, 'gain_db': -3, 'fade_out': 0.3},
           {'id': 'p2', 'media': 'm2', 'in_s': 2.0, 'out_s': 3.0, 'speed': 0.5},
           {'id': 'p3', 'media': 'm0', 'in_s': 0.5, 'out_s': 4.5, 'speed': reel_text.curve_speed(cu4, 0.5, 4.5), 'curve': cu4}]
    bounds4 = reel_audio.seg_bounds(st4, FPS); tot4 = bounds4[-1][1]
    mu4 = [{'id': 'mu1', 'file': mus, 'dur': 20, 'start_s': 0.5, 'in_s': 1.0, 'gain_db': -4, 'fade_in': 0.5, 'fade_out': 1.0}, {'id': 'fx1', 'file': sfx, 'dur': 0.8, 'start_s': 4.6, 'in_s': 0, 'gain_db': -2, 'kind': 'sfx', 'fade_in': 0, 'fade_out': 0.2}]
    vo4 = [{'id': 'v1', 'file': vo, 'dur': 4, 'start_s': 1.2, 'in_s': 0.5, 'out_s': 3.5, 'gain_db': 2}]
    cdir = os.path.join(d, 'conf'); os.makedirs(cdir, exist_ok=True)
    J0 = run_js({'media': media, 'story': st4, 'music': mu4, 'voice': vo4, 'settings': settings}, d)
    ok(not J0['conf'] and [w[0] for w in J0['want']] == ['origc', 'vo', 'mus', 'sfx'] and J0['lanes'][:3] == ['orig', 'vo', 'mus'] and set(J0['lanes'][3:]) <= {'orig'} and merged([q for l, g in zip(J0['lanes'], J0['gates']) if l == 'orig' for q in g]) == [[0, round(J0['total'], 3)]] and all(g for g in J0['gates'][1:]), '對時檔還沒好：照舊的聲音軌（原音 mpv 自己變速）；旁白／音樂那幾道在變速段用閘門關掉（音效整個落在變速段＝沒有那一道）；要做 4 個檔 %s' % J0['want'])
    J4 = run_js({'media': media, 'story': st4, 'music': mu4, 'voice': vo4, 'settings': settings, 'conf': {'dir': cdir, 'ff': FF}}, d)
    ok(J4['conf'] and J4['rate'] == 96000 and J4['lanes'] == ['orig', 'vo', 'mus', 'origc', 'vo', 'mus', 'sfx'] and all(g for g in J4['gates']), '對時檔好了：每條聲音多一道（%s）、每道都有 EDL 秒閘門；有慢動作段＝混音圖 96 kHz' % J4['lanes'])
    ok("'audio-pitch-correction=' + pcOf(EX)" in MON and "(M.speedNow || 1) === 1 ? 'no' : 'yes'" in MON, '有對時檔＝mpv 重取樣變速（audio-pitch-correction=no）；J／K／L 快轉切回保音高')
    if MPV and os.path.exists(MPV):
        cat4 = os.path.join(d, 'cat4.wav'); parts = []; fc = []
        for k, s in enumerate(st4):
            parts += ['-i', media[int(s['media'][1:])]['abs']]; ss = {'sp': s['speed'], 'a': s['in_s'], 'b': s['out_s'], 'cv': s.get('curve')}
            ch, lab = ns_rr['aspeed'](ss, ('[%d:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo' % (k, s['in_s'], s['out_s'] + (0.3 if not s.get('curve') else 0)), 'q%d' % k))
            n = int(round(bounds4[k][1] * SR)) - int(round(bounds4[k][0] * SR))
            fc.append((ch + '[q%d]' % k if not s.get('curve') else ch) + ';[q%d]apad,atrim=end_sample=%d,asetpts=PTS-STARTPTS[a%d]' % (k, n, k))
        ff(*parts, '-filter_complex', ';'.join(fc) + ';' + ''.join('[a%d]' % k for k in range(len(st4))) + 'concat=n=%d:v=0:a=1[o]' % len(st4), '-map', '[o]', cat4)
        B4 = reel_audio.build(st4, mu4, settings, tot4, fps=FPS, sr=SR, voice_in=0, bounds=bounds4, norm=False, voice=vo4, probe=probe_dur)
        ref4 = os.path.join(d, 'ref4.wav'); ff('-i', cat4, *B4['inputs'], '-filter_complex', B4['filter'], '-map', B4['out'], ref4)
        def mon_story(J, tag):
            me = os.path.join(d, tag + '_edl.wav')
            r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + me, '--audio-samplerate=96000', '--audio-channels=stereo', *lavarg(J['lavfi']), J['file']], capture_output=True, text=True)
            ok(r.returncode == 0 and os.path.exists(me), '[%s] mpv 播得起來' % tag + ('' if r.returncode == 0 else '：' + r.stderr[-500:]))
            W = J['warp']; fcw = ['[0:a]asplit=%d%s' % (len(W), ''.join('[w%d]' % i for i in range(len(W))))]
            pad = 0.25 / FPS   # mpv 從第一格畫面（EDL 起點取「格線 −¼ 格」）開始出聲：--ao=pcm 的檔比 EDL 秒少開頭這 ¼ 格（既有的整體偏移，交接 11-28 晚第 3 點）
            for i, (a0, a1, r_) in enumerate(W): a0, a1 = max(0, a0 - pad), a1 - pad; fcw.append('[w%d]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,asetrate=%d,aresample=48000[x%d]' % (i, a0, a1, round(96000 * r_), i))
            ms = os.path.join(d, tag + '_story.wav'); ff('-i', me, '-filter_complex', ';'.join(fcw) + ';' + ''.join('[x%d]' % i for i in range(len(W))) + 'concat=n=%d:v=0:a=1[o]' % len(W), '-map', '[o]', ms); return pcm(ms)
        a = pcm(ref4); b = mon_story(J4, 'conf'); w = SR // 20; n = min(len(a), len(b)) // w * w
        ok(abs(len(a) - len(b)) < SR * 0.05, '[對時檔] 長度一樣（輸出 %.3f 秒、監視器換回成片秒 %.3f 秒）' % (len(a) / SR, len(b) / SR))
        ra, rb = rms_db(a[:n], w), rms_db(b[:n], w); diff = sorted(abs(x - y) for x, y in zip(ra, rb) if x > -50); med = diff[len(diff) // 2]; p95 = diff[int(len(diff) * 0.95)]
        ok(med <= 0.5 and p95 <= 2.0, '[對時檔] 等速＋2 倍＋0.5 倍＋曲線段，旁白／音樂／音效／原音每 50 ms RMS 對拍：中位數差 %.2f dB（≤0.5）、95%% %.2f dB（≤2）、%d 格' % (med, p95, len(diff)))
        if p95 > 2.0: print('  輸出 dB：', ' '.join('%.0f' % x for x in ra)); print('  監視器 dB：', ' '.join('%.0f' % x for x in rb))
        # 對拍偏移：片段全靜音、只留旁白（起點在等速段）與音效（整個在 0.5 倍段）→ 兩邊各自的起點（1 ms RMS 過門檻）。
        # 整體有既有的 ¼ 格偏移（監視器的檔少開頭 ¼ 格）→ 驗「變速段相對等速段」沒有多偏
        st5 = [dict(c, mute=True) for c in st4]; mu5 = mu4[1:]
        J5 = run_js({'media': media, 'story': st5, 'music': mu5, 'voice': vo4, 'settings': settings, 'conf': {'dir': cdir, 'ff': FF}}, d)
        sil5 = os.path.join(d, 'sil5.wav'); ff('-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '%.6f' % tot4, sil5)
        B5 = reel_audio.build(st5, mu5, settings, tot4, fps=FPS, sr=SR, voice_in=0, bounds=bounds4, norm=False, voice=vo4, probe=probe_dur)
        ref5 = os.path.join(d, 'ref5.wav'); ff('-i', sil5, *B5['inputs'], '-filter_complex', B5['filter'], '-map', B5['out'], ref5)
        a5, b5 = pcm(ref5), mon_story(J5, 'conf5')
        def onset(x, t0, t1):
            for i in range(int(t0 * SR), int(t1 * SR), 48):
                if sum(v * v for v in x[i:i + 48]) / 48 > 0.003: return i / SR
            return None
        o = [(onset(a5, 0.8, 1.8), onset(b5, 0.8, 1.8)), (onset(a5, 4.2, 5.4), onset(b5, 4.2, 5.4))]
        ok(all(x is not None for q in o for x in q) and abs((o[1][1] - o[1][0]) - (o[0][1] - o[0][0])) <= 0.003 and abs(o[0][1] - o[0][0]) <= 0.012,
           '[對時檔] 對拍偏移：等速段的旁白起點 輸出 %.3f／監視器 %.3f 秒（既有的 ¼ 格）、慢動作段的音效 輸出 %.3f／監視器 %.3f 秒；變速段沒有多偏（差 ≤3 ms）' % (o[0][0] or 0, o[0][1] or 0, o[1][0] or 0, o[1][1] or 0))
        # 沒對時檔：變速段上旁白／音樂那幾道要是安靜的（填空的內容不能漏出來）——把片段全靜音，只剩音樂，量 2 倍段中間
        Jm = run_js({'media': media, 'story': [dict(c, mute=True) for c in st4], 'music': mu4[:1], 'voice': [], 'settings': settings}, d)
        me = os.path.join(d, 'm_edl.wav'); subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + me, '--audio-samplerate=48000', '--audio-channels=stereo', *lavarg(Jm['lavfi']), Jm['file']], capture_output=True, text=True)
        xm = pcm(me); r1 = rms_db(xm[int(1.0 * SR):int(1.5 * SR)], SR // 2)[0]; r2 = rms_db(xm[int(3.0 * SR):int(5.0 * SR)], SR * 2)[0]
        ok(r1 > -40 and r2 < -70, '[沒對時檔] 音樂在等速段聽得到（%.0f dB）、在 2 倍段是安靜的（%.0f dB）' % (r1, r2))
    else: print('SKIP 沒有 mpv：對時檔對拍略過')
    # ---------- 5. edl2 ①：溶接（有網頁第二路）----------
    st6 = [{'id': 'x0', 'media': 'm0', 'in_s': 1.0, 'out_s': 3.0, 'speed': 1, 'gain_db': -4},
           {'id': 'x1', 'media': 'm1', 'in_s': 0.5, 'out_s': 3.0, 'speed': 1, 'trans_in': {'type': 'dissolve', 'dur': 0.6}, 'fade_out': 0.3},
           {'id': 'x2', 'media': 'm2', 'in_s': 2.0, 'out_s': 4.0, 'speed': 1, 'gain_db': 2, 'trans_in': {'type': 'dissolve', 'dur': 0.4}}]
    J6 = run_js({'media': media, 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True}, d); S6 = J6['segs']
    ok(abs(S6[0]['len'] - 2.0) < 1e-6 and abs(S6[1]['in_s'] - 1.1) < 1e-6 and abs(S6[1]['t'] - 2.0) < 1e-6 and abs(S6[2]['in_s'] - 2.4) < 1e-6 and abs(J6['total'] - J6['story_total']) < 1e-6,
       '有第二路：EDL 在重疊終點切（前段播完整段、後段從 +重疊 開始），EDL 總長＝成片總長 %.3f' % J6['total'])
    ok(J6['lanes'] == ['orig', 'xfa', 'xfa', 'orig', 'orig'] and J6['lavfi'].count('volume=eval=frame') == 5 and '(1-(' in J6['lavfi'], '溶接的聲音：後一段在重疊那段的原音各多一道（%s），原本那條乘 1−p' % J6['lanes'])
    J6c = run_js({'media': media, 'story': [dict(st6[0]), dict(st6[1], frame={'on': True, 'v': 2}), dict(st6[2])], 'music': [], 'voice': [], 'settings': settings, 'xf': True}, d)
    ok(abs(J6c['segs'][0]['len'] - 1.7) < 1e-6 and abs(J6c['segs'][2]['in_s'] - 2.2) < 1e-6 and J6c['lanes'] == ['orig'], '兩段任一段是卡片＝那個溶接照舊中點硬切、不加聲音道')
    # xfmac：B／W 都做不了＝中點硬切的原因（監視器標示「監視器簡化顯示，輸出才有疊化」）
    ok(J6['xfWhy'] == [['x0', '', ''], ['x1', 'W', ''], ['x2', 'W', '']] and J6c['xfWhy'] == [['x0', '', ''], ['x1', '', 'B:card'], ['x2', '', 'A:card']],
       '[xfmac] 有第二路＝沒有原因；卡片段＝前後兩個溶接各標 B:card／A:card（%s）' % J6c['xfWhy'])
    md6 = [dict(m, rot=90) if m['id'] == 'm1' else m for m in media]
    J6r = run_js({'media': md6, 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'noweb': ['m1']}, d)
    J6p = run_js({'media': media, 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': False}, d)
    J6s = run_js({'media': media, 'story': [dict(st6[0]), dict(st6[1], speed=2, out_s=4.5), dict(st6[2])], 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'noweb': ['m2']}, d)
    ok(J6r['xfWhy'] == [['x0', '', ''], ['x1', '', 'B:srcRot'], ['x2', '', 'A:srcRot']] and J6p['xfWhy'] == [['x0', '', ''], ['x1', '', 'pop'], ['x2', '', 'pop']]
       and J6s['xfWhy'] == [['x0', '', ''], ['x1', '', 'B:speed'], ['x2', '', 'A:speed,B:src']],
       '[xfmac] 原檔有旋轉又沒代理＝srcRot、網頁播不了＝src、變速＝speed、監視器彈出／不是 under＝pop（%s／%s／%s）' % (J6r['xfWhy'], J6s['xfWhy'], J6p['xfWhy']))
    # ---------- 5a. proxy2：旁路代理（Mac 背景做的 sproxy／片段 pseg）----------
    big = [dict(m, disp_w=3840, disp_h=2160) for m in media]; pxf = os.path.join(d, 'px_side.mp4'); shutil.copyfile(clips[0], pxf)   # 假的旁路代理檔（內容同 m0，只要路徑不同）
    P0 = run_js({'media': big, 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'xf2': True}, d)
    ok('pxside' not in P0['file'] and [r[1] for r in P0['xfWhy']] == ['', 'W', 'W'] and not any(r['mode'] == 'B' for r in P0['xf2']['plan']),
       '[proxy2] 沒有旁路代理＝EDL 沒有代理軌、4K 原檔照舊不進 M2（B 退 W），舊專案行為不變')
    P1 = run_js({'media': [dict(m, sproxy=pxf) for m in big], 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'xf2': True}, d)
    v1 = P1['file'].split(';!new_stream;')
    ok(all(r['mode'] == 'B' for r in P1['xf2']['plan']) and pxf in P1['xf2']['file'] and not any(c in P1['xf2']['file'] for c in clips[:3]),
       '[proxy2] 有整支旁路代理＝B 不再被 xfBig 擋（%s），M2 的 EDL 全部解代理、不碰 4K 原檔' % [r['mode'] for r in P1['xf2']['plan']])
    ok(len(v1) >= 3 and v1[1].startswith('!track_meta,title=pxside;') and v1[1].count(pxf) == 3 and all(c in v1[0] for c in clips[:3]) and pxf not in v1[0],
       '[proxy2] 主路 EDL：影像那條照舊是原檔（停格原檔畫質），後面多一條 pxside 代理軌（同 3 段、同長度）')
    ok([x['len'] for x in P1['segs']] == [x['len'] for x in J6['segs']] and abs(P1['total'] - J6['total']) < 1e-9, '[proxy2] 加代理軌不改段表／總長（EDL 秒不變）')
    sg = [{'f': pxf, 'a': 0.4, 'b': 3.5}]
    P2 = run_js({'media': [dict(m, pseg=sg) if m['id'] == 'm1' else m for m in big], 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'xf2': True}, d)
    v2 = P2['file'].split(';!new_stream;')[1]; st2 = [x for x in v2.split(';') if pxf in x]
    import re as _re
    off_ok = len(st2) == 1 and abs(float(_re.search(r'start=([\d.]+)', st2[0]).group(1)) - (float(_re.search(r'start=([\d.]+)', [x for x in P2['file'].split(';!new_stream;')[0].split(';') if clips[1] in x][0]).group(1)) - 0.4)) < 1e-4
    ok(off_ok, '[proxy2] 片段代理：代理軌那段的 start＝原檔 start − 片段起點 0.4 秒（%s）' % (st2[0][-40:] if st2 else '無'))
    ok([r['mode'] for r in P2['xf2']['plan']] == ['', ''] or all(r['mode'] != 'B' for r in P2['xf2']['plan']), '[proxy2] 只有一段有片段代理、另一段 4K 原檔沒代理＝B 照舊不收（兩段都要有）')
    P3 = run_js({'media': [dict(m, pseg=[{'f': pxf, 'a': 1.2, 'b': 3.5}]) if m['id'] == 'm1' else m for m in big], 'story': st6, 'music': [], 'voice': [], 'settings': settings, 'xf': True, 'xf2': True}, d)
    ok('pxside' not in P3['file'] and pxf not in P3['file'], '[proxy2] 片段沒蓋住那段（EDL 從原檔 1.1 秒起、片段 1.2 秒才開始）＝不用；整條都沒有可用的＝不加代理軌')
    if MPV:
        r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=null', '--frames=1', '--vid=2', P1['file']], capture_output=True, text=True, encoding='utf-8', errors='replace')
        ok("'pxside'" in r.stdout and '--vid=2' in r.stdout and 'Video  --vid=2' in r.stdout.replace('●', '').replace('○', '').replace('  ', ' ').replace('Video --vid', 'Video  --vid'), '[proxy2] mpv 認得代理軌：第 2 條影像軌＝pxside（拖動切 vid=2）')
    # ---------- 5b. xf2s1：溶接第二路 M2 的「早切」EDL＋段表（主路不變；M2 還沒接）----------
    def early_ok(J, tag, cuts):   # cuts＝[(後段 id, f0, n, 主路切點成片秒)]
        X = J['xf2']; E = X['segs']; P = X['plan']
        ok(X['file'].startswith('edl://') and X['file'].count(',start=') == len(E) and abs(E[-1]['end_story'] - J['story_total']) < 1e-3 and all(abs(E[k]['a'] + E[k]['len'] - E[k + 1]['a']) < 1e-9 and abs(E[k]['end_story'] - E[k + 1]['t']) < 1e-6 for k in range(len(E) - 1)),
           tag + '早切 EDL：段落連續、最後一段結尾＝成片總長 %.3f' % J['story_total'])
        ok([(r['id'], r['f0'], r['n']) for r in P] == [c[:3] for c in cuts] and all(abs(E[r['i']]['t'] - r['f0'] / 30) < 1e-9 for r in P), tag + '每個溶接在重疊第一格切（%s）' % [(r['id'], r['f0'], r['n']) for r in P])
        ok(all(abs(r['cut'] - c[3]) < 1e-6 for r, c in zip(P, cuts)) and all(len(r['fr']) == r['n'] and all(abs(f[0] - k / r['n']) < 1e-9 for k, f in enumerate(r['fr'])) for r in P), tag + '段表：主路切點 %s、每格 α＝k/n' % [round(r['cut'], 3) for r in P])
        ok(all(r['back'] < 2e-3 for r in P) and all(abs(r['fr'][0][2] - r['a']) < 1e-6 for r in P), tag + 'M2 第 k 格的 EDL 秒→成片秒＝重疊第 k 格（最大差 %.4f 秒）；第 0 格＝B 的起點' % max([r['back'] for r in P] or [0]))
        return X
    X6 = early_ok(J6, '[早切] ', [('x1', 42, 18, 2.0), ('x2', 105, 12, 3.9)]); E6 = X6['segs']
    ok(abs(E6[0]['len'] - 1.4) < 1e-6 and abs(E6[1]['in_s'] - 0.5) < 1e-6 and abs(E6[2]['in_s'] - 2.0) < 1e-6 and all(abs(f[2] - (r['a'] + k / 30)) < 1e-6 and abs(f[1] - (r['f0'] + k) / 30) < 1e-6 for r in X6['plan'] for k, f in enumerate(r['fr'])),
       '[早切] 前段播到重疊開始（素材 1.4 秒）、後段從入點起播；M2 第 k 格＝B 起點＋k 格，主路這格＝A 的 EDL 秒（重疊終點才切）')
    X6c = early_ok(J6c, '[早切・卡片] ', [('x1', 42, 18, 1.7), ('x2', 105, 12, 3.7)])
    ok(X6c['segs'] == E6 and [r['w'] for r in X6c['plan']] == [False, False] and [r['w'] for r in X6['plan']] == [True, True], '[早切・卡片] 卡片段一樣早切（不受 xfSimple 限制，S2 放行）；w＝現在的 W 接不接得了')
    if MPV and os.path.exists(MPV):
        b6 = reel_audio.seg_bounds(st6, FPS); tot6 = b6[-1][1]; parts = []; fc = []
        for k, s_ in enumerate(st6): parts += ['-i', clips[k]]; fc.append('[%d:a]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a%d]' % (k, s_['in_s'], s_['out_s'], k))
        fc.append('[a0][a1]acrossfade=ns=%d:c1=tri:c2=tri[b1]' % int(round(0.6 * SR))); fc.append('[b1][a2]acrossfade=ns=%d:c1=tri:c2=tri[o]' % int(round(0.4 * SR)))   # ＝reel_render 串接（有溶接）
        cat6 = os.path.join(d, 'cat6.wav'); ff(*parts, '-filter_complex', ';'.join(fc), '-map', '[o]', cat6)
        B6 = reel_audio.build(st6, [], settings, tot6, fps=FPS, sr=SR, voice_in=0, bounds=b6, norm=False, voice=[], probe=probe_dur)
        ref6 = os.path.join(d, 'ref6.wav'); ff('-i', cat6, *B6['inputs'], '-filter_complex', B6['filter'], '-map', B6['out'], ref6)
        mon6 = os.path.join(d, 'mon6.wav'); r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + mon6, '--audio-samplerate=48000', '--audio-channels=stereo', *lavarg(J6['lavfi']), J6['file']], capture_output=True, text=True)
        a, b = pcm(ref6), pcm(mon6); w = SR // 20; n = min(len(a), len(b)) // w * w; ra, rb = rms_db(a[:n], w), rms_db(b[:n], w)
        diff = sorted(abs(x - y) for x, y in zip(ra, rb) if x > -50); med = diff[len(diff) // 2]; p95 = diff[int(len(diff) * 0.95)]
        ok(r.returncode == 0 and med <= 0.5 and p95 <= 2.0, '[溶接聲音] 交叉淡化對輸出（acrossfade tri）每 50 ms RMS：中位數差 %.2f dB（≤0.5）、95%% %.2f dB（≤2）、%d 格；長度 %.3f／%.3f' % (med, p95, len(diff), len(a) / SR, len(b) / SR))
        if p95 > 2.0: print('  輸出 dB：', ' '.join('%.0f' % x for x in ra)); print('  監視器 dB：', ' '.join('%.0f' % x for x in rb))
        # edl2fix Y1：溶接的後一段沒聲音（靜音／照片）——前一段原音在重疊內要線性淡出（＝輸出 acrossfade，後段是靜音），再照後一段的區間套音量淡入淡出
        still = os.path.join(d, 'still.mp4'); ff('-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=6', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-g', '15', still)
        media7 = media + [{'id': 'm9', 'kind': 'image', 'abs': still, 'proxy': still, 'has_audio': False, 'w': 320, 'h': 240, 'dur': 6}]
        mus7 = [{'id': 'mu7', 'file': mus, 'dur': 20, 'start_s': 0, 'in_s': 0, 'gain_db': -36, 'fade_in': 0, 'fade_out': 0}]; set7 = {'audio': {'duck': False}}
        def xf_silent(tag, B, music):
            st = [{'id': 'y0', 'media': 'm0', 'in_s': 1.0, 'out_s': 3.0, 'speed': 1}, dict({'id': 'y1', 'in_s': 0.5, 'out_s': 3.0, 'speed': 1, 'trans_in': {'type': 'dissolve', 'dur': 0.6}, 'fade_in': 0.2, 'fade_out': 0.3}, **B)]
            if music: st[0]['gain_db'] = -4; st[1]['gain_db'] = 3   # 混音＝片段音量烤進 lavfi；只有原音一條＝片段音量走主音量（對拍不含）
            J = run_js({'media': media7, 'story': st, 'music': music, 'voice': [], 'settings': set7, 'xf': True}, d); single = not music
            ok(J['lanes'] == (['orig'] if single else ['orig', 'mus']) and '(1-(' in (J['af'] if single else J['lavfi']) and (J['lavfi'] == '' if single else J['af'] == ''),
               tag + '後段沒聲音：原音那條也乘 1−p（%s；%s）' % (J['lanes'], '只有原音一條＝af 包絡' if single else 'lavfi-complex'))
            bb = reel_audio.seg_bounds(st, FPS); tt = bb[-1][1]; na = int(round(0.6 * SR))
            fc = ['[0:a]atrim=start=1:end=3,asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a0]',
                  'anullsrc=r=48000:cl=stereo,atrim=end_sample=%d[a1]' % int(round(2.5 * SR)), '[a0][a1]acrossfade=ns=%d:c1=tri:c2=tri[o]' % na]   # ＝reel_render：靜音段／照片的聲音＝靜音
            cc = os.path.join(d, 'cat7.wav'); ff('-i', clips[0], '-filter_complex', ';'.join(fc), '-map', '[o]', cc)
            BB = reel_audio.build(st, music, set7, tt, fps=FPS, sr=SR, voice_in=0, bounds=bb, norm=False, voice=[], probe=probe_dur)
            rf = os.path.join(d, 'ref7.wav'); ff('-i', cc, *BB['inputs'], '-filter_complex', BB['filter'], '-map', BB['out'], rf)
            mn = os.path.join(d, 'mon7.wav'); r = subprocess.run([MPV, '--no-config', '--vo=null', '--ao=pcm', '--ao-pcm-file=' + mn, '--audio-samplerate=48000', '--audio-channels=stereo'] + (['--aid=2', '--af=' + J['af']] if single else lavarg(J['lavfi'])) + [J['file']], capture_output=True, text=True)
            a, b = pcm(rf), pcm(mn); w = SR // 20; n = min(len(a), len(b)) // w * w; ra, rb = rms_db(a[:n], w), rms_db(b[:n], w)
            diff = sorted(abs(x - y) for x, y in zip(ra, rb) if x > -50); med = diff[len(diff) // 2]; p95 = diff[int(len(diff) * 0.95)]
            ov = [(ra[k], rb[k]) for k in range(int(1.4 * 20), int(2.0 * 20))]
            r10 = lambda X, o: [10 * math.log10(max(sum(v * v for v in X[k + o:k + o + 480]) / 480, 1e-12)) for k in range(int(1.4 * SR), int(2.0 * SR) - 480, 480)]
            R = r10(a, 0); om, sh = min((max(abs(x - y) for x, y in zip(R, r10(b, o)) if x > -45), o) for o in range(-480, 481, 48))   # 重疊內每 10 ms：容許 ≤10 ms 的固定時間差（EDL 本來就有約 6 ms，跟這裡無關）後的最大差；改前＝只有原音時全音量到終點才硬切（差 10～20 dB）、有音樂時重疊一開始就切掉（差約 60 dB）
            ok(r.returncode == 0 and med <= 0.5 and p95 <= 2.0 and om <= 1.0, tag + '對輸出每 50 ms RMS：中位數差 %.2f dB、95%% %.2f dB；重疊 1.4～2.0 秒每 10 ms 對齊 %+.0f ms 後最大差 %.2f dB（≤1；輸出 %s／監視器 %s）' % (med, p95, sh / 48, om, ' '.join('%.0f' % x for x, _ in ov[::3]), ' '.join('%.0f' % y for _, y in ov[::3])))
        xf_silent('[溶接・後段靜音] ', {'media': 'm1', 'mute': True}, [])
        xf_silent('[溶接・後段靜音＋音樂] ', {'media': 'm1', 'mute': True}, mus7)
        xf_silent('[溶接・後段照片] ', {'media': 'm9'}, [])
        xf_silent('[溶接・後段照片＋音樂] ', {'media': 'm9'}, mus7)
    # ---------- 3. 幾何：溶接中點、變速曲線 ----------
    cu = {'pts': [[0, 0.5], [0.5, 3], [1, 1]]}
    st2 = [{'id': 'a', 'media': 'm0', 'in_s': 0, 'out_s': 3, 'speed': 1},
           {'id': 'b', 'media': 'm1', 'in_s': 1, 'out_s': 4, 'speed': 1, 'trans_in': {'type': 'dissolve', 'dur': 0.6}},
           {'id': 'c', 'media': 'm2', 'in_s': 0, 'out_s': 4, 'speed': reel_text.curve_speed(reel_text.clean_curve(cu), 0, 4), 'curve': cu, 'trans_in': {'type': 'dissolve', 'dur': 0.4}}]
    G = run_js({'media': media, 'story': st2, 'music': [], 'voice': [], 'settings': {}, 'probe': [[2, 0.0], [2, 1.0], [2, 2.0]]}, d)
    S = G['segs']
    ok(abs(G['total'] - (S[0]['len'] + S[1]['len'] + S[2]['len'])) < 1e-6 and abs(S[0]['t'] + S[0]['d'] - S[1]['t']) < 1e-6 and abs(S[1]['t'] + S[1]['d'] - S[2]['t']) < 1e-6, '段界的成片秒連續（溶接在重疊中點切）')
    ok(abs(S[1]['t'] - (3 - 0.6 + 0.3)) < 1e-6 and abs(S[0]['len'] - 2.7) < 1e-6 and abs(S[1]['in_s'] - 1.3) < 1e-6, '溶接 0.6 秒：前段播到重疊中點（素材 2.7 秒）、後段從 +0.3 秒開始')
    ok(abs(S[0]['end_story'] - S[1]['t']) < 1e-6 and abs(S[1]['end_story'] - S[2]['t']) < 1e-6 and abs(S[2]['end_story'] - G['story_total']) < 1e-3, 'EDL 每段結尾的成片秒＝下一段起點；最後＝成片總長')
    ok(S[2]['cv'] and all(abs(x['back'] - x['len'] * 0.37) < 2e-3 for x in S), 'EDL 秒→成片秒→EDL 秒來回一致（含曲線段）')
    P = reel_text.curve_pieces(reel_text.clean_curve(cu), 0, 4); t0c = G['story_total'] - P[-1][3]   # c 在成片上的起點（溶接前）
    exp = [t0c + reel_text.curve_src2out(reel_text.clean_curve(cu), 0, 4, S[2]['in_s'] + v) for v in (0.0, 1.0, 2.0)]
    ok(all(abs(x - y) < 2e-3 for x, y in zip(G['probe'], exp)), '曲線段 EDL 秒→成片秒＝reel_text.curve_src2out（輸出同一份）：%s vs %s' % ([round(x, 3) for x in G['probe']], [round(x, 3) for x in exp]))
    XG = early_ok(G, '[早切・曲線] ', [('b', 72, 18, 2.7), ('c', 150, 12, 5.2)])
    ok(XG['segs'][2]['cv'] and abs(XG['segs'][2]['in_s']) < 1e-9 and XG['plan'][1]['cv'], '[早切・曲線] 曲線段從入點起播、M2 照曲線換速度（段表 cv）')
finally:
    if not os.environ.get('EDL_KEEP'): shutil.rmtree(d, ignore_errors=True)

print('%d 項通過，%d 項失敗' % (n_ok[0], len(bad)))
if bad:
    for b in bad: print('  ✗ ' + b)
    sys.exit(1)
