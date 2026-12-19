import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';

import { CoordinateTransformer } from '../src/core/CoordinateTransformer.js';
import { PointCloudManager } from '../src/core/PointCloudManager.js';

function quatAboutZ(angle) {
  return new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), angle);
}

// Corners of a nuScenes box: size = [width, length, height], yaw quaternion qNu
function nuBoxCorners(translation, size, qNu) {
  const [w, l, h] = size;
  const corners = [];
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const v = new THREE.Vector3((sx * l) / 2, (sy * w) / 2, (sz * h) / 2)
          .applyQuaternion(qNu)
          .add(new THREE.Vector3(...translation));
        corners.push(v);
      }
    }
  }
  return corners;
}

// Corners of the mesh the frontend creates: unit box scaled [l, h, w], transformed into three.js
function renderedBoxCorners(translation, size, qNu) {
  const [w, l, h] = size;
  const qThree = CoordinateTransformer.transformRotation(qNu.x, qNu.y, qNu.z, qNu.w);
  const pos = CoordinateTransformer.transformPosition(...translation);
  const corners = [];
  for (const sx of [-1, 1]) {
    for (const sy of [-1, 1]) {
      for (const sz of [-1, 1]) {
        const v = new THREE.Vector3((sx * l) / 2, (sy * h) / 2, (sz * w) / 2)
          .applyQuaternion(qThree)
          .add(pos);
        corners.push(v);
      }
    }
  }
  return corners;
}

function maxCornerError(expected, actual) {
  let maxErr = 0;
  for (const e of expected) {
    let best = Infinity;
    for (const a of actual) best = Math.min(best, e.distanceTo(a));
    maxErr = Math.max(maxErr, best);
  }
  return maxErr;
}

test('position transform maps nuScenes (x,y,z) to three.js (x,z,-y)', () => {
  const p = CoordinateTransformer.transformPosition(3, 4, 5);
  assert.ok(Math.abs(p.x - 3) < 1e-9);
  assert.ok(Math.abs(p.y - 5) < 1e-9);
  assert.ok(Math.abs(p.z + 4) < 1e-9);
});

test('bounding box orientation and extents match transformed nuScenes corners', () => {
  const cases = [
    { size: [1.8, 4.5, 1.5], yaw: 0 },
    { size: [1.8, 4.5, 1.5], yaw: Math.PI / 2 },
    { size: [1.8, 4.5, 1.5], yaw: Math.PI / 4 },
    { size: [0.6, 0.6, 1.7], yaw: 0.3 },
    { size: [1.0, 3.0, 1.0], yaw: -1.2 }
  ];
  const translation = [7.5, -3.2, 0.4];

  for (const { size, yaw } of cases) {
    const qNu = quatAboutZ(yaw);
    const expected = nuBoxCorners(translation, size, qNu).map(p =>
      CoordinateTransformer.transformPosition(p.x, p.y, p.z)
    );
    const actual = renderedBoxCorners(translation, size, qNu);
    assert.ok(
      maxCornerError(expected, actual) < 1e-6,
      `corner mismatch for size=${size} yaw=${yaw}`
    );
  }
});

test('PointCloudManager uses backend rgb in cluster mode and recolors without new data', () => {
  const scene = new THREE.Scene();
  const manager = new PointCloudManager(scene);

  // Two points: [x,y,z,intensity,r,g,b,cluster_id,is_ground]
  const points = new Float32Array([
    1, 2, -1.5, 128, 1.0, 0.2, 0.2, 0, 0,
    2, 0, -1.8, 255, 0.4, 0.4, 0.4, -1, 1
  ]);
  const meta = {
    stride: 9,
    fields: ['x', 'y', 'z', 'intensity', 'r', 'g', 'b', 'cluster_id', 'is_ground']
  };

  manager.updatePoints(points, meta);
  let colors = manager.particleSystem.geometry.getAttribute('color').array;
  assert.ok(Math.abs(colors[0] - 1.0) < 1e-6);
  assert.ok(Math.abs(colors[1] - 0.2) < 1e-6);
  assert.ok(Math.abs(colors[5] - 0.4) < 1e-6);

  manager.setColorMode('ground');
  colors = manager.particleSystem.geometry.getAttribute('color').array;
  assert.ok(colors[0] < 0.2); // non-ground -> teal-ish (r = 0.15)
  assert.ok(Math.abs(colors[3] - 0.35) < 1e-6); // ground -> gray

  manager.setColorMode('intensity');
  colors = manager.particleSystem.geometry.getAttribute('color').array;
  assert.ok(Math.abs(colors[0] - 128 / 255) < 1e-5);
  assert.ok(Math.abs(colors[3] - 1.0) < 1e-6);

  manager.setColorMode('height');
  colors = manager.particleSystem.geometry.getAttribute('color').array;
  assert.ok(Math.abs(colors[1] - 0.5) < 1e-6);
});