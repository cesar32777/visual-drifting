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

// Parámetros de los efectos: [clave, etiqueta, min, max, paso, por defecto, tooltip].
// La clave es la de meta.json y la del uniform (u_<clave>): no se renombra.
const PARAMS = [
  // Color shifting (ADR 0010): csAmt en 0 lo apaga
  ['csAmt',    'Amplitud', 0, 45, 0.5,  0, 'Cuántos grados se desvía el tono hacia cada lado. Loka: 15.'],
  ['csPeriod', 'Ciclo',    0, 10, 0.1,  0, 'Segundos que tarda el tono en ir y volver; 0 = quieto. Loka: 2,5.'],
  ['csZones',  'Zonas',    0, 6,  0.1,  0, 'Cuántas zonas de color caben a lo alto: más alto = manchas más chicas; 0 = todo el cuadro igual. Loka: 1,5.'],
  ['csPhase',  'Desfase',  0, 1,  0.01, 0, 'Cuánto se desfasan las zonas vecinas, en vueltas; 0,5 = una sube mientras la otra baja. Loka: 0,5.'],
  // Color replacement: crAmt en 0 lo apaga
  ['crAmt',     'Intensidad',    0, 1,  0.01, 0,   'Cuánto se lleva el color a la paleta: 1 = solo los colores de la paleta.'],
  ['crPal',     'Paleta',        0, 4,  1,    0,   '0 = paleta falsa (magenta, azul, naranja); 1 = neón verde; 2 = rojo; 3 = lila; 4 = gris (colores apagados).'],
  ['crKeep',    'Conservar luz', 0, 1,  0.01, 0.5, 'Cuánto respeta la luz de la imagen: 1 = misma luminancia, solo cambia el color; 0 = la luz de la paleta.'],
  ['crCycles',  'Ciclos',        1, 4,  0.1,  1,   'Cuántas veces se recorre la paleta de lo oscuro a lo claro: más alto = colores más mezclados.'],
  ['crCover',   'Cobertura',     0, 1,  0.01, 1,   'Qué parte del cuadro se tiñe, por zonas grandes; 1 = todo.'],
  ['crEpisode', 'Episodio',      0, 20, 0.1,  0,   'Duración de cada aparición en s, con ±20 % de azar.'],
  ['crCalm',    'Calma',         0, 30, 0.1,  0,   'Segundos con los colores normales entre apariciones; 0 = siempre teñido.'],
  // Melting (ADR 0010): mlAmt en 0 lo apaga
  ['mlAmt',     'Intensidad', 0,  3,  0.01, 0, 'Amplitud de la ola, en % del alto del cuadro. Loka: 1,2.'],
  ['mlStripes', 'Franjas',    0,  12, 0.1,  0, 'Cuántas franjas de signo alterno caben a lo alto. Loka: 4,5.'],
  ['mlPeriod',  'Ritmo',      0,  40, 0.5,  0, 'Segundos que tarda la ola en subir y bajar; 0 = sin vaivén. Loka: 16.'],
  ['mlTravel',  'Viaje',      -6, 6,  0.1,  0, 'Velocidad de las franjas en % del alto por s: + suben, − bajan. Loka: −1,5 (bajan).'],
  ['mlHoriz',   'Horizontal', 0,  1,  0.01, 0, 'Peso de la ola horizontal frente a la vertical. Loka: 0,25.'],
  ['mlDir',     'Dirección',  0,  1,  0.01, 0, 'Cuánto se desvía la dirección de la ola con el tiempo y por zonas. Loka: 0,3 (no medido).'],
  ['mlNear',    'Cercanía',   0,  1,  0.01, 0, 'Cuánto menos se mueve lo lejano que lo cercano. Loka: 0,45.'],
  ['mlDepthPh', 'Desfase',    0,  1,  0.01, 0, 'Desfasa la ola según la profundidad; 0 = todo en fase. Loka: 0 (no confirmado).'],
  // Flowing (ADR 0010): flAmt en 0 lo apaga
  ['flAmt',        'Intensidad',        0, 2,  0.01, 0, 'Cuánto inflan y desinflan las formas, en % del alto. Loka: 0,25 (no medido).'],
  ['flScale',      'Escala',            0, 4,  0.1,  0, 'Octavas por encima de las franjas del Melting: más alto = celdas más chicas. Loka: 0.'],
  ['flTwist',      'Giro',              0, 1,  0.01, 0, '0 = comprime y expande; 1 = remolinos. Loka: 0.'],
  ['flTwistSpeed', 'Velocidad de giro', 0, 2,  0.01, 0, 'Vaivenes por segundo dentro de cada episodio. Loka: 0,25.'],
  ['flEpisode',    'Episodio',          0, 20, 0.1,  0, 'Duración de cada episodio en s, con ±20 % de azar. Loka: 4.'],
  ['flCalm',       'Calma',             0, 30, 0.1,  0, 'Segundos de calma entre episodios; 0 = siempre activo. Loka: 6.'],
  // Visual acuity suppression (lente, ADR 0005): vaAmt en 0 lo apaga
  ['vaAmt',     'Intensidad', 0, 3,  0.01, 0,   'Radio del desenfoque en el máximo del episodio, en % del alto del cuadro.'],
  ['vaEpisode', 'Episodio',   0, 10, 0.1,  1,   'Duración de cada episodio en s, con ±20 % de azar. Loka: ~1.'],
  ['vaCalm',    'Calma',      0, 60, 0.5,  0,   'Segundos nítidos entre episodios; 0 = siempre desenfocado.'],
  // Diffraction (lente, ADR 0005): dfAmt en 0 lo apaga
  ['dfAmt',     'Intensidad', 0, 1,  0.01, 0,   'Fuerza de los colores del espectro en lo brillante.'],
  ['dfWidth',   'Ancho',      0.2, 5, 0.1, 1.5, 'Ancho del espectro alrededor de lo brillante, en % del alto.'],
  ['dfThresh',  'Umbral',     0.3, 0.95, 0.01, 0.46, 'Brillo de la parte blanca del color desde el que algo cuenta como luz: más alto = solo lo más blanco y brillante.'],
  // Geometry: geoAmt en 0 lo apaga
  ['geoAmt',    'Intensidad',          0, 1,  0.01, 0,   'Cuánto se ve el patrón sobre la imagen.'],
  ['geoScale',  'Densidad',            1, 40, 0.1,  3.5, 'Cuántas celdas caben: más alto = patrón más chico.'],
  ['geoSpeed',  'Velocidad',           0, 2,  0.01, 0.5, 'Qué tan rápido cambia el patrón de forma y de color.'],
  ['geoColor',  'Variedad de color',   0, 2,  0.01, 0.7, 'Cuántos tonos distintos usa el patrón.'],
  ['geoDetail', 'Detalle',             1, 4,  0.1,  2,   'Capas de detalle fino dentro de cada celda.'],
  ['geoPulse',  'Pulsación',           0, 1,  0.01, 0.3, 'Onda de brillo que recorre el patrón de lo cercano a lo lejano.'],
  ['geoFuse',   'Fusión',              0, 1,  0.01, 1,   'Cuánto toma el patrón los colores y el relieve de la textura.'],
  ['geoSurf',   'Solo en superficies', 0, 1,  0.01, 1,   'Lo limita a superficies lisas y cercanas; quita siluetas, follaje y fondo.'],
  ['geoPersp',  'Escorzo',             0, 1,  0.01, 1,   'Acuesta el patrón en la perspectiva de cada superficie.'],
  ['geoHex',    'Tesela hexagonal',    0, 1,  0.01, 0,   'Cambia el mosaico de celdas en espejo por uno hexagonal.'],
  ['geoKal',    'Caleidoscopio',       0, 1,  0.01, 0,   'Refleja la textura de la imagen dentro de cada celda.'],
  // Environmental patterning: epAmt en 0 lo apaga
  ['epAmt',     'Intensidad', 0, 1,  0.01, 0,   'Cuánto se marcan los motivos en la textura de la superficie.'],
  ['epScale',   'Densidad',   1, 12, 0.1,  3,   'Cuántos motivos caben: más alto = motivos más chicos.'],
  ['epGrain',   'Grano',      0, 1,  0.01, 0.75, '0 = grabado liso; 1 = el motivo se arma con el grano del propio material.'],
  ['epGray',    'Gris',       0, 1,  0.01, 0.4, 'Cuánto se agrisa la superficie bajo el motivo.'],
  ['epEpisode', 'Episodio',   0, 20, 0.1,  0,   'Duración de cada aparición en s, con ±20 % de azar; cada una trae otros motivos.'],
  ['epCalm',    'Calma',      0, 30, 0.1,  0,   'Segundos sin motivos entre apariciones; 0 = siempre visible.'],
  // Visual acuity enhancement: filtro de relieve sobre todo el cuadro, sacado de la imagen; rlAmt en 0 lo apaga
  ['rlAmt',     'Intensidad',  0, 1, 0.01, 0,   'Cuánto sube el contraste del relieve de todo lo que aparece (ladrillo, adoquín, juntas, hojas). Sale de la imagen: funciona en cualquier item y en la foto.'],
  ['rlScale',   'Escala',      0, 1, 0.01, 0.4, 'Tamaño del relieve que se marca: 0 = solo lo más fino (poros, grano); 1 = piezas más grandes (adoquines, bloques).'],
  ['rlLight',   'Luz rasante', 0, 1, 0.01, 0.6, '0 = luz de frente (oscurece juntas y bordes); 1 = luz casi tangente desde arriba a la izquierda, que ilumina un lado de cada relieve y oscurece el otro.'],
  // Forma (normales): la forma grande del pase de normales del item; nfAmt en 0 lo apaga; sin pase no hace nada
  ['nfAmt',     'Intensidad',  0, 1, 0.01, 0,   'Cuánto se sombrea la forma grande de las superficies (cornisas, marcos, celosías) con el pase de normales del item (herramientas/normales/): sin él no hace nada. El cielo no cambia.'],
  ['nfScale',   'Escala',      0, 1, 0.01, 0.4, 'Tamaño de la forma que se sombrea: 0 = solo lo más fino de la normal; 1 = también los bultos grandes (bloques, molduras).'],
  ['nfLight',   'Luz rasante', 0, 1, 0.01, 0.6, '0 = luz de frente; 1 = luz casi tangente desde arriba a la izquierda.'],
  // Respiración (T87): el relieve (VAE + Forma) sube y baja lento, fijo a la superficie; rspAmt en 0 lo apaga
  ['rspAmt',    'Fuerza',      0, 1,  0.01, 0,   'Cuánto sube y baja el relieve (Visual acuity enhancement + Forma) en cada respiración; sin relieve encendido no hace nada.'],
  ['rspPeriod', 'Periodo',     1, 10, 0.1,  5,   'Segundos de un ciclo completo de respiración.'],
  ['rspZones',  'Zonas',       0, 1,  0.01, 0.3, 'Desfase entre zonas grandes fijas a la superficie: 0 = todo el cuadro respira a la vez; 1 = zonas desfasadas hasta medio ciclo.'],
  // Symmetrical texture repetition (eco de contornos): strAmt en 0 lo apaga
  ['strAmt',     'Intensidad', 0,     1,    0.01,  0,     'Cuánto se ven las líneas que repiten el borde de cada pieza (pide el campo del eco: herramientas/piezas/campo_eco.py).'],
  ['strSpacing', 'Separación', 0.01,  0.06, 0.001, 0.03,  'Distancia entre líneas, en altos de imagen sobre una superficie cercana (más lejos crece con la distancia).'],
  ['strReach',   'Alcance',    0.01,  0.3,  0.005, 0.2,   'Hasta dónde se alejan las líneas del borde, en las mismas unidades.'],
  ['strFringe',  'Fleco',      0,     4,    0.1,   1.5,   'Separación del rojo y el azul a cada lado de la línea, en píxeles; 0 = sin arcoíris.'],
  ['strGrow',    'Crecimiento', 0,    30,   0.5,   0,     'Segundos que tarda en llegar al alcance desde los bordes, y vuelve a empezar; 0 = fijo.'],
];
const PARAM_BY_KEY = Object.fromEntries(PARAMS.map((p) => [p[0], p]));

