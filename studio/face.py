from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class FaceEngine:
    def __init__(self, portrait):
        import onnxruntime as ort
        import insightface
        from modules import globals as config
        from modules.processors.frame import face_swapper

        self.config = config
        config.headless = True
        config.execution_providers = [p for p in ("DmlExecutionProvider", "CPUExecutionProvider")
                                      if p in ort.get_available_providers()]
        for file in ("buffalo_l/det_10g.onnx", "buffalo_l/w600k_r50.onnx", "inswapper_128_fp16.onnx"):
            if not (ROOT / "models" / file).is_file():
                raise FileNotFoundError("缺少换脸模型 " + file)
        self.analyser = insightface.app.FaceAnalysis(name="buffalo_l", root=str(ROOT),
                                                    providers=["CPUExecutionProvider"])
        self.analyser.prepare(ctx_id=0, det_size=(320, 320))
        img = cv2.imdecode(np.fromfile(portrait, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError("无法读取照片")
        faces = self.analyser.get(img, max_num=1)
        if not faces:
            raise ValueError("照片里未找到人脸，请换一张清晰正脸照")
        self.source = faces[0]
        self.swapper = insightface.model_zoo.get_model(
            str(ROOT / "models/inswapper_128_fp16.onnx"), providers=config.execution_providers)
        if self.swapper is None:
            raise RuntimeError("InSwapper 加载失败")
        self.paste = face_swapper.paste_swapped_face
        self.device = self.swapper.session.get_providers()[0].replace("ExecutionProvider", "")

    def apply(self, frame, strength=1.0):
        # Only the source needs an embedding. Detect one target per frame.
        boxes, points = self.analyser.det_model.detect(frame, max_num=1)
        if not len(boxes):
            return frame, False
        from insightface.app.common import Face
        face = Face(bbox=boxes[0, :4], kps=points[0])
        aligned, matrix = self.swapper.get(frame, face, self.source, paste_back=False)
        self.config.opacity = strength
        return self.paste(frame, aligned, matrix, face), True
