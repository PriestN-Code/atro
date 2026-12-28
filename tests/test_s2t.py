"""簡轉繁不再把對的字改錯（nx-79-s2t，2026-12-25）：整句看、只換字不換用語、已經是繁體的不再轉、每個字的時間不變、手動改過的不動。
python -I -X utf8 tests/test_s2t.py      （S2T_CORE＝別份 core：拿舊程式重現）
涵蓋：zh_tw.conv／convert_transcript（Whisper）／convert_keep_time（Qwen）／短片辨識（reel_asr）、字幕重產（caption_build）、章節用的 conv、opencc 沒裝。"""
import copy, json, os, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('S2T_CORE') or os.path.join(ROOT, 'core')
sys.path[:0] = [CORE, os.path.join(ROOT, 'tests')]
import test_proof as TP
TP.CORE = CORE
import zh_tw

# (原句, 要的結果)
NAMES = [('我去过西西里岛', '我去過西西里島'), ('墨索里尼是意大利人', '墨索里尼是義大利人'), ('科里昂家族很厉害', '科里昂家族很厲害'),
         ('政府批准了', '政府批准了'), ('不准进去', '不准進去'), ('这个表很不准', '這個表很不準'), ('我的标准', '我的標準'), ('鱼游来游去', '魚游來游去'), ('鱼游', '魚游'),
         ('台湾的台北', '臺灣的臺北'), ('里面很好', '裡面很好'), ('一公里', '一公里')]
WORDS = [('大家支持我', '大家支持我'), ('喉咙超干', '喉嚨超乾'), ('天气很干', '天氣很乾'), ('很干练', '很幹練'), ('树干和干部', '樹幹和幹部'), ('这个项目', '這個項目'), ('通过考试', '通過考試'),
         ('优化法律程序', '優化法律程序'), ('保持联系', '保持聯繫'), ('签合约', '簽合約'), ('请签名', '請簽名'), ('抽签的书签和标签', '抽籤的書籤和標籤'), ('很赞', '很讚'), ('点个赞', '點個讚'), ('称赞他', '稱讚他'),
         ('赞成和赞助', '贊成和贊助'), ('丈母娘和姑娘', '丈母娘和姑娘'), ('一只猫两只手', '一隻貓兩隻手'), ('只要我只有', '只要我只有'), ('头发发现', '頭髮發現'), ('软件', '軟體')]
TRAD = ['我去過西西里島那裡很漂亮', '墨索里尼和科里昂', '皇后在後面', '他們支持這個項目', '丈母娘說很讚', '這個軟體與專案', '老么', '我姓范，這是範圍', '松樹與鬆開']
# 詞庫自己挑錯的（九里、台湾台這兩個詞）與一對多補的幾種
ODD = [('第九里面', '第九裡面'), ('台湾台中', '臺灣臺中'), ('臺臺灣台北', '臺臺灣臺北'), ('阿里面试', '阿里面試'), ('公里面积', '公里面積'),
       ('比较干', '比較乾'), ('特别干', '特別乾'), ('别干了', '別幹了'), ('两万只鸟', '兩萬隻鳥'), ('标签上来说', '標籤上來說'), ('秘书签名', '秘書簽名'), ('会上签合约', '會上簽合約'), ('他中签了', '他中籤了'), ('三个只想睡', '三個只想睡')]
MIXED = [('這里', '這裡'), ('我們在里面', '我們在裡面'), ('然后我們', '然後我們'), ('這麼说什么', '這麼說什麼'), ('你看着辦', '你看著辦'), ('這裏爲什麼', '這裡為什麼')]


# 大陸寫法（辨識模型常這樣寫）→ 台灣寫法：譯名與地名、同音近音、台灣人不照大陸說法講的
TW = [('意大利的西西里岛', '義大利的西西里島'), ('网络很慢', '網路很慢'), ('我支持这个项目', '我支持這個項目'), ('这个软件和硬件', '這個軟體和硬體'), ('鼠标和打印机', '滑鼠和印表機'),
      ('去新西兰和老挝', '去紐西蘭和寮國'), ('开奔驰车', '開賓士車'), ('他开到奔驰了', '他開到賓士了'), ('想开个奔驰', '想開個賓士'), ('买了奔驰', '買了賓士'), ('插上U盘', '插上隨身碟'), ('克罗地亚', '克羅埃西亞'), ('硅谷的芯片', '矽谷的晶片'), ('意大利面', '義大利麵'), ('網絡上的意大利', '網路上的義大利')]
