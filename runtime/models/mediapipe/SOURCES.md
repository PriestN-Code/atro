# MediaPipe 模型檔（D1，2026-11-25）
官方 Google 託管、Apache 2.0。檔案本身不進 git（`.gitignore`），App 缺檔時由 `core/mp_face.py ensure_models()` 第一次用才下載並核 sha256。
| 檔名 | 用途 | 大小 | sha256 | 來源 |
|---|---|---|---|---|
| blaze_face_short_range.tflite | face_detector（BlazeFace short-range，臉框＋6 點） | 229,746 | b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f | https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite |
| face_landmarker.task | face_landmarker（478 點＋blendshapes＋臉部轉換矩陣） | 3,758,596 | 64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff | https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task |
| pose_landmarker_lite.task | pose_landmarker lite（33 點肢體） | 5,777,746 | 59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a | https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task |
注意：URL 是 `latest`，Google 更新後 sha256 會變；變了先比對再改這張表與 mp_face.py 的 MODELS。
