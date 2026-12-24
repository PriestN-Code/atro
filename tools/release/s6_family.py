#!/usr/bin/env python3
"""S6 無頭骨架：訪談 → 交給影片剪輯（建正片）→ 正片加字卡／音樂 → 回訪談改一刀 → 備份後重交 → 挑句建 Reel → 各自產 XML。
python3 -I tools/release/s6_family.py [--work 暫存夾] [--keep] [--json 結果檔]（其餘同 s1_pubcmp）
用 App 同一批入口：new_project.py --family-*、reel_edit.py、reel_xml.py、talk/manual_cuts.json＋apply_cuts.py（＝選字即剪做的事）。
畫面上的東西（確認框、離線／有新修改提示、監視器、字卡長相、聲音）這支驗不到。結束碼：0＝PASS、1＝FAIL。"""
import glob, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
from s1_pubcmp import ZONE, PROJ_NAME, Run, base_parser, find_alg, clone_project, check_xml, handoff_files, rj, wj

CARD = {'id': 'k1', 'start_s': 2.0, 'dur': 3.0, 'text': '回歸測試字卡', 'x': 1920.0, 'y': 1600.0, 'rot': 0, 'fx': {'in': 'fade', 'out': 'fade'},
        'style': {'font': '', 'size': 160.0, 'color': '#FFFFFF', 'bw': 6.0, 'bc': '#1A1A1A', 'box': False, 'shadow': 'soft'}}


def talk_s(P):
    o = rj(P, 'project.json')['output']
    return sum(c['frames'] for c in rj(P, 'speaker_switch', 'cutlist_final.json')['clips']) * o.get('fps_den', 1) / o['fps_num']


def story(C):
    return rj(C, '專案檔', 'story.json')


def count(C, name, key):
    f = os.path.join(C, '專案檔', name)
    return len(rj(f).get(key) or []) if os.path.isfile(f) else 0


