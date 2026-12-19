import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np
from sklearn.cluster import DBSCAN

logger = logging.getLogger("app_logger")

# Point status encoded in PointCloudData.cluster_ids
GROUND_CLUSTER_ID = -1
NOISE_CLUSTER_ID = -2


@dataclass
class PointCloudData:
    """Unified point cloud data container passed between pipeline modules.

    Array layout of to_array() (9 float32 columns):
        x, y, z, intensity, r, g, b, cluster_id, is_ground
    """

    xyz: np.ndarray  # (N, 3) float32
    intensity: Optional[np.ndarray] = None  # (N, 1) float32
    rgb: Optional[np.ndarray] = None  # (N, 3) float32 in [0, 1]
    ground_mask: Optional[np.ndarray] = None  # (N,) bool
    cluster_ids: Optional[np.ndarray] = None  # (N,) int32, -1: ground, -2: noise, >=0: cluster_id

    def __post_init__(self):
        n_pts = len(self.xyz)
        if self.intensity is None:
            self.intensity = np.zeros((n_pts, 1), dtype=np.float32)
        if self.rgb is None:
            self.rgb = np.ones((n_pts, 3), dtype=np.float32) * 0.7  # Default light gray
        if self.cluster_ids is None:
            self.cluster_ids = np.full(n_pts, GROUND_CLUSTER_ID, dtype=np.int32)
        if self.ground_mask is None:
            self.ground_mask = np.zeros(n_pts, dtype=bool)

    def select(self, mask: np.ndarray) -> "PointCloudData":
        return PointCloudData(
            xyz=self.xyz[mask],
            intensity=self.intensity[mask],
            rgb=self.rgb[mask],
            ground_mask=self.ground_mask[mask],
            cluster_ids=self.cluster_ids[mask],
        )

    def to_array(self) -> np.ndarray:
        """Export as (N, 9) float32: [x, y, z, intensity, r, g, b, cluster_id, is_ground]."""
        return np.concatenate(
            [
                self.xyz,
                self.intensity.reshape(-1, 1),
                self.rgb,
                self.cluster_ids.astype(np.float32).reshape(-1, 1),
                self.ground_mask.astype(np.float32).reshape(-1, 1),
            ],
            axis=-1,
        ).astype(np.float32, copy=False)


class DistanceFilter:
    """Drop points outside a horizontal distance band around the sensor."""

    def __init__(self, min_range: float = 1.0, max_range: float = 75.0):
        self.min_range = min_range
        self.max_range = max_range

    def __call__(self, pcd: PointCloudData) -> PointCloudData:
        if len(pcd.xyz) == 0:
            return pcd
        dist_xy = np.linalg.norm(pcd.xyz[:, :2], axis=1)
        mask = (dist_xy >= self.min_range) & (dist_xy <= self.max_range)
        return pcd.select(mask)


class RANSACGroundSegmenter:
    """Fit the dominant horizontal ground plane and flag its inliers.

    Improvements over plain RANSAC:
    - deterministic: a seeded RNG produces the same mask for the same input
    - plane prior: candidates must be roughly horizontal and near the expected
      ground height below the sensor, which stops vertical facades from winning
    - least-squares refit on the inliers removes sampling noise from the plane
    """

    def __init__(
        self,
        ransac_threshold: float = 0.2,
        n_iter: int = 60,
        max_tilt_deg: float = 20.0,
        max_plane_offset: float = 5.0,
        refine_iters: int = 2,
        seed: int = 0,
    ):
        self.ransac_threshold = float(ransac_threshold)
        self.n_iter = int(n_iter)
        self.max_tilt_deg = float(max_tilt_deg)
        self.max_plane_offset = float(max_plane_offset)
        self.refine_iters = int(refine_iters)
        self.seed = int(seed)
        self.plane: Optional[tuple[np.ndarray, float]] = None

    def __call__(self, pcd: PointCloudData) -> PointCloudData:
        n_points = len(pcd.xyz)
        ground_mask = np.zeros(n_points, dtype=bool)
        self.plane = None

        if n_points < 3:
            pcd.ground_mask = ground_mask
            return pcd

        xyz = pcd.xyz.astype(np.float64, copy=False)
        rng = np.random.default_rng(self.seed)
        cos_tilt = float(np.cos(np.deg2rad(self.max_tilt_deg)))

        best_count = 0
        best_plane = None
        for _ in range(self.n_iter):
            sample_idx = rng.choice(n_points, size=3, replace=False)
            p0, p1, p2 = xyz[sample_idx]
            normal = np.cross(p1 - p0, p2 - p0)
            norm_len = float(np.linalg.norm(normal))
            if norm_len < 1e-6:
                continue
            normal = normal / norm_len
            # Ground normal must point (anti-)parallel to the z axis.
            if abs(normal[2]) < cos_tilt:
                continue
            d = -float(normal @ p0)
            if abs(d) > self.max_plane_offset:
                continue

            inlier_cnt = int(np.count_nonzero(np.abs(xyz @ normal + d) < self.ransac_threshold))
            if inlier_cnt > best_count:
                best_count = inlier_cnt
                best_plane = (normal, d)

        if best_plane is not None:
            normal, d = best_plane
            for _ in range(self.refine_iters):
                inliers = np.abs(xyz @ normal + d) < self.ransac_threshold
                if int(np.count_nonzero(inliers)) < 3:
                    break
                refined = self._fit_plane_lsq(xyz[inliers])
                if refined is None:
                    break
                r_normal, r_d = refined
                if abs(r_normal[2]) < cos_tilt or abs(r_d) > self.max_plane_offset:
                    break
                normal, d = r_normal, r_d
            ground_mask = np.abs(xyz @ normal + d) < self.ransac_threshold
            self.plane = (normal, d)

        pcd.ground_mask = ground_mask
        return pcd

    @staticmethod
    def _fit_plane_lsq(points: np.ndarray) -> Optional[tuple[np.ndarray, float]]:
        centroid = points.mean(axis=0)
        centered = points - centroid
        try:
            _, _, vt = np.linalg.svd(centered, full_matrices=False)
        except np.linalg.LinAlgError:
            return None
        normal = vt[-1]
        norm = float(np.linalg.norm(normal))
        if norm < 1e-9:
            return None
        normal = normal / norm
        if normal[2] < 0:
            normal = -normal
        return normal, -float(normal @ centroid)


