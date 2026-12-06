# Directivas de Operación del Proyecto — Visual Drifting

El efecto de drifting sobre fotos y video, con profundidad, Geometry y (en video) tracking de cámara con Blender. Aquí van solo las reglas. Las decisiones están en `docs/adr/`, los términos en `docs/GLOSSARY.md` y cada prueba en el `LEEME.md` de su carpeta en `D:`. Los pendientes de cada sesión van en el handoff, en `docs/handoffs/AAAA-MM-DD-<tema>.md`, dentro del repo.

## 0. Alcance de escritura
- **Partes del repo:** `index.html` es la versión de fotos en el navegador; `app/` es la app de escritorio de video (pywebview, [ADR 0004](docs/adr/0004-app-de-escritorio-con-pywebview.md)); `herramientas/` guarda los scripts de prueba que se quedan; `launcher/` arma `VisualDrifting.exe`.
- **Un solo shader:** el patrón vive en `app/shaders/drifting_core.glsl`. La vista previa, el render y el futuro add-on de Blender lo leen de ahí; no se hacen copias ([ADR 0003](docs/adr/0003-render-final-en-python-con-el-mismo-shader.md), [0006](docs/adr/0006-blender-entrega-pase-uv.md)).
- **Una decisión nueva o que cambia otra** se escribe como ADR, o se actualiza el ADR que corresponda en su sección Consequences. Los resultados de una prueba van al `LEEME.md` de su carpeta, no al ADR completo.
- **`docs/historial/`** guarda los handoffs viejos: se consultan, no se editan.

## 1. Git
Repo `cesar32777/visual-drifting`, rama `main`.
- **Pre-check, antes de tocar cualquier archivo:** `git fetch origin && git status --short --branch`. Si hay commits remotos, `git pull --ff-only`.
- **Cero commits o pushes autónomos:** todo commit requiere confirmación explícita previa con `git diff --stat`. Una confirmación vale para ese commit, no para los siguientes.
- **Mensajes de commit:** en español y con el ADR entre paréntesis cuando aplique, por ejemplo `(ADR 0006)`. En PowerShell 5.1, `git commit -F -` con here-string falla: usar Bash con heredoc.
- **Cierre:** `git status` con un resumen y proponer el push.

## 2. Estructura (repo + `D:`)

| Ruta | Dónde vive | Notas |
|---|---|---|
| Código, `docs/`, `herramientas/`, `launcher/` | Repo | |
| `D:/drifting-video/pruebas/<fecha>-<tema>/` | Solo en `D:` | Una carpeta por prueba con su `LEEME.md`: comandos, tablas, qué quedó sin verificar |
| `D:/drifting-video/pruebas/2026-11-24-mapa-de-piezas/clips/` y `D:/drifting-video/videos/` | Solo en `D:` | Clips de prueba; las fuentes y licencias están en `FUENTES.md` |
| `D:/drifting-video/Video-Depth-Anything/`, `D:/drifting-video/sam2/` | Solo en `D:` | Modelos, checkpoints y sus venvs |

- **Lo pesado** (videos, EXR, renders, MP4, `.blend`) y los prompts van a `D:/drifting-video/pruebas/`, nunca al repo ni a Temp.
- **Bajar un clip o un modelo nuevo requiere OK de César** (nombre, fuente y tamaño). Lo bajado se anota en `FUENTES.md`.
- **Archivos grandes:** no se leen completos; `grep -n` y rangos (tamaños medidos con `wc -l`, 2026-12-06). Ver «Archivos grandes» abajo.

## Contexto bajo demanda
- **Docs por sección:** `grep -n "^#" <doc>` para el índice y leer solo la sección que toque (`docs/GLOSSARY.md`, `LEEME.md` de las pruebas, handoffs). De `docs/adr/` se lee solo el ADR que toque, no todos.
- **`.orchestrator/task.md`:** solo lo vigente (abierto, en curso, lote actual y notas de GPU/limpieza). Lo cerrado va a `docs/historial-tareas.md` y los planes cerrados a `docs/historial-planes.md`; se consultan con `grep -n "T<n>"`, no se leen completos.
- **Handoffs:** el último de `docs/handoffs/`; los viejos están en `docs/historial/`.

## Archivos grandes (no se leen completos)
| Archivo | Líneas |
|---|---|
| `app/ui/app.js` | ~2187 |
| `app/render_worker.py` | ~894 |
| `app/shaders/drifting_core.glsl` | ~1388 |
| `app/ui/style.css` | ~964 |
| `herramientas/tracking/pase_uv.py` | ~1052 |
| `docs/adr/0011-reconstruccion-densa-con-pase-de-posicion.md` | ~18 KB |
| `docs/historial-tareas.md`, `docs/historial-planes.md` | historial, solo con `grep -n` |
| `LEEME.md` de las pruebas en `D:` (hasta ~266 líneas) | `grep -n "^#"` y la sección que toque |

No abrir EXR ni videos como texto.

## 3. Entorno y verificación
No hay `python` en el PATH: siempre con la ruta completa.

| Para qué | Ejecutable |
|---|---|
| App y Video Depth Anything | `D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe` (app: `-m app`, o `iniciar_debug.cmd`) |
| SAM 2, `herramientas/tracking/comparar_pase_uv.py`, `lienzo_uv.py`, `herramientas/piezas/` | `D:/drifting-video/sam2/.venv/Scripts/python.exe` |
| Tracking y pase UV (`herramientas/tracking/pase_uv.py`) | `"C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" -b --factory-startup --python <script> -- <args>` |

- **GPU:** hay una sola RTX 3060 de 12 GB. SAM 2 (con picos de ~11,5 GB), Video Depth Anything y los renders de Blender corren de a uno, nunca en paralelo. Lo que tarde más de unos 2 minutos va en segundo plano, con su log en la carpeta de la prueba.
- **Verificar ejecutando, no leyendo:** un cambio al shader o a la app se comprueba en la app o en la vista previa. Un cambio a `herramientas/` se comprueba corriéndolo sobre un clip y midiendo. Decir siempre qué se probó y qué no.
- **Vista previa de la UI en el navegador:** entrada `vista-previa-ui` de `.claude/launch.json`, puerto 8765.
- **Subagentes:** el modelo y el `effort` de cada uno salen de la tabla de §3 de la skill global `orquestador-agentes` (`~/.claude/skills/orquestador-agentes/SKILL.md`), siempre explícitos en la llamada. Arrancan en frío: el brief lleva archivos exactos, la carpeta de `D:` de la prueba, el formato de salida y la condición de cierre.
