"""exp12（輸出介面第 1～2 期）：單一參數表 core/export_presets.json、多平台共同安全框（Python＝監視器）、長度兩階、輸出視窗兩條路徑。
python -I -X utf8 tests/test_export_exp12.py"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))


def src(*p): return open(os.path.join(ROOT, *p), encoding='utf-8').read()


PRE = json.loads(src('core', 'export_presets.json'))


class Table(unittest.TestCase):
    def test_table_shape(self):
        for k in PRE['reel'] + PRE['talk']:
            t = PRE['targets'][k]
            self.assertTrue(t['name'] and t['source'] and t['upload_url'].startswith('https://'), k)
            self.assertIn('limits', t)
        for k in PRE['reel']: self.assertTrue({'safe', 'under', 'video', 'audio'} <= set(PRE['targets'][k]), k)
        self.assertEqual(PRE['reel'], ['ig', 'tiktok', 'shorts', 'fb'])     # 決定 5：第 2 期＝三個＋Facebook Reels
        self.assertEqual(PRE['talk'], ['youtube'])

    def test_python_reads_table(self):
        import reel_text, reel_data
        self.assertEqual(tuple(reel_text.PLATFORMS), tuple(PRE['reel']))
        self.assertEqual(reel_data.EXPORT_PRESETS, tuple(PRE['reel']))
        self.assertEqual(reel_text.ZONES['tiktok'], PRE['targets']['tiktok']['safe'])
        self.assertEqual(reel_text.UNDER['ig'], PRE['targets']['ig']['under'])
        self.assertEqual(json.loads(src('desktop', 'plugin_params.json'))['lists']['export.presets'], PRE['reel'])

    def test_no_copies_elsewhere(self):
        """平台安全框、字幕帶、長度數字只在參數表（掃 core／desktop 的程式，不含 node_modules 與測試）。"""
        pats = [re.compile(r"""top['"]?\s*:\s*(250|210)\s*,\s*['"]?bot['"]?\s*:\s*(1250|1440)"""),
                re.compile(r"""['"]?cy['"]?\s*:\s*(1340|1490)\b"""),
                re.compile(r"""\(\s*['"](IG Reels|TikTok|YouTube Shorts)['"]\s*,\s*\d+"""),
                re.compile(r"""reel_under""")]
        bad = []
        for f in glob.glob(os.path.join(ROOT, 'core', '*.py')) + glob.glob(os.path.join(ROOT, 'core', '*.json')) + glob.glob(os.path.join(ROOT, 'desktop', '*.js')) + glob.glob(os.path.join(ROOT, 'desktop', '*.html')) + glob.glob(os.path.join(ROOT, 'desktop', 'reel', '*.js')) + glob.glob(os.path.join(ROOT, 'desktop', 'plugins', '*', '*.py')):
            if f.endswith('export_presets.json'): continue
            s = open(f, encoding='utf-8', errors='replace').read()
            for p in pats:
                m = p.search(s)
                if m: bad.append('%s：%s' % (os.path.relpath(f, ROOT), m.group(0)))
        self.assertEqual(bad, [])


