// CoordinateTransformer.js
import * as THREE from 'three';

// nuScenes sensor/ego frame -> Three.js frame:
//   nuScenes: X forward, Y left,  Z up
//   Three.js: X forward, Y up,    Z right
// Position mapping (x, y, z) -> (x, z, -y) is a -90 degree rotation about X.
const NU_TO_THREE_AXIS = new THREE.Vector3(1, 0, 0);
const NU_TO_THREE_ANGLE = -Math.PI / 2;
const Q_TRANS = new THREE.Quaternion().setFromAxisAngle(NU_TO_THREE_AXIS, NU_TO_THREE_ANGLE);
const Q_TRANS_INV = Q_TRANS.clone().invert();

export const CoordinateTransformer = {
  /*
   * nuScenes coordinate -> Three.js coordinate
   * @param {number} xNu nuScenes X
   * @param {number} yNu nuScenes Y
   * @param {number} zNu nuScenes Z
   * @returns {THREE.Vector3} three coordinate vector
   */
  transformPosition(xNu, yNu, zNu) {
    const x3 = xNu;
    const y3 = zNu;
    const z3 = -yNu;
    return new THREE.Vector3(x3, y3, z3);
  },

  /*
   * nuScenes quaternion -> Three.js quaternion
   * A change of basis conjugates the rotation: qThree = qTrans * qNu * qTrans^-1.
   * nu raw quaternion is [w, x, y, z]; callers pass qx, qy, qz, qw.
   * @param {number} qx
   * @param {number} qy
   * @param {number} qz
   * @param {number} qw
   * @returns {THREE.Quaternion}
   */
  transformRotation(qx, qy, qz, qw) {
    const qNu = new THREE.Quaternion(qx, qy, qz, qw);
    // Three.js `q1.multiply(q2)` computes q1 * q2.
    return Q_TRANS.clone().multiply(qNu).multiply(Q_TRANS_INV);
  }
};