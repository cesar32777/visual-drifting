# Handoff: aplicación para aplicar el efecto a video (grilling en curso)

Fecha: 2026-11-12. Estado al cierre de una sesión de grilling (skill `grilling`) que quedó a medias porque el usuario se fue a dormir. No se escribió código del proyecto. Sirve para retomar el grilling y después construir.

Documentos que siguen vigentes y no se repiten aquí:

- [docs/GLOSSARY.md](docs/GLOSSARY.md): vocabulario del proyecto (skill `domain-modeling`). Usar esos términos al hablar con el usuario y al escribir.
- [docs/adr/](docs/adr/): las tres decisiones de fondo con sus alternativas descartadas (Blender pospuesto, profundidad por cuadro precalculada, render final en Python con el mismo shader).
- [README.md](README.md) y [DESARROLLO.md](DESARROLLO.md): cómo funciona el efecto sobre foto en [index.html](index.html).
- [HANDOFF_CONTINUACION.md](HANDOFF_CONTINUACION.md): entorno instalado en `D:\drifting-video`, cómo correr Video Depth Anything, mediciones y lo comprobado en Blender 5.3. Su sección "Siguiente paso" quedó sustituida por este documento.
- [HANDOFF_BLENDER.md](HANDOFF_BLENDER.md): propuesta original de Blender, con errores (ver las correcciones en el documento anterior). Blender quedó pospuesto.

## Cómo retomar

1. Invocar la skill `grilling` y continuar desde las preguntas abiertas Q29 y Q30 (abajo), sin volver a preguntar lo ya decidido.
2. Después, recorrer las ramas sin visitar (abajo).
3. No construir nada hasta que el usuario confirme que hay entendimiento compartido.

El usuario dicta por voz y sus mensajes traen errores de transcripción; interpretar por sonido. Responde a las preguntas por número (Q1, Q2…), a veces mezclando varias en un párrafo.

## Meta

Primera meta: **un MP4 procesado con el efecto de visual drifting que se vea bien**, hecho con una aplicación que corre solo en la computadora del usuario. Blender, el tracking de cámara y los efectos 3D quedan para después.

## Decisiones tomadas

