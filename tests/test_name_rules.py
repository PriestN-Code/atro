"""stop91：檔名關鍵字規則表測試（純 Python，不用 ffmpeg／素材；core/common.py 的 NAME_RULES／name_hit／export_kind）。
python -I -X utf8 tests/test_name_rules.py

每條規則各列 10 個「該中」與 10 個「不該中」的檔名（含 flow90 報告實測的誤判：cam_right／night／Hugh、Microphone／Headphone／SoundDevices／iPad、A001_4K／finalist）。
規則改動前後都要跑；新增關鍵字就在對應表加例子。"""
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C

# 規則 → (該中, 不該中)
TABLE = {
    'wide': (
        ['wide.mp4', 'Wide_1.mp4', 'A7S_wide.mov', 'cam_wide.MP4', '全景.mp4', '全景機位.mov', '廣角.mp4', 'interview wide shot.mov', 'WIDE-A001.mp4', 'wideshot.mov'],
        ['cam_right.mp4', 'night.mp4', 'Hugh_close.mov', 'GH5_0001.mp4', 'A7S_close.mov', 'A7SIII_C0001.mp4', 'highlight.mov', 'widescreen_title.mov', 'rightcam.mp4', 'C0001.mp4'],
    ),
    'aux': (   # 非麥克風的軌（Rodecaster 的 USB／藍牙／音效板…）；名稱裡有 mic 這類字＝是麥克風（白名單）
        ['USB 1.wav', 'USB_Chat.wav', 'Bluetooth.wav', 'Phone 1.wav', 'Phone.wav', 'Sound_Pad_1.wav', 'Pad 3.wav', 'Aux.wav', 'Music_bed.wav', 'SFX-01.wav'],
        ['Microphone 1.wav', 'SoundDevices_001.wav', 'iPad.wav', 'Headphone.wav', 'Headphones_mix_L.wav', 'USB_Mic_1.wav', 'Mic 1.wav', 'Lav_A.wav', 'Speaker_A.wav', 'Track1.wav'],
    ),
    'export': (   # 輸出檔（強證據）
        ['output.mp4', 'interview_final.mp4', 'Final.mov', 'final2.mp4', 'export_01.mp4', 'render_v3.mov', '成片.mp4', '預覽.mp4', 'cam_preview.mp4', 'talk_v2.mp4'],
        ['finalist_interview.mp4', 'finale.mp4', 'outputter.mp4', 'exporter_cam.mp4', 'rendering_test.mp4', 'review.mp4', 'previews.mp4', 'A001_4K.mov', 'C0001.MP4', 'cam1.mp4'],
    ),
    'intro': (
        ['intro.mp4', 'Intro_v2.mov', 'opening.mp4', 'Opening Title.mov', 'bumper.mp4', 'logo.mov', 'logo_sting.mp4', '片頭.mp4', '片頭動畫.mov', 'show-intro.mp4'],
        ['Introduction_to_ML.mp4', 'introspection.mp4', 'reopening.mp4', 'apology.mp4', 'catalogo.mov', 'bumpers.mp4', 'C0001.mp4', 'wide.mp4', 'interview.mp4', 'night.mp4'],
    ),
    'mix': (
        ['Stereo Mix.wav', 'StereoMix.wav', 'Mix.wav', 'LR_Mix.wav', 'Master.wav', 'master_mix.wav', 'MIXDOWN.wav', '混音.wav', '主音軌.wav', 'main_mix_01.wav'],
        ['Remix.wav', 'Premix.wav', 'Track1.wav', 'Mic 1.wav', 'Lav_A.wav', 'USB 1.wav', 'Speaker_A.wav', 'Ch01.wav', 'Roomtone.wav', 'Amixer.wav'],
    ),
    'lr': (   # 錄音機的左右聲道檔（弱證據：旁邊有別的收音軌才當主混音，見 test_lr_mix.py）
        ['ZOOM0007_LR.WAV', 'zoom0001_lr.wav', 'ZOOM0007_LR-0001.WAV', 'LR.wav', '訪談LR.wav', 'rec_L_R.wav', 'F8_001-LR.wav', 'Take 3 LR.wav', '001LR.wav', 'LR_01.wav'],
        ['ZOOM0007_Tr1.WAV', 'Mic_L.wav', 'Mic_R.wav', 'Walrus.wav', 'allround.wav', 'LRC_take.wav', 'Ctrl_R.wav', 'Speaker_A.wav', 'Final_Recording.wav', 'Track1.wav'],
    ),
    'test': (   # 比對的是不含副檔名的名稱
        ['test.mp4', 'test_clip.mp4', 'test1.mov', 'tmp_cam.mp4', 'temp.mp4', 'sample.mp4', 'cam_sample_1.mov', '試拍.mp4', '測試片段.mov', 'my-test.mp4'],
        ['contest.mp4', 'latest.mp4', 'template.mp4', 'attempt.mp4', 'interview.mp4', 'C0001.mp4', 'wide.mp4', 'Greatest.mov', 'temperature.mp4', 'testimony.mp4'],
    ),
    'reelmix': (   # 短片模式像主混音／錄音檔的音檔
        ['Stereo Mix.wav', 'mix.wav', 'master.wav', 'Master_1.wav', 'record.wav', 'recording_01.wav', 'REC001.wav', 'rec_1.wav', '錄音.wav', '預錄旁白.wav'],
        ['Premix.wav', 'Remix.wav', 'sprecord.wav', 'direction.wav', 'Track1.wav', 'voice_over.wav', 'bgm.wav', 'sfx_hit.wav', 'narration.wav', 'crecording.wav'],
    ),
}

