
import ast
from pathlib import Path

import numpy as np
import onnxruntime as ort

from PIL import Image, ImageOps


class NutriChefIngredientDetector:
    """Detect grocery ingredients using the NutriChef ONNX model."""

    MODEL_PATH = (
        Path(__file__).resolve().parents[2]
        / "models"
        / "ingredient_detection"
        / "nutrichef_best.onnx"
    )

    IOU_THRESHOLD = 0.7
    MAX_DETECTIONS = 300
    PAD_COLOR = (114, 114, 114)

    def __init__(self, model_path=None):

        self.model_path = Path(
            model_path or self.MODEL_PATH
        )

        if not self.model_path.exists():
            raise FileNotFoundError(
                f"NutriChef model not found: {self.model_path}"
            )

        self.session = ort.InferenceSession(
            str(self.model_path),
            providers=["CPUExecutionProvider"],
        )

        model_input = self.session.get_inputs()[0]

        self.input_name = model_input.name
        self.input_height = int(model_input.shape[2])
        self.input_width = int(model_input.shape[3])

        self.output_name = self.session.get_outputs()[0].name

        metadata = (
            self.session
            .get_modelmeta()
            .custom_metadata_map
        )

        if "names" not in metadata:
            raise ValueError(
                "NutriChef model does not contain class names."
            )

        raw_names = ast.literal_eval(metadata["names"])

        self.names = {
            int(class_id): str(name).lower().strip()
            for class_id, name in raw_names.items()
        }

        output_shape = self.session.get_outputs()[0].shape

        if (
            isinstance(output_shape[1], int)
            and output_shape[1] != 4 + len(self.names)
        ):
            raise ValueError(
                "Unexpected NutriChef output shape."
            )

    @staticmethod
    def _validate_confidence(confidence):

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 < confidence <= 1
        ):
            raise ValueError(
                "Confidence must be greater than 0 "
                "and less than or equal to 1."
            )

    def _letterbox(self, image):

        image_width, image_height = image.size

        scale = min(
            self.input_width / image_width,
            self.input_height / image_height,
        )

        new_width = round(image_width * scale)
        new_height = round(image_height * scale)

        left = round(
            (self.input_width - new_width) / 2 - 0.1
        )

        top = round(
            (self.input_height - new_height) / 2 - 0.1
        )

        canvas = Image.new(
            "RGB",
            (self.input_width, self.input_height),
            self.PAD_COLOR,
        )

        resized = image.resize(
            (new_width, new_height),
            Image.Resampling.BILINEAR,
        )

        canvas.paste(resized, (left, top))

        array = (
            np.asarray(canvas, dtype=np.float32) / 255.0
        )

        tensor = array.transpose(2, 0, 1)[None]

        return tensor, scale, left, top

    @staticmethod
    def _nms(boxes, scores, iou_threshold):

        x1, y1, x2, y2 = boxes.T

        areas = (
            np.maximum(0, x2 - x1)
            * np.maximum(0, y2 - y1)
        )

        order = scores.argsort()[::-1]

        keep = []

        while order.size:

            current = order[0]
            keep.append(int(current))

            remaining = order[1:]

            if not remaining.size:
                break

            intersection_width = np.clip(
                np.minimum(x2[current], x2[remaining])
                - np.maximum(x1[current], x1[remaining]),
                0,
                None,
            )

            intersection_height = np.clip(
                np.minimum(y2[current], y2[remaining])
                - np.maximum(y1[current], y1[remaining]),
                0,
                None,
            )

            intersection = (
                intersection_width * intersection_height
            )

            union = (
                areas[current]
                + areas[remaining]
                - intersection
                + 1e-9
            )

            iou = intersection / union

            order = remaining[iou <= iou_threshold]

        return keep

    def detect(self, image_path, confidence=0.7):

        image_path = Path(image_path)

        if not image_path.exists():
            raise FileNotFoundError(
                f"Image not found: {image_path}"
            )

        self._validate_confidence(confidence)

        with Image.open(image_path) as source:
            image = ImageOps.exif_transpose(
                source
            ).convert("RGB")

        tensor, scale, left, top = self._letterbox(image)

        output = self.session.run(
            [self.output_name],
            {self.input_name: tensor},
        )[0]

        predictions = output[0].T

        class_scores = predictions[:, 4:]

        class_ids = class_scores.argmax(axis=1)

        confidences = class_scores[
            np.arange(len(class_ids)),
            class_ids,
        ]

        mask = confidences >= confidence

        if not mask.any():
            return []

        predictions = predictions[mask]
        class_ids = class_ids[mask]
        confidences = confidences[mask]

        cx, cy, width, height = predictions[:, :4].T

        boxes = np.stack(
            [
                cx - width / 2,
                cy - height / 2,
                cx + width / 2,
                cy + height / 2,
            ],
            axis=1,
        )

        # Apply NMS independently for each class.
        kept_indices = []

        for class_id in np.unique(class_ids):

            class_indices = np.flatnonzero(
                class_ids == class_id
            )

            local_keep = self._nms(
                boxes[class_indices],
                confidences[class_indices],
                self.IOU_THRESHOLD,
            )

            kept_indices.extend(
                class_indices[index]
                for index in local_keep
            )

        kept_indices.sort(
            key=lambda index: confidences[index],
            reverse=True,
        )

        detections = []

        image_width, image_height = image.size

        for index in kept_indices[:self.MAX_DETECTIONS]:

            x1, y1, x2, y2 = boxes[index]

            # Convert coordinates to the original image.
            x1 = np.clip((x1 - left) / scale, 0, image_width)
            y1 = np.clip((y1 - top) / scale, 0, image_height)
            x2 = np.clip((x2 - left) / scale, 0, image_width)
            y2 = np.clip((y2 - top) / scale, 0, image_height)

            class_id = int(class_ids[index])

            detections.append({
                "label": self.names[class_id],
                "confidence": round(
                    float(confidences[index]), 4
                ),
                "box": [
                    round(float(x1), 2),
                    round(float(y1), 2),
                    round(float(x2), 2),
                    round(float(y2), 2),
                ],
            })

        return detections
