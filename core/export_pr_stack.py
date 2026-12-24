"""多機位『疊軌』Premiere 專案交換檔（FCP7 XML／xmeml，可用 Premiere 的 import_fcp_xml 匯入）。
python -I core\\export_pr_stack.py --project <專案資料夾> [--cutlist 清單.json] [--out 檔名.xml]
結構（參數在 project.json 的 deliver.project.*）：
  - 每台攝影機一軌（track_order 決定上下；片頭放最下面一軌的最前面），每軌都有完整對時的連續片段，
    只有『目前被選中』的那一段啟用，其餘停用（disable_unchosen）；要換機位＝啟用另一軌同一段、停用原段
  - 對時：每台攝影機用自己的偏移（podcast.speakers[].camera_offset_s、podcast.wide.offset_s）
  - 主音訊：podcast.main_audio.file 放在 A1／A2（立體聲兩軌），從 start_s 對應的位置起；src_s<0（錄音機還沒開，2026-11-07）＝那段晚進來、前面無聲
  - 黑畫面（2026-11-07 作者）：cutlist 的 blank 片段（source None）＝那段所有影像軌都不啟用（黑畫面），聲音照常
  - 片頭：intro_file 的畫面與（intro_with_audio）音訊都要宣告，否則 Premiere 會把它當純影像，聲音放不進去
  - 標記：cutlist 的 markers（超出序列結尾的略去）
  - 變焦（2026-11-01 auto_zoom）：clip 有 scale 時，啟用的那段加 Basic Motion 的 Scale
  - 尺寸／比例不同的機位（77-4）：<file> 宣告素材實際寬高，clipitem 加 Basic Motion Scale 等比放進序列（長寬比不同＝補黑邊）；尺寸相同不加
  - B-roll（2026-11-01 broll_plan）：cutlist 的 overlays 放最上面一軌，依序列尺寸自動縮放
  - 相機時間碼（W8）：機位素材讀得到原生 TC（tmcd／Sony rtmd／M01.XML／nrtm，common.media_tc）就在 <file> 寫 <timecode>；clipitem in／out 照舊從檔頭算
注意：Premiere 的 XML 匯入不會變成原生多機位序列（只會是一般序列）；要原生多機位要在 Premiere 內用
      Clip > Create Multi-Camera Source Sequence 手動建立（MCP 無法代做）。"""
import hashlib
import functools, json, os, subprocess, sys
from urllib.parse import quote
from xml.sax.saxutils import escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ)


def opt(n, d=None): return args[args.index(n) + 1] if n in args else d


cut = common.load_json(opt('--cutlist', os.path.join(PROJ, 'speaker_switch', 'cutlist.json')))
o = spec['output']; FPS = o['fps_num'] / o['fps_den']; FQ = common.fps_q(spec); TB = round(FPS); NTSC = 'TRUE' if o['fps_den'] != 1 else 'FALSE'   # FQ＝精確幀率分數，秒→幀一律 common.sec_to_frames（2026-11-06）
dp = {'track_order': ['wide'], 'disable_unchosen': True, 'intro_file': None, 'intro_with_audio': True, 'markers': True, 'sequence_name': 'multicam_stack', 'camera_audio': False}
dp.update(common.get_path(spec, 'deliver.project', {}) or {})
if not dp.get('intro_enabled', True): dp['intro_file'] = None      # 「使用片頭檔」關閉：路徑保留但不放
media_dir = common.get_path(spec, 'media.dir')
media_dir = media_dir.get(common.platform_key()) if isinstance(media_dir, dict) else media_dir
FP = common.load_tools().get('ffprobe', 'ffprobe')      # Mac 從 Finder 開的 App PATH 沒有 Homebrew，用 tools.json 的路徑
RATE = '<rate><timebase>%d</timebase><ntsc>%s</ntsc></rate>' % (TB, NTSC)


def first_line(out):
    """ffprobe 有時重複輸出（'24000/1001\\n\\n24000/1001'）：只取第一個非空行。"""
    return next((l.strip() for l in (out or '').splitlines() if l.strip()), '')


