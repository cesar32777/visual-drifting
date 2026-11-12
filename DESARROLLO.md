# Bitácora de desarrollo

Registro de cómo se construyó el proyecto: punto de partida, qué se corrigió, qué se decidió y por qué, qué se midió y qué quedó sin probar. Para el uso y el funcionamiento, ver [README.md](README.md).

Fecha: 9 de noviembre de 2026.

---

## 1. Punto de partida

Se partió de un HTML con un shader en WebGL 1. El shader:

- sacaba bordes con Sobel;
- usaba *curl noise*;
- hacía advección de doble fase;
- tenía un medidor de "fijación" controlado por el ratón.

El objetivo nuevo era que **el efecto respetara la profundidad y la forma de los objetos** y no pareciera aplicado sobre una imagen plana. La referencia de estilo fue el video de *visual drifting / melting* (https://www.youtube.com/watch?v=aehzLK6gYIE).

### Problemas encontrados en el código original

| Problema | Consecuencia | Corrección |
|---|---|---|
| El "curl noise analítico" usaba diferencias finitas (4 evaluaciones de simplex por campo, con `eps = 0.01`). | Más caro y con error numérico. | Ruido de gradiente con **derivadas analíticas** reales: 1 evaluación da el valor y las dos derivadas. |
| El Sobel se aplicaba sobre la imagen sin suavizar (offset de 3.5 texels). | Campo de velocidad muy ruidoso: los bordes se deshilachaban en vez de fluir. | Gradiente de luminancia sobre un **mipmap** equivalente a 256 px, con normalización suave. |
| "Sin dependencias externas". | Imposible respetar la profundidad sin un mapa de profundidad. | Se añadió **Depth Anything V2 Small** vía Transformers.js. Es la única dependencia y es opcional: si falla, el efecto sigue en 2D o con un mapa manual. |
| El canvas se estiraba a `100vw × 100vh`. | La foto se deformaba si su proporción no coincidía con la de la ventana. | El canvas mantiene la proporción de la imagen, centrado. |
| `clamp(uv, 0.001, 0.999)`. | Al desplazar cerca del borde se estiraba el último píxel. | `MIRRORED_REPEAT`. |
| La fijación subía `0.0035` **por cuadro**. | A 144 Hz el efecto subía más del doble de rápido que a 60 Hz. | Incremento por tiempo: 0.2 por segundo. |
| `mousemove` en `window`. | Mover el ratón sobre el panel de sliders reiniciaba el efecto. | `pointermove` solo sobre el área de la imagen. |
| Las coordenadas del ruido se tomaban directamente en UV. | Remolinos estirados en imágenes no cuadradas. | Espacio isotrópico `uv × (aspecto, 1)`. |
| Muestreo de color con `texture2D` sobre coordenadas deformadas. | Elección errónea de mipmap en los saltos de fase, con costuras borrosas. | `textureGrad` con las derivadas de la coordenada sin deformar. |
| `u_res` se declaraba y nunca se usaba; las etiquetas de los sliders se reescribían en el DOM en cada cuadro. | Código muerto y trabajo innecesario. | Eliminado; las etiquetas se actualizan solo en el evento `input`. |

---

## 2. Decisiones de diseño

### WebGL2 en vez de WebGL1
Hacía falta `textureLod` y `textureGrad` en el fragment shader, texturas `R8` de un canal y bucles con límite variable (para la calidad). Todo eso es nativo en WebGL2, que está en todos los navegadores actuales.

### De dónde sale la profundidad
- **Elegido:** Depth Anything V2 Small, en ONNX, ejecutado en el navegador con Transformers.js 3.8.1, la última versión 3.x en ese momento. Es pequeño, da bordes limpios y no necesita servidor.
- **Descartado:** heurísticas sin IA, como "más abajo = más cerca" o "más desenfocado = más lejos". Fallan en cualquier foto que no sea un paisaje.
- **Alternativa añadida:** carga de mapa de profundidad manual, por si el usuario tiene uno mejor.

### WebGPU frente a WASM
Medido con la foto del bosque (2000×1500, reducida a 768 px para el modelo):

| Backend | Precisión | Carga del modelo | 1.ª inferencia | 2.ª inferencia |
|---|---|---|---|---|
| WASM | q8 | — | 16.9 s (animación congelada) | — |
| WebGPU | fp16 | 3.7 s | 4.8 s | 1.8 s |
| WebGPU | fp32 | 19.8 s | 5.4 s | 0.85 s |

- La diferencia media entre el mapa q8 y el fp16 fue de **6.9 / 255**; a la vista son equivalentes.
- **Elegido:** WebGPU fp16, con WASM q8 de respaldo. fp32 es más rápido en inferencias repetidas, pero el modelo pesa el doble y en esta app se estima una vez por imagen.
- En la app final, con el modelo ya cargado, la estimación tardó 1.5–1.7 s.
- Los tamaños de descarga (≈50 MB fp16, ≈27 MB q8) son una estimación a partir del número de parámetros; no se midieron.

### Cómo se usa la profundidad en el efecto
Se combinaron seis mecanismos, porque ninguno por separado da la sensación de 3D:

1. **Respiración por capas**: lo cercano y lo lejano con campos y ritmos distintos.
2. **Paralaje**: vaivén de cámara que mueve los planos en sentidos opuestos.
3. **Oclusión** por búsqueda en capas, al estilo del *parallax occlusion mapping*: sin ella, el paralaje produce "fantasmas" donde dos planos se cruzan.
4. **Flujo a lo largo de las curvas de nivel de profundidad**: el derretido rodea los objetos.
5. **Escala de remolinos según la profundidad**: grandes cerca, finos lejos.
6. **Corte en siluetas**: el flujo no cruza saltos de profundidad.

El slider **Influencia de la profundidad** interpola todo hacia el efecto 2D original (0), para comparar.

### Advección sin estado (sin *ping-pong*)
Se descartó la advección acumulativa entre cuadros, que necesita dos framebuffers e iterar sobre el resultado anterior: acumula error y la imagen se degrada sin remedio con el tiempo. La versión de doble fase recalcula cada cuadro desde la foto original. Es estable de forma indefinida y no tiene memoria entre cuadros.

### Selector de calidad y resolución, sin pre-render
Pedido: seis niveles (Low, Medium, High, Extra, Ultra, Max), selector de resolución de render y, opcionalmente, pre-renderizar Max con una vista previa de baja calidad.

- **Calidad:** controla dos cosas que cambian el resultado de verdad: el número de capas de la búsqueda de oclusión y el número de subpasos de integración del flujo. Más subpasos curvan las trayectorias, así que Extra, Ultra y Max se ven más líquidos, no solo más precisos.
- **Resolución:** del 25 % al 200 % de los píxeles nativos, con el tamaño en pantalla fijo.
- **Pre-render: no se hizo.** Requiere guardar o codificar cuadros, y la animación no es periódica (varios senos con frecuencias inconmensurables), así que un clip pre-renderizado no cerraría un bucle limpio. Además, Max cuesta 6 ms por cuadro a 1066×800 en una GPU integrada: corre en tiempo real. Si hiciera falta, lo natural sería una **exportación a video** (MediaRecorder sobre el canvas), no un pre-render.

---

## 3. Mediciones de rendimiento

Equipo: Intel Iris Xe (ANGLE / Direct3D 11), Chrome con WebGPU, pantalla con `devicePixelRatio = 1`, canvas de 1066×800.

Coste por cuadro, medido forzando la sincronización con `readPixels` (30 cuadros por nivel):

| Low | Medium | High | Extra | Ultra | Max |
|---|---|---|---|---|---|
| 2.6 ms | 2.5 ms | 2.7 ms | 3.5 ms | 4.3 ms | 6.0 ms |

- En la pestaña visible, la versión anterior a los selectores (12 capas, 1 subpaso) dio intervalos de 17 ms entre cuadros: **60 FPS** estables.
- Las lecturas de 15–30 FPS que aparecieron durante las pruebas se tomaron en pestañas en segundo plano, donde Chrome limita `requestAnimationFrame`. No son representativas.

---

## 4. Verificación

### Probado en el navegador
- El shader compila y enlaza sin errores; `gl.getError()` = 0 tras dibujar.
- La escena de ejemplo se ve bien en vista de profundidad y en vista de efecto, y los troncos ocluyen a las montañas al aplicar paralaje fuerte.
- Con la foto del bosque cargada por el botón:
  - la profundidad por WebGPU sale en 1.5–1.7 s;
  - el mapa es coherente: troncos, sendero y helechos bien separados.
- Comparación con **Influencia de la profundidad** en 0 y en 1: con profundidad, los troncos lejanos dejan de deshilacharse y el suelo cercano se deforma más.
- Comparación Low / High / Max con melting alto: diferencia media de 1.4 / 255 entre Low y High, y de 10 / 255 entre High y Max. Max curva visiblemente las trayectorias.
- El selector de resolución cambia el canvas: 267×200 al 25 %, 1066×800 al 100 % y 2132×1600 al 200 %, con el tamaño en pantalla constante.
- Fijación:
  - sube de 0.2 a 0.62 en 2 s;
  - un movimiento de 60 px sobre la imagen la baja a 0.14;
  - mover sobre el panel no la cambia.
- La carga de un mapa de profundidad manual funciona.

### Sin probar
- FPS en tiempo real de cada nivel de calidad en una pestaña visible con la versión final (solo se midió el coste por cuadro).
- El respaldo automático a WASM cuando WebGPU falla.
- Que el modelo quede en caché entre recargas.
- Abrir el archivo directamente con `file://`.
- Otros navegadores (Firefox, Safari) y GPUs dedicadas.
- El parecido en movimiento con el video de referencia.

---

## 5. Ideas pendientes (no implementadas)

- Exportar un clip a video (MediaRecorder sobre el canvas).
- Guardar y cargar presets de parámetros.
- Usar Depth Anything V2 Base para mapas más finos, a cambio de más descarga y más tiempo.
- Ejecutar la estimación en un Web Worker para que, con WASM, la animación no se congele.
