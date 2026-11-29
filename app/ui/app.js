const $ = (id) => document.getElementById(id);

const canvas = $('glcanvas');
const canvasWrap = $('canvasWrap');
const gl = canvas.getContext('webgl2', { antialias: false, preserveDrawingBuffer: false });

const packedVideo = $('packedVideo');
const plainVideo = $('plainVideo');
const renderPlayer = $('renderPlayer');

const VS = `#version 300 es
in vec2 a_pos;
out vec2 v_uv;
void main() {
  v_uv = vec2(a_pos.x * 0.5 + 0.5, 0.5 - a_pos.y * 0.5);
  gl_Position = vec4(a_pos, 0.0, 1.0);
}`;

// Calidad: [pasos de oclusión, subpasos de integración del flujo]
const QUALITY = {
  low: [1, 1],
  medium: [6, 1],
  high: [10, 1],
  extra: [12, 2],
  ultra: [16, 3],
  max: [24, 5],
};

const PARAMS = [
  ['melt',     'Desplazamiento',               0,    0.15, 0.001, 0.045],
  ['speed',    'Velocidad de flujo',           0.02, 0.80, 0.01,  0.22],
  ['breath',   'Respiración',                  0,    0.08, 0.001, 0.020],
  ['scale',    'Escala de turbulencia',        1,    14,   0.1,   4.5],
  ['shape',    'Seguir formas y contornos',    0,    2,    0.01,  1],
  ['depthAmt', 'Influencia de la profundidad', 0,    1,    0.01,  1],
  ['parallax', 'Paralaje 3D sintético',        0,    0.05, 0.001, 0.012],
  // Melting (ADR 0010): mlAmt en 0 lo apaga. Entre paréntesis, el valor medido en Loka.
  ['mlAmt',     'Intensidad (% del alto; Loka 0,6)',      0,  3,  0.01, 0],
  ['mlStripes', 'Franjas a lo alto (Loka 4,5)',           0,  12, 0.1,  0],
  ['mlPeriod',  'Ritmo: periodo en s (Loka 16)',          0,  40, 0.5,  0],
  ['mlTravel',  'Viaje: % del alto por s, + sube (Loka 1,5)', -6, 6, 0.1, 0],
  ['mlHoriz',   'Horizontal (Loka 0,25)',                 0,  1,  0.01, 0],
  ['mlDir',     'Variación de dirección',                 0,  1,  0.01, 0],
  ['mlNear',    'Peso por cercanía (Loka 0,3)',           0,  1,  0.01, 0],
  ['mlDepthPh', 'Desfase por profundidad',                0,  1,  0.01, 0],
  // Flowing (ADR 0010): flAmt en 0 lo apaga
  ['flAmt',        'Intensidad (% del alto)',             0,  2,  0.01, 0],
  ['flScale',      'Escala: octavas sobre el Melting',    0,  4,  0.1,  0],
  ['flTwist',      'Giro (0 infla, 1 remolinos)',         0,  1,  0.01, 0],
  ['flTwistSpeed', 'Velocidad de giro (vaivenes por s)',  0,  2,  0.01, 0],
  ['flEpisode',    'Duración del episodio (s; Loka 4)',   0,  20, 0.1,  0],
  ['flCalm',       'Calma entre episodios (s; Loka 6)',   0,  30, 0.1,  0],
  // Geometry: geoAmt en 0 lo apaga
  ['geoAmt',    'Geometry (intensidad)',       0,    1,    0.01,  0],
  ['geoScale',  'Tamaño del patrón',           1,    40,   0.1,   3.5],
  ['geoSpeed',  'Velocidad de cambio',         0,    2,    0.01,  0.5],
  ['geoColor',  'Variedad de color',           0,    2,    0.01,  0.7],
  ['geoDetail', 'Detalle del patrón',          1,    4,    0.1,   2],
  ['geoPulse',  'Pulsación',                   0,    1,    0.01,  0.3],
  ['geoFuse',   'Fusión con la superficie',    0,    1,    0.01,  1],
  ['geoSurf',   'Solo en superficies',         0,    1,    0.01,  1],
  ['geoPersp',  'Escorzo',                     0,    1,    0.01,  1],
  ['geoHex',    'Tesela hexagonal',            0,    1,    0.01,  0],
  ['geoKal',    'Caleidoscopio de la textura', 0,    1,    0.01,  0],
];

const DEFAULT_SETTINGS = {
  melt: 0.045,
  speed: 0.22,
  breath: 0.020,
  scale: 4.5,
  shape: 1,
  depthAmt: 1,
  parallax: 0.012,
  invert: false,
  photoDuration: 15,
  geoAmt: 0,
  geoScale: 3.5,
  geoSpeed: 0.5,
  geoColor: 0.7,
  geoDetail: 2,
  geoPulse: 0.3, geoFuse: 1, geoSurf: 1, geoHex: 0, geoKal: 0, geoPersp: 1,
  mlAmt: 0, mlStripes: 0, mlPeriod: 0, mlTravel: 0, mlHoriz: 0, mlDir: 0, mlNear: 0, mlDepthPh: 0,
  flAmt: 0, flScale: 0, flTwist: 0, flTwistSpeed: 0, flEpisode: 0, flCalm: 0,
};

const P = {};
const sliderInputs = {};
const sliderReadouts = {};
const sliderRows = {};

let prog = null;
let U = {};
let GPU_MAX_TEX = 4096;
let MAX_TEX = 4096;

const img = { tex: null, w: 1, h: 1, fbo: null };
const dep = { tex: null, w: 1, h: 1, fbo: null };
const packed = { tex: null, w: 0, h: 0, fbo: null };

