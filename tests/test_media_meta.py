# -*- coding: utf-8 -*-
"""圖片／影音中繼資料（作者、版權、機身／鏡頭序號、GPS）不得進公開樹與安裝檔。
2026-12-26：Windows 沒有 exiftool，匯出只警告就放行，-81 安裝檔的 app.asar 帶了作者名與相機序號。匯出改用自己的清法，兩支閘門直接掃成品。
python3 -I -X utf8 tests/test_media_meta.py（只在私有倉庫跑；測試資料都是假的）"""
import hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, unittest, zlib
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, 'tools', 'public_export')
PRIV = os.path.isfile(os.path.join(TOOL, 'names.json'))
if PRIV: sys.path.insert(0, TOOL); import export  # noqa: E401,E402
WHO = 'Test Person'; SER = '9988776655'


def tiff(tags, gps=False, le=True):
    """tags＝{編號: ASCII 值}；0xA4xx／0x927C 放 ExifIFD。"""
    e = '<' if le else '>'
    def ifd(items, at):                                             # items＝[(tag, type, count, bytes)]
        body, extra, off = b'', b'', at + 2 + 12 * len(items) + 4
        for t, ty, n, v in sorted(items):
            if len(v) <= 4: f = v.ljust(4, b'\0')
            else: f = struct.pack(e + 'I', off + len(extra)); extra += v
            body += struct.pack(e + 'HHI', t, ty, n) + f
        return struct.pack(e + 'H', len(items)) + body + b'\0\0\0\0' + extra
    asc = lambda d: [(t, 2, len(v) + 1, v.encode() + b'\0') for t, v in d.items()]
    top = {t: v for t, v in tags.items() if t < 0x9000}; sub = {t: v for t, v in tags.items() if t >= 0x9000}
    items = asc(top); n = len(items) + bool(sub) + gps
    base = 8 + 2 + 12 * n + 4 + sum(len(v) for _, _, _, v in items if len(v) > 4)
    tail = b''
    if sub: items.append((0x8769, 4, 1, struct.pack(e + 'I', base))); tail += ifd(asc(sub), base)
    if gps: items.append((0x8825, 4, 1, struct.pack(e + 'I', base + len(tail)))); tail += ifd([(0, 1, 4, b'\2\3\0\0'), (1, 2, 2, b'N\0')], base + len(tail))
    return (b'II*\0' if le else b'MM\0*') + struct.pack(e + 'I', 8) + ifd(items, 8) + tail


XMP = lambda inner: ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description %s</rdf:RDF></x:xmpmeta>' % inner).encode()
XMP_WHO = XMP('rdf:about=""><dc:creator><rdf:Seq><rdf:li>%s</rdf:li></rdf:Seq></dc:creator></rdf:Description>' % WHO)
XMP_OK = XMP('rdf:about="" xmp:CreatorTool="Tool 1"><exif:UserComment>Screenshot</exif:UserComment><dc:creator><rdf:Seq/></dc:creator></rdf:Description>')
IPTC = lambda t, v: b'Photoshop 3.0\0' + b'8BIM\x04\x04\0\0' + struct.pack('>I', 5 + len(v)) + b'\x1c\x02' + bytes([t]) + struct.pack('>H', len(v)) + v.encode()
SCAN = b'\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00' + b'\x12\xff\x00\x34\xff\xd0\x56' + b'\xff\xd9'   # 有跳脫位元組與 RST 的假掃描資料
seg = lambda m, d: b'\xff' + bytes([m]) + struct.pack('>H', len(d) + 2) + d
def jpg(*app, tail=b''): return b'\xff\xd8' + seg(0xE0, b'JFIF\0\1\1\0\0H\0H\0\0') + b''.join(app) + seg(0xDB, b'\0' * 65) + SCAN + tail
exif = lambda t: seg(0xE1, b'Exif\0\0' + t)
chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
IDAT = chunk(b'IDAT', zlib.compress(b'\0\xff\0\0'))
def png(*ch): return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)) + b''.join(ch) + IDAT + chunk(b'IEND', b'')
def riff(kind, *ch): b = kind + b''.join(t + struct.pack('<I', len(d)) + d + b'\0' * (len(d) & 1) for t, d in ch); return b'RIFF' + struct.pack('<I', len(b)) + b
box = lambda t, *d: struct.pack('>I', 8 + sum(map(len, d))) + t + b''.join(d)
FTYP = box(b'ftyp', b'isom\0\0\0\0isom')
ilst = lambda t, v: box(b'moov', box(b'udta', box(b'meta', b'\0\0\0\0', box(b'ilst', box(t, box(b'data', b'\0\0\0\1\0\0\0\0', v.encode()))))))
def mdta(k, v): return box(b'moov', box(b'meta', box(b'keys', b'\0\0\0\0\0\0\0\1', box(b'mdta', k.encode())), box(b'ilst', box(b'\0\0\0\1', box(b'data', b'\0\0\0\1\0\0\0\0', v.encode())))))
def id3(t, v): f = t + struct.pack('>I', len(v) + 1) + b'\0\0' + b'\3' + v.encode(); n = len(f); return b'ID3\3\0\0' + bytes([0, 0, n >> 7, n & 127]) + f + b'\xff\xfb\x90\0'