def probe(p, what):
    if not os.path.exists(p): import handoff_check; _c, _m, _f, _a = handoff_check.path_issue(p, None); sys.exit('%s\n→ %s' % (_m, _f))   # 白話原因（外接碟沒掛上／資料夾不見／檔案不見）同交棒檢查（2026-11-13）
    out = subprocess.run([FP, '-v', 'error'] + what + ['-of', 'csv=p=0', p], capture_output=True, encoding='utf-8', errors='replace').stdout
    return first_line(out)
def url(p): return 'file://localhost/' + quote(common.canon_media_path(p).replace(chr(92), '/').lstrip('/'), safe='/:')      # Mac 路徑本身以 / 開頭，不能變成 localhost//Users
@functools.lru_cache(None)
def dur_fr(p): return common.sec_to_frames(probe(p, ['-show_entries', 'format=duration']), FQ)
@functools.lru_cache(None)
def vid(f): return common.video_frames(os.path.join(media_dir, f), FQ, FP), FQ      # 影像軌自己有幾格（這份 XML 的入點都以序列格計）：只有碰到相機自動分檔的接點才會問（77-g2）


# 攝影機清單：key → (檔案, 偏移)
cams = {}
for g in common.cam_groups(common.get_path(spec, 'podcast', {})):      # 一台一軌：同一台拍多人（講話者2＋講話者3）不重複佔軌，key＝第一位講話者
    cams[g['key']] = (g['source'], g['offset_s'])
w = common.get_path(spec, 'podcast.wide')
if w and w.get('camera'): cams['wide'] = (w['camera'], float(w.get('offset_s', 0.0)))   # who104：wide.camera 空＝沒有全景
PC = common.get_path(spec, 'podcast', {})
DR = {k: common.cam_sync(common.get_path(spec, 'podcast', {}), v[0])[1] for k, v in cams.items()}      # 時鐘漂移率 ppm（2026-11-11；0＝跟以前一樣）
order = [k for k in dp['track_order'] if k in cams]
order += [k for k in cams if k not in order]      # 順序沒列到的機位放最上面，避免選中它的段落變黑畫面
ids, used = {}, set()


@functools.lru_cache(None)
def shape(path):
    """77-4：素材自己的 (寬, 高, 等比放進序列的 Scale%, 寬佔比, 高佔比)；寬高是顯示方向（手機直拍已轉正）。讀不到＝當作序列尺寸。
    尺寸和序列相同＝(序列寬, 序列高, 100, 1, 1)，輸出跟以前一字不差；長寬比不同＝等比縮到放得進畫面，其餘黑邊。"""
    v = common.video_shape(path, FP)
    if not v: return o['width'], o['height'], 100.0, 1.0, 1.0
    w_, h_, sar, rot = v
    if rot % 180 == 90: w_, h_, sar = h_, w_, 1 / sar
    s = min(o['width'] / (w_ * sar), o['height'] / h_)
    return w_, h_, round(s * 100, 2), w_ * sar * s / o['width'], h_ * s / o['height']


def cam_aud(path):      # 素材有音訊就宣告（gotcha：沒宣告會被當純影像，之後放不進聲音）；要不要放攝影機收音的片段由 camera_audio 決定
    ch = probe(path, ['-select_streams', 'a:0', '-show_entries', 'stream=channels'])
    return ('<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>%s</channelcount></audio>' % ch) if ch else ''


def tc_xml(path):      # 相機原生時間碼（W8／盤點 3.5：Sony 在 rtmd／M01.XML／nrtm，common.media_tc）→ <file><timecode>；Premiere 素材 in／out 仍是從檔頭算的幀，TC 只當素材的來源時間碼顯示／對照
    t = common.media_tc(path, FP)
    if not t: return ''
    ntsc = t['fps'] is not None and t['fps'].denominator == 1001 and round(t['fps']) == t['tb']
    df = ';' in t['tc']
    return ('<timecode><rate><timebase>%d</timebase><ntsc>%s</ntsc></rate><string>%s</string><frame>%d</frame><displayformat>%s</displayformat><source>source</source></timecode>'
            % (t['tb'], 'TRUE' if ntsc else 'FALSE', escape(t['tc']), t['frames'], 'DF' if df else 'NDF'))


def fileref(key, path, w_, h_):
    if key in used: return '<file id="%s"/>' % key
    used.add(key)
    return ('<file id="%s"><name>%s</name><pathurl>%s</pathurl>%s<duration>%d</duration>%s<media><video><samplecharacteristics>%s<width>%d</width><height>%d</height>'
            '</samplecharacteristics></video>%s</media></file>') % (key, escape(os.path.basename(path)), url(path), RATE, dur_fr(path), tc_xml(path), RATE, w_, h_, cam_aud(path))


