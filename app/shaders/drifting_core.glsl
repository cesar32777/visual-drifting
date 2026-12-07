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
// Color replacement (wiki: Color replacement / Color tinting / Color depression): la luz del cuadro se
// lleva a una paleta falsa de 5 colores y se mezcla con la imagen; cambio grande y sostenido, no una
// oscilación como Color shifting. Va después de Color shifting y tiñe también los patrones. u_crAmt = 0 lo apaga.
uniform float u_crAmt;       // intensidad: 0 = imagen, 1 = toda la paleta
uniform float u_crPal;       // paleta: 0 falsa (josie 28:06), 1 neón verde (tom 2:02), 2 rojo, 3 lila, 4 gris (depresión)
uniform float u_crKeep;      // conservar luz: 0 = la luz de la paleta, 1 = la luminancia original
uniform float u_crCycles;    // ciclos: veces que se recorre la paleta de lo oscuro a lo claro (ida y vuelta)
uniform float u_crCover;     // cobertura: fracción del cuadro teñida, por zonas grandes (1 = todo)
uniform float u_crEpisode;   // duración del episodio, s (±20 % al azar)
uniform float u_crCalm;      // calma entre episodios, s (0 = siempre activo)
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
// Visual acuity suppression (bloque de lente, ADR 0005): todo el cuadro pierde nitidez, por episodios.
// u_vaAmt = 0 lo apaga.
uniform float u_vaAmt;       // radio del desenfoque en el máximo del episodio, en % del alto
uniform float u_vaEpisode;   // duración del episodio, s (±20 % al azar)
uniform float u_vaCalm;      // calma entre episodios, s (0 = siempre activo)
// Diffraction (bloque de lente, ADR 0005): espectros de color en lo más brillante. u_dfAmt = 0 lo apaga.
uniform float u_dfAmt;       // fuerza del color
uniform float u_dfWidth;     // ancho del espectro alrededor de lo brillante, en % del alto
uniform float u_dfThresh;    // brillo (parte blanca del color, min(r,g,b)) desde el que algo cuenta como luz (0..1)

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

// ---------- Visual acuity suppression y Diffraction (bloque de lente, ADR 0005) ----------
// Cuánto más grande que un píxel ve Geometry su huella: 1 = nítido. Lo fija main() antes de Geometry
// con el radio del desenfoque, así el patrón pierde sus capas finas a la par que la imagen.
float g_vaM = 1.0;
// Altura de lo que pinta la última llamada de Geometry y del eco (0..1): el relieve de VAE la repuja (T88).
float g_geoH = 0.0, g_strH = 0.0;

// Envolvente de los episodios de Visual acuity suppression: la misma forma que la del Flowing, con su
// propio azar.
float vaEnvelope(float t) {
  if (u_vaEpisode <= 0.0 || u_vaCalm <= 0.0) return 1.0;
  float S = u_vaEpisode + u_vaCalm;
  float i = floor(t / S), tau = t - i * S;
  float E = min(u_vaEpisode * (0.8 + 0.4 * hash(vec2(i, 13.0))), S);
  float s = sin(3.1415927 * clamp(tau / E, 0.0, 1.0));
  return tau < E ? s * s : 0.0;
}

// Lente fuera de foco: disco de 12 muestras (espiral de Vogel) de radio R píxeles de pantalla, cada una
// leída en el mipmap de la separación entre muestras, así no quedan huecos ni bloques del mipmap.
vec3 vaTex(vec2 uv, vec2 dx, vec2 dy, float R) {
  float sc = max(1.0, 0.6 * R);
  vec3 acc = vec3(0.0);
  for (int i = 0; i < 12; i++) {
    float r = R * sqrt((float(i) + 0.5) / 12.0), a = float(i) * 2.3999632;
    vec2 o = r * vec2(cos(a), sin(a));
    acc += textureGrad(u_tex, muv(uv + o.x * dx + o.y * dy), dx * sc, dy * sc).rgb;
  }
  return acc / 12.0;
}