| Tema | Decisión |
|---|---|
| Resultado | Archivo MP4 procesado. Uso **no comercial**. |
| Formato | Horizontal 1920×1080; verticales quizá después. El render final sale a la resolución y cuadros por segundo del clip original. |
| Calidad del render | Se recomendó calidad Max siempre en el render final; el usuario solo confirmó "1080" y no objetó Max. |
| Dónde corre | Todo local. Nada de Drive ni de servicios externos. |
| Flujo | Todo desde la aplicación: importar el video, calcular ahí mismo la profundidad, ver el efecto, ajustar sliders en tiempo real y generar el MP4. Sin comandos de terminal para el usuario. |
| Quién genera el MP4 | Python, con el mismo shader que la vista previa. |
| Profundidad | Por cuadro, con Video Depth Anything y xformers. Si un video ya se procesó, se reutiliza su profundidad. |
| Modelo | Comparar Small y Base con el clip de prueba y quedarse con el mejor. Base es CC-BY-NC, permitido por ser uso no comercial; no está descargado ni medido. Si habrá selector de modelo se decide después de comparar. |
| Mapa de profundidad en pantalla | Solo se muestra si el usuario activa "Ver mapa de profundidad". |
| Tiempo del efecto | Avanza con el tiempo del video, no con el reloj. |
| Fijación de la mirada | Se elimina por completo (casilla, barra y `u_fix`, que queda en 1). La intensidad se maneja con Melting, Respiración y Velocidad. El usuario considera la Respiración esencial. |
| Paralaje sintético | En modo video el slider no aparece. |
| Ruido pegado a la pantalla ("vidrio de ducha") | La primera prueba va sin compensar el movimiento de cámara. Según cómo se vea, se decide si se compensa. |
| Clip de prueba | Con movimiento suave de cámara y profundidad. Se empieza con el de los pinos (ver "Clips"). |
| Resultado en la aplicación | Al generar, el MP4 se reproduce ahí mismo. |
| Archivos | El código va en git. Los videos importados, sus profundidades y los MP4 generados van en `D:\drifting-video\videos` (`VIDEOS_DIR` en `app/config.py`; antes estaban en `videos/` dentro del repo, se movieron el 2026-11-22). Las pruebas generadas por agentes y sus encargos van en `D:\drifting-video\pruebas`. El entorno de Python y los modelos se quedan en `D:\drifting-video`, fuera de git. No usar el nombre `medios/`. |
| Audio | Si el clip trae audio, el MP4 final lo conserva. Se le informó al usuario; no respondió. |
| Forma de la aplicación (2026-11-15) | Aplicación de escritorio, **no aplicación web** (que no corra en el navegador). HTML para la interfaz sí está permitido; el usuario corrigió que nunca rechazó HTML. La tecnología concreta sigue abierta (Q36). |
| Fotos (2026-11-15) | Las fotos entran en la misma aplicación; no se quedan fuera. |
| Primer entregable (2026-11-15) | Antes de la interfaz: profundidad del clip de los pinos con Small y Base, comparadas a la vista. |
| Small o Base (2026-11-15) | Decide el usuario viendo la comparación. |
| Ajustes por clip (2026-11-15) | Los valores de los sliders se guardan solos por clip. |
| Selectores de vista previa (2026-11-15) | Calidad y resolución se conservan en la vista previa; el render final siempre sale en Max y a resolución original. |
| Meta de tamaño (2026-11-15) | 1080p. Los clips suelen durar unos 15 s y 30 s como máximo (el usuario corrigió el minuto que dijo antes). 4K después. |
| Tecnología (2026-11-15) | Python con `pywebview`: ventana nativa con WebView2 e interfaz en HTML que reutiliza index.html. Python calcula la profundidad y genera el MP4 con `moderngl` usando el mismo shader. Registrado en [docs/adr/0004-app-de-escritorio-con-pywebview.md](docs/adr/0004-app-de-escritorio-con-pywebview.md). Sin probar en esta máquina. |
| index.html (2026-11-15) | La app lo reemplaza (se conserva [index.html](index.html) como referencia). Arranque mediante `VisualDrifting.exe` (lanzador nativo WinExe compilado con `csc.exe`, sin consola negra, que ejecuta el entorno de `D:\drifting-video`). |
| Fotos en la app (2026-11-15, Q47) | Modo foto integrado: calcula profundidad local con `VideoDepthAnything` (`T=1`), conserva paralaje sintético y genera render final MP4 (duración elegible, 15 s por defecto, 30 fps, lado largo 1920 px manteniendo proporción). |
| Vista previa empaquetada (2026-11-18, Q41) | Tras calcular la profundidad por cuadro se genera un video empaquetado temporal (color arriba, mapa de profundidad abajo, 8 bits) solo para la vista previa. El render final usa los EXR float en Python con `moderngl`. |
| Profundidad en modo foto (2026-11-18, Q42) | Se calcula en Python sin internet con el mismo Video Depth Anything (comprobado hoy que `forward()` acepta una sola imagen con `T=1` sin descargar otro modelo). |
| Fijación y paralaje sintético (2026-11-18, Q44) | Se elimina la fijación en ambos modos; el paralaje sintético queda solo en modo foto. |
| Clips de más de 30 s, verticales o >1080p (2026-11-18, Q45/Q49) | Se aceptan mostrando aviso y tiempo estimado antes de procesar; el render final conserva resolución y fps originales. |
| Audio del clip (2026-11-18, Q48) | Si el clip de entrada trae audio, el render final lo conserva en AAC. |
| Mapa de profundidad manual (2026-11-18, Q50) | Se elimina de la interfaz de la app en esta versión. |
| Comparación Small vs. Base (2026-11-18, Q51) | Comparar mapa de profundidad + primer render final de ambos modelos en `mixkit-50847-avance-bosque.mp4` antes de elegir modelo por defecto. |
| Modelo por defecto (2026-11-20) | **Base**, elegido por el usuario viendo `comparacion_render_small_vs_base.mp4`. Los elementos nuevos arrancan con Base; los ya importados conservan el modelo con el que se calculó su profundidad. Small sigue en el selector. |
| Vidrio de ducha (2026-11-20) | Al usuario no le molesta en el clip de los pinos. No se construye compensación de cámara. |

## Preguntas abiertas (retomar aquí)

