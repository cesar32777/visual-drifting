in vec2 v_uv;
out vec4 outColor;

uniform sampler2D u_tex;     // imagen (con mipmaps)
uniform sampler2D u_depth;   // profundidad, 1 = cerca (con mipmaps)
uniform vec2  u_texel;       // 1 / tamaño de la imagen
uniform vec2  u_dtexel;      // 1 / tamaño del mapa de profundidad
uniform float u_lod;         // nivel de mipmap para la estructura de la imagen
uniform float u_dlod;        // nivel de mipmap para el gradiente de profundidad
uniform float u_dfine;       // nivel de mipmap para lecturas finas de profundidad
uniform float u_aspect;
uniform float u_time;
uniform float u_melt, u_speed, u_breath, u_scale, u_shape, u_depthAmt, u_parallax;
uniform float u_fix, u_invert;
uniform int   u_view;
uniform int   u_steps;       // calidad: pasos de la búsqueda de oclusión
uniform int   u_sub;         // calidad: subpasos de integración del flujo
// Geometry: patrones sobre las superficies (u_geoAmt = 0 lo apaga por completo)
uniform float u_geoAmt, u_geoScale, u_geoSpeed, u_geoColor, u_geoDetail, u_geoPulse, u_geoFuse, u_geoSurf;
uniform float u_geoHex;      // 0 = celdas en espejo con anillos, 1 = tesela hexagonal de rosetas que respeta las juntas
uniform float u_geoKal;      // 0 = apagado, 1 = cada celda hexagonal es un caleidoscopio de la propia imagen
uniform float u_geoPersp;    // escorzo: 0 = bandas de frente a la pantalla, 1 = acostadas en la superficie 3D
// Pase UV de Blender (ADR 0009): dentro de los planos Geometry se dibuja en el (u, v) del plano.
// u_pase: RGBA float, xy = coordenada del plano en altos de pantalla, z = peso (cobertura con la rampa
// del borde), w = índice de plano (-1 fuera). u_paseOn = 0 lo apaga (Geometry como sin pase).
// u_paseD[k] = profundidad de referencia del plano k (tamaño, fase y tono del patrón, como D).
const int PASE_PLANOS = 8;
uniform sampler2D u_pase;
uniform float u_paseOn;
uniform float u_paseD[PASE_PLANOS];
// Pase de posición (ADR 0011): dentro de la cobertura Geometry se tiende en triplanar sobre la posición
// y la normal del mundo que entrega Blender (app/pase_posicion.py). u_pos: RGBA float, xyz = posición en
// los ejes de la cámara del cuadro 0 (x der., y abajo, z adelante), normalizada por clip; w = cobertura.
// u_posN: xyz = normal en esos ejes, w = D (fase y tono, fija por punto del mundo). u_posOn = 0 lo apaga;
// encendido, gana sobre el pase UV y fuera de la cobertura no hay Geometry.
uniform sampler2D u_pos;
uniform sampler2D u_posN;
uniform float u_posOn;
// Capa de Geometry con alfa (ADR 0003): 0 = el render de siempre; 1 = sale la capa (RGB recto, A)
// que, puesta en modo normal sobre el render con Geometry apagado, da el render horneado.
uniform int   u_capa;
// Color shifting (ADR 0010): el tono va y vuelve con el tiempo, desfasado por zonas grandes de la imagen.
// Textural (ADR 0005): se evalúa en la coordenada de origen y el drifting lo arrastra. u_csAmt = 0 lo apaga.
uniform float u_csAmt;       // amplitud: grados de tono hacia cada lado (Loka: 15)
uniform float u_csPeriod;    // ciclo: segundos de ida y vuelta (0 = quieto en su desvío)
uniform float u_csZones;     // zonas: tamaño del campo de fase, en celdas a lo alto (0 = todo el cuadro en fase)
uniform float u_csPhase;     // desfase entre zonas vecinas, en vueltas (0,5 = una sube mientras la otra baja)
// Melting (ADR 0010): ola de desplazamiento en coordenadas de pantalla. u_mlAmt = 0 lo apaga.
uniform float u_mlAmt;       // intensidad: amplitud en % del alto
uniform float u_mlStripes;   // franjas de signo alterno a lo alto (medias ondas)
uniform float u_mlPeriod;    // ritmo: periodo de subir y bajar, en s (0 = sin vaivén)
uniform float u_mlTravel;    // viaje: velocidad de las franjas en % del alto por s (+ = suben)
uniform float u_mlHoriz;     // peso de la ola horizontal
uniform float u_mlDir;       // variación de dirección por zonas y con el tiempo
uniform float u_mlNear;      // peso por cercanía: lo lejano se mueve (1 - u_mlNear) veces lo cercano
uniform float u_mlDepthPh;   // desfase por profundidad: 1 = media vuelta entre lo lejano y lo cercano
// Flowing (ADR 0010): octava chica del mismo campo, por episodios. u_flAmt = 0 lo apaga.
uniform float u_flAmt;       // intensidad: amplitud en % del alto
uniform float u_flScale;     // escala: octavas por encima de las franjas del Melting
uniform float u_flTwist;     // giro: 0 = infla y desinfla, 1 = remolinos
uniform float u_flTwistSpeed;// velocidad de giro: vaivenes por s dentro del episodio (0 = uno por episodio)
uniform float u_flEpisode;   // duración del episodio, s
uniform float u_flCalm;      // calma entre episodios, s (0 = siempre activo)

vec2 muv(vec2 u) { return 1.0 - abs(mod(u, 2.0) - 1.0); }

