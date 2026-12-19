import './styles/main.css';
import { Viewer3D } from './core/Viewer3D.js';
import { ControlBar } from './ui/ControlBar.js';
import { CameraPanel } from './ui/CameraPanel.js';
import { eventBus } from './utils/EventEmitter.js';
import { ApiClient } from './services/ApiClient.js';

const MAP_RADIUS = 80;

class App {
  constructor() {
    this.appContainer = document.getElementById('app-container');
    this.controlBarContainer = document.getElementById('control-bar-container');
    this.cameraContainer = document.getElementById('camera-panels-container');
    this.samples = [];
    this.scenes = [];
    this.sceneName = null;
    this.sceneSeq = 0;
    this.isLoading = false;
    this.pendingFrame = null;
    this.colorMode = 'cluster';
    this.showMap = true;
    this.init();
  }

  async init() {
    if (!this.appContainer || !this.controlBarContainer || !this.cameraContainer) {
      console.error('DOM elements missing, check html ids');
      return;
    }

    this.viewer = new Viewer3D(this.appContainer);
    this.controlBar = new ControlBar(this.controlBarContainer);
    this.cameraPanel = new CameraPanel(this.cameraContainer);

    eventBus.on('frame:change', (idx) => this.requestFrame(idx));
    eventBus.on('scene:change', (name) => this.loadScene(name));
    eventBus.on('color:change', (mode) => {
      this.colorMode = mode;
      this.viewer.setColorMode(mode);
    });
    eventBus.on('map:toggle', (visible) => {
      this.showMap = visible;
      this.viewer.setMapVisible(visible);
    });

    try {
      this.scenes = await ApiClient.getScenes();
      if (this.scenes.length === 0) {
        this.controlBar.setSceneDescription('No scenes available in this dataset');
        return;
      }

      const urlScene = new URLSearchParams(window.location.search).get('scene');
      const initialScene = this.scenes.some(s => s.name === urlScene)
        ? urlScene
        : this.scenes[0].name;

      this.controlBar.setScenes(this.scenes, initialScene);
      await this.loadScene(initialScene);
    } catch (err) {
      alert(err.message);
      console.error('Init app failed: ', err);
    }
  }

  async loadScene(sceneName) {
    if (!sceneName) return;
    const seq = ++this.sceneSeq;
    this.sceneName = sceneName;
    this.pendingFrame = null;

    try {
      const [samplesRes, descRes] = await Promise.all([
        ApiClient.getSceneSamples(sceneName),
        ApiClient.getSceneDescription(sceneName)
      ]);
      if (seq !== this.sceneSeq) return; // another scene was selected meanwhile

      this.samples = samplesRes.samples || [];
      this.controlBar.setSceneDescription(`Scene: ${sceneName} | ${descRes || 'No scene description'}`);
      this.controlBar.setTotalFrames(this.samples.length);
      this.controlBar.setStats('');

      const url = new URL(window.location.href);
      url.searchParams.set('scene', sceneName);
      window.history.replaceState(null, '', url);

      if (this.samples.length > 0) {
        this.requestFrame(0);
      }
    } catch (err) {
      if (seq === this.sceneSeq) {
        console.error(`load scene ${sceneName} error:`, err);
        this.controlBar.setSceneDescription(`Scene: ${sceneName} | failed to load: ${err.message}`);
      }
    }
  }

  // Only the latest requested frame is kept; loads run one at a time so responses never race.
  requestFrame(frameIdx) {
    this.pendingFrame = frameIdx;
    if (!this.isLoading) {
      this.pumpFrames();
    }
  }

  async pumpFrames() {
    if (this.pendingFrame === null) return;
    const frameIdx = this.pendingFrame;
    this.pendingFrame = null;
    if (frameIdx < 0 || frameIdx >= this.samples.length) return;

    this.isLoading = true;
    try {
      await this.loadFrame(frameIdx);
    } finally {
      this.isLoading = false;
      if (this.pendingFrame !== null) {
        this.pumpFrames();
      }
    }
  }

  async loadFrame(frameIdx) {
    const seq = this.sceneSeq;
    const sampleToken = this.samples[frameIdx].sample_token;

    const resList = await Promise.allSettled([
      ApiClient.getPointCloudBinary(sampleToken),
      ApiClient.getBoxes(sampleToken),
      ApiClient.getMapGeometry(sampleToken, { radius: MAP_RADIUS }),
      ApiClient.getCameraImages(sampleToken)
    ]);
    if (seq !== this.sceneSeq) return; // stale response from a previous scene

    const cloud = resList[0].status === 'fulfilled' ? resList[0].value : null;
    const boxes = resList[1].status === 'fulfilled' ? resList[1].value : [];
    const mapData = resList[2].status === 'fulfilled' ? resList[2].value : null;
    const cameraImages = resList[3].status === 'fulfilled' ? resList[3].value : {};

    resList.forEach((result, i) => {
      if (result.status === 'rejected') {
        console.warn(`frame ${frameIdx} request #${i} failed:`, result.reason);
      }
    });

    this.viewer.renderFrame(cloud?.points || null, boxes, mapData, cloud?.meta || null);
    this.viewer.setColorMode(this.colorMode);
    this.viewer.setMapVisible(this.showMap);

    if (this.cameraPanel) {
      this.cameraPanel.updateImages(cameraImages);
    }

    if (cloud?.meta) {
      const { count, groundCount, clusterCount } = cloud.meta;
      const groundPct = count > 0 ? Math.round((groundCount / count) * 100) : 0;
      const mapName = mapData?.map_name ? ` | map: ${mapData.map_name}` : '';
      this.controlBar.setStats(
        `points: ${count} | ground: ${groundPct}% | clusters: ${clusterCount}${mapName}`
      );
    }
  }
}

new App();