BAD = {                                                             # 每一種都要抓到
    'artist.jpg': jpg(exif(tiff({0x013B: WHO}))), 'artist_be.jpg': jpg(exif(tiff({0x013B: WHO}, le=False))),
    'copyright.jpg': jpg(exif(tiff({0x8298: WHO}))), 'owner.jpg': jpg(exif(tiff({0xA430: WHO}))),
    'body_serial.jpg': jpg(exif(tiff({0xA431: SER}))), 'lens_serial.jpg': jpg(exif(tiff({0xA435: SER}))), 'gps.jpg': jpg(exif(tiff({}, gps=True))),
    'xmp.jpg': jpg(seg(0xE1, b'http://ns.adobe.com/xap/1.0/\0' + XMP_WHO)), 'xmp_attr.jpg': jpg(seg(0xE1, b'http://ns.adobe.com/xap/1.0/\0' + XMP('aux:SerialNumber="%s"/>' % SER))),
    'iptc.jpg': jpg(seg(0xED, IPTC(80, WHO))), 'iptc_c.jpg': jpg(seg(0xED, IPTC(116, WHO))),
    'exif.png': png(chunk(b'eXIf', tiff({0x013B: WHO}))), 'text.png': png(chunk(b'tEXt', b'Author\0' + WHO.encode())), 'ztxt.png': png(chunk(b'zTXt', b'Copyright\0\0' + zlib.compress(WHO.encode()))),
    'xmpz.png': png(chunk(b'iTXt', b'XML:com.adobe.xmp\0\1\0\0\0' + zlib.compress(XMP_WHO))),
    'im_raw.png': png(chunk(b'zTXt', b'Raw profile type exif\0\0' + zlib.compress(b'\nexif\n   99\n' + (b'Exif\0\0' + tiff({0x013B: WHO})).hex().encode()))),
    'exif.webp': riff(b'WEBP', (b'EXIF', tiff({0xA431: SER}))), 'xmp.webp': riff(b'WEBP', (b'XMP ', XMP_WHO)),
    'info.wav': riff(b'WAVE', (b'fmt ', b'\1\0\1\0' + b'\0' * 12), (b'LIST', b'INFOIART' + struct.pack('<I', 12) + WHO.encode() + b'\0')), 'bext.wav': riff(b'WAVE', (b'bext', b'\0' * 256 + WHO.encode().ljust(346, b'\0'))),
    'art.m4a': FTYP + ilst(b'\xa9ART', WHO), 'gps.mov': FTYP + box(b'moov', box(b'udta', box(b'\xa9xyz', b'\0\x12\x15\xc7+25.0330+121.5654/'))), 'author.mov': FTYP + mdta('com.apple.quicktime.author', WHO),
    'loc.mov': FTYP + mdta('com.apple.quicktime.location.ISO6709', '+25.0+121.5/'), 'uuid.mp4': FTYP + box(b'uuid', b'\0' * 16, XMP_WHO), 'art.mp3': id3(b'TPE1', WHO),
    'photo.heic': box(b'ftyp', b'heic\0\0\0\0mif1') + box(b'mdat', b'\0\0\0\6Exif\0\0' + tiff({0x013B: WHO})), 'raw.tif': tiff({0x013B: WHO}),
    'icon.ico': b'\0\0\1\0\1\0' + b'\0' * 16 + png(chunk(b'tEXt', b'Author\0' + WHO.encode())), 'renamed.dat': jpg(exif(tiff({0x013B: WHO}))),
}
GOOD = {                                                            # 只有技術資料：不能誤擋
    'size.jpg': jpg(exif(tiff({0x0131: 'Tool 1'}))), 'xmp_ok.jpg': jpg(seg(0xE1, b'http://ns.adobe.com/xap/1.0/\0' + XMP_OK)), 'blank.jpg': jpg(exif(tiff({0x013B: '   ', 0x8298: ''}))),
    'soft.png': png(chunk(b'tEXt', b'Software\0matplotlib'), chunk(b'pHYs', b'\0\0\0\1\0\0\0\1\1')), 'plain.wav': riff(b'WAVE', (b'fmt ', b'\1\0\1\0' + b'\0' * 12), (b'LIST', b'INFOISFT' + struct.pack('<I', 4) + b'Lavf')),
    'plain.mp4': FTYP + ilst(b'\xa9too', 'Lavf'), 'words.txt': b'Author: ' + WHO.encode(), 'code.js': b'const a = "dc:creator"',
}
BROKEN = {'cut.jpg': b'\xff\xd8\xff\xe1', 'not.jpg': b'hello world', 'cut.png': png()[:30], 'x.mkv': b'\x1aE\xdf\xa3' + b'\0' * 30}   # 看不懂＝不能當作乾淨