class DBSCANClusterer:
    """Cluster non-ground points with DBSCAN.

    For interactive playback, DBSCAN runs on a voxel-downsampled copy of the
    non-ground points and labels are propagated back to every point in the
    same voxel. This keeps per-frame latency low without losing cluster shapes.
    """

    def __init__(
        self,
        eps: float = 0.6,
        min_samples: int = 6,
        voxel_size: float = 0.25,
        max_exact_points: int = 4000,
    ):
        self.eps = float(eps)
        self.min_samples = int(min_samples)
        self.voxel_size = float(voxel_size)
        self.max_exact_points = int(max_exact_points)

    def __call__(self, pcd: PointCloudData) -> PointCloudData:
        n_points = len(pcd.xyz)
        cluster_ids = np.full(n_points, GROUND_CLUSTER_ID, dtype=np.int32)

        non_ground_idx = np.nonzero(~pcd.ground_mask)[0]
        if len(non_ground_idx) >= self.min_samples:
            pts = pcd.xyz[non_ground_idx]
            if self.voxel_size > 0 and len(pts) > self.max_exact_points:
                labels = self._cluster_voxelized(pts)
            else:
                labels = DBSCAN(eps=self.eps, min_samples=self.min_samples, algorithm="kd_tree").fit_predict(pts)
            cluster_ids[non_ground_idx] = np.where(labels == -1, NOISE_CLUSTER_ID, labels).astype(np.int32)

        pcd.cluster_ids = cluster_ids
        return pcd

    def _cluster_voxelized(self, pts: np.ndarray) -> np.ndarray:
        voxel_coords = np.floor(pts / self.voxel_size).astype(np.int64)
        packed = np.ascontiguousarray(voxel_coords).view(
            np.dtype((np.void, voxel_coords.dtype.itemsize * voxel_coords.shape[1]))
        ).ravel()
        _, first_idx, inverse = np.unique(packed, return_index=True, return_inverse=True)
        inverse = np.asarray(inverse).reshape(-1)
        representatives = pts[first_idx]
        rep_labels = DBSCAN(eps=self.eps, min_samples=self.min_samples, algorithm="kd_tree").fit_predict(
            representatives
        )
        return rep_labels[inverse]


class ClusterColorizer:
    """Assign RGB colors: gray ground, dark noise, palette colors per cluster."""

    def __init__(self, palette: Optional[np.ndarray] = None):
        if palette is None:
            self.palette = self._build_palette()
        else:
            self.palette = np.asarray(palette, dtype=np.float32)

    @staticmethod
    def _build_palette(n_colors: int = 24) -> np.ndarray:
        """Deterministic golden-ratio hue sequence, avoids neighbouring clusters sharing a hue."""
        palette = np.zeros((n_colors, 3), dtype=np.float32)
        for i in range(n_colors):
            hue = (i * 0.61803398875) % 1.0
            saturation = 0.75
            value = 1.0
            h6 = hue * 6.0
            sector = int(h6) % 6
            frac = h6 - int(h6)
            p = value * (1.0 - saturation)
            q = value * (1.0 - saturation * frac)
            t = value * (1.0 - saturation * (1.0 - frac))
            table = [(value, t, p), (q, value, p), (p, value, t), (p, q, value), (t, p, value), (value, p, q)]
            palette[i] = table[sector]
        return palette

    def __call__(self, pcd: PointCloudData) -> PointCloudData:
        n = len(pcd.xyz)
        rgb = np.ones((n, 3), dtype=np.float32) * 0.7  # Default color

        # 1. Ground points: gray
        rgb[pcd.ground_mask] = [0.4, 0.4, 0.4]

        # 2. Cluster noise points (-2): dark gray
        noise_mask = pcd.cluster_ids == NOISE_CLUSTER_ID
        rgb[noise_mask] = [0.15, 0.15, 0.15]

        # 3. Object clusters (>=0): palette color per cluster id
        obj_mask = pcd.cluster_ids >= 0
        if np.any(obj_mask):
            obj_ids = pcd.cluster_ids[obj_mask]
            rgb[obj_mask] = self.palette[obj_ids % len(self.palette)]

        pcd.rgb = rgb
        return pcd


class VoxelDownsampler:
    """Keep one representative point per voxel (fast, deterministic)."""

    def __init__(self, voxel_size: float = 0.3):
        self.voxel_size = float(voxel_size)

    def __call__(self, pcd: PointCloudData) -> PointCloudData:
        xyz = pcd.xyz
        if len(xyz) == 0 or self.voxel_size <= 0:
            return pcd

        coords = np.floor(xyz / self.voxel_size).astype(np.int64)
        packed = np.ascontiguousarray(coords).view(
            np.dtype((np.void, coords.dtype.itemsize * coords.shape[1]))
        ).ravel()
        _, idx = np.unique(packed, return_index=True)
        return pcd.select(idx)