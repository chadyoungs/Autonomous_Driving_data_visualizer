"""Geometry helpers for nuScenes vector maps.

nuScenes map layers live in the global (map) frame as 2D polygons / lines.
The visualizer renders everything in the lidar sensor frame, so map geometry
must be transformed with the per-sample ego pose and lidar calibration, then
clipped to a radius around the sensor to keep payloads small.
"""

from typing import List, Sequence, Tuple

import numpy as np

try:  # shapely ships with nuscenes-devkit, but keep the module importable without it
    from shapely.geometry import LineString, Point, Polygon
except ImportError:  # pragma: no cover
    LineString = Point = Polygon = None


def quaternion_to_rotation_matrix(q: Sequence[float]) -> np.ndarray:
    """Convert a [w, x, y, z] quaternion to a 3x3 rotation matrix."""
    w, x, y, z = (float(v) for v in q)
    n = w * w + x * x + y * y + z * z
    if n < 1e-12:
        return np.eye(3, dtype=np.float64)
    s = 2.0 / n
    wx, wy, wz = s * w * x, s * w * y, s * w * z
    xx, xy, xz = s * x * x, s * x * y, s * x * z
    yy, yz, zz = s * y * y, s * y * z, s * z * z
    return np.array(
        [
            [1.0 - (yy + zz), xy - wz, xz + wy],
            [xy + wz, 1.0 - (xx + zz), yz - wx],
            [xz - wy, yz + wx, 1.0 - (xx + yy)],
        ],
        dtype=np.float64,
    )


def global_to_sensor_transform(
    ego_translation: Sequence[float],
    ego_rotation: Sequence[float],
    cs_translation: Sequence[float],
    cs_rotation: Sequence[float],
) -> Tuple[np.ndarray, np.ndarray]:
    """Return (R, t) such that p_sensor = R @ p_global + t.

    ego_*: ego pose in the global frame (nuScenes `ego_pose` record)
    cs_*: lidar sensor pose in the ego frame (`calibrated_sensor` record)
    """
    R_ego = quaternion_to_rotation_matrix(ego_rotation)
    R_cs = quaternion_to_rotation_matrix(cs_rotation)
    t_ego = np.asarray(ego_translation, dtype=np.float64)
    t_cs = np.asarray(cs_translation, dtype=np.float64)

    R = R_cs.T @ R_ego.T
    t = -(R_cs.T @ (R_ego.T @ t_ego + t_cs))
    return R, t


def _iter_geometry_parts(geom) -> List[Tuple[str, np.ndarray]]:
    """Flatten shapely geometry into [(kind, xy_points)] parts."""
    if geom is None or geom.is_empty:
        return []
    geom_type = geom.geom_type
    if geom_type == "Polygon":
        return [("polygon", np.asarray(geom.exterior.coords)[:, :2])]
    if geom_type == "MultiPolygon":
        parts = []
        for sub in geom.geoms:
            parts.extend(_iter_geometry_parts(sub))
        return parts
    if geom_type == "LineString":
        return [("line", np.asarray(geom.coords)[:, :2])]
    if geom_type == "MultiLineString":
        return [("line", np.asarray(sub.coords)[:, :2]) for sub in geom.geoms]
    if geom_type == "GeometryCollection":
        parts = []
        for sub in geom.geoms:
            parts.extend(_iter_geometry_parts(sub))
        return parts
    return []  # points / collections without linear parts are ignored


def build_map_geometry_index(map_data: dict) -> dict:
    """Index the shared geometry layers of a nuScenes map expansion JSON (v1.3+).

    Real `maps/expansion/{location}.json` files do not inline coordinates on every
    layer record. Instead they contain three geometry tables:
      * `node`:    {token, x, y}
      * `line`:    {token, node_tokens: [...]}
      * `polygon`: {token, exterior_node_tokens: [...], holes: [{node_tokens: [...]}]}
    and layer records (`drivable_area`, `lane`, `road_divider`, ...) point at them
    through `polygon_token` / `polygon_tokens` / `line_token`.

    Legacy / hand-written maps that inline a `polygon` / `line` on each record
    produce an empty index and are handled directly by `extract_record_geometries`.
    """
    nodes = {}
    for node in map_data.get("node", []) or []:
        token = node.get("token")
        if token is not None and "x" in node and "y" in node:
            nodes[token] = [node["x"], node["y"]]

    lines = {}
    for line in map_data.get("line", []) or []:
        token = line.get("token")
        if token is None:
            continue
        coords = [nodes[t] for t in line.get("node_tokens", []) or [] if t in nodes]
        if len(coords) >= 2:
            lines[token] = coords

    polygons = {}
    for poly in map_data.get("polygon", []) or []:
        token = poly.get("token")
        if token is None:
            continue
        exterior = [nodes[t] for t in poly.get("exterior_node_tokens", []) or [] if t in nodes]
        if len(exterior) < 3:
            continue
        holes = []
        for hole in poly.get("holes", []) or []:
            hole_coords = [nodes[t] for t in hole.get("node_tokens", []) or [] if t in nodes]
            if len(hole_coords) >= 3:
                hole_coords.append(hole_coords[0])  # close the ring for line rendering
                holes.append(hole_coords)
        polygons[token] = {"exterior": exterior, "holes": holes}

    return {"lines": lines, "polygons": polygons}