// Drifting anterior (ADR 0010): sale de la interfaz y se manda siempre con el valor que lo apaga.
// melt = 0 anula el flujo (speed, scale y shape ya no hacen nada); breath = 0 y parallax = 0 anulan la
// respiración y el vaivén. depthAmt queda en 1 porque Geometry también lo lee (achica el patrón en lo
// lejano y lo desfasa con el relieve): con 0, Geometry cambiaría.
const LEGACY_OFF = { melt: 0, speed: 0, breath: 0, scale: 0, shape: 0, depthAmt: 1, parallax: 0 };

// Efectos del panel, en el orden de la pila (ADR 0005): texturales, drifting, lente. Las tarjetas salen
// en este orden y no se arrastran. on = ojo abierto; card = tarjeta en el panel. Cada preset fija todos
// los parámetros de su efecto.
const GEO_BASE = { geoAmt: 1, geoScale: 5, geoSpeed: 0.2, geoColor: 0.7, geoDetail: 2, geoPulse: 0,
  geoFuse: 0.5, geoSurf: 1, geoPersp: 1, geoHex: 0, geoKal: 0 };
const EFFECTS = [
  {
    id: 'geo', name: 'Geometry', block: 'Textural', amp: 'geoAmt', on: 'geoOn', card: 'geoCard',
    main: ['geoAmt', 'geoScale', 'geoSpeed'],
    adv: ['geoColor', 'geoDetail', 'geoPulse', 'geoFuse', 'geoSurf', 'geoPersp', 'geoHex', 'geoKal'],
    presets: [
      ['Mosaico', GEO_BASE],
      ['Hexagonal', { ...GEO_BASE, geoHex: 0.6, geoKal: 0.5 }],
    ],
  },
  {
    id: 'ep', name: 'Environmental patterning', block: 'Textural', amp: 'epAmt', on: 'epOn', card: 'epCard',
    main: ['epAmt', 'epScale', 'epGrain'],
    adv: ['epGray', 'epEpisode', 'epCalm'],
    presets: [
      ['Grabado', { epAmt: 0.8, epScale: 3, epGrain: 0.75, epGray: 0.4, epEpisode: 0, epCalm: 0 }],
      ['A ratos', { epAmt: 0.8, epScale: 3, epGrain: 0.75, epGray: 0.4, epEpisode: 6, epCalm: 5 }],
    ],
  },
  {
    id: 'rl', name: 'Visual acuity enhancement', block: 'Textural', amp: 'rlAmt', on: 'rlOn', card: 'rlCard',
    main: ['rlAmt', 'rlScale', 'rlLight'],
    adv: [],
    presets: [
      ['Relieve', { rlAmt: 0.7, rlScale: 0.4, rlLight: 0.6 }],
      ['Juntas', { rlAmt: 0.8, rlScale: 0.25, rlLight: 0.2 }],
      ['Rasante', { rlAmt: 0.7, rlScale: 0.6, rlLight: 0.9 }],
    ],
  },
  {
    id: 'nf', name: 'Forma (normales)', block: 'Textural', amp: 'nfAmt', on: 'nfOn', card: 'nfCard',
    main: ['nfAmt', 'nfScale', 'nfLight'],
    adv: [],
    presets: [
      ['Forma', { nfAmt: 0.7, nfScale: 0.4, nfLight: 0.6 }],
    ],
  },
  {
    id: 'rsp', name: 'Respiración', block: 'Textural', amp: 'rspAmt', on: 'rspOn', card: 'rspCard',
    main: ['rspAmt', 'rspPeriod', 'rspZones'],
    adv: [],
    presets: [
      ['Respiración', { rspAmt: 0.4, rspPeriod: 5, rspZones: 0.3 }],
    ],
  },
  {
    id: 'str', name: 'Symmetrical texture repetition', block: 'Textural', amp: 'strAmt', on: 'strOn', card: 'strCard',
    main: ['strAmt', 'strSpacing', 'strReach'],
    adv: ['strFringe', 'strGrow'],
    presets: [
      ['Loka bleach', { strAmt: 0.9, strSpacing: 0.03, strReach: 0.2, strFringe: 1.5, strGrow: 14 }],
      ['Fijo', { strAmt: 0.8, strSpacing: 0.03, strReach: 0.2, strFringe: 1.5, strGrow: 0 }],
    ],
  },
  {
    id: 'cs', name: 'Color shifting', block: 'Textural', amp: 'csAmt', on: 'csOn', card: 'csCard',
    main: ['csAmt', 'csPeriod'],
    adv: ['csZones', 'csPhase'],
    presets: [
      // ADR 0010 y D:/drifting-video/pruebas/2026-11-28-referencia-lokavision/ANALISIS.md §4
      ['Loka', { csAmt: 15, csPeriod: 2.5, csZones: 1.5, csPhase: 0.5 }],
    ],
  },
  {
    id: 'cr', name: 'Color replacement', block: 'Textural', amp: 'crAmt', on: 'crOn', card: 'crCard',
    main: ['crAmt', 'crPal', 'crKeep'],
    adv: ['crCycles', 'crCover', 'crEpisode', 'crCalm'],
    presets: [
      // Referencias en D:/drifting-video/pruebas/2026-12-06-color-replacement/
      ['Paleta falsa', { crAmt: 0.9, crPal: 0, crKeep: 0.5, crCycles: 2, crCover: 1, crEpisode: 0, crCalm: 0 }],
      ['Neón verde', { crAmt: 0.85, crPal: 1, crKeep: 0.4, crCycles: 1, crCover: 1, crEpisode: 0, crCalm: 0 }],
      ['Rojo a ratos', { crAmt: 0.85, crPal: 2, crKeep: 0.5, crCycles: 1, crCover: 1, crEpisode: 4, crCalm: 6 }],
      ['Lila', { crAmt: 0.6, crPal: 3, crKeep: 0.8, crCycles: 1, crCover: 1, crEpisode: 0, crCalm: 0 }],
      ['Gris', { crAmt: 0.8, crPal: 4, crKeep: 0.8, crCycles: 1, crCover: 1, crEpisode: 0, crCalm: 0 }],
    ],
  },
  {
    id: 'ml', name: 'Melting', block: 'Drifting', amp: 'mlAmt', on: 'mlOn', card: 'mlCard',
    main: ['mlAmt', 'mlStripes', 'mlPeriod'],
    adv: ['mlTravel', 'mlHoriz', 'mlDir', 'mlNear', 'mlDepthPh'],
    presets: [
      // Calibrados en D:/drifting-video/pruebas/2026-11-29-melting-flowing/LEEME.md; el Viaje en −1,5
      // porque las franjas de Loka bajan (nota del Viaje en el ADR 0010).
      ['Loka resurrection', { mlAmt: 1.2, mlStripes: 4.5, mlPeriod: 16, mlTravel: -1.5, mlHoriz: 0.25,
        mlDir: 0.3, mlNear: 0.45, mlDepthPh: 0 }],
    ],
  },
  {
    id: 'fl', name: 'Flowing', block: 'Drifting', amp: 'flAmt', on: 'flOn', card: 'flCard',
    main: ['flAmt', 'flTwist', 'flScale'],
    adv: ['flTwistSpeed', 'flEpisode', 'flCalm'],
    presets: [
      ['Loka resurrection', { flAmt: 0.25, flScale: 0, flTwist: 0, flTwistSpeed: 0.25, flEpisode: 4, flCalm: 6 }],
    ],
  },
  {
    id: 'va', name: 'Visual acuity suppression', block: 'Lente', amp: 'vaAmt', on: 'vaOn', card: 'vaCard',
    main: ['vaAmt', 'vaEpisode'],
    adv: ['vaCalm'],
    presets: [
      ['A ratos', { vaAmt: 0.6, vaEpisode: 1, vaCalm: 8 }],
      ['Siempre', { vaAmt: 0.3, vaEpisode: 1, vaCalm: 0 }],
    ],
  },
  {
    id: 'df', name: 'Diffraction', block: 'Lente', amp: 'dfAmt', on: 'dfOn', card: 'dfCard',
    main: ['dfAmt', 'dfWidth'],
    adv: ['dfThresh'],
    presets: [
      ['Moderada', { dfAmt: 0.5, dfWidth: 1.5, dfThresh: 0.46 }],
    ],
  },
];
// Intensidad -> clave de su ojo: con el ojo cerrado la intensidad va en 0 al shader, sin perder el valor.
const AMP_GATE = Object.fromEntries(EFFECTS.map((fx) => [fx.amp, fx.on]));