float hash(vec2 i) {
  uvec2 q = uvec2(ivec2(i)) * uvec2(1597334673u, 3812015801u);
  uint n = (q.x ^ q.y) * 1597334673u;
  return float(n) * (1.0 / 4294967296.0);
}
vec2 grad(vec2 i, float t) {
  float a = 6.2831853 * hash(i) + t;   // los gradientes rotan con el tiempo (flow noise)
  return vec2(cos(a), sin(a));
}
// Ruido de gradiente: x = valor, yz = derivadas analíticas
vec3 noised(vec2 p, float t) {
  vec2 i = floor(p), f = fract(p);
  vec2 u  = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
  vec2 ga = grad(i, t), gb = grad(i + vec2(1, 0), t), gc = grad(i + vec2(0, 1), t), gd = grad(i + vec2(1, 1), t);
  float va = dot(ga, f), vb = dot(gb, f - vec2(1, 0)), vc = dot(gc, f - vec2(0, 1)), vd = dot(gd, f - vec2(1, 1));
  float k = va - vb - vc + vd;
  return vec3(va + u.x * (vb - va) + u.y * (vc - va) + u.x * u.y * k,
              ga + u.x * (gb - ga) + u.y * (gc - ga) + u.x * u.y * (ga - gb - gc + gd)
                 + du * (u.yx * k + vec2(vb, vc) - va));
}
// Rotacional del ruido: campo sin divergencia (remolinos)
vec2 curl(vec2 p, float t) { vec3 n = noised(p, t); return vec2(n.z, -n.y); }

float luma(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }
float depthAt(vec2 uv, float lod) {
  float d = textureLod(u_depth, muv(uv), lod).r;
  return mix(d, 1.0 - d, u_invert);
}

// Velocidad del flujo (en UV) en el punto q; devuelve también su profundidad
vec2 flow(vec2 q, out float Dq) {
  vec2 A = vec2(u_aspect, 1.0);
  float k = u_depthAmt, t = u_time;
  Dq = depthAt(q, u_dfine);
  // a) a lo largo de las isolíneas de luminancia suavizada (estructura de la foto)
  vec2 e = u_texel * exp2(u_lod);
  vec2 gL = vec2(
    luma(textureLod(u_tex, muv(q + vec2(e.x, 0.0)), u_lod).rgb) - luma(textureLod(u_tex, muv(q - vec2(e.x, 0.0)), u_lod).rgb),
    luma(textureLod(u_tex, muv(q + vec2(0.0, e.y)), u_lod).rgb) - luma(textureLod(u_tex, muv(q - vec2(0.0, e.y)), u_lod).rgb));
  vec2 tL = vec2(-gL.y, gL.x);
  tL /= length(tL) + 0.06;
  // b) a lo largo de las curvas de nivel de profundidad (rodea el volumen de los objetos)
  vec2 ed = u_dtexel * exp2(u_dlod);
  vec2 gD = vec2(
    depthAt(q + vec2(ed.x, 0.0), u_dlod) - depthAt(q - vec2(ed.x, 0.0), u_dlod),
    depthAt(q + vec2(0.0, ed.y), u_dlod) - depthAt(q - vec2(0.0, ed.y), u_dlod));
  vec2 tD = vec2(-gD.y, gD.x);
  tD /= length(tD) + 0.03;
  // c) turbulencia: remolinos grandes cerca, finos y débiles lejos
  vec2 pq = q * A;
  vec2 cNear = curl(pq * u_scale * mix(1.0, 0.55, k), t * 0.12);
  vec2 cFar  = curl(pq * u_scale * mix(1.0, 1.9, k), t * 0.12) * mix(1.0, 0.6, k);
  vec2 turb  = mix(cFar, cNear, Dq);

  float amp = mix(1.0, mix(0.5, 1.4, Dq), k);
  return (u_shape * (tL + k * tD) + turb * 0.7) * u_melt * u_fix * amp / A;
}
// Desplazamiento tras recorrer el flujo una fracción h del ciclo, en u_sub subpasos
vec2 trace(vec2 s, vec2 v0, float h) {
  float dt = h / float(u_sub), unused;
  vec2 q = s + v0 * dt;
  for (int i = 1; i < u_sub; i++) q += flow(q, unused) * dt;
  return q - s;
}

// ---------- Melting y Flowing (ADR 0010) ----------
const float ML_TAU = 6.2831853;
// Frecuencia de las franjas del Melting (rad por alto). El Flowing la usa de base aunque el Melting
// esté apagado; sin franjas toma las de Loka (4.5).
float mlK() { return 3.1415927 * (u_mlStripes > 0.0 ? u_mlStripes : 4.5); }

// Melting en el punto p (pantalla, alto = 1): desplazamiento de la capa más lejana (m0, D = 0) y de la
// más cercana (m1, D = 1). La oclusión de main los reparte por la profundidad real, así en una silueta
// cada lado toma su propio movimiento.
// Vertical: dos ondas de franjas, una que sube y otra que baja, con el mismo periodo (ritmo). Su
// reparto da el viaje neto; si el viaje pide más velocidad que la de fase, queda una sola onda que
// viaja a esa velocidad. Horizontal: una onda estacionaria de franjas 2.5 veces más anchas.
// La amplitud vale como la de una senoide (RMS = amplitud / √2).
void meltField(vec2 p, float t, out vec2 m0, out vec2 m1) {
  float k = 3.1415927 * u_mlStripes;
  float w = u_mlPeriod > 0.0 ? ML_TAU / u_mlPeriod : 0.0;
  float v = 0.01 * u_mlTravel;
  float c = max(k > 0.0 ? w / k : 0.0, abs(v));         // velocidad de fase de las dos ondas
  float r = c > 0.0 ? clamp(v / c, -1.0, 1.0) : 0.0;     // + = más energía en la que sube
  float au = sqrt(0.5 + 0.5 * r), ad = sqrt(0.5 - 0.5 * r);
  float wt = (k > 0.0 ? k * c : w) * t;
  // Variación de dirección: el eje de las franjas se tuerce por zonas con un ruido lento, y el
  // desplazamiento sigue a la normal de las franjas torcidas.
  vec3 n = noised(p * 0.9 + vec2(17.3, 5.9), t * 0.05);
  float bend = 0.25 * u_mlDir;
  float y = p.y + bend * n.x;
  vec2 N = normalize(vec2(0.0, 1.0) + bend * 0.9 * n.yz);
  vec2 T = vec2(N.y, -N.x);
  float x = p.x + bend * 0.5 * n.x;
  float kx = k / 2.5, wx = 0.9 * w;
  float ph = 3.1415927 * u_mlDepthPh;                     // desfase de la capa cercana
  // y crece hacia abajo: sin(k·y + wt) sube
  float vy0 = au * sin(k * y + wt) + ad * sin(k * y - wt + 1.1);
  float vy1 = au * sin(k * y + wt + ph) + ad * sin(k * y - wt + 1.1 + ph);
  float hx0 = 1.4142136 * sin(kx * x + 1.3) * cos(wx * t + 2.1);
  float hx1 = 1.4142136 * sin(kx * x + 1.3 + ph) * cos(wx * t + 2.1 + ph);
  float a1 = 0.01 * u_mlAmt, a0 = a1 * (1.0 - u_mlNear);
  m0 = a0 * (vy0 * N + u_mlHoriz * hx0 * T);
  m1 = a1 * (vy1 * N + u_mlHoriz * hx1 * T);
}

