# -*- coding: utf-8 -*-
"""人臉人物分群回歸（IG-01 修正後多人素材變 0 人）：不需真素材、不下載模型，直接餵假的小群給 face_detect.build_people。
鎖住：①全是弱群（多人、小臉、3/4 側臉）→ 人數 ≥ 實際人數、絕不 0；②小臉（眼距<2%）不判姿勢；③yaw 0.5 以內算正面；
④單人低頭模糊群（弱）併進同一人、不另開人物；⑤雜物過濾不把人物濾光。執行：App 的 venv python：python -I -X utf8 tests/test_face_nozero.py"""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import numpy as np  # noqa: E402
import face_detect as fd  # noqa: E402

FRONT = [0.45, 0.40, 0.55, 0.40, 0.50, 0.46, 0.46, 0.52, 0.54, 0.52]      # 眼距 0.10、鼻在眼嘴間約 0.5、yaw 0
def lm(yaw=0.0, eye=0.10, r=0.5):
    cx, ey = 0.5, 0.40; my = ey + 0.12
    return [cx - eye / 2, ey, cx + eye / 2, ey, cx + yaw * eye, ey + r * (my - ey), cx - eye * 0.4, my, cx + eye * 0.4, my]


def basis(i, n=8):
    v = np.zeros(n, np.float32); v[i] = 1.0; return v


def mix(a, b, s):
    """跟 a 的餘弦相似度＝s 的單位向量（b 要與 a 垂直）。"""
    return (s * a + np.sqrt(1 - s * s) * b).astype(np.float32)


def media(groups, still=False):
    """groups＝[(emb, n, score, lm)] → 一支素材的快取項（faces＋lcs）。"""
    faces, lcs = [], []
    for emb, n, score, l in groups:
        idx = []
        for _ in range(n):
            idx.append(len(faces)); faces.append({'t': float(len(faces)), 'box': [0.4, 0.3, 0.6, 0.6], 'score': score, 'lm': l})
        lcs.append({'emb': [float(x) for x in emb], 'n': n, 'q': 0.1, 'members': idx, 'crop': ''})
    return {'faces': faces, 'lcs': lcs, 'still': still}


def people(cache):
    with tempfile.TemporaryDirectory() as td:
        out, _ = fd.build_people(np, td, cache, list(cache))
    return out


class Pose(unittest.TestCase):
    def test_yaw_and_small_face(self):
        self.assertTrue(fd._pose_ok(lm(yaw=0.45)))                          # 3/4 側臉對談
        self.assertFalse(fd._pose_ok(lm(yaw=0.6)))
        self.assertTrue(fd._pose_ok(lm(yaw=1.2, eye=0.011)))                # 廣角小臉：特徵點不可信，不判弱
        self.assertFalse(fd._pose_ok(lm(yaw=1.2, eye=0.03)))
        self.assertFalse(fd._pose_ok(lm(r=0.2)))                            # 低頭／仰頭仍判弱


class NoZero(unittest.TestCase):
    def test_all_weak_multi_person(self):
        # 男、女、第三人，三機位；全部側臉（yaw 0.8）或小臉分數低 → 全弱，仍要 3 人
        c = {'a': media([(basis(0), 20, 0.9, lm(yaw=0.8))]),
             'b': media([(basis(1), 20, 0.9, lm(yaw=0.8))]),
             'c': media([(basis(2), 20, 0.7, lm(yaw=0.0))])}
        self.assertTrue(all(fd._weak_lc(c, m, c[m]['lcs'][0]) for m in c))
        self.assertEqual(len(people(c)), 3)

    def test_all_weak_same_person_merges(self):
        c = {'a': media([(basis(0), 20, 0.9, lm(yaw=0.8))]), 'b': media([(mix(basis(0), basis(1), 0.8), 20, 0.9, lm(yaw=0.8))])}
        self.assertEqual(len(people(c)), 1)

    def test_tiny_single_group_not_zero(self):
        # 只有一個 n=2 的弱群（原本會被雜物過濾濾掉）→ 仍留 1 人
        self.assertEqual(len(people({'a': media([(basis(0), 2, 0.6, lm(yaw=0.8))])})), 1)

    def test_strong_present_weak_orphan_still_dropped(self):
        # 有強群時，不相似的弱小群（凳子）不開新人物
        c = {'a': media([(basis(0), 10, 0.95, lm())]), 'b': media([(basis(5), 4, 0.6, lm(yaw=0.8))])}
        self.assertEqual(len(people(c)), 1)


class Blurry(unittest.TestCase):
    def test_low_head_blurry_group_merges(self):
        base = basis(0)
        c = {'a': media([(base, 10, 0.92, lm())]), 'b': media([(mix(base, basis(1), 0.30), 4, 0.78, lm(r=0.2))])}      # 弱群、相似度 0.30（< SAME_SIM 0.363、≥ WEAK_SIM 0.25）
        p = people(c)
        self.assertEqual(len(p), 1); self.assertEqual(p[0]['n'], 14)

    def test_score_boundary_not_knife_edge(self):
        # 分數 0.80／0.81 的群（示範短片低頭群 0.803）一律當弱
        for s in (0.80, 0.81, 0.82):
            c = {'a': media([(basis(0), 10, 0.92, lm())]), 'b': media([(mix(basis(0), basis(1), 0.30), 4, s, lm())])}
            self.assertEqual(len(people(c)), 1, s)


if __name__ == '__main__':
    unittest.main(verbosity=2)