const DEFAULT_SETTINGS = {
  ...LEGACY_OFF,
  invert: false,
  photoDuration: 15,
  ...Object.fromEntries(PARAMS.map((p) => [p[0], p[5]])),
  ...Object.fromEntries(EFFECTS.flatMap((fx) => [[fx.on, true], [fx.card, false]])),
};

const P = {};
const FX = {};             // ojo y tarjeta de cada efecto: FX.mlOn, FX.mlCard...
const sliderInputs = {};
const sliderReadouts = {};
const sliderRows = {};
const fxCards = {};        // id del efecto -> { el, presetSel }
const selectedFx = new Set();  // ids de las tarjetas seleccionadas (clic en el nombre, Ctrl+clic, Ctrl+A)
let fxClipboard = null;        // efectos copiados: [{ id, on, values }]; vive mientras la app esté abierta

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
let paseInfo = null;            // estado del pase de posición del item (Api.get_pase_info), solo en videos
let jobRunningNow = false;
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
  if (U.u_strCampo) gl.uniform1i(U.u_strCampo, CAMPO_UNIT);
  freeCampoEco();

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

// ---------------------------------------------------------------- Pase de posición (ADR 0011)
// Con pase_posicion en el item, la vista previa dibuja la malla reducida del pase (malla_vista_previa.py) con la
// cámara del cuadro que se ve y escribe en dos texturas float lo mismo que app/pase_posicion.py arma de los EXR para
// el render final: u_pos = (posición en los ejes de la cámara 0 × escala del clip, cobertura) y
// u_posN = (normal en esos ejes, D). Fuera de la malla quedan en 0, como fuera de la cobertura del pase.
const POS_UNIT = 3;   // u_pos en la 3, u_posN en la 4 (0-2 son imagen, profundidad y video empaquetado)
const POS_NEAR = 0.05;
const POS_FAR = 500;
const pasePos = {
  ready: false, gen: 0, prog: null, U: {}, vao: null, nIdx: 0, fbo: null, depthRb: null, tex: null, texN: null,
  info: null, w: 0, h: 0, frame: -1, mediaTime: -1, video: null,
};

const POS_VS = `#version 300 es
in vec3 a_p;
in vec3 a_n;
uniform mat4 u_proj;   // mundo -> clip con la cámara del cuadro (Blender) y fila 0 = arriba de la imagen
out vec3 v_p;
out vec3 v_n;
void main() {
  v_p = a_p;
  v_n = a_n;
  gl_Position = u_proj * vec4(a_p, 1.0);
}`;