// Application state
let itemsCache = [];
let availableModels = [];
let modelLabels = {};
let currentItem = null;
let selectedModel = '';
let previewMode = 'empty'; // 'empty' | 'video-packed' | 'video-plain' | 'photo'
let loadGeneration = 0;

let photoDuration = 15;
let photoTime = 0;
let photoPlaying = true;
let isScrubbing = false;

let lastUploadedVideoTime = -1;
let videoFrameDirty = false;
let plainVideoSize = { w: 0, h: 0 };

let saveTimer = null;
let pendingSaveItemId = null;
let pollTimer = null;
let currentRenderOpenPath = '';
let renderOverlayActive = false;

let lastFrameMs = 0;
let fpsFrames = 0;
let fpsSince = 0;

function api() {
  return window.pywebview && window.pywebview.api;
}

function setStageMessage(text) {
  const box = $('stageMessage');
  if (!text) {
    box.textContent = '';
    box.classList.add('hidden');
  } else {
    box.textContent = text;
    box.classList.remove('hidden');
  }
}

function formatTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) sec = 0;
  const mins = Math.floor(sec / 60);
  const rem = sec - mins * 60;
  const secs = Math.floor(rem);
  const tenths = Math.floor((rem - secs) * 10);
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}.${tenths}`;
}

function formatEta(etaS) {
  if (etaS === null || etaS === undefined || !Number.isFinite(etaS) || etaS < 0) return '';
  const total = Math.round(etaS);
  if (total < 60) return `ETA: ${total} s`;
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `ETA: ${m}m ${String(s).padStart(2, '0')}s`;
}

function withCacheBust(url) {
  if (!url) return '';
  const sep = url.includes('?') ? '&' : '?';
  return `${url}${sep}v=${Date.now()}`;
}

function compileShader(type, src) {
  const s = gl.createShader(type);
  gl.shaderSource(s, src);
  gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) {
    throw new Error(gl.getShaderInfoLog(s) || 'Error compilando shader');
  }
  return s;
}

async function initWebGL() {
  if (!gl) {
    setStageMessage('WebView2 no soporta WebGL2.');
    return;
  }

  const resp = await fetch('/shaders/drifting_core.glsl', { cache: 'no-store' });
  if (!resp.ok) {
    throw new Error(`No se pudo cargar drifting_core.glsl (${resp.status})`);
  }
  const coreGlsl = await resp.text();
  const fsSource = `#version 300 es\nprecision highp float;\n${coreGlsl}`;

  prog = gl.createProgram();
  gl.attachShader(prog, compileShader(gl.VERTEX_SHADER, VS));
  gl.attachShader(prog, compileShader(gl.FRAGMENT_SHADER, fsSource));
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    throw new Error(gl.getProgramInfoLog(prog) || 'Error enlazando shader');
  }
  gl.useProgram(prog);

  const vbo = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]),
    gl.STATIC_DRAW
  );
  const aPos = gl.getAttribLocation(prog, 'a_pos');
  gl.enableVertexAttribArray(aPos);
  gl.vertexAttribPointer(aPos, 2, gl.FLOAT, false, 0, 0);

  U = {};
  for (let i = 0, n = gl.getProgramParameter(prog, gl.ACTIVE_UNIFORMS); i < n; i++) {
    const name = gl.getActiveUniform(prog, i).name;
    U[name] = gl.getUniformLocation(prog, name);
  }
  gl.uniform1i(U.u_tex, 0);
  gl.uniform1i(U.u_depth, 1);

  GPU_MAX_TEX = gl.getParameter(gl.MAX_TEXTURE_SIZE);
  MAX_TEX = Math.min(GPU_MAX_TEX, 4096);

  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);

  img.tex = gl.createTexture();
  dep.tex = gl.createTexture();
  packed.tex = gl.createTexture();

  img.fbo = gl.createFramebuffer();
  dep.fbo = gl.createFramebuffer();
  packed.fbo = gl.createFramebuffer();

  configureSamplingTexture(img.tex);
  configureSamplingTexture(dep.tex);
  configurePackedTexture(packed.tex);

  uploadNeutralImage();
  uploadNeutralDepth();
}

function configureSamplingTexture(tex) {
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.MIRRORED_REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.MIRRORED_REPEAT);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
}

function configurePackedTexture(tex) {
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
}

function uploadNeutralImage() {
  if (!gl) return;
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, img.tex);
  gl.texImage2D(
    gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE,
    new Uint8Array([11, 12, 16, 255])
  );
  configureSamplingTexture(img.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  img.w = 1;
  img.h = 1;
  layout();
}

function uploadNeutralDepth() {
  if (!gl) return;
  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, dep.tex);
  gl.texImage2D(
    gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE,
    new Uint8Array([128, 128, 128, 255])
  );
  configureSamplingTexture(dep.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  dep.w = 1;
  dep.h = 1;
}

function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return c;
}

function fitToCanvas(source, maxSide) {
  const sw = source.videoWidth || source.naturalWidth || source.width;
  const sh = source.videoHeight || source.naturalHeight || source.height;
  const s = Math.min(1, maxSide / Math.max(sw, sh));
  const w = Math.max(1, Math.round(sw * s));
  const h = Math.max(1, Math.round(sh * s));
  const c = makeCanvas(w, h);
  c.getContext('2d').drawImage(source, 0, 0, w, h);
  return c;
}

function uploadImageSource(source) {
  const sw = source.naturalWidth || source.width;
  const sh = source.naturalHeight || source.height;
  const uploadable = Math.max(sw, sh) > MAX_TEX ? fitToCanvas(source, MAX_TEX) : source;
  const w = uploadable.naturalWidth || uploadable.width;
  const h = uploadable.naturalHeight || uploadable.height;

  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, img.tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, uploadable);
  configureSamplingTexture(img.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  img.w = w;
  img.h = h;
  layout();
}

