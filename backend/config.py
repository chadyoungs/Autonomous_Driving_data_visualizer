import os

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(case_sensitive=True, env_file=".env", extra="ignore")

    PROJECT_NAME: str = "AD Data Visualization API"
    VERSION: str = "1.1.0"
    API_V1_STR: str = "/api/v1"
    DEFAULT_DATASET_TYPE: str = "nuscenes"

    NUSCENES_DATA_DIR: str = "/data/nuscenes"
    NUSCENES_VERSION: str = "v1.0-mini"

    # Caching
    RAW_CACHE_MAX_SIZE: int = 64  # raw point clouds cached per adapter
    POINTCLOUD_CACHE_MAX_SIZE: int = 64  # processed point cloud responses
    MAP_CACHE_MAX_SIZE: int = 128  # per-sample map geometry responses

    # Point cloud pipeline defaults
    POINTCLOUD_MIN_RANGE: float = 1.0
    POINTCLOUD_MAX_RANGE: float = 50.0
    POINTCLOUD_VOXEL_SIZE: float = 0.3
    POINTCLOUD_MAX_POINTS: int = 100000
    GROUND_RANSAC_THRESHOLD: float = 0.2
    GROUND_RANSAC_ITERS: int = 60
    GROUND_MAX_TILT_DEG: float = 20.0
    CLUSTER_EPS: float = 0.6
    CLUSTER_MIN_SAMPLES: int = 6
    CLUSTER_VOXEL_SIZE: float = 0.25

    # Vector map defaults
    MAP_RADIUS: float = 80.0
    MAP_SIMPLIFY: float = 0.2


settings = Settings()

# Keep plain env-var override working for deployments that do not use a .env file.
if os.getenv("NUSCENES_DATA_DIR"):
    settings.NUSCENES_DATA_DIR = os.environ["NUSCENES_DATA_DIR"]