const POS_FS = `#version 300 es
precision highp float;
in vec3 v_p;
in vec3 v_n;
uniform vec3 u_C0;
uniform mat3 u_R;       // mundo -> ejes de la cámara 0 del shader (x der., y abajo, z adelante)
uniform float u_escala;
uniform float u_ref;
layout(location = 0) out vec4 o_pos;
layout(location = 1) out vec4 o_posN;
void main() {
  vec3 X = v_p - u_C0;
  vec3 n = u_R * v_n;
  n /= max(length(n), 1e-12);
  if (!gl_FrontFacing) n = -n;   // Cycles da la normal hacia la cámara en las caras de atrás
  o_pos = vec4(u_R * X * u_escala, 1.0);
  o_posN = vec4(n, clamp(0.5 * u_ref / max(length(X), 1e-9), 0.0, 1.0));
}`;

function linkProgram(vs, fs) {
  const p = gl.createProgram();
  gl.attachShader(p, compileShader(gl.VERTEX_SHADER, vs));
  gl.attachShader(p, compileShader(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
    throw new Error(gl.getProgramInfoLog(p) || 'Error enlazando shader');
  }
  return p;
}

function makeFloatTarget(w, h) {
  const t = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, t);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, w, h, 0, gl.RGBA, gl.FLOAT, null);
  configurePackedTexture(t);   // NEAREST y sin repetir: no se mezclan posiciones a través de una silueta
  return t;
}

// Campo del eco de contornos (Symmetrical texture repetition, app/campo_eco.py): una textura 3D R16F para todo el
// item (con pase de posición, la distancia al borde de pieza en el mundo; en una foto, en la imagen). Va en la unidad
// CAMPO_UNIT, que queda siempre ocupada (sin campo, con 1 × 1 × 1): dos samplers de distinto tipo en la misma unidad
// hacen fallar el dibujo.
const CAMPO_UNIT = 5;
const campoEco = { tex: null, ready: false, info: null };

function setCampoTexture(w, h, d, data) {
  if (campoEco.tex) gl.deleteTexture(campoEco.tex);
  campoEco.tex = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0 + CAMPO_UNIT);
  gl.bindTexture(gl.TEXTURE_3D, campoEco.tex);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.texImage3D(gl.TEXTURE_3D, 0, gl.R16F, w, h, d, 0, gl.RED, gl.HALF_FLOAT, data);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
  gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_3D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  for (const k of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T, gl.TEXTURE_WRAP_R]) {
    gl.texParameteri(gl.TEXTURE_3D, k, gl.CLAMP_TO_EDGE);
  }
  gl.activeTexture(gl.TEXTURE0);
}

function freeCampoEco() {
  campoEco.ready = false;
  campoEco.info = null;
  if (gl) setCampoTexture(1, 1, 1, new Uint16Array(1));
}

async function loadCampoEco(gen) {
  const base = `/campo_eco/${encodeURIComponent(currentItem.id)}`;
  try {
    const resp = await fetch(`${base}/campo.json`, { cache: 'no-store' });
    if (!resp.ok) throw new Error(`campo.json: ${resp.status} ${await resp.text()}`);
    const info = await resp.json();
    const binResp = await fetch(`${base}/campo.bin`, { cache: 'no-store' });
    if (!binResp.ok) throw new Error(`campo.bin: ${binResp.status}`);
    const buf = await binResp.arrayBuffer();
    if (gen !== loadGeneration) return;
    const [w, h, d] = info.tamano;
    if (buf.byteLength !== w * h * d * 2) {
      throw new Error(`campo.bin no tiene el tamaño de campo.json (${buf.byteLength} bytes)`);
    }
    setCampoTexture(w, h, d, new Uint16Array(buf));
    campoEco.info = info;
    campoEco.ready = true;
  } catch (err) {
    if (gen !== loadGeneration) return;
    console.error(err);
    addItemWarning(err.message || String(err));
  }
}

// Pase de normales de Forma (normales) (app/pase_normales.py): en video, un <video> aparte con
// vista.mp4 que sigue al de la vista previa; en foto, frame_00000.png. Va en la unidad NRM_UNIT con mipmaps (el shader
// suaviza la normal, no la imagen). Sin pase, u_nrm queda en la unidad 0 como u_pos y u_nrmOn = 0: Forma (normales)
// no hace nada. Visual acuity enhancement no lo usa.
const NRM_UNIT = 6;
const normales = { tex: null, ready: false, video: null, w: 1, h: 1, lastT: -1 };

function freeNormales() {
  normales.ready = false;
  normales.lastT = -1;
  if (normales.video) {
    clearVideoElement(normales.video);
    normales.video = null;
  }
}

function uploadNormales(source, w, h) {
  if (!normales.tex) normales.tex = gl.createTexture();
  gl.activeTexture(gl.TEXTURE0 + NRM_UNIT);
  gl.bindTexture(gl.TEXTURE_2D, normales.tex);
  if (normales.w !== w || normales.h !== h || normales.lastT < 0) {
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, source);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  } else {
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, gl.RGBA, gl.UNSIGNED_BYTE, source);
  }
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.activeTexture(gl.TEXTURE0);
  normales.w = w;
  normales.h = h;
}

async function loadNormales(gen) {
  const base = `/normales/${encodeURIComponent(currentItem.id)}`;
  try {
    if (currentItem.kind === 'video') {
      const v = document.createElement('video');
      v.muted = true;
      v.playsInline = true;
      v.preload = 'auto';
      v.crossOrigin = 'anonymous';
      v.src = withCacheBust(`${base}/vista.mp4`);
      await new Promise((resolve, reject) => {
        v.addEventListener('loadeddata', resolve, { once: true });
        v.addEventListener('error', () => reject(new Error('No se pudo cargar el pase de normales (vista.mp4).')), { once: true });
      });
      if (gen !== loadGeneration) { clearVideoElement(v); return; }
      normales.video = v;
      normales.lastT = -1;
      uploadNormales(v, v.videoWidth, v.videoHeight);
      normales.lastT = v.currentTime;
    } else {
      const im = await loadImagePromise(`${base}/frame_00000.png`);
      if (gen !== loadGeneration) return;
      normales.lastT = -1;
      uploadNormales(im, im.naturalWidth, im.naturalHeight);
      normales.lastT = 0;
    }
    normales.ready = true;
  } catch (err) {
    if (gen !== loadGeneration) return;
    console.error(err);
    addItemWarning(err.message || String(err));
  }
}

// El video de normales sigue al de la vista previa: corre con él y se corrige si se aleja más de 0,15 s; en pausa
// se busca el mismo instante. Sube el cuadro cuando cambia, solo con Forma (normales) encendida.
function syncNormales(vid) {
  const nv = normales.video;
  if (!nv || !normales.ready || !vid) return;
  nv.loop = vid.loop;
  if (!vid.paused) {
    if (nv.paused) nv.play().catch(() => {});
    nv.playbackRate = vid.playbackRate;
    if (!nv.seeking && Math.abs(nv.currentTime - vid.currentTime) > 0.15) nv.currentTime = vid.currentTime;
  } else {
    if (!nv.paused) nv.pause();
    if (!nv.seeking && Math.abs(nv.currentTime - vid.currentTime) > 1e-3) nv.currentTime = vid.currentTime;
  }
  if (P.nfAmt > 0 && FX.nfOn && nv.readyState >= 2 && !nv.seeking && nv.currentTime !== normales.lastT) {
    uploadNormales(nv, nv.videoWidth, nv.videoHeight);
    normales.lastT = nv.currentTime;
  }
}

function freePasePos() {
  pasePos.ready = false;
  pasePos.gen += 1;
  pasePos.frame = -1;
  pasePos.mediaTime = -1;
  pasePos.video = null;
  if (!gl) return;
  if (pasePos.vao) gl.deleteVertexArray(pasePos.vao);
  for (const b of pasePos.buffers || []) gl.deleteBuffer(b);
  pasePos.vao = null;
  pasePos.buffers = [];
  pasePos.nIdx = 0;
}

