import numpy as np

# Column layout of the binary point cloud payload (little-endian float32).
POINT_FIELDS = ("x", "y", "z", "intensity", "r", "g", "b", "cluster_id", "is_ground")
POINT_STRIDE = len(POINT_FIELDS)


class BinarySerializer:
    @staticmethod
    def pack_point_cloud(points: np.ndarray) -> bytes:
        """Pack an (N, 9) array [x, y, z, intensity, r, g, b, cluster_id, is_ground] to bytes."""
        if points.ndim != 2 or points.shape[1] != POINT_STRIDE:
            raise ValueError(f"expected (N, {POINT_STRIDE}) point array, got {points.shape}")
        if points.dtype != np.float32:
            points = points.astype(np.float32)
        points = np.ascontiguousarray(points)
        return points.tobytes()