class Zone(unittest.TestCase):
    def test_common_zone(self):
        import reel_text as T
        z = T.zone_rect('ig+tiktok'); a, b = T.ZONES['ig'], T.ZONES['tiktok']
        self.assertEqual(z, {'top': max(a['top'], b['top']), 'bot': min(a['bot'], b['bot']), 'l': max(a['l'], b['l']), 'r': min(a['r'], b['r']), 'rc': min(a['rc'], b['rc']), 'rcTop': min(a['rcTop'], b['rcTop'])})
        self.assertEqual(T.zone_rect('ig'), T.ZONES['ig'])
        u = T.under_band('ig+tiktok'); self.assertLessEqual(u['bot'], min(T.UNDER['ig']['bot'], T.UNDER['tiktok']['bot'])); self.assertTrue(u['top'] <= u['cy'] <= u['bot'])
        self.assertEqual(T.zone_key({'export': {'preset': 'tiktok'}}), 'tiktok')
        self.assertEqual(T.zone_key({'export': {'preset': 'ig', 'platforms': ['tiktok', 'ig']}}), 'ig+tiktok')

    def test_caption_fits_every_platform(self):
        """一支通用：IG＋TikTok 勾在一起時，「安全框下方」字幕在兩個平台都不被帳號列與右側按鈕蓋到。"""
        import reel_text as T
        st = {'export': {'preset': 'ig', 'platforms': ['ig', 'tiktok']}}
        for pos in ('under', 'bottom'):
            L = T.layout('一支影片同時上 IG 和 TikTok 的字幕測試', {'preset': 'clean', 'pos': pos}, T.zone_key(st))
            x0, y0, x1, y1 = L['box']
            for k in ('ig', 'tiktok'):
                Z, U = T.ZONES[k], T.UNDER[k]
                self.assertLessEqual(y1, U['bot'] + 0.5, (pos, k)); self.assertGreaterEqual(y0, Z['top'], (pos, k)); self.assertGreaterEqual(x0, Z['l'], (pos, k))
                if y1 > Z['rcTop']: self.assertLessEqual(x1, Z['rc'] + 0.5, (pos, k))

    def test_monitor_same_algorithm(self):
        """監視器的 capZone／capUnder（monitor.js）＝reel_text.zone_rect／under_band。"""
        import reel_text as T
        m = src('desktop', 'reel', 'monitor.js')
        self.assertNotIn('CAP_ZONE', m)
        body = '\n'.join(l for l in m.splitlines() if re.match(r'\s*const (CAP_FALLBACK|capTg|capKs|capZone|capUnder|capZoneKey) =', l))
        js = 'const LAND=false,M={store:{data:{presets:%s}}};\n%s\nconst out={};for(const k of ["ig","ig+tiktok","tiktok+shorts+fb","ig+tiktok+shorts+fb"])out[k]=[capZone(k),capUnder(k)];out.key=capZoneKey({export:{preset:"ig",platforms:["fb","tiktok"]}});console.log(JSON.stringify(out));' % (json.dumps(PRE), body)
        r = subprocess.run(['node', '-e', js], capture_output=True, text=True, encoding='utf-8'); self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout)
        for k in ('ig', 'ig+tiktok', 'tiktok+shorts+fb', 'ig+tiktok+shorts+fb'):
            self.assertEqual(o[k][0], T.zone_rect(k), k); self.assertEqual(o[k][1], T.under_band(k), k)
        self.assertEqual(o['key'], T.zone_key({'export': {'preset': 'ig', 'platforms': ['fb', 'tiktok']}}))


class Settings(unittest.TestCase):
    def test_platforms_clean(self):
        import reel_data
        w = []; e = reel_data.clean_settings({'export': {'platforms': ['fb', 'ig', 'x']}}, w)['export']
        self.assertEqual(e['platforms'], ['ig', 'fb']); self.assertEqual(e['preset'], 'ig')
        e = reel_data.clean_settings({'export': {'preset': 'shorts'}})['export']
        self.assertNotIn('platforms', e)                                  # 舊專案沒有欄位＝不多寫（位元組不變）
        w = []; e = reel_data.clean_settings({'export': {'preset': 'tiktok', 'platforms': []}}, w)['export']
        self.assertEqual(e['platforms'], ['tiktok']); self.assertTrue(w)

    def test_length_two_tiers(self):
        import reel_text as T
        self.assertEqual(T.length_checks(100, ['ig']), [])
        self.assertEqual(T.length_checks(200, ['ig']), [('ig', 'rec', PRE['targets']['ig']['limits']['rec_s'])])
        self.assertEqual(T.length_checks(1300, ['ig']), [('ig', 'max', PRE['targets']['ig']['limits']['max_s'])])
        self.assertEqual(T.length_checks(200, ['shorts']), [('shorts', 'max', 180)])
        self.assertEqual(T.mbps_for(['ig'], 30), 8); self.assertEqual(T.mbps_for(['ig', 'tiktok'], 60), 12)


class Window(unittest.TestCase):
    """C／D／E 段：輸出視窗兩條路徑、平台搬進輸出視窗、輸出後動作（靜態檢查；實機見 EDITDESK_EXPORTTEST）。"""
    def test_two_paths(self):
        h = src('desktop', 'export.html')
        self.assertNotIn('id="runAll"', h); self.assertNotIn('async function runAll', h)        # 拿掉「全部輸出」
        self.assertIn("role: 'tablist'", h); self.assertIn("'tab-' + v", h)
        self.assertIn("INFO.layout === 'reel' ? 'pub' : 'nle'", h)                               # 短片預設發佈、訪談預設交棒
        self.assertIn("localStorage.setItem(tabKey(), v)", h)                                    # 每專案記住
        self.assertIn("(tb === 'pub') === PUBK(it)", h)

    def test_platform_in_export_window(self):
        h = src('desktop', 'export.html'); m = src('desktop', 'main.js'); ins = src('desktop', 'reel', 'inspector.js')
        self.assertIn("call('export_platforms'", h); self.assertIn('INFO.presets', h)
        self.assertNotIn("segH('splat'", ins); self.assertIn('data-k="go-export"', ins); self.assertNotIn('segWire(refs.splat', ins)
        self.assertIn("REEL.store.setSettings(", m)                                             # 短片頁開著＝走它的 store（監視器字幕位置跟著變）
        self.assertNotIn("'IG Reels'", h)                                                       # 名稱來自參數表

    def test_after_actions(self):
        h = src('desktop', 'export.html'); m = src('desktop', 'main.js')
        for c in ('export_file_drag', 'export_file_share', 'export_file_play', 'export_upload'): self.assertIn(c, h)
        self.assertIn("draggable: 'true'", h)
        self.assertIn('startDrag', m); self.assertIn('ShareMenu', m); self.assertIn('Set-Clipboard -LiteralPath', m)
        self.assertIn("t.upload_url", m); self.assertIn('exportFileOk', m)                      # 上傳頁只開參數表的網址；檔案只收輸出資料夾裡的

    def test_strings_three_langs(self):
        zh = json.loads(src('locales', 'zh-TW.json')); en = json.loads(src('locales', 'en.json')); ja = json.loads(src('locales', 'ja.json'))
        h = src('desktop', 'export.html')
        used = set(re.findall(r"pt\('(\w+)'", h))
        self.assertTrue(used)
        for k in used:
            for d in (zh, en, ja): self.assertIn('export.pub.' + k, d, k)


