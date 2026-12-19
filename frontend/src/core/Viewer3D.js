import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { PointCloudManager } from './PointCloudManager.js';
import { BoundingBoxManager } from './BoundingBoxManager.js';
import { MapManager } from './MapManager.js';

/**
 * 3D Viewer
 * 1. Renders point clouds, 3D bounding boxes and the vector map with Three.js
 * 2. Managers own geometry / material lifecycles
 * 3. renderFrame(pointData, boxes, mapData, meta) swaps the visible frame
 * 4. OrbitControls: drag to rotate, wheel to zoom, right-drag to pan
 * 5. Window resize handling
 * 6. Grid helper and origin axes for debugging
 */
export class Viewer3D {
  constructor(container) {
    this.container = container;
    // 1. Scene
    this.scene = new THREE.Scene();

    // 2. Ambient Light
    const ambientLight = new THREE.AmbientLight(0xffffff, 0.4);
    this.scene.add(ambientLight);

    // 3. Camera
    this.camera = new THREE.PerspectiveCamera(
      60,
      window.innerWidth / window.innerHeight,
      0.1,
      500
    );
    this.camera.position.set(0, 30, 40);

    // 4. Renderer
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.container.appendChild(this.renderer.domElement);

    // 5. Controls
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;

    // 6. Grid Helper & Origin Axis
    const grid = new THREE.GridHelper(100, 100, 0x444444, 0x222222);
    this.scene.add(grid);

    const axesHelper = new THREE.AxesHelper(10);
    this.scene.add(axesHelper);

    // 7. data managers
    this.pointCloudManager = new PointCloudManager(this.scene);
    this.boxManager = new BoundingBoxManager(this.scene);
    this.mapManager = new MapManager(this.scene);

    window.addEventListener('resize', this.onWindowResize.bind(this));
    this.animate();
  }

  animate() {
    requestAnimationFrame(this.animate.bind(this));
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  onWindowResize() {
    this.camera.aspect = window.innerWidth / window.innerHeight;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(window.innerWidth, window.innerHeight);
  }

  renderFrame(pointData, boxes, mapData = null, meta = null) {
    this.pointCloudManager.updatePoints(pointData, meta);
    this.boxManager.updateBoxes(boxes);
    this.mapManager.updateMap(mapData);
  }

  setMapVisible(visible) {
    this.mapManager.setVisible(visible);
  }

  setColorMode(mode) {
    this.pointCloudManager.setColorMode(mode);
  }
}