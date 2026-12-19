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
            }
        ]
        self.records = {
            "sample": {
                "samp1": {
                    "token": "samp1",
                    "data": {"LIDAR_TOP": "sd_lidar"},
                    "log_token": "log1",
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