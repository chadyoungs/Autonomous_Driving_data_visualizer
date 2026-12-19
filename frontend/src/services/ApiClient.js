const CAMERA_LIST = [
  'CAM_FRONT',
  'CAM_FRONT_LEFT',
  'CAM_FRONT_RIGHT',
  'CAM_BACK',
  'CAM_BACK_LEFT',
  'CAM_BACK_RIGHT'
];

export class ApiClient {
  static baseUrl = '/api/v1/';

  static async _errorFromResponse(res) {
    let errInfo;
    try {
      errInfo = await res.json();
    } catch {
      errInfo = { detail: res.statusText };
    }
    const msg = errInfo.detail || errInfo.message || `HTTP ${res.status}`;
    return new Error(msg);
  }

  static async _getJson(url) {
    const res = await fetch(url);
    if (!res.ok) throw await this._errorFromResponse(res);
    return await res.json();
  }

  static _query(params) {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null) search.set(key, value);
    });
    return search.toString();
  }

  static async getScenes(datasetType = 'nuscenes') {
    return await this._getJson(`${this.baseUrl}scenes?${this._query({ dataset_type: datasetType })}`);
  }

  static async getSceneDescription(sceneName, datasetType = 'nuscenes') {
    return await this._getJson(
      `${this.baseUrl}scenes/${encodeURIComponent(sceneName)}/description?${this._query({ dataset_type: datasetType })}`
    );
  }

  static async getSceneSamples(sceneName, datasetType = 'nuscenes') {
    return await this._getJson(
      `${this.baseUrl}scenes/${encodeURIComponent(sceneName)}/samples?${this._query({ dataset_type: datasetType })}`
    );
  }

  static async getPointCloudBinary(sampleToken, options = {}, datasetType = 'nuscenes') {
    const query = this._query({
      dataset_type: datasetType,
      min_range: options.minRange,
      max_range: options.maxRange,
      voxel_size: options.voxelSize,
      ground: options.ground,
      cluster: options.cluster
    });
    const res = await fetch(`${this.baseUrl}pointclouds/${sampleToken}/binary?${query}`);
    if (!res.ok) throw await this._errorFromResponse(res);

    const buffer = await res.arrayBuffer();
    const fieldsHeader = res.headers.get('X-Point-Fields');
    return {
      points: new Float32Array(buffer),
      meta: {
        stride: Number(res.headers.get('X-Point-Stride') || 9),
        count: Number(res.headers.get('X-Point-Count') || 0),
        fields: fieldsHeader ? fieldsHeader.split(',').filter(Boolean) : null,
        groundCount: Number(res.headers.get('X-Ground-Count') || 0),
        clusterCount: Number(res.headers.get('X-Cluster-Count') || 0)
      }
    };
  }

  static async getMapGeometry(sampleToken, options = {}, datasetType = 'nuscenes') {
    const query = this._query({
      dataset_type: datasetType,
      radius: options.radius,
      simplify: options.simplify,
      layers: options.layers
    });
    return await this._getJson(`${this.baseUrl}maps/${sampleToken}/geometry?${query}`);
  }

  static async getCameraImages(sampleToken, datasetType = 'nuscenes') {
    const results = await Promise.allSettled(
      CAMERA_LIST.map(async (cam) => {
        const query = this._query({ dataset_type: datasetType });
        const res = await fetch(`${this.baseUrl}images/${sampleToken}/${cam}?${query}`);
        if (!res.ok) throw await this._errorFromResponse(res);
        const blob = await res.blob();
        return { cam, url: URL.createObjectURL(blob) };
      })
    );

    const imageMap = {};
    results.forEach((result, idx) => {
      if (result.status === 'fulfilled') {
        imageMap[result.value.cam] = result.value.url;
      } else {
        console.warn(`camera ${CAMERA_LIST[idx]} failed:`, result.reason);
      }
    });
    return imageMap;
  }

  static async getBoxes(sampleToken, datasetType = 'nuscenes') {
    return await this._getJson(
      `${this.baseUrl}boxes/${sampleToken}?${this._query({ dataset_type: datasetType })}`
    );
  }
}