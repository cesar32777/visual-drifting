# Handoff de continuación: efecto "visual drifting" en video

Fecha: 2026-11-11. Estado al cierre de la sesión de evaluación e instalación. Sirve para retomar el trabajo en una sesión nueva.

> **Actualización 2026-11-12:** las secciones "Siguiente paso" y "Skills sugeridas" quedaron sustituidas por [HANDOFF_APP_VIDEO.md](HANDOFF_APP_VIDEO.md). El resto (entorno, mediciones, correcciones) sigue vigente.

## Meta

Llevar a video el efecto de *melting* con profundidad que hoy funciona sobre foto fija en [index.html](index.html). El usuario eligió Blender porque no tiene After Effects y quiere un entorno open source. Sus videos serán tanto de cámara fija como con movimiento (zoom, paralaje).

Documentos existentes, no repetidos aquí:

- [README.md](README.md) y [DESARROLLO.md](DESARROLLO.md): uso, diseño y mediciones del efecto web.
- [HANDOFF_BLENDER.md](HANDOFF_BLENDER.md): propuesta original de arquitectura. **Tiene errores**; léela junto con la sección "Correcciones" de este documento.

## Qué quedó instalado y comprobado

Todo se verificó ejecutando los comandos, no solo leyendo.

| Componente | Versión y ubicación |
|---|---|
| Blender | 5.3.0 en `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe` (no está en el PATH) |
| Repo del modelo | `D:\drifting-video\Video-Depth-Anything` |
| Entorno de Python | 3.12.16 en `D:\drifting-video\Video-Depth-Anything\.venv` |
| PyTorch | 2.11.0+cu128; CUDA detecta la RTX 3060 |
| xformers | 0.0.35 |
| Pesos | `checkpoints\video_depth_anything_vits.pth` (Small, 111 MB, Apache-2.0) |
| Ya estaban | ffmpeg 8.1.2, git, uv 0.13.7, driver NVIDIA 610.88 (2026-07-21) |

Equipo: RTX 3060 de 12 GB, 64 GB de RAM, Ryzen 5 5600X. C: tiene unos 41 GB libres y D: unos 331 GB; lo pesado va en D:.

Detalles del entorno que no son obvios:

- **matplotlib está fijado en 3.8.4 a propósito.** Con 3.9 o superior el repo termina la inferencia pero falla al guardar el video (`cm.get_cmap` ya no existe). No lo actualices.
- **Las demás dependencias son más nuevas que las de `requirements.txt`** (el repo pide torch 2.1.1 y numpy 1.24.0; hay torch 2.11.0 y numpy 2.5.4). Funciona.
- **Cada corrida imprime un error de que falta `triton`.** Es inofensivo.
- **`UV_CACHE_DIR`** se pasó por comando apuntando a `D:\drifting-video\uv-cache`; no es variable persistente. Úsala en cualquier `uv pip` nuevo para no llenar C:.
- **No se descargaron los modelos Base ni Large**: son CC-BY-NC (no comerciales) y Large pide más VRAM de la disponible.

## Cómo generar profundidad de un video

Hay que ejecutarlo con el repo como directorio actual, porque `run.py` usa rutas relativas:

```powershell
cd D:\drifting-video\Video-Depth-Anything
.\.venv\Scripts\python.exe run.py --encoder vits --input_video <video> --output_dir <carpeta> --save_exr
```

- Salida: `<nombre>_src.mp4`, `<nombre>_vis.mp4` y, con `--save_exr`, un EXR por cuadro con canal `Z` en float32. `--save_npz` guarda todo en un solo archivo.
- La profundidad es **relativa y sin normalizar**: en el video de ejemplo va de 0 a 7.56. Hay que normalizarla por clip (mínimo y máximo globales) antes de pasarla al shader, que espera 0–1 con 1 = cerca.
- El modelo procesa ventanas de 32 cuadros y avanza 22 cuadros nuevos por bloque.
- Valores por defecto: `--input_size 518`, `--max_res 1280`, fp16.

## Mediciones de rendimiento

Mismo video de ejemplo del repo (70 cuadros, 960×540), modelo Small, fp16. Una sola corrida por variante.

| | Sin xformers | Con xformers 0.0.35 |
|---|---|---|
| Memoria asignada por PyTorch (pico) | 8,051 MiB | 2,726 MiB |
| Aumento en `nvidia-smi` | 9,885 MiB | 3,448 MiB |
| Inferencia por bloque | 6.2 s | 1.5 s |

