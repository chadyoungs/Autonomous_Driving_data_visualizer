import * as THREE from 'three';
import { CoordinateTransformer } from './CoordinateTransformer.js';
import { MAP_PALETTE } from '../utils/ColorMap.js';

const DEFAULT_MAP_COLOR = 0x9fb3c8;
const GROUND_LIFT = 0.03; // lift slightly to avoid z-fighting with ground points

// All polygon layers are rendered as translucent filled areas. Drawing their outlines
// produces a tangle of large rectangles/lines (drivable areas span the whole scene, lanes
// are many short polygons split at intersections), which hides the point cloud.
const FILL_OPACITY = {
  drivable_area: 0.06,
  walkway: 0.10,
  lane: 0.16,
  lane_connector: 0.18,
  carpark_area: 0.12,
  ped_crossing: 0.35,
  stop_line: 0.35
};

/*
 * Renders nuScenes vector map layers (already transformed to the sensor frame by the backend).
 * Segments of each layer are merged into a single LineSegments draw call.
 */
export class MapManager {
  constructor(scene) {
    this.scene = scene;
    this.group = new THREE.Group();
    this.group.name = 'vector-map';
    this.scene.add(this.group);
    this.visible = true;
  }

  updateMap(mapData) {
    this.clear();
    const features = mapData?.features;
    if (!Array.isArray(features) || features.length === 0) return;

    const layerSegments = new Map();
    const layerFillPolygons = new Map();
    for (const feature of features) {
      const pts = feature.points;
      if (!Array.isArray(pts) || pts.length < 2) continue;

      const threePts = pts.map(p => CoordinateTransformer.transformPosition(p[0], p[1], p[2]));
      const isPolygon = feature.kind === 'polygon';

      if (isPolygon) {
        // Drop the duplicated closing vertex before triangulation.
        let contour = threePts;
        if (contour.length >= 2) {
          const first = contour[0];
          const last = contour[contour.length - 1];
          if (Math.abs(first.x - last.x) < 1e-6 && Math.abs(first.z - last.z) < 1e-6) {
            contour = contour.slice(0, -1);
          }
        }
        if (contour.length >= 3) {
          let polygons = layerFillPolygons.get(feature.layer);
          if (!polygons) {
            polygons = [];
            layerFillPolygons.set(feature.layer, polygons);
          }
          polygons.push(contour);
        }
        continue;
      }

      const segCount = isPolygon ? threePts.length : threePts.length - 1;

      let segs = layerSegments.get(feature.layer);
      if (!segs) {
        segs = [];
        layerSegments.set(feature.layer, segs);
      }

      for (let i = 0; i < segCount; i++) {
        const a = threePts[i];
        const b = threePts[(i + 1) % threePts.length];
        segs.push(a.x, a.y + GROUND_LIFT, a.z, b.x, b.y + GROUND_LIFT, b.z);
      }
    }

    for (const [layer, polygons] of layerFillPolygons) {
      const positions = [];
      const indices = [];
      for (const contour of polygons) {
        const base = positions.length / 3;
        const shapePts = contour.map(p => new THREE.Vector2(p.x, p.z));
        const faces = THREE.ShapeUtils.triangulateShape(shapePts, []);
        if (faces.length === 0) continue;
        for (const p of contour) {
          positions.push(p.x, p.y + GROUND_LIFT - 0.01, p.z);
        }
        for (const [a, b, c] of faces) {
          indices.push(base + a, base + b, base + c);
        }
      }
      if (positions.length === 0) continue;
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(positions), 3));
      geometry.setIndex(indices);
      const material = new THREE.MeshBasicMaterial({
        color: MAP_PALETTE[layer] ?? DEFAULT_MAP_COLOR,
        transparent: true,
        opacity: FILL_OPACITY[layer] ?? 0.15,
        depthWrite: false,
        side: THREE.DoubleSide
      });
      const mesh = new THREE.Mesh(geometry, material);
      mesh.name = `map-${layer}`;
      mesh.renderOrder = 1;
      this.group.add(mesh);
    }

    for (const [layer, segs] of layerSegments) {
      if (segs.length === 0) continue;
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(segs), 3));
      const material = new THREE.LineBasicMaterial({
        color: MAP_PALETTE[layer] ?? DEFAULT_MAP_COLOR,
        transparent: true,
        opacity: 0.9,
        depthWrite: false
      });
      const lines = new THREE.LineSegments(geometry, material);
      lines.name = `map-${layer}`;
      lines.renderOrder = 1;
      this.group.add(lines);
    }
    this.group.visible = this.visible;
  }

  setVisible(visible) {
    this.visible = Boolean(visible);
    this.group.visible = this.visible;
  }

  clear() {
    while (this.group.children.length > 0) {
      const obj = this.group.children[0];
      obj.geometry?.dispose();
      obj.material?.dispose();
      this.group.remove(obj);
    }
  }
}