// Diffraction en uv: un halo con el espectro alrededor de lo brillante. Lo brillante se mide con la parte
// blanca del color, min(r,g,b): una luz (un farol, el cielo) es casi blanca y un muro al sol no, aunque
// tengan la misma luminancia. Se mira desenfocado a dos escalas, cada una en un mipmap con un disco
// circular (13 lecturas, casi gaussiano, así el halo sale redondo y sin esquinas): sigma de ~1/1,1 del ancho
// pedido y la mitad. El umbral de cada escala es fijo y algo más bajo en la gruesa, porque promediar diluye
// las luces chicas; bajarlo hacia el propio píxel (T64b) teñía los bordes de todo lo oscuro. El cociente de las dos escalas
// da el tono (violeta pegado a lo brillante, un orden de espectro hacia afuera) sin depender de cuán
// fuerte es lo brillante. Solo se tiñe donde lo de alrededor es más brillante que el propio píxel: el
// interior parejo de una zona brillante y lo oscuro lejos de ella quedan sin color. 27 lecturas por fase.
// Devuelve rgb = croma del espectro (sin luminancia) y a = cuánto se suma.
vec3 dfSpectrum(float f) {   // f = 0 violeta ... 1 rojo
  return clamp(abs(fract(0.75 * (1.0 - f) + vec3(1.0, 0.6666667, 0.3333333)) * 6.0 - 3.0) - 1.0, 0.0, 1.0);
}
float dfLum(vec3 c) { return min(c.r, min(c.g, c.b)); }   // brillo de luz: la parte blanca del color
float dfTap(vec2 p, float fl, float tL, float k) {   // brillo sobre el umbral tL en una lectura del mipmap
  return clamp((dfLum(textureLod(u_tex, muv(p), fl).rgb) - tL) * k, 0.0, 1.0);
}
// Desenfoque redondo del mipmap L: el centro y 12 lecturas en un círculo de 1 texel, girado a0, con peso casi
// gaussiano (13 lecturas, sigma ~0,8·2^L px). La B-spline separable dejaba el halo de una luz chica cuadrado;
// el hexágono de 0,75 texeles (T64d) lo dejaba angosto y granulado alrededor de un farol (T64e).
float dfMask(vec2 uv, int L, float tL, float a0) {
  vec2 e = exp2(float(L)) * u_texel;
  float fl = float(L), k = 1.0 / (0.5 - 0.5 * tL), ring = 0.0;
  for (int i = 0; i < 12; i++) {
    float a = a0 + 0.5235988 * float(i);
    ring += dfTap(uv + e * vec2(cos(a), sin(a)), fl, tL, k);
  }
  return (dfTap(uv, fl, tL, k) + 0.3 * ring) / 4.6;
}
vec4 dfColor(vec2 uv) {
  float wpx = 0.01 * u_dfWidth / u_texel.y;              // ancho en píxeles de la imagen
  float th = min(u_dfThresh, 0.95);
  float lc = dfLum(textureLod(u_tex, muv(uv), 0.0).rgb), c0 = smoothstep(th, 1.0, lc);
  int Lmax = int(log2(1.0 / max(u_texel.x, u_texel.y)));
  // sigma del mipmap L con B-spline = 0,645·2^L px: la gruesa ~ancho/1,1, la fina la mitad
  int L2 = clamp(int(floor(log2(wpx / 1.42) + 1.5)), 1, Lmax), L1 = L2 - 1;
  // umbral fijo por escala, un poco más bajo en la gruesa: promediar diluye las luces chicas (un farol de
  // ~1 ancho de lado queda en ~0,88 de su brillo en el mip grueso) y así siguen pasando
  float t1 = 0.92 * th, t2 = 0.88 * th;
  float M1 = dfMask(uv, L1, t1, 0.2617994), M2 = dfMask(uv, L2, t2, 0.0);
  // M1/M2 es 1 pegado a lo brillante y baja con la distancia, igual si lo brillante es fuerte o apenas pasa el
  // umbral (los dos desenfoques escalan con su fuerza): de ahí sale el tono, y el halo se apaga donde se acaba
  float rr = clamp(M1 / max(M2, 1e-3), 0.0, 4.0), r = min(rr, 1.0);   // rr > 1: pegado a lo brillante
  // solo donde lo de alrededor es más brillante que el propio píxel (con el mismo umbral que M2): una zona
  // pareja no se tiñe; si el píxel ya pasa el umbral, la diferencia pedida crece, así el grano de un cielo
  // apenas sobre el umbral no salpica. rr > 1 apaga el peso solo en el lado brillante (alrededor de una luz chica es normal).
  // Un farol que apenas pasa el umbral deja M2 en ~0,01-0,02: el halo llega a pleno desde M2 = 0,006 (T64e; con 0,03 quedaba tenue).
  float own2 = clamp((lc - t2) / (0.5 - 0.5 * t2), 0.0, 1.0), own = clamp((lc - th) / (0.5 - 0.5 * th), 0.0, 1.0);
  float w = smoothstep(0.0, 0.5, r) * (1.0 - smoothstep(1.0, 1.4, rr) * smoothstep(0.0, 0.3, own)) * (1.0 - smoothstep(2.0, 3.5, rr)) * (1.0 - 0.5 * c0) * smoothstep(0.15 * own2, 0.006 + 0.4 * own2, M2 - own2);
  // un orden en todo el halo (q de 0 a 2): con dos hasta rr = 1 (T64d) el tono daba 3 vueltas en los ~3 px del borde de un farol y se veía granulado
  float q = rr <= 1.0 ? rr * rr : 1.0 + 0.5 * log2(rr);
  vec3 sp = dfSpectrum(fract(2.0 - 0.5 * q));
  return vec4(sp - luma(sp), clamp(1.6 * u_dfAmt * w, 0.0, 1.0));   // dfAmt 0,6 ya llega al croma pleno
}
// Suma el croma del espectro sin tocar la luminancia. En lo brillante el croma no se achica: si el espectro
// va contra el croma propio (un blanco cálido y el violeta), el resultado se estira hasta el largo del
// croma de antes (hasta 3 veces), así su saturación no baja y el tono sigue siendo el del espectro.
vec3 dfAplica(vec3 c, vec4 d) {
  float y = luma(c);
  vec3 co = c - y, cn = co + d.a * d.rgb;
  float k = clamp(length(co) / max(length(cn), 1e-4), 1.0, 3.0);
  return y + cn * mix(1.0, k, smoothstep(u_dfThresh - 0.15, u_dfThresh, dfLum(c)));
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
  cpp *= g_vaM;   // Visual acuity suppression: la huella crece con el desenfoque y se van las capas finas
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
// Reparto triplanar entre planos desde la normal n (x = cara lateral zy, y = suelo xz, z = cara de
// frente xy), con poca zona mezclada. Lo comparten Geometry y Environmental patterning.
vec3 geoPesos(vec3 n) {
  vec3 w = max(abs(n) - 0.3, 0.0);
  w *= w;
  return w / max(w.x + w.y + w.z, 1e-6);
}
// Sin pase: tangentes de la superficie reconstruida desde una profundidad más suave aún (su producto
// vectorial da la normal). Lo comparten Geometry y Environmental patterning.
void geoTangentes(vec2 q, out vec3 dPx, out vec3 dPy) {
  float lodN = u_dfine + 3.0;
  vec2 e = u_dtexel * exp2(lodN);
  vec2 ex = vec2(e.x, 0.0), ey = vec2(0.0, e.y);
  dPx = geoPos(q + ex, depthAt(q + ex, lodN)) - geoPos(q - ex, depthAt(q - ex, lodN));
  dPy = geoPos(q + ey, depthAt(q + ey, lodN)) - geoPos(q - ey, depthAt(q - ey, lodN));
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
    wP = geoPesos(pn.xyz);                          // el mismo reparto entre planos que el escorzo
    pc =an.y >= max(an.x, an.z) ? ps.xz : (an.x >= an.z ? ps.zy : ps.xy);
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
      // de frente sin pase no se apaga ninguna capa (cpp = 0), salvo con Visual acuity suppression
      fh = geoBands(p0, t, D * k * 1.5, length(fwidth(p0)) * (plano ? 1.0 : g_vaM - 1.0));
    } else {
      // Escorzo: el punto se reconstruye en 3D desde la profundidad y las bandas se tienden sobre
      // el plano al que más se parece su superficie (proyección triplanar): suelo (xz), cara de
      // frente (xy) o cara lateral (zy). Así el suelo se aleja y el patrón se encoge con él.
      // Valores intermedios llevan las coordenadas de cada plano desde las de frente (p0) hacia las
      // tendidas: con poco escorzo todos los planos dibujan casi el mismo patrón y no se ve doble.
      vec3 dPx, dPy;                                        // normal de una profundidad más suave aún
      geoTangentes(q, dPx, dPy);
      vec3 w = geoPesos(normalize(cross(dPx, dPy)));        // reparto entre planos, con poca zona mezclada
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
    px *= g_vaM;                                            // Visual acuity suppression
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
  if (g_vaM > 1.0) {                                      // Visual acuity suppression: borde de banda desenfocado
    float vaW = fwidth(f) * (g_vaM - 1.0);
    line = smoothstep(0.05 - vaW, 0.45 + vaW, f);
  }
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
    float vl = log2(g_vaM);                                 // Visual acuity suppression: la máscara se desenfoca
    float rough = abs(depthAt(q, u_dfine + vl) - depthAt(q, u_dfine + 3.0 + vl));
    surf = (1.0 - smoothstep(0.02, 0.07, rough)) * smoothstep(0.04, 0.30, vl > 0.0 ? depthAt(q, u_dfine + 2.0 + vl) : D);
  }
  if (u_geoHex > 0.0) {
    // Juntas: la tesela se queda dentro de cada pieza de la textura. Una junta de ladrillo o una
    // grieta es una línea fina cuya luminancia se aparta de su promedio local; ahí no hay patrón.
    float jl = max(u_lod - 1.5, 0.0);
    float joint = abs(luma(textureLod(u_tex, muv(q), jl).rgb) - luma(textureLod(u_tex, muv(q), jl + 2.0).rgb));
    surf *= 1.0 - u_geoHex * smoothstep(0.05, 0.12, joint);
  }
  float a = u_geoAmt * mix(1.0, pulse, u_geoPulse) * mix(1.0, surf, u_geoSurf);
  // altura para el relieve de VAE (T88): casi lineal en f; con line (borde neto) el relieve parpadeaba (T88: 0,51 contra 0,34)
  g_geoH = clamp(a * smoothstep(-1.0, 1.2, f), 0.0, 1.0);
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
    vec3 kal = textureGrad(u_tex, muv(qs), dFdx(v_uv) * g_vaM, dFdy(v_uv) * g_vaM).rgb;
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
    vec3 g = geometryEn(base, q, ps, pn, 2);
    g_geoH *= ps.w;
    return mix(base, g, ps.w);
  }
  vec3 g = geometry(base, q);
  if (u_paseOn > 0.0) {
    float h0 = g_geoH;
    vec4 ps = textureLod(u_pase, muv(q), 0.0);
    g = mix(g, geometryEn(base, q, ps, vec4(0.0), 1), ps.z);
    g_geoH = mix(h0, g_geoH, ps.z);
  }
  return g;
}

// ---------- Environmental patterning ----------
// La textura del propio material reorganizada en motivos: arcos concéntricos estriados, hileras de
// puntos, festones de encaje y signos. No pinta color: solo sube y baja la luminancia de la imagen
// (una ganancia por píxel, así el tono no cambia) y la agrisa un poco bajo el motivo. Queda fijo en la
// superficie: se dibuja en las coordenadas de superficie de Geometry (pase de posición, ADR 0011; sin
// pase, el punto 3D de la profundidad) y no se anima; solo aparece y desaparece entero.
uniform float u_epAmt;       // intensidad (0 lo apaga por completo)
uniform float u_epScale;     // densidad: celdas de motivos por alto de imagen
uniform float u_epGrain;     // 0 = grabado liso; 1 = el motivo se arma con el grano del material
uniform float u_epGray;      // cuánto se agrisa la superficie bajo el motivo
uniform float u_epEpisode;   // duración de cada aparición, s
uniform float u_epCalm;      // calma entre apariciones, s (0 = siempre visible)

const float EP_TAU = 6.2831853;
// Grabado liso: cuánto aclara u oscurece el motivo (fracción de la luminancia) con intensidad 1. Grano: el
// desvío de cada píxel respecto de su promedio local se reparte según el motivo, amplificado EP_GRANO.
const float EP_BASE = 0.34, EP_GRANO = 4.0;
// Hasta la distancia de referencia (la mediana del cuadro 0 con pase; sin pase, la de geoPos) el motivo va
// a su tamaño; más lejos crece una octava por cada doble de distancia, hasta EP_LOD_MAX octavas.
const float EP_LOD_MAX = 5.0;
// Capas de motivos que se cruzan: cada una con su giro, su tamaño y su trozo del dibujo.
const mat2 EP_R1 = mat2(-0.416, 0.909, -0.909, -0.416), EP_R2 = mat2(-0.575, -0.818, 0.818, -0.575);

// Una componente de periodo T (en celdas) vista con una huella f por píxel en su dirección: se apaga
// hacia su promedio antes de que el periodo baje de ~2,5 px, en vez de hacer moaré.
float epFade(float f, float T) { return 1.0 - smoothstep(0.20, 0.42, f / T); }

// Línea grabada: dist = distancia a su eje y hwMax = su medio ancho, en anchos de banda; px = un píxel
// en esa unidad. De cerca la línea no engorda con el motivo: baja hasta 0,3 del ancho + ~1 px.
float epLinea(float dist, float hwMax, float px) {
  float hw = min(hwMax, 0.3 * hwMax + 1.2 * px);
  return 1.0 - smoothstep(0.10 * hw, 1.90 * hw, dist);
}

float epSeg(vec2 p, vec2 a, vec2 b) {
  vec2 pa = p - a, ba = b - a;
  return length(pa - ba * clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0));
}

