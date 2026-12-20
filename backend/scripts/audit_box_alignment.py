#!/usr/bin/env python3
"""Audit whether nuScenes 3D boxes actually enclose their LiDAR points.

Reads the raw LIDAR_TOP point cloud and the boxes returned by NuScenesAdapter
(the same payload the frontend renders, already in the LIDAR_TOP sensor frame),
then counts points inside each box using the box's own local frame.

For a healthy frame `inside / num_lidar_pts` should be close to 1.0 for every
category. A low ratio for `movable_object.barrier` (or any category) points to a
data/annotation issue or a coordinate-frame bug rather than a rendering problem.

Usage:
    .venv/bin/python backend/scripts/audit_box_alignment.py \
        --dataroot /data/nuscenes --version v1.0-mini --scene scene-0061 --max-frames 5
"""

import argparse
import os
import sys
from collections import defaultdict

import numpy as np

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

from app.services.adapters.nuscenes_adapter import NuScenesAdapter  # noqa: E402
from app.utils.map_geometry import quaternion_to_rotation_matrix  # noqa: E402
from config import settings  # noqa: E402


def points_inside_box(points_xyz: np.ndarray, box, pad: float = 0.05) -> int:
    """Count points inside a BoundingBox3D (nuScenes convention, sensor frame)."""
    center = np.asarray(box.translation, dtype=np.float64)
    w, l, h = (float(v) for v in box.size)  # nuScenes size = [width, length, height]
    w, x, y, z = (float(v) for v in box.rotation)
    R = quaternion_to_rotation_matrix([w, x, y, z])
    # local coords: p_local = R^T (p - center); x along length, y along width, z along height
    local = (points_xyz - center) @ R
    inside = (
        (np.abs(local[:, 0]) <= l / 2 + pad)
        & (np.abs(local[:, 1]) <= w / 2 + pad)
        & (np.abs(local[:, 2]) <= h / 2 + pad)
    )
    return int(np.count_nonzero(inside))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataroot", default=settings.NUSCENES_DATA_DIR)
    parser.add_argument("--version", default=settings.NUSCENES_VERSION)
    parser.add_argument("--scene", default=None, help="scene name (default: first scene)")
    parser.add_argument("--sample", default=None, help="single sample token (overrides --scene)")
    parser.add_argument("--max-frames", type=int, default=5)
    parser.add_argument("--category", default=None, help="only print details for this category substring")
    parser.add_argument("--bad-ratio", type=float, default=0.7)
    args = parser.parse_args()

    settings.NUSCENES_DATA_DIR = args.dataroot
    settings.NUSCENES_VERSION = args.version
    adapter = NuScenesAdapter()

    if args.sample:
        sample_tokens = [args.sample]
    else:
        scene_name = args.scene or adapter.get_scenes()[0]["name"]
        samples = adapter.get_frame_samples(scene_name)["samples"]
        sample_tokens = [s["sample_token"] for s in samples[: args.max_frames]]

    stats = defaultdict(list)
    bad_boxes = []
    print(f"Checking {len(sample_tokens)} frame(s) from {args.dataroot} ({args.version})")
    for sample_token in sample_tokens:
        nusc = adapter.nusc
        sample = nusc.get("sample", sample_token)
        points = adapter.get_point_cloud(sample_token)[:, :3].astype(np.float64)
        boxes = adapter.get_bounding_boxes(sample_token)
        for box in boxes:
            # box.token is the sample_annotation token in the nuScenes devkit layout
            try:
                ann = nusc.get("sample_annotation", box.token)
                expected = int(ann.get("num_lidar_pts", 0))
            except KeyError:
                expected = 0
            actual = points_inside_box(points, box)
            ratio = actual / expected if expected > 0 else float("nan")
            stats[box.category_name].append((expected, actual, ratio))
            if expected > 0 and ratio < args.bad_ratio:
                bad_boxes.append(
                    (sample_token, box.category_name, expected, actual, ratio, box.size, box.translation, box.rotation)
                )

    print("\nCategory summary (expected = annotation num_lidar_pts, actual = points inside adapter box):")
    for category in sorted(stats):
        rows = stats[category]
        ratios = [r for _, _, r in rows if not np.isnan(r)]
        med = float(np.median(ratios)) if ratios else float("nan")
        print(f"  {category:40s} boxes={len(rows):4d}  median(actual/expected)={med:.2f}")

    print(f"\nBoxes with ratio < {args.bad_ratio}: {len(bad_boxes)}")
    for sample_token, category, expected, actual, ratio, size, center, rotation in bad_boxes[:40]:
        if args.category and args.category not in category:
            continue
        print(
            f"  sample={sample_token} {category} expected={expected} actual={actual} ratio={ratio:.2f} "
            f"center={[round(float(v), 2) for v in center]} size={[round(float(v), 2) for v in size]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