// Envolvente de los episodios del Flowing: crece, llega al máximo y se apaga; entre episodios, calma.
// Cada episodio dura ±20 % al azar. Sin duración o sin calma queda siempre activo.
float flEnvelope(float t) {
  if (u_flEpisode <= 0.0 || u_flCalm <= 0.0) return 1.0;
  float S = u_flEpisode + u_flCalm;
  float i = floor(t / S), tau = t - i * S;
  float E = min(u_flEpisode * (0.8 + 0.4 * hash(vec2(i, 7.0))), S);
  float s = sin(3.1415927 * clamp(tau / E, 0.0, 1.0));
  return tau < E ? s * s : 0.0;
}

// Flowing en q (UV): desplazamiento en altos de pantalla. Es el gradiente de un ruido una octava (o
// más) por encima de las franjas: con giro 0 infla y desinfla (sin rotacional), con giro 1 es su
// rotacional (remolinos, sin divergencia). Dentro de los planos del pase UV el ruido se lee en el
// (u, v) del plano y el desplazamiento se lleva a pantalla; fuera, en pantalla. Respeta las siluetas:
// se apaga donde la profundidad fina se aparta de su promedio local.
vec2 flowingAt(vec2 q, float t) {
  float env = flEnvelope(t);
  if (env <= 0.0) return vec2(0.0);
  vec2 A = vec2(u_aspect, 1.0);
  float f = mlK() / 3.1415927 * exp2(u_flScale);          // celdas del ruido por alto
  float tw = u_flTwist, nr = 1.0 / max(sqrt((1.0 - tw) * (1.0 - tw) + tw * tw), 1e-4);
  float tf = t * 0.1;
  vec2 g = noised(q * A * f + vec2(3.7, 8.1), tf).yz;
  vec2 d = mix(g, vec2(g.y, -g.x), tw) * nr;
  if (u_paseOn > 0.0) {
    vec4 ps = textureLod(u_pase, muv(q), 0.0);
    if (ps.z > 0.0) {
      vec2 e = 2.0 * u_texel;
      vec4 px = textureLod(u_pase, muv(q + vec2(e.x, 0.0)), 0.0);
      vec4 py = textureLod(u_pase, muv(q + vec2(0.0, e.y)), 0.0);
      // J = d(u, v)/d(pantalla); el desplazamiento del plano se lleva a pantalla con su inversa
      mat2 J = mat2((px.xy - ps.xy) / (e.x * u_aspect), (py.xy - ps.xy) / e.y);
      float det = determinant(J);
      float wp = ps.z * step(abs(px.w - ps.w), 0.5) * step(abs(py.w - ps.w), 0.5) * step(1e-6, abs(det));
      if (wp > 0.0) {
        vec2 gp = noised(ps.xy * f + vec2(3.7, 8.1), tf).yz;
        vec2 dp = inverse(J) * (mix(gp, vec2(gp.y, -gp.x), tw) * nr);
        d = mix(d, dp, wp);
      }
    }
  }
  float rough = abs(depthAt(q, u_dfine) - depthAt(q, u_dfine + 3.0));
  float inside = 1.0 - smoothstep(0.02, 0.07, rough);
  float pulse = u_flTwistSpeed > 0.0 ? sin(ML_TAU * u_flTwistSpeed * t) : 1.0;
  return 0.01 * u_flAmt * env * pulse * inside * d;
}

// ---------- Geometry ----------
// Paleta que recorre el círculo de tonos
vec3 geoPalette(float h) { return 0.5 + 0.5 * cos(6.2831853 * (h + vec3(0.0, 0.33, 0.67))); }
// Giro fijo entre capas: evita que la retícula quede alineada con la pantalla
const mat2 GEO_ROT = mat2(0.80, 0.60, -0.60, 0.80);
const mat2 GEO_R30 = mat2(0.8660254, 0.5, -0.5, 0.8660254);

// Roseta de una celda de la tesela hexagonal (paso 1 entre centros): distancia al centro de la
// celda con seis pétalos (petal > 0 los apunta a las celdas vecinas, < 0 a los vértices). Vale lo
// mismo a ambos lados del borde de la celda: las bandas pasan de una celda a la vecina sin dibujar
// aristas.
// Posición relativa al centro de la celda hexagonal más cercana (paso 1 entre centros; las
// vecinas están a 0°, 60°, 120°...).
vec2 geoHexCell(vec2 p) {
  const vec2 S = vec2(1.0, 1.7320508);
  vec4 c = floor(vec4(p, p - vec2(0.5, 1.0)) / S.xyxy) + 0.5;
  vec4 hh = vec4(p - c.xy * S, p - (c.zw + 0.5) * S);
  return dot(hh.xy, hh.xy) < dot(hh.zw, hh.zw) ? hh.xy : hh.zw;
}
float geoRosette(vec2 p, float petal) {
  vec2 h = geoHexCell(p);
  float d = length(h), cx = h.x / max(d, 1e-5), c2 = cx * cx;
  return d * (1.0 + petal * (((32.0 * c2 - 48.0) * c2 + 18.0) * c2 - 1.0));   // cos(6·ángulo) sin atan
}