def motion_scale(pct, fr=None):
    """pct＝Scale 百分比；fr＝機位構圖 (zoom,x,y)（frame120）：Scale 再乘 zoom，另加 Center（horiz 往右正、vert 往下正，占畫面寬高比例）"""
    ctr = ''
    if fr:
        pct = (pct or 100.0) * fr[0]
        ctr = '<parameter><parameterid>center</parameterid><name>Center</name><value><horiz>%.6f</horiz><vert>%.6f</vert></value></parameter>' % (fr[1], fr[2])
    return ('<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
            '<parameter><parameterid>scale</parameterid><name>Scale</name><valuemin>0</valuemin><valuemax>1000</valuemax><value>%g</value></parameter>%s</effect></filter>') % (pct, ctr)


start_s = float(cut.get('start_s', 0.0))
intro_fr, intro_xml = 0, ''
if dp.get('intro_file'):
    ip = dp['intro_file']; intro_fr = common.sec_to_frames(probe(ip, ['-show_entries', 'format=duration']), FQ)
    iw, ih = [int(x) for x in probe(ip, ['-select_streams', 'v:0', '-show_entries', 'stream=width,height']).split(',')]
    has_a = bool(probe(ip, ['-select_streams', 'a:0', '-show_entries', 'stream=codec_type'])) and dp.get('intro_with_audio', True)
    media = '<media><video><samplecharacteristics>%s<width>%d</width><height>%d</height></samplecharacteristics></video>' % (RATE, iw, ih)
    if has_a: media += '<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>2</channelcount></audio>'
    intro_file = '<file id="file-intro"><name>%s</name><pathurl>%s</pathurl>%s<duration>%d</duration>%s</media></file>' % (escape(os.path.basename(ip)), url(ip), RATE, intro_fr, media)
    vclip = ('<clipitem id="ci-intro-v"><name>%s</name><duration>%d</duration>%s<start>0</start><end>%d</end><in>0</in><out>%d</out>%s</clipitem>') % (escape(os.path.splitext(os.path.basename(ip))[0]), intro_fr, RATE, intro_fr, intro_fr, intro_file)
    intro_xml = vclip