def extract_record_geometries(record: dict, index: dict) -> List[Tuple[str, Sequence[Sequence[float]]]]:
    """Resolve one map layer record into [(kind, 2D coords)] parts.

    Supports both the tokenized nuScenes map format and legacy inline
    `polygon` / `line` records.
    """
    result: List[Tuple[str, Sequence[Sequence[float]]]] = []
    polygons = index.get("polygons", {}) if index else {}
    lines = index.get("lines", {}) if index else {}

    polygon_tokens = []
    if record.get("polygon_tokens"):
        polygon_tokens.extend(record["polygon_tokens"])
    elif record.get("polygon_token"):
        polygon_tokens.append(record["polygon_token"])
    for token in polygon_tokens:
        poly = polygons.get(token)
        if not poly:
            continue
        result.append(("polygon", poly["exterior"]))
        for hole in poly.get("holes", []):
            result.append(("line", hole))

    line_token = record.get("line_token")
    if line_token:
        line = lines.get(line_token)
        if line:
            result.append(("line", line))

    # Legacy inline geometry (ignored when a token reference was present).
    if not polygon_tokens and record.get("polygon"):
        result.append(("polygon", record["polygon"]))
    if not line_token and record.get("line"):
        result.append(("line", record["line"]))

    return result


def process_map_record(
    coords: Sequence[Sequence[float]],
    kind: str,
    R: np.ndarray,
    t: np.ndarray,
    ground_z: float,
    radius: float,
    simplify: float = 0.2,
) -> List[dict]:
    """Transform one map polygon / line from the global frame to the sensor frame.

    :param coords: 2D global coordinates [[x, y], ...]
    :param kind: "polygon" or "line"
    :param R, t: global->sensor transform from `global_to_sensor_transform`
    :param ground_z: z of the map plane in the global frame (ego pose z)
    :param radius: clip radius around the sensor (meters)
    :param simplify: polygon simplification tolerance (meters), 0 disables
    :return: list of {"kind": ..., "points": [[x, y, z], ...]} parts
    """
    arr = np.asarray(coords, dtype=np.float64)
    if arr.ndim != 2 or len(arr) < 2:
        return []

    world = np.empty((len(arr), 3), dtype=np.float64)
    world[:, :2] = arr[:, :2]
    world[:, 2] = ground_z
    sensor = world @ R.T + t

    # The map plane is flat in 3D, so z is an affine function of (x, y).
    # Fit it once so z can be restored after 2D clipping / simplification.
    design = np.column_stack([sensor[:, 0], sensor[:, 1], np.ones(len(sensor))])
    plane_coeffs, *_ = np.linalg.lstsq(design, sensor[:, 2], rcond=None)
    a, b, c = (float(v) for v in plane_coeffs)

    if Polygon is not None and radius > 0:
        if kind == "polygon":
            geom = Polygon(sensor[:, :2])
            if not geom.is_valid:
                geom = geom.buffer(0)
        else:
            geom = LineString(sensor[:, :2])

        clip_disk = Point(0.0, 0.0).buffer(radius)
        clipped = geom.intersection(clip_disk)
        if clipped.is_empty:
            return []
        if simplify and simplify > 0:
            clipped = clipped.simplify(simplify, preserve_topology=True)
        parts = _iter_geometry_parts(clipped)
    else:
        parts = [(kind, sensor[:, :2])]

    result = []
    for part_kind, xy in parts:
        if len(xy) < 2:
            continue
        z = xy[:, 0] * a + xy[:, 1] * b + c
        pts = np.column_stack([xy, z])
        result.append(
            {
                "kind": part_kind,
                "points": [[round(float(v), 2) for v in row] for row in pts],
            }
        )
    return result