function uploadDepthImageSource(source) {
  const sw = source.naturalWidth || source.width;
  const sh = source.naturalHeight || source.height;
  const uploadable = Math.max(sw, sh) > MAX_TEX ? fitToCanvas(source, MAX_TEX) : source;
  const w = uploadable.naturalWidth || uploadable.width;
  const h = uploadable.naturalHeight || uploadable.height;

  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, dep.tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, uploadable);
  configureSamplingTexture(dep.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  dep.w = w;
  dep.h = h;
}

function ensurePackedFbos(W, H) {
  if (packed.w === W && packed.h === H) return;

  gl.activeTexture(gl.TEXTURE2);
  gl.bindTexture(gl.TEXTURE_2D, packed.tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, W, 2 * H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  configurePackedTexture(packed.tex);
  gl.bindFramebuffer(gl.FRAMEBUFFER, packed.fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, packed.tex, 0);

  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, img.tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  configureSamplingTexture(img.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.bindFramebuffer(gl.FRAMEBUFFER, img.fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, img.tex, 0);

  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, dep.tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
  configureSamplingTexture(dep.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.bindFramebuffer(gl.FRAMEBUFFER, dep.fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, dep.tex, 0);

  gl.bindFramebuffer(gl.FRAMEBUFFER, null);

  packed.w = W;
  packed.h = H;
  img.w = W;
  img.h = H;
  dep.w = W;
  dep.h = H;
  layout();
}

function uploadPackedVideoFrame(video) {
  const W = video.videoWidth;
  const H = Math.floor(video.videoHeight / 2);
  if (W <= 0 || H <= 0) return;

  ensurePackedFbos(W, H);

  gl.activeTexture(gl.TEXTURE2);
  gl.bindTexture(gl.TEXTURE_2D, packed.tex);
  gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, video);

  gl.bindFramebuffer(gl.READ_FRAMEBUFFER, packed.fbo);

  gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, img.fbo);
  gl.blitFramebuffer(0, 0, W, H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST);

  gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, dep.fbo);
  gl.blitFramebuffer(0, H, W, 2 * H, 0, 0, W, H, gl.COLOR_BUFFER_BIT, gl.NEAREST);

  gl.bindFramebuffer(gl.READ_FRAMEBUFFER, null);
  gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER, null);

  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, img.tex);
  gl.generateMipmap(gl.TEXTURE_2D);

  gl.activeTexture(gl.TEXTURE1);
  gl.bindTexture(gl.TEXTURE_2D, dep.tex);
  gl.generateMipmap(gl.TEXTURE_2D);
}

function uploadPlainVideoFrame(video) {
  const W = video.videoWidth;
  const H = video.videoHeight;
  if (W <= 0 || H <= 0) return;

  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, img.tex);
  if (plainVideoSize.w !== W || plainVideoSize.h !== H) {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, video);
    configureSamplingTexture(img.tex);
    plainVideoSize = { w: W, h: H };
    img.w = W;
    img.h = H;
    layout();
  } else {
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, video);
  }
  gl.generateMipmap(gl.TEXTURE_2D);
}

function layout() {
  if (!gl || !canvasWrap) return;
  const availW = Math.max(1, canvasWrap.clientWidth);
  const availH = Math.max(1, canvasWrap.clientHeight);
  const iw = Math.max(1, img.w);
  const ih = Math.max(1, img.h);
  const s = Math.min(availW / iw, availH / ih);
  const cssW = Math.max(1, Math.floor(iw * s));
  const cssH = Math.max(1, Math.floor(ih * s));
  const resScale = parseFloat($('rSel').value) || 1;
  const dpr = window.devicePixelRatio || 1;
  const scale = Math.min(dpr * resScale, MAX_TEX / Math.max(cssW, cssH));

  canvas.style.width = `${cssW}px`;
  canvas.style.height = `${cssH}px`;
  canvas.width = Math.max(1, Math.round(cssW * scale));
  canvas.height = Math.max(1, Math.round(cssH * scale));
  gl.viewport(0, 0, canvas.width, canvas.height);
}

const lodFor = (size, target) => Math.max(0, Math.log2(size / target));

function draw(seconds) {
  if (!gl || !prog) return;
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  gl.viewport(0, 0, canvas.width, canvas.height);

  gl.uniform1f(U.u_time, seconds);
  gl.uniform1f(U.u_aspect, img.w / Math.max(1, img.h));
  gl.uniform2f(U.u_texel, 1 / Math.max(1, img.w), 1 / Math.max(1, img.h));
  gl.uniform2f(U.u_dtexel, 1 / Math.max(1, dep.w), 1 / Math.max(1, dep.h));
  gl.uniform1f(U.u_lod, lodFor(Math.max(img.w, img.h), 256));
  gl.uniform1f(U.u_dlod, lodFor(Math.max(dep.w, dep.h), 160));
  gl.uniform1f(U.u_dfine, lodFor(Math.max(dep.w, dep.h), 768));

  for (const key in P) {
    if (U[`u_${key}`] !== undefined && U[`u_${key}`] !== null) {
      gl.uniform1f(U[`u_${key}`], P[key]);
    }
  }
  const isVideo = currentItem && currentItem.kind === 'video';
  if (U.u_parallax !== undefined && U.u_parallax !== null) {
    gl.uniform1f(U.u_parallax, isVideo ? 0.0 : P.parallax);
  }
  if (U.u_fix !== undefined && U.u_fix !== null) {
    gl.uniform1f(U.u_fix, 1.0);
  }
  gl.uniform1f(U.u_invert, $('cInvert').checked ? 1.0 : 0.0);
  gl.uniform1i(U.u_view, $('cView').checked ? 1 : 0);

  const [steps, sub] = QUALITY[$('qSel').value] || QUALITY.high;
  gl.uniform1i(U.u_steps, steps);
  gl.uniform1i(U.u_sub, sub);

  gl.drawArrays(gl.TRIANGLES, 0, 6);
}

