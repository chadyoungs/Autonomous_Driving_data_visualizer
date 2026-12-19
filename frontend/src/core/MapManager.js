import * as THREE from 'three';
import { CoordinateTransformer } from './CoordinateTransformer.js';
import { MAP_PALETTE } from '../utils/ColorMap.js';

const DEFAULT_MAP_COLOR = 0x9fb3c8;
const GROUND_LIFT = 0.03; // lift slightly to avoid z-fighting with ground points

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
    for (const feature of features) {
      const pts = feature.points;
      if (!Array.isArray(pts) || pts.length < 2) continue;

      const threePts = pts.map(p => CoordinateTransformer.transformPosition(p[0], p[1], p[2]));
      const isPolygon = feature.kind === 'polygon';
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