# 台灣人也這樣講＝照原話（列給作者看的那類）
SAID = [('支持这个项目', '支持這個項目'), ('通过程序优化', '通過程序優化'), ('联系我搜索信息', '聯繫我搜索信息'), ('这个视频的质量', '這個視頻的質量'), ('脚本和默认窗口', '腳本和默認窗口')]
# 不可以誤換（詞的一部分剛好長得像）
SAFE = [('老鼠标本', '老鼠標本'), ('体内存在', '體內存在'), ('国内存款', '國內存款'), ('世界面临', '世界面臨'), ('马儿奔驰', '馬兒奔馳'), ('开始奔驰', '開始奔馳'), ('打开到处奔驰', '打開到處奔馳'), ('我的士兵', '我的士兵'), ('他也门票没买', '他也門票沒買'),
        ('增加纳税', '增加納稅'), ('寶貝寧靜', '寶貝寧靜'), ('时光盘点', '時光盤點'), ('刺激光线', '刺激光線'), ('博客来书店', '博客來書店'), ('在路边停出租车位', '在路邊停出租車位'), ('简短信件', '簡短信件'), ('项链表面', '項鍊表面'), ('打印象分', '打印象分'),
        ('欧拉朱万', '歐拉朱萬'), ('界面活性剂', '界面活性劑'), ('赌博客', '賭博客'), ('把饭吃光盘子洗了', '把飯吃光盤子洗了'), ('人际网络和人脉网络', '人際網絡和人脈網絡'), ('上网络绎不绝', '上網絡繹不絕'),
        ('水晶体管理', '水晶體管理'), ('接纳米饭', '接納米飯'), ('手帕劳作', '手帕勞作'), ('边界面积', '邊界面積'), ('拍打印记', '拍打印記'), ('服务器械', '服務器械'), ('有几率先', '有幾率先')]