class Talk(unittest.TestCase):
    """F 段：訪談 YouTube 預設＋響度（aud3）。"""
    def test_youtube_table(self):
        import common
        y = common.talk_youtube(1920, 1080, 30); self.assertEqual(y['bitrate'], '8 Mbps'); self.assertTrue(y['codec'].startswith('H.264'))
        self.assertEqual(common.talk_youtube(1920, 1080, 59.94)['bitrate'], '12 Mbps')
        self.assertEqual(common.talk_youtube(3840, 2160, 24)['bitrate'], '%d Mbps' % PRE['targets']['youtube']['video']['mbps_by_h']['2160']['30'])
        self.assertEqual(common.talk_youtube(1080, 1920, 30)['bitrate'], '8 Mbps')               # 直式：看短邊

    def test_platform_default_keeps_old_projects(self):
        """fix52 R1：沒有 export.platform 的舊專案＝custom（-51 行為：燒字幕、原碼率規則）；只有新專案樣板或使用者明選才是 youtube。"""
        import common
        self.assertEqual(common.talk_platform({}), 'custom')
        self.assertEqual(common.talk_platform({'export': {}}), 'custom')
        self.assertEqual(common.talk_platform({'export': {'codec': 'ProRes 422（MOV）'}}), 'custom')
        self.assertEqual(common.talk_platform({'export': {'codec': 'ProRes 422（MOV）', 'platform': 'youtube'}}), 'youtube')
        self.assertEqual(common.talk_platform({'export': {'platform': 'bogus'}}), 'custom')
        self.assertEqual(json.loads(src('core', 'project_template_talk.json'))['export']['platform'], 'youtube')   # 新建訪談專案預設 YouTube

    def test_old_project_export_args_same_as_51(self):
        """舊專案（無 export.platform）：export_mp4 不套 talk_youtube、不走 SIDE_SRT（字幕照燒）。"""
        import common
        spec = {'export': {'codec': 'H.264（MP4）', 'quality': '高品質', 'audio': 'AAC 320k'}}
        ex = {'codec': 'H.264（MP4）', 'quality': '高品質', 'audio': 'AAC 320k', 'bitrate': '自動（依畫質）'}; ex.update(spec['export'])
        P = common.talk_platform(spec)
        if P == 'youtube': ex.update(common.talk_youtube(3840, 2160, 30))
        self.assertEqual(P, 'custom'); self.assertEqual(ex['bitrate'], '自動（依畫質）')
        self.assertFalse(P == 'youtube' and True)                                     # SIDE_SRT 條件不成立＝照燒字幕
        for sp in ({}, {'export': {}}): self.assertEqual(common.talk_platform(sp), 'custom')

    def test_template_param_appended(self):
        T = json.loads(src('core', 'logic_template.json')); m = next(x for x in T['modules'] if x['id'] == 'deliver.export')
        self.assertEqual([p['path'] for p in m['params']], ['export.codec', 'export.bitrate', 'export.quality', 'export.audio', 'export.platform'])   # 加在最後：舊專案 p0～p3 不位移

    def test_export_mp4_uses_preset(self):
        s = src('core', 'export_mp4.py')
        self.assertIn('common.talk_platform(spec)', s); self.assertIn('common.talk_youtube(', s)
        self.assertIn("SIDE_SRT = PLATFORM == 'youtube'", s); self.assertIn('reel_audio.bus_on(spec)', s)

    def test_export_info_pub(self):
        fx = os.path.join(ROOT, 'tests', 'fixtures', '空白專案')
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'export_info.py'), '--project', fx, '--layout', 'talk'], capture_output=True, text=True, encoding='utf-8')
        d = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn(d['pub']['platform'], ('youtube', 'custom')); self.assertIn('bus_on', d['pub']); self.assertIn('bitrate', d['pub']['youtube'])
        self.assertEqual(d['presets']['talk'], ['youtube'])


if __name__ == '__main__': unittest.main()
