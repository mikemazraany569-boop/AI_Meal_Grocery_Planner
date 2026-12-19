
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import ImageDraw, ImageFont

from src.inventory.folder_processor import FolderProcessor
from src.vision.ingredient_detector import IngredientDetector
from src.vision.nutrichef_ingredient_detector import (
    NutriChefIngredientDetector,
)
from src.vision.convnext_ingredient_detector import (
    ConvNeXtIngredientDetector,
)


class FolderIngredientDetector:
    """Detect ingredients using YOLO26n, NutriChef, and optional ConvNeXt."""

    def __init__(
        self,
        ingredient_detector=None,
        nutrichef_detector=None,
        convnext_detector=None,
        folder_processor=None,
    ):
        self.ingredient_detector = (
            ingredient_detector or IngredientDetector()
        )

        self.nutrichef_detector = (
            nutrichef_detector or NutriChefIngredientDetector()
        )

        # ConvNeXt is optional because its checkpoint may not
        # be available in Streamlit Cloud.
        try:
            self.convnext_detector = (
                convnext_detector or ConvNeXtIngredientDetector()
            )
            print("ConvNeXt loaded successfully.")

        except Exception as error:
            self.convnext_detector = None
            print(f"ConvNeXt unavailable: {error}")

        self.folder_processor = (
            folder_processor or FolderProcessor()
        )

    @staticmethod
    def _annotate_image(image, detections):
        """Draw bounding boxes and confidence scores."""

        draw = ImageDraw.Draw(image)

        try:
            font = ImageFont.truetype("arial.ttf", 16)
        except OSError:
            font = ImageFont.load_default()

        for detection in detections:
            label = detection.get("label", "Unknown")
            confidence = float(detection.get("confidence", 0))

            x1, y1, x2, y2 = detection["box"]

            x1 = max(0, min(int(x1), image.width - 1))
            y1 = max(0, min(int(y1), image.height - 1))
            x2 = max(0, min(int(x2), image.width - 1))
            y2 = max(0, min(int(y2), image.height - 1))

            if confidence >= 0.75:
                color = "green"
            elif confidence >= 0.50:
                color = "orange"
            else:
                color = "red"

            draw.rectangle(
                (x1, y1, x2, y2),
                outline=color,
                width=3,
            )

            text = f"{label} {confidence * 100:.1f}%"

            text_bbox = draw.textbbox((0, 0), text, font=font)
            text_width = text_bbox[2] - text_bbox[0]
            text_height = text_bbox[3] - text_bbox[1]

            label_x = x1
            label_y = max(0, y1 - text_height - 8)

            draw.rectangle(
                (
                    label_x,
                    label_y,
                    min(image.width - 1, label_x + text_width + 8),
                    min(image.height - 1, label_y + text_height + 8),
                ),
                fill=color,
            )

            draw.text(
                (label_x + 4, label_y + 3),
                text,
                fill="white",
                font=font,
            )

        return image

    @staticmethod
    def _calculate_iou(box_a, box_b):
        """Calculate intersection over union."""

        ax1, ay1, ax2, ay2 = box_a
        bx1, by1, bx2, by2 = box_b

        x1 = max(ax1, bx1)
        y1 = max(ay1, by1)
        x2 = min(ax2, bx2)
        y2 = min(ay2, by2)

        intersection = (
            max(0, x2 - x1) * max(0, y2 - y1)
        )

        area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
        area_b = max(0, bx2 - bx1) * max(0, by2 - by1)

        union = area_a + area_b - intersection

        return intersection / union if union > 0 else 0

    @classmethod
    def _merge_detections(cls, detections):
        """Merge overlapping detections of the same label."""

        detections = sorted(
            detections,
            key=lambda item: item["confidence"],
            reverse=True,
        )

        merged = []

        for detection in detections:
            label = (
                detection["label"]
                .strip()
                .lower()
                .replace("_", " ")
            )

            duplicate = None

            for existing in merged:
                existing_label = (
                    existing["label"]
                    .strip()
                    .lower()
                    .replace("_", " ")
                )

                if (
                    label == existing_label
                    and cls._calculate_iou(
                        detection["box"],
                        existing["box"],
                    ) >= 0.7
                ):
                    duplicate = existing
                    break

            if duplicate is None:
                item = dict(detection)
                item["model_sources"] = [
                    detection["model"]
                ]
                merged.append(item)

            elif detection["model"] not in duplicate["model_sources"]:
                duplicate["model_sources"].append(
                    detection["model"]
                )

        return merged

    def process(self, uploaded_files, confidence=0.7):
        """Process uploaded images using available detection models."""

        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not 0 < confidence <= 1
        ):
            raise ValueError(
                "Confidence must be a number greater than 0 "
                "and less than or equal to 1."
            )

        folder_result = self.folder_processor.process(
            uploaded_files
        )

        per_image = []
        aggregated = defaultdict(list)

        with TemporaryDirectory() as temp_dir:
            temp_dir = Path(temp_dir)

            for index, image_data in enumerate(
                folder_result["valid_images"],
                start=1,
            ):
                original_filename = image_data["filename"]

                suffix = Path(
                    original_filename
                ).suffix.lower()

                temporary_path = (
                    temp_dir / f"image_{index}{suffix}"
                )

                image = (
                    image_data["image"]
                    .convert("RGB")
                    .copy()
                )

                image.save(temporary_path)

                # Model 1: YOLO26n
                yolo_detections = (
                    self.ingredient_detector.detect(
                        temporary_path,
                        confidence=confidence,
                    )
                )

                for detection in yolo_detections:
                    detection["model"] = "YOLO26n"

                # Model 2: NutriChef ONNX
                nutrichef_detections = (
                    self.nutrichef_detector.detect(
                        temporary_path,
                        confidence=confidence,
                    )
                )

                for detection in nutrichef_detections:
                    detection["model"] = "NutriChef"

                # Merge object detections only.
                detections = self._merge_detections(
                    yolo_detections + nutrichef_detections
                )

                # Model 3: ConvNeXt-Tiny (optional).
                # These predictions have no bounding boxes,
                # so keep them separate.
                classifier_predictions = []

                if self.convnext_detector is not None:
                    classifier_predictions = (
                        self.convnext_detector.detect(
                            temporary_path,
                            confidence=confidence,
                        )
                    )

                # Annotate object detections only.
                annotated_image = self._annotate_image(
                    image,
                    detections,
                )

                per_image.append({
                    "filename": original_filename,
                    "detections": detections,
                    "classifier_predictions": classifier_predictions,
                    "detection_count": len(detections),
                    "annotated_image": annotated_image,
                })

                # Aggregate bounding-box detections.
                for detection in detections:
                    label = detection["label"]

                    aggregated[label].append({
                        "filename": original_filename,
                        "confidence": detection["confidence"],
                        "box": detection["box"],
                        "model_sources": detection.get(
                            "model_sources",
                            [detection.get("model", "Unknown")],
                        ),
                    })

        ingredients = []

        for label, observations in aggregated.items():
            scores = [
                item["confidence"]
                for item in observations
            ]

            ingredients.append({
                "label": label,
                "detection_count": len(observations),
                "image_count": len({
                    item["filename"]
                    for item in observations
                }),
                "max_confidence": round(max(scores), 4),
                "average_confidence": round(
                    sum(scores) / len(scores),
                    4,
                ),
                "observations": observations,
            })

        ingredients.sort(
            key=lambda item: item["label"].casefold()
        )

        return {
            "per_image": per_image,
            "ingredients": ingredients,
            "skipped_files": folder_result["skipped_files"],
            "total_files": folder_result["total_files"],
            "total_images": len(folder_result["valid_images"]),
            "successful_images": len(per_image),
        }
