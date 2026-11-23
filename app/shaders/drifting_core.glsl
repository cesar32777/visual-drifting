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
uniform float u_geoAmt, u_geoScale, u_geoSpeed, u_geoColor, u_geoDetail, u_geoPulse;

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

// ---------- Geometry ----------
// Paleta que recorre el círculo de tonos
vec3 geoPalette(float h) { return 0.5 + 0.5 * cos(6.2831853 * (h + vec3(0.0, 0.33, 0.67))); }
// Giro fijo entre capas: evita que la retícula quede alineada con la pantalla
const mat2 GEO_ROT = mat2(0.80, 0.60, -0.60, 0.80);

// Mosaico de celdas en espejo tendido sobre la escena. La profundidad hace dos cosas: achica
// el dibujo en lo lejano y desfasa sus anillos, así el patrón se dobla con el relieve y se
// corta en las siluetas en vez de quedar como un velo plano delante de la imagen.
vec3 geometry(vec3 base, vec2 q) {
  float t = u_time * u_geoSpeed, k = u_depthAmt;
  float D = depthAt(q, u_dfine + 2.0);              // relieve suavizado: el dibujo no se rompe en el follaje
  float Z = mix(1.0, mix(1.9, 0.8, D), k);          // lo lejano lleva el patrón más pequeño
  vec2 p = GEO_ROT * ((q - 0.5) * vec2(u_aspect, 1.0) * Z * u_geoScale);
  // deformación lenta del plano: el patrón cambia de forma sin repetirse
  p += 0.10 * sin(p.yx * 1.7 + t * vec2(0.9, 1.1));

  float f = 0.0, hue = 0.0, amp = 1.0, tot = 0.0, pw = 0.0;
  for (int i = 0; i < 4; i++) {
    float on = clamp(u_geoDetail - float(i), 0.0, 1.0);   // capas de detalle, la última entra gradual
    if (on <= 0.0) break;
    vec2 c = abs(fract(p) - 0.5);                         // celda en espejo: simetría de caleidoscopio
    // cada celda oscila entre círculo, cuadrado y rombo
    float m = 0.5 + 0.5 * sin(t * 0.8 + float(i) * 1.7);
    float v = mix(length(c), mix(max(c.x, c.y) * 1.3, (c.x + c.y) * 0.9, 0.5 + 0.5 * sin(t * 0.37)), m);
    // anillos que salen del centro de la celda; la profundidad los desfasa
    float r = sin(6.2831853 * (v * 2.5 - t * 0.35 + D * k * 1.5));
    f += amp * on * r;
    hue += amp * on * v;
    tot += amp * on;
    pw += amp * amp * on * on;
    // la capa siguiente se dibuja dentro de la celda ya plegada: hereda su simetría
    p = GEO_ROT * c * 2.3 + vec2(0.37, 0.11) + 0.20 * sin(t * 0.5 + float(i) + vec2(0.0, 1.6));
    amp *= 0.6;
  }
  f /= max(sqrt(pw), 1e-4);                               // por energía: más capas no apagan el dibujo
  hue /= max(tot, 1e-4);

  float line = smoothstep(0.05, 0.45, f);                 // bandas del patrón; entre ellas se ve la imagen
  // Pulsación: una onda de brillo que recorre la escena de cerca a lejos
  float pulse = 0.5 + 0.5 * sin(6.2831853 * (u_time * 0.4 - Z * 0.9));
  line *= mix(1.0, pulse, u_geoPulse);

  vec3 tint = geoPalette(t * 0.07 + u_geoColor * (hue * 1.6 + f * 0.25 + D * 0.5));
  vec3 lit = base * (0.35 + 1.9 * tint) + tint * 0.22;    // tiñe la superficie y le suma brillo propio
  return mix(base, lit, clamp(u_geoAmt * line, 0.0, 1.0));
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
  float wA = 0.5 - 0.5 * cos(phA * 6.2831853);
  vec3 col = mix(colB, colA, wA);
  // 5. Geometry: una sola lectura en un punto que acompaña al flujo (la mezcla de las dos
  //    fases es continua), así el patrón ondula con la imagen sin duplicarse.
  if (u_geoAmt > 0.0) col = geometry(col, s + 0.5 * mix(oB, oA, wA));
  outColor = vec4(col, 1.0);
}