@unittest.skipUnless(PRIV, '公開樹沒有匯出工具')
class Meta(unittest.TestCase):
    def test_bad_good_broken(self):
        for n, d in BAD.items():
            with self.subTest(n): self.assertTrue(export.media_meta(n, d), n)
        for n, d in GOOD.items():
            with self.subTest(n): self.assertEqual(export.media_meta(n, d), [], n)
        for n, d in BROKEN.items():
            with self.subTest(n): self.assertTrue(export.media_meta(n, d), n)

    def test_strip(self):
        for n in [n for n in BAD if n.endswith(('.jpg', '.png'))]:
            with self.subTest(n):
                c = export.strip_media(BAD[n]); self.assertEqual(export.media_meta(n, c), []); self.assertNotIn(WHO.encode(), c); self.assertEqual(export.strip_media(c), c)
        j = BAD['artist.jpg']; self.assertTrue(export.strip_media(j).endswith(seg(0xDB, b'\0' * 65) + SCAN))      # 影像資料一個位元組都沒動
        self.assertTrue(export.strip_media(jpg(tail=b'after' + WHO.encode())).endswith(b'\xff\xd9'))                   # 結尾後面夾帶的也清掉
        adobe = seg(0xEE, b'Adobe\0d\0\0\0\0\1'); self.assertIn(adobe, export.strip_media(jpg(adobe)))                 # 影響顏色解讀的留著
        cicp = chunk(b'cICP', b'\1\r\0\1'); self.assertIn(cicp, export.strip_media(png(cicp)))
        self.assertIn(IDAT, export.strip_media(BAD['exif.png']))
        self.assertIsNone(export.strip_media(BAD['art.m4a']))                                                           # 不會清的格式要講，不能裝作清過

    def test_repo_media_clean(self):
        """私有倉庫裡會進公開樹的圖片／影音本身就要乾淨（打包工具不一定走匯出）。"""
        man = json.load(open(os.path.join(TOOL, 'manifest.json'), encoding='utf-8')); keep, _ = export.select_files(ROOT, man)
        for f in keep:
            d = open(os.path.join(ROOT, f), 'rb').read()
            if not export.is_text(f, d): self.assertEqual(export.media_ok(f, d, man), [], f)


