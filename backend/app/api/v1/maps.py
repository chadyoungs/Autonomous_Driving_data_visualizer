from typing import Optional

from app.services.dataset_factory import DatasetFactory
from config import settings
from fastapi import APIRouter, Query

router = APIRouter()


@router.get("/{sample_token}/geometry")
def get_map_geometry(
    sample_token: str,
    dataset_type: Optional[str] = Query(None),
    radius: float = Query(settings.MAP_RADIUS, ge=10.0, le=200.0),
    simplify: float = Query(settings.MAP_SIMPLIFY, ge=0.0, le=2.0),
    layers: Optional[str] = Query(None, description="comma separated nuScenes map layer names"),
):
    adapter = DatasetFactory.get_adapter(dataset_type)
    layer_tuple = None
    if layers:
        layer_tuple = tuple(item.strip() for item in layers.split(",") if item.strip())
    return adapter.get_map_geometry(
        sample_token,
        radius=float(radius),
        layers=layer_tuple,
        simplify=float(simplify),
    )