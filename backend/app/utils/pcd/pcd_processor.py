from typing import Optional

import numpy as np
from app.utils.pcd.pcd_utils import PointCloudData


class FlexiblePcdPipeline:
    """Sequential point cloud pipeline: raw (N, 3|4) array -> processed PointCloudData."""

    def __init__(self, steps: list = None):
        self.steps = list(steps) if steps is not None else []

    def add_step(self, step):
        self.steps.append(step)
        return self  # Supports method chaining

    def run(self, raw_points: np.ndarray) -> PointCloudData:
        if raw_points.ndim != 2 or raw_points.shape[1] < 3:
            raise ValueError(f"raw_points must have shape (N, >=3), got {raw_points.shape}")

        # Input parsing: compatible with both (N, 3) and (N, >=4) inputs
        xyz = np.ascontiguousarray(raw_points[:, :3], dtype=np.float32)
        if raw_points.shape[1] >= 4:
            intensity = np.ascontiguousarray(raw_points[:, 3:4], dtype=np.float32)
        else:
            intensity = np.zeros((len(xyz), 1), dtype=np.float32)

        pcd = PointCloudData(xyz=xyz, intensity=intensity)

        # Pass sequentially through each processing module
        for step in self.steps:
            pcd = step(pcd)

        return pcd

    def __call__(self, raw_points: np.ndarray) -> np.ndarray:
        return self.run(raw_points).to_array()