// Una capa de motivos en la coordenada de superficie c (1 = una celda; ningún motivo pasa de media
// celda de radio, así bastan las 4 celdas vecinas). Centros movidos por hash, sin espejos ni periodo:
// cada celda lleva un abanico (un sector de anillos con radios, eje, abertura y achatado al azar) partido
// en bandas concéntricas. El radio ondula con un ruido propio de cada motivo y las bandas no miden todas
// lo mismo, así ningún arco es un círculo ni se repite. Cada banda lleva un lavado (un tono más claro o
// más oscuro, translúcido) y elige por hash su relleno: estrías, hileras de puntos al tresbolillo, festón
// de encaje, signos de trazos o nada. nt = ruido del trazo (±0,5): engorda y adelgaza las líneas, cambia
// el tamaño de los puntos y corta el dibujo a trechos. Donde dos abanicos de la misma capa se cruzan, uno
// tapa al otro como una escama; las capas entre sí no se tapan (ver epJunta). dcx, dcy = derivadas de c
// en pantalla (cada componente se apaga con la huella en su propia dirección). seed cambia los motivos.
// Devuelve la tinta con signo: < 0 oscurece, > 0 aclara, 0 = sin motivo.
float epMotivos(vec2 c, vec2 dcx, vec2 dcy, float seed, float nt, float bs) {
  vec2 ib = floor(c - 0.5), fb = c - ib;
  vec2 sd = vec2(131.0, 57.0) * seed;
  float num = 0.0, den = 0.0, cov = 0.0;
  float gr = clamp(0.5 + nt, 0.0, 1.0);                     // grosor del trazo en este punto
  for (int j = 0; j <= 1; j++) {
    for (int i = 0; i <= 1; i++) {
      vec2 g = vec2(float(i), float(j));
      vec2 id = ib + g + sd;
      vec2 d = fb - g - vec2(hash(id), hash(id + vec2(31.0, 17.0)));
      if (dot(d, d) >= 0.25) continue;                      // ningún motivo pasa de media celda de radio
      float h2 = hash(id + vec2(59.0, 83.0)), h3 = hash(id + vec2(101.0, 43.0));
      // achatado: el motivo se comprime hasta 1/1,3 en una dirección al azar (arcos de elipse)
      float aq = EP_TAU * fract(h2 * 91.3), eq = 0.3 * fract(h3 * 47.9);
      vec2 nq = vec2(cos(aq), sin(aq));
      d += eq * nq * dot(nq, d);
      vec2 ex = dcx + eq * nq * dot(nq, dcx), ey = dcy + eq * nq * dot(nq, dcy);
      float rr = length(d);
      // orgánico: el radio ondula (±8 %) con un ruido propio del motivo
      float r = rr * (1.0 + 0.12 * noised(d * 3.3 + 37.0 * vec2(h2, h3), 0.0).x);
      float r1 = mix(0.36, 0.44, h2);
      float bw = bs * mix(0.020, 0.040, fract(h2 * 17.3));
      float nb = floor(r1 * mix(0.72, 0.97, fract(h3 * 29.1)) / bw);
      float r0 = r1 - nb * bw;
      if (r <= r0 || r >= r1) continue;
      float ax = EP_TAU * fract(h3 * 71.7);
      vec2 dir = vec2(cos(ax), sin(ax));                    // eje del sector
      vec2 rh = d / rr, th = vec2(-rh.y, rh.x);
      float ca = dot(rh, dir);
      float semi = mix(2.0, 3.6, fract(h2 * 53.9));
      float cs = semi > 3.0 ? -2.0 : cos(semi);             // abertura de más de ~170°: el anillo entero
      float w = smoothstep(cs - 0.12, cs + 0.12, ca);       // el sector se desvanece hacia sus lados
      if (w <= 0.0) continue;
      w *= smoothstep(0.0, 0.5 * bw, min(r - r0, r1 - r));  // y hacia sus bordes de dentro y de fuera

      // bandas de ancho desigual: la coordenada radial se estira y se encoge (±40 %)
      float rho = (r - r0) / bw;
      rho += 0.20 * sin(2.0 * rho + EP_TAU * h3) - 0.20 * sin(EP_TAU * h3);
      float b = clamp(floor(rho), 0.0, nb - 1.0);
      float be = rho - b, bc = clamp(be, 0.0, 1.0);         // 0..1 a lo ancho de la banda
      float fr = 1.4 * length(vec2(dot(ex, rh), dot(ey, rh)));    // huella a lo ancho de la banda
      float ft = 1.4 * length(vec2(dot(ex, th), dot(ey, th)));    // huella a lo largo del arco
      float fm = max(fr, ft);
      float hb = hash(id + vec2(7.0 * b + 3.0, 13.0 * b + 5.0));
      float px = fr / bw;                                   // un píxel, en anchos de banda
      bool claro = fract(h2 * 23.1) < 0.65;                 // 2 de cada 3 motivos van en claro sobre el material
      float pol = claro ? 1.0 : -1.0;
      // el trazo se corta a trechos
      float corte = smoothstep(-0.34, -0.10, nt + 0.30 * (hb - 0.5));
      // lavado de la banda y su borde: una línea fina
      float fb1 = epFade(fr, bw);
      float lav = 0.45 * (fract(hb * 61.7) - 0.45) * fb1;
      float m = pol * epLinea(min(abs(be), abs(be - 1.0)), 0.07 + 0.09 * gr, px) * epFade(fr, 0.4 * bw);
      if (hb < 0.20) {
        // estrías: líneas concéntricas dentro de la banda (los bordes son dos de ellas)
        float ns = 2.0 + floor(3.0 * fract(hb * 37.7));
        float qs = be * ns;
        m = pol * epLinea(abs(qs - floor(qs + 0.5)) / ns, (0.14 + 0.14 * gr) / ns, px) * epFade(fr, bw / ns);
      } else if (hb < 0.86) {
        float phi = atan(dot(rh, vec2(-dir.y, dir.x)), ca); // ángulo desde el eje del sector
        float rm = r0 + (b + 0.5) * bw;
        float u = phi * max(floor(EP_TAU * rm / bw + 0.5), 1.0) / EP_TAU;   // celdas casi cuadradas; cierran la vuelta
        if (hb < 0.66) {
          // una, dos o tres hileras de puntos al tresbolillo, de tamaño desigual
          float k = hb < 0.36 ? 1.0 : (hb < 0.53 ? 2.0 : 3.0);
          float fila = floor(bc * k);
          float rd = 0.15 + 0.20 * gr;
          m += (1.0 - smoothstep(0.5 * rd, rd, length(fract(vec2(u * k + 0.5 * fila, bc * k)) - 0.5))) * epFade(fm, 0.6 * bw / k);
          if (claro) lav -= 0.08 * fb1;                     // puntos claros sobre la banda un poco más oscura
        } else if (hb < 0.78) {
          // festón de encaje: arquitos apoyados en el borde interior, con un punto dentro
          float arc = 0.12 + 0.70 * abs(sin(3.1415927 * u));
          float fe = epFade(fm, 0.35 * bw);
          m += pol * (1.0 - smoothstep(0.04, 0.10, abs(bc - arc))) * fe;
          m += (1.0 - smoothstep(0.08, 0.16, length(vec2(fract(u) - 0.5, bc - 0.36)))) * fe;
        } else {
          // signos: un trazo por celda del arco, armado con los bits de su hash
          float ci = floor(u);
          vec2 gq = vec2(u - ci, bc);
          float hg = hash(id + vec2(5.0 * ci + 211.0, 11.0 * b + 97.0));
          float xs = hg < 0.5 ? 0.28 : 0.72, xo = 1.0 - xs;
          float ds = epSeg(gq, vec2(xs, 0.22), vec2(xs, 0.80));
          if (fract(hg * 2.0) < 0.5) ds = min(ds, epSeg(gq, vec2(xs, 0.80), vec2(xo, 0.80)));
          if (fract(hg * 4.0) < 0.5) ds = min(ds, epSeg(gq, vec2(xs, 0.52), vec2(xo, fract(hg * 8.0) < 0.5 ? 0.52 : 0.68)));
          if (fract(hg * 16.0) < 0.5) ds = min(ds, epSeg(gq, vec2(xs, 0.22), vec2(xo, 0.40)));
          if (fract(hg * 32.0) < 0.4) ds = min(ds, length(gq - vec2(xo, 0.24)) - 0.03);
          if (fract(hg * 64.0) > 0.15) m += pol * (1.0 - smoothstep(0.04, 0.08, ds)) * epFade(fm, 0.3 * bw);
        }
      }
      m = m * corte + lav;
      float e = w * exp2(24.0 * fract(h3 * 7.7));           // prioridad de la escama
      num += e * m;
      den += e;
      cov = max(cov, w);
    }
  }
  return cov * num / max(den, 1e-9);
}

