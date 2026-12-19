from app.services.dataset_factory import DatasetFactory
from fastapi import APIRouter, Query

router = APIRouter()


# Plain `def` endpoints run in FastAPI's threadpool so blocking NuScenes I/O
# does not stall the event loop.
@router.get("/")
def get_scenes(dataset_type: str = Query(None)):
    adapter = DatasetFactory.get_adapter(dataset_type)
    return adapter.get_scenes()


@router.get("/{scene_name}/description")
def get_scene_description(scene_name: str, dataset_type: str = Query(None)):
    adapter = DatasetFactory.get_adapter(dataset_type)
    return adapter.get_scene_description(scene_name)


@router.get("/{scene_name}/samples")
def get_scene_samples(scene_name: str, dataset_type: str = Query(None)):
    adapter = DatasetFactory.get_adapter(dataset_type)
    return adapter.get_frame_samples(scene_name)