tracks = {k: [] for k in order}; rec = intro_fr; n = 0
atr = {k: [] for k in order}
CVA = set(common.get_path(spec, 'podcast.cam_audio', []) or [])      # 拆出音軌的攝影機（2026-11-11 #23-4）：機內聲軌照放且啟用；沒拆＝跟以前一樣
cam_ch = {k: bool((dp.get('camera_audio') or cams[k][0] in CVA) and probe(os.path.join(media_dir, cams[k][0]), ['-select_streams', 'a:0', '-show_entries', 'stream=channels'])) for k in order}
for c in cut['clips']:
    rel = rec - intro_fr
    src_q0 = common.sec_q(c['src_s']) if c.get('src_s') is not None else common.sec_q(start_s) + common.frames_to_sec(rel, FQ)      # apply_cuts 後時間軸不連續，用每段的錄音機時間定位
    for k in order:
      for po, pn, cam, fix in common.lane_media(PC, cams[k][0], src_q0, int(c['frames']), FQ, lambda f: dur_fr(os.path.join(media_dir, f)) / FPS, vid, c.get('source')):   # who104 #8：續錄檔在同一條軌（停錄空檔＝gap）；fix＝分檔接點那段的入點格（77-g2）
        off, ppm = (cams[k][1], DR[k]) if cam == cams[k][0] else common.cam_sync(PC, cam); path = os.path.join(media_dir, cam); fid = 'file-' + k + ('' if cam == cams[k][0] else '-' + hashlib.md5(cam.encode('utf-8')).hexdigest()[:6])
        src_q = src_q0 + common.frames_to_sec(po, FQ)
        off = common.clip_off(off, ppm, src_q, pn, FQ)                             # 片段中點的偏移（時鐘漂移）
        a = common.sec_to_frames(src_q + common.sec_q(off), FQ) if fix is None else fix; b = a + pn; n += 1
        sk = max(0, -a); a += sk; s0 = rec + po + sk                                # in 點不可為負（Premiere 會重設成 0＝音畫錯位）：素材開頭之前的部分留空
        if sk: print(common.msg('ex.098') % (k, c['id'], min(sk, pn)))
        tl = max(0, b - dur_fr(path)); b -= tl; e0 = rec + po + pn - tl            # out 點不可超過素材結尾（2026-11-05：片尾段常超出 0.5～0.8 秒，Premiere 會補離線黑畫面）：超出的部分留空
        if tl and tl < pn: print(common.msg('ex.099') % (k, c['id'], tl))
        if s0 >= e0: continue
        enabled = (not dp['disable_unchosen']) or (cam == c['source'])
        _fr = common.cam_frame(PC, cam)                                          # frame120：機位構圖整條都套（不管選不選這台）
        cw, ch_, fit, kx, ky = shape(path)                                       # 77-4：尺寸不同的機位寫 Scale（以前 1080p 在 4K 時間軸只佔中間）
        zm = (c.get('scale') and cam == c['source']); resize = abs(fit - 100) > 0.01
        if _fr and resize: _fr = (_fr[0], _fr[1] * kx, _fr[2] * ky)              # 構圖位移是相對畫面內容，黑邊不算
        flt = motion_scale((float(c['scale']) if zm else 100.0) * (fit / 100.0 if resize else 1.0), _fr) if (zm or _fr or resize) else ''
        tracks[k].append('<clipitem id="ci-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s%s</clipitem>' % (
            n, escape(os.path.splitext(cam)[0]), 'TRUE' if enabled else 'FALSE', dur_fr(path), RATE, s0, e0, a, b, fileref(fid, path, cw, ch_), flt))
        if cam_ch[k]:
            atr[k].append('<clipitem id="cau-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out><file id="%s"/>'
                          '<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack></clipitem>' % (n, escape(os.path.splitext(cam)[0]), 'TRUE' if cam in CVA else 'FALSE', dur_fr(path), RATE, s0, e0, a, b, fid))
    rec += int(c['frames'])
total = rec
vt = ''.join('<track>%s%s</track>' % (intro_xml if i == 0 else '', ''.join(tracks[k])) for i, k in enumerate(order))
# B-roll 覆蓋軌（最上面）：overlays＝[{tl_s, dur_s, file, in_s}]，依序列尺寸自動縮放
ov_items, ov_n = '', 0
for ov in cut.get('overlays', []) or []:
    fp = ov['file']
    if not os.path.exists(fp): print(common.msg('ex.101'), fp); continue
    try: bw, bh = [int(x) for x in probe(fp, ['-select_streams', 'v:0', '-show_entries', 'stream=width,height']).split(',')[:2]]
    except Exception: bw, bh = o['width'], o['height']
    sc = round(min(o['width'] / bw, o['height'] / bh) * 100, 2)
    st_ = intro_fr + common.sec_to_frames(ov['tl_s'], FQ); L = common.sec_to_frames(ov['dur_s'], FQ); ain = common.sec_to_frames(ov.get('in_s', 0.0), FQ)
    if st_ >= total or L < 1: continue
    L = min(L, total - st_); ov_n += 1
    key = 'file-br-' + ''.join(ch if ch.isalnum() else '_' for ch in os.path.basename(fp))
    ov_items += '<clipitem id="ov-%d"><name>%s</name><enabled>TRUE</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s%s</clipitem>' % (
        ov_n, escape(os.path.splitext(os.path.basename(fp))[0]), dur_fr(fp), RATE, st_, st_ + L, ain, ain + L, fileref(key, fp, bw, bh), motion_scale(sc) if abs(sc - 100) > 0.01 else '')
if ov_items: vt += '<track>%s</track>' % ov_items