# export_kind：'strong'｜'weak'｜None（攝影機原始檔命名不當輸出檔；解析度字樣單獨只算 weak）
EXPORT_KIND = {
    'strong': ['output.mp4', 'interview_final.mp4', 'export_01.mp4', '成片.mp4', 'talk_v2.mp4', 'render.mov', 'preview.mp4', 'proxy_cam1.mp4', 'Final_Cut.mov', '剪輯版.mp4'],
    'weak': ['訪談_4K_cam1.mp4', 'talk_1080p.mp4', 'cam1_2160p.mov', 'interview 720p.mp4', 'show_4K.mp4', 'x-4k-y.mp4', 'wide_1080p.mp4', 'ep1_4K.mov', 'Talk4K 1080p.mp4', '4K_interview.mp4'],
    None: ['A001_4K.mov', 'A001_4K_C002.mov', 'C0001.MP4', 'MVI_1234.MP4', 'DSC00012.MOV', 'IMG_0001.MOV', 'GX010023.MP4', 'finalist_interview.mp4', 'cam_right.mp4', 'night.mp4'],
}


class NameRules(unittest.TestCase):
    def test_table_sizes(self):
        for rule, (hit, miss) in TABLE.items():
            self.assertEqual(len(hit), 10, rule); self.assertEqual(len(miss), 10, rule)
        for k, v in EXPORT_KIND.items(): self.assertEqual(len(v), 10, str(k))

    def test_hit_and_miss(self):
        for rule, (hit, miss) in TABLE.items():
            for n in hit: self.assertTrue(C.name_hit(rule, n), '%s 應該命中：%s' % (rule, n))
            for n in miss: self.assertFalse(C.name_hit(rule, n), '%s 不該命中：%s' % (rule, n))

    def test_export_kind(self):
        for kind, names in EXPORT_KIND.items():
            for n in names: self.assertEqual(C.export_kind(n), kind, '%s 應該是 %r' % (n, kind))

    def test_flow90_examples(self):
        """報告 L3–L5 實測的誤判，全部不能再發生"""
        for n in ['cam_right.mp4', 'night_A.mp4', 'Hugh_close.mov']: self.assertFalse(C.name_hit('wide', n), n)
        for n in ['Microphone 1.wav', 'Headphone_1.wav', 'SoundDevices_001.wav', 'iPad.wav']: self.assertFalse(C.name_hit('aux', n), n)
        for n in ['A001_4K.mov', 'finalist_interview.mp4']: self.assertIsNone(C.export_kind(n), n)
        self.assertEqual(C.export_kind('訪談_4K_cam1.mp4'), 'weak')     # 弱證據：單靠它不排除（呼叫端要再看長度）

    def test_path_uses_basename(self):
        """資料夾名不算（舊路徑看完整相對路徑，Night/ 底下全都中 gh）"""
        self.assertFalse(C.name_hit('wide', 'Wide_Angle_Folder/C0001.mp4'))
        self.assertTrue(C.name_hit('wide', 'Cam/wide.mp4'))
        self.assertTrue(C.name_hit('mix', 'Rec/Stereo Mix.wav')); self.assertFalse(C.name_hit('mix', 'Mix/Track1.wav'))


if __name__ == '__main__':
    unittest.main(verbosity=1)
