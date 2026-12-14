# Visual Drifting con Profundidad

Página web de un solo archivo ([index.html](index.html)) que anima una foto en tiempo real con flujo y distorsión (*visual drifting* / *melting*) respetando su profundidad, con shaders en WebGL2 y estimación de profundidad con IA. Las texturas fluyen, "respiran" y se derriten, y la distorsión crece mientras mantienes la mirada fija.

El efecto respeta la profundidad de la foto:

- Un modelo de IA estima qué está cerca y qué está lejos.
- Cada plano se mueve distinto.
- Lo cercano tapa a lo lejano.
- El flujo rodea el volumen de los objetos en vez de deslizarse sobre la imagen como si fuera plana.

Todo corre en el navegador: el efecto en la GPU con WebGL2 y la estimación de profundidad con WebGPU (o WASM si no hay WebGPU). No hay servidor ni build.

---

## Cómo abrirlo

1. Abre una terminal en la carpeta del proyecto y levanta un servidor local:
   ```
   python -m http.server 8765 --bind 127.0.0.1
   ```
2. Abre `http://127.0.0.1:8765/index.html` en Chrome o Edge (recientes, con WebGPU).
3. Pulsa **Cargar imagen**. La primera vez se descarga el modelo de profundidad (unos 50 MB; luego queda en la caché del navegador). La profundidad tarda unos 2 s con WebGPU.

Requisitos:

- **WebGL2:** obligatorio.
- **WebGPU:** recomendado. Sin él se usa WASM, que tarda unos 17 s por imagen y congela la animación mientras calcula.
- **Internet:** solo para descargar la librería y el modelo.

Solo se probó servido por `http://`. Abrir el archivo con doble clic (`file://`) no se probó.

---

## Controles

### Botones

| Control | Qué hace |
|---|---|
| **Cargar imagen** | Carga una foto. Se reduce a 4096 px máximo por lado y se estima su profundidad. Mientras tanto, el efecto corre en plano (2D). |
| **Cargar mapa de profundidad (opcional)** | Sustituye la profundidad estimada por una imagen tuya en escala de grises (**blanco = cerca, negro = lejos**). Sirve si tienes un mapa mejor, por ejemplo de Photoshop, Blender u otro modelo. |

### Efecto

| Slider | Rango | Por defecto | Qué hace |
|---|---|---|---|
| **Melting (flujo)** | 0 – 0.15 | 0.045 | Cuánto se desplazan los píxeles a lo largo del flujo. Es la intensidad principal del derretido. |
| **Velocidad de flujo** | 0.02 – 0.80 | 0.22 | Ciclos de flujo por segundo. |
| **Respiración** | 0 – 0.08 | 0.020 | Hinchazón lenta, de baja frecuencia, de toda la imagen. |
| **Escala de turbulencia** | 1 – 14 | 4.5 | Tamaño de los remolinos: bajo = remolinos grandes, alto = remolinos finos. |
| **Seguir formas y contornos** | 0 – 2 | 1 | Cuánto sigue el flujo los bordes de la foto y las curvas de profundidad, frente a la turbulencia libre. |
| **Influencia de la profundidad** | 0 – 1 | 1 | 0 = efecto 2D puro (ignora la profundidad); 1 = efecto 3D completo. Sirve para comparar. |
| **Paralaje 3D (vaivén)** | 0 – 0.05 | 0.012 | Vaivén lento de "cámara": lo cercano y lo lejano se desplazan en sentidos opuestos. |

### Rendimiento