mix = common.main_audio(spec, PROJ); at = ''
if mix:
    md = dur_fr(mix); sr = probe(mix, ['-select_streams', 'a:0', '-show_entries', 'stream=sample_rate']) or '48000'
    pieces = cut.get('audio_pieces') or [{'src_s': start_s, 'frames': total - intro_fr}]          # apply_cuts 後主音訊分段放
    for ch in (1, 2):
        items = ''; pos = intro_fr
        for i, pc in enumerate(pieces):
            hs, sq = common.audio_head(pc['src_s'], int(pc['frames']), FQ); ain = common.sec_to_frames(sq, FQ); L = int(pc['frames']) - hs; pos += hs     # src_s<0：前面留空
            if L <= 0: continue
            f = ('<file id="file-mix"><name>%s</name><pathurl>%s</pathurl>%s<duration>%d</duration><media><audio><samplecharacteristics><depth>24</depth><samplerate>%s</samplerate></samplecharacteristics><channelcount>2</channelcount></audio></media></file>'
                 % (escape(os.path.basename(mix)), url(mix), RATE, md, sr)) if (ch == 1 and '<file id="file-mix"><name>' not in items) else '<file id="file-mix"/>'
            items += ('<clipitem id="ca-%d-%d"><name>%s</name><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s'
                      '<sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack></clipitem>') % (ch, i, escape(os.path.splitext(os.path.basename(mix))[0]), md, RATE, pos, pos + L, ain, ain + L, f, ch)
            pos += L
        at += '<track>%s</track>' % items
if dp.get('intro_file') and has_a:      # 片頭音訊放在 A3（不和主音訊重疊）
    at += ('<track><clipitem id="ca-intro"><name>%s</name><duration>%d</duration>%s<start>0</start><end>%d</end><in>0</in><out>%d</out><file id="file-intro"/>'
           '<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack></clipitem></track>') % (escape(os.path.splitext(os.path.basename(dp['intro_file']))[0]), intro_fr, RATE, intro_fr, intro_fr)
for k in order:
    if atr[k]: at += '<track>%s</track>' % ''.join(atr[k])
mk = ''
if dp.get('markers', True):
    mk = ''.join('<marker><name>%s</name><comment>%s</comment><in>%d</in><out>-1</out><pproColor>%d</pproColor></marker>' % (escape('[%s] %s' % (common.MARKER_COLORS[m['color']]['name'], common.MARKER_KIND_NAME.get(m['kind'], m['kind']))), escape(m['note']), intro_fr + common.sec_to_frames(m['t_s'], FQ), common.MARKER_COLORS[m['color']]['ppro'])
                 for m in common.apply_marker_state(PROJ, cut.get('markers', [])) if intro_fr + common.sec_to_frames(m['t_s'], FQ) < total)   # 顏色跟預覽頁一致；名稱前加顏色字，Premiere 沒吃到顏色時也看得出來
xml = ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE xmeml><xmeml version="4"><sequence id="seq-1"><name>%s</name><duration>%d</duration>%s%s<media><video><format><samplecharacteristics>%s'
       '<width>%d</width><height>%d</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>%s</video><audio>%s</audio></media></sequence></xmeml>') % (
    escape(dp['sequence_name']), total, RATE, mk, RATE, o['width'], o['height'], vt, at)
BR = [c['file'] for c in common.get_path(spec, 'podcast.cameras', []) or [] if isinstance(c, dict) and c.get('role') == 'broll' and c.get('file')]   # who104 #3：B-roll 素材（不上時間軸，放進 bin）
if BR:
    def _br_clip(k, f):
        fp = f if os.path.isabs(f) else os.path.join(media_dir, f); n = dur_fr(fp)
        return '<clip id="broll-%d"><name>%s</name><duration>%d</duration>%s<media><video><track><clipitem id="broll-ci-%d"><name>%s</name><duration>%d</duration>%s<in>0</in><out>%d</out>%s</clipitem></track></video></media></clip>' % (
            k, escape(os.path.basename(f)), n, RATE, k, escape(os.path.basename(f)), n, RATE, n, fileref('file-broll-%d' % k, fp, *shape(fp)[:2]))
    xml = xml.replace('</sequence></xmeml>', '</sequence><bin><name>B-roll</name><children>%s</children></bin></xmeml>' % ''.join(_br_clip(k + 1, f) for k, f in enumerate(BR)))
out = opt('--out', os.path.join(PROJ, 'exports', 'premiere_stack.xml')); os.makedirs(os.path.dirname(out), exist_ok=True)
open(out, 'w', encoding='utf-8').write(xml)
print(common.msg('ex.092'), out, '|', len(order), common.msg('ex.102'), len(cut['clips']), common.msg('ex.103') % (total / FPS, mk.count('<marker>'), sum(1 for c in cut['clips'] if c.get('scale')), ov_n))