def toks(text, t0=0.0, n=1):                             # n 個字一個 token（Qwen＝一字一個、Whisper 中文多半也是）
    return [[round(t0 + .2 * i, 3), round(t0 + .2 * i + .18, 3), text[i * n:(i + 1) * n]] for i in range((len(text) + n - 1) // n)]


def seg(text, n=1, t0=0.0):
    w = toks(text, t0, n)
    return {'s': w[0][0], 'e': w[-1][1], 't': text, 'w': w}


class Conv(unittest.TestCase):
    def check(self, pairs):
        bad = [(a, zh_tw.conv(a), b) for a, b in pairs if zh_tw.conv(a) != b]
        self.assertEqual(bad, [])
    def test_names(self): self.check(NAMES)
    def test_words(self): self.check(WORDS)
    def test_traditional_untouched(self): self.check([(s, s) for s in TRAD])
    def test_mixed(self): self.check(MIXED)
    def test_odd(self): self.check(ODD)
    def test_tw_writing(self): self.check(TW)
    def test_as_said(self): self.check(SAID)
    def test_no_false_hit(self): self.check(SAFE)

    def test_tw_table(self):                                 # 表裡的鍵都是 OpenCC 用語字典有的詞；換完的字不會再被換
        d = os.path.join(ROOT, 'runtime', 'pylib', 'opencc', 'dictionary')
        var = dict(l.rstrip('\n').split('\t') for l in open(os.path.join(d, 'TWVariants.txt'), encoding='utf-8'))
        keys = {''.join(var.get(c, c) for c in l.split('\t')[0]) for l in open(os.path.join(d, 'TWPhrases.txt'), encoding='utf-8')}
        self.assertEqual([k for k in zh_tw.TW_WORDS if k not in keys], [])
        self.assertEqual([(k, v, zh_tw.conv(v)) for k, v in zh_tw.TW_WORDS.items() if zh_tw.conv(v) != v], [])

    def test_twice_same(self):
        for a, b in NAMES + WORDS + MIXED + ODD + TW + SAID + SAFE: self.assertEqual(zh_tw.conv(zh_tw.conv(a)), zh_tw.conv(a), a)

    def test_twice_same_dictionary(self):                    # 內附詞庫每一條詞：轉兩次跟轉一次一樣
        p = os.path.join(ROOT, 'runtime', 'pylib', 'opencc', 'dictionary', 'STPhrases.txt')
        keys = [l.split('\t')[0] for l in open(p, encoding='utf-8')][::7]
        bad = []
        for k in keys:
            a = zh_tw.conv(k)
            if zh_tw.conv(a) != a: bad.append((k, a, zh_tw.conv(a)))
        self.assertEqual(bad[:20], [])

    def test_phrase_mode(self):                              # 換用語模式留著（介面沒有選項），「支持」仍然不換成「支援」
        zh_tw.set_variant('繁體（台灣用語・換詞）')
        try: self.assertEqual(zh_tw.conv('软件支持这个项目'), '軟體支持這個專案')
        finally: zh_tw.set_variant('繁體（台灣用語）')
        self.assertEqual(zh_tw.conv('软件支持这个项目'), '軟體支持這個項目')

    def test_no_opencc(self):                                # opencc 沒裝：原樣回傳，「哦→喔」照舊
        old, mod = dict(zh_tw._cc), sys.modules.get('opencc')
        zh_tw._cc.clear(); sys.modules['opencc'] = None
        try:
            self.assertEqual(zh_tw.conv('软件里'), '软件里')
            r = zh_tw.convert_keep_time([seg('哦软件')]); self.assertEqual(r[0]['t'], '喔软件')
        finally:
            zh_tw._cc.clear(); zh_tw._cc.update(old)
            if mod is None: del sys.modules['opencc']
            else: sys.modules['opencc'] = mod


class Words(unittest.TestCase):
    """逐詞的入口：整句看，再放回每個詞；時間一個 bit 都不變"""
    SENT = ['我去过西西里岛', '政府批准了', '鱼游来游去', '很赞的丈母娘', '喉咙超干']
    WANT = ['我去過西西里島', '政府批准了', '魚游來游去', '很讚的丈母娘', '喉嚨超乾']

    def run_fn(self, fn, n):
        segs = [seg(s, n, 1.234567 + 7 * i) for i, s in enumerate(self.SENT)]; a = copy.deepcopy(segs)
        fn(segs)
        self.assertEqual([''.join(w[2] for w in g['w']) for g in segs], self.WANT)
        self.assertEqual([g['t'] for g in segs], self.WANT)
        self.assertEqual([[(repr(w[0]), repr(w[1])) for w in g['w']] for g in segs], [[(repr(w[0]), repr(w[1])) for w in g['w']] for g in a])
        b = copy.deepcopy(segs); fn(segs); self.assertEqual(segs, b)

    def test_whisper(self):
        for n in (1, 2, 3): self.run_fn(zh_tw.convert_transcript, n)

    def test_qwen(self):
        for n in (1, 2, 3): self.run_fn(zh_tw.convert_keep_time, n)

    def test_tw_writing_times(self):                         # 字數不變＝時間一個 bit 都不變；變多＝整段放第一個詞；變少＝被吃掉的詞時間併進前一個
        for fn in (zh_tw.convert_transcript, zh_tw.convert_keep_time):
            g = seg('意大利很美'); a = copy.deepcopy(g); fn([g])
            self.assertEqual([w[2] for w in g['w']], list('義大利很美')); self.assertEqual([w[:2] for w in g['w']], [w[:2] for w in a['w']])
            g = seg('去克罗地亚玩'); a = copy.deepcopy(g); fn([g]); self.assertEqual(g['t'], '去克羅埃西亞玩')
            self.assertEqual(''.join(w[2] for w in g['w']), '去克羅埃西亞玩'); self.assertEqual((g['w'][0][:2], g['w'][-1][:2]), (a['w'][0][:2], a['w'][-1][:2]))
            self.assertTrue(all(w[2] and w[0] < w[1] for w in g['w'])); self.assertTrue(all(x[1] <= y[0] for x, y in zip(g['w'], g['w'][1:])))
            g = seg('航天飞机起飞'); a = copy.deepcopy(g); fn([g]); self.assertEqual([w[2] for w in g['w']], ['太', '空', '梭', '起', '飛'])
            self.assertEqual(g['w'][2][:2], [a['w'][2][0], a['w'][3][1]])                  # 「機」的時間併進「梭」
            self.assertEqual([w[:2] for w in g['w'][3:]], [w[:2] for w in a['w'][4:]])
            b = copy.deepcopy(g); fn([g]); self.assertEqual(g, b)                           # 跑兩次一樣

    def test_tw_writing_kept(self):                          # 併詞後手動改過的記號跟著走；碰到手改字的詞不換
        g = seg('航天飞机很高'); g['kept'] = [[5, '高']]; zh_tw.convert_transcript([g]); self.assertEqual((g['t'], g['kept']), ('太空梭很高', [[4, '高']]))
        g = seg('意大利很美'); g['kept'] = [[0, '意']]; zh_tw.convert_transcript([g]); self.assertEqual(g['t'], '意大利很美')
        g = seg('克罗地亚很美'); g['kept'] = [[1, '罗']]; zh_tw.convert_transcript([g]); self.assertEqual(g['t'], '克罗地亞很美')

    def test_whisper_spaces(self):                           # Whisper 自帶前置空白、英文不動
        g = {'t': '用 Final Cut 剪里面', 'w': [[0, 1, '用'], [1, 2, ' Final'], [2, 3, ' Cut'], [3, 4, '剪'], [4, 5, '里'], [5, 6, '面']]}
        zh_tw.convert_transcript([g]); self.assertEqual([w[2] for w in g['w']], ['用', ' Final', ' Cut', '剪', '裡', '面'])

    def test_kept(self):                                     # 手動改過的詞原樣
        g = seg('我去过西西里岛'); g['kept'] = [[5, '里'], [2, '过']]
        zh_tw.convert_transcript([g]); self.assertEqual(''.join(w[2] for w in g['w']), '我去过西西里島'); self.assertEqual(g['t'], '我去过西西里島')

    def test_reel(self):                                     # 短片辨識用同一支整句轉
        src = open(os.path.join(CORE, 'reel_asr.py'), encoding='utf-8').read()
        self.assertTrue("zh_tw.conv(t)] for p, q, t" not in src and 'zh_tw.convert_transcript(' in src, '短片辨識還在逐詞各自轉')


class Captions(unittest.TestCase):
    """字幕重產（caption_build）：逐詞不再各自轉"""
    def setUp(self): self.d = os.path.join(tempfile.mkdtemp(prefix='s2t_'), 'p')
    def tearDown(self): shutil.rmtree(os.path.dirname(self.d), ignore_errors=True)

    def build(self, sents):
        TP.make_proj(self.d, [('小安' if i % 2 == 0 else '阿哲', s) for i, s in enumerate(sents)], captions={'s2t': True}); TP.build(self.d)
        return ['' .join(b.splitlines()[2:]) for b in TP.srt_blocks(os.path.join(self.d, 'captions', 'captions.srt'))[1]]

    def test_traditional(self):                              # 逐字稿已經是繁體（辨識完整句轉過）：字幕照它寫
        s = ['我去過西西里島。', '政府批准了。', '魚游來游去。', '墨索里尼和科里昂。', '大家支持我。']
        self.assertEqual(self.build(s), [x[:-1] for x in s])

    def test_simplified(self):                               # 舊逐字稿／不轉換的簡體：整句看著轉
        self.assertEqual(self.build(['我去过西西里岛。', '政府批准了。', '鱼游来游去。', '很赞的丈母娘。']), ['我去過西西里島', '政府批准了', '魚游來游去', '很讚的丈母娘'])

    def test_twice_and_files(self):                          # 重產兩次一樣；逐字稿檔一個 byte 都沒動
        a = self.build(['我去过西西里岛。', '政府批准了。'])
        p = os.path.join(self.d, 'talk', 'transcript_小安.json'); raw = open(p, 'rb').read()
        srt = open(os.path.join(self.d, 'captions', 'captions.srt'), 'rb').read(); cues = open(os.path.join(self.d, 'captions', 'captions_cues.json'), 'rb').read()
        TP.build(self.d)
        self.assertEqual(open(os.path.join(self.d, 'captions', 'captions.srt'), 'rb').read(), srt)
        self.assertEqual(open(os.path.join(self.d, 'captions', 'captions_cues.json'), 'rb').read(), cues)
        self.assertEqual(open(p, 'rb').read(), raw); self.assertTrue(a)

    def test_mainland_words(self):
        self.assertEqual(self.build(['意大利的西西里岛。', '网络很慢。', '我支持这个项目。', '航天飞机起飞。']), ['義大利的西西里島', '網路很慢', '我支持這個項目', '航天飛機起飛'])
        g = json.load(open(os.path.join(self.d, 'talk', 'transcript_小安.json'), encoding='utf-8'))
        wk = [w for c in json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8')) for w in c['wk']]
        self.assertEqual(len(wk), sum(len(x['w']) for who in ('小安', '阿哲') for x in json.load(open(os.path.join(self.d, 'talk', 'transcript_%s.json' % who), encoding='utf-8'))))

    def test_times_same_as_transcript(self):
        self.build(['我去过西西里岛。'])
        g = json.load(open(os.path.join(self.d, 'talk', 'transcript_小安.json'), encoding='utf-8'))[0]
        wk = [w for c in json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8')) for w in c['wk']]
        self.assertEqual([(w[0], w[1]) for w in wk], [(w[0], w[1]) for w in g['w']][:len(wk)])


if __name__ == '__main__': unittest.main()
