# Handoff — 2026-12-06 noche: normales (T81), relieve v5 (T82) y archivo de pruebas en Drive

Reglas: `AGENTS.md` + `~/.claude/CLAUDE.md`. Commit solo con OK explícito de César tras `git diff --stat` (Bash + heredoc). Una sola GPU: candado `mkdir D:/drifting-video/gpu.lock` / `rmdir`. Estado del orquestador en `.orchestrator/task.md` (sección «Lote 2026-12-06 tarde»).

## Hecho en esta sesión
- `ccf13eb docs(contexto)`, con push (main = origin/main). Es la fase 2 de la optimización de contexto, revisada: los puntos de los ADR volvieron a su texto original porque la versión resumida perdía decisiones. Solo cambia el estado (0008 y 0009 pasan a `superseded by 0011`, 0010 y 0011 a `accepted`). Se quitaron las 17 marcas «sin uso en código» del glosario, que eran falsos positivos de un grep literal; quedan Pase UV y Plano trackeado como «congelado». El diff anterior a la revisión está en `D:/drifting-video/pruebas/2026-12-06-optimizar-contexto/fase2-antes-de-revision.patch`. Las bitácoras de medidas siguen copiadas en los LEEME de `D:` (sección «Desde el ADR … (movido 2026-12-06)»), así que hay duplicado, y es inofensivo.

## Corriendo al cerrar (17:42); revisar su salida al retomar
- **T81**, Neon `neon-normales` (hc): compara Marigold y NormalCrafter en la calle. Carpeta: `D:/drifting-video/pruebas/2026-12-06-normales-modelos/` (`BRIEF.md`, `estado.log`, `metrics_*.json`; `RESULTADO.md` con `FIN` cuando termine). A las 17:35 esperaba el candado para NormalCrafter a 768 px, con plazo hasta las 18:05. La sesión anterior lo esperaba con `hc wait --children all --json`, y esa espera ya no existe: revisar `estado.log` y si existe `RESULTADO.md`.
- **T82**, worker opus medium, worktree `.claude/worktrees/agent-a92360a715a606c77` (rama `worktree-agent-a92360a715a606c77`, sin commit): relieve v5 desde el pase de normales. A las 17:40 el benchmark daba ×1,037 de dibujo con todos los efectos y ×1,13–1,15 de cuadro completo con la subida de normales; estaba abriendo la vista previa en 8776. Log y resultados: `D:/drifting-video/pruebas/2026-12-06-relieve-v5/estado.log` y `LEEME.md`. El subagente se lanzó en la sesión anterior, ya limpiada, así que su reporte puede no llegar. Si el LEEME queda completo, integrar con patch (§4 fase 3 de la skill `orquestador-agentes`), verificar en la vista previa y pedir OK de commit. Si quedó a medias, relanzar opus medium con su LEEME como brief.
- Si nadie tiene el candado de GPU (`D:/drifting-video/gpu.lock`) pero el directorio sigue ahí, revisar `nvidia-smi` y los procesos antes de borrarlo.

## Pendiente de César
1. **Borrar `.orchestrator/task.md.bak` e `implementation_plan.md.bak`.** Se le preguntó; sin respuesta.
2. **Archivar pruebas viejas de `D:` en Google Drive** (skill `ordenar-y-versionar-workspace`, paso 5). Decidido: cuenta de Drive cesar32777, carpeta `visual-drifting-medios/pruebas-archivadas/` en Mi unidad. Drive para escritorio está instalado y monta `H:\Mi unidad`. Falta:
   - Verificar que la cuenta montada en H: es cesar32777. Hay dos cuentas con mount_point H en `HKCU:\Software\Google\DriveFS`; el token activo es 102600634175557699302. Si no es esa cuenta, pedir a César que la cambie en Drive para escritorio.
   - Preguntarle si quiere una junction `D:/drifting-video/archivo` que apunte a esa carpeta.
   - Copiar con robocopy `/E /XC /XN /XO` y comparar conteo y bytes. Borrar de `D:` solo con OK explícito, porque no se puede deshacer.
   - Candidatas, unos 51 GB medidos: 2026-11-22-caleidoscopio-textura, 2026-11-22-compensacion-camara, 2026-11-26-tracking-pase-uv (19,9 GB), las de 2026-11-28 (ejes-verticales, extender-plano, focal-615-calle, focal-calle, focal-distorsion, pase-en-app, pase-en-render, piezas-por-plano, piso-calle), 2026-12-01-funda, 2026-12-01-posicion-lisa, 2026-12-05-luminarias-redondas, y los archivos sueltos `geometry-compensacion-camara-*` de `pruebas/`.
   - **Excluir o mover al final:** `2026-11-28-pase-en-render/items/calle/depth_vitb/exr`, que usan T81 y `normales_vda.py`. Revisar que `tracking-pase-uv/calle` no tenga el solve que usa la cadena actual. Buscar cada nombre de carpeta con grep en `app/`, `herramientas/`, `docs/`, los `meta.json` de los ítems (rutas absolutas, ver `app/config.py` ~l.20) y las pruebas vivas (cadena-completa, eco-piezas, normales-*).
   - Los LEEME de `D:` que enlazan los ADR apuntan a esas carpetas: después de mover, los enlaces cambian de ruta (anotarlo en el LEEME de la prueba de archivo).
3. **Elegir el modelo de normales** cuando llegue el `RESULTADO.md` de T81: presentar una tabla con VRAM, s/cuadro, detalle y parpadeo, y las láminas (con la skill `revision-visual` si son varias).

## Otros (sin urgencia)
- El worktree `agent-a394b586f90b01b97` (T64e) está bloqueado por un pid viejo.
- Falta medir los FPS con todos los efectos a la vez; solo se midió eco + relieve + Geometry, a 60 FPS.
- César tiene que revisar los índices de T79 en `D:/drifting-video/pruebas/2026-12-06-compilacion-josie/RESUMEN.md`.
- Servidor de vista previa de main: `D:/drifting-video/Video-Depth-Anything/.venv/Scripts/python.exe D:/drifting-video/pruebas/2026-12-01-pase-desde-app/servir.py C:/anticesar/visual-drifting 8767`.

## Skills sugeridas
- `orquestador-agentes` (leer el SKILL.md): integrar T82, relanzar workers.
- `ordenar-y-versionar-workspace`: archivo a Drive (paso 5).
- `revision-visual`: láminas de T81 y T82 para el visto bueno de César.