function activeVideoEl() {
  if (previewMode === 'video-packed') return packedVideo;
  if (previewMode === 'video-plain') return plainVideo;
  return null;
}

function clearVideoElement(video) {
  video.pause();
  if (video.getAttribute('src')) {
    video.removeAttribute('src');
    video.load();
  }
}

function attachVideoListeners(video, modeName) {
  video.addEventListener('loadeddata', () => {
    if (previewMode !== modeName) return;
    videoFrameDirty = true;
    setStageMessage('');
    updateTransportUi();
  });
  video.addEventListener('loadedmetadata', () => {
    if (previewMode !== modeName) return;
    updateTransportUi();
  });
  video.addEventListener('seeked', () => {
    if (previewMode !== modeName) return;
    videoFrameDirty = true;
    updateTransportUi();
  });
  video.addEventListener('play', () => {
    if (previewMode === modeName) updateTransportUi();
  });
  video.addEventListener('pause', () => {
    if (previewMode === modeName) updateTransportUi();
  });
  video.addEventListener('error', () => {
    if (previewMode === modeName) {
      setStageMessage('No se pudo cargar el video de vista previa.');
    }
  });
}

function updateTransportUi() {
  const btn = $('playPauseBtn');
  const scrubber = $('timeScrubber');
  const readout = $('timeReadout');

  if (!currentItem || previewMode === 'empty') {
    btn.disabled = true;
    btn.textContent = 'Reproducir';
    scrubber.disabled = true;
    scrubber.max = 1;
    scrubber.value = 0;
    readout.textContent = '00:00.0 / 00:00.0';
    return;
  }

  btn.disabled = false;
  scrubber.disabled = false;

  if (currentItem.kind === 'photo') {
    btn.textContent = photoPlaying ? 'Pausar' : 'Reproducir';
    const dur = Math.max(1, photoDuration);
    scrubber.max = dur;
    scrubber.step = 0.05;
    if (!isScrubbing) {
      scrubber.value = Math.min(dur, Math.max(0, photoTime));
    }
    const displayT = isScrubbing ? parseFloat(scrubber.value) : photoTime;
    readout.textContent = `${formatTime(displayT)} / ${formatTime(dur)}`;
    return;
  }

  const vid = activeVideoEl();
  const playing = vid ? !vid.paused : false;
  btn.textContent = playing ? 'Pausar' : 'Reproducir';
  const dur = vid && Number.isFinite(vid.duration) && vid.duration > 0
    ? vid.duration
    : (currentItem.duration || 0);
  const cur = vid ? vid.currentTime : 0;
  scrubber.max = Math.max(0.01, dur);
  scrubber.step = 0.01;
  if (!isScrubbing) {
    scrubber.value = Math.min(dur, Math.max(0, cur));
  }
  const displayT = isScrubbing ? parseFloat(scrubber.value) : cur;
  readout.textContent = `${formatTime(displayT)} / ${formatTime(dur)}`;
}

function frameLoop(now) {
  const dt = lastFrameMs ? Math.min(0.1, (now - lastFrameMs) / 1000) : 0;
  lastFrameMs = now;

  if (++fpsFrames && now - fpsSince >= 500) {
    const fps = Math.round((fpsFrames * 1000) / Math.max(1, now - fpsSince));
    $('fps').textContent = `${fps} FPS · ${canvas.width}×${canvas.height} px`;
    fpsFrames = 0;
    fpsSince = now;
  }

  let shaderSeconds = 0;

  if (!renderOverlayActive && currentItem) {
    if (previewMode === 'video-packed' || previewMode === 'video-plain') {
      const vid = activeVideoEl();
      if (vid && vid.readyState >= 2) {
        const curT = vid.currentTime;
        const needsUpload = videoFrameDirty || (!vid.paused && Math.abs(curT - lastUploadedVideoTime) > 1e-5) || Math.abs(curT - lastUploadedVideoTime) > 1e-4;
        if (needsUpload) {
          if (previewMode === 'video-packed') {
            uploadPackedVideoFrame(vid);
          } else {
            uploadPlainVideoFrame(vid);
          }
          lastUploadedVideoTime = curT;
          videoFrameDirty = false;
        }
        shaderSeconds = curT;
      }
      if (!isScrubbing) updateTransportUi();
    } else if (previewMode === 'photo') {
      if (photoPlaying) {
        photoTime = (photoTime + dt) % Math.max(1, photoDuration);
      }
      shaderSeconds = photoTime;
      if (!isScrubbing) updateTransportUi();
    }
  }

  if (!renderOverlayActive) {
    draw(shaderSeconds);
  }

  requestAnimationFrame(frameLoop);
}