@unittest.skipUnless(PRIV and shutil.which('git'), '公開樹沒有匯出工具')
class Export(unittest.TestCase):
    def run_export(self, files, allow=()):
        t = tempfile.mkdtemp(prefix='mm_'); self.addCleanup(shutil.rmtree, t, True); src, dest = os.path.join(t, 'src'), os.path.join(t, 'out')
        for f, d in files.items(): p = os.path.join(src, f); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(d)
        man = json.load(open(os.path.join(TOOL, 'manifest.json'), encoding='utf-8'))
        man['exclude'] = []; man['include_only'] = []; man['rewrite'] = {'strip_metadata_ext': man['rewrite']['strip_metadata_ext']}; man['scan']['media_allow'] = list(allow)
        mf = os.path.join(t, 'manifest.json'); json.dump(man, open(mf, 'w', encoding='utf-8'))
        for c in (['init', '-q'], ['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', 'commit', '-qm', 'x']): subprocess.run(['git'] + c, cwd=src, check=True, capture_output=True)
        b = os.path.join(t, 'bin'); os.makedirs(b); g = shutil.which('git')                                              # PATH 裡只有 git：跟沒裝 exiftool 的 Windows 一樣
        env = dict(os.environ, PATH=b if os.name != 'nt' else os.path.dirname(g) + ';' + os.path.join(os.environ['SystemRoot'], 'System32'))
        if os.name != 'nt': os.symlink(g, os.path.join(b, 'git'))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(TOOL, 'export.py'), '--manifest', mf, '--src', src, '--dest', dest, '--report', os.path.join(t, 'r.md'), '--no-commit'], env=env, capture_output=True)
        rep = open(os.path.join(t, 'r.md'), encoding='utf-8').read() if os.path.exists(os.path.join(t, 'r.md')) else ''
        return r.returncode, lambda f: open(os.path.join(dest, f), 'rb').read(), rep + r.stderr.decode('utf-8', 'replace')

    def test_cleans_without_exiftool(self):
        rc, out, rep = self.run_export({'a/p.jpg': BAD['artist.jpg'], 'a/q.png': BAD['xmpz.png']}); self.assertEqual(rc, 0, rep)
        for f in ('a/p.jpg', 'a/q.png'): self.assertNotIn(WHO.encode(), out(f)); self.assertEqual(export.media_meta(f, out(f)), [])

    def test_uncleanable_is_leak(self):
        for f in ('v.m4a', 'v.mov'):
            rc, _, rep = self.run_export({f: BAD['art.m4a']}); self.assertEqual(rc, 2, rep); self.assertIn(f, rep)
        rc, _, rep = self.run_export({'v.mp4': GOOD['plain.mp4']}); self.assertEqual(rc, 2, rep)                         # 沒有作者也一樣停：清不了就不能說清過
        rc, _, rep = self.run_export({'v.jpg': BROKEN['cut.jpg']}); self.assertEqual(rc, 2, rep)

    def test_report_is_masked(self):
        rc, _, rep = self.run_export({'desktop/build/licenses/p.jpg': BAD['body_serial.jpg'], 'a/x.dat': b'MZ\0\0' + W('C:/Users/you know who/src/a') + b'\0\0', 'a/t.txt': b'test.person' + b'@corp-mail.org'}); self.assertEqual(rc, 2, rep)
        for x in (SER, 'you know who', 'test.person'): self.assertNotIn(x, rep)
        for x in ('p.jpg', 'SerialNumber=99…55', 'C:/Users/' + 'yo…ho/src/a', 'a/t.txt:1'): self.assertIn(x, rep)

    def test_binary_paths_are_leaks(self):
        rc, _, rep = self.run_export({'a/x.dat': b'MZ\0\0' + PATHS['w.dll'] + b'\0\0'}); self.assertEqual(rc, 2, rep); self.assertIn('使用者目錄', rep)

    def test_not_in_strip_list_still_scanned(self):
        rc, _, rep = self.run_export({'desktop/build/licenses/x/p.jpg': BAD['artist.jpg']}); self.assertEqual(rc, 2, rep)
        ok = {'path': '**/x/p.jpg', 'sha256': hashlib.sha256(BAD['artist.jpg']).hexdigest(), 'why': '上游作者'}
        rc, _, rep = self.run_export({'desktop/build/licenses/x/p.jpg': BAD['artist.jpg']}, [ok]); self.assertEqual(rc, 0, rep)      # 逐檔核對過的第三方檔
        rc, _, rep = self.run_export({'desktop/build/licenses/x/p.jpg': BAD['copyright.jpg']}, [ok]); self.assertEqual(rc, 2, rep)   # 同路徑換了內容就不算


W = lambda s: s.encode('utf-16-le')
PATHS = {                                                           # 使用者目錄與暫存路徑：單位元組、UTF-16LE 都要抓
    'w.dll': W('mpv --config C:/Users/you/AppData/Local/Temp/job/scratchpad/x'), 'b.dll': b'C:\\Users\\you\\src\\a.c', 'esc.dll': b'C:\\\\Users\\\\you\\\\a.c',
    'cjk.dll': W('D:\\Users\\王小明\\a'), 'odd.dll': b'\1' + W('/Users/you/a'), 'temp.dll': W('\\AppData\\Local\\Temp\\a'), 'sp.dll': W('/scratchpad/m'), 'home.dll': b' /home/you/build/a.c', 'msys.dll': W('C:\\msys64\\home\\you\\m'), 'ghome.dll': b'-L/usr/local/x/home/you/lib',
}


