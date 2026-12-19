import * as THREE from 'three';
import { CoordinateTransformer } from './CoordinateTransformer.js';

const SUPPORTED_COLOR_MODES = new Set(['cluster', 'height', 'intensity', 'ground']);
const DEFAULT_FIELDS = ['x', 'y', 'z', 'intensity', 'r', 'g', 'b', 'cluster_id', 'is_ground'];

/*
 * Manage BufferGeometry memory and rendering of point cloud data in Three.js.
 *
 * Backend payload layout (float32, 9 columns):
 *   [x, y, z, intensity, r, g, b, cluster_id, is_ground]
 * The stride / field names come from the response headers (X-Point-Stride / X-Point-Fields),
 * so older 4-column payloads still render.
 */
export class PointCloudManager {
  constructor(scene) {
    this.scene = scene;
    this.particleSystem = null;
    this.colorMode = 'cluster';
    this.lastPoints = null;
    this.lastMeta = null;
  }

  updatePoints(flatPoints, meta = null) {
    const stride = meta?.stride || 9;
    if (!flatPoints || flatPoints.length < stride) {
      this.lastPoints = null;
      this.lastMeta = null;
      this.clear();
      return;
    }
    this.lastPoints = flatPoints;
    this.lastMeta = meta;
    this.rebuild();
  }

  setColorMode(mode) {
    if (!SUPPORTED_COLOR_MODES.has(mode) || mode === this.colorMode) return;
    this.colorMode = mode;
    if (this.lastPoints) {
      this.rebuild();
    }
  }

  rebuild() {
    const points = this.lastPoints;
    const meta = this.lastMeta || {};
    const stride = meta.stride || 9;
    const fields = Array.isArray(meta.fields) && meta.fields.length > 0 ? meta.fields : DEFAULT_FIELDS;
    const fieldIndex = {};
    fields.forEach((name, idx) => { fieldIndex[name] = idx; });

    const ix = fieldIndex.x ?? 0;
    const iy = fieldIndex.y ?? 1;
    const iz = fieldIndex.z ?? 2;
    const ii = fieldIndex.intensity ?? 3;
    const hasRgb = fieldIndex.r !== undefined && fieldIndex.g !== undefined && fieldIndex.b !== undefined;
    const ir = fieldIndex.r ?? -1;
    const ig = fieldIndex.g ?? -1;
    const ib = fieldIndex.b ?? -1;
    const hasGround = fieldIndex.is_ground !== undefined;
    const igrn = fieldIndex.is_ground ?? -1;

    const pointCount = Math.floor(points.length / stride);
    const positions = new Float32Array(pointCount * 3);
    const colors = new Float32Array(pointCount * 3);

    for (let i = 0; i < pointCount; i++) {
      const base = i * stride;
      const p = CoordinateTransformer.transformPosition(points[base + ix], points[base + iy], points[base + iz]);

      positions[i * 3] = p.x;
      positions[i * 3 + 1] = p.y;
      positions[i * 3 + 2] = p.z;

      let r;
      let g;
      let b;
      if (this.colorMode === 'cluster' && hasRgb) {
        // Colors computed by the backend pipeline (ground gray, noise dark, cluster palette)
        r = points[base + ir];
        g = points[base + ig];
        b = points[base + ib];
      } else if (this.colorMode === 'intensity') {
        const v = Math.min(Math.max(points[base + ii] / 255, 0), 1);
        r = v;
        g = v;
        b = v;
      } else if (this.colorMode === 'ground') {
        const isGround = hasGround && points[base + igrn] > 0.5;
        if (isGround) {
          r = 0.35; g = 0.35; b = 0.35;
        } else {
          r = 0.15; g = 0.85; b = 0.65;
        }
      } else {
        // Height gradient, also used as fallback when the payload has no rgb columns
        const normHeight = Math.min(Math.max((p.y + 2) / 5, 0), 1);
        r = normHeight;
        g = 0.5;
        b = 1.0 - normHeight;
      }

      colors[i * 3] = r;
      colors[i * 3 + 1] = g;
      colors[i * 3 + 2] = b;
    }

    if (this.particleSystem) {
      this.scene.remove(this.particleSystem);
      this.particleSystem.geometry.dispose();
      this.particleSystem.material.dispose();
    }

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));

    const material = new THREE.PointsMaterial({
      size: 0.15,
      vertexColors: true,
      sizeAttenuation: true
    });
    this.particleSystem = new THREE.Points(geometry, material);
    this.scene.add(this.particleSystem);
  }

  clear() {
    if (this.particleSystem) {
      this.scene.remove(this.particleSystem);
      this.particleSystem.geometry?.dispose();
      this.particleSystem.material?.dispose();
      this.particleSystem = null;
    }
  }
}