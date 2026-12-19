import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.v1 import maps, pointclouds
from app.services.dataset_factory import DatasetFactory
from tests.test_pcd_pipeline import make_synthetic_cloud


class FakeAdapter:
    def get_point_cloud(self, sample_token):
        return make_synthetic_cloud()

    def get_map_geometry(self, sample_token, radius=80.0, layers=None, simplify=0.2):
        return {
            "sample_token": sample_token,
            "map_name": "fake-map",
            "radius": radius,
            "layers": list(layers or []),
            "features": [],
        }


class ApiWiringTest(unittest.TestCase):
    def test_pointcloud_endpoint_runs_pipeline_and_sets_headers(self):
        with patch.object(DatasetFactory, "get_adapter", return_value=FakeAdapter()):
            response = pointclouds.get_point_cloud_binary(
                sample_token="unit-test-token-pc",
                dataset_type="fake",
                min_range=1.0,
                max_range=50.0,
                voxel_size=0.3,
                ground=True,
                cluster=True,
            )

        headers = response.headers
        self.assertEqual(headers["x-point-stride"], "9")
        self.assertEqual(
            headers["x-point-fields"],
            "x,y,z,intensity,r,g,b,cluster_id,is_ground",
        )
        count = int(headers["x-point-count"])
        self.assertGreater(count, 0)
        self.assertGreater(int(headers["x-ground-count"]), 0)
        self.assertGreaterEqual(int(headers["x-cluster-count"]), 2)
        self.assertEqual(len(response.body), count * 9 * 4)

    def test_map_endpoint_parses_layers_and_passes_params(self):
        with patch.object(DatasetFactory, "get_adapter", return_value=FakeAdapter()):
            result = maps.get_map_geometry(
                sample_token="unit-test-token-map",
                dataset_type="fake",
                radius=30.0,
                simplify=0.1,
                layers="lane, road_divider",
            )
        self.assertEqual(result["radius"], 30.0)
        self.assertEqual(result["layers"], ["lane", "road_divider"])
        self.assertEqual(result["map_name"], "fake-map")


if __name__ == "__main__":
    unittest.main()