import { eventBus } from '../utils/EventEmitter.js';

export class ControlBar {
  constructor(container) {
    this.container = container;
    this.currentFrame = 0;
    this.totalFrames = 0;
    this.isPlaying = false;
    this.timer = null;
    this.element = null;
    this.sceneDescEl = null;
    this.statsEl = null;
    this.sceneSelectEl = null;
    this.render();
    this.bindEvents();
  }

  render() {
    this.element = document.createElement('div');
    this.element.className = 'control-bar';
    this.element.innerHTML = `
      <div class="control-row">
        <select id="scene-select" title="Scene"></select>
        <button id="prev-btn">Prev</button>
        <button id="play-btn">Play</button>
        <button id="next-btn">Next</button>
        <span>Frame <span id="frame-num">0</span> / <span id="total-num">0</span></span>
        <input type="range" id="frame-slider" min="0" max="0" value="0" />
      </div>
      <div class="control-row">
        <label>Color
          <select id="color-mode">
            <option value="cluster">Cluster</option>
            <option value="height">Height</option>
            <option value="intensity">Intensity</option>
            <option value="ground">Ground</option>
          </select>
        </label>
        <label><input type="checkbox" id="map-toggle" checked /> Map</label>
        <span id="scene-desc"></span>
        <span id="frame-stats"></span>
      </div>
    `;
    this.container.appendChild(this.element);
    this.sceneDescEl = this.element.querySelector('#scene-desc');
    this.statsEl = this.element.querySelector('#frame-stats');
    this.sceneSelectEl = this.element.querySelector('#scene-select');
  }

  setScenes(scenes, selectedName) {
    if (!this.sceneSelectEl) return;
    this.sceneSelectEl.innerHTML = '';
    (scenes || []).forEach(scene => {
      const option = document.createElement('option');
      option.value = scene.name;
      option.textContent = scene.name;
      option.title = scene.description || scene.name;
      this.sceneSelectEl.appendChild(option);
    });
    if (selectedName) {
      this.sceneSelectEl.value = selectedName;
    }
  }

  setSceneDescription(text) {
    if (this.sceneDescEl) {
      const displayText = text || '';
      this.sceneDescEl.textContent = displayText;
      this.sceneDescEl.title = displayText;
    }
  }

  setStats(text) {
    if (this.statsEl) {
      this.statsEl.textContent = text || '';
    }
  }

  setTotalFrames(num) {
    this.totalFrames = num || 0;
    const slider = this.element.querySelector('#frame-slider');
    const totalNumEl = this.element.querySelector('#total-num');
    slider.max = Math.max(this.totalFrames - 1, 0);
    totalNumEl.innerText = this.totalFrames;
    this.currentFrame = 0;
    this.updateFrameDisplay();
  }

  updateFrameDisplay() {
    const frameNum = this.element.querySelector('#frame-num');
    const slider = this.element.querySelector('#frame-slider');
    frameNum.innerText = this.currentFrame;
    slider.value = this.currentFrame;
  }

  stopPlayback() {
    this.isPlaying = false;
    clearInterval(this.timer);
    this.timer = null;
    const playBtn = this.element.querySelector('#play-btn');
    if (playBtn) playBtn.innerText = 'Play';
  }

  bindEvents() {
    const playBtn = this.element.querySelector('#play-btn');
    const slider = this.element.querySelector('#frame-slider');
    const prevBtn = this.element.querySelector('#prev-btn');
    const nextBtn = this.element.querySelector('#next-btn');
    const colorSelect = this.element.querySelector('#color-mode');
    const mapToggle = this.element.querySelector('#map-toggle');

    playBtn.onclick = () => {
      this.isPlaying = !this.isPlaying;
      playBtn.innerText = this.isPlaying ? 'Pause' : 'Play';
      if (this.isPlaying) {
        if (this.totalFrames <= 1) {
          this.stopPlayback();
          return;
        }
        this.timer = setInterval(() => {
          this.currentFrame = (this.currentFrame + 1) % this.totalFrames;
          this.updateFrameDisplay();
          eventBus.emit('frame:change', this.currentFrame);
        }, 250);
      } else {
        clearInterval(this.timer);
        this.timer = null;
      }
    };

    slider.oninput = (e) => {
      this.currentFrame = parseInt(e.target.value, 10);
      this.updateFrameDisplay();
      eventBus.emit('frame:change', this.currentFrame);
    };

    prevBtn.onclick = () => {
      if (this.currentFrame > 0) {
        this.currentFrame -= 1;
        this.updateFrameDisplay();
        eventBus.emit('frame:change', this.currentFrame);
      }
    };

    nextBtn.onclick = () => {
      if (this.currentFrame < this.totalFrames - 1) {
        this.currentFrame += 1;
        this.updateFrameDisplay();
        eventBus.emit('frame:change', this.currentFrame);
      }
    };

    this.sceneSelectEl.onchange = (e) => {
      this.stopPlayback();
      eventBus.emit('scene:change', e.target.value);
    };

    colorSelect.onchange = (e) => {
      eventBus.emit('color:change', e.target.value);
    };

    mapToggle.onchange = (e) => {
      eventBus.emit('map:toggle', e.target.checked);
    };
  }

  destroy() {
    this.stopPlayback();
  }
}