// Zarcillos: cintas anchas y translúcidas que siguen líneas de flujo curvas. Las líneas de flujo del
// rotacional de un ruido son sus curvas de nivel: cada cinta es una franja entre dos niveles (su ancho
// cambia con la pendiente del ruido), estriada a lo largo, que se afina hasta cerrarse donde am baja.
// p = coordenada ya en el campo de ruido; px, py = sus derivadas en pantalla; am = cuánto queda de la
// cinta en este punto (0..1); va = cuánta veta lleva el campo fuera de las cintas (0..1): las mismas
// curvas de nivel, más juntas, finas y tenues; sd cambia las cintas.
float epCinta(vec2 p, vec2 px, vec2 py, float am, float va, vec2 sd) {
  vec3 n = noised(p, 0.0);
  float t = 5.0 * n.x + 16.0;
  float il = floor(t), f = t - il;
  float hl = hash(vec2(il, 5.0) + sd);
  float ft = 5.0 * length(vec2(dot(n.yz, px), dot(n.yz, py)));   // huella de un píxel, en niveles
  // vetas: curvas de nivel finas y tenues entre las cintas, como la veta de la madera
  float tv = 6.0 * t;
  float veta = 0.32 * va * epLinea(abs(tv - floor(tv + 0.5)), 0.14, 6.0 * ft) * epFade(6.0 * ft, 1.0);
  if (hl > 0.62 || am <= 0.0) return veta;
  float an = mix(0.25, 0.60, fract(hl * 13.7)) * am;        // ancho de la cinta, en niveles
  float q = (f - 0.5) / an;                                 // -0,5..0,5 a lo ancho
  float dentro = (1.0 - smoothstep(0.38, 0.5, abs(q))) * epFade(ft, an);
  if (dentro <= 0.0) return veta;
  float ns = 3.0 + floor(4.0 * fract(hl * 37.7));           // estrías a lo largo
  float qs = q * ns;
  float lin = epLinea(abs(qs - floor(qs + 0.5)) / ns, 0.22 / ns, ft / an) * epFade(ft, an / ns);
  return (1.0 - dentro) * veta + (fract(hl * 7.3) < 0.7 ? 1.0 : -1.0) * dentro * (0.22 + 0.60 * lin);
}

// Las capas se suman y la suma se satura con suavidad: donde se cruzan se ven las dos, ninguna tapa a otra.
float epJunta(vec4 L) {
  float S = L.x + L.y + L.z + L.w;
  return clamp(S * inversesqrt(1.0 + 0.5 * S * S), -1.0, 1.0);
}

// Las capas de un plano, sin juntar: xyz = tres capas de motivos (tamaño ×1, ×1,6 y ×2,5, cada una con
// su giro) y w = las cintas (dos campos que se cruzan). u = coordenada del plano sin girar; ux, uy = sus
// derivadas en pantalla.
// kf = octava de tamaño del punto (ver envPattern): el motivo crece 2^k, y entre dos octavas vecinas se
// funden los dos dibujos en un tramo corto. Como kf sale del punto del mundo y no de la huella en
// pantalla, la costura entre octavas también queda pegada a la superficie: al acercarse la cámara ningún
// dibujo se cambia por otro. Un ruido lento deforma el dominio (cada capa hacia otro lado) y otro más
// fino hace irregular el trazo; los dos van en la coordenada de superficie, así todo sigue fijo al mundo.
vec4 epPlano(vec2 u, vec2 off, vec2 ux, vec2 uy, float kf, float seed) {
  float k0 = floor(kf), a = smoothstep(0.4, 0.6, kf - k0);
  vec2 sd = vec2(131.0, 57.0) * seed;
  vec4 L = vec4(0.0);
  for (int j = 0; j < 2; j++) {
    float w = j == 0 ? 1.0 - a : a;
    if (w < 1e-3) continue;
    float k = k0 + float(j), S = exp2(-k);
    vec2 c = GEO_ROT * (u * S) + off + 19.0 * k;            // cada octava, otro trozo del dibujo
    vec2 cx = GEO_ROT * (ux * S), cy = GEO_ROT * (uy * S);
    vec3 wv = noised(c * 0.45 + vec2(5.3, 9.1), 0.0);       // ondulación lenta del dominio
    vec3 nt = noised(c * 4.7 + vec2(2.9, 7.7), 0.0);        // irregularidad del trazo
    vec2 dw = 0.16 * wv.yz;
    // Las capas van en bucles con el cuerpo compartido (no tres copias de epMotivos): en ANGLE/D3D11 el
    // shader con cada capa escrita aparte no enlazaba (el HLSL traducido salía demasiado grande para fxc).
    vec4 Lk = vec4(0.0);
    for (int i = 0; i < 3; i++) {
      // capa i: tamaño, giro, hacia dónde la deforma el ruido, trozo del dibujo, ruido del trazo y ancho de banda
      float es = i == 0 ? 0.50 : (i == 1 ? 0.80 : 1.25);
      mat2 R = i == 0 ? mat2(1.0) : (i == 1 ? EP_R1 : EP_R2);
      vec2 dwi = i == 0 ? dw : (i == 1 ? vec2(-dw.y, dw.x) : -dw);
      vec2 oi = i == 0 ? vec2(0.0) : (i == 1 ? vec2(41.0, 13.0) : vec2(-23.0, 67.0));
      float nti = i == 0 ? nt.x : 0.3 * (i == 1 ? nt.y : nt.z);
      float bs = i == 0 ? 1.0 : (i == 1 ? 1.25 : 1.6);
      float m = epMotivos(R * (es * (c + dwi)) + oi, R * (es * cx), R * (es * cy), seed, nti, bs);
      if (i == 0) Lk.x = m; else if (i == 1) Lk.y = m; else Lk.z = m;
    }
    for (int i = 0; i < 2; i++) {
      // dos campos de cintas que se cruzan; solo el primero lleva vetas
      float es = i == 0 ? 0.40 : 0.62;
      mat2 R = i == 0 ? mat2(1.0) : EP_R1;
      vec2 oi = i == 0 ? vec2(8.7, 3.1) : vec2(31.9, 77.3);
      float am = smoothstep(-0.20, 0.15, i == 0 ? wv.x : 0.4 * wv.y);
      float va = i == 0 ? smoothstep(-0.10, 0.20, 0.4 * wv.z) : 0.0;
      Lk.w += epCinta(R * (es * c) + oi, R * (es * cx), R * (es * cy), am, va, sd + 9.0 * float(i));
    }
    L += w * Lk;
  }
  return L;
}

// Superficie del punto q: las mismas coordenadas y el mismo reparto triplanar de Geometry. P sale ya en
// celdas, w = reparto entre planos, surf = cuánto es superficie (fuera de la cobertura del pase, o sin
// pase en los saltos de profundidad y el fondo lejano, no hay motivo) y kf = octava de tamaño.
void epSuperficie(vec2 q, out vec3 P, out vec3 w, out float surf, out float kf) {
  float lej;                                                // distancia en unidades de la de referencia
  if (u_posOn > 0.0) {
    vec4 ps = textureLod(u_pos, muv(q), 0.0), pn = textureLod(u_posN, muv(q), 0.0);
    P = ps.xyz;
    w = geoPesos(pn.xyz);
    surf = ps.w;
    lej = 0.5 / max(pn.w, 0.01);                            // D del pase = 0,5 · ref / distancia a la cámara 0
  } else {
    float D = depthAt(q, u_dfine + 2.0);
    vec3 dPx, dPy;
    geoTangentes(q, dPx, dPy);
    w = geoPesos(normalize(cross(dPx, dPy)));
    P = geoPos(q, D);
    lej = P.z / (1.2 * GEO_FOCAL);                          // una pared de frente a lej = 1 mide lo mismo con y sin pase
    float rough = abs(depthAt(q, u_dfine) - depthAt(q, u_dfine + 3.0));
    surf = (1.0 - smoothstep(0.02, 0.07, rough)) * smoothstep(0.04, 0.30, D);
  }
  // Tamaño por distancia: lo que queda al doble de lejos lleva el motivo al doble de tamaño, para que
  // sus bandas no se pierdan en el fondo. Con pase la distancia es la del punto a la cámara del cuadro 0,
  // un dato del mundo: no cambia cuando la cámara avanza, ni con la resolución del render.
  kf = clamp(log2(lej), 0.0, EP_LOD_MAX);
  P *= u_epScale;
}
// tex = color de la imagen en q sin otros efectos. Devuelve x = ganancia de luminancia, y = cuánto
// agrisar; epAplicar los pone sobre el color (con o sin Geometry encima); z = máscara del motivo (|M| por
// la aparición), con la que el relieve se aparta de los motivos. Recibe la superficie de
// epSuperficie y las derivadas de P en pantalla (Px, Py), que main toma fuera de toda rama: aquí dentro
// no hay ninguna derivada, así main puede saltarse la segunda fase cuando es igual a la primera.
vec3 envPattern(vec3 tex, vec2 q, vec3 P, vec3 Px, vec3 Py, vec3 w, float surf, float kf) {
  // Aparición: episodios como los del Flowing (±20 % de azar); cada uno trae otros motivos.
  float env = 1.0, seed = 0.0;
  if (u_epEpisode > 0.0 && u_epCalm > 0.0) {
    float S = u_epEpisode + u_epCalm;
    seed = floor(u_time / S);
    float x = (u_time - seed * S) / min(u_epEpisode * (0.8 + 0.4 * hash(vec2(seed, 11.0))), S);
    env = smoothstep(0.0, 0.25, x) * (1.0 - smoothstep(0.75, 1.0, x));
  }
  if (env <= 0.0 || surf <= 0.0) return vec3(1.0, 0.0, 0.0);
  // cada plano con su desplazamiento: los motivos de una cara no siguen en la otra
  // (un solo epPlano dentro de un bucle, por el tamaño del shader en ANGLE: ver epPlano)
  vec4 Lp = vec4(0.0);
  for (int i = 0; i < 3; i++) {
    float wi = i == 0 ? w.z : (i == 1 ? w.y : w.x);
    if (wi <= 0.0) continue;
    vec2 u = i == 0 ? P.xy : (i == 1 ? P.xz : P.zy);
    vec2 ux = i == 0 ? Px.xy : (i == 1 ? Px.xz : Px.zy);
    vec2 uy = i == 0 ? Py.xy : (i == 1 ? Py.xz : Py.zy);
    vec2 off = i == 0 ? vec2(11.3, 4.7) : (i == 1 ? vec2(3.7, 21.3) : vec2(27.1, 15.9));
    Lp += wi * epPlano(u, off, ux, uy, kf, seed);
  }
  float M = epJunta(Lp) * surf;

  // «Hecho del material»: el desvío de cada píxel respecto de su promedio local (su grano) conserva el
  // tamaño pero toma el signo del motivo, y encima va un grabado liso proporcional a la luminancia.
  float L = luma(tex);
  float Lc = luma(textureLod(u_tex, muv(q), log2(max(0.006 / u_texel.y, 1.0))).rgb);
  float dev = L - Lc, a = u_epAmt * env;
  float Ln = L + a * (u_epGrain * (EP_GRANO * M * abs(dev) - abs(M) * dev) + EP_BASE * M * L);
  return vec3(clamp(Ln / max(L, 1e-3), 0.5, 1.7), clamp(a * u_epGray * abs(M), 0.0, 1.0), abs(M) * env);
}
vec3 epAplicar(vec3 c, vec2 e) {
  // al aclarar, ningún canal pasa de 1: recortar un canal cambiaría el tono
  float g = e.x > 1.0 ? min(e.x, max(1.0, 1.0 / max(max(c.r, max(c.g, c.b)), 1e-3))) : e.x;
  c *= g;
  return mix(c, vec3(luma(c)), e.y);
}