// ---------------------------------------------------------------- Sliders & settings
function buildEffectSliders() {
  const container = $('sliders');
  container.innerHTML = '';
  const HEADS = { mlAmt: 'Melting', flAmt: 'Flowing', geoAmt: 'Geometry' };
  let firstHead = null;

  for (const [key, label, min, max, step, value] of PARAMS) {
    P[key] = value;
    if (HEADS[key]) {
      const head = document.createElement('h2');
      head.textContent = HEADS[key];
      container.appendChild(head);
      if (!firstHead) firstHead = head;
    }
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `<label for="s_${key}"><span>${label}</span><span>${value}</span></label>
      <input type="range" id="s_${key}" min="${min}" max="${max}" step="${step}" value="${value}" />`;
    const input = row.querySelector('input');
    const readout = row.querySelector('label span:last-child');
    input.addEventListener('input', (e) => {
      const val = parseFloat(e.target.value);
      P[key] = val;
      readout.textContent = e.target.value;
      scheduleSettingsSave();
    });
    sliderInputs[key] = input;
    sliderReadouts[key] = readout;
    sliderRows[key] = row;
    container.appendChild(row);
  }

  // Photo-only duration slider
  const durRow = document.createElement('div');
  durRow.className = 'row hidden';
  durRow.innerHTML = `<label for="s_photoDuration"><span>Duración MP4 (foto)</span><span>${DEFAULT_SETTINGS.photoDuration} s</span></label>
    <input type="range" id="s_photoDuration" min="5" max="60" step="1" value="${DEFAULT_SETTINGS.photoDuration}" />`;
  const durInput = durRow.querySelector('input');
  const durReadout = durRow.querySelector('label span:last-child');
  durInput.addEventListener('input', (e) => {
    const val = parseInt(e.target.value, 10) || 15;
    photoDuration = val;
    if (photoTime >= photoDuration) photoTime = 0;
    durReadout.textContent = `${val} s`;
    updateTransportUi();
    scheduleSettingsSave();
  });
  sliderInputs.photoDuration = durInput;
  sliderReadouts.photoDuration = durReadout;
  sliderRows.photoDuration = durRow;
  container.insertBefore(durRow, firstHead);   // queda con los ajustes generales, antes de las capas
}

function collectCurrentSettings() {
  const out = {};
  for (const [key] of PARAMS) {
    out[key] = P[key];
  }
  out.invert = $('cInvert').checked;
  out.photoDuration = photoDuration;
  return out;
}

function applyItemSettingsToUi(item) {
  const s = Object.assign({}, DEFAULT_SETTINGS, (item && item.settings) || {});
  for (const [key, , , , , defVal] of PARAMS) {
    const val = s[key] !== undefined ? Number(s[key]) : defVal;
    P[key] = val;
    if (sliderInputs[key]) {
      sliderInputs[key].value = String(val);
      sliderReadouts[key].textContent = String(val);
    }
  }
  photoDuration = Math.max(5, Math.min(60, parseInt(s.photoDuration ?? 15, 10) || 15));
  if (sliderInputs.photoDuration) {
    sliderInputs.photoDuration.value = String(photoDuration);
    sliderReadouts.photoDuration.textContent = `${photoDuration} s`;
  }
  $('cInvert').checked = Boolean(s.invert);

  const isPhoto = Boolean(item && item.kind === 'photo');
  sliderRows.parallax.classList.toggle('hidden', !isPhoto);
  sliderRows.photoDuration.classList.toggle('hidden', !isPhoto);
}

function scheduleSettingsSave() {
  if (!currentItem) return;
  pendingSaveItemId = currentItem.id;
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    flushSettingsSave();
  }, 300);
}

async function flushSettingsSave() {
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
  }
  if (!pendingSaveItemId || !api()) return;
  const targetId = pendingSaveItemId;
  pendingSaveItemId = null;
  const payload = collectCurrentSettings();
  try {
    const updated = await api().save_settings(targetId, payload);
    if (currentItem && currentItem.id === targetId && updated && updated.settings) {
      currentItem.settings = updated.settings;
    }
    const idx = itemsCache.findIndex((it) => it.id === targetId);
    if (idx >= 0 && updated) {
      itemsCache[idx] = updated;
    }
  } catch (err) {
    console.error('Error guardando ajustes:', err);
  }
}

// ---------------------------------------------------------------- UI rendering
function renderLibraryList() {
  const list = $('libraryList');
  list.innerHTML = '';

  if (!itemsCache.length) {
    list.innerHTML = '<div class="library-empty">No hay videos ni fotos todavía.</div>';
    return;
  }

  for (const item of itemsCache) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lib-item' + (currentItem && currentItem.id === item.id ? ' active' : '');

    const hasAnyDepth = Boolean(
      item.depths && Object.values(item.depths).some((d) => d && d.ready)
    );
    const kindLabel = item.kind === 'photo' ? 'Foto' : 'Video';
    const dimText = item.width && item.height ? `${item.width}×${item.height}` : '';
    const durText = item.kind === 'video' && item.duration ? ` · ${item.duration.toFixed(1)}s` : '';

    btn.innerHTML = `
      <div class="lib-left">
        <div class="lib-top">
          <span class="kind-tag">${kindLabel}</span>
          <span class="lib-name" title="${escapeHtml(item.name || item.id)}">${escapeHtml(item.name || item.id)}</span>
        </div>
        <div class="lib-meta">${escapeHtml(dimText + durText)}</div>
      </div>
      <span class="lib-check ${hasAnyDepth ? '' : 'none'}" title="${hasAnyDepth ? 'Profundidad lista' : 'Sin profundidad'}">${hasAnyDepth ? '✓' : '○'}</span>
    `;
    btn.addEventListener('click', () => selectItem(item.id));
    list.appendChild(btn);
  }
}

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function renderWarnings() {
  const box = $('warnings');
  const warnings = currentItem && Array.isArray(currentItem.warnings) ? currentItem.warnings : [];
  if (!warnings.length) {
    box.innerHTML = '';
    box.classList.add('hidden');
    return;
  }
  box.innerHTML = `<ul>${warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join('')}</ul>`;
  box.classList.remove('hidden');
}