// Bandas de celdas en espejo con anillos sobre el plano p0; ph desfasa los anillos. No usa derivadas
// de pantalla, así se puede evaluar dentro de ramas (un plano por rama en el escorzo). cpp = celdas
// de la capa 0 por píxel: una capa con celdas de pocos píxeles solo daría moaré y se apaga; con
// cpp = 0 no se apaga ninguna. Donde se apaga la capa 0 queda el tono del patrón sin las bandas: x e y
// van hacia su promedio (GEO_F_MEDIO, GEO_TONO_MEDIO) en vez de a 0, así lo lejano se tiñe en vez de
// quedar vacío o en franjas sueltas. Devuelve x = bandas, y = tono, z = cuánto se apagó (0 = nada).
// Promedios medidos sobre el patrón de Detail 2 (pruebas/2026-12-02-tono-sin-bandas): bandas 0,39 y
// tono 0,41. GEO_F_MEDIO da esas bandas (smoothstep(0.05, 0.45, 0.22) = 0,39) y GEO_TONO_MEDIO
// compensa su término en el tinte (tono·1,6 + f·0,25 = 0,41·1,6).
const float GEO_F_MEDIO = 0.22, GEO_TONO_MEDIO = 0.376;
vec3 geoBands(vec2 p0, float t, float ph, float cpp) {
  // con Detail 0 no hay patrón ni tono que dejar
  float fade = u_geoDetail > 0.0 ? smoothstep(0.10, 0.25, cpp) : 0.0;
  // deformación lenta del plano: el patrón cambia de forma sin repetirse
  vec2 p = p0 + 0.10 * sin(p0.yx * 1.7 + t * vec2(0.9, 1.1));
  float f = 0.0, hue = 0.0, amp = 1.0, tot = 0.0, pw = 0.0;
  for (int i = 0; i < 4; i++) {
    // capas de detalle, la última entra gradual
    float on = clamp(u_geoDetail - float(i), 0.0, 1.0) * (1.0 - smoothstep(0.10, 0.25, cpp));
    if (on <= 0.0) break;
    vec2 c = abs(fract(p) - 0.5);                         // celda en espejo: simetría de caleidoscopio
    // cada celda oscila entre círculo, cuadrado y rombo
    float m = 0.5 + 0.5 * sin(t * 0.8 + float(i) * 1.7);
    float v = mix(length(c), mix(max(c.x, c.y) * 1.3, (c.x + c.y) * 0.9, 0.5 + 0.5 * sin(t * 0.37)), m);
    // anillos que salen del centro de la celda; la profundidad los desfasa
    float r = sin(6.2831853 * (v * 2.5 - t * 0.35 + ph));
    f += amp * on * r;
    hue += amp * on * v;
    tot += amp * on;
    pw += amp * amp * on * on;
    // la capa siguiente se dibuja dentro de la celda ya plegada: hereda su simetría
    p = GEO_ROT * c * 2.3 + vec2(0.37, 0.11) + 0.20 * sin(t * 0.5 + float(i) + vec2(0.0, 1.6));
    amp *= 0.6;
    cpp *= 2.3;
  }
  // por energía: más capas no apagan el dibujo; con fade = 0 el mix devuelve el patrón tal cual
  vec2 fh = vec2(f / max(sqrt(pw), 1e-4), hue / max(tot, 1e-4));
  return vec3(mix(fh, vec2(GEO_F_MEDIO, GEO_TONO_MEDIO), fade), fade);
}

// Escorzo al revés: donde el plano se ve aplastado en una dirección (el suelo lejano, una fachada a
// ras), el patrón se estira solo en esa dirección para que sus celdas vuelvan a caber en el píxel, y en
// la otra queda a su tamaño. Por cada eje del plano sin girar (u) se elige la octava
// k = log2(huella / GEO_LOD_T), de 0 a GEO_LOD_MAX, y se mezclan las dos octavas vecinas: no hay saltos.
// Si no cabe en ninguna de las dos direcciones, el patrón crece en las dos; pasadas GEO_LOD_MAX octavas
// queda el tono de geoBands. Escalas en potencias de 2: dentro de una octava el patrón sigue pegado
// al mundo. c = coordenada de siempre (con k = 0 se usa tal cual), u = la misma sin GEO_ROT ni el
// desplazamiento off, F = fwidth(u), cpp = length(fwidth(c)).
const float GEO_LOD_T = 0.07, GEO_LOD_MAX = 4.0;
vec3 geoBandsLod(vec2 c, vec2 u, vec2 off, vec2 F, float cpp, float t, float ph) {
  vec2 kf = clamp(log2(max(F, vec2(1e-6)) / GEO_LOD_T), 0.0, GEO_LOD_MAX);
  if (kf.x + kf.y <= 0.0) return geoBands(c, t, ph, cpp);
  vec2 k0 = floor(kf), a = kf - k0;
  float lf = max(length(F), 1e-6);
  vec3 r = vec3(0.0);
  for (int j = 0; j < 4; j++) {
    vec2 d = vec2(float(j & 1), float(j >> 1));
    vec2 wv = mix(1.0 - a, a, d);
    float w = wv.x * wv.y;
    if (w < 1e-3) continue;
    vec2 S = exp2(-(k0 + d));
    r += w * geoBands(GEO_ROT * (u * S) + off, t, ph, cpp * length(F * S) / lf);
  }
  return r;
}

// Escorzo: la profundidad es disparidad relativa (1 = cerca) sin escala conocida. Se supone que el
// fondo (D = 0) tiene disparidad GEO_FAR respecto de lo cercano, así queda 3 veces más lejos (con
// 0.15 el suelo se alargaba tanto que el patrón se volvía diminuto), y un campo vertical de unos
// 60° (distancia focal GEO_FOCAL, en altos de imagen).
const float GEO_FAR = 0.5, GEO_FOCAL = 0.866;
// Punto 3D bajo el píxel uv con profundidad d (cámara mirando a +z). Su distancia vale lo mismo que
// la escala Z del patrón de frente en lo más cercano (0.8) y en el fondo es 3 veces mayor.
vec3 geoPos(vec2 uv, float d) {
  float z = mix(1.0, 0.8 * (1.0 + GEO_FAR) / (d + GEO_FAR), u_depthAmt);
  return z * vec3((uv - 0.5) * vec2(u_aspect, 1.0), GEO_FOCAL);
}