// ---------- Visual acuity enhancement (filtro de relieve) y Forma (normales) ----------
// Visual acuity enhancement (T85) es solo un filtro de imagen sobre todo el cuadro: sube el contraste del relieve de
// todo lo que aparece (ladrillo, adoquín, juntas, hojas), sin pase de normales ni compuertas de profundidad, así
// funciona en cualquier item y en la foto. Como en Loka «bleach», cada pieza queda con su canto claro hacia la luz y
// su canto oscuro del otro lado. Es la luma de la imagen en el mip de ~1 px a 1280 de ancho (no el desenfoque de
// T78) tomada como altura: un anillo de 8 lecturas da su pendiente hacia la luz (el repujado) y su desvío del
// promedio bilateral (oscurece juntas y aclara crestas). Con la luz de frente pesa el desvío y con la rasante el
// repujado. u_rlScale cambia el tamaño del anillo (y el mip, cuando crece): 0,4 = 1,25 px a 1280 de ancho, el de T84.
// Las siluetas fuertes (rango del anillo > 0,2) no se tocan: sin raya clara alrededor del farol. Donde hay motivo de
// Environmental patterning (su máscara) no hay relieve.
// Forma (normales), efecto aparte y apagado por defecto: la forma grande del pase de normales del item
// (app/pase_normales.py) sombreada con su propia luz rasante. Se sombrea solo la parte fina de la normal,
// n - n suavizada, así una pared entera inclinada no se aclara ni oscurece: solo sus bultos y sus juntas. Sin pase
// no hace nada, ni donde el pase no tiene normal ((0, 0, 0): el cielo) ni en lo lejano de la profundidad (cielo de
// VDA). Lo que sale de la profundidad y del pase cambia de un cuadro a otro (parpadea), por eso no va en el filtro.
// Los dos son una ganancia de luminancia por píxel (el tono no cambia), en la coordenada de origen como los demás
// efectos texturales, encima del eco y de Geometry y debajo de Environmental patterning; sus desvíos se suman.
uniform sampler2D u_nrm;     // pase de normales: rgb = n * 0,5 + 0,5 (cámara: x der., y arriba, z hacia la cámara)
uniform float u_nrmOn;       // 0 = sin pase: Forma (normales) no hace nada
uniform vec2  u_ntexel;      // 1 / tamaño del pase de normales
uniform float u_rlAmt;       // Visual acuity enhancement: intensidad (0 lo apaga por completo)
uniform float u_rlScale;     // escala del anillo: 0 = 0,7 px, 0,4 = 1,25 px, 1 = 2,9 px a 1280 de ancho
uniform float u_rlLight;     // luz rasante: 0 = de frente (oscurece juntas y bordes), 1 = casi tangente desde arriba a la izquierda
uniform float u_nfAmt;       // Forma (normales): intensidad (0 lo apaga por completo)
uniform float u_nfScale;     // sigma del suavizado que separa la parte fina de la normal (0 = 2 px, 1 = 22 px a 720 de alto)
uniform float u_nfLight;     // luz rasante de la forma, como u_rlLight
const float RL_K = 3.0, RL_S = 0.4;
const float RL_FR = 1.25, RL_FG = 5.0, RL_FS = 0.07, RL_FSIG = 0.12;
vec3 rlN(vec2 q, float lod) { return textureLod(u_nrm, muv(q), lod).rgb * 2.0 - 1.0; }
// Filtro: desvío de luma (aditivo) del relieve de cada pieza en q; a = ángulo de la luz con el eje de la cámara.
float rlFina(vec2 q, float a) {
  float ls = mix(-0.8, 1.2, u_rlScale);                              // log2 de la escala (0 = 1,25 px, la de T84)
  float lf = max(0.0, u_lod - 2.32 + max(ls, 0.0));                  // mip 0 a 1280 de ancho, el mismo tamaño a otras
  vec2 e = u_texel * exp2(lf) * RL_FR * exp2(min(ls, 0.0));
  float L0 = luma(textureLod(u_tex, muv(q), lf).rgb);
  float sw = 0.0, swl = 0.0, lo = L0, hi = L0;
  vec2 gr = vec2(0.0);
  for (int i = 0; i < 4; i++) {
    float b = 0.7853982 * float(i);
    vec2 dir = vec2(cos(b), sin(b));
    float l1 = luma(textureLod(u_tex, muv(q + dir * e), lf).rgb);
    float l2 = luma(textureLod(u_tex, muv(q - dir * e), lf).rgb);
    gr += (l1 - l2) * dir;
    float k1 = (l1 - L0) / RL_FSIG, k2 = (l2 - L0) / RL_FSIG;
    float w1 = exp(-k1 * k1), w2 = exp(-k2 * k2);
    sw += w1 + w2; swl += w1 * l1 + w2 * l2;
    lo = min(lo, min(l1, l2)); hi = max(hi, max(l1, l2));
  }
  float det = L0 - swl / max(sw, 1e-3);                              // cresta (+) o junta (-)
  // luz desde arriba a la izquierda (en q, y crece hacia abajo): se aclara la cara que sube hacia abajo a la derecha
  float emb = 0.1768 * (gr.x + gr.y);
  float D = cos(a) * det + sin(a) * emb;
  float d = RL_FS * tanh(u_rlAmt * RL_FG * D / RL_FS);
  return d * smoothstep(0.002, 0.006, abs(D)) * (1.0 - smoothstep(0.2, 0.4, hi - lo));
}
// Forma (normales): desvío relativo de luminancia en q, ya con sus compuertas (cielo, sin normal).
float nfForma(vec2 q) {
  float w = smoothstep(0.05, 0.10, depthAt(q, u_dfine));
  if (w <= 0.0) return 0.0;
  vec3 n = rlN(q, 0.0);
  w *= smoothstep(0.5, 0.8, length(n));
  if (w <= 0.0) return 0.0;
  // n suavizada: centro y 8 lecturas en un anillo de radio sigma, en el mip de sigma / 2 (la normal sí se
  // suaviza; la imagen no). El vector medio se normaliza: lo que no tiene normal no acorta la media.
  float sg = exp2(mix(1.0, 4.46, u_nfScale)) / (720.0 * u_ntexel.y);  // sigma en texeles del pase
  float lod = max(0.0, log2(0.5 * sg));
  vec2 r = sg * u_ntexel;
  vec3 nb = rlN(q, lod);
  for (int i = 0; i < 8; i++) {
    float b = 0.7853982 * float(i);
    nb += 0.6 * rlN(q + vec2(cos(b), sin(b)) * r, lod);
  }
  vec3 hp = normalize(n) - normalize(nb + vec3(0.0, 0.0, 1e-4));
  float a = mix(0.35, 1.40, u_nfLight);                              // ángulo de la luz con el eje de la cámara
  vec3 L = vec3(-0.7071 * sin(a), 0.7071 * sin(a), cos(a));
  float sh = dot(hp, L) * (1.0 - smoothstep(0.5, 0.9, length(hp)));   // siluetas (salto de normal): sin raya
  return w * RL_S * tanh(u_nfAmt * RL_K * sh / RL_S);
}
// Respiración (T87): el relieve (Visual acuity enhancement + Forma) sube y baja lento, fijo a la superficie.
// u_rspAmt = 0 lo apaga; sin VAE ni Forma activos no hace nada. Multiplica el desvío total por 1 + u_rspAmt·w,
// con w en [-1, 1] (onda suave con pico apenas estrecho, periodo u_rspPeriod). Con u_rspZones > 0, la fase
// varía por zonas grandes (~35 % del ancho) fijas al pase de posición (en foto, a la imagen), desfase máximo
// u_rspZones·π, sin onda viajera. No toca u_breath (hinchazón vieja).
uniform float u_rspAmt;      // fuerza: 0 lo apaga por completo
uniform float u_rspPeriod;   // periodo en s (1..10, defecto 5)
uniform float u_rspZones;    // zonas: 0 = todo el cuadro a la vez; 1 = desfase máximo ±π entre zonas
// Campo de fase 3D suave y aperiódico (3 ondas suaves no colineales, zonas de ~35 % del ancho).
float rspCampo(vec3 p) {
  vec3 x = mat3(0.80, -0.32,  0.25,
                0.29,  0.77, -0.34,
                0.26,  0.33,  0.79) * p + vec3(0.13, 0.37, 0.65);
  vec3 f = abs(fract(x) - 0.5) * 2.0;
  vec3 s = f * f * (3.0 - 2.0 * f) * 2.0 - 1.0;
  return clamp(0.5 * (s.x + s.y + s.z), -1.0, 1.0);
}
float rspOnda(vec2 q) {
  float phi = 0.0;
  if (u_rspZones > 0.0) {
    vec4 ps = u_posOn > 0.0 ? textureLod(u_pos, muv(q), 0.0)
                            : vec4((muv(q) - 0.5) * vec2(u_aspect, 1.0) * 1.2, 0.0, 1.0);
    phi = (u_rspZones * 3.14159265) * ps.w * rspCampo(ps.xyz);
  }
  float s = sin(6.2831853 * u_time / max(u_rspPeriod, 0.1) + phi);
  return s + 0.15 * (s * s - 1.0);
}
// Relieve de lo pintado (T88): rlFina lee u_tex, así que las líneas del eco y de Geometry quedarían planas encima.
// Su repujado sale de la pendiente de la altura de lo que pintan (g_geoH = intensidad · bandas f de Geometry, g_strH =
// intensidad · línea del eco: campos suaves del propio patrón), tomada con las derivadas de pantalla en main (gratis:
// Geometry ya las usa) y llevada a los ejes de q. Con la luma pintada en vez de la altura se colaba la textura de la
// imagen (el velo suma tinte / base) y las derivadas, de a 2 × 2 píxeles, la dejaban en bloques que parpadeaban.
// RL_HL pasa la altura a luma, medida contra la luma de referencia RL_LREF. Misma luz que rlFina; RL_GE pasa la
// pendiente por px a la del anillo de rlFina (4 · 1,25 px · 0,1768 = 0,884) y la refuerza, y RL_FT es su tope (más
// alto que RL_FS: con el tope del filtro el relieve de las bandas casi no se nota). Devuelve un desvío relativo.
const float RL_GE = 3.0, RL_FT = 0.16, RL_LREF = 0.4, RL_HL = 0.25;
float rlTrazo(vec2 g, float a) {
  float D = sin(a) * RL_GE * (g.x + g.y);
  return RL_FT * tanh(u_rlAmt * RL_FG * D / RL_FT) / RL_LREF;
}
// Ganancia sin recortar ningún canal al aclarar (recortar un canal cambiaría el tono).
float rlTope(float d, float w, vec3 c) {
  float g = max(1.0 + d * w, 0.0);
  return g > 1.0 ? min(g, max(1.0, 1.0 / max(max(c.r, max(c.g, c.b)), 1e-3))) : g;
}
// c = color sin Geometry (con el eco), cc = con Geometry; m = máscara de Environmental patterning en q (1 = motivo
// pleno: sin relieve); tr = pendientes de lo pintado en los ejes de q: xy = del eco (va en c y en cc), zw = del eco
// más Geometry (va en cc). Devuelve la ganancia de c (x) y la de cc (y).
vec2 rlGanancia(vec3 c, vec3 cc, vec2 q, float m, vec4 tr, bool trazo) {
  float w = 1.0 - smoothstep(0.5, 0.9, m);
  if (w <= 0.0) return vec2(1.0);
  // Evalúa Respiración antes de rlFina para ocultar la lectura de u_pos en paralelo con las lecturas de u_tex.
  float rsp = u_rspAmt > 0.0 ? 1.0 + u_rspAmt * rspOnda(q) : 1.0;
  float d = 0.0;
  if (u_nfAmt > 0.0 && u_nrmOn > 0.0) d += nfForma(q);
  // filtro: desvío de luma a ganancia relativa (el piso de 0,04 evita multiplicar el negro)
  float a = mix(0.35, 1.40, u_rlLight), lc = max(luma(c), 0.04);
  if (u_rlAmt > 0.0) d += rlFina(q, a) / lc;
  float dc = d;
  if (trazo) {
    d += rlTrazo(tr.xy, a);
    dc += rlTrazo(tr.zw, a);
  }
  if (u_rspAmt > 0.0) { d *= rsp; dc *= rsp; }
  return vec2(rlTope(d, w, c), rlTope(dc, w, cc));
}