function renderModelControls(jobRunning) {
  const sel = $('modelSel');
  if (sel.options.length !== availableModels.length) {
    sel.innerHTML = '';
    for (const m of availableModels) {
      const opt = document.createElement('option');
      opt.value = m;
      opt.textContent = modelLabels[m] || m;
      sel.appendChild(opt);
    }
  }
  if (selectedModel && availableModels.includes(selectedModel)) {
    sel.value = selectedModel;
  } else if (availableModels.length) {
    selectedModel = availableModels[0];
    sel.value = selectedModel;
  }

  const badge = $('depthBadge');
  const calcBtn = $('calcDepthBtn');
  const renderBtn = $('renderBtn');

  if (!currentItem) {
    badge.className = 'badge pending';
    badge.textContent = 'Sin elemento';
    calcBtn.textContent = 'Calcular profundidad';
    calcBtn.disabled = true;
    renderBtn.disabled = true;
    return;
  }

  const depths = currentItem.depths || {};
  const curDepth = depths[selectedModel];
  const isReady = Boolean(curDepth && curDepth.ready);
  const otherReady = Object.entries(depths).some(([m, d]) => m !== selectedModel && d && d.ready);
  const modelLabel = modelLabels[selectedModel] || selectedModel;

  if (isReady) {
    badge.className = 'badge ready';
    const dims = curDepth.width && curDepth.height ? ` · ${curDepth.width}×${curDepth.height}` : '';
    badge.textContent = `Listo${dims}`;
    calcBtn.textContent = 'Re-calcular';
  } else {
    badge.className = 'badge pending';
    badge.textContent = 'Sin calcular';
    calcBtn.textContent = otherReady ? `Recalcular con ${modelLabel}` : 'Calcular profundidad';
  }

  sel.disabled = jobRunning;
  calcBtn.disabled = jobRunning;
  renderBtn.disabled = jobRunning || !isReady;
  $('importBtn').disabled = jobRunning;
}

function renderRendersList() {
  const container = $('rendersList');
  container.innerHTML = '';
  if (!currentItem || !Array.isArray(currentItem.renders) || !currentItem.renders.length) {
    return;
  }

  const sorted = [...currentItem.renders].sort((a, b) => {
    const ca = String(a.created_at || '');
    const cb = String(b.created_at || '');
    return cb.localeCompare(ca);
  });

  for (const r of sorted) {
    const card = document.createElement('div');
    card.className = 'render-item';
    const fileLabel = (r.file || 'render.mp4').split(/[\\/]/).pop();
    const mLabel = modelLabels[r.model] || r.model || '';
    const dims = r.width && r.height ? `${r.width}×${r.height}` : '';
    const durSec = r.duration ?? (r.frames && r.fps ? r.frames / r.fps : 0);
    const dur = durSec ? `${Number(durSec).toFixed(1)}s` : '';
    const parts = [mLabel, dims, dur].filter(Boolean).join(' · ');

    card.innerHTML = `
      <div class="render-name" title="${escapeHtml(r.file || '')}">${escapeHtml(fileLabel)}</div>
      <div class="render-meta">${escapeHtml(parts)}</div>
      <div class="render-actions">
        <button type="button" class="btn-mini primary">Ver aquí</button>
        <button type="button" class="btn-mini">Abrir carpeta</button>
      </div>
    `;
    const [viewBtn, folderBtn] = card.querySelectorAll('button');
    const url = r.url || '';
    const relForExplorer = url || `${currentItem.id}/${r.file || ''}`;
    viewBtn.addEventListener('click', () => openRenderOverlay(url, fileLabel, relForExplorer));
    folderBtn.addEventListener('click', () => api().open_path(relForExplorer));
    container.appendChild(card);
  }
}

// ---------------------------------------------------------------- Media loading
function loadImagePromise(url) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.crossOrigin = 'anonymous';
    im.onload = () => resolve(im);
    im.onerror = () => reject(new Error(`No se pudo cargar ${url}`));
    im.src = withCacheBust(url);
  });
}

async function loadItemPreview() {
  const gen = ++loadGeneration;
  lastUploadedVideoTime = -1;
  videoFrameDirty = false;
  plainVideoSize = { w: 0, h: 0 };
  packed.w = 0;
  packed.h = 0;

  clearVideoElement(packedVideo);
  clearVideoElement(plainVideo);

  if (!currentItem) {
    previewMode = 'empty';
    uploadNeutralImage();
    uploadNeutralDepth();
    setStageMessage('Importa un video o una foto para comenzar.');
    updateTransportUi();
    return;
  }

  const depthInfo = currentItem.depths && currentItem.depths[selectedModel];
  const depthReady = Boolean(depthInfo && depthInfo.ready);
  const depthUrl = currentItem.urls && currentItem.urls.depths ? currentItem.urls.depths[selectedModel] : '';
  const sourceUrl = currentItem.urls && currentItem.urls.source ? currentItem.urls.source : '';

  if (currentItem.kind === 'video') {
    if (depthReady && depthUrl) {
      previewMode = 'video-packed';
      setStageMessage('Cargando vista previa con profundidad...');
      packedVideo.src = withCacheBust(depthUrl);
      packedVideo.load();
      packedVideo.play().catch(() => {});
    } else if (sourceUrl) {
      previewMode = 'video-plain';
      uploadNeutralDepth();
      setStageMessage('Cargando video (sin profundidad calculada aún)...');
      plainVideo.src = withCacheBust(sourceUrl);
      plainVideo.load();
      plainVideo.play().catch(() => {});
    } else {
      previewMode = 'empty';
      setStageMessage('No se encontró el archivo de video.');
    }
    updateTransportUi();
    return;
  }

  // Photo mode
  previewMode = 'photo';
  photoTime = 0;
  photoPlaying = true;
  setStageMessage('Cargando foto...');

  try {
    const colorImg = await loadImagePromise(sourceUrl);
    if (gen !== loadGeneration) return;
    uploadImageSource(colorImg);

    if (depthReady && depthUrl) {
      const depthImg = await loadImagePromise(depthUrl);
      if (gen !== loadGeneration) return;
      uploadDepthImageSource(depthImg);
    } else {
      uploadNeutralDepth();
    }
    setStageMessage('');
  } catch (err) {
    if (gen !== loadGeneration) return;
    console.error(err);
    setStageMessage(err.message || 'Error cargando la foto.');
  }
  updateTransportUi();
}