function ensurePasePosTargets(w, h) {
  if (pasePos.fbo && pasePos.w === w && pasePos.h === h) return;
  if (pasePos.fbo) {
    gl.deleteFramebuffer(pasePos.fbo);
    gl.deleteRenderbuffer(pasePos.depthRb);
    gl.deleteTexture(pasePos.tex);
    gl.deleteTexture(pasePos.texN);
  }
  gl.activeTexture(gl.TEXTURE0 + POS_UNIT);
  pasePos.tex = makeFloatTarget(w, h);
  gl.activeTexture(gl.TEXTURE0 + POS_UNIT + 1);
  pasePos.texN = makeFloatTarget(w, h);
  pasePos.depthRb = gl.createRenderbuffer();
  gl.bindRenderbuffer(gl.RENDERBUFFER, pasePos.depthRb);
  gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT32F, w, h);
  pasePos.fbo = gl.createFramebuffer();
  gl.bindFramebuffer(gl.FRAMEBUFFER, pasePos.fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, pasePos.tex, 0);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT1, gl.TEXTURE_2D, pasePos.texN, 0);
  gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, pasePos.depthRb);
  const st = gl.checkFramebufferStatus(gl.FRAMEBUFFER);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  gl.activeTexture(gl.TEXTURE0);
  if (st !== gl.FRAMEBUFFER_COMPLETE) throw new Error(`Framebuffer del pase de posición incompleto (${st})`);
  pasePos.w = w;
  pasePos.h = h;
}

// Cámara del cuadro k (filas de 3×4, mundo -> cámara de Blender: x der., y arriba, z atrás) con los intrínsecos del
// solve, como la cámara de render_malla.py; la fila 0 del framebuffer es la de arriba de la imagen, como en los EXR.
function pasePosProj(k) {
  const { vistas, focal_px: f, principal_px: pp, tamano } = pasePos.info;
  const [w, h] = tamano;
  const V = vistas[Math.min(Math.max(0, k), vistas.length - 1)];
  const A = (POS_FAR + POS_NEAR) / (POS_FAR - POS_NEAR);
  const B = (-2 * POS_FAR * POS_NEAR) / (POS_FAR - POS_NEAR);
  const K = [
    [2 * f / w, 0, 1 - 2 * pp[0] / w, 0],
    [0, -2 * f / h, 2 * pp[1] / h - 1, 0],
    [0, 0, -A, B],
    [0, 0, -1, 0],
  ];
  const M = new Float32Array(16);   // filas; se sube con transpose = true
  for (let i = 0; i < 4; i++) {
    for (let j = 0; j < 4; j++) {
      let s = 0;
      for (let q = 0; q < 3; q++) s += K[i][q] * V[q * 4 + j];
      M[i * 4 + j] = s + (j === 3 ? K[i][3] : 0);
    }
  }
  return M;
}

// Cuadro del video que se ve: el mediaTime del último cuadro presentado (requestVideoFrameCallback), o currentTime.
// El cuadro k del pase es el k del clip (pts k / fps), igual que en render_worker.py.
function pasePosFrameIndex() {
  const fps = Number(currentItem && currentItem.fps) || 30;
  const vid = activeVideoEl();
  const t = pasePos.mediaTime >= 0 ? pasePos.mediaTime : (vid ? vid.currentTime : 0);
  return Math.min(pasePos.info.vistas.length - 1, Math.max(0, Math.floor(t * fps + 1e-3)));
}

function renderPasePos() {
  const k = pasePosFrameIndex();
  // La malla se dibuja a la resolución del lienzo, no a la del clip: el pase se lee con NEAREST y,
  // ampliado, cada píxel del clip se vería como un bloque y los bordes del patrón en escalera.
  const resized = pasePos.w !== canvas.width || pasePos.h !== canvas.height;
  if (k === pasePos.frame && !resized) return;
  if (resized) ensurePasePosTargets(canvas.width, canvas.height);
  gl.useProgram(pasePos.prog);
  gl.uniformMatrix4fv(pasePos.U.u_proj, true, pasePosProj(k));
  gl.bindFramebuffer(gl.FRAMEBUFFER, pasePos.fbo);
  gl.viewport(0, 0, pasePos.w, pasePos.h);
  gl.drawBuffers([gl.COLOR_ATTACHMENT0, gl.COLOR_ATTACHMENT1]);
  gl.clearBufferfv(gl.COLOR, 0, [0, 0, 0, 0]);
  gl.clearBufferfv(gl.COLOR, 1, [0, 0, 0, 0]);
  gl.clearBufferfv(gl.DEPTH, 0, [1]);
  gl.enable(gl.DEPTH_TEST);
  gl.depthFunc(gl.LESS);
  // La fila 0 arriba espeja la imagen: las caras que miran a la cámara quedan en sentido horario.
  gl.frontFace(gl.CW);
  gl.bindVertexArray(pasePos.vao);
  gl.drawElements(gl.TRIANGLES, pasePos.nIdx, gl.UNSIGNED_INT, 0);
  gl.bindVertexArray(null);
  gl.frontFace(gl.CCW);
  gl.disable(gl.DEPTH_TEST);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  gl.useProgram(prog);
  pasePos.frame = k;
}

function addItemWarning(text) {
  if (!currentItem) return;
  currentItem.warnings = [...(Array.isArray(currentItem.warnings) ? currentItem.warnings : []), text];
  renderWarnings();
}

async function loadPasePos(gen) {
  const itemId = currentItem.id;
  const base = `/pase_posicion/${encodeURIComponent(itemId)}`;
  const t0 = performance.now();
  try {
    if (!gl.getExtension('EXT_color_buffer_float')) {
      throw new Error('WebGL2 sin EXT_color_buffer_float: no se puede dibujar el pase de posición');
    }
    const resp = await fetch(`${base}/vista.json`, { cache: 'no-store' });
    if (!resp.ok) throw new Error(`vista.json: ${resp.status} ${await resp.text()}`);
    const info = await resp.json();
    if (gen !== loadGeneration) return;
    if (!info.malla) {
      throw new Error('Falta la malla de vista previa del pase de posición: córrela con '
        + 'herramientas/posicion/malla_vista_previa.py');
    }
    const binResp = await fetch(`${base}/malla.bin`, { cache: 'no-store' });
    if (!binResp.ok) throw new Error(`malla.bin: ${binResp.status}`);
    const buf = await binResp.arrayBuffer();
    if (gen !== loadGeneration) return;
    const nv = info.malla.vertices;
    const nf = info.malla.triangulos;
    if (buf.byteLength !== nv * 24 + nf * 12) {
      throw new Error(`malla.bin no tiene el tamaño de malla.json (${buf.byteLength} bytes)`);
    }
    if (!pasePos.prog) {
      pasePos.prog = linkProgram(POS_VS, POS_FS);
      for (const name of ['u_proj', 'u_C0', 'u_R', 'u_escala', 'u_ref']) {
        pasePos.U[name] = gl.getUniformLocation(pasePos.prog, name);
      }
    }
    const vao = gl.createVertexArray();
    gl.bindVertexArray(vao);
    const bufs = [];
    for (const [name, off] of [['a_p', 0], ['a_n', nv * 12]]) {
      const b = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, b);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(buf, off, nv * 3), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(pasePos.prog, name);
      gl.enableVertexAttribArray(loc);
      gl.vertexAttribPointer(loc, 3, gl.FLOAT, false, 0, 0);
      bufs.push(b);
    }
    const ib = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(buf, nv * 24, nf * 3), gl.STATIC_DRAW);
    bufs.push(ib);
    gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER, null);
    freePasePos();
    pasePos.gen = gen;
    pasePos.vao = vao;
    pasePos.buffers = bufs;
    pasePos.nIdx = nf * 3;
    pasePos.info = info;
    ensurePasePosTargets(info.tamano[0], info.tamano[1]);
    gl.useProgram(pasePos.prog);
    gl.uniform3fv(pasePos.U.u_C0, info.C0);
    gl.uniformMatrix3fv(pasePos.U.u_R, true, info.R);
    gl.uniform1f(pasePos.U.u_escala, info.escala);
    gl.uniform1f(pasePos.U.u_ref, info.ref);
    gl.useProgram(prog);
    gl.activeTexture(gl.TEXTURE0 + POS_UNIT);
    gl.bindTexture(gl.TEXTURE_2D, pasePos.tex);
    gl.activeTexture(gl.TEXTURE0 + POS_UNIT + 1);
    gl.bindTexture(gl.TEXTURE_2D, pasePos.texN);
    gl.activeTexture(gl.TEXTURE0);
    watchPresentedFrames(gen);
    pasePos.ready = true;
    pasePos.loadMs = performance.now() - t0;
  } catch (err) {
    if (gen !== loadGeneration) return;
    console.error(err);
    addItemWarning(err.message || String(err));
  }
}

