"""One YOLO11s localizer and one ResNet50 crop classifier."""
REGIONS = ("object", "body", "cap", "label")
OBJECTS = ("bottle", "can", "cup", "container", "bag", "paper_item", "carton", "cap", "body", "label", "other")
MATERIALS = ("glass", "metal", "paper", "plastic")
SCOPE = "object-and-part-crops-v1"
