# Handoff — 2026-12-06 noche / 07: relieve como filtro, Respiración, relieve de Geometry y la pila completa

Reglas: `AGENTS.md` + `~/.claude/CLAUDE.md`. Commit solo con OK explícito de César tras `git diff --stat` (Bash + heredoc). Una GPU: candado `mkdir D:/drifting-video/gpu.lock` / `rmdir`. Estado del orquestador: `.orchestrator/task.md` (secciones «Sesión 2026-12-06 noche» y «Lote 2026-12-06 noche 2»).

## Hecho (con commit y push)
- `b5cd4be`: Visual acuity enhancement = filtro de imagen en todo el cuadro (T85); Forma (normales) aparte con el pase de Marigold (T82, T84). ADR 0005 y GLOSSARY.
- `97bac55`: Respiración (T86 medición, T87 efecto): el relieve sube y baja lento, fijo a las superficies (`rspAmt`, `rspPeriod`, `rspZones`). La hinchazón vieja pasa a llamarse Hinchazón en el glosario.
- Antigravity: `permissions.allow` acotado en `~/.gemini/antigravity-cli/settings.json` (ver memoria `usar-agentes-neon`); los dos Neon de T87 se cayeron por un permiso negado en headless.

## Integrado en main SIN commit (pedir OK al retomar)
- **T88, relieve de los patrones** (solo `app/shaders/drifting_core.glsl`, +65 −15) y su consecuencia en `docs/adr/0005-pila-de-efectos.md`. Main = worktree (0 px en c100 con geo_rl, geoeco_rl y rl). César lo vio y pidió integrarlo sabiendo dos peros: parpadeo absoluto ×3 y escalones de 2×2 px en los bordes. Medidas: `D:/drifting-video/pruebas/2026-12-06-relieve-geometry/LEEME.md`. Mensaje propuesto: «Relieve de los patrones: Geometry y el eco ganan relieve y respiran (ADR 0005)». Después: limpiar el worktree `agent-af4fee690151862ff` y su rama, y proponer el push.

## Resultados para decidir
- **T68, la calle con todos los efectos** (`D:/drifting-video/pruebas/2026-12-06-calle-todo/LEEME.md`, `contactos.jpg`, dos MP4): satura. Geometry y el eco tapan el relieve, Diffraction quema los bordes. Dibujo 11,0 ms (5,0×), cuadro completo 21,6 ms (1,93×): con todo encendido no llega a 60 FPS a 1280×720 (sin medir en el navegador).
- **T86**: el relieve de Loka no pulsa; solo el pasto de Josie 023 late (~1,6 s en una ola de ~9 s). `D:/drifting-video/pruebas/2026-12-06-respiracion-loka/RESULTADO.md`.

## Pendiente de César (preguntado, sin respuesta)
1. **T70, ritmo en el tiempo**: propuesta, un selector «Ritmo» por efecto (constante / ráfagas con semilla / pico hacia un momento del clip), automático, sin línea de tiempo (ADR 0010 pospuso los keyframes). Es la brecha n.º 1 contra Loka y T68 lo confirma.
2. **T89, repetición simétrica de la textura del adoquín**: propuesta, un trozo del suelo repetido en espejo (caleidoscopio) pegado al piso con el pase de posición y mezclado con el original.
3. Si corregir el temblor y los escalones de T88.
4. Borrar de `D:` las 14 carpetas ya copiadas a Drive (`D:/drifting-video/pruebas/2026-12-06-archivo-drive/LEEME.md`), cuando Drive no tenga nada pendiente.
T70 y T89 tocan el shader: van en serie, después del commit de T88.

## Sin verificar
- FPS de Respiración y de la pila completa en el navegador de César; la tarjeta de Respiración en pantalla.
- Render desde el botón de la app de escritorio (pywebview) con los efectos nuevos.
- T88 en la foto, en los modos Hex y Caleidoscopio, y en Geometry sin pase de posición.
- Pendientes viejos: el worktree T64e (`agent-a394b586f90b01b97`) sigue bloqueado; los índices de T79 (`D:/drifting-video/pruebas/2026-12-06-compilacion-josie/RESUMEN.md`).

## Vista previa
`D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe scripts/servir.py C:/anticesar/visual-drifting 8767` con cwd `D:/drifting-video/pruebas/2026-12-06-relieve-v5` (ítems calle con normales y foto).

## Skills sugeridas
- `orquestador-agentes`: T70 y T89 con workers (Neon cuando el cómo esté resuelto).
- `grilling` o `domain-modeling`: definir T70 y T89 con César y escribir su ADR.
- `revision-visual`: si hay varias láminas o MP4 que aprobar.