// Mosaico de celdas en espejo tendido sobre la escena. La profundidad hace dos cosas: achica
// el dibujo en lo lejano y desfasa sus anillos, así el patrón se dobla con el relieve y se
// corta en las siluetas en vez de quedar como un velo plano delante de la imagen.
// modo 1 (ADR 0009): el patrón se dibuja en la coordenada del plano ps.xy del pase UV, con la
// profundidad de referencia del plano, sin escorzo de profundidad (el (u, v) ya lleva la perspectiva)
// y con la cobertura del pase como máscara de superficie. modo 2 (ADR 0011): pase de posición, ps =
// u_pos y pn = u_posN; las bandas se tienden en triplanar sobre la posición del mundo con el escorzo
// completo (sin u_geoPersp), y la tesela hexagonal y el caleidoscopio usan las coordenadas del plano
// triplanar dominante. modo 0: Geometry sin pase. Se llama siempre con un literal, así cada llamada
// compila solo su camino.
vec3 geometryEn(vec3 base, vec2 q, vec4 ps, vec4 pn, const int modo) {
  bool plano = modo == 1, posi = modo == 2, enPase = modo != 0;
  float t = u_time * u_geoSpeed, k = u_depthAmt;
  float D = plano ? u_paseD[clamp(int(ps.w + 0.5), 0, PASE_PLANOS - 1)]   // fija por plano: no cambia con cada cuadro
          : posi ? pn.w                             // fija por punto del mundo (distancia a la cámara del cuadro 0)
                  : depthAt(q, u_dfine + 2.0);      // relieve suavizado: el dibujo no se rompe en el follaje
  float Z = mix(1.0, mix(1.9, 0.8, D), k);          // lo lejano lleva el patrón más pequeño
  // pc: coordenada 2D del patrón fuera de pantalla (plano del pase UV, o plano triplanar dominante)
  vec2 pc = ps.xy;
  vec3 wP = vec3(0.0);
  if (posi) {
    vec3 an = abs(pn.xyz);
    wP = max(an - 0.3, 0.0);                        // el mismo reparto entre planos que el escorzo
    wP *= wP;
    wP /= max(wP.x + wP.y + wP.z, 1e-6);
    pc = an.y >= max(an.x, an.z) ? ps.xz : (an.x >= an.z ? ps.zy : ps.xy);
  }
  vec2 p0 = GEO_ROT * ((enPase ? pc : (q - 0.5) * vec2(u_aspect, 1.0)) * Z * u_geoScale);

  float f = 0.0, hue = 0.0, crease = 0.0;
  if (u_geoHex < 1.0) {
    vec3 fh;   // bandas, tono y cuánto se apagaron por moaré (ponderado por plano)
    if (posi) {
      // Pase de posición: el punto y su normal vienen del mundo, así el patrón queda pegado a la
      // superficie aunque la cámara se mueva. Suelo (xz), cara de frente (xy) o cara lateral (zy).
      vec3 P = ps.xyz * u_geoScale;
      vec2 cF = GEO_ROT * P.xy;
      vec2 cG = GEO_ROT * P.xz + vec2(3.7, 1.3);
      vec2 cS = GEO_ROT * P.zy + vec2(7.1, 5.9);
      vec3 cpp = vec3(length(fwidth(cS)), length(fwidth(cG)), length(fwidth(cF)));
      vec2 FF = fwidth(P.xy), FG = fwidth(P.xz), FS = fwidth(P.zy);   // huella por eje, para el escorzo al revés
      float ph = D * k * 1.5;
      fh = vec3(0.0);
      if (wP.z > 0.0) fh += wP.z * geoBandsLod(cF, P.xy, vec2(0.0), FF, cpp.z, t, ph);
      if (wP.y > 0.0) fh += wP.y * geoBandsLod(cG, P.xz, vec2(3.7, 1.3), FG, cpp.y, t, ph);
      if (wP.x > 0.0) fh += wP.x * geoBandsLod(cS, P.zy, vec2(7.1, 5.9), FS, cpp.x, t, ph);
    } else if (plano || u_geoPersp <= 0.0) {
      // de frente a la pantalla (o en el plano del pase). En el plano las celdas se achican en las
      // paredes vistas de lado: con sus celdas por píxel geoBands apaga las capas finas (moaré).
      fh = geoBands(p0, t, D * k * 1.5, plano ? length(fwidth(p0)) : 0.0);
    } else {
      // Escorzo: el punto se reconstruye en 3D desde la profundidad y las bandas se tienden sobre
      // el plano al que más se parece su superficie (proyección triplanar): suelo (xz), cara de
      // frente (xy) o cara lateral (zy). Así el suelo se aleja y el patrón se encoge con él.
      // Valores intermedios llevan las coordenadas de cada plano desde las de frente (p0) hacia las
      // tendidas: con poco escorzo todos los planos dibujan casi el mismo patrón y no se ve doble.
      float lodN = u_dfine + 3.0;                           // normal de una profundidad más suave aún
      vec2 e = u_dtexel * exp2(lodN);
      vec2 ex = vec2(e.x, 0.0), ey = vec2(0.0, e.y);
      vec3 dPx = geoPos(q + ex, depthAt(q + ex, lodN)) - geoPos(q - ex, depthAt(q - ex, lodN));
      vec3 dPy = geoPos(q + ey, depthAt(q + ey, lodN)) - geoPos(q - ey, depthAt(q - ey, lodN));
      vec3 n = abs(normalize(cross(dPx, dPy)));
      vec3 w = max(n - 0.3, 0.0);                           // reparto entre planos, con poca zona mezclada
      w *= w;
      w /= w.x + w.y + w.z;
      vec3 P = geoPos(q, D) * u_geoScale;
      // la distancia avanza en el mismo sentido que el eje de pantalla que reemplaza (en el suelo,
      // hacia arriba es más lejos): si no, al mezclar con p0 un eje se anula y el patrón se pliega
      vec2 cF = mix(p0, GEO_ROT * P.xy, u_geoPersp);
      vec2 cG = mix(p0, GEO_ROT * vec2(P.x, P.z * sign(dPy.z)) + vec2(3.7, 1.3), u_geoPersp);
      vec2 cS = mix(p0, GEO_ROT * vec2(P.z * sign(dPx.z), P.y) + vec2(7.1, 5.9), u_geoPersp);
      // celdas por píxel de cada plano (fuera de las ramas: las derivadas no valen dentro)
      vec3 cpp = vec3(length(fwidth(cS)), length(fwidth(cG)), length(fwidth(cF)));
      mat2 Ri = transpose(GEO_ROT);                         // coordenadas sin girar, para el escorzo al revés
      vec2 uF = Ri * cF, uG = Ri * cG, uS = Ri * cS;
      vec2 FF = fwidth(uF), FG = fwidth(uG), FS = fwidth(uS);
      float ph = D * k * 1.5;
      fh = vec3(0.0);
      if (w.z > 0.0) fh += w.z * geoBandsLod(cF, uF, vec2(0.0), FF, cpp.z, t, ph);
      if (w.y > 0.0) fh += w.y * geoBandsLod(cG, uG, vec2(0.0), FG, cpp.y, t, ph);
      if (w.x > 0.0) fh += w.x * geoBandsLod(cS, uS, vec2(0.0), FS, cpp.x, t, ph);
    }
    f = fh.x;
    hue = fh.y;
    crease = (1.0 - smoothstep(0.0, 0.08, abs(f))) * (1.0 - fh.z);   // pliegues entre las bandas (no en el tono liso)
  }
  if (u_geoHex > 0.0) {
    // Tesela hexagonal de rosetas: plana a la pantalla y sin deformar, para que las celdas sean
    // regulares. Cada capa de detalle es la malla anterior girada 30° y √3 veces más fina: sus
    // rosetas caen sobre centros y vértices de la anterior y el dibujo sigue siendo una sola tesela.
    mat2 M = u_geoScale * GEO_ROT;
    vec2 pf = enPase ? pc : (q - 0.5) * vec2(u_aspect, 1.0);
    float px = enPase ? 0.7071068 * length(fwidth(pc)) : fwidth(v_uv.y);   // alto de un píxel
    float fh = 0.0, hh = 0.0, amp = 1.0, tot = 0.0, pw = 0.0;
    for (int i = 0; i < 4; i++) {
      float cells = length(M[0]);
      // una capa con celdas de pocos píxeles solo daría moaré: se apaga
      float on = clamp(u_geoDetail - float(i), 0.0, 1.0) * (1.0 - smoothstep(0.10, 0.25, cells * px));
      if (on > 0.0) {
        // los pétalos de cada roseta giran entre las vecinas y los vértices
        float v = geoRosette(M * pf, 0.22 * sin(t * 0.8 + float(i) * 1.7));
        fh += amp * on * sin(6.2831853 * (v * 2.0 - t * 0.35));   // anillos que salen del centro
        hh += amp * on * v;
        tot += amp * on;
        pw += amp * amp * on * on;
      }
      M = 1.7320508 * GEO_R30 * M;
      amp *= 0.6;
    }
    f = mix(f, fh / max(sqrt(pw), 1e-4), u_geoHex);
    hue = mix(hue, hh / max(tot, 1e-4), u_geoHex);
    crease *= 1.0 - u_geoHex;                               // sin pliegues: la roseta no lleva líneas
  }

  float line = smoothstep(0.05, 0.45, f);                 // bandas del patrón; entre ellas se ve la imagen
  // Pulsación: una onda de brillo que recorre la escena de cerca a lejos
  float pulse = 0.5 + 0.5 * sin(6.2831853 * (u_time * 0.4 - Z * 0.9));
  // Superficie: el patrón solo se asienta donde la profundidad es lisa (suelo, troncos, muros).
  // En las siluetas y en el follaje suelto la profundidad fina se aparta de su promedio local,
  // y el fondo más lejano (cielo) queda fuera.
  float surf;
  if (posi) {
    surf = ps.w;                                            // pase de posición: su cobertura
  } else if (plano) {
    surf = ps.w >= 0.0 ? 1.0 : 0.0;                         // en el plano: la cobertura del pase
  } else {
    float rough = abs(depthAt(q, u_dfine) - depthAt(q, u_dfine + 3.0));
    surf = (1.0 - smoothstep(0.02, 0.07, rough)) * smoothstep(0.04, 0.30, D);
  }
  if (u_geoHex > 0.0) {
    // Juntas: la tesela se queda dentro de cada pieza de la textura. Una junta de ladrillo o una
    // grieta es una línea fina cuya luminancia se aparta de su promedio local; ahí no hay patrón.
    float jl = max(u_lod - 1.5, 0.0);
    float joint = abs(luma(textureLod(u_tex, muv(q), jl).rgb) - luma(textureLod(u_tex, muv(q), jl + 2.0).rgb));
    surf *= 1.0 - u_geoHex * smoothstep(0.05, 0.12, joint);
  }
  float a = u_geoAmt * mix(1.0, pulse, u_geoPulse) * mix(1.0, surf, u_geoSurf);
  vec3 tint = geoPalette(t * 0.07 + u_geoColor * (hue * 1.6 + f * 0.25 + D * 0.5));

  // a) Velo de color: tiñe la superficie y le suma brillo propio
  vec3 veil = mix(base, base * (0.35 + 1.9 * tint) + tint * 0.22, clamp(a * line, 0.0, 1.0));

  // b) Fundido con la superficie: el patrón es un relieve de la propia textura. Una luz rasante
  //    le saca brillos y sombras, y los pliegues finos lo oscurecen; el color sigue siendo el
  //    de la imagen, apenas inclinado hacia el tono del patrón.
  vec2 g = vec2(dFdx(f) / dFdx(v_uv.x), dFdy(f) / dFdy(v_uv.y)); // pendiente por unidad de UV: no depende de la resolución
  vec3 nrm = normalize(vec3(-g * (0.02 / u_geoScale), 1.0));
  const vec3 GEO_LIGHT = vec3(-0.50, -0.60, 0.62);
  float rel = clamp(dot(nrm, GEO_LIGHT) / GEO_LIGHT.z, 0.5, 1.6);   // 1 = plano, >1 cara iluminada, <1 en sombra
  vec3 fused = base * max(1.0 + a * (0.55 * (rel - 1.0) + 0.7 * (line - 0.4) - 0.4 * crease), 0.0);
  if (u_geoHex > 0.0) {
    // Roseta: las bandas aclaran y oscurecen por gamma. Los tonos salen de la propia imagen (lo
    // claro se va a su tono pálido y lo oscuro se satura) en vez de quemarse hacia el blanco.
    vec3 tonal = pow(max(base, 0.0), vec3(exp2(-1.4 * a * (line - 0.55)))) * (1.0 + 0.25 * a * (rel - 1.0));
    fused = mix(fused, tonal, u_geoHex);
  }
  fused *= mix(vec3(1.0), 0.6 + 0.8 * tint, clamp(0.6 * u_geoColor * a * line, 0.0, 1.0));

  vec3 res = mix(veil, fused, u_geoFuse);

  // c) Caleidoscopio de la textura: dentro de cada celda hexagonal la imagen se lee en espejo de
  //    seis ejes alrededor del centro de la celda, así la propia corteza o tierra forma la roseta
  //    con sus colores. Sustituye al patrón de bandas (sin velo ni líneas); hacia el borde de la
  //    celda vuelve a la imagen para no dibujar la malla. Sigue a "Solo en superficies", al corte
  //    en juntas y a la pulsación.
  if (u_geoKal > 0.0) {
    mat2 M = u_geoScale * GEO_ROT;
    vec2 P = M * (enPase ? pc : (q - 0.5) * vec2(u_aspect, 1.0));
    vec2 h = geoHexCell(P);
    float ang = atan(h.y, h.x) - t * 0.15, r = length(h);   // los ejes giran despacio
    ang = mod(ang, 1.0471976);                               // sector de 60°
    ang = min(ang, 1.0471976 - ang) + t * 0.15;              // espejo dentro del sector
    // en el plano, el desplazamiento dentro de la celda se lleva a pantalla como si el plano fuera de frente
    vec2 qs = enPase ? q + inverse(M) * (r * vec2(cos(ang), sin(ang)) - h) / vec2(u_aspect, 1.0)
                    : 0.5 + inverse(M) * (P - h + r * vec2(cos(ang), sin(ang))) / vec2(u_aspect, 1.0);
    vec3 kal = textureGrad(u_tex, muv(qs), dFdx(v_uv), dFdy(v_uv)).rgb;
    vec3 ah = abs(vec3(h.x, dot(h, vec2(0.5, 0.8660254)), dot(h, vec2(-0.5, 0.8660254))));
    float edge = 1.0 - smoothstep(0.40, 0.50, max(ah.x, max(ah.y, ah.z)));   // 0.5 = borde de la celda
    res = mix(res, mix(base, kal, clamp(a, 0.0, 1.0) * edge), u_geoKal);
  }
  return res;
}