- La profundidad de ambas variantes difiere en promedio un 0.004 % del rango (99 % de los píxeles por debajo del 0.05 %).
- La causa de la lentitud original era la atención "ingenua" del repo, que construye la matriz completa. Sustituirla en memoria por `F.scaled_dot_product_attention` dio casi lo mismo que xformers (3,225 MiB y 1.6 s por bloque). Con xformers instalado esa sustitución ya no hace falta.
- Extrapolación no medida: un minuto de video a 30 fps serían unos 2 minutos de inferencia.
- Scripts de medición en [herramientas/medicion/](herramientas/medicion/) (movidos desde `D:\drifting-video\medicion\` el 2026-11-21): `medir_vram.py` (lanza `run.py` y reporta memoria y tiempo; con `--sdpa` aplica la sustitución) y `comparar_npz.py` (compara dos salidas de profundidad).

## Correcciones a HANDOFF_BLENDER.md

- **Portar el shader no es cambiar la línea `#version`.** Blender 5.0 eliminó la creación de shaders desde fuente GLSL directa y 5.3 usa Vulkan por defecto en Windows. El cuerpo de `FS` se conserva, pero uniforms, samplers y entradas se declaran con `GPUShaderCreateInfo`.
- **`min(Z_proxy, Z_IA)` no es directo.** La profundidad del modelo es relativa y el pase Z de Blender es métrico; hay que alinear escala y desplazamiento por toma.
- **"EEVEE / OSL" no existe.** OSL solo corre en Cycles.
- **La Opción B pierde "seguir formas".** Los nodos de material no leen mipmaps; `tL` y `tD` de `flow()` necesitarían copias pre-desenfocadas del video.
- **"Acumular el Vector Pass" contradice el diseño.** [DESARROLLO.md](DESARROLLO.md) descartó la advección con estado porque acumula error.
- **El tracking no es "100% programable".** Exige colocar y depurar marcadores a mano y modelar el proxy por toma. Es una etapa opcional, solo para clips con cámara en movimiento.
- **Riesgo que el handoff no menciona:** `tL` y `tD` se normalizan (`tL /= length(tL) + 0.06`), así que en zonas planas la dirección la decide el ruido del video y puede temblar cuadro a cuadro. Es una hipótesis sin probar.

## Comprobado en Blender 5.3

- El módulo `gpu` funciona sin interfaz (`blender -b`) si se llama antes a `gpu.init()`. Sin esa llamada lanza `SystemError`.
- Backend activo: Vulkan, sobre la RTX 3060 con el driver 610.88.
- `gpu.types.GPUOffScreen(64, 64)` y `GPUTexture((64, 64), format='RGBA16F')` se crean bien en ese modo.
- `GPUTexture` expone `mipmap_mode`, `filter_mode`, `extend_mode` y `anisotropic_filter`, pero ningún método para generar mipmaps. El desenfoque que hoy da `textureLod` habrá que resolverlo con texturas pre-suavizadas o pasadas de reducción.

## Sin verificar

- Que Blender 5.3 importe los EXR de profundidad.
- Videos más largos o de más resolución que el de ejemplo (70 cuadros, 960×540).
- Los modos `--fp32` y `--metric`, y otros valores de `--input_size` o `--max_res`.
- Si la profundidad parpadea a la vista: solo se comprobó que los archivos se generan, nadie miró el video.
- El sentido de la profundidad (si el valor alto es cerca).
- Si el "vidrio de ducha" (ruido pegado a la pantalla) y el temblor del flujo se notan con material real.
- Si el pase Vector de EEVEE sirve en 5.3.
- El *camera solve* de Blender con tomas que tienen zoom (distancia focal variable).

## Siguiente paso

Orden que se recomendó; el usuario no lo ha aprobado ni rechazado, y ninguno de estos pasos está hecho:

1. Probar un video en la página actual: usar un `<video>` como textura en [index.html](index.html). Muestra si el ruido fijo y el temblor del flujo son un problema real antes de invertir en Blender.
2. Generar la profundidad de un clip real del usuario y revisarla a la vista.
3. Script de Blender con el módulo `gpu`: secuencia de cuadros más secuencia de profundidad, shader, secuencia de salida y ffmpeg. Sin tracking.
4. *Camera solve* y geometría proxy, solo para los clips con cámara en movimiento y solo si el ruido fijo molesta.

En los pasos 2 y 3 Blender actúa solo como host de GLSL; se justifica por el paso 4 y por los efectos 3D futuros.

## Estado del workspace

- La raíz del repo es esta carpeta (`test\`), rama `main`, con remoto `origin` en GitHub. Las carpetas vecinas de `Documents\cesar` quedan fuera del repo.
- Esta PC no tiene nombre ni correo de git configurados, ni `gh` instalado. El push pide iniciar sesión en GitHub desde una terminal del usuario.
- Otra sesión creó `test\.claude\settings.local.json` con permisos para ejecutar el Python del entorno. No está en `.gitignore`.
- Las preferencias de trabajo del usuario están en su `CLAUDE.md` global: tono directo, verificar ejecutando, no convertir preguntas en planes, soluciones mínimas.

## Skills sugeridas

- `run`: para abrir y probar [index.html](index.html) cuando se haga el paso 1.
- `anthropic-skills:grill-me`: solo si el usuario quiere fijar el plan completo antes de construir.
- `handoff`: al cerrar la siguiente sesión.

## Fuentes

- Notas de Blender 5.3: https://developer.blender.org/docs/release_notes/5.3/
- Cambios de API de Python en Blender 5.0: https://developer.blender.org/docs/release_notes/5.0/python_api/
- Video Depth Anything: https://github.com/DepthAnything/Video-Depth-Anything
