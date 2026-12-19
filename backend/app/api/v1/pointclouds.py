from functools import lru_cache

import numpy as np
from app.services.dataset_factory import DatasetFactory
from app.utils.binary_serializer import POINT_FIELDS, POINT_STRIDE, BinarySerializer
from app.utils.pcd.pcd_processor import FlexiblePcdPipeline
from app.utils.pcd.pcd_utils import (
    ClusterColorizer,
    DBSCANClusterer,
    DistanceFilter,
    RANSACGroundSegmenter,
    VoxelDownsampler,
)
from config import settings
from fastapi import APIRouter, Query, Response

router = APIRouter()


@lru_cache(maxsize=settings.POINTCLOUD_CACHE_MAX_SIZE)
def _process_point_cloud(
    sample_token: str,
    dataset_type: str,
    min_range: float,
    max_range: float,
    voxel_size: float,
    use_ground: bool,
    use_cluster: bool,
) -> tuple[bytes, dict]:
    """Run the full point cloud pipeline and cache the packed response per sample/params."""
    adapter = DatasetFactory.get_adapter(dataset_type)
    raw_points = adapter.get_point_cloud(sample_token)

    pipeline = FlexiblePcdPipeline()
    pipeline.add_step(DistanceFilter(min_range=min_range, max_range=max_range))
    if use_ground:
        pipeline.add_step(
            RANSACGroundSegmenter(
                ransac_threshold=settings.GROUND_RANSAC_THRESHOLD,
                n_iter=settings.GROUND_RANSAC_ITERS,
                max_tilt_deg=settings.GROUND_MAX_TILT_DEG,
            )
        )
    if use_cluster:
        pipeline.add_step(
            DBSCANClusterer(
                eps=settings.CLUSTER_EPS,
                min_samples=settings.CLUSTER_MIN_SAMPLES,
                voxel_size=settings.CLUSTER_VOXEL_SIZE,
            )
        )
        pipeline.add_step(ClusterColorizer())
    if voxel_size and voxel_size > 0:
        pipeline.add_step(VoxelDownsampler(voxel_size=voxel_size))

    pcd = pipeline.run(raw_points)
    payload = BinarySerializer.pack_point_cloud(pcd.to_array())

    cluster_mask = pcd.cluster_ids >= 0
    stats = {
        "count": int(len(pcd.xyz)),
        "ground": int(np.count_nonzero(pcd.ground_mask)),
        "clusters": int(np.unique(pcd.cluster_ids[cluster_mask]).size) if np.any(cluster_mask) else 0,
    }
    return payload, stats


@router.get("/{sample_token}/binary")
def get_point_cloud_binary(
    sample_token: str,
    dataset_type: str | None = Query(None),
    min_range: float = Query(settings.POINTCLOUD_MIN_RANGE, ge=0.0, le=10.0),
    max_range: float = Query(settings.POINTCLOUD_MAX_RANGE, ge=1.0, le=200.0),
    voxel_size: float = Query(settings.POINTCLOUD_VOXEL_SIZE, ge=0.0, le=2.0),
    ground: bool = Query(True, description="run RANSAC ground segmentation"),
    cluster: bool = Query(True, description="run DBSCAN clustering and cluster coloring"),
):
    payload, stats = _process_point_cloud(
        sample_token,
        dataset_type or settings.DEFAULT_DATASET_TYPE,
        float(min_range),
        float(max_range),
        float(voxel_size),
        bool(ground),
        bool(cluster),
    )
    headers = {
        "X-Point-Count": str(stats["count"]),
        "X-Point-Stride": str(POINT_STRIDE),
        "X-Point-Fields": ",".join(POINT_FIELDS),
        "X-Ground-Count": str(stats["ground"]),
        "X-Cluster-Count": str(stats["clusters"]),
        "Cache-Control": "no-store",
    }
    return Response(content=payload, media_type="application/octet-stream", headers=headers)