import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utils.binary_serializer import POINT_FIELDS, POINT_STRIDE, BinarySerializer
from app.utils.pcd.pcd_processor import FlexiblePcdPipeline
from app.utils.pcd.pcd_utils import (
    ClusterColorizer,
    DBSCANClusterer,
    DistanceFilter,
    RANSACGroundSegmenter,
    VoxelDownsampler,
)


def _box_shell(center, size_lwh, n_points, rng):
    """Sample points on the surface of a box (lidar-like object returns)."""
    l, w, h = size_lwh
    per_face = max(n_points // 6, 1)
    faces = []

    u = rng.uniform(-l / 2, l / 2, per_face)
    v = rng.uniform(-h / 2, h / 2, per_face)
    faces.append(np.column_stack([u, np.full(per_face, -w / 2), v]))
    faces.append(np.column_stack([u, np.full(per_face, w / 2), v]))

    u = rng.uniform(-w / 2, w / 2, per_face)
    v = rng.uniform(-h / 2, h / 2, per_face)
    faces.append(np.column_stack([np.full(per_face, -l / 2), u, v]))
    faces.append(np.column_stack([np.full(per_face, l / 2), u, v]))

    u = rng.uniform(-l / 2, l / 2, per_face)
    v = rng.uniform(-w / 2, w / 2, per_face)
    faces.append(np.column_stack([u, v, np.full(per_face, -h / 2)]))
    faces.append(np.column_stack([u, v, np.full(per_face, h / 2)]))

    pts = np.vstack(faces)
    pts += rng.normal(0, 0.015, pts.shape)
    pts += np.asarray(center, dtype=np.float64)
    return pts


def make_synthetic_cloud(seed=7):
    rng = np.random.default_rng(seed)

    # Ground plane at z = -1.8 m (lidar mounted ~1.8 m above ground)
    n_ground = 1500
    ground = np.column_stack(
        [
            rng.uniform(-20, 20, n_ground),
            rng.uniform(-20, 20, n_ground),
            -1.8 + rng.normal(0, 0.02, n_ground),
        ]
    )

    car1 = _box_shell(center=(10, 0, -0.9), size_lwh=(4.2, 1.8, 1.5), n_points=900, rng=rng)
    car2 = _box_shell(center=(-8, 5, -0.95), size_lwh=(3.6, 1.6, 1.4), n_points=600, rng=rng)

    # Scattered high outliers should stay unclustered
    outliers = np.column_stack(
        [
            rng.uniform(-25, 25, 40),
            rng.uniform(-25, 25, 40),
            rng.uniform(3.0, 7.0, 40),
        ]
    )

    xyz = np.vstack([ground, car1, car2, outliers])
    intensity = rng.uniform(0, 255, (len(xyz), 1))
    return np.hstack([xyz, intensity]).astype(np.float32)


def build_pipeline(clusterer=None):
    pipeline = FlexiblePcdPipeline()
    pipeline.add_step(DistanceFilter(min_range=1.0, max_range=50.0))
    pipeline.add_step(RANSACGroundSegmenter(ransac_threshold=0.2, n_iter=60, max_tilt_deg=20.0))
    pipeline.add_step(clusterer or DBSCANClusterer(eps=0.6, min_samples=6, voxel_size=0.25))
    pipeline.add_step(ClusterColorizer())
    pipeline.add_step(VoxelDownsampler(voxel_size=0.3))
    return pipeline


class PcdPipelineTest(unittest.TestCase):
    def setUp(self):
        self.raw = make_synthetic_cloud()

    def test_pipeline_runs_full_stages(self):
        pcd = build_pipeline().run(self.raw)

        self.assertEqual(pcd.to_array().shape[1], POINT_STRIDE)
        self.assertEqual(POINT_STRIDE, len(POINT_FIELDS))

        # Ground segmentation finds the ground plane, not a facade
        ground = pcd.xyz[pcd.ground_mask]
        self.assertGreater(len(ground), 200)
        self.assertAlmostEqual(float(np.median(ground[:, 2])), -1.8, delta=0.1)
        self.assertLess(float(pcd.ground_mask.mean()), 1.0)

        # Object points near the car centre are clustered, outliers are noise
        car_mask = (np.abs(pcd.xyz[:, 0] - 10) < 2.2) & (np.abs(pcd.xyz[:, 1]) < 1.0) & (pcd.xyz[:, 2] > -1.7)
        self.assertTrue(car_mask.any())
        self.assertGreater(float((pcd.cluster_ids[car_mask] >= 0).mean()), 0.8)

        outlier_mask = (~pcd.ground_mask) & (pcd.xyz[:, 2] > 2.5)
        self.assertTrue(outlier_mask.any())
        self.assertTrue(np.all(pcd.cluster_ids[outlier_mask] == -2))

        # Ground / noise ids are distinct from object clusters
        self.assertTrue(np.all(pcd.cluster_ids[pcd.ground_mask] == -1))
        clusters = np.unique(pcd.cluster_ids[pcd.cluster_ids >= 0])
        self.assertGreaterEqual(len(clusters), 2)

        # ClusterColorizer produced ground gray + several cluster colors
        self.assertTrue(np.allclose(pcd.rgb[pcd.ground_mask][0], [0.4, 0.4, 0.4], atol=1e-3))
        cluster_rgb = {tuple(np.round(c, 3)) for c in pcd.rgb[pcd.cluster_ids >= 0]}
        self.assertGreaterEqual(len(cluster_rgb), 2)

        # Downsampling reduced the point count
        self.assertLess(len(pcd.xyz), len(self.raw))

    def test_pipeline_is_deterministic(self):
        out_a = build_pipeline()(self.raw)
        out_b = build_pipeline()(self.raw)
        self.assertTrue(np.array_equal(out_a, out_b))

    def test_voxelized_clustering_path(self):
        # max_exact_points=10 forces the voxelized DBSCAN branch
        clusterer = DBSCANClusterer(eps=0.6, min_samples=6, voxel_size=0.25, max_exact_points=10)
        pcd = build_pipeline(clusterer).run(self.raw)
        clusters = np.unique(pcd.cluster_ids[pcd.cluster_ids >= 0])
        self.assertGreaterEqual(len(clusters), 2)

    def test_empty_and_tiny_clouds(self):
        pipeline = build_pipeline()
        empty = np.zeros((0, 4), dtype=np.float32)
        out = pipeline(empty)
        self.assertEqual(out.shape, (0, POINT_STRIDE))

        tiny = np.array([[5.0, 0.0, -1.8, 10.0]], dtype=np.float32)
        out_tiny = pipeline(tiny)
        self.assertEqual(out_tiny.shape, (1, POINT_STRIDE))
        self.assertEqual(out_tiny[0, 3], 10.0)

    def test_xyz_only_input(self):
        raw3 = self.raw[:, :3]
        pcd = build_pipeline().run(raw3)
        self.assertTrue(np.all(pcd.intensity == 0))
        self.assertEqual(pcd.to_array().shape[1], POINT_STRIDE)

    def test_ransac_rejects_vertical_plane(self):
        rng = np.random.default_rng(0)
        # Dense vertical wall points, no horizontal ground
        wall = np.column_stack(
            [
                np.full(200, 8.0),
                rng.uniform(-5, 5, 200),
                rng.uniform(-2, 2, 200),
            ]
        ).astype(np.float32)
        seg = RANSACGroundSegmenter(ransac_threshold=0.1, n_iter=50, max_tilt_deg=20.0)
        from app.utils.pcd.pcd_utils import PointCloudData

        data = seg(PointCloudData(xyz=wall))
        self.assertFalse(data.ground_mask.any())

    def test_binary_serializer_roundtrip(self):
        out = build_pipeline()(self.raw)
        payload = BinarySerializer.pack_point_cloud(out)
        self.assertEqual(len(payload), out.shape[0] * POINT_STRIDE * 4)
        restored = np.frombuffer(payload, dtype=np.float32).reshape(-1, POINT_STRIDE)
        self.assertTrue(np.allclose(restored, out))

        with self.assertRaises(ValueError):
            BinarySerializer.pack_point_cloud(np.zeros((3, 4), dtype=np.float32))


if __name__ == "__main__":
    unittest.main()