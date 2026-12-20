# Autonomous Driving Data Visualizer

A lightweight web application for browsing and visualizing autonomous driving datasets, with a focus on NuScenes scenes (LiDAR point clouds, 3D bounding boxes, vector maps, and synchronized camera views).

The project is split into:

- a FastAPI backend that exposes dataset metadata, processed point clouds, vector map geometry and frame data
- a Vite + Three.js frontend that renders the 3D scene and UI
- optional Docker-based deployment for server-side hosting

![screenshot](./screenshot.png)

*Screenshot rendered from a synthetic demo scene: cluster-colored point cloud (RANSAC ground + DBSCAN clusters), vector map layers, 3D bounding boxes, and six camera views.*

## Features

- Browse available NuScenes scenes (scene selector in the control bar, `?scene=` URL parameter supported)
- Scene description
- Load per-scene sample frames and step / play through them
- LiDAR point cloud pipeline: range filter, RANSAC ground segmentation, DBSCAN clustering, cluster coloring, voxel downsampling
- Point cloud coloring modes: cluster, height, intensity, ground
- 3D bounding boxes for each frame (wireframe + category label)
- nuScenes vector map layers rendered on the ground and aligned with the current frame (drivable area, lanes, crosswalks, walkways, stop lines, dividers, car parks)
- 6 synchronized camera views per sample
- Per-frame stats: point count, ground ratio, cluster count, map name
- Todo:
  - support bev feature
  - support can bus data
  - support prediction boxes

## Tech Stack

### Backend
- Python 3.10+
- FastAPI
- NuScenes devkit
- NumPy / scikit-learn / Shapely

### Frontend
- JavaScript (ES modules)
- Vite
- Three.js
- Nginx for serving the production build

## Project Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── api/v1/            # scenes, pointclouds, maps, boxes, images
│   │   ├── core/
│   │   ├── schemas/
│   │   ├── services/
│   │   │   └── adapters/      # dataset adapters (NuScenes)
│   │   └── utils/
│   │       ├── pcd/           # point cloud pipeline steps
│   │       ├── map_geometry.py
│   │       └── binary_serializer.py
│   ├── tests/
│   ├── config.py
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── core/              # Viewer3D, PointCloud/Box/Map managers, CoordinateTransformer
│   │   ├── services/
│   │   ├── static/
│   │   ├── styles/
│   │   ├── ui/
│   │   ├── utils/
│   │   └── main.js
│   ├── tests/
│   ├── index.html
│   ├── vite.config.js
│   ├── nginx.conf
│   ├── package.json
│   └── Dockerfile
├── docker-compose.yml
└── README.md
```

## Architecture Overview

### Backend API
The FastAPI service exposes dataset endpoints under `/api/v1`:

- `GET /api/v1/scenes`
- `GET /api/v1/scenes/{scene_name}/description`
- `GET /api/v1/scenes/{scene_name}/samples`
- `GET /api/v1/pointclouds/{sample_token}/binary`
- `GET /api/v1/maps/{sample_token}/geometry`
- `GET /api/v1/boxes/{sample_token}`
- `GET /api/v1/images/{sample_token}/{cam_name}`

The backend uses an adapter pattern so additional dataset backends can be added later. Right now the default and only active backend is NuScenes. Adapter instances are cached per process.

### Point cloud pipeline

`backend/app/utils/pcd/` implements `FlexiblePcdPipeline` with pluggable steps. The default chain used by `/pointclouds/{sample_token}/binary` is:

1. `DistanceFilter` — keep points in `[min_range, max_range]` around the sensor
2. `RANSACGroundSegmenter` — seeded RANSAC with a near-horizontal plane prior and least-squares refit
3. `DBSCANClusterer` — DBSCAN on voxel-downsampled non-ground points, labels propagated back to all points
4. `ClusterColorizer` — gray ground, dark noise, per-cluster palette colors
5. `VoxelDownsampler` — one point per voxel for rendering

Query parameters (all optional):

| Parameter | Default | Meaning |
| --- | --- | --- |
| `min_range` | `1.0` | minimum horizontal distance in meters |
| `max_range` | `50.0` | maximum horizontal distance in meters |
| `voxel_size` | `0.3` | output voxel size in meters (`0` disables downsampling) |
| `ground` | `true` | run RANSAC ground segmentation |
| `cluster` | `true` | run DBSCAN clustering and cluster coloring |

Response: little-endian float32 array, 9 columns per point
`[x, y, z, intensity, r, g, b, cluster_id, is_ground]` in the `LIDAR_TOP` sensor frame.
Metadata is returned in headers: `X-Point-Count`, `X-Point-Stride`, `X-Point-Fields`, `X-Ground-Count`, `X-Cluster-Count`.

### Vector maps

`GET /api/v1/maps/{sample_token}/geometry` reads the nuScenes map expansion JSON for the scene's `log.location`, transforms the layers into the current sample's `LIDAR_TOP` sensor frame with the ego pose + lidar calibration, clips them to a radius and simplifies the geometry.

Query parameters: `radius` (default `80`), `simplify` (default `0.2`), `layers` (comma separated layer names; defaults to `drivable_area,lane,lane_connector,ped_crossing,walkway,stop_line,road_divider,lane_divider,carpark_area`).

### Frontend
The frontend loads scene metadata from the backend, then fetches per-frame point clouds, boxes, map geometry and camera imagery in parallel, and renders the corresponding 3D scene in the browser. Only the latest requested frame is kept, so playback never blocks or races on stale responses.

## Prerequisites

- A NuScenes dataset available locally (metadata, `samples/LIDAR_TOP`, `samples/CAM_*`, `maps/expansion`)
- Python 3.10+ and Node.js 18+

## Configuration

Environment variables (also readable from `backend/.env`):

- `NUSCENES_DATA_DIR` (default: `/data/nuscenes`)
- `NUSCENES_VERSION` (default: `v1.0-mini`)
- `DEFAULT_DATASET_TYPE` (default: `nuscenes`)

## Local Development (venv + npm)

Backend:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd backend
NUSCENES_DATA_DIR=/path/to/nuscenes NUSCENES_VERSION=v1.0-mini \
  uvicorn main:app --reload --port 8000
```