// ---------- Symmetrical texture repetition: eco de contornos ----------
// El borde de cada pieza de la superficie (una losa, una ventana, el bordillo) se repite hacia adentro y hacia afuera
// en líneas finas paralelas; dentro de cada pieza salen anillos que siguen su forma. Referencia: Loka «bleach»
// (D:/drifting-video/pruebas/2026-12-06-referencia-loka-bleach). Las líneas son curvas de nivel de u_strCampo, la
// distancia al borde de pieza más cercano: herramientas/piezas/campo_eco.py la arma con las piezas de SAM 2 y
// app/campo_eco.py la carga. Con pase de posición el campo está en el mundo (rejilla esférica alrededor de la cámara
// 0, leída con el punto de u_pos), así el dibujo queda pegado al mundo como Geometry; en una foto es una capa en la
// imagen. Sin campo (u_strModo = 0) no hay eco. La versión que leía los bordes de la luma de cada cuadro (T77b) rehacía
// las líneas en cada cuadro: se corrían 1,4–2,1 px contra 0,1 px de Geometry.
uniform float u_strAmt;      // intensidad (0 lo apaga por completo)
uniform float u_strSpacing;  // separación de las líneas, en unidades del campo (u_pos a la distancia de referencia)
uniform float u_strReach;    // alcance: hasta dónde se alejan del borde, en las mismas unidades
uniform float u_strFringe;   // fleco de color: R y B corridos esta cantidad de píxeles a cada lado de G
uniform float u_strGrow;     // crecimiento: s que tarda en cubrir el alcance, y vuelve a empezar (0 = fijo)
uniform highp sampler3D u_strCampo;
uniform float u_strModo;       // 0 = sin campo, 1 = campo del mundo (con pase de posición), 2 = campo de la imagen
uniform vec3 u_strMin, u_strMax;   // rejilla del mundo: extremos de acimut, elevación y ln r

// Distancia al borde de pieza (unidades del campo; ya dividida por la escala de distancia sc del mundo) en el punto
// del mundo X (campo del mundo) o en q (campo de la imagen).
float strCampoX(vec3 X) {
  float r = max(length(X), 1e-6);
  vec3 e = vec3(atan(X.x, X.z), asin(clamp(X.y / r, -1.0, 1.0)), log(r));
  return textureLod(u_strCampo, (e - u_strMin) / (u_strMax - u_strMin), 0.0).r;
}
float strCampo(vec2 q) {
  if (u_strModo > 1.5) return textureLod(u_strCampo, vec3(muv(q), 0.5), 0.0).r;
  return strCampoX(textureLod(u_pos, muv(q), 0.0).xyz);
}

