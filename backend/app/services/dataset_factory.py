import threading

from app.core.exceptions import UnsupportedDatasetError
from app.services.adapters.base_adapter import BaseDatasetAdapter
from app.services.adapters.nuscenes_adapter import NuScenesAdapter
from config import settings


class DatasetFactory:
    """Returns cached adapter instances.

    Loading a NuScenes dataset parses all metadata tables, so adapters must be
    created once per process instead of once per request.
    """

    _adapters = {
        "nuscenes": NuScenesAdapter,
        # "kitti": KittiAdapter,
        # "waymo": WaymoAdapter,
        # "highd": HighDAdapter,
    }
    _instances: dict[str, BaseDatasetAdapter] = {}
    _lock = threading.Lock()

    @classmethod
    def get_adapter(cls, dataset_type: str | None = None) -> BaseDatasetAdapter:
        target_type = dataset_type or settings.DEFAULT_DATASET_TYPE
        adapter_cls = cls._adapters.get(target_type)
        if adapter_cls is None:
            raise UnsupportedDatasetError(target_type)

        with cls._lock:
            adapter = cls._instances.get(target_type)
            if adapter is None:
                adapter = adapter_cls()
                cls._instances[target_type] = adapter
        return adapter

    @classmethod
    def clear(cls) -> None:
        """Drop cached adapters (useful for tests and dataset reloads)."""
        with cls._lock:
            cls._instances.clear()