> **2026-11-18:** Entrevista cerrada (Q40–Q51 resueltas tras aprobación directa del usuario para construir la app completa y el ejecutable). Lo que sigue abajo sobre Q29 y Q30 queda como historial.

**Q29 – Forma de la aplicación.** El usuario dijo que **no quiere HTML** y mencionó Rust sin estar seguro. Se le explicó que las aplicaciones de escritorio en Rust que probablemente vio (Tauri) dibujan la interfaz con HTML. Recomendación pendiente de respuesta: una sola aplicación en Python con ventana nativa (vista previa, los mismos sliders, botón "Generar video"), sin HTML ni Rust. Ventaja: un solo programa, sin servidor ni video empaquetado, y la vista previa usa el mismo shader que el render. Se propuso Qt (PySide6) con `moderngl`; **esa combinación no se ha probado en esta máquina** y comprobarla sería el primer paso.

**Q30 – Fotos.** Recomendación pendiente de respuesta: la aplicación nueva es solo para video e [index.html](index.html) queda como la versión de fotos. Esto cambiaría lo acordado antes (una sola página con selector de foto y video). Ojo: quitar la fijación también aplica a la página de fotos, así que "sin tocar" tendría esa excepción; hay que aclararlo con el usuario.

Si Q29 se acepta, quedan sin efecto tres cosas que se discutieron para la versión web: el servidor local con `iniciar.cmd`, el video empaquetado (color arriba, profundidad abajo) y exportar los ajustes a un `.json`.

## Ramas sin visitar

- Orden de construcción y primer entregable (por ejemplo: profundidad del clip con Small y Base para compararlas a la vista, antes de la interfaz).
- Cómo se comparan Small y Base y quién decide.
- Si los ajustes de los sliders se guardan por clip.
- Si la vista previa conserva los selectores de calidad y resolución.
- Cómo se arranca la aplicación (doble clic, como el `iniciar.cmd` del dictado del usuario).
- Qué pasa con videos largos o de otra resolución (solo se midió 960×540 y 70 cuadros).

## Clips de prueba descargados

En `D:\drifting-video\videos\_clips-prueba\` (fuera de git; movidos desde `D:\drifting-video\clips\` el 2026-11-21 y de `videos/` del repo a D: el 2026-11-22). La app los importa a la biblioteca cuando está vacía. Los dos son 1920×1080, H.264.

| Archivo | Contenido | Duración | Cuadros/s | Audio | Fuente |
|---|---|---|---|---|---|
| `mixkit-50847-avance-bosque.mp4` (71 MB) | La cámara avanza despacio entre pinos; paralaje constante. **Primer clip de prueba.** | 23.7 s | 23.976 | No | [Mixkit 50847](https://mixkit.co/free-stock-video/the-camera-slowly-slides-into-the-tranquil-forest-on-a-50847/), licencia gratuita de Mixkit |
| `pexels-6304686-paneo-bosque.mp4` (20 MB) | Paneo desde un tronco que tapa casi todo el cuadro hacia un bosque con el sol de frente. Segunda prueba. | 27.7 s | 29.97 | AAC | [Pexels 6304686](https://www.pexels.com/video/pan-shot-of-the-trees-and-sunlight-in-the-forest-6304686/), licencia de Pexels |

Se revisaron tres cuadros de cada uno (inicio, mitad y final). El usuario no los ha visto.

## Datos comprobados en sesiones recientes

- (2026-11-12) El entorno `D:\drifting-video\Video-Depth-Anything\.venv` ocupa 4.6 GB y el modelo Small 112 MB.
- (2026-11-12) Espacio libre: C: 28 GB (eran 41 GB el 2026-11-11; no se investigó la causa), D: 332 GB.
- (2026-11-12) `u_fix` multiplica el melting ([index.html:156](index.html#L156)), la respiración y el paralaje ([index.html:178-179](index.html#L178-L179)); la lógica del ratón está en [index.html:442-447](index.html#L442-L447) y [index.html:490-492](index.html#L490-L492).
- (2026-11-12) No hay `python` en el PATH de esta PC. Para ejecutar Python se usa `uv run` o el intérprete de un entorno.
- (2026-11-18) **Sentido de la profundidad verificado visualmente** en `davis_rollercoaster_depths.npz` (cuadro 0): cielo = `0.0` (negro), estructuras más cercanas = `6.05` (blanco). Valor alto = cerca; coincide con el shader sin invertir.
- (2026-11-18) **Modo foto con Video Depth Anything verificado** en [7076054_large_1609566191.jpg](7076054_large_1609566191.jpg): `VideoDepthAnything.forward()` acepta `T=1` directamente (3.92 s incluyendo warmup de CUDA; mapa limpio; diferencia media normalizada de 0.029 frente a 32 cuadros rellenados). No hace falta descargar un segundo modelo.
- (2026-11-18) **Instalación y modelo Base:** instalados `pywebview==6.2.1` y `moderngl==5.13.0` en `.venv`; descargado `video_depth_anything_vitb.pth` (437 MB).
- (2026-11-18) **App construida y compilada:** `app/` (shader compartido [app/shaders/drifting_core.glsl](app/shaders/drifting_core.glsl), [app/depth_worker.py](app/depth_worker.py), [app/render_worker.py](app/render_worker.py), [app/server.py](app/server.py), [app/main.py](app/main.py), [app/ui/](app/ui/index.html)) y lanzador nativo `VisualDrifting.exe` (compilado con `csc.exe`, arranca ventana `Visual Drifting` con `pythonw` + `LocalMediaServer` sin errores en `videos/app.log`).
- (2026-11-18) **Modo foto E2E (`7076054-large-1609566191`, 2000×1500):** profundidad `vits` en 1.71 s (322.7 MiB VRAM); render final `1920×1440` a 30 fps (450 cuadros, calidad Max) en **12.29 s**; orientación y color verificados visualmente.
- (2026-11-18) **Small (`vits`) vs. Base (`vitb`) en `mixkit-50847-avance-bosque` (1920×1080, 569 cuadros, 23.73 s):**
  - `vits`: profundidad (1280×720, 569 EXRs + `preview_packed.mp4`) en **87.3 s** (2,774.8 MiB VRAM pico); render final 1920×1080 Max en **24.20 s**.
  - `vitb`: profundidad en **116.68 s** (5,410.9 MiB VRAM pico); render final 1920×1080 Max en **24.45 s**.
  - Comparativas lado a lado guardadas en `videos/comparacion_small_vs_base/`. Base define con más nitidez las ramas finas y los contornos.
- (2026-11-18) **Audio AAC y segunda prueba (`pexels-6304686-paneo-bosque`, 831 cuadros):** profundidad `vits` en **127.88 s** (2,774.8 MiB VRAM pico); prueba de render con `--max-frames 72` conservó stream AAC (`ffprobe`: h264 + aac).

## Sin verificar

- Interacción manual completa dentro de la ventana de escritorio (mover sliders en tiempo real, scrub en vista previa WebGL2, diálogo nativo de importación y botones de historial).
- Clips reales >30 s, verticales o >1080p (el código de avisos y dimensionado está implementado, sin clip real de ese tipo probado).

## Cambios fuera del proyecto hechos en esta sesión

- **Skills de Matt Pocock** instaladas en `~/.claude/skills/` desde el repo `mattpocock/skills` (commit `5863806`): `domain-modeling`, `grill-with-docs` y `grill-me`; `grilling` ya estaba al día. Pendiente del usuario: desactivar en claude.ai las copias viejas (`anthropic-skills:grilling`, `anthropic-skills:domain-modeling`, `grill-with-docs` y su `grill-me` en español), que se sincronizan solas.
- **Dictado (voz):** se agregaron palabras y correcciones a `~/.voz/vocabulario.md` y se dejó [.claude/voz.md](.claude/voz.md) solo con términos del proyecto. La lista que recibe Whisper en este workspace mide 508 de 600 caracteres.
- Pregunta al usuario sin responder: agregar `"GLOSSARY.md"` a la lista `GLOSARIOS` de `~/.voz/voz.py` (línea 39), porque la `domain-modeling` nueva escribe el glosario en ese archivo y el dictado no lo lee.

## Skills sugeridas

- `grilling`: para continuar la entrevista desde Q29.
- `domain-modeling`: al cerrar Q29 y Q30, y cada vez que se fije un término o una decisión de fondo, actualizar [docs/GLOSSARY.md](docs/GLOSSARY.md) y [docs/adr/](docs/adr/) en el momento. El usuario pidió que el contexto se guarde así.
- `handoff`: al cerrar la siguiente sesión.