function watchPresentedFrames(gen) {
  const vid = activeVideoEl();
  if (!vid || typeof vid.requestVideoFrameCallback !== 'function') return;
  pasePos.video = vid;
  const cb = (_now, md) => {
    if (gen !== loadGeneration || pasePos.video !== vid) return;
    pasePos.mediaTime = md.mediaTime;
    vid.requestVideoFrameCallback(cb);
  };
  vid.requestVideoFrameCallback(cb);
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
  if (pasePos.ready) renderPasePos();
  if (U.u_posOn) {
    // Sin pase, u_pos y u_posN quedan en la unidad 0 como antes: ligados a otra unidad, ANGLE cambiaba 1/255 en
    // unos 500 píxeles del cuadro aun con u_posOn = 0 (regresión de T39).
    const on = pasePos.ready;
    gl.uniform1f(U.u_posOn, on ? 1.0 : 0.0);
    gl.uniform1i(U.u_pos, on ? POS_UNIT : 0);
    gl.uniform1i(U.u_posN, on ? POS_UNIT + 1 : 0);
  }
  if (U.u_nrmOn) {
    const on = normales.ready && !!normales.tex;
    gl.uniform1f(U.u_nrmOn, on ? 1.0 : 0.0);
    gl.uniform1i(U.u_nrm, on ? NRM_UNIT : 0);
    if (on) gl.uniform2f(U.u_ntexel, 1 / Math.max(1, normales.w), 1 / Math.max(1, normales.h));
  }
  if (U.u_strModo) {
    // el campo del mundo se lee con el pase de posición: sin la malla dibujada, el eco queda apagado
    const ci = campoEco.ready ? campoEco.info : null;
    gl.uniform1f(U.u_strModo, !ci ? 0.0 : (ci.modo === 'mundo' ? (pasePos.ready ? 1.0 : 0.0) : 2.0));
    if (ci) {
      gl.uniform3fv(U.u_strMin, ci.min);
      gl.uniform3fv(U.u_strMax, ci.max);
    }
  }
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
      const gate = AMP_GATE[key];
      gl.uniform1f(U[`u_${key}`], gate && !FX[gate] ? 0 : P[key]);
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
        syncNormales(vid);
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
const ICON_EYE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const ICON_EYE_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path d="M4 4l16 16"/></svg>';

function setSliderValue(key, val) {
  P[key] = val;
  if (sliderInputs[key]) {
    sliderInputs[key].value = String(val);
    sliderReadouts[key].textContent = String(val);
  }
}

function buildSliderRow(key) {
  const [, label, min, max, step, value, tip] = PARAM_BY_KEY[key];
  const row = document.createElement('div');
  row.className = 'row';
  row.innerHTML = `<label for="s_${key}" data-tip="${escapeHtml(tip)}"><span>${label}</span><span class="val">${value}</span></label>
    <input type="range" id="s_${key}" min="${min}" max="${max}" step="${step}" value="${value}" />`;
  const input = row.querySelector('input');
  input.setAttribute('aria-description', tip);
  const readout = row.querySelector('.val');
  input.addEventListener('input', (e) => {
    P[key] = parseFloat(e.target.value);
    readout.textContent = e.target.value;
    syncPresetSelect(EFFECTS.find((fx) => fx.main.includes(key) || fx.adv.includes(key)));
    scheduleSettingsSave();
  });
  sliderInputs[key] = input;
  sliderReadouts[key] = readout;
  sliderRows[key] = row;
  return row;
}

// Una tarjeta se ve si está en el panel, o si su efecto se dibuja: un efecto activo nunca queda escondido.
function fxVisible(fx) {
  return Boolean(FX[fx.card]) || (Boolean(FX[fx.on]) && P[fx.amp] > 0);
}

function syncPresetSelect(fx) {
  if (!fx || !fxCards[fx.id]) return;
  const hit = fx.presets.findIndex(([, vals]) => Object.keys(vals).every((k) => P[k] === vals[k]));
  fxCards[fx.id].presetSel.value = hit >= 0 ? String(hit) : '';
}

function applyPreset(fx, idx) {
  const preset = fx.presets[idx];
  if (!preset) return;
  for (const [k, v] of Object.entries(preset[1])) setSliderValue(k, v);
  syncPresetSelect(fx);
}

function buildEffectCard(fx) {
  const card = document.createElement('div');
  card.className = 'fx-card hidden';
  card.dataset.fx = fx.id;
  const bodyId = `fxBody_${fx.id}`;
  card.innerHTML = `
    <div class="fx-head">
      <button type="button" class="fx-toggle" aria-expanded="true" aria-controls="${bodyId}" title="Plegar o desplegar" aria-label="Plegar ${fx.name}">
        <span class="fx-chev" aria-hidden="true"></span>
      </button>
      <button type="button" class="fx-title" aria-pressed="false" title="Clic: seleccionar · Ctrl+clic: sumar a la selección · Doble clic: plegar">
        <span class="fx-name">${fx.name}</span><span class="fx-block">${fx.block}</span>
      </button>
      <button type="button" class="fx-icon fx-eye"></button>
      <button type="button" class="fx-icon fx-remove" title="Quitar ${fx.name}" aria-label="Quitar ${fx.name}">×</button>
    </div>
    <div class="fx-body" id="${bodyId}">
      <select class="fx-preset" name="preset_${fx.id}" aria-label="Preset de ${fx.name}">
        <option value="">Preset…</option>
        ${fx.presets.map(([name], i) => `<option value="${i}">${escapeHtml(name)}</option>`).join('')}
      </select>
      <div class="fx-main"></div>
      <details class="fx-adv"><summary>Avanzado</summary><div class="fx-adv-body"></div></details>
    </div>`;
  const main = card.querySelector('.fx-main');
  for (const key of fx.main) main.appendChild(buildSliderRow(key));
  const adv = card.querySelector('.fx-adv-body');
  for (const key of fx.adv) adv.appendChild(buildSliderRow(key));

  const toggle = card.querySelector('.fx-toggle');
  const toggleCollapse = () => {
    const collapsed = card.classList.toggle('collapsed');
    toggle.setAttribute('aria-expanded', String(!collapsed));
  };
  toggle.addEventListener('click', toggleCollapse);
  const title = card.querySelector('.fx-title');
  title.addEventListener('click', (e) => selectEffect(fx, e.ctrlKey || e.metaKey || e.shiftKey));
  title.addEventListener('dblclick', toggleCollapse);
  card.querySelector('.fx-eye').addEventListener('click', () => {
    FX[fx.on] = !FX[fx.on];
    renderEffectPanel();
    scheduleSettingsSave();
  });
  card.querySelector('.fx-remove').addEventListener('click', () => {
    FX[fx.on] = false;                 // quitar la deja apagada; sus valores se quedan
    FX[fx.card] = false;
    selectedFx.delete(fx.id);
    renderEffectPanel();
    scheduleSettingsSave();
  });
  const presetSel = card.querySelector('.fx-preset');
  presetSel.addEventListener('change', () => {
    if (presetSel.value === '') return;
    applyPreset(fx, Number(presetSel.value));
    scheduleSettingsSave();
  });
  fxCards[fx.id] = { el: card, presetSel };
  return card;
}

function addEffect(fx) {
  FX[fx.card] = true;
  FX[fx.on] = true;
  // Con intensidad 0 la tarjeta no haría nada: arranca con su primer preset.
  if (!(P[fx.amp] > 0)) applyPreset(fx, 0);
  const { el } = fxCards[fx.id];
  el.classList.remove('collapsed');
  el.querySelector('.fx-toggle').setAttribute('aria-expanded', 'true');
  renderEffectPanel();
  scheduleSettingsSave();
}

function renderEffectPanel() {
  let shown = 0;
  for (const fx of EFFECTS) {
    const { el } = fxCards[fx.id];
    const visible = fxVisible(fx);
    el.classList.toggle('hidden', !visible);
    const on = Boolean(FX[fx.on]);
    el.classList.toggle('off', !on);
    const eye = el.querySelector('.fx-eye');
    eye.innerHTML = on ? ICON_EYE : ICON_EYE_OFF;
    eye.setAttribute('aria-pressed', String(on));
    eye.title = on ? `Apagar ${fx.name}` : `Prender ${fx.name}`;
    eye.setAttribute('aria-label', eye.title);
    syncPresetSelect(fx);
    if (!visible) selectedFx.delete(fx.id);
    const selected = selectedFx.has(fx.id);
    el.classList.toggle('selected', selected);
    el.querySelector('.fx-title').setAttribute('aria-pressed', String(selected));
    if (visible) shown += 1;
  }
  $('fxCopyBtn').disabled = shown === 0;
  $('fxCopyBtn').textContent = selectedFx.size > 0 && selectedFx.size < shown ? `Copiar (${selectedFx.size})` : 'Copiar';
  const pasteBtn = $('fxPasteBtn');
  pasteBtn.disabled = !(fxClipboard && currentItem);
  pasteBtn.title = fxClipboard
    ? `Pegar ${fxClipboard.map((c) => EFFECTS.find((fx) => fx.id === c.id).name).join(', ')} (Ctrl+V)`
    : 'Pegar efectos (Ctrl+V): primero copia los de otra foto o video';
  $('fxEmpty').classList.toggle('hidden', shown > 0);
  const menu = $('fxMenu');
  menu.innerHTML = '';
  for (const fx of EFFECTS) {
    const item = document.createElement('button');
    item.type = 'button';
    item.className = 'fx-menu-item';
    item.setAttribute('role', 'menuitem');
    item.innerHTML = `<span>${fx.name}</span><span class="fx-block">${fx.block}</span>`;
    item.disabled = fxVisible(fx);
    item.addEventListener('click', () => {
      closeEffectMenu();
      addEffect(fx);
    });
    menu.appendChild(item);
  }
  $('fxAddBtn').disabled = shown === EFFECTS.length;
}

// ---- Copiar y pegar efectos entre fotos y videos, como en After Effects. Cada efecto tiene una sola
// tarjeta por medio: pegar agrega las que faltan y reemplaza los valores de las que ya están. No se
// copia nada propio del medio (profundidad, invertir, duración de la foto).
function selectEffect(fx, additive) {
  if (additive) {
    if (selectedFx.has(fx.id)) selectedFx.delete(fx.id);
    else selectedFx.add(fx.id);
  } else {
    selectedFx.clear();
    selectedFx.add(fx.id);
  }
  renderEffectPanel();
}

function selectAllEffects() {
  for (const fx of EFFECTS) if (fxVisible(fx)) selectedFx.add(fx.id);
  renderEffectPanel();
}

function clearEffectSelection() {
  if (selectedFx.size === 0) return;
  selectedFx.clear();
  renderEffectPanel();
}

// Copia los seleccionados, o todas las tarjetas del panel si no hay selección. Devuelve si copió algo.
function copyEffects() {
  const shown = EFFECTS.filter(fxVisible);
  const picked = selectedFx.size > 0 ? shown.filter((fx) => selectedFx.has(fx.id)) : shown;
  if (picked.length === 0) return false;
  fxClipboard = picked.map((fx) => ({
    id: fx.id,
    on: Boolean(FX[fx.on]),
    values: Object.fromEntries([...fx.main, ...fx.adv].map((k) => [k, P[k]])),
  }));
  renderEffectPanel();
  const btn = $('fxCopyBtn');
  btn.textContent = picked.length === 1 ? `${picked[0].name} copiado` : `${picked.length} copiados`;
  btn.classList.add('done');
  clearTimeout(copyEffects.timer);
  copyEffects.timer = setTimeout(() => {
    btn.classList.remove('done');
    renderEffectPanel();
  }, 1400);
  return true;
}

function pasteEffects() {
  if (!fxClipboard || !currentItem) return false;
  selectedFx.clear();
  for (const entry of fxClipboard) {
    const fx = EFFECTS.find((f) => f.id === entry.id);
    for (const [k, v] of Object.entries(entry.values)) setSliderValue(k, v);
    FX[fx.on] = entry.on;
    FX[fx.card] = true;
    selectedFx.add(fx.id);           // lo pegado queda seleccionado, como en After Effects
  }
  renderEffectPanel();
  scheduleSettingsSave();
  return true;
}

// Ctrl+C/V/A no se roban a un campo de texto; los sliders y casillas no copian texto, así que no cuentan.
function isTextField(el) {
  if (!el) return false;
  if (el.isContentEditable || el.tagName === 'TEXTAREA') return true;
  return el.tagName === 'INPUT' && !['range', 'checkbox', 'radio', 'button'].includes(el.type);
}

function closeEffectMenu() {
  $('fxMenu').classList.add('hidden');
  $('fxAddBtn').setAttribute('aria-expanded', 'false');
}

function buildEffectSliders() {
  Object.assign(P, LEGACY_OFF);
  for (const p of PARAMS) P[p[0]] = p[5];
  for (const fx of EFFECTS) {
    FX[fx.on] = DEFAULT_SETTINGS[fx.on];
    FX[fx.card] = DEFAULT_SETTINGS[fx.card];
  }
  const list = $('fxList');
  list.innerHTML = '';
  for (const fx of EFFECTS) list.appendChild(buildEffectCard(fx));

  const addBtn = $('fxAddBtn');
  addBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    const open = $('fxMenu').classList.toggle('hidden') === false;
    addBtn.setAttribute('aria-expanded', String(open));
    if (open) {
      const first = $('fxMenu').querySelector('.fx-menu-item:not(:disabled)');
      if (first) first.focus();
    }
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.fx-add')) closeEffectMenu();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !$('fxMenu').classList.contains('hidden')) {
      closeEffectMenu();
      addBtn.focus();
    } else if (e.key === 'Escape') {
      clearEffectSelection();
    }
  });

  $('fxCopyBtn').addEventListener('click', copyEffects);
  $('fxPasteBtn').addEventListener('click', pasteEffects);
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.fx-card, .fx-clip')) clearEffectSelection();
  });
  document.addEventListener('keydown', (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.repeat || isTextField(e.target)) return;
    const k = e.key.toLowerCase();
    if (k === 'c') {
      // Sin tarjetas seleccionadas y con texto marcado en la página, se copia el texto.
      if (selectedFx.size === 0 && String(window.getSelection()).trim()) return;
      if (copyEffects()) e.preventDefault();
    } else if (k === 'v') {
      if (pasteEffects()) e.preventDefault();
    } else if (k === 'a') {
      e.preventDefault();
      selectAllEffects();
    }
  });
  renderEffectPanel();

  const container = $('generalSliders');
  container.innerHTML = '';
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
  container.appendChild(durRow);
}

