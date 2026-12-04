"""Shared bounding-box union; geometry thresholds remain in their stages."""


def combine_bboxes(boxes):
    return [min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)]