@unittest.skipUnless(PRIV, '公開樹沒有匯出工具')
class Paths(unittest.TestCase):
    MAN = {'scan': {'path_allow': [{'files': ['x/lib/a.dll'], 'starts': ['C:/Users/you/src/'], 'why': '上游建置機'}, {'files': ['x/t.js'], 'exact': ['/Users/me/a'], 'why': '範例'}]}}
    def test_found(self):
        for n, d in PATHS.items():
            with self.subTest(n): self.assertTrue(export.path_leaks(n, b'MZ\0\0' + d + b'\0\0', {'scan': {}}), n)
        for n, d in {'ok.dll': b'MZ\0\0Users guide C:\\Users\\%s \\Users\\\0 AppData only, HOME=scratchpad here https://x.org/home/page', 'w.dll': b'MZ\0\0' + W('Users Folder'), 'a.txt': b'C:\\Users\\you\\a'}.items():
            with self.subTest(n): self.assertEqual(export.path_leaks(n, d, {'scan': {}}), [], n)
        self.assertTrue(export.path_leaks('a.js', b'// C:\\Users\\you\\a', {'scan': {}}, text=True))                      # 安裝檔裡的自家文字檔
        self.assertEqual(export.path_leaks('a.dll', b'\0' + PATHS['w.dll'], {'scan': {}}), ['C:/Users/you/AppData/Local/Temp/job/scratchpad/x'])

    def test_allow_is_file_and_string(self):
        d = b'MZ\0\0' + PATHS['b.dll'] + b'\0'; f = lambda n, x, **k: export.path_leaks(n, x, self.MAN, **k)
        self.assertEqual(f('x/lib/a.dll', d), [])
        self.assertTrue(f('x/lib/b.dll', d))                                                                             # 別的檔不算
        self.assertEqual(f('x/lib/a.dll', d + b'C:\\Users\\you\\Desktop\\a\0'), ['C:/Users/you/Desktop/a'])       # 同帳號的別條路徑也不算
        self.assertEqual(f('x/lib/a.dll', d + b'C:\\Users\\zz\\a\0'), ['C:/Users/zz/a'])
        self.assertEqual(f('x/t.js', b"'/Users/me/a'", text=True), []); self.assertTrue(f('x/t.js', b"'/Users/me/ab'", text=True))   # 範例文字要整串一樣

    def test_manifest_list(self):
        man = json.load(open(os.path.join(TOOL, 'manifest.json'), encoding='utf-8')); own = re.compile(r'libmpv-2\.dll|/mpv\.exe|mpvhost|atro-alg|deep-filter|/ff(mpeg|probe)\.exe')
        for a in man['scan']['path_allow']:
            self.assertTrue(a['why'])
            for f in a['files']:
                self.assertFalse('*' in f or own.search(f), f)
                if f.startswith(('resources/workspace/', 'resources/app.asar/')): self.assertNotIn('starts', a, f)      # 自家檔只准整串列
            for x in a.get('starts', []): self.assertTrue(x.count('/') >= 3 or a['files'] == ['resources/bundle/python/python312.dll'], x)                 # 只寫到帳號名＝太寬

    def test_own_text_in_repo(self):
        """改了會進安裝檔的介面檔、測試檔，新的路徑字樣在這裡就看得到，不用等到打包。"""
        man = json.load(open(os.path.join(TOOL, 'manifest.json'), encoding='utf-8')); keep, _ = export.select_files(ROOT, man)
        for f in keep:
            to = 'resources/app.asar/' + f[8:] if re.match(r'desktop/(?!build/|native/|scripts/|README)', f) else 'resources/workspace/' + f if re.match(r'(core|modules|locales|plugin_sdk)/', f) else None
            if to: self.assertEqual([x for x in export.path_leaks(to, open(os.path.join(ROOT, f), 'rb').read(), man, text=True) if x != 'C:/Users/you'], [], f)   # 這串匯出時會換成 you


