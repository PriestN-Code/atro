#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""字卡英文字型（cardb1）＋日文字體（jpfonts）：從 Google Fonts 官方倉庫的固定版本下載 9＋6 個 OFL 1.1 字型檔與各家授權檔，逐檔核 sha256，放進 runtime/fonts/。
清單登錄在 core/fonts.json。這 9 個檔（共約 1 MB）有進 git；這支用來重抓或在另一台電腦補檔。原檔照收、不子集化（有保留名稱的字型改過就不能用原名）。
執行：python3 -I desktop/scripts/fetch_card_fonts.py [--check]（--check 只比對現有檔案、不下載）"""
import hashlib, os, subprocess, sys, tempfile

COMMIT = '659809eda7ec80537c26fcc286990c183a71dab0'
BASE = 'https://raw.githubusercontent.com/google/fonts/%s/ofl/' % COMMIT
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FONTS = os.path.join(ROOT, 'runtime', 'fonts')
# (runtime/fonts 子資料夾, 官方路徑, sha256, 授權資料夾名)
FILES = [
    ('instrument-serif', 'instrumentserif/InstrumentSerif-Regular.ttf', '498efd461f6ddfcb7a111bf9a565709d2085d48201d501ead960d93e84ffbb88'),
    ('instrument-serif-italic', 'instrumentserif/InstrumentSerif-Italic.ttf', '08939b8bdf534afec24ae0ef5e03f948940cd9a8fe08e7fecbad040e62327385'),
    ('caveat', 'caveat/Caveat[wght].ttf', '0bdb6b660482d31531b3945849fba5916b3ef8695da7024a9e6b9ee3c4157988'),
    ('mrs-saint-delafield', 'mrssaintdelafield/MrsSaintDelafield-Regular.ttf', '67a7abc298ce9d368b2c00fcbff52ec54be948889b8a59032ae80ca3322e5b34'),
    ('dm-mono', 'dmmono/DMMono-Regular.ttf', '55b4c98f123daebb3ed27947ba47b2af00554fc6284d639a540bcef5e6258ad2'),
    ('dm-mono-medium', 'dmmono/DMMono-Medium.ttf', 'fd327daf461db87b44a87def475d251bf03b997f7c07d9680592d75dbbfaad0b'),
    ('barlow-condensed-light', 'barlowcondensed/BarlowCondensed-Light.ttf', '2c37e1e6b5feb71d38a42e6180d2e2f4ca1aad22cfecbd017430f3863deba67d'),
    ('barlow-condensed-medium', 'barlowcondensed/BarlowCondensed-Medium.ttf', '262bd143292ce479ee0cd09a42b47ab173fca8e9c6eb5ed0b5c8a845bc371d17'),
    ('barlow-condensed-semibold', 'barlowcondensed/BarlowCondensed-SemiBold.ttf', '7b619d14bc2327509a9ef32b0890f709626f7ecc9ff61191c2a4314c5499d2d9'),
    # 日文字體（2026-12-04 jpfonts）：6 款 SIL OFL 1.1，同一個固定 commit（共約 24 MB，有進 git）
    ('zen-kaku-gothic-new-bold', 'zenkakugothicnew/ZenKakuGothicNew-Bold.ttf', '0081cedabc4921982fcd061f845a005664ac7fb642af2dd34b4007bc63ccd235'),
    ('mplus-rounded-1c-bold', 'mplusrounded1c/MPLUSRounded1c-Bold.ttf', 'c698330e24aadd0da80cab1f321eee9c052d41b66ef84e7e5379e81fb084a890'),
    ('kaisei-decol-bold', 'kaiseidecol/KaiseiDecol-Bold.ttf', '0e3a6da5145fdbba32cfb1c806812d95457506e1698f5d61e8f834fb847f0d6f'),
    ('klee-one-semibold', 'kleeone/KleeOne-SemiBold.ttf', 'b031ec426c23ca1143ef1f7d58bee7a79efe119ed654152f121c922202b303fd'),
    ('dela-gothic-one', 'delagothicone/DelaGothicOne-Regular.ttf', '4ff87a0965f1b0505e5a2c58424bc6ad3cff27e56a82f21c2fc9d6b0e3857ee2'),
    ('dotgothic16', 'dotgothic16/DotGothic16-Regular.ttf', '3ad9af88726d42b40f7f365f0dcac785af73cf20ea6f1d5b44e57cc21150b8f1'),
]
LICENSES = [
    ('英文_InstrumentSerif', 'instrumentserif/OFL.txt', '129ed7618959716959f2941fdd5b49e0ad6e6c1d78726761786a00253d865521'),
    ('英文_Caveat', 'caveat/OFL.txt', '1f9d81d094273d82f3898a1ee8b598a717d050ecbf5ff7bede105b704880157b'),
    ('英文_MrsSaintDelafield', 'mrssaintdelafield/OFL.txt', 'f354ef1e7256644b320c5e1d9a07a819c2e2b930166003c96680894f9fba81be'),
    ('英文_DMMono', 'dmmono/OFL.txt', '2bada5ea45c3c63b7f1ea1f88ce9672c9e4f0c42b2c3b7378949084fe55a3066'),
    ('英文_BarlowCondensed', 'barlowcondensed/OFL.txt', '186d750eb496a4c17a76385f82be6aea2ac1cf2de074a811d63786cf374ea73f'),
    ('日文_ZenKakuGothicNew', 'zenkakugothicnew/OFL.txt', '0fac78a235c98d640cb06332eb5362c211d86fa03c011df438c35005d22ad2c7'),
    ('日文_KaiseiDecol', 'kaiseidecol/OFL.txt', '6c5445d4febbf6d84025b874a85c51e7e4bfa7495279eccdb4c317a6de857b46'),
    ('日文_KleeOne', 'kleeone/OFL.txt', 'e376b0df8e8a2345a9533db6f0a5333a1107975569ad9d1973a7ee557161ca38'),
    ('日文_DelaGothicOne', 'delagothicone/OFL.txt', 'c0014792d4f4abc0508c295b277f2b17ae44465c8dc88d12af9cea48279b5fda'),
    ('日文_DotGothic16', 'dotgothic16/OFL.txt', 'b6630c61ea078cacd7fabe37d14ffe557a0b45b06683374a9aa9e24262993e33'),
]
# M PLUS Rounded 1c：官方目錄沒附 OFL.txt。用字型檔 name ID 0 的版權行＋SIL OFL 1.1 標準全文（取 Klee One 的 OFL.txt、只換第一行）補成。
MPLUS_LIC = ('日文_MPlusRounded1c', 'Copyright 2016 The Rounded M+ Project Authors.', '38a1af1431673a61c71f56c585c150687f7c16c64091540a9debd08e582f61c1')


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def want(path, src, digest, check):
    if os.path.isfile(path) and sha(path) == digest: print('ok   ', os.path.relpath(path, ROOT)); return True
    if check: print('缺／不符', os.path.relpath(path, ROOT)); return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        t = os.path.join(d, 'f')
        r = subprocess.run(['curl', '-sSfL', '--retry', '3', '-o', t, BASE + src.replace('[', '%5B').replace(']', '%5D')])
        if r.returncode or sha(t) != digest: print('失敗 ', src, '（下載失敗或雜湊不符）'); return False
        with open(t, 'rb') as a, open(path, 'wb') as b: b.write(a.read())
    print('下載 ', os.path.relpath(path, ROOT)); return True


def mplus_license(check):
    d, line, digest = MPLUS_LIC; path = os.path.join(FONTS, 'licenses', d, 'OFL.txt')
    if os.path.isfile(path) and sha(path) == digest: print('ok   ', os.path.relpath(path, ROOT)); return True
    if check: print('缺／不符', os.path.relpath(path, ROOT)); return False
    with tempfile.TemporaryDirectory() as t:
        src = os.path.join(t, 'klee')
        if not want(src, 'kleeone/OFL.txt', dict((x[0], x[2]) for x in LICENSES)['日文_KleeOne'], False): return False
        body = open(src, encoding='utf-8', newline='').read().split('\n', 1)[1]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f: f.write(line + '\n' + body)
    if sha(path) != digest: print('失敗 ', d, '（雜湊不符）'); return False
    print('產生 ', os.path.relpath(path, ROOT)); return True


def main(argv):
    check = '--check' in argv
    ok = [want(os.path.join(FONTS, d, os.path.basename(src)), src, h, check) for d, src, h in FILES]
    ok += [want(os.path.join(FONTS, 'licenses', d, 'OFL.txt'), src, h, check) for d, src, h in LICENSES]
    ok.append(mplus_license(check))
    return 0 if all(ok) else 1


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
