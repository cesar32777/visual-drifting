# Handoff 2026-12-05 — enjambre de efectos para el clip «tipo Loka»

Sesión cortada por el tope de contexto a las 20:45. El Manager es Fable 5.2 con la skill `harness:orquestador-agentes`; el estado vivo está en `.orchestrator/task.md` (leer eso primero), el plan en `.orchestrator/implementation_plan.md` y la evidencia en `.orchestrator/walkthrough.md`.

## Pedido de César (literal)
- «estuviera bien ya poder juntar todo en un solo clip, con todos los efectos. tipo un clip como los que hace loka»
- «solo aplicamos visual acuity y diffraction. los hacemos como los efectos de la wiki»
- «pero pon a muchos agentes a trabajar, neon y opus vamos a lograrlo / lo que se te ocurra / que falte / y haga que se vea mejor / las tareas más difíciles a fable» y «modo swarm».
- Vocabulario: siempre el de PsychonautWiki, verificado leyendo la página (no de memoria).

## Reglas que aplican
`AGENTS.md` y `~/.claude/CLAUDE.md`. En particular: cero commits o pushes sin OK explícito (uno por commit, con `git diff --stat`); lo pesado en `D:/drifting-video/pruebas/`; una sola GPU, renders bajo `D:/drifting-video/gpu.lock`; workers `opus` + `high`, lo más difícil a `fable` (autorizado por César el 2026-12-05); Neon solo escribe dentro de su `--cwd` y no puede usar la web (memoria `neon-limites-modo-sin-pantalla`).

## Hecho y verificado
- Commits `82dd261` y `d3219e5`, ya en `origin/main` (Environmental patterning en el glosario; handoffs en `docs/handoffs`).
- T61 app real en pywebview: 3/3. T67 brechas contra Loka y T69 nombres del wiki: `D:/drifting-video/pruebas/2026-12-05-brechas-loka/BRECHAS.md` y `NOMBRES_WIKI.md`.
- T63a mensajes del candado: integrado en main (`app/pase_worker.py`), prueba corrida por el Manager.
- T65 Color shifting: integrado en main, 5/5 criterios, vista previa WebGL2 comprobada (60 fps, sin errores). Láminas enviadas a César.

## Commits del cierre (2026-12-05, con OK de César; SIN push)
Color shifting (ADR 0010), mensajes del candado, glosario + ADR 0005, y este handoff. César también dijo que sí a **rehacer Diffraction** (más fuerte, menos azul, menos lecturas por píxel) antes de meterla al clip; Visual acuity suppression se integra como está.

## Sin commit en main (lo que queda)
Solo T45 (`herramientas/posicion/` ×4): el Manager lo dejó fuera porque falta su verificación con la cadena completa (T62). El texto de abajo es de antes de los commits.
`git status`: `app/config.py`, `app/render_worker.py`, `app/shaders/drifting_core.glsl`, `app/ui/app.js` (T65); `app/pase_worker.py` (T63a); `herramientas/posicion/` ×4 (T45); `docs/GLOSSARY.md` y `docs/adr/0005-pila-de-efectos.md` (decisión de Visual acuity suppression y Diffraction); este handoff. Conviene proponerlos como commits separados por tema.

## Corriendo en segundo plano al cortar
- **T64** ya reportó (21:45) y NO está integrado: ver su línea en `.orchestrator/task.md`. Parche en `D:/drifting-video/pruebas/2026-12-05-vista-acuity-diffraction/codigo_T64.patch`. Visual acuity suppression cumple; Diffraction quedó a medias (débil y azulada) y en foto cuesta 1,99× el tiempo por cuadro. Recortes enviados a César.
- **T66** Environmental patterning (fable high), worktree `.claude/worktrees/agent-af555154bdd5e54c1`, estado en `D:/drifting-video/pruebas/2026-12-05-environmental-patterning/estado.log`. Esperado hasta ~22:40.
- Las revisiones programadas (CronCreate) se borraron al cortar: volver a crearlas para T64 (21:42) y T66 (22:42) según la fase 2, paso 8 de la skill.
- Servidor de vista previa detenido. Relanzar: `D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe D:/drifting-video/pruebas/2026-12-01-pase-desde-app/servir.py C:/anticesar/visual-drifting 8767`.

## Falta, en orden
1. Al reportar T64 y T66: revisar evidencia, guardar el parche en su carpeta de `D:` e integrar con `git apply --3way` (tocan los mismos 4 archivos que T65, ya integrado: habrá conflictos de líneas vecinas en `app.js`, `config.py`, `render_worker.py` y el paso 5 de `main()`). Comprobar cada uno en la vista previa (método en `walkthrough.md`, sección T65) y mandar los cuadros a César con `SendUserFile`.
2. T45 (luminarias): el parche ya está aplicado en main pero falta la verificación en contexto limpio y la consecuencia en ADR 0011. Hacerla con T62: cadena completa sobre otro clip con el paso `membrana` (opus high, GPU).
3. T63 resto: la ruta del candado en dos lugares (`app.config.GPU_LOCK` y `CANDADO` en `cadena_pase_posicion.py:70`) y el plazo que la app no puede cambiar. Ya no choca con T45.
4. Segunda tanda, de `BRECHAS.md` (línea «Segunda tanda» en `task.md`): T70 envolventes por efecto, T71 puntos que titilan y anillos en el punto de fuga, T72 flujo tipo túnel, T73 After images / Tracers (arquitectura con cuadros anteriores: fable), T74 Color tinting + Brightness alteration.
5. T68: clip de la calle con todos los efectos juntos.
6. Limpiar worktrees ya integrados: `neon-T63a` (y su rama), `agent-aaf72ec7086b31c9c` (T65), `agent-a89d0851f55e73a8d` (T45, después de T62). Los parches están guardados en `D:`.

## Decisiones tomadas
- Tercer bloque de la pila: Visual acuity suppression y Diffraction en lugar de desenfoque radial y aberración cromática (ADR 0005, consecuencia «Bloque de lente», sin commit).
- Color shifting se aplica después de Geometry (también tiñe el patrón), como dice el ADR 0010.
- El paso `membrana` queda encendido por defecto en la cadena (`--sin-membrana` lo apaga y da salida idéntica a la de antes).

## Pendiente de respuesta de César
- OK de commit para lo listado arriba.
- Brecha 1 de Loka: propuse envolventes simples por efecto (calma, ráfaga, pico) en vez de keyframes; el ADR 0010 había pospuesto los keyframes. No contestó.
- Si el bloque «lente» cambia de nombre ahora que no es de cámara.
- Fachada izquierda: repetir malla actual contra T49 sobre el pase de hoy antes de integrar T49. No contestó.
- Sin ver por César: `lado_a_lado.mp4` y `suelo_lejano_x3.mp4` de T60 (puntos sueltos del fondo).

## Skills sugeridas
`harness:orquestador-agentes` (el Manager), `domain-modeling` (si cambia el glosario o un ADR).
