"""
Utility helpers for bounding-box operations.

These functions are intentionally kept pure (no PDF / spaCy imports)
so they can be unit-tested in isolation.
"""
from __future__ import annotations
from typing import List
from src.models import BoundingBox


def merge_boxes(boxes: List[BoundingBox]) -> BoundingBox | None:
    """Return the smallest BoundingBox that contains all *boxes*."""
    if not boxes:
        return None
    return BoundingBox.merge(boxes)


def group_boxes_into_lines(
    boxes: List[BoundingBox],
    y_tol: float = 2.0,
) -> List[List[BoundingBox]]:
    """
    Group boxes that share the same baseline (y0 values within *y_tol*).

    Returns a list of groups, each group being a sorted (left-to-right)
    list of BoundingBoxes on the same visual line.
    """
    if not boxes:
        return []

    sorted_boxes = sorted(boxes, key=lambda b: (b.y0, b.x0))
    lines: List[List[BoundingBox]] = []

    for box in sorted_boxes:
        placed = False
        for line in lines:
            ref = line[0]
            if abs(box.y0 - ref.y0) <= y_tol:
                line.append(box)
                placed = True
                break
        if not placed:
            lines.append([box])

    return lines


def merge_consecutive_line_groups(
    lines: List[List[BoundingBox]],
    y_gap: float = 14.0,
) -> List[BoundingBox]:
    """
    Merge consecutive lines into address blocks.

    Two line groups are "consecutive" when the vertical gap between them is
    no more than *y_gap* PDF points.  Returns one merged BoundingBox per block.
    """
    if not lines:
        return []

    # Sort lines top-to-bottom
    sorted_lines = sorted(lines, key=lambda lg: lg[0].y0)
    blocks: List[List[List[BoundingBox]]] = [[sorted_lines[0]]]

    for line in sorted_lines[1:]:
        prev_bottom = max(b.y1 for b in blocks[-1][-1])
        curr_top    = min(b.y0 for b in line)
        if curr_top - prev_bottom <= y_gap:
            blocks[-1].append(line)
        else:
            blocks.append([line])

    result = []
    for block in blocks:
        all_boxes = [b for line in block for b in line]
        merged = merge_boxes(all_boxes)
        if merged:
            result.append(merged)
    return result


def collect_char_rects(
    char_to_box: List[BoundingBox | None],
    start: int,
    end: int,
) -> List[BoundingBox]:
    """
    Collect non-None BoundingBoxes for character offsets [start, end).

    *char_to_box* is the per-page mapping built by pdf_processor.
    """
    boxes: List[BoundingBox] = []
    for i in range(start, min(end, len(char_to_box))):
        b = char_to_box[i]
        if b is not None:
            boxes.append(b)
    return boxes