async function selectItem(itemId, { keepOverlay = false } = {}) {
  await flushSettingsSave();
  if (!keepOverlay && renderOverlayActive) {
    closeRenderOverlay();
  }

  let item = null;
  if (api()) {
    try {
      item = await api().get_item(itemId);
    } catch (err) {
      console.error('Error leyendo item:', err);
    }
  }
  if (!item) {
    item = itemsCache.find((it) => it.id === itemId) || null;
  }
  currentItem = item;
  if (currentItem) {
    const idx = itemsCache.findIndex((it) => it.id === currentItem.id);
    if (idx >= 0) itemsCache[idx] = currentItem;

    if (currentItem.active_model && availableModels.includes(currentItem.active_model)) {
      selectedModel = currentItem.active_model;
    } else {
      const readyModel = availableModels.find(
        (m) => currentItem.depths && currentItem.depths[m] && currentItem.depths[m].ready
      );
      if (readyModel) {
        selectedModel = readyModel;
      } else if (!selectedModel && availableModels.length) {
        selectedModel = availableModels[0];
      }
    }
  }

  applyItemSettingsToUi(currentItem);
  renderLibraryList();
  renderWarnings();
  renderModelControls(false);
  renderRendersList();
  await loadItemPreview();
}

// ---------------------------------------------------------------- Render overlay
function openRenderOverlay(url, title, relPath) {
  if (!url) return;
  renderOverlayActive = true;
  currentRenderOpenPath = relPath || url;

  // Pause preview playback while playing final MP4
  packedVideo.pause();
  plainVideo.pause();

  $('renderTitle').textContent = title || 'Render final';
  $('renderOverlay').classList.remove('hidden');
  renderPlayer.src = withCacheBust(url);
  renderPlayer.load();
  renderPlayer.play().catch(() => {});
}

function closeRenderOverlay() {
  renderOverlayActive = false;
  $('renderOverlay').classList.add('hidden');
  renderPlayer.pause();
  if (renderPlayer.getAttribute('src')) {
    renderPlayer.removeAttribute('src');
    renderPlayer.load();
  }

  if (currentItem && currentItem.kind === 'video') {
    const vid = activeVideoEl();
    if (vid) vid.play().catch(() => {});
  }
}

// ---------------------------------------------------------------- Jobs & polling
function updateJobUi(job) {
  const depthBox = $('depthJobBox');
  const renderBox = $('renderJobBox');

  if (!job || !job.kind) {
    depthBox.classList.add('hidden');
    renderBox.classList.add('hidden');
    renderModelControls(false);
    return;
  }

  const isDepth = job.kind === 'depth';
  const box = isDepth ? depthBox : renderBox;
  const otherBox = isDepth ? renderBox : depthBox;
  const msgEl = $(isDepth ? 'depthJobMsg' : 'renderJobMsg');
  const pctEl = $(isDepth ? 'depthJobPct' : 'renderJobPct');
  const barEl = $(isDepth ? 'depthBar' : 'renderBar');
  const etaEl = $(isDepth ? 'depthEta' : 'renderEta');
  const cancelBtn = $(isDepth ? 'cancelDepthBtn' : 'cancelRenderBtn');

  otherBox.classList.add('hidden');
  box.classList.remove('hidden');
  box.classList.toggle('error', Boolean(job.error));

  const pct = Math.max(0, Math.min(100, Number(job.percent) || 0));
  barEl.style.width = `${pct.toFixed(1)}%`;
  pctEl.textContent = `${Math.round(pct)}%`;

  if (job.error) {
    msgEl.textContent = job.error;
    etaEl.textContent = '';
    cancelBtn.classList.add('hidden');
  } else if (job.cancelled) {
    msgEl.textContent = 'Proceso cancelado.';
    etaEl.textContent = '';
    cancelBtn.classList.add('hidden');
  } else if (job.active) {
    msgEl.textContent = job.message || 'Procesando...';
    etaEl.textContent = formatEta(job.eta_s);
    cancelBtn.classList.remove('hidden');
  } else {
    msgEl.textContent = job.message || 'Completado';
    etaEl.textContent = '';
    cancelBtn.classList.add('hidden');
  }

  renderModelControls(Boolean(job.active));
}

function startPollingJob() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    if (!api()) return;
    try {
      const job = await api().get_job_status();
      updateJobUi(job);
      if (!job.active) {
        clearInterval(pollTimer);
        pollTimer = null;
        await handleJobFinished(job);
      }
    } catch (err) {
      console.error('Error consultando estado del trabajo:', err);
    }
  }, 250);
}

async function handleJobFinished(job) {
  if (!job || job.error || job.cancelled || !job.done) {
    renderModelControls(false);
    return;
  }

  const data = await api().list_items();
  itemsCache = data.items || [];
  availableModels = data.available_models || availableModels;
  modelLabels = data.model_labels || modelLabels;

  const targetId = job.item_id || (currentItem && currentItem.id);
  if (!targetId) return;

  if (job.kind === 'depth' && job.model) {
    selectedModel = job.model;
  }

  const updated = await api().get_item(targetId);
  currentItem = updated;
  applyItemSettingsToUi(currentItem);
  renderLibraryList();
  renderWarnings();
  renderModelControls(false);
  renderRendersList();

  if (job.kind === 'depth') {
    await loadItemPreview();
  } else if (job.kind === 'render') {
    const res = job.result || {};
    const sorted = [...(currentItem.renders || [])].sort((a, b) =>
      String(b.created_at || '').localeCompare(String(a.created_at || ''))
    );
    const matched = sorted.find(
      (r) => (res.url && r.url === res.url) || (res.file && r.file === res.file)
    ) || sorted[0];
    const renderUrl = res.url || (res.render && res.render.url) || (matched && matched.url);
    const fileName = ((matched && matched.file) || res.file || 'render.mp4').split(/[\\/]/).pop();
    if (renderUrl) {
      openRenderOverlay(renderUrl, fileName, renderUrl);
    }
  }
}