| Control | Opciones | Qué hace |
|---|---|---|
| **Calidad** | Low · Medium · **High** · Extra · Ultra · Max | Precisión de la oclusión y de la integración del flujo (ver [Calidad](#calidad-y-resolución)). |
| **Resolución de render** | 25% · 50% · 75% · **100%** · 150% · 200% | Píxeles reales del canvas frente a los de la pantalla. Menos es más rápido y más borroso; más es supermuestreo, más nítido y más caro. El tamaño en pantalla no cambia. |
| Indicador FPS | — | Cuadros por segundo reales y resolución actual del canvas. |

### Profundidad

| Control | Qué hace |
|---|---|
| **Ver mapa de profundidad** | Muestra el mapa en vez del efecto, para revisar qué estimó la IA. |
| **Invertir profundidad** | Para mapas que usan la convención contraria (blanco = lejos). |

### Fijación de la mirada

| Control | Qué hace |
|---|---|
| **Reiniciar al mover el ratón sobre la imagen** | Activado: la distorsión arranca baja y sube hasta el máximo en unos 5 s con el ratón quieto. Un movimiento brusco del ratón **sobre la imagen** la baja de golpe, como cuando mueves los ojos y el efecto se "resetea". Mover el ratón sobre el panel no cuenta. Desactivado: intensidad siempre al máximo. La barra naranja muestra el nivel actual. |

---

## Cómo funciona

### Vista general

```
 Foto ──► reducir a ≤4096 px ──► textura RGBA con mipmaps ───────────────┐
   │                                                                     │
   └─► reducir a ≤768 px ──► Depth Anything V2 Small (WebGPU / WASM)     │
                               │                                         ▼
                               └─► mapa 0–255 (255 = cerca) ──► textura R8 con mipmaps
                                                                         │
 Sliders + fijación + tiempo ──► uniforms ──► FRAGMENT SHADER (por píxel, cada cuadro)
                                                 1. respiración por capas + paralaje
                                                 2. búsqueda de oclusión
                                                 3. campo de flujo (luminancia + profundidad + curl)
                                                 4. integración del flujo, dos fases
                                                 5. corte en siluetas y mezcla
```

El programa dibuja un único rectángulo que cubre el canvas. Todo el trabajo ocurre en el *fragment shader*, que para cada píxel de salida decide **de qué punto de la foto original tomar el color**. Nunca se modifica la foto: cada cuadro se recalcula desde cero a partir de la imagen y del tiempo, así que no se acumula error ni hay que cachear nada.

### 1. Profundidad

- Se usa **Depth Anything V2 Small** ([modelo en Hugging Face](https://huggingface.co/onnx-community/depth-anything-v2-small)) mediante la librería **Transformers.js 3.8.1**, cargada desde jsDelivr ([index.html:351-376](index.html#L351-L376)).
- El modelo devuelve **profundidad relativa** (disparidad), no metros. Solo dice qué está más cerca que qué. Blanco = cerca.
- Se intenta primero **WebGPU en fp16**; si falla, **WASM cuantizado q8**.
- La foto se reduce a 768 px por lado antes de pasarla al modelo; el mapa resultante sale con ese tamaño (p. ej. 768×576).
- Si cargas otra imagen mientras se calcula la anterior, el resultado viejo se descarta (contador `depthJob`).
- Mientras llega la profundidad se usa un mapa plano gris (128), así que el efecto corre en 2D unos segundos.

### 2. Texturas

- Imagen y profundidad se suben con **mipmaps** ([index.html:249-273](index.html#L249-L273)). Los mipmaps son versiones cada vez más pequeñas y borrosas de la textura, y el shader las usa para leer versiones suavizadas sin filtros adicionales:
  - la estructura de la foto se lee a una resolución equivalente a 256 px (`u_lod`);
  - el gradiente de profundidad, a unos 160 px (`u_dlod`);
  - las lecturas puntuales de profundidad, a unos 768 px (`u_dfine`).
- El borde usa `MIRRORED_REPEAT`: si un desplazamiento se sale de la imagen, lee el reflejo en vez de estirar el último píxel.
- El shader trabaja en un **espacio isotrópico** (`A = (aspecto, 1)`) para que los remolinos sean redondos y no se estiren en fotos panorámicas.

### 3. El shader, paso a paso ([index.html:166-214](index.html#L166-L214))

**Paso 1: respiración por capas y paralaje**

- Se calculan dos desplazamientos lentos:
  - `d1`, el del plano más cercano;
  - `d0`, el del más lejano.
- Cada uno sale del gradiente de un campo de ruido distinto, oscila con un seno de frecuencia distinta y se multiplica por **Respiración**.
- Con **Influencia de la profundidad** = 1, lo cercano y lo lejano respiran con campos y ritmos distintos. Con 0, usan el mismo, como en 2D.
- El **paralaje** suma un vaivén senoidal: lo cercano se mueve medio vaivén hacia un lado y lo lejano hacia el otro. Es lo que da la sensación de volumen.

**Paso 2: oclusión ("lo cercano tapa a lo lejano")**

- Si cada plano se desplaza distinto, un píxel de salida puede recibir color de varios puntos de la foto a la vez: por ejemplo, un tronco cercano que se movió encima del fondo.
- Para resolverlo, el shader prueba "capas" de profundidad desde la más cercana (1) hasta la más lejana (0). En cada capa calcula dónde caería el punto de la foto que tendría esa profundidad (`mix(uv0, uv1, capa)`) y lee la profundidad real ahí.
- **La primera capa cuya profundidad real alcanza la supuesta gana**: ese es el objeto más cercano que cae en este píxel. Entre la última capa que falló y la que acertó se interpola linealmente para afinar.
- Es la misma técnica que el *parallax occlusion mapping* de los videojuegos.
- El número de capas lo fija **Calidad** (`u_steps`). En Low no hay búsqueda: se usa la profundidad del propio píxel.

**Paso 3: campo de flujo** (`flow()`, [index.html:131-157](index.html#L131-L157))

La velocidad en cada punto suma tres componentes:

| Componente | Cómo se calcula | Efecto visual |
|---|---|---|
| **Contornos de la foto** (`tL`) | Gradiente de luminancia de la imagen suavizada, girado 90°. | El flujo corre **a lo largo** de bordes y vetas: cortezas, ramas, hojas. |
| **Curvas de profundidad** (`tD`) | Gradiente del mapa de profundidad suavizado, girado 90°. | El flujo **rodea** los objetos siguiendo su silueta 3D en vez de atravesarlos. |
| **Turbulencia** (`turb`) | *Curl noise*: rotacional de un ruido con derivadas analíticas. Es un campo sin divergencia, así que forma remolinos sin crear ni destruir "materia". | Remolinos orgánicos. Se mezclan dos escalas según la profundidad: **cerca, remolinos grandes; lejos, finos y débiles** (como lo haría la perspectiva). |

Además:

- La amplitud total depende de la profundidad: cerca ×1.4, lejos ×0.5. Lo cercano se deforma más.
- `tL` y `tD` se normalizan "suave" (`v / (|v| + ε)`): en zonas con estructura la dirección es limpia y en zonas planas, como el cielo, la velocidad baja sola. Así no aparecen direcciones aleatorias por ruido.
- El ruido es *flow noise*: sus gradientes internos giran con el tiempo, así que los remolinos evolucionan en vez de desplazarse en bloque.

**Paso 4: integración y bucle de doble fase**

- Un desplazamiento que crece sin parar acabaría destrozando la imagen. Por eso se usa el truco clásico de *texture advection*: **dos copias** de la imagen se desplazan a lo largo del flujo, cada una recorre de −½ a +½ de su ciclo y vuelve a cero de golpe.
- Las dos copias van desfasadas medio ciclo. Se mezclan con una ventana coseno que deja invisible cada copia justo cuando salta, así que el bucle no se nota.
- El recorrido se integra en `u_sub` subpasos (`trace()`, [index.html:159-164](index.html#L159-L164)):
  - con 1 subpaso, el desplazamiento es una recta en la dirección del flujo local;
  - con más subpasos, cada tramo vuelve a leer el flujo, así que **la trayectoria se curva** siguiendo remolinos y contornos.

  Por eso Extra, Ultra y Max no solo afinan: el efecto se ve más "líquido".

**Paso 5: siluetas y color**

- Si el punto de destino tiene una profundidad muy distinta a la del origen (diferencia de 0.04 a 0.12), el desplazamiento se anula progresivamente. Así un tronco no "chorrea" sobre el cielo de detrás: el derretido se queda dentro de cada objeto.
- El color se lee con `textureGrad` usando las derivadas de la coordenada **sin deformar**. Si no, la GPU elegiría un nivel de mipmap equivocado en los saltos de fase y oclusión, y aparecerían costuras borrosas.

### Calidad y resolución

`QUALITY` en [index.html:461-462](index.html#L461-L462):

| Nivel | Capas de oclusión | Subpasos de flujo | Coste medido* |
|---|---|---|---|
| Low | 0 (profundidad del píxel) | 1 | 2.6 ms |
| Medium | 6 | 1 | 2.5 ms |
| High | 10 | 1 | 2.7 ms |
| Extra | 12 | 2 | 3.5 ms |
| Ultra | 16 | 3 | 4.3 ms |
| Max | 24 | 5 | 6.0 ms |

\* Por cuadro, con canvas de 1066×800 en una Intel Iris Xe. A 60 FPS el presupuesto es de 16.7 ms por cuadro, así que todos los niveles caben en esa GPU a 100 %.

El coste crece casi proporcional al número de píxeles: al 200 % hay 4 veces más píxeles, así que cuesta unas 4 veces más. La resolución se limita a 4096 px por lado. Ver [index.html:449-459](index.html#L449-L459).

### Fijación de la mirada ([index.html:441-447](index.html#L441-L447) y [483-495](index.html#L483-L495))

- La variable `fixation` (0–1) multiplica respiración, paralaje y flujo.
- Con el ratón quieto más de 80 ms, sube 0.2 por segundo, basado en tiempo y no en cuadros, así que va igual a 30 o a 144 FPS.
- Cada movimiento del ratón sobre la imagen con velocidad > 12 px por evento la reduce en `velocidad × 0.008`, con un mínimo de 0.05.

### Escena de ejemplo ([index.html:292-348](index.html#L292-L348))

Al abrir la página se genera por código un paisaje: cielo, cuatro cordilleras, tres troncos y copas. La profundidad es **exacta** porque cada forma se pinta a la vez en el color y en el mapa con su gris. Sirve para ver el efecto 3D sin depender del modelo y para comprobar que la oclusión funciona: los troncos tapan a las montañas.

---

## Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Estilos y panel | [index.html:7-61](index.html#L7-L61) |
| Vertex shader | [index.html:72-78](index.html#L72-L78) |
| Ruido con derivadas analíticas y curl | [index.html:100-122](index.html#L100-L122) |
| Campo de flujo `flow()` | [index.html:131-157](index.html#L131-L157) |
| Integración `trace()` | [index.html:159-164](index.html#L159-L164) |
| `main()` del shader: respiración, oclusión, fases, siluetas | [index.html:166-214](index.html#L166-L214) |
| Compilación del programa y lista de uniforms | [index.html:216-242](index.html#L216-L242) |
| Subida de texturas | [index.html:244-290](index.html#L244-L290) |
| Escena de ejemplo | [index.html:292-348](index.html#L292-L348) |
| Modelo de profundidad | [index.html:350-396](index.html#L350-L396) |
| Carga de archivos | [index.html:398-415](index.html#L398-L415) |
| Definición de sliders | [index.html:417-439](index.html#L417-L439) |
| Fijación, layout, calidad, bucle de render | [index.html:441-501](index.html#L441-L501) |

---

## Cómo modificarlo

- **Añadir un slider:**
  1. Añade una fila a `PARAMS` ([index.html:418](index.html#L418)): `['clave', 'Etiqueta', min, max, paso, valorInicial]`.
  2. Declara `uniform float u_clave;` en el fragment shader.

  `draw()` envía automáticamente todos los valores de `P` como `u_<clave>`.
- **Añadir o ajustar un nivel de calidad:** edita `QUALITY` ([index.html:462](index.html#L462)) y añade la `<option>` correspondiente en `#qSel`.
- **Cambiar los valores por defecto:** última columna de `PARAMS`.
- **Cambiar el modelo de profundidad:** `DEPTH_MODEL` ([index.html:352](index.html#L352)) admite cualquier modelo `depth-estimation` compatible con Transformers.js (por ejemplo, otros de `onnx-community`). Solo se probó el Small.
- **Cambiar cuánto pesa cada componente del flujo:** la línea `return` de `flow()` ([index.html:156](index.html#L156)); el `0.7` es el peso de la turbulencia.

---

## Limitaciones conocidas

- La profundidad es **relativa** y **estimada**: en superficies muy uniformes, reflejos o vidrio el modelo puede equivocarse. Revísala con **Ver mapa de profundidad** y, si hace falta, carga un mapa manual.
- La oclusión es una aproximación: donde algo cercano se aparta, el hueco se rellena con lo que haya detrás en la foto original, que a veces es el propio objeto estirado.
- Con WASM (sin WebGPU) la animación se congela unos 17 s mientras se estima la profundidad.
- No hay exportación a video ni pre-render de alta calidad.
- Los valores por defecto se calibraron con capturas estáticas, no comparando en movimiento con el video de referencia.

El historial de decisiones, mediciones y pruebas está en [DESARROLLO.md](DESARROLLO.md).

## Licencia

[GPL-3.0](LICENSE). Puedes usar, estudiar, modificar y redistribuir el código, siempre que las versiones derivadas se publiquen con la misma licencia.
