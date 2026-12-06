# Handoff 2026-12-06 — lote de efectos y cable

Continúa el lote de `C:\Users\cesar\.claude\harness\handoffs\2026-12-06-c6b28683.md`. Para ese lote César autorizó aprobar y hacer commit sin esperar («Haz commits en automático»). Para trabajo nuevo vuelve la regla de AGENTS.md §1.

## Hecho (commits en main, base 47537d2)

| Commit | Qué | Dónde se midió |
|---|---|---|
| b994d74 | Paso `cielo` en la cadena: quita la malla sobre el cielo (cable de la calle) | `D:/drifting-video/pruebas/2026-12-06-cable-cielo/LEEME.md` |
| 9a7e780 | Diffraction T64e | ADR 0005 |
| 6a97fcd | Color replacement T80, 5 presets | ADR 0010, GLOSSARY |
| 3a63e1f | Visual acuity enhancement (relieve) T78 + T78b, sin el contorno del farol | `D:/drifting-video/pruebas/2026-12-06-relieve/LEEME.md` |
| b0d85bb | `--rapida` en la cadena (T76), opcional; los valores por defecto no cambian | `D:/drifting-video/pruebas/2026-12-06-cadena-rapida/LEEME.md` |

- **Regresión de integración** (agente Neon): `D:/drifting-video/pruebas/2026-12-06-regresion-lote/RESULTADO.md`.
  - Todo en 0, y también Geometry + EP, contra 47537d2: 0 px distintos en la calle (161 cuadros) y en la foto.
  - Con todo encendido el render tarda 1,02×.
  - El relieve cuesta 1,10× de GPU (criterio ≤ 1,1×, justo).
- **Pase de la calle de la app regenerado** con el paso `cielo` (`D:/drifting-video/pruebas/2026-12-01-pase-desde-app/pases/calle`): la app lo carga como «Listo» y la franja del cable ya no está. El respaldo del pase anterior es `pase_cielo_manual`.
- **T45 (luminarias)** descartado por César. Lo archivado está en `D:/drifting-video/pruebas/2026-12-06-t45-descartado/`.

## Falta

1. **T77c (eco de contornos fijo al mundo): no integrado, decide César.**
   - Lo que resolvió:
     - el anclaje (p50 ~0,1 px, como Geometry);
     - el parpadeo;
     - el tiempo (1,04×).
   - Por qué no se integró:
     - a la vista son curvas de nivel de un campo de distancia que cubren paredes y suelo enteros, como un mapa topográfico, y no siguen juntas ni ladrillos;
     - el ángulo da 16,3° en c20, con un límite de 15°.
   - Para verlo: `D:/drifting-video/pruebas/2026-12-06-eco-piezas/lamina_c.jpg` y `calle_eco_c.mp4`.
   - Código en el worktree `.claude/worktrees/t77c-eco-piezas` y en `codigo_T77c.patch`.
   - Antes de seguir afinando el ángulo, hay que decidir qué aspecto debe tener el eco.
2. **FPS de la vista previa con los 9 efectos y el pase (criterio ≥ 45): sin verificar.**
   - En el 8767, a 2631×1479 y dpr 1,5, las lecturas no fueron coherentes:
     - con todo encendido dio 38, 56 y 51;
     - apagar un efecto a veces bajaba los FPS.
   - El video estaba en `readyState` 0 sin avanzar, y había ~30 % de carga de escritorio en la GPU (Chrome, Edge, Epic).
   - Repetir con el video reproduciéndose de verdad y la GPU sin otras apps; si hace falta, pedirle a César que cierre Epic/Unreal.
3. **Pendientes de las pruebas** (cada uno en el «Sin verificar» de su LEEME):
   - el resbalón y el parpadeo del pase `--rapida`;
   - el relieve con Escala ≠ 0,4 y Luz ≠ 0,6;
   - la app de escritorio pywebview con el relieve y con Color replacement.
4. **Limpieza:**
   - worktrees de `D:/drifting-video/pruebas/2026-12-06-regresion-lote/{pre,main}` (`git worktree remove`);
   - los worktrees de agentes que ya se integraron (`agent-a394b586…`, `agent-a2200c48…`, `agent-a8ecb804…`);
   - dejar `t77c-eco-piezas` hasta que César decida.

## Notas para el que sigue
- Los workers van como agentes Neon (memoria `usar-agentes-neon`). Su cwd tiene que ser la carpeta de la prueba y el brief va en un `BRIEF.md` dentro de ella. `hc wait` se corta a los 180 s si no se le pasa `--timeout`.
- Un trabajo de GPU que espere el candado necesita `--espera-gpu 180`; con 30 min se corta cuando hay otro worker renderizando.
- Una copia del código para correr la cadena necesita también `app/`, porque `rellenar_huecos.py` importa `app.pase_posicion`.

## Skills sugeridas
- `revision-visual`, para que César apruebe o rechace T77c viendo la lámina y el MP4.
- `domain-modeling`, si T77c cambia de diseño (ADR 0005 y GLOSSARY).