// Compuerta de silueta (campo del mundo): 0 si a STR_SIL píxeles hay otra superficie. Los puntos del mundo a los dos
// lados (en x y en y) y el del centro caen en una recta 3D si la superficie es un plano (la recta de la pantalla cae
// en una recta del plano), aunque el plano esté muy inclinado; delante de un poste o al borde de un tejado, no. Sin
// ella los anillos de la pared pasan por detrás del poste y lo cruzan en cualquier ángulo: el borde de una silueta
// depende del punto de vista y no puede estar en el campo del mundo.
const float STR_SIL = 12.0;    // px
const float STR_SIL_TOL = 0.01;  // desvío de la recta / distancia a la cámara 0
float strRecta(vec3 X, vec4 a, vec4 b) {
  vec3 ab = b.xyz - a.xyz;
  float t = clamp(dot(X - a.xyz, ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0);
  float e = length(X - a.xyz - t * ab) / max(length(X), 1e-6);
  return clamp(2.0 - e / STR_SIL_TOL, 0.0, 1.0) * step(0.5, a.w) * step(0.5, b.w);
}
float strSilueta(vec3 X, vec2 q, vec2 qx, vec2 qy) {
  vec2 ox = STR_SIL * qx, oy = STR_SIL * qy;
  return strRecta(X, textureLod(u_pos, muv(q + ox), 0.0), textureLod(u_pos, muv(q - ox), 0.0))
       * strRecta(X, textureLod(u_pos, muv(q + oy), 0.0), textureLod(u_pos, muv(q - oy), 0.0));
}

// Perfil de una línea de medio ancho hw y antialias aa a distancia x.
float strLinea(float x, float hw, float aa) { return 1.0 - smoothstep(hw - aa, hw + aa, abs(x)); }

// c = color de la fase en q; qx, qy = derivadas en pantalla de q (main las toma fuera de toda rama). Devuelve el color
// con las líneas del eco.
vec3 strAplicar(vec3 c, vec2 q, vec2 qx, vec2 qy) {
  g_strH = 0.0;
  // Crecimiento: el alcance sube de 0 al máximo en u_strGrow s (desde los bordes hacia afuera) y se apaga al final
  float g = 1.0;
  if (u_strGrow > 0.0) {
    float x = mod(u_time, u_strGrow) / u_strGrow;
    g = smoothstep(0.0, 0.85, x) * (1.0 - smoothstep(0.92, 1.0, x));
  }
  float sp = u_strSpacing, reach = u_strReach * g;
  if (reach <= 0.0) return c;
  // superficie: con pase, la cobertura (el cielo queda fuera); sin pase, lo de epSuperficie (saltos de profundidad y
  // fondo lejano fuera)
  float surf, d;
  vec3 X = vec3(0.0);
  if (u_strModo < 1.5) {
    vec4 P = textureLod(u_pos, muv(q), 0.0);
    X = P.xyz;
    surf = P.w;
    d = strCampoX(X);
  } else {
    float rough = abs(depthAt(q, u_dfine) - depthAt(q, u_dfine + 3.0));
    surf = (1.0 - smoothstep(0.02, 0.07, rough)) * smoothstep(0.04, 0.30, depthAt(q, u_dfine + 2.0));
    d = strCampo(q);
  }
  if (surf <= 0.0 || d > reach + sp) return c;
  // cuánto cambia el campo por píxel de pantalla: ancho del antialias y del fleco; en una silueta salta y ahí no hay
  // línea, y con líneas a menos de ~4 px solo saldría moaré
  vec2 gd = 0.5 * vec2(strCampo(q + qx) - strCampo(q - qx), strCampo(q + qy) - strCampo(q - qy));
  float gp = max(length(gd), 1e-6);
  float vis = smoothstep(3.0, 5.0, sp / gp);
  if (u_strModo < 1.5 && vis > 0.0) vis *= strSilueta(X, q, qx, qy);
  if (vis <= 0.0) return c;
  float kmax = reach / sp + 0.5, hw = 0.1 * sp, aa = 0.7 * gp, frt = u_strFringe * gp;
  // línea k en d = (k - 1/2) · sp, k >= 1: la primera copia a media separación del borde (el borde mismo ya está en
  // la imagen); R corrida frt hacia afuera del borde y B hacia adentro; las últimas copias se apagan
  vec3 lin;
  float ring = 1.0;
  for (int i = 0; i < 3; i++) {
    float x = d + 0.5 * sp + (float(i) - 1.0) * frt;
    float k = max(floor(x / sp + 0.5), 1.0);
    float w = (1.0 - smoothstep(kmax - 1.0, kmax + 0.5, k)) * max(1.0 - 0.06 * k, 0.0);
    lin[i] = w * strLinea(x - k * sp, hw, aa);
    if (i == 1) ring = k;
  }
  float a = u_strAmt * surf * vis;
  float lmax = max(lin.r, max(lin.g, lin.b));
  if (a * lmax <= 0.0) return c;
  g_strH = clamp(a * lmax, 0.0, 1.0);
  // cada copia con su tono (como las de Loka): del crema del borde a la paleta de Geometry hacia afuera
  vec3 tint = mix(vec3(0.95, 0.88, 0.75), geoPalette(0.17 * ring + 0.03 * u_time), 0.6);
  vec3 res = c * (1.0 - 0.35 * a * lmax) + a * lin * (0.25 + 0.85 * tint);
  return clamp(res, 0.0, 1.0);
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

// Color replacement: 5 paletas de 5 colores (sRGB), de lo oscuro a lo claro. La falsa y la neón salen de
// josie_063 y tom_013 (D:/drifting-video/pruebas/2026-12-06-color-replacement/).
const vec3 CR_PAL[25] = vec3[25](
  vec3(0.16, 0.10, 0.52), vec3(0.70, 0.16, 0.66), vec3(0.95, 0.45, 0.42), vec3(0.93, 0.85, 0.30), vec3(0.93, 0.84, 0.98),
  vec3(0.02, 0.08, 0.04), vec3(0.03, 0.32, 0.09), vec3(0.05, 0.62, 0.15), vec3(0.28, 0.92, 0.24), vec3(0.80, 1.00, 0.72),
  vec3(0.06, 0.00, 0.00), vec3(0.40, 0.03, 0.02), vec3(0.85, 0.12, 0.06), vec3(1.00, 0.50, 0.28), vec3(1.00, 0.88, 0.75),
  vec3(0.06, 0.02, 0.16), vec3(0.29, 0.11, 0.54), vec3(0.62, 0.38, 0.88), vec3(0.87, 0.70, 1.00), vec3(0.97, 0.93, 1.00),
  vec3(0.00, 0.00, 0.00), vec3(0.15, 0.15, 0.15), vec3(0.36, 0.36, 0.36), vec3(0.62, 0.62, 0.62), vec3(0.85, 0.85, 0.85));
// Envolvente de los episodios: la misma forma que la del Flowing, con su propia semilla.
float crEnvelope(float t) {
  if (u_crEpisode <= 0.0 || u_crCalm <= 0.0) return 1.0;
  float S = u_crEpisode + u_crCalm;
  float i = floor(t / S), tau = t - i * S;
  float E = min(u_crEpisode * (0.8 + 0.4 * hash(vec2(i, 19.0))), S);
  float s = sin(3.1415927 * clamp(tau / E, 0.0, 1.0));
  return tau < E ? s * s : 0.0;
}
// Peso del efecto en q: intensidad por episodio y, con cobertura < 1, solo en las zonas grandes que tocan
// (ruido fijo sobre la imagen, como las zonas de Color shifting; el drifting lo arrastra).
float crPeso(vec2 q, float t) {
  float w = u_crAmt * crEnvelope(t);
  if (u_crCover < 1.0) {
    vec2 p = (muv(q) - 0.5) * vec2(u_aspect, 1.0);
    float n = noised(p * 1.5 + vec2(53.1, 7.7), 0.0).x;            // ~±0,5
    float th = 0.45 - 0.9 * u_crCover;
    w *= smoothstep(th - 0.06, th + 0.06, n);
  }
  return w;
}
// La luz (raíz cúbica de Y, ~L de Oklab, estirada de 0,2–0,8 a 0–1: en la calle y la foto el 90 % de los
// px cae en 0,25–0,72) más un poco del tono original (verde sube, rojo baja) elige el punto de la paleta;
// con ciclos > 1 la paleta se recorre de ida y vuelta. Después se lleva la luminancia
// Y del color de la paleta hacia la original según u_crKeep: escalando el RGB lineal y, si se pasa de 1,
// aclarando hacia el blanco, así la Y queda exacta. Se mezcla en lineal: con u_crKeep = 1 la Y no cambia.
vec3 colorReplace(vec3 c, float w) {
  const vec3 CR_Y = vec3(0.2126, 0.7152, 0.0722);
  vec3 l0 = csLin(c);
  float Y0 = dot(l0, CR_Y);
  float x = clamp((pow(Y0, 1.0 / 3.0) - 0.2) / 0.6 + 0.3 * (c.g - c.r), 0.0, 1.0) * max(u_crCycles, 1.0);
  x = (1.0 - abs(mod(x, 2.0) - 1.0)) * 4.0;
  int b = 5 * int(clamp(u_crPal + 0.5, 0.0, 4.0));
  int i = int(min(floor(x), 3.0));
  vec3 pal = csLin(mix(CR_PAL[b + i], CR_PAL[b + i + 1], x - float(i)));
  float Yp = dot(pal, CR_Y);
  float Yt = mix(Yp, Y0, u_crKeep);
  vec3 o = pal * (Yt / max(Yp, 1e-5));
  if (max(o.r, max(o.g, o.b)) > 1.0) {
    vec3 pn = pal / max(max(pal.r, max(pal.g, pal.b)), 1e-5);
    float Yn = dot(pn, CR_Y);
    o = mix(pn, vec3(1.0), clamp((Yt - Yn) / max(1.0 - Yn, 1e-5), 0.0, 1.0));
  }
  if (Yp < 1e-5) o = vec3(Yt);   // paleta negra: gris de la luz pedida
  return csSrgb(mix(l0, o, w));
}

void main() {
  if (u_view == 1) { outColor = vec4(vec3(depthAt(v_uv, 0.0)), 1.0); return; }
  // vista de diagnóstico: onda w de Respiración en gris (0 = -1, 0,5 = 0, 1 = +1; medida de T87)
  if (u_view == 3) { outColor = vec4(vec3(0.5 + 0.5 * rspOnda(v_uv)), 1.0); return; }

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
  //    Visual acuity suppression (lente, ADR 0005): la imagen se lee por un disco de R píxeles de
  //    pantalla en el punto de cada fase y Geometry ve su huella R + 1 veces más grande. Se aplica aquí,
  //    antes de Geometry, porque en una sola pasada no hay vecinos del cuadro ya mezclado que desenfocar.
  float vaR = u_vaAmt > 0.0 ? 0.01 * u_vaAmt * vaEnvelope(t) / fwidth(v_uv.y) : 0.0;
  if (vaR > 0.0) {
    colA = vaTex(s + oA, dx, dy, vaR);
    colB = vaTex(s + oB, dx, dy, vaR);
    g_vaM = 1.0 + vaR;
  }
  // 5. Efectos texturales antes del drifting (ADR 0005): Geometry se pinta sobre cada fase en su
  //    coordenada de origen, antes de mezclarlas. El patrón queda en la textura y el drifting lo
  //    arrastra y lo deforma igual que a la foto.
  //    Symmetrical texture repetition (eco de contornos) va primero: sus líneas son parte de la superficie, y
  //    Geometry, Environmental patterning y los colores se pintan encima. Entra también en el fondo de la capa.
  vec4 hP = vec4(0.0);   // alturas de lo pintado (T88): x, y = eco en A y B; z, w = Geometry en A y B
  if (u_strAmt > 0.0 && u_strModo > 0.0) {
    vec2 qA = s + oA, qB = s + oB;
    vec2 qAx = dFdx(qA), qAy = dFdy(qA), qBx = dFdx(qB), qBy = dFdy(qB);
    // Las dos fases pasan por un solo strAplicar en un bucle (tamaño del shader en ANGLE: ver epPlano)
    for (int f = 0; f < 2; f++) {
      bool b = f == 1;
      if (b && oA == oB) { colB = colA; hP.y = hP.x; break; }
      vec3 r = strAplicar(b ? colB : colA, b ? qB : qA, b ? qBx : qAx, b ? qBy : qAy);
      if (b) { colB = r; hP.y = g_strH; } else { colA = r; hP.x = g_strH; }
    }
  }
  vec3 sinA = colA, sinB = colB;
  if (u_geoAmt > 0.0) {
    colA = geoConPase(colA, s + oA);
    hP.z = g_geoH;
    colB = geoConPase(colB, s + oB);
    hP.w = g_geoH;
  }
  // Environmental patterning: también textural y en la coordenada de origen. Es una ganancia de
  // luminancia, así vale igual con o sin Geometry encima; el fondo de la capa de Geometry lo lleva.
  // Se calcula aquí y se aplica después del relieve: su máscara (z) aparta el relieve de los motivos.
  vec3 eA = vec3(1.0, 0.0, 0.0), eB = eA;
  if (u_epAmt > 0.0) {
    vec3 pA, pB, tA, tB;
    float sfA, sfB, kA, kB;
    epSuperficie(s + oA, pA, tA, sfA, kA);
    epSuperficie(s + oB, pB, tB, sfB, kB);
    vec3 pAx = dFdx(pA), pAy = dFdy(pA), pBx = dFdx(pB), pBy = dFdy(pB);
    // Las dos fases pasan por un solo envPattern dentro de un bucle (tamaño del shader en ANGLE: ver
    // epPlano). Donde el flujo no mueve nada las dos fases leen el mismo punto: el motivo se calcula una vez.
    for (int f = 0; f < 2; f++) {
      bool b = f == 1;
      if (b && oA == oB) { eB = eA; break; }
      vec3 e = envPattern(b ? sinB : sinA, s + (b ? oB : oA), b ? pB : pA, b ? pBx : pAx, b ? pBy : pAy,
                          b ? tB : tA, b ? sfB : sfA, b ? kB : kA);
      if (b) eB = e; else eA = e;
    }
  }
  // Visual acuity enhancement (filtro de relieve de la imagen) y Forma (normales, del pase): texturales, una ganancia
  // de luminancia encima del eco y de Geometry y debajo de Environmental patterning. Se aplica igual al fondo de la
  // capa. Si las dos fases leen el mismo punto, se calcula una vez.
  //    Las líneas del eco y de Geometry también llevan relieve (T88): su pendiente se toma aquí, fuera de toda rama
  //    que no sea uniforme (las derivadas no valen dentro), en los ejes de q (y crece hacia abajo, como en rlFina).
  bool trazo = u_rlAmt > 0.0 && (u_geoAmt > 0.0 || (u_strAmt > 0.0 && u_strModo > 0.0));
  vec4 trA = vec4(0.0), trB = vec4(0.0);
  if (trazo) {
    vec2 qA = s + oA, qB = s + oB;
    vec2 sA = vec2(dFdx(qA.x) < 0.0 ? -1.0 : 1.0, dFdy(qA.y) < 0.0 ? -1.0 : 1.0);
    vec2 sB = vec2(dFdx(qB.x) < 0.0 ? -1.0 : 1.0, dFdy(qB.y) < 0.0 ? -1.0 : 1.0);
    vec4 lA = RL_HL * vec4(hP.x, hP.x + hP.z, hP.y, hP.y + hP.w);
    vec4 lx = dFdx(lA), ly = dFdy(lA);
    trA = vec4(lx.x, ly.x, lx.y, ly.y) * sA.xyxy;
    trB = vec4(lx.z, ly.z, lx.w, ly.w) * sB.xyxy;
  }
  if (u_rlAmt > 0.0 || (u_nfAmt > 0.0 && u_nrmOn > 0.0)) {
    vec2 gA = rlGanancia(sinA, colA, s + oA, eA.z, trA, trazo);
    vec2 gB = oA == oB ? gA : rlGanancia(sinB, colB, s + oB, eB.z, trB, trazo);
    colA *= gA.y; sinA *= gA.x;
    colB *= gB.y; sinB *= gB.x;
  }
  if (u_epAmt > 0.0) {
    colA = epAplicar(colA, eA.xy); sinA = epAplicar(sinA, eA.xy);
    colB = epAplicar(colB, eB.xy); sinB = epAplicar(sinB, eB.xy);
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
  //    Color replacement: después de Color shifting, tiñe también Geometry y los motivos. Al fondo de la
  //    capa se le aplica igual, así la capa sigue siendo solo Geometry.
  if (u_crAmt > 0.0) {
    float crA = crPeso(s + oA, t), crB = crPeso(s + oB, t);
    colA = colorReplace(colA, crA);
    colB = colorReplace(colB, crB);
    if (u_capa == 1) {
      sinA = colorReplace(sinA, crA);
      sinB = colorReplace(sinB, crB);
    }
  }
  //    Diffraction (lente, ADR 0005): el color se aplica en cada fase, con y sin Geometry por igual, así la
  //    mezcla de fases lo lleva al cuadro y a la capa de Geometry sin tocarla.
  if (u_dfAmt > 0.0) {
    vec4 dA = dfColor(s + oA), dB = dfColor(s + oB);
    colA = dfAplica(colA, dA); sinA = dfAplica(sinA, dA);
    colB = dfAplica(colB, dB); sinB = dfAplica(sinB, dB);
  }
  float wA = 0.5 - 0.5 * cos(phA * 6.2831853);
  vec3 col = mix(colB, colA, wA);
  // vista de diagnóstico: la máscara de Environmental patterning que aparta al relieve (medida de T82)
  if (u_view == 2) { outColor = vec4(vec3(mix(eB.z, eA.z, wA)), 1.0); return; }
  // Capa de Geometry: la misma mezcla de fases con y sin Geometry, así la capa sale ya deformada
  // por el drifting. Con el pase de posición (ADR 0011), su cobertura entra en geoConPase como el
  // peso del pase UV y la capa la hereda sin tocar esto.
  if (u_capa == 1) {
    outColor = capaSobre(clamp(mix(sinB, sinA, wA), 0.0, 1.0), clamp(col, 0.0, 1.0));
    return;
  }
  outColor = vec4(col, 1.0);
}