def main():
    a = base_parser('S6 家族交棒').parse_args()
    R = Run(a, 's6'); env = R.env('s6', EDITDESK_ALG_BIN=find_alg(a.alg))
    core = lambda script, *x, **kw: R.core(ZONE, env, script, *x, **kw)
    cli = lambda P, *x, **kw: R.cli(ZONE, env, *x, '--project', P, **kw)
    try:
        P = os.path.join(R.work, 'proj', PROJ_NAME); C = os.path.join(P, '子專案', '正片')
        clone_project(a.fixture, P)
        for s in ('captions', 'switch', 'cleanup', 'cuts', 'apply_cuts', 'project'): R.step(ZONE, env, P, s)

        def edit(req, label):
            f = os.path.join(R.work, 'req.json'); wj(req, f)
            r = core('reel_edit.py', '--project', C, '--file', f, label=label)
            import json
            return json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1])

        # 1. 交出去
        cli(P, '--family-handoff', '--mode', 'new', label='交給影片剪輯')
        t0, c0 = talk_s(P), story(C)['total_s']
        R.check('建出正片，長度＝訪談剪輯結果', abs(t0 - c0) < 0.2, '訪談 %.2f s、正片 %.2f s、%d 段' % (t0, c0, len(story(C)['story'])))

        # 2. 正片加字卡、音樂、分軌開關
        tone = os.path.join(R.work, '測試音樂.wav')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=f=440:d=20:sample_rate=48000', tone], check=True)
        j = edit({'op': 'save', 'story': story(C)['story'], 'cards': [CARD]}, '正片:加字卡')
        R.check('正片加字卡存檔成功', j.get('ok') and count(C, 'cards.json', 'cards') == 1, j.get('errors') or '')
        j = edit({'op': 'music_add', 'file': tone}, '正片:加音樂')
        R.check('正片加音樂成功', j.get('ok') and count(C, 'music.json', 'music') == 1, j.get('errors') or '')
        spk = rj(P, 'project.json')['podcast']['speakers']
        j = edit({'op': 'settings', 'settings': {'tracks': {'main': {'mute': False, 'gain_db': -3}}}}, '正片:軌道設定')
        tracks0 = rj(C, '專案檔', 'settings.json').get('tracks')
        core('reel_xml.py', '--project', C, '--format', 'both', label='正片 XML（第一次）')
        check_xml(R, '正片（第一次）', handoff_files(C))
        has = lambda: all(os.path.basename(tone) in __import__('urllib.parse').parse.unquote(open(f, encoding='utf-8').read()) for f in handoff_files(C))
        R.check('正片 XML 帶著音樂', has())

        # 3. 回訪談剪一刀（錄音機秒；跟 App 選字即剪寫同一份檔）
        segs = [s for s in rj(P, 'talk', 'transcript_mix.json') if 60 <= s['s'] and s['e'] <= 200]
        i = next(i for i in range(len(segs) - 2) if 3 <= segs[i + 2]['e'] - segs[i]['s'] <= 8)
        ca, cb = segs[i]['s'], segs[i + 2]['e']
        wj([{'src_a': round(ca, 3), 'src_b': round(cb, 3), 'action': 'remove', 'source': 'manual', 'text': segs[i]['t'], 'exact': True}], P, 'talk', 'manual_cuts.json')
        core('apply_cuts.py', '--project', P, label='訪談:剪一刀 apply_cuts')
        core('caption_build.py', '--project', P, '--srt', '--timeline', label='訪談:字幕重產')
        t1 = talk_s(P)
        R.check('訪談真的變短', 1.0 < t0 - t1 <= cb - ca + 0.5, '剪 %.2f～%.2f（%.2f s）→ 訪談少 %.2f s' % (ca, cb, cb - ca, t0 - t1))
        info = cli(P, '--family-handoff', '--info', label='交棒確認框資料')
        tg = (info.get('targets') or [{}])[0]; redo = tg.get('redo') or {}
        R.check('訪談知道「交出去之後又改過」', info.get('changed'), 'changed=%s' % info.get('changed'))
        R.check('重交盤點列出字卡與音樂會清掉、軌道設定保留', redo.get('wipe', {}).get('cards') == 1 and redo.get('wipe', {}).get('music') == 1 and redo.get('keep', {}).get('tracks'), redo)
        again = cli(P, '--family-handoff', '--mode', 'auto', label='auto 再交（應擋下）', ok=False)
        R.check('已交出去時 auto 會擋下要使用者選', again.get('error'), (again.get('error') or '')[:60])

        # 4. 備份後重交
        cli(P, '--family-handoff', '--mode', 'replace', label='備份後重交')
        c1 = story(C)['total_s']
        R.check('正片跟著更新', abs(c1 - t1) < 0.2 and abs((c0 - c1) - (t0 - t1)) < 0.2, '正片 %.2f → %.2f s（訪談 %.2f → %.2f）' % (c0, c1, t0, t1))
        R.check('只有一個正片（沒有另開）', sorted(os.listdir(os.path.join(P, '子專案'))) == ['正片'], os.listdir(os.path.join(P, '子專案')))
        bk = sorted(glob.glob(os.path.join(glob.escape(C), '.autosave', '*_m')))
        R.check('重交前的字卡、音樂備份得回來', bk and all(os.path.isfile(os.path.join(bk[-1], '專案檔', n)) for n in ('story.json', 'cards.json', 'music.json')), bk and os.path.basename(bk[-1]))
        R.check('重交後軌道設定保留、字卡音樂清掉', rj(C, '專案檔', 'settings.json').get('tracks') == tracks0 and not count(C, 'cards.json', 'cards') and not count(C, 'music.json', 'music'))

        # 5. 挑句建 Reel
        a_, b_ = segs[i + 4]['s'], segs[i + 6]['e']
        picks = os.path.join(R.work, 'picks.json'); wj({'words': [[a_, b_, spk[0]['name']]]}, picks)
        res = cli(P, '--family-create', '--name', '金句', '--picks', picks, label='挑句建 Reel')
        D = res.get('project') or os.path.join(P, '子專案', '金句')
        o = rj(D, 'project.json')['output']; s = story(D)
        R.check('Reel 是 1080×1920、長度約等於挑的句子', (o['width'], o['height']) == (1080, 1920) and abs(s['total_s'] - (b_ - a_)) < 1.5, '%dx%d、%.2f s（挑 %.2f s）' % (o['width'], o['height'], s['total_s'], b_ - a_))

        # 6. 各自輸出
        import shutil
        for d in (P, C): shutil.rmtree(os.path.join(d, 'exports'), ignore_errors=True)
        R.step(ZONE, env, P, 'project', tag='改後:')
        core('reel_xml.py', '--project', C, '--format', 'both', label='正片 XML（重交後）')
        core('reel_xml.py', '--project', D, '--format', 'both', label='Reel XML')
        for tag, d in (('訪談（改後）', P), ('正片（重交後）', C), ('Reel', D)): check_xml(R, tag, handoff_files(d))
    except Exception as e:
        R.check('腳本跑完', False, str(e)[-2500:])
    sys.exit(R.finish())


if __name__ == '__main__':
    main()
