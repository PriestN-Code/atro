人臉模型（OpenCV Zoo，開源可散布；已進 git（2026-11-16），打包走 extraResources → Resources/models）
- face_detection_yunet.onnx      YuNet（MIT License）          臉框＋5 個特徵點
- face_recognition_sface.onnx    SFace（Apache License 2.0）   128 維人臉特徵（人物分群）
來源：https://github.com/opencv/opencv_zoo（models/face_detection_yunet、models/face_recognition_sface）
公開版原始碼樹（2026-12-09 pubfix1）不帶 face_recognition_sface.onnx：第一次做人物分析才從上面來源下載到 <App 資料夾>/models/face/（SHA-256 校驗，清單 core/models.json opencv-sface）；main／全包版照內附。