def asar(files):
    tree, data = {'files': {}}, b''
    for f, d in files.items():
        n = tree; *ds, last = f.split('/')
        for x in ds: n = n['files'].setdefault(x, {'files': {}})
        n['files'][last] = {'size': len(d), 'offset': str(len(data))}; data += d
    h = json.dumps(tree).encode(); pad = (4 - len(h) % 4) % 4
    return struct.pack('<IIII', 4, len(h) + pad + 8, len(h) + pad + 4, len(h)) + h + b'\0' * pad + data


@unittest.skipUnless(PRIV, '閘門要 names.json')
class Gate(unittest.TestCase):
    def gate(self, kind, files, inner, key='中繼資料'):
        t = tempfile.mkdtemp(prefix='k2m_'); self.addCleanup(shutil.rmtree, t, True)
        res = os.path.join(t, 'resources') if kind == 'win' else os.path.join(t, 'Atro.app', 'Contents', 'Resources')
        os.makedirs(os.path.join(res, 'workspace', 'core')); open(os.path.join(res, 'app.asar'), 'wb').write(asar(inner))
        for f, d in files.items(): p = os.path.join(res, f); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(d)
        cmd = [sys.executable, '-X', 'utf8', os.path.join(ROOT, 'tools', 'release', 'k2_check_win.py'), t] if kind == 'win' else ['bash', os.path.join(ROOT, 'tools', 'release', 'k2_check.sh'), os.path.join(t, 'Atro.app')]
        r = subprocess.run(cmd, capture_output=True); o = r.stdout.decode('utf-8', 'replace')
        self.assertIn('[3]', o, o + r.stderr.decode('utf-8', 'replace'))
        return [l for l in o.split('\n') if key in l], r.returncode

    def shown(self, kind):
        """失敗訊息會貼進報告與對話：看得出是哪個檔、哪個欄位、哪條路徑，但不印完整姓名、序號、帳號、信箱。"""
        files = {'mon_vsync/x.dll': b'MZ\0\0' + W('C:/Users/you know who/AppData/Local/Temp/a') + b'\0\0', 'workspace/core/a.py': b'# who' + b'@corp-mail.org ask test.person' + b'@corp-mail.org'}
        o = '\n'.join(self.gate(kind, files, {'reel/a.jpg': BAD['artist.jpg'], 'reel/b.jpg': BAD['body_serial.jpg']}, '✗')[0])
        for x in (WHO, SER, 'you know who', 'test.person'): self.assertNotIn(x, o)
        for x in ('reel/a.jpg', 'Artist=', 'SerialNumber=99…55', 'core/a.py:1'): self.assertIn(x, o)
        if kind == 'win': self.assertIn('mon_vsync/x.dll', o); self.assertIn('C:/Users/' + 'yo…ho/AppData/Local/Temp', o)

    def test_shown_win(self): self.shown('win')
    @unittest.skipUnless(sys.platform == 'darwin', '只在 Mac')
    def test_shown_mac(self): self.shown('mac')

    def check(self, kind):
        bad = '✗' ; ok = {'reel/a.jpg': GOOD['size.jpg']}
        l, _ = self.gate(kind, {'bundle/x/p.png': GOOD['soft.png']}, ok); self.assertTrue(l and not any(bad in x for x in l), l)
        for files, inner, where in (({}, {'reel/fx.jpg': BAD['body_serial.jpg']}, 'reel/fx.jpg'), ({'workspace/core/t.png': BAD['text.png']}, ok, 'core/t.png'),
                                    ({'bundle/python/Lib/site-packages/lib/s.wav': BAD['info.wav']}, ok, 's.wav'), ({}, {'node_modules/m/i.jpg': BAD['xmp.jpg']}, 'node_modules/m/i.jpg'), ({'workspace/core/c.jpg': BROKEN['cut.jpg']}, ok, 'c.jpg')):
            l, rc = self.gate(kind, files, inner); self.assertTrue(any(bad in x and where in x for x in l), (where, l)); self.assertNotEqual(rc, 0)

    def test_win(self): self.check('win')
    def test_win_paths(self):
        for n in PATHS:
            t, rc = self.gate('win', {'mon_vsync/' + n: b'MZ\0\0' + PATHS[n] + b'\0\0'}, {}, '使用者目錄'); self.assertTrue(any('✗' in x and n in x for x in t), (n, t)); self.assertNotEqual(rc, 0)
    @unittest.skipUnless(sys.platform == 'darwin', '只在 Mac')
    def test_mac(self): self.check('mac')


if __name__ == '__main__': unittest.main(verbosity=2)
