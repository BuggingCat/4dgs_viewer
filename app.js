import initBrush, {
  EmbeddedApp,
  UiMode,
} from "./vendor/brush/brush_app.js?v=shared-gpu-1";

const FRAME_COUNT = 49;
const FPS = 30;
const configuredSceneUrl = new URLSearchParams(window.location.search).get(
  "sceneUrl",
);
const SCENES = [
  {
    id: "apple",
    label: "Apple",
    sourceTimeStart: 4,
    thumbnail: "./scenes/apple/thumbnail.png",
    cameraUrl: "./scenes/apple/camera.json",
    dataUrl: configuredSceneUrl || "./assets/apple-scene.json",
  },
  {
    id: "girl1",
    label: "Girl1",
    sourceTimeStart: 0,
    thumbnail: "./scenes/girl1/thumbnail.png?v=camera-1",
    cameraUrl: "./scenes/girl1/camera.json",
    dataUrl: "./assets/girl1-scene.json",
  },
];

const stage = document.querySelector("#viewer-stage");
const canvas = document.querySelector("#gaussian-viewer");
const message = document.querySelector("#viewer-message");
const loading = document.querySelector("#viewer-loading");
const loadingProgress = document.querySelector("#loading-progress");
const loadingDetail = document.querySelector("#loading-detail");
const sceneName = document.querySelector("#selected-scene-name");
const sceneThumbnails = document.querySelector("#scene-thumbnails");

let frame = 0;
let selectedSceneId = SCENES[0].id;
let brushApp = null;
let sceneLoadVersion = 0;
let loadingTimer;

function beginLoading(label) {
  clearTimeout(loadingTimer);
  loading.hidden = false;
  loading.classList.remove("is-compact");
  loadingProgress.removeAttribute("value");
  loadingDetail.textContent = label;
}

function monitorLoading(version) {
  if (version !== sceneLoadVersion) return;
  try {
    const status = JSON.parse(brushApp.get_loading_status_json());
    if (status?.error) throw new Error(status.error);
    const count = Math.min(50, (status?.backgrounds || 0) + (status?.frames || 0));
    if (count > 0) loadingProgress.value = count;
    loadingDetail.textContent = count === 0
      ? "Preparing background · 0 / 50 files"
      : `Preparing scene · ${count} / 50 files`;
    loading.classList.toggle("is-compact", (status?.frames || 0) > 0);
    if (status?.complete) {
      loading.hidden = true;
      stage.dataset.state = "ready";
      stage.setAttribute("aria-busy", "false");
      return;
    }
    loadingTimer = setTimeout(() => monitorLoading(version), 200);
  } catch (error) {
    window.gaussianViewerShell.setError(error.message || String(error));
  }
}

function emitFrameChange() {
  window.dispatchEvent(
    new CustomEvent("gaussianviewer:framechange", {
      detail: {
        frame,
        sourceTimeId: SCENES.find(item => item.id === selectedSceneId).sourceTimeStart + frame,
      },
    }),
  );
}

function setFrame(nextFrame, emit = true) {
  frame = Math.max(0, Math.min(FRAME_COUNT - 1, Number(nextFrame) || 0));

  if (emit) {
    emitFrameChange();
  }
}

function selectScene(sceneId, emit = true) {
  const scene = SCENES.find((item) => item.id === sceneId);

  if (!scene) {
    throw new Error(`Unknown scene: ${sceneId}`);
  }

  selectedSceneId = scene.id;
  setFrame(0, false);
  sceneName.textContent = scene.label;

  for (const button of sceneThumbnails.querySelectorAll(".scene-thumbnail")) {
    button.setAttribute(
      "aria-current",
      String(button.dataset.sceneId === selectedSceneId),
    );
  }

  if (emit) {
    window.dispatchEvent(
      new CustomEvent("gaussianviewer:scenechange", {
        detail: { scene },
      }),
    );
  }

  if (brushApp) {
    loadScene(scene);
  }
}

async function loadScene(scene) {
  const version = ++sceneLoadVersion;
  stage.dataset.state = "loading";
  stage.setAttribute("aria-busy", "true");
  message.hidden = true;
  beginLoading(`Preparing ${scene.label}`);

  try {
    if (scene.cameraUrl && !scene.defaultCamera) {
      const response = await fetch(scene.cameraUrl, { cache: "no-cache" });
      if (!response.ok) throw new Error(`Camera request failed: ${response.status}`);
      scene.defaultCamera = await response.json();
    }
    if (version !== sceneLoadVersion) return;

    const dataUrl = new URL(scene.dataUrl, window.location.href).href;
    brushApp.load_url(dataUrl);
    // Every new process resets its UI and camera settings.
    brushApp.set_ui_mode(UiMode.EmbeddedViewer);

    brushApp.set_background_rgb(1, 1, 1);
    brushApp.set_playback_fps(FPS);
    if (scene.defaultCamera) {
      brushApp.set_camera_json(JSON.stringify(scene.defaultCamera));
    }

    monitorLoading(version);
  } catch (error) {
    if (version !== sceneLoadVersion) return;
    stage.setAttribute("aria-busy", "false");
    window.gaussianViewerShell.setError(error.message || String(error));
    console.error(`Unable to load ${scene.label}:`, error);
  }
}