vec3 geometry(vec3 base, vec2 q) { return geometryEn(base, q, vec4(0.0, 0.0, 0.0, -1.0), vec4(0.0), 0); }

// ADR 0009: dentro de los planos el patrón sale del pase, leído en el punto ya desplazado por el
// drifting; fuera, Geometry como sin pase. En el borde se mezclan por el peso del pase.
// ADR 0011: con el pase de posición, gana sobre el UV; se lee también en el punto desplazado y fuera
// de su cobertura no hay Geometry (sin rama que salga antes: las derivadas del patrón siguen valiendo).
vec3 geoConPase(vec3 base, vec2 q) {
  if (u_posOn > 0.0) {
    vec4 ps = textureLod(u_pos, muv(q), 0.0);
    vec4 pn = textureLod(u_posN, muv(q), 0.0);
    return mix(base, geometryEn(base, q, ps, pn, 2), ps.w);
  }
  vec3 g = geometry(base, q);
  if (u_paseOn > 0.0) {
    vec4 ps = textureLod(u_pase, muv(q), 0.0);
    g = mix(g, geometryEn(base, q, ps, vec4(0.0), 1), ps.z);
  }
  return g;
}

// Capa de Geometry (ADR 0003): Geometry no es una capa encima (el velo tiñe la imagen y la fusión
// la ilumina), así que la capa se despeja contra el fondo conocido b = el mismo cuadro sin Geometry.
// Se busca el alfa más chico tal que alfa * C + (1 - alfa) * b = o con C dentro de [0, 1]: fuera de
// Geometry o = b y el alfa es 0, así el recorte a lo visible (superficie, pase) sale solo. El alfa
// se redondea hacia arriba a 1/255 para que C no se salga al guardarlo en 8 bits.
vec4 capaSobre(vec3 b, vec3 o) {
  vec3 d = o - b;
  vec3 hace = mix(-d / max(b, 1e-6), d / max(1.0 - b, 1e-6), step(0.0, d));
  float al = clamp(max(hace.r, max(hace.g, hace.b)), 0.0, 1.0);
  if (al < 0.5 / 255.0) return vec4(0.0);
  al = min(1.0, ceil(al * 255.0 - 0.01) / 255.0);
  return vec4(clamp(b + d / al, 0.0, 1.0), al);
}

