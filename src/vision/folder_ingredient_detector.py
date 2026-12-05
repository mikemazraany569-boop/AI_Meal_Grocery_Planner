
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import ImageDraw, ImageFont

from src.inventory.folder_processor import FolderProcessor
from src.vision.ingredient_detector import IngredientDetector


class FolderIngredientDetector:
    """Detect ingredients and annotate images with confidence scores."""

    def __init__(
        self,
        ingredient_detector=None,
        folder_processor=None,
    ):
        self.ingredient_detector = (
            ingredient_detector or IngredientDetector()
        )

        self.folder_processor = (
            folder_processor or FolderProcessor()
        )

    @staticmethod
    def _annotate_image(image, detections):
        """Draw bounding boxes, ingredient labels and confidence scores."""

        annotated = image.convert("RGB").copy()
        draw = ImageDraw.Draw(annotated)
        font = ImageFont.load_default()

        image_width, image_height = annotated.size

        box_width = max(
            2,
            round(min(image_width, image_height) * 0.004),
        )

        for detection in detections:

            label = str(detection["label"])
            confidence = float(detection["confidence"])

            x1, y1, x2, y2 = detection["box"]

            # Keep coordinates inside the image.
            x1 = max(0, min(image_width - 1, int(round(x1))))
            y1 = max(0, min(image_height - 1, int(round(y1))))
            x2 = max(0, min(image_width - 1, int(round(x2))))
            y2 = max(0, min(image_height - 1, int(round(y2))))

            if x2 <= x1 or y2 <= y1:
                continue

            # Confidence-based colors.
            if confidence >= 0.75:
                color = (0, 180, 0)
            elif confidence >= 0.50:
                color = (255, 165, 0)
            else:
                color = (220, 50, 50)

            # Draw bounding box.
            draw.rectangle(
                (x1, y1, x2, y2),
                outline=color,
                width=box_width,
            )

            # Create confidence label.
            text = f"{label} {confidence * 100:.1f}%"

            text_bbox = draw.textbbox(
                (0, 0),
                text,
                font=font,
            )

            text_width = text_bbox[2] - text_bbox[0]
            text_height = text_bbox[3] - text_bbox[1]

            padding = 4
            label_width = text_width + padding * 2
            label_height = text_height + padding * 2

            # Position label above the box when possible.
            label_y = y1 - label_height

            if label_y < 0:
                label_y = min(
                    y1,
                    image_height - label_height,
                )

            # Keep label inside the right edge.
            label_x = min(
                x1,
                max(0, image_width - label_width),
            )

            # Draw colored label background.
            draw.rectangle(
                (
                    label_x,
                    label_y,
                    label_x + label_width,
                    label_y + label_height,
                ),
                fill=color,
            )

            # Draw ingredient name and confidence percentage.
            draw.text(
                (
                    label_x + padding,
                    label_y + padding,
                ),
                text,
                fill=(255, 255, 255),
                font=font,
            )

        return annotated

    def process(self, uploaded_files, confidence=0.25):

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

                image = image_data["image"].convert("RGB").copy()

                image.save(temporary_path)

                detections = self.ingredient_detector.detect(
                    temporary_path,
                    confidence=confidence,
                )

                # Annotate the original image.
                annotated_image = self._annotate_image(
                    image,
                    detections,
                )

                per_image.append({
                    "filename": original_filename,
                    "detections": detections,
                    "detection_count": len(detections),
                    "annotated_image": annotated_image,
                })

                # Aggregate detections across images.
                for detection in detections:

                    label = detection["label"]

                    aggregated[label].append({
                        "filename": original_filename,
                        "confidence": detection["confidence"],
                        "box": detection["box"],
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