async function startViewer() {
  if (!("gpu" in navigator)) {
    throw new Error("This viewer requires a browser with WebGPU support.");
  }

  await initBrush({
    module_or_path: new URL("./vendor/brush/brush_app_bg.wasm?v=shared-gpu-1", import.meta.url),
  });

  const instance = new EmbeddedApp();
  await instance.start(canvas);
  brushApp = instance;
  brushApp.set_ui_mode(UiMode.EmbeddedViewer);

  const scene = SCENES.find((item) => item.id === selectedSceneId);
  await loadScene(scene);
  window.gaussianViewerShell.brushApp = brushApp;
}

function renderSceneSelector() {
  sceneThumbnails.replaceChildren();

  for (const scene of SCENES) {
    const button = document.createElement("button");
    button.className = "scene-thumbnail";
    button.type = "button";
    button.dataset.sceneId = scene.id;
    button.setAttribute("aria-label", `Select ${scene.label} scene`);
    button.title = scene.label;

    if (scene.thumbnail) {
      button.style.backgroundImage = `url("${scene.thumbnail}")`;
    }

    button.addEventListener("click", () => selectScene(scene.id));
    sceneThumbnails.append(button);
  }

  selectScene(selectedSceneId, false);
}

window.gaussianViewerShell = {
  canvas,
  brushApp,
  frameCount: FRAME_COUNT,
  fps: FPS,
  scenes: SCENES,
  setFrame,
  selectScene,
  printCamera() {
    if (!brushApp) throw new Error("Viewer is not ready yet");
    const camera = JSON.parse(brushApp.get_camera_json());
    const rect = canvas.getBoundingClientRect();
    camera.viewport = { width: rect.width, height: rect.height };
    const scene = SCENES.find(item => item.id === selectedSceneId);
    console.log(`[${scene.label} camera — copy this JSON]\n` + JSON.stringify(camera, null, 2));
    return camera;
  },
  setFps(fps) {
    if (!brushApp) throw new Error("Viewer is not ready yet");
    if (!Number.isFinite(fps) || fps < 1 || fps > 60) throw new Error("FPS must be between 1 and 60");
    brushApp.set_playback_fps(fps);
    console.log(`Playback: ${fps} FPS`);
  },
  async captureThumbnail() {
    // Capture only the square center of the canvas; never stretch the scene.
    await new Promise(requestAnimationFrame);
    const preview = document.createElement("canvas");
    const size = Math.min(canvas.width, canvas.height);
    preview.width = preview.height = size;
    const ctx = preview.getContext("2d");
    ctx.drawImage(canvas, (canvas.width - size) / 2, (canvas.height - size) / 2,
      size, size, 0, 0, size, size);
    const pixels = ctx.getImageData(0, 0, size, size).data;
    if (!pixels.some((value, i) => i % 4 === 3 && value > 0)) {
      throw new Error("Canvas capture is empty; wait for the scene to render and retry");
    }
    const url = preview.toDataURL("image/png");
    const scene = SCENES.find(item => item.id === selectedSceneId);
    scene.thumbnail = url;
    const button = sceneThumbnails.querySelector(`[data-scene-id="${selectedSceneId}"]`);
    button.style.backgroundImage = `url("${url}")`;
    const link = document.createElement("a");
    link.href = url;
    link.download = `${selectedSceneId}-thumbnail.png`;
    link.click();
    return this.printCamera();
  },
  get selectedSceneId() {
    return selectedSceneId;
  },
  setLoading(text = "Loading Gaussian data…") {
    message.textContent = text;
    message.hidden = false;
  },
  setReady() {
    message.hidden = true;
    stage.dataset.state = "ready";
  },
  setError(text = "Unable to load this scene.") {
    clearTimeout(loadingTimer);
    loading.hidden = true;
    stage.setAttribute("aria-busy", "false");
    message.textContent = text;
    message.hidden = false;
    stage.dataset.state = "error";
  },
};

renderSceneSelector();
setFrame(0, false);

let cameraPrintTimer;
function scheduleCameraPrint() {
  clearTimeout(cameraPrintTimer);
  cameraPrintTimer = setTimeout(() => {
    if (brushApp) window.gaussianViewerShell.printCamera();
  }, 1000);
}
canvas.addEventListener("pointerup", scheduleCameraPrint);
canvas.addEventListener("wheel", scheduleCameraPrint, { passive: true });

startViewer().catch((error) => {
  console.error("Unable to start Brush:", error);
  window.gaussianViewerShell.setError(
    error instanceof Error ? error.message : "Unable to start this scene.",
  );
});