// ---------------------------------------------------------------- Event wiring
function bindUiEvents() {
  $('importBtn').addEventListener('click', async () => {
    if (!api()) return;
    await flushSettingsSave();
    const res = await api().import_dialog();
    if (!res || res.cancelled) return;
    if (res.error) {
      setStageMessage(`No se pudo importar: ${res.error}`);
      return;
    }
    const listData = await api().list_items();
    itemsCache = listData.items || [];
    availableModels = listData.available_models || availableModels;
    modelLabels = listData.model_labels || modelLabels;
    if (res.item && res.item.id) {
      await selectItem(res.item.id);
    } else {
      renderLibraryList();
    }
  });

  $('modelSel').addEventListener('change', async (e) => {
    selectedModel = e.target.value;
    renderModelControls(false);
    await loadItemPreview();
  });

  $('calcDepthBtn').addEventListener('click', async () => {
    if (!api() || !currentItem) return;
    await flushSettingsSave();
    const res = await api().start_depth(currentItem.id, selectedModel);
    if (!res || !res.ok) {
      updateJobUi({
        kind: 'depth',
        active: false,
        error: (res && res.error) || 'No se pudo iniciar el cálculo de profundidad.',
      });
      return;
    }
    updateJobUi(res.job);
    startPollingJob();
  });

  $('renderBtn').addEventListener('click', async () => {
    if (!api() || !currentItem) return;
    await flushSettingsSave();
    const settingsPayload = collectCurrentSettings();
    const res = await api().start_render(currentItem.id, selectedModel, settingsPayload);
    if (!res || !res.ok) {
      updateJobUi({
        kind: 'render',
        active: false,
        error: (res && res.error) || 'No se pudo iniciar el render final.',
      });
      return;
    }
    updateJobUi(res.job);
    startPollingJob();
  });

  $('cancelDepthBtn').addEventListener('click', () => api() && api().cancel_job());
  $('cancelRenderBtn').addEventListener('click', () => api() && api().cancel_job());

  $('cInvert').addEventListener('change', () => scheduleSettingsSave());
  $('rSel').addEventListener('change', layout);

  $('playPauseBtn').addEventListener('click', () => {
    if (!currentItem) return;
    if (currentItem.kind === 'photo') {
      photoPlaying = !photoPlaying;
      updateTransportUi();
      return;
    }
    const vid = activeVideoEl();
    if (!vid) return;
    if (vid.paused) {
      vid.play().catch(() => {});
    } else {
      vid.pause();
    }
    updateTransportUi();
  });

  const scrubber = $('timeScrubber');
  scrubber.addEventListener('pointerdown', () => { isScrubbing = true; });
  scrubber.addEventListener('input', (e) => {
    const t = parseFloat(e.target.value) || 0;
    if (currentItem && currentItem.kind === 'photo') {
      photoTime = t;
    } else {
      const vid = activeVideoEl();
      if (vid && Number.isFinite(t)) {
        vid.currentTime = t;
        videoFrameDirty = true;
      }
    }
    updateTransportUi();
  });
  const endScrub = () => { isScrubbing = false; };
  scrubber.addEventListener('change', endScrub);
  window.addEventListener('pointerup', endScrub);

  $('backToPreviewBtn').addEventListener('click', closeRenderOverlay);
  $('openRenderFolderBtn').addEventListener('click', () => {
    if (api() && currentRenderOpenPath) {
      api().open_path(currentRenderOpenPath);
    }
  });

  attachVideoListeners(packedVideo, 'video-packed');
  attachVideoListeners(plainVideo, 'video-plain');
  new ResizeObserver(layout).observe(canvasWrap);
}

async function bootApp() {
  buildEffectSliders();
  bindUiEvents();

  try {
    await initWebGL();
  } catch (err) {
    console.error(err);
    setStageMessage(err.message || 'Error iniciando WebGL2.');
    return;
  }

  requestAnimationFrame(frameLoop);

  if (!api()) {
    setStageMessage('API de escritorio no disponible.');
    return;
  }

  try {
    const data = await api().list_items();
    itemsCache = data.items || [];
    availableModels = data.available_models || ['vits'];
    modelLabels = data.model_labels || { vits: 'Small (rápido)', vitb: 'Base (más detalle)' };
    selectedModel = availableModels[0] || 'vits';

    if (itemsCache.length > 0) {
      await selectItem(itemsCache[0].id);
    } else {
      renderLibraryList();
      renderModelControls(false);
      setStageMessage('Importa un video o una foto para comenzar.');
    }

    const activeJob = await api().get_job_status();
    if (activeJob && activeJob.active) {
      updateJobUi(activeJob);
      startPollingJob();
    }
  } catch (err) {
    console.error('Error inicializando biblioteca:', err);
    setStageMessage(`Error cargando la biblioteca: ${err.message || err}`);
  }
}

window.addEventListener('DOMContentLoaded', () => {
  if (window.pywebview && window.pywebview.api) {
    bootApp();
  } else {
    window.addEventListener('pywebviewready', bootApp, { once: true });
  }
});