function collectCurrentSettings() {
  // El drifting anterior va siempre apagado: así un meta.json viejo (melt 0,045...) no lo trae de vuelta
  // en el render, igual que en la vista previa.
  const out = { ...LEGACY_OFF };
  for (const [key] of PARAMS) {
    out[key] = P[key];
  }
  for (const fx of EFFECTS) {
    out[fx.on] = Boolean(FX[fx.on]);
    out[fx.card] = Boolean(FX[fx.card]);
  }
  out.invert = $('cInvert').checked;
  out.photoDuration = photoDuration;
  return out;
}

function applyItemSettingsToUi(item) {
  const s = Object.assign({}, DEFAULT_SETTINGS, (item && item.settings) || {});
  Object.assign(P, LEGACY_OFF);        // los valores viejos del drifting anterior se ignoran
  for (const [key, , , , , defVal] of PARAMS) {
    const num = Number(s[key]);
    setSliderValue(key, Number.isFinite(num) ? num : defVal);
  }
  const saved = (item && item.settings) || {};
  for (const fx of EFFECTS) {
    FX[fx.on] = s[fx.on] !== false;    // sin la clave (ajustes viejos): ojo abierto, como antes
    // Ajustes de antes de las tarjetas (sin la clave): el efecto que se dibujaba entra al panel.
    FX[fx.card] = fx.card in saved ? s[fx.card] === true : FX[fx.on] && P[fx.amp] > 0;
  }
  selectedFx.clear();                  // la selección es del medio anterior; el portapapeles se queda
  renderEffectPanel();
  photoDuration = Math.max(5, Math.min(60, parseInt(s.photoDuration ?? 15, 10) || 15));
  if (sliderInputs.photoDuration) {
    sliderInputs.photoDuration.value = String(photoDuration);
    sliderReadouts.photoDuration.textContent = `${photoDuration} s`;
  }
  $('cInvert').checked = Boolean(s.invert);

  const isPhoto = Boolean(item && item.kind === 'photo');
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
  renderPaseControls(jobRunning);
}