// Color shifting (ADR 0010): gira el tono en Oklab y después reescala el RGB lineal para que la luminancia Y
// quede igual (la L de Oklab sola dejaba moverse la Y hasta ~1 %). La fase sale de un ruido suave fijo sobre la imagen (muv: la misma
// textura en espejo), así cada zona grande oscila con su propio retraso.
vec3 csLin(vec3 c) { c = max(c, 0.0); return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 csSrgb(vec3 c) { c = max(c, 0.0); return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
vec3 colorShift(vec3 c, vec2 q, float t) {
  vec2 p = (muv(q) - 0.5) * vec2(u_aspect, 1.0);
  float n = u_csZones > 0.0 ? noised(p * u_csZones + vec2(17.3, 41.9), 0.0).x : 0.0;   // ~±0,5 entre zonas
  float w = u_csPeriod > 0.0 ? 6.2831853 * t / u_csPeriod : 1.5707963;
  float h = radians(u_csAmt) * sin(w + 6.2831853 * u_csPhase * 2.0 * n);
  vec3 l0 = csLin(c);
  vec3 lms = pow(l0 * mat3(0.4122214708, 0.5363325363, 0.0514459929,
                                0.2119034982, 0.6806995451, 0.1073969566,
                                0.0883024619, 0.2817188376, 0.6299787005), vec3(1.0 / 3.0));
  vec3 lab = lms * mat3(0.2104542553, 0.7936177850, -0.0040720468,
                        1.9779984951, -2.4285922050, 0.4505937099,
                        0.0259040371, 0.7827717662, -0.8086757660);
  float ch = cos(h), sh = sin(h);
  lab.yz = vec2(ch * lab.y - sh * lab.z, sh * lab.y + ch * lab.z);
  lms = lab * mat3(1.0, 0.3963377774, 0.2158037573,
                   1.0, -0.1055613458, -0.0638541728,
                   1.0, -0.0894841775, -1.2914855480);
  vec3 lin = (lms * lms * lms) * mat3(4.0767416621, -3.3077115913, 0.2309699292,
                                      -1.2684380046, 2.6097574011, -0.3413193965,
                                      -0.0041960863, -0.7034186147, 1.7076147010);
  lin = clamp(lin, 0.0, 1.0);
  const vec3 CS_Y = vec3(0.2126, 0.7152, 0.0722);
  lin *= dot(l0, CS_Y) / max(dot(lin, CS_Y), 1e-6);
  return csSrgb(clamp(lin, 0.0, 1.0));
}

void main() {
  if (u_view == 1) { outColor = vec4(vec3(depthAt(v_uv, 0.0)), 1.0); return; }

  vec2 A = vec2(u_aspect, 1.0);          // espacio isotrópico: alto de la imagen = 1
  vec2 p = v_uv * A;
  float F = u_fix, k = u_depthAmt, t = u_time;

  // 1. Respiración: cada capa de profundidad se hincha con su propio campo y ritmo.
  //    d1 = desplazamiento del plano más cercano, d0 = del más lejano.
  vec2 bNear = noised(p * 1.5, t * 0.20).yz * sin(t * 0.9);
  vec2 bFar  = noised(p * 3.2 + 31.7, t * 0.27 + 4.0).yz * sin(t * 1.25 + 2.0) * 0.5;
  vec2 sway  = vec2(sin(t * 0.37), 0.55 * sin(t * 0.29 + 1.3)) * u_parallax * k;  // vaivén de cámara
  vec2 d1 = (bNear * u_breath * mix(1.0, 1.3, k) + sway * 0.5) * F;
  vec2 d0 = (mix(bNear, bFar, k) * u_breath - sway * 0.5) * F;
  //    Melting (ADR 0010): la ola se suma a las capas cercana y lejana; la oclusión la reparte.
  if (u_mlAmt > 0.0) {
    vec2 m0, m1;
    meltField(p, t, m0, m1);
    d0 += m0;
    d1 += m1;
  }

  // 2. Oclusión: se recorre de cerca a lejos y gana la primera capa cuya profundidad
  //    real coincide con la supuesta (lo cercano tapa a lo lejano).
  vec2 uv0 = v_uv + d0 / A, uv1 = v_uv + d1 / A;
  //    Con menos de 2 pasos se usa la profundidad del propio píxel (sin oclusión).
  float hit = u_steps < 2 ? depthAt(v_uv, u_dfine) : 0.0, prevLay = 1.0, prevGap = 0.0;
  for (int i = 0; i < u_steps && u_steps > 1; i++) {
    float lay = 1.0 - float(i) / float(u_steps - 1);
    float gap = lay - depthAt(mix(uv0, uv1, lay), u_dfine);
    if (gap <= 0.0) {
      hit = i == 0 ? 1.0 : mix(prevLay, lay, prevGap / max(prevGap - gap, 1e-5));
      break;
    }
    prevLay = lay; prevGap = gap;
  }
  vec2 s = mix(uv0, uv1, hit);
  //    Flowing (ADR 0010): la escala chica, en el punto ya movido por el Melting.
  if (u_flAmt > 0.0) s += flowingAt(s, t) / A;

  // 3. Campo de flujo en el punto de origen
  float Ds;
  vec2 v0 = flow(s, Ds);

  // 4. Flujo de doble fase en bucle continuo
  float cyc = t * u_speed;
  float phA = fract(cyc), phB = fract(cyc + 0.5);
  vec2 oA = trace(s, v0, phA - 0.5), oB = trace(s, v0, phB - 0.5);
  //    no arrastrar píxeles a través de un salto de profundidad (silueta de otro objeto)
  oA *= 1.0 - k * smoothstep(0.04, 0.12, abs(depthAt(s + oA, u_dfine) - Ds));
  oB *= 1.0 - k * smoothstep(0.04, 0.12, abs(depthAt(s + oB, u_dfine) - Ds));

  vec2 dx = dFdx(v_uv), dy = dFdy(v_uv);
  vec3 colA = textureGrad(u_tex, muv(s + oA), dx, dy).rgb;
  vec3 colB = textureGrad(u_tex, muv(s + oB), dx, dy).rgb;
  // 5. Efectos texturales antes del drifting (ADR 0005): Geometry se pinta sobre cada fase en su
  //    coordenada de origen, antes de mezclarlas. El patrón queda en la textura y el drifting lo
  //    arrastra y lo deforma igual que a la foto.
  vec3 sinA = colA, sinB = colB;
  if (u_geoAmt > 0.0) {
    colA = geoConPase(colA, s + oA);
    colB = geoConPase(colB, s + oB);
  }
  //    Color shifting (ADR 0010): después de Geometry, porque también lo tiñe (orden de ADR 0005: Geometry,
  //    colores, color shifting). Al fondo de la capa se le aplica igual, así la capa sigue siendo solo Geometry.
  if (u_csAmt > 0.0) {
    colA = colorShift(colA, s + oA, t);
    colB = colorShift(colB, s + oB, t);
    if (u_capa == 1) {
      sinA = colorShift(sinA, s + oA, t);
      sinB = colorShift(sinB, s + oB, t);
    }
  }
  float wA = 0.5 - 0.5 * cos(phA * 6.2831853);
  vec3 col = mix(colB, colA, wA);
  // Capa de Geometry: la misma mezcla de fases con y sin Geometry, así la capa sale ya deformada
  // por el drifting. Con el pase de posición (ADR 0011), su cobertura entra en geoConPase como el
  // peso del pase UV y la capa la hereda sin tocar esto.
  if (u_capa == 1) {
    outColor = capaSobre(clamp(mix(sinB, sinA, wA), 0.0, 1.0), clamp(col, 0.0, 1.0));
    return;
  }
  outColor = vec4(col, 1.0);
}