Frontend (in another terminal):

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://localhost:8000` (see `frontend/vite.config.js`).

## Tests

```bash
# backend (pipeline, map geometry, API wiring)
python -m unittest discover -s backend/tests -v

# frontend (box transform, point cloud color modes)
cd frontend && npm test
```

## Docker (optional)

From the repository root, use the deploy script — it always rebuilds both images from the current working tree before starting the stack:

```bash
./scripts/deploy.sh
```

The equivalent manual command (note that **`--build` is required**; plain `docker-compose up` reuses the existing image and will NOT pick up code changes):

```bash
docker-compose up -d --build --remove-orphans
```

After deploying, verify the running backend and frontend commits:

```bash
curl http://localhost:8000/health
# {"status":"ok","commit":"<short git commit>"}
curl http://localhost/version.json
# {"commit":"<short git commit>"}
```

`deploy.sh` passes the current git commit into both images as `GIT_COMMIT`. The backend exposes it at `/health`, so you can confirm the container is running the code you just built. If you only changed one side, rebuild that service individually:

```bash
docker-compose build backend && docker-compose up -d backend
docker-compose build frontend && docker-compose up -d frontend
```

- Services: backend on `http://localhost:8000`, frontend on `http://localhost` (Nginx proxies `/api/v1/` to the backend).
- Dataset mount: defaults to `/mnt/sdb/datasets/nuscenes-data/nuscenes:/data/nuscenes:ro`. Override with an environment variable or a `.env` file in the repo root:

```dotenv
NUSCENES_DATA_DIR=/path/to/your/nuscenes
NUSCENES_VERSION=v1.0-mini
```

- Build contexts use `backend/.dockerignore` and `frontend/.dockerignore` so host `node_modules`, `dist`, `.venv`, and `__pycache__` never leak into the images.
- After a rebuild, do a hard refresh in the browser (Cmd/Ctrl+Shift+R) to discard cached old JS bundles.
- The box-alignment audit script is baked into the backend image, so it can also run against the mounted dataset directly:

```bash
docker exec vis_backend python scripts/audit_box_alignment.py \
  --dataroot /data/nuscenes --version v1.0-mini --scene scene-0061 --max-frames 5
```