import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utils.map_geometry import (
    global_to_sensor_transform,
    process_map_record,
    quaternion_to_rotation_matrix,
)

try:
    import shapely  # noqa: F401

    HAS_SHAPELY = True
except ImportError:  # pragma: no cover
    HAS_SHAPELY = False


def yaw_quaternion(yaw_rad: float):
    """Quaternion [w, x, y, z] for a rotation around z."""
    return [math.cos(yaw_rad / 2), 0.0, 0.0, math.sin(yaw_rad / 2)]


class MapGeometryTest(unittest.TestCase):
    def test_quaternion_identity_and_yaw(self):
        self.assertTrue(np.allclose(quaternion_to_rotation_matrix([1, 0, 0, 0]), np.eye(3)))

        R = quaternion_to_rotation_matrix(yaw_quaternion(math.pi / 2))
        self.assertTrue(np.allclose(R @ np.array([1.0, 0.0, 0.0]), [0, 1, 0], atol=1e-9))

    def test_global_to_sensor_transform(self):
        # Ego at (100, 50, 0), yaw 90 deg; lidar 1.84 m above ego origin.
        ego_translation = [100.0, 50.0, 0.0]
        ego_rotation = yaw_quaternion(math.pi / 2)
        cs_translation = [0.0, 0.0, 1.84]
        cs_rotation = [1.0, 0.0, 0.0, 0.0]

        R, t = global_to_sensor_transform(ego_translation, ego_rotation, cs_translation, cs_rotation)

        R_ego = quaternion_to_rotation_matrix(ego_rotation)
        # A point 10 m ahead of the ego (in ego frame) in global coordinates
        p_ego = np.array([10.0, 0.0, 0.0])
        p_global = R_ego @ p_ego + np.array(ego_translation)
        p_sensor = R @ p_global + t
        self.assertTrue(np.allclose(p_sensor, [10.0, 0.0, -1.84], atol=1e-9))

    def test_polygon_transform_and_ground_height(self):
        # Identity poses, lidar 1.84 m above ground -> map plane sits at z = -1.84 in sensor frame
        R, t = global_to_sensor_transform([0, 0, 0], [1, 0, 0, 0], [0, 0, 1.84], [1, 0, 0, 0])
        square = [[-5, -5], [5, -5], [5, 5], [-5, 5], [-5, -5]]

        parts = process_map_record(square, "polygon", R, t, ground_z=0.0, radius=80.0, simplify=0.1)
        if not HAS_SHAPELY:
            self.skipTest("shapely not installed")
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0]["kind"], "polygon")
        pts = np.asarray(parts[0]["points"])
        self.assertTrue(np.allclose(pts[:, 2], -1.84, atol=0.01))
        self.assertGreaterEqual(len(pts), 4)

    def test_clipping_drops_far_geometry(self):
        if not HAS_SHAPELY:
            self.skipTest("shapely not installed")
        R, t = global_to_sensor_transform([0, 0, 0], [1, 0, 0, 0], [0, 0, 1.84], [1, 0, 0, 0])

        far_square = [[200, 200], [210, 200], [210, 210], [200, 210], [200, 200]]
        parts = process_map_record(far_square, "polygon", R, t, ground_z=0.0, radius=80.0)
        self.assertEqual(parts, [])

        near_line = [[-100, 0], [100, 0]]
        parts = process_map_record(near_line, "line", R, t, ground_z=0.0, radius=20.0, simplify=0.0)
        self.assertEqual(len(parts), 1)
        pts = np.asarray(parts[0]["points"])
        self.assertAlmostEqual(float(pts[:, 0].min()), -20.0, delta=1.0)
        self.assertAlmostEqual(float(pts[:, 0].max()), 20.0, delta=1.0)

    def test_simplify_reduces_vertices(self):
        if not HAS_SHAPELY:
            self.skipTest("shapely not installed")
        R, t = global_to_sensor_transform([0, 0, 0], [1, 0, 0, 0], [0, 0, 1.84], [1, 0, 0, 0])

        angles = np.linspace(0, 2 * np.pi, 361)
        circle = np.column_stack([10 * np.cos(angles), 10 * np.sin(angles)]).tolist()
        raw_parts = process_map_record(circle, "polygon", R, t, ground_z=0.0, radius=80.0, simplify=0.0)
        simplified = process_map_record(circle, "polygon", R, t, ground_z=0.0, radius=80.0, simplify=0.5)
        self.assertEqual(len(raw_parts), 1)
        self.assertEqual(len(simplified), 1)
        self.assertLess(len(simplified[0]["points"]), len(raw_parts[0]["points"]) // 2)

    def test_degenerate_inputs(self):
        R, t = global_to_sensor_transform([0, 0, 0], [1, 0, 0, 0], [0, 0, 1.84], [1, 0, 0, 0])
        self.assertEqual(process_map_record([], "polygon", R, t, 0.0, 80.0), [])
        self.assertEqual(process_map_record([[0, 0]], "line", R, t, 0.0, 80.0), [])


if __name__ == "__main__":
    unittest.main()