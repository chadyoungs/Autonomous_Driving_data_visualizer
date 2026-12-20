import json
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from app.core.exceptions import (
    CameraFileNotFoundError,
    DatasetNotFoundError,
    MapNotFoundError,
    PcdFileNotFoundError,
    SampleNotFoundError,
    SceneNotFoundError,
)
from app.schemas.box import BoundingBox3D
from app.services.adapters.base_adapter import BaseDatasetAdapter
from app.utils.map_geometry import (
    build_map_geometry_index,
    extract_record_geometries,
    global_to_sensor_transform,
    process_map_record,
)
from config import settings

# Vector map layers rendered by the frontend by default.
# `lane` / `lane_connector` are abstract lane-corridor polygons (short segments split at
# intersections that overlap each other and every other layer); real road geometry is
# already conveyed by `lane_divider` / `road_divider`, so these two are opt-in via the
# `layers` query parameter of the map endpoint.
DEFAULT_MAP_LAYERS: Tuple[str, ...] = (
    "drivable_area",
    "ped_crossing",
    "walkway",
    "stop_line",
    "road_divider",
    "lane_divider",
    "carpark_area",
)


class NuScenesAdapter(BaseDatasetAdapter):
    def __init__(self):
        if not os.path.isdir(settings.NUSCENES_DATA_DIR):
            raise DatasetNotFoundError(dataset_type="nuscenes")

        # Imported lazily so the rest of the app (and unit tests) can run without the devkit.
        from nuscenes.nuscenes import NuScenes

        self.nusc = NuScenes(
            version=settings.NUSCENES_VERSION,
            dataroot=settings.NUSCENES_DATA_DIR,
            verbose=False,
        )
        self.scene_name_map = {scene["name"]: scene for scene in self.nusc.scene}
        self._map_data_cache: Dict[str, dict] = {}
        self._map_index_cache: Dict[str, dict] = {}

    def _get_sample(self, sample_token: str) -> dict:
        try:
            return self.nusc.get("sample", sample_token)
        except KeyError:
            raise SampleNotFoundError(sample_token)

    def get_scenes(self) -> List[Dict[str, Any]]:
        return [
            {
                "scene_id": scene["token"],
                "name": scene["name"],
                "description": scene["description"],
                "nbr_samples": scene["nbr_samples"],
                "first_sample_token": scene["first_sample_token"],
            }
            for scene in self.nusc.scene
        ]

    def get_scene_description(self, scene_name: str) -> str:
        scene_rec = self.scene_name_map.get(scene_name)
        if scene_rec is None:
            raise SceneNotFoundError(scene_name=scene_name)
        return scene_rec["description"]

    def get_frame_samples(self, scene_name: str) -> List[Dict[str, Any]]:
        scene_rec = self.scene_name_map.get(scene_name)
        if scene_rec is None:
            raise SceneNotFoundError(scene_name=scene_name)

        sample_list = []
        current_token = scene_rec["first_sample_token"]
        while current_token != "":
            sample = self.nusc.get("sample", current_token)
            sample_list.append({"sample_token": sample["token"], "timestamp": sample["timestamp"]})
            current_token = sample["next"]

        return {
            "scene_name": scene_name,
            "total_frames": len(sample_list),
            "samples": sample_list,
        }

    @lru_cache(maxsize=settings.RAW_CACHE_MAX_SIZE)
    def get_point_cloud(self, sample_token: str) -> np.ndarray:
        sample = self._get_sample(sample_token)
        lidar_token = sample["data"]["LIDAR_TOP"]
        pcl_path = self.nusc.get_sample_data_path(lidar_token)

        if not os.path.exists(pcl_path):
            raise PcdFileNotFoundError(pcl_path)

        # nuScenes lidar .pcd.bin layout: per-point [x, y, z, intensity, ring_index]
        raw_points = np.fromfile(pcl_path, dtype=np.float32).reshape(-1, 5)
        return raw_points[:, :4]

    def get_camera_image_filepath(self, sample_token: str, cam_name: str):
        sample = self._get_sample(sample_token)
        cam_token = sample["data"].get(cam_name)
        if cam_token is None:
            raise CameraFileNotFoundError(sample_token=sample_token, cam_name=cam_name)

        sd_record = self.nusc.get("sample_data", cam_token)
        img_full_path = os.path.join(self.nusc.dataroot, sd_record["filename"])

        if not os.path.exists(img_full_path):
            raise CameraFileNotFoundError(sample_token=sample_token, cam_name=cam_name)

        return img_full_path

    def get_bounding_boxes(self, sample_token: str) -> List[BoundingBox3D]:
        sample = self._get_sample(sample_token)
        lidar_token = sample["data"]["LIDAR_TOP"]
        # Boxes are returned in the LIDAR_TOP sensor frame, matching the raw point cloud.
        _, boxes, _ = self.nusc.get_sample_data(lidar_token)

        result = []
        for box in boxes:
            result.append(
                BoundingBox3D(
                    token=box.token,
                    sample_annotation_token=getattr(box, "sample_annotation_token", None),
                    category_name=box.name,
                    translation=box.center.tolist(),
                    size=box.wlh.tolist(),  # [width, length, height]
                    rotation=box.orientation.elements.tolist(),  # [w, x, y, z]
                    num_lidar_pts=getattr(box, "num_lidar_pts", 0),
                )
            )
        return result

    def _load_map_data(self, map_name: str) -> dict:
        cached = self._map_data_cache.get(map_name)
        if cached is not None:
            return cached

        map_path = os.path.join(self.nusc.dataroot, "maps", "expansion", f"{map_name}.json")
        if not map_name or not os.path.exists(map_path):
            raise MapNotFoundError(map_name or "unknown")

        with open(map_path, "r", encoding="utf-8") as f:
            map_data = json.load(f)
        self._map_data_cache[map_name] = map_data
        self._map_index_cache[map_name] = build_map_geometry_index(map_data)
        return map_data

    def _get_map_geometry_index(self, map_name: str) -> dict:
        if map_name not in self._map_index_cache:
            self._load_map_data(map_name)
        return self._map_index_cache.get(map_name, {"lines": {}, "polygons": {}})

    @lru_cache(maxsize=settings.MAP_CACHE_MAX_SIZE)
    def get_map_geometry(
        self,
        sample_token: str,
        radius: float = settings.MAP_RADIUS,
        layers: Optional[Tuple[str, ...]] = None,
        simplify: float = settings.MAP_SIMPLIFY,
    ) -> Dict[str, Any]:
        sample = self._get_sample(sample_token)

        # The log record tells which map expansion covers this scene.
        # In nuScenes the log is linked via scene.log_token (sample has no log_token).
        scene = self.nusc.get("scene", sample["scene_token"])
        log = self.nusc.get("log", scene["log_token"])
        map_name = log.get("location", "")
        map_data = self._load_map_data(map_name)
        geometry_index = self._get_map_geometry_index(map_name)

        # Transform global map coordinates into the LIDAR_TOP sensor frame so the
        # map lines up with points and boxes of the same sample.
        lidar_sd = self.nusc.get("sample_data", sample["data"]["LIDAR_TOP"])
        cs_record = self.nusc.get("calibrated_sensor", lidar_sd["calibrated_sensor_token"])
        ego_pose = self.nusc.get("ego_pose", lidar_sd["ego_pose_token"])

        R, t = global_to_sensor_transform(
            ego_pose["translation"],
            ego_pose["rotation"],
            cs_record["translation"],
            cs_record["rotation"],
        )
        ground_z = float(ego_pose["translation"][2])

        layer_names = tuple(layers) if layers else DEFAULT_MAP_LAYERS
        features = []
        for layer in layer_names:
            for record in map_data.get(layer, []):
                for kind, coords in extract_record_geometries(record, geometry_index):
                    parts = process_map_record(
                        coords,
                        kind,
                        R,
                        t,
                        ground_z,
                        float(radius),
                        float(simplify),
                    )
                    for part in parts:
                        features.append({"layer": layer, **part})

        return {
            "sample_token": sample_token,
            "map_name": map_name,
            "radius": float(radius),
            "layers": list(layer_names),
            "features": features,
        }