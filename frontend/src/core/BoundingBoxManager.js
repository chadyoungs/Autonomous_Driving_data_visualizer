import * as THREE from 'three';
import { CoordinateTransformer } from './CoordinateTransformer.js';
import { getCategoryColor } from '../utils/ColorMap.js';

/*
 * 3D Bounding Box manager.
 *
 * nuScenes box convention:
 *   size = [width, length, height]  (length along local x, width along local y, height along local z)
 * After the nuScenes -> Three.js basis change (x, y, z) -> (x, z, -y):
 *   Three.js local x = length, local y = height, local z = width
 */
export class BoundingBoxManager {
  constructor(scene) {
    this.scene = scene;
    this.boxGroup = new THREE.Group();
    this.scene.add(this.boxGroup);

    // One shared unit cube outline; each box scales it to [length, height, width].
    const unitBox = new THREE.BoxGeometry(1, 1, 1);
    this.unitEdges = new THREE.EdgesGeometry(unitBox);
    unitBox.dispose();

    // Materials / label textures are cached per category to avoid re-uploading them every frame.
    this.lineMaterials = new Map();
    this.labelMaterials = new Map();
  }

  getLineMaterial(color) {
    let material = this.lineMaterials.get(color);
    if (!material) {
      material = new THREE.LineBasicMaterial({ color });
      this.lineMaterials.set(color, material);
    }
    return material;
  }

  /*
   * Constuct text Sprite, close to the upper side of box, always facing the camera
   * @param {string} text
   * @param {number} color three hex color
   * @returns {THREE.SpriteMaterial}
   */
  getLabelMaterial(text, color) {
    let material = this.labelMaterials.get(text);
    if (material) return material;

    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    canvas.width = 384;
    canvas.height = 64;

    const r = (color >> 16) & 0xff;
    const g = (color >> 8) & 0xff;
    const b = color & 0xff;

    const fontSize = text.length > 16 ? 18 : text.length > 10 ? 24 : 30;
    ctx.font = `Bold ${fontSize}px Arial`;
    ctx.fillStyle = `rgb(${r},${g},${b})`;
    ctx.strokeStyle = '#000000';
    ctx.lineWidth = 4;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.strokeText(text, canvas.width / 2, canvas.height / 2);
    ctx.fillText(text, canvas.width / 2, canvas.height / 2);

    const texture = new THREE.CanvasTexture(canvas);
    material = new THREE.SpriteMaterial({
      map: texture,
      transparent: true,
      depthWrite: false
    });
    this.labelMaterials.set(text, material);
    return material;
  }

  /*
   * Rendering 3D boxes in current frame
   * @param {Array} boxes - box data list
   */
  updateBoxes(boxes) {
    this.clear();
    if (!Array.isArray(boxes) || boxes.length === 0) return;

    boxes.forEach(box => {
      const { translation, size, rotation, category_name } = box;
      const [w, l, h] = size; // nuScenes: [width, length, height]
      const color = getCategoryColor(category_name.split('.').at(-1)) ?? 0xffffff;

      const wireframe = new THREE.LineSegments(this.unitEdges, this.getLineMaterial(color));
      wireframe.scale.set(l, h, w);

      const pos = CoordinateTransformer.transformPosition(
        translation[0],
        translation[1],
        translation[2]
      );
      wireframe.position.copy(pos);
      wireframe.quaternion.copy(
        CoordinateTransformer.transformRotation(rotation[1], rotation[2], rotation[3], rotation[0])
      );
      this.boxGroup.add(wireframe);

      const labelSprite = new THREE.Sprite(this.getLabelMaterial(category_name, color));
      labelSprite.scale.set(5, 5 * (64 / 384), 1);
      const labelPos = pos.clone();
      labelPos.y += h / 2 + 0.3;
      labelSprite.position.copy(labelPos);
      this.boxGroup.add(labelSprite);
    });
  }

  clear() {
    // Shared geometry and cached materials are kept, only the per-frame objects are removed.
    while (this.boxGroup.children.length > 0) {
      this.boxGroup.remove(this.boxGroup.children[0]);
    }
  }

  dispose() {
    this.clear();
    this.unitEdges.dispose();
    this.lineMaterials.forEach(m => m.dispose());
    this.lineMaterials.clear();
    this.labelMaterials.forEach(m => {
      m.map?.dispose();
      m.dispose();
    });
    this.labelMaterials.clear();
  }
}