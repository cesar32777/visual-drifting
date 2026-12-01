# Handoff: Visual Drifting, pase de posición (ADR 0011), cierre del 2026-12-01

Repo `C:/anticesar/visual-drifting`, rama `main`. Reglas: `AGENTS.md` del repo y `~/.claude/CLAUDE.md`.
El estado por tarea está en `.orchestrator/task.md` (T40–T47), los criterios en `.orchestrator/implementation_plan.md` y la evidencia en `.orchestrator/walkthrough.md`. Este documento no los repite.

## Cómo trabaja César en esta línea
- Orquestador (`~/.claude/skills/orquestador-agentes/SKILL.md`, se lee como archivo): **todo el trabajo va a agentes `opus` con `effort: "high"`**, en worktree; el Manager solo integra, verifica barato y decide casos especiales.
- Commits y push: uno por uno, con `git diff --stat` y OK explícito.
- GPU: candado `D:/drifting-video/gpu.lock` (`mkdir` / `rmdir`).
- Términos: **luminarias redondas** (no globos).

## Hecho hoy
- **T42, suavizado inferido:** integrado, commit `1334c82`, con push. Detalle en `D:/drifting-video/pruebas/2026-11-30-suavizado-malla/LEEME.md`, sección «Sobre la malla r5v3 de T43».
- **T40, cadena en un solo comando:** integrada, commit `b4a859c`, con push. Detalle en `D:/drifting-video/pruebas/2026-12-01-cadena-pase-posicion/LEEME.md`.
- **T46, normal lisa (prueba):** hecha, sin integrar. `herramientas/posicion/normal_lisa.py` está sin commit en el worktree `.claude/worktrees/agent-addfaa7e6958d28c0` (no borrarlo). Detalle en `D:/drifting-video/pruebas/2026-12-01-normal-lisa/LEEME.md`.
  - Quita el picado y el parpadeo de la fachada izquierda; no quita los motivos deformados ni las zonas sin patrón. Deja las luminarias redondas grises.
  - `geometry/forzado.mp4` es un diagnóstico (plano lateral forzado en toda la escena): por eso su suelo sale en franjas. No es una variante candidata.

## Pruebas terminadas, sin integrar ni decidir
- **T47, «UV virtual» completo** (posición y normal sobre 12 planos del mundo; la malla detallada manda donde se aparta más de 3σ del ruido del estéreo). Terminó después del cierre; César no ha visto el resultado.
  - Código sin commit en `.claude/worktrees/agent-a2367fc6dafa323e6` (`superficie_lisa.py`, `pase_lisa.py`; no borrarlo). Detalle en `D:/drifting-video/pruebas/2026-12-01-posicion-lisa/LEEME.md`.
  - Los motivos de la fachada izquierda quedan regulares y con bordes limpios, y el farol no cambia. A cambio el patrón se despega: el residuo de la fachada izquierda sube de 0,634/3,577 a 0,884/5,837. El parpadeo queda en 1,39 % (s16 daba 0,75 %), y la jamba y los escalones toman planos.
  - Las partes «ocultas por el mesh» que vio César son el fondo oscuro del patrón, con celdas grandes porque la pared está cerca; no son huecos de la malla (cobertura sin cambio).
  - Recortes: `recortes/fachada_izq_060.png`, `fachada_izq_155.png`, `farol_155.png`, `tira_fachada_izq_150_154.png`; video `geometry/lisa.mp4`.

## Pendiente, en orden
1. Mostrarle a César los recortes de T47 y que decida entre dejar la malla como está, la normal lisa (T46) o la superficie lisa (T47). Nada de T46 ni T47 está integrado ni decidido.
2. **Hallazgo de T40 sin tarea asignada:** el solve de cámara es frágil ante la recodificación. Sobre el `source.mp4` del item `calle` se queda con 115 puntos en vez de 156 y el pase sale peor (ruido de la fachada izquierda 15,5° contra 12,5°; residuo 0,621 contra 0,566). Sobre el clip original repite r5v3. Afecta a T41, porque la app trabaja con el clip recodificado. César lo sabe; no pidió plan.
3. T41: registrar el pase desde la UI (depende de T40, ya hecho).
4. T45, luminarias redondas: sigue bloqueado; código en `.claude/worktrees/agent-a8722298fdfbadf11` (no borrarlo).

## Sin verificar
- La cadena de T40 corrida desde `main` (solo se probó `--help`; las corridas fueron desde el worktree del worker), la app con el pase que deja, `--sin-suavizado`, otro clip.
- Ningún MP4 se vio completo en movimiento: todo se juzgó con recortes de cuadros sueltos.
- T42: la vista previa de la app solo se abrió en el cuadro 155.

## Sin respuesta de César
- Cuál de las tres opciones de la fachada izquierda se queda (ver Pendiente 1).

## Skills sugeridas
- `orquestador-agentes` (se lee como archivo), `harness:activar` si César lo pide, `revision-visual` si hay que enseñarle muchos recortes para aprobar.