// ---------------------------------------------------------------- Pase de posición desde la app (ADR 0011, T41)
// La app corre herramientas/posicion/cadena_pase_posicion.py (app/pase_worker.py) y registra el pase en meta.json;
// al terminar, el item se relee y la vista previa dibuja la malla sin reiniciar.
async function refreshPaseInfo() {
  const item = currentItem;
  if (!api() || !item || item.kind !== 'video') {
    paseInfo = null;
    renderPaseControls(jobRunningNow);
    return;
  }
  try {
    const info = await api().get_pase_info(item.id);
    if (currentItem !== item) return;
    paseInfo = info;
  } catch (err) {
    console.error('Error leyendo el estado del pase:', err);
    paseInfo = null;
  }
  renderPaseControls(jobRunningNow);
}

function renderPaseControls(jobRunning) {
  jobRunningNow = jobRunning;
  const section = $('paseSection');
  const isVideo = Boolean(currentItem && currentItem.kind === 'video');
  section.classList.toggle('hidden', !isVideo);
  if (!isVideo) return;
  const badge = $('paseBadge');
  const info = $('paseInfo');
  const btn = $('paseBtn');
  const p = paseInfo;
  btn.disabled = jobRunning || !p;
  if (!p) {
    badge.className = 'badge pending';
    badge.textContent = '...';
    info.textContent = '';
    btn.textContent = 'Generar pase de posición';
    return;
  }
  const corte = p.interrumpido
    ? ` La última corrida se cortó${p.ultimo_paso ? ` en «${p.ultimo_paso}»` : ''} con ${p.hechos} de ${p.total || '?'} pasos hechos.`
    : '';
  if (p.registrado) {
    badge.className = 'badge ready';
    badge.textContent = 'Listo';
    info.textContent = `Pase en ${p.dir}.${corte}`;
    btn.textContent = p.interrumpido ? 'Reanudar regeneración' : 'Regenerar desde cero';
  } else if (p.error) {
    badge.className = 'badge error';
    badge.textContent = 'Incompleto';
    info.textContent = `${p.error}.${corte}`;
    btn.textContent = p.interrumpido ? 'Reanudar pase de posición' : 'Generar pase de posición';
  } else if (p.interrumpido) {
    badge.className = 'badge pending';
    badge.textContent = 'Interrumpido';
    info.textContent = `${corte.trim()} Al reanudar no se rehace lo hecho.`;
    btn.textContent = 'Reanudar pase de posición';
  } else {
    badge.className = 'badge pending';
    badge.textContent = 'Sin pase';
    info.textContent = `Reconstruye la escena (solve, COLMAP y Blender) para que Geometry quede pegada a ella. `
      + `Unos 25 min con la GPU libre; ocupa varios GB en ${p.salida}.`;
    btn.textContent = 'Generar pase de posición';
  }
}

function renderPaseSteps(steps, terminado = false) {
  const ol = $('paseSteps');
  ol.innerHTML = '';
  for (const s of steps || []) {
    const li = document.createElement('li');
    // Con el trabajo ya terminado (cancelado o con error), el paso que corría quedó cortado, no sigue corriendo.
    const cortado = terminado && s.state === 'running';
    li.className = cortado ? 'cut' : (s.state || 'pending');
    const secs = s.seconds != null ? ` ${s.seconds < 60 ? `${Math.round(s.seconds)} s` : `${(s.seconds / 60).toFixed(1)} min`}` : '';
    li.textContent = `${s.name}${s.state === 'skipped' ? ' (al día)' : cortado ? ' (cortado)' : secs}`;
    ol.appendChild(li);
  }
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
  freePasePos();
  freeCampoEco();
  if (currentItem && currentItem.campo_eco) loadCampoEco(gen);
  freeNormales();
  if (currentItem && currentItem.normales) loadNormales(gen);
  else if (currentItem && ((currentItem.settings || {}).nfAmt || 0) > 0) {
    addItemWarning('Forma (normales): el item no tiene pase de normales (herramientas/normales/); el efecto no hace nada.');
  }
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
    if (previewMode !== 'empty' && currentItem.pase_posicion) loadPasePos(gen);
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
  paseInfo = null;
  renderModelControls(jobRunningNow);
  refreshPaseInfo();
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
const JOB_BOXES = { depth: 'depth', render: 'render', pase: 'pase' };

function updateJobUi(job) {
  if (!job || !job.kind) {
    for (const k of Object.values(JOB_BOXES)) $(`${k}JobBox`).classList.add('hidden');
    renderModelControls(false);
    return;
  }

  const k = JOB_BOXES[job.kind] || 'render';
  const box = $(`${k}JobBox`);
  const msgEl = $(`${k}JobMsg`);
  const pctEl = $(`${k}JobPct`);
  const barEl = $(`${k}Bar`);
  const etaEl = $(`${k}Eta`);
  const cancelBtn = $(`cancel${k[0].toUpperCase()}${k.slice(1)}Btn`);

  for (const other of Object.values(JOB_BOXES)) {
    if (other !== k) $(`${other}JobBox`).classList.add('hidden');
  }
  box.classList.remove('hidden');
  if (k === 'pase') renderPaseSteps(job.steps, !job.active);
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
    if (job && job.kind === 'pase') await refreshPaseInfo();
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
  } else if (job.kind === 'pase') {
    // El pase quedó en meta.json: la vista previa lo toma al recargar el item, sin reiniciar la app.
    await refreshPaseInfo();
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

  $('paseBtn').addEventListener('click', async () => {
    if (!api() || !currentItem || currentItem.kind !== 'video') return;
    await flushSettingsSave();
    // Con el pase ya registrado y la última corrida completa, el botón rehace todo; si no, la cadena reanuda.
    const rehacerTodo = Boolean(paseInfo && paseInfo.registrado && !paseInfo.interrumpido);
    const res = await api().start_pase(currentItem.id, rehacerTodo);
    if (!res || !res.ok) {
      updateJobUi({
        kind: 'pase',
        active: false,
        error: (res && res.error) || 'No se pudo iniciar el pase de posición.',
      });
      return;
    }
    updateJobUi(res.job);
    startPollingJob();
  });

  $('cancelDepthBtn').addEventListener('click', () => api() && api().cancel_job());
  $('cancelRenderBtn').addEventListener('click', () => api() && api().cancel_job());
  $('cancelPaseBtn').addEventListener('click', () => api() && api().cancel_job());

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
