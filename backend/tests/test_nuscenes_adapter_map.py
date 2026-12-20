import json
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.exceptions import MapNotFoundError, SampleNotFoundError
from app.services.adapters.nuscenes_adapter import NuScenesAdapter
from config import settings


class FakeNuScenes:
    """Minimal stand-in for nuscenes.nuscenes.NuScenes covering the adapter's record lookups."""

    def __init__(self, version, dataroot, verbose=False):
        self.dataroot = dataroot
        self.scene = [
            {
                "token": "scene1",
                "name": "scene-0001",
                "description": "test scene",
                "nbr_samples": 1,
                "first_sample_token": "samp1",
                "log_token": "log1",
            }
        ]
        self.records = {
            "scene": {
                "scene1": {
                    "token": "scene1",
                    "name": "scene-0001",
                    "log_token": "log1",
                    "first_sample_token": "samp1",
                }
            },
            "sample": {
                "samp1": {
                    "token": "samp1",
                    "data": {"LIDAR_TOP": "sd_lidar"},
                    "scene_token": "scene1",
                    "next": "",
                    "timestamp": 1000,
                }
            },
            "log": {"log1": {"token": "log1", "location": "boston-seaport"}},
            "sample_data": {
                "sd_lidar": {
                    "token": "sd_lidar",
                    "calibrated_sensor_token": "cs1",
                    "ego_pose_token": "pose1",
                }
            },
            "calibrated_sensor": {"cs1": {"translation": [0, 0, 1.84], "rotation": [1, 0, 0, 0]}},
            "ego_pose": {"pose1": {"translation": [0, 0, 0], "rotation": [1, 0, 0, 0]}},
        }

    def get(self, table, token):
        try:
            return self.records[table][token]
        except KeyError:
            raise KeyError(token)

    def get_sample_data_path(self, token):
        return os.path.join(self.dataroot, "samples", "LIDAR_TOP", f"{token}.pcd.bin")


class NuScenesAdapterMapTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        maps_dir = os.path.join(self.tmpdir.name, "maps", "expansion")
        os.makedirs(maps_dir)
        with open(os.path.join(maps_dir, "boston-seaport.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "drivable_area": [{"polygon": [[-10, -10], [10, -10], [10, 10], [-10, 10], [-10, -10]]}],
                    "lane": [{"polygon": [[0, 0], [20, 0], [20, 2], [0, 2], [0, 0]]}],
                    "road_divider": [{"line": [[-30, 0], [30, 0]]}],
                    "lane_divider": [{"line": [[500, 500], [510, 510]]}],
                },
                f,
            )

        fake_pkg = types.ModuleType("nuscenes")
        fake_mod = types.ModuleType("nuscenes.nuscenes")
        fake_mod.NuScenes = FakeNuScenes
        fake_pkg.nuscenes = fake_mod
        self.fake_modules = {"nuscenes": fake_pkg, "nuscenes.nuscenes": fake_mod}

        with patch.object(settings, "NUSCENES_DATA_DIR", self.tmpdir.name), patch.dict(
            sys.modules, self.fake_modules
        ):
            self.adapter = NuScenesAdapter()

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_scene_metadata(self):
        scenes = self.adapter.get_scenes()
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["name"], "scene-0001")
        self.assertEqual(self.adapter.get_frame_samples("scene-0001")["total_frames"], 1)

    def test_map_geometry_transforms_and_filters_layers(self):
        result = self.adapter.get_map_geometry(
            "samp1",
            radius=50.0,
            layers=("drivable_area", "road_divider", "lane_divider"),
            simplify=0.1,
        )
        self.assertEqual(result["map_name"], "boston-seaport")
        self.assertEqual(result["layers"], ["drivable_area", "road_divider", "lane_divider"])

        layers = [feature["layer"] for feature in result["features"]]
        self.assertIn("drivable_area", layers)
        self.assertIn("road_divider", layers)
        self.assertNotIn("lane_divider", layers)  # clipped away, it is ~700 m from the sensor

        polygon_feature = next(f for f in result["features"] if f["layer"] == "drivable_area")
        self.assertEqual(polygon_feature["kind"], "polygon")
        pts = polygon_feature["points"]
        self.assertTrue(all(abs(p[2] + 1.84) < 0.02 for p in pts))

        line_feature = next(f for f in result["features"] if f["layer"] == "road_divider")
        self.assertEqual(line_feature["kind"], "line")
        self.assertTrue(all(abs(p[2] + 1.84) < 0.02 for p in line_feature["points"]))

    def test_default_layers_include_drivable_area(self):
        result = self.adapter.get_map_geometry("samp1", radius=20.0)
        self.assertIn("drivable_area", result["layers"])
        self.assertGreater(len(result["features"]), 0)

    def test_tokenized_map_expansion_format(self):
        """Real nuScenes map expansion JSON (v1.3+) stores geometry in node/line/polygon tables."""
        maps_dir = os.path.join(self.tmpdir.name, "maps", "expansion")
        with open(os.path.join(maps_dir, "boston-seaport.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": "1.3",
                    "node": [
                        {"token": "n1", "x": -10.0, "y": -10.0},
                        {"token": "n2", "x": 10.0, "y": -10.0},
                        {"token": "n3", "x": 10.0, "y": 10.0},
                        {"token": "n4", "x": -10.0, "y": 10.0},
                        {"token": "n5", "x": 0.0, "y": 0.0},
                        {"token": "n6", "x": 20.0, "y": 0.0},
                        {"token": "n7", "x": 20.0, "y": 2.0},
                        {"token": "n8", "x": 0.0, "y": 2.0},
                        {"token": "n9", "x": -3.0, "y": 0.0},
                        {"token": "n10", "x": 3.0, "y": 0.0},
                        {"token": "n11", "x": 500.0, "y": 500.0},
                        {"token": "n12", "x": 510.0, "y": 510.0},
                    ],
                    "line": [
                        {"token": "line_divider", "node_tokens": ["n9", "n10"]},
                        {"token": "line_far", "node_tokens": ["n11", "n12"]},
                    ],
                    "polygon": [
                        {
                            "token": "poly_drivable_a",
                            "exterior_node_tokens": ["n1", "n2", "n3", "n4"],
                            "holes": [{"node_tokens": ["n5", "n6", "n7", "n8"], "hole_token": "h1"}],
                        },
                        {
                            "token": "poly_lane",
                            "exterior_node_tokens": ["n5", "n6", "n7", "n8"],
                            "holes": [],
                        },
                    ],
                    "drivable_area": [
                        {"token": "da1", "polygon_tokens": ["poly_drivable_a", "poly_lane"]}
                    ],
                    "lane": [{"token": "lane1", "polygon_token": "poly_lane"}],
                    "road_divider": [{"token": "rd1", "line_token": "line_divider"}],
                    "lane_divider": [{"token": "ld1", "line_token": "line_far"}],
                },
                f,
            )

        self.adapter._map_data_cache.clear()
        self.adapter._map_index_cache.clear()
        self.adapter.get_map_geometry.cache_clear()

        result = self.adapter.get_map_geometry(
            "samp1", radius=50.0, layers=("drivable_area", "lane", "road_divider", "lane_divider"), simplify=0.1
        )
        layers = [feature["layer"] for feature in result["features"]]
        self.assertIn("drivable_area", layers)
        self.assertIn("lane", layers)
        self.assertIn("road_divider", layers)
        self.assertNotIn("lane_divider", layers)

        drivable = [f for f in result["features"] if f["layer"] == "drivable_area"]
        # Two referenced polygons -> at least two polygon features.
        self.assertGreaterEqual(sum(1 for f in drivable if f["kind"] == "polygon"), 2)
        pts = next(f["points"] for f in drivable if f["kind"] == "polygon")
        self.assertTrue(all(abs(p[2] + 1.84) < 0.02 for p in pts))

        divider = next(f for f in result["features"] if f["layer"] == "road_divider")
        self.assertEqual(divider["kind"], "line")
        self.assertGreaterEqual(len(divider["points"]), 2)

    def test_missing_map_raises(self):
        self.adapter.nusc.records["log"]["log1"]["location"] = "missing-map"
        self.adapter.get_map_geometry.cache_clear()
        with self.assertRaises(MapNotFoundError):
            self.adapter.get_map_geometry("samp1")

    def test_missing_sample_raises(self):
        with self.assertRaises(SampleNotFoundError):
            self.adapter.get_point_cloud("nope")
        with self.assertRaises(SampleNotFoundError):
            self.adapter.get_map_geometry("nope")


if __name__ == "__main__":
    unittest.main()