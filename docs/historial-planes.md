# Historial de planes cerrados

Movidos tal cual desde `.orchestrator/implementation_plan.md` el 2026-12-06. Se consulta con `grep -n "^## T<n>"`; no se lee completo.

# Plan
Carpeta de pruebas: D:/drifting-video/pruebas/2026-11-26-tracking-pase-uv (P). Clip: .../2026-11-24-mapa-de-piezas/clips/pexels-9345856-ladrillo/source.mp4

## T1 — aceptación: P/comparacion_malla2_camaras.log con mediana t>0 calculada; comparar con 0,81 px (malla vieja).
## T2 — aceptación: P/lienzo_uv/malla2_piezas/{ids.png,bordes_*.png,metricas.json}; n.º de piezas vs 107 (malla vieja).
## T3 — pase_uv.py gana --sigma-factor (default 1.5) y --celda-factor (default 0.25 = sigma/4) sin cambiar el resultado por defecto.
Correr malla con sigma ×0.75/×1.5/×3 y celda ×0.5/×2 (mismo solve: --focal 930 --focal-fija --error-limpieza 2), lienzo_uv.py de cada una.
Aceptación: tabla mediana/p95 de corrimiento (todos, 119, distancia >40) por variante, desde metricas.json.
## T4 — bloqueada por el usuario.
## T5 — LEEME y ADR 0006 con los números; quitar de "Sin verificar" lo cerrado.

## T6 keyframes manuales en pase_uv.py (sonnet medium, worktree)
- Objetivo: `--keyframes A B` (cuadros 1-based de Blender) que apaga use_keyframe_selection y fija keyframe_a/b del objeto de tracking. Sin la opción, el comportamiento no cambia.
- Además: si el solve falla o extension_plano no encuentra intersecciones, salir con mensaje claro (no traceback de min() vacío).
- Aceptación: en la calle (Pexels 9834836, 240 cuadros) al menos un par de keyframes da solve con con_bundle ≥ 100 y error_px < 2; tabla de pares probados en LEEME de D:/…/calle/.

# Lote 2026-11-28 (sesión 2): después de --margen-arriba (commit cd0d3bc)
## T16 — ejes del plano según las verticales del edificio (opus, worktree)
Objetivo: en ejes_plano (pase_uv.py:245) v = vertical real de la fachada, no la y de la cámara del cuadro 1; el techo de la calle (plano 1) queda horizontal en el lienzo.
Aceptación: carpeta D:/drifting-video/pruebas/2026-11-28-ejes-verticales/; ángulo de la cornisa del plano 1 en lienzo.png < 2° (antes ~8°); lienzo calle plano 1 global p95 <= 1,6 (antes 1,518, n 512) y plano 0 p95 <= 10,9 (antes 10,412, n 395); control ladrillo lienzo no peor que 0,719 / 2,337 +5 %.
## T17 — mapa: cómo consume el pase UV el render (app/render_worker.py, shader, comparar_pase_uv) y si soporta varios planos (canal B) (Explore haiku, solo lectura)
## T18 — piso sin pase (36 % del cuadro): depende de T16 (mismo archivo y GPU)
## T19 — prototipo Geometry lee el pase UV (ADR 0009)
Aceptación: identidad byte a byte con el pase apagado (calle y ladrillo); MP4 lado a lado de 240 cuadros de la calle y 120 del ladrillo en D:/drifting-video/pruebas/2026-11-28-pase-en-render/; LEEME con comandos.

## T32 — Melting y Flowing en la app de video (ADR 0010)
- Objetivo: capas Melting (ola en pantalla, franjas, ritmo, viaje, horizontal, variación, peso por cercanía, desfase por profundidad) y Flowing (octava chica del mismo campo, giro, episodios con calma) en `app/shaders/drifting_core.glsl`, sliders en la UI y uniforms en el render. Renombrar el slider «Melting (flujo)» a «Desplazamiento».
- Archivos: `app/shaders/drifting_core.glsl`, `app/ui/app.js` (grande: grep y rangos), `app/render_worker.py` (grande), lo que haga falta para pasar uniforms.
- Riesgos: identidad rota con sliders en 0; desgarro en siluetas; costo por cuadro.
- Aceptación: (1) identidad byte a byte con todos los sliders nuevos en 0 contra 0f4018f en la calle y el ladrillo (como `D:/drifting-video/pruebas/2026-11-28-pase-en-app/identidad.sh`); (2) MP4 lado a lado de la calle y del bosque «resurrection» con valores de Loka; (3) medir con el flujo de `D:/drifting-video/pruebas/2026-11-29-referencia-loka-resurrection/trabajo/scripts/` que el render reproduce franjas, periodo y relación cercano/lejano dentro de ±30 %; (4) la vista previa compila y los sliders mueven el efecto. Prueba en `D:/drifting-video/pruebas/2026-11-29-melting-flowing/`.

## T33 — Panel de efectos en tarjetas (ADR 0010, sección Interfaz)
- Objetivo: reemplazar la lista de sliders de `app/ui/` por tarjetas por efecto (Melting, Flowing, Geometry y lente si existe en la UI), con «+ Agregar efecto», ojo, ×, plegar, «Avanzado», presets y tooltips. El drifting viejo sale de la UI y sus defaults pasan a 0.
- Archivos: `app/ui/app.js` (grande), `app/ui/index.html`, el CSS de `app/ui/`, `app/config.py` (defaults).
- Aceptación: (1) la UI carga sin errores de consola y las tarjetas se agregan, pliegan, apagan y quitan (lo verifica el Manager en el navegador, puerto 8765); (2) con un preset y con los mismos valores puestos a mano, el render da el mismo cuadro; (3) los ajustes guardados de antes (localStorage o meta.json) no rompen la carga; (4) el render CLI con los defaults nuevos corre.

## T38 — Geometry lee el pase de posición en el render final (ADR 0011) — opus medium, worktree
**Objetivo:** con un pase de posición registrado en el item, Geometry se tiende en triplanar sobre la posición y la normal en el mundo que entrega Blender, en vez de la posición que reconstruye de la profundidad. Sin pase registrado, el render queda byte a byte igual.
**Contrato del pase (lo que escribe `herramientas/posicion/render_malla.py`):** `<dir>/posicion/frame_NNNNN.exr` (RGB = XYZ mundo + `desplazamiento_posicion`, A = cobertura 0/1), `<dir>/normal/frame_NNNNN.exr` (RGB = normal + `desplazamiento_normal`), `<dir>/render.json`. Cámaras por cuadro en el `camara.json` del solve (`matrices_por_cuadro`). Se registra en `meta.json` como `{"pase_posicion": {"dir": "...", "solve": "..."}}`, igual que `pase_uv` en `app/pase_uv.py`.
**Archivos:** nuevo `app/pase_posicion.py` (como `app/pase_uv.py`), `app/render_worker.py` (junto a la carga del pase UV, ~l. 300-430 y 700-810), `app/shaders/drifting_core.glsl` (`geometryEn`, `geoConPase`).
**Decisiones (Manager, revisables por César):**
- Dentro de la cobertura, `geometryEn` usa P = posición del pase y n = normal del pase en el triplanar que ya existe (rama de escorzo, l. ~296-324), con el escorzo completo; las coordenadas del mundo se normalizan con una escala fija por clip (distancia mediana cámara-superficie del cuadro 0), así `u_geoScale` dibuja celdas de tamaño parecido al de hoy.
- D (fase y tono) sale de la distancia a la cámara normalizada con esa misma referencia, fija por clip.
- Fuera de la cobertura no hay Geometry (ADR 0011: sin profundidad multivista no hay Geometry); `surf` = cobertura.
- El pase se lee en el punto ya desplazado por el drifting, como `geoConPase`.
- Si el item tiene `pase_posicion` y `pase_uv`, gana el de posición. El camino de planos no se toca.
- Flowing, hex y caleidoscopio: dentro de la cobertura usan las coordenadas del plano triplanar dominante o se quedan en pantalla; lo que se elija se documenta en el reporte.
- La vista previa WebGL no lee el pase (como hoy con el pase UV): fuera de alcance.
**Riesgos:** memoria (2 EXR float de 1280×720 por cuadro), precisión de float16 si se suben como half, moaré por triángulos de la malla (normales suaves ya en el pase).
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-11-30-pase-posicion-app/`):**
1. Regresión: el item de la calle sin `pase_posicion` renderiza byte a byte igual que `main` (hash de los cuadros o del MP4).
2. Pegado: render con `--capa-geometry` del item de la calle (copia del item con `pase_posicion` → `pase_malla` de `2026-11-29-malla-cuadros-clave` y solve `2026-11-29-pase-de-posicion/solve_calle`); residuo t→0 del patrón con `residuo_fase` de `herramientas/posicion/pase_posicion.py` en los cuadros intermedios ≤ 1,5× el del damero del pase (0,53/2,02 px).
3. MP4 de la calle con Geometry para que César lo vea.

## T39 — La vista previa lee el pase de posición renderizando la malla en WebGL (ADR 0011) — opus medium, worktree
**Decisión de César (2026-11-30):** la vista previa no recibe el pase empaquetado en 8 bits; dibuja la malla con la cámara de cada cuadro y saca de ahí posición y normal exactas, como el render final.
**Objetivo:** con un item que tiene `pase_posicion` en `meta.json` (T38, `app/pase_posicion.py`), la vista previa muestra Geometry tendido sobre la malla igual que el render final (misma normalización: ejes de la cámara del cuadro 0, escala fija por clip, D a la cámara del cuadro 0; fuera de la cobertura no hay Geometry). Sin `pase_posicion`, la vista previa queda igual.
**Piezas:**
1. Recurso de vista previa: la malla (ruta en `render.json` del pase, clave `malla`) reducida a ~1 M triángulos o menos, en binario simple (posiciones y normales float32, índices uint32) + las cámaras por cuadro y la normalización (las que calcula `app/pase_posicion.py`) en JSON, guardados junto al pase o en el item. Lo genera un script o la app; se decide en la tarea.
2. Servirlos a la UI con lo que ya existe (`app/server.py`, `app/main.py` `get_item`).
3. `app/ui/app.js`: cargar la malla; en cada cuadro, render a un framebuffer float (posición y normal, cobertura = alfa) con la cámara del cuadro que corresponde a `video.currentTime`; ligar esas texturas a los mismos uniforms que usa `render_worker.py` para el pase de posición.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-11-30-vista-previa-pase-posicion/`):**
1. Regresión: un item sin `pase_posicion` se ve igual en la vista previa que con `main` (captura del mismo cuadro, diferencia de píxeles 0 o justificada).
2. Fidelidad: en 3 cuadros (0, 60, 200) de la calle, la captura de la vista previa contra el render final de T38 con los mismos ajustes: diferencia medida en la zona con Geometry (PSNR o diferencia media) y una lámina lado a lado.
3. Fluidez: fps de la vista previa con la malla cargada.

## T42 — Suavizado inferido de la malla del pase de posición (ADR 0011) — opus medium, worktree
**Pedido de César (2026-11-30):** la malla tiene zonas muy irregulares (fachada izquierda vista de lado, celosías, muro del canal): el triplanar salta de plano a parches. Quiere un smooth cuyos parámetros salgan de los datos, sin ajuste a mano por clip.
**Enfoque:** filtrado de normales que preserva bordes (bilateral o guiado de normales por cara, con actualización de vértices), con parámetros inferidos de la malla (escala espacial desde la longitud media de arista o la distancia a la cámara; escala de rango desde el ruido de normales medido en la propia malla). Va entre `limpiar_malla.py` y `render_malla.py` de `herramientas/posicion/`; el worker decide si es un paso nuevo o una opción.
**Fuera de alcance:** el halo del farol (la malla sale 10-20 px más ancha que el poste por engorde del estéreo; `D:/drifting-video/pruebas/2026-11-30-halo-poste/farol_155.png`). El suavizado no debe empeorarlo.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-11-30-suavizado-malla/`):**
1. Ruido: en zonas planas (fachadas), dispersión de la normal del pase antes/después (mediana y p95 del ángulo contra el promedio local). Baja.
2. Bordes: esquinas y cornisas siguen marcadas (perfil de la normal a través de una esquina antes/después) y el ancho del farol no crece (contorno como en `farol_155.png`).
3. Pegado: residuo t→0 de `pase_posicion_malla.py` ≤ el actual (0,53/2,02 px en intermedios) y error de profundidad contra COLMAP en los clave ≤ el actual (0,22 % de mediana).
4. Recortes antes/después del render con Geometry en la fachada izquierda y en el farol, para César; y la malla de vista previa regenerada.

## T43 — Silueta de los objetos delgados ajustada a los bordes de la imagen (ADR 0011) — opus medium, worktree
**Diagnóstico (`D:/drifting-video/pruebas/2026-11-30-halo-poste/LEEME.md`):** el farol mide 7–10 px en el video, 18–21 en el mapa geométrico de COLMAP (+5/lado, ventana de patch-match) y 26–33 en la malla (+4–5/lado más, Poisson). Los globos salen como una sola mancha. Un recorte con los mapas de COLMAP tal cual solo quita la parte de Poisson.
**Enfoque elegido por César:** usar los bordes de la imagen. (1) En los 26 cuadros clave, refinar el mapa de profundidad de COLMAP para que sus saltos caigan en el contorno de color (por ejemplo, filtro guiado o mediana ponderada por la imagen, o reasignar a cada píxel de la franja dudosa la profundidad del lado cuyo color se le parece más), sin parámetros por clip. (2) Fusionar y mallar como hoy. (3) Recortar la malla por espacio libre contra los mapas refinados: se borra todo triángulo que tape algo que un cuadro clave ve más lejos.
**Restricción:** no editar `limpiar_malla.py` ni lo que toque T42 (suavizado, en paralelo); lo nuevo va en scripts nuevos de `herramientas/posicion/`.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-11-30-silueta-bordes/`):**
1. Ancho del farol con `medir_engorde.py` (cuadros 150 y 160, y uno intermedio que no sea clave, como el 155): malla ≤ video + 2 px por lado en el fuste, y globos separados.
2. Sin daño en el resto: residuo t→0 ≤ 0,53/2,02 px en los intermedios; error contra COLMAP ≤ 0,22 %; cobertura ≥ 63 % (el recorte no debe comerse fachadas ni suelo).
3. Contorno (como en `farol_155.png`) y recortes del render con Geometry antes/después en el farol y en otro borde (cable, barandal o esquina), para César.

## T45 — Separar las luminarias redondas del farol (sigue a T43) — opus high, worktree de T43
**Problema:** después de T43 (r5v3), el fuste y la base del farol ya miden lo real, pero las luminarias redondas siguen unidas por una membrana: el muro que se ve entre ellas queda con la profundidad del farol. Está a más de 5 px del borde de COLMAP, y ni la franja de refinado (radio 5) ni el recorte por espacio libre la quitan. Radio 15 se come parte de una luminaria y del escalón. El contraste es bajo: luminaria blanca sobre muro claro. Detalle en `D:/drifting-video/pruebas/2026-11-30-silueta-bordes/LEEME.md` y en `contornos/cabeza_150_antes_r5_r15.png`.
**Pista (no obligatoria):** la membrana no es una superficie real. Desde cuadros clave distintos, el muro que hay detrás se ve en otro lugar (paralaje), así que una prueba de consistencia fotométrica de cada triángulo entre vistas (NCC del parche reproyectado) debería marcarla sin depender del contraste del borde. Sin parámetros por clip: los umbrales deben salir de la distribución de la propia malla o de COLMAP.
**Criterio de aceptación (en la misma carpeta de prueba, variante nueva):**
1. Las luminarias quedan separadas en los cuadros 150, 155 y 160: contorno y conteo de tramos en las filas de la cabeza. El fuste y la base no empeoran respecto a r5v3.
2. Residuo pareado (`residuo_pareado.py`, parches comunes con antes): p95 ≤ r5v3 (1,896). Error contra COLMAP ≤ 0,22 % y cobertura ≥ 62,5 %.
3. Recorte del render con Geometry de la cabeza del farol, antes / r5v3 / nueva, para César.

## T40 — Cadena de producción del pase de posición en un solo comando (ADR 0011) — opus high, worktree
**Objetivo:** un comando que, para un clip (item de la app), deje el pase de posición listo: solve de cámara → exportar a COLMAP → denso en cuadros clave → `refinar_profundidad` → fusión + Poisson → `limpiar_malla` → `recortar_espacio_libre` (0,05 / 3 votos) → `suavizar_malla` (con `--sin-suavizado` para saltarlo) → `render_malla` → `malla_vista_previa`. Hoy los pasos están repartidos en scripts de `D:` (`mallar.sh`, `final.sh`, `r5v3.sh`) y en los LEEME.
**Contrato:** cada paso se salta si su salida ya existe y sus entradas no cambiaron (reanudable); log por paso y tiempos; GPU con el candado `D:/drifting-video/gpu.lock`; nada pesado en el repo.
**Riesgos:** tres intérpretes (Blender, venv de SAM 2, COLMAP); el denso y Poisson no son deterministas bit a bit; `suavizar_malla.py` todavía no está en `main` (lo integra T42).
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-cadena-pase-posicion/`):**
1. Un solo comando, desde el item `calle` sin salidas previas, termina con rc 0 y deja el pase de 240 cuadros y la malla de vista previa.
2. Las medidas del pase resultante equivalen a las de `2026-11-30-suavizado-malla/pase_r5v3`: ruido por zona ±1,5° de mediana, farol ±2 px, error contra COLMAP ±0,03 %, cobertura ±0,5 %, residuo mediana ±0,03. Lo que se salga se explica.
3. Segunda corrida del mismo comando: no recalcula nada y termina en segundos.
4. Tabla de tiempos por paso en el LEEME.

## T46 — Prueba: normal lisa para elegir el plano del triplanar («UV virtual», versión mínima) — opus high, worktree
**Pedido de César (2026-12-01):** que el patrón no se adhiera del todo a la malla irregular. Versión mínima: la posición sigue saliendo de la malla; solo la normal que decide el plano del triplanar (`drifting_core.glsl`, modo 2, pesos `wP`) se cambia por una mucho más lisa.
**Hipótesis a probar:** las manchas de la fachada izquierda vienen del salto de plano por la normal ruidosa, no de la posición.
**Enfoque:** lo más barato y reversible primero (filtrar el pase de normales de `pase_r5v3` con freno en los saltos de posición, sin tocar shader ni app); el worker decide si conviene otra vía y lo dice.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-normal-lisa/`):**
1. Fachada izquierda: fracción de píxeles cuyo plano dominante difiere del mayoritario de la zona, antes/después (cuadros 60 y 155). Baja de forma clara.
2. Bordes: la jamba de la puerta (155) conserva su giro; el farol y las luminarias no heredan la normal de la pared.
3. Estabilidad temporal: el plano dominante no parpadea entre cuadros consecutivos más que en el pase base.
4. Recortes antes|después con Geometry (mismo encuadre que `2026-11-30-suavizado-malla/recortes/r5v3_geometry_*`) y MP4.

## T47 — Prueba: «UV virtual» completo, posición y normal sobre una superficie lisa — opus high, worktree
**Pedido de César (2026-12-01):** tras T46 (normal lisa: quita picado y parpadeo, no los motivos deformados de la fachada izquierda), probar la versión completa: el patrón se tiende sobre una superficie lisa de apoyo (posición y normal) y la malla detallada solo decide dónde hay superficie, qué tapa a qué y los objetos con relieve real (farol, luminarias, jamba, escalones).
**Hipótesis:** en la pared vista a ras el error de profundidad del estéreo corre la coordenada del patrón a lo largo de la pared; una posición lisa lo quita.
**Riesgo principal:** donde la superficie lisa se aparta de la real el patrón resbala al moverse la cámara; un filtro por imagen de la posición no es consistente entre cuadros.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-posicion-lisa/`):**
1. Fachada izquierda: deformación de la coordenada del patrón (desviación respecto a un ajuste liso local, en px de pantalla) antes/después en los cuadros 60 y 155. Baja de forma clara, y en los recortes los motivos se ven regulares como en la fachada derecha.
2. Pegado: residuo t→0 pareado contra `pase_r5v3` (total y en la fachada izquierda). Se reporta; si empeora, cuánto y dónde.
3. Relieve: farol, luminarias (con patrón, no grises), jamba y escalones conservan silueta y no heredan la superficie lisa.
4. Estabilidad temporal: parpadeo de plano ≤ el de T46 s16 (0,75 %) y sin resbalón visible en una tira de cuadros consecutivos.
5. Recortes lado a lado (r5v3 suave | T46 s16 | nueva) con el encuadre de `r5v3_geometry_*`, y MP4 de 161 cuadros. Parámetros inferidos del clip.

## T48 — Prueba: el patrón por encima de la malla, como la calle de un videojuego (sigue a T47) — opus high, worktree
**Pedido de César (2026-12-01):** «subir las UV 1 cm por encima del mesh; la textura sobre el mesh, no en el mesh, como las calles de los videojuegos». Acordado: el desplazamiento literal no aporta (no hay z-fighting, el píxel no se mueve y alejar la superficie sube el residuo); lo que se prueba es la regla de oclusión del juego: **el plano gana salvo que la malla esté DELANTE de él por más de τ** (3σ del ruido, medido en T47; no un cm a mano, la escala del solve no es métrica conocida). En T47 la malla manda si se aparta en cualquier sentido (|dn| > 2τ), y ese 18 % de relieve con normal cruda da el 7,3 % de parpadeo.
**Paso 0 (corta la prueba):** en el pase de T47, de los píxeles de relieve (w = 0) dentro de la región de algún plano, qué fracción tiene la malla DETRÁS del plano (en total y en la fachada izquierda). Si es < 25 % del relieve, se para y se reporta sin renderizar.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-uv-encima/`):**
1. Parpadeo de plano 0-239 total y en relieve: ≤ 0,75 % (T46 s16) o, si no, cuánto baja contra 1,39 % (T47).
2. Residuo t→0 pareado (total y fachada izq.) contra base y T47: se reporta.
3. Farol y luminarias redondas intactos (w = 0); jamba, escalones y huecos reales (puertas, rebajes) que ahora tapa el plano: se reporta cuánto.
4. Recortes lado a lado base | T46 s16 | T47 | nueva con el encuadre de T47, y MP4 de 161 cuadros.

## T49 — Prueba: T47 con la normal lisa de T46 solo en el relieve — opus high, worktree
**Origen:** T48 midió que el 91,6 % del parpadeo de T47 está en el relieve (w = 0, 18 % de los px) que conserva la normal cruda de la malla (7,5 %). Con plano (w > 0) el parpadeo ya es 0,09 %. T46 s16 bajó el parpadeo del relieve a 2,34 %, pero dejó grises las luminarias redondas por la mezcla de planos (d) de su suavizado.
**Prueba:** pase compuesto = pase de T47 con la normal de T46 s16 en los píxeles con w = 0 (posición sin cambio). Si las luminarias redondas salen grises, inferir del dato una exclusión (p. ej. no suavizar donde la normal cruda ya es estable o donde s16 mezcla planos) y reportarla.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-t47-normal-relieve/`):**
1. Parpadeo de plano 0-239 total ≤ 0,75 % (T46 s16), con el desglose con plano / relieve.
2. Luminarias redondas con patrón (el % de patrón visible en el globo derecho del cuadro 155 no baja contra la base: 49 %); farol y jamba conservan silueta.
3. Fachada izquierda: la deformación del criterio 1 de T47 no empeora contra T47 (la posición no cambia, se confirma).
4. Recortes base | T46 s16 | T47 | nueva con los encuadres de T47 (incluye farol_155) y MP4 Geometry de 161 cuadros con s_cesar.json.

## T50 — Prueba: solve de cámara estable ante cambios mínimos del clip — opus high, worktree
**Origen:** hallazgo de T40 (`D:/drifting-video/pruebas/2026-12-01-cadena-pase-posicion/LEEME.md`, «Diagnóstico»). Corrección de premisa (2026-12-01): la app NO recodifica al importar (`app/library.py:289`, `shutil.copy2`); el `items/calle/source.mp4` recodificado se hizo a mano para las pruebas. El problema real: el solve (`herramientas/tracking/pase_uv.py` vía `ARGS_SOLVE` de `cadena_pase_posicion.py`) cambia de 156 a 115 puntos con bundle por 0,4–0,7 niveles de gris de diferencia, así que en cualquier clip el resultado depende del azar de la entrada.
**Prueba:** medir la sensibilidad con 4+ entradas casi iguales generadas en local (original 240 cuadros, el recodificado del item, recodificaciones x264 crf 12 y 23 del original, sin bajar nada) y buscar parámetros del solve (umbral de detección, distancia mínima, detectar-cada, keyframes, error de limpieza) que den cámaras estables entre ellas.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-solve-estable/`):**
1. Tabla parámetros × entradas: puntos con bundle, error de reproyección y diferencia de cámaras contra el solve de r5v3 (`comparar_solve.py` de T40). Con los ARGS_SOLVE actuales se reproduce 156 / 115.
2. Un juego de parámetros con dispersión de cámaras entre entradas claramente menor que la actual (hoy hasta 2,4 cm de 1,98 y 0,22°), sin perder puntos contra 156 en el original.
3. Cadena de T40 completa con esos parámetros sobre `items/calle` (recodificado): ruido de la fachada izquierda y residuo pareado cerca de calle_pexels (11,07°; 0,566) y no peores que con ARGS_SOLVE actuales (15,5°; 0,621).

## T51 — Prueba: el patrón sobre una funda a ~1 cm por encima de la malla (pedido de César) — opus high, worktree
**Pedido de César (2026-12-01):** «subir las UV como 1 cm por encima del mesh; la textura sobre el mesh, no en el mesh; UV/textura virtual, como las calles de los videojuegos». No le gustó T49 y quiere esta idea tal cual. T48 probó solo la regla de oclusión, no esto.
**Prueba:** superficie desplazada de verdad (conjunto de nivel de la distancia a la malla suave r5v3 a distancia r, del lado de la cámara), NO vértices empujados por su normal (copia el ruido). La funda rellena los hundimientos del ruido menores que r y redondea las puntas: la posición y la normal del pase salen de la funda. r inferido del ruido del estéreo (σ ≈ 5,4 mm, unidades ≈ metros; César pide ~1 cm).
**Riesgo:** objetos delgados (farol, luminarias) engordan r por lado (~5 px a 2 m), el halo que quitó T43; la cobertura/silueta puede seguir saliendo de la malla y solo la coordenada de la funda.
**Criterio de aceptación (prueba en `D:/drifting-video/pruebas/2026-12-01-funda/`):**
1. Fachada izquierda: deformación (criterio 1 de T47) y recortes; motivos regulares.
2. Parpadeo de plano 0-239 total y en relieve contra base 3,13 / T46 0,75 / T47 1,39 / T49 0,53.
3. Residuo t→0 pareado total y fachada izq. contra base y T47.
4. Farol y luminarias: silueta (px de engorde) y % de patrón en el globo derecho del 155 (base 48,8).
5. Recortes base | T47 | T49 | funda con los encuadres de T47 y MP4 Geometry de 161 cuadros.

## T52 — Diagnóstico de cobertura y cierre de los huecos interiores con la malla de alrededor — opus high, worktree
**Origen (César, 2026-12-01):** el pase base (r5v3 suave) cubre ~65 % del cuadro (`D:/drifting-video/pruebas/2026-12-01-cobertura/cobertura_060.png`, `_155.png`, magenta = A < 0,5). Faltan lo lejano, lo cercano a la cámara y huecos en medio de la malla (parches de la fachada izquierda, franja del muro del canal, orilla del suelo). César no quiere geometría incompleta en medio.
**Prueba:** (a) en qué paso de la cadena se pierde cada zona (mapas de patch_match, fusión, Poisson, `limpiar_malla`, `recortar_espacio_libre`); (b) cerrar los huecos interiores (rodeados de malla, no cielo ni zona abierta hacia lo lejano o el borde del cuadro) con la superficie de alrededor, fijo en el mundo (en la malla, no por imagen).
**Criterio (`D:/drifting-video/pruebas/2026-12-01-huecos-malla/`):** 1. tabla zona × paso; 2. % de huecos interiores antes/después en 60/155; 3. sin escalón en el borde del cierre (px y en recortes); 4. relieve real intacto (farol, luminarias, jamba, escalones) y residuo pareado no peor; 5. mapas de cobertura, recortes y MP4 de 161 cuadros.

## T53 — Rellenar lo lejano y lo cercano con Video Depth Anything alineado a la malla — opus high, worktree
**Origen:** mismo que T52. Lo lejano (poco paralaje) y lo cercano (suelo y borde del canal que pasan rápido) no tienen malla alrededor; VDA cubre todo menos el cielo.
**Prueba:** donde A < 0,5 y no es cielo, posición desde la profundidad de VDA alineada a la escala de la malla con los píxeles donde ambas existen; mismo contrato de pase. Máscara de cielo inferida del dato.
**Criterio (`D:/drifting-video/pruebas/2026-12-01-relleno-vda/`):** 1. cobertura sin cielo antes/después; 2. error de alineación VDA–malla en el solape; 3. escalón en el borde malla/relleno; 4. resbalón del patrón en lo rellenado (cuadros 1 y 10 de separación, como T47) y parpadeo; 5. mapas, recortes y MP4 de 161 cuadros.

## T54 — Pase combinado: relleno VDA de T53 sobre la malla de T52 — opus high, worktree
**Pedido de César (2026-12-01):** juntar T52 (huecos interiores cerrados con malla real, `D:/drifting-video/pruebas/2026-12-01-huecos-malla/pase_relleno_s14`) y T53 (lejos y cerca con VDA fijo en el mundo, `relleno_vda.py` y `malla_relleno.py` en el worktree agent-a6ae210cab6c51d56).
**Criterio (`D:/drifting-video/pruebas/2026-12-01-pase-combinado/`):** 1. cobertura sin cielo 100 % en 60/155 con mapa por origen (malla / cierre T52 / relleno VDA); 2. escalón en la frontera malla/relleno y resbalón del relleno (como T53) no peores que T53; 3. residuo pareado de la malla igual a T52; 4. MP4 de 161 cuadros y recortes base | T52 | T53 | combinado.

## T55 — Mezcla con el escorzo donde el pase es inestable — opus high, worktree (depende de T54 para la medida final)
**Pedido de César (2026-12-01):** «un blend entre lo que capta el depth y lo que ya tenemos; en las partes más inestables que sea lo del escorzo». Escorzo = Geometry sin pase (modo 0 de `geometryEn` en `app/shaders/drifting_core.glsl`, patrón desde la profundidad de VDA por cuadro, sin anclaje). Riesgos ya dichos a César: en la franja de mezcla se ven dos patrones (coordenadas distintas, no se interpolan) y donde manda el escorzo el patrón resbala con la cámara.
**Prueba:** (a) mapa de inestabilidad por píxel 0-1 fijo en el mundo o estable en el tiempo, inferido de lo medido (error VDA lejano, parpadeo de plano, escalón de frontera, origen del píxel); (b) mezcla modo 2 ↔ modo 0 con ese peso en el shader único, sin romper la regresión (peso 0 = pase actual bit a bit) y leída por `render_worker`; vista previa si cabe, si no, reportarlo.
**Criterio (`D:/drifting-video/pruebas/2026-12-01-mezcla-escorzo/`):** 1. regresión con peso 0 (sha256 o 0 px de diferencia contra el render actual); 2. mapa de inestabilidad y su justificación; 3. parpadeo y resbalón en zonas con peso > 0.5 contra el pase solo; 4. ancho de la franja de doble patrón en px; 5. MP4 de 161 cuadros sobre el pase de T54 y recortes pase | mezcla.

## T56 — Integrar en la cadena el cierre de huecos (T52) y el relleno VDA (T53/T54), con la escala del patrón corregida — opus high, worktree
**Pedido de César (2026-12-01):** el combinado de T54 «se ve muy bien»; T55 (mezcla con el escorzo) terminó y no conviene. Integrar a la cadena.
**Código fuente (sin commit):** T52 en worktree agent-a133f999676b64e04 (`rellenar_huecos.py`: Laplace en 1/z por cuadro clave → puntos a `fused.ply` → Poisson y siguientes de nuevo; suavizado con sigma 14 / kappa 0,02194 de la base en vez del inferido 15,5 / 0,02393). T54 en worktree agent-a44de36a672f1f20b (`relleno_vda.py` con `--pase-base` y salida `origen/`, `malla_relleno.py`).
**Escala del patrón:** el relleno baja `ref` (4,594 → 4,415, patrón 4 % más denso). `ref` debe salir solo de la malla (origen 0 y 64), no del relleno. Toca `app/pase_posicion.py`; sin `origen/` el resultado no cambia.
**Criterio (`D:/drifting-video/pruebas/2026-12-01-cadena-completa/`):** 1. un comando desde cero sobre el item `calle` (con el solve de T50 ya en main) da pase con cobertura sin cielo 100 % y origen/; reanudable (2.ª corrida sin trabajo); `--sin-relleno` reproduce la cadena actual. 2. medidas del pase contra T54 (escalón, resbalón, residuo pareado, ruido de la fachada izquierda): dentro de márgenes razonables, explicadas si difieren (el solve ya no es el de r5v3). 3. ref con relleno = ref de la malla sola; regresión: pases sin origen/ dan render idéntico. 4. MP4 de 161 cuadros. 5. consecuencia nueva en ADR 0011 redactada (sin commit).

## T41 — Generar y registrar el pase de posición desde la app — opus high, worktree (en paralelo con T56)
**Pedido de César (2026-12-01):** que la app deje el pase listo sin comandos.
**Prueba:** en un item de video, una acción de la UI corre `herramientas/posicion/cadena_pase_posicion.py` como proceso aparte (sam2 venv, Blender, COLMAP, candado de GPU), muestra avance por paso desde su log, se puede cancelar, y al terminar registra el pase en meta.json con la convención que ya lee `app/pase_posicion.carpeta_del_item`; la vista previa (T39) y el render (T38) lo toman sin reiniciar. Reanudable si se corta.
**No toca:** `herramientas/posicion/cadena_pase_posicion.py` ni `app/pase_posicion.py` (los cambia T56); solo los llama.
**Criterio (`D:/drifting-video/pruebas/2026-12-01-pase-desde-app/`):** 1. en la vista previa de la UI (puerto 8765) el botón aparece solo en video, arranca, muestra pasos, cancela y reanuda (capturas + log). 2. una corrida completa desde la app sobre un item hasta pase registrado, y la vista previa y un render de 5 cuadros con ese pase. 3. items sin pase y fotos no cambian. 4. errores (sin Blender, sin COLMAP, GPU ocupada) llegan a la UI con mensaje legible.

## T60 — Verificar T59 (escorzo al revés, `geoBandsLod`) y lo pendiente de T58 (ADR 0011) — opus high, sin worktree (no toca el repo)
**Objetivo:** cerrar lo que T59 dejó sin verificar. No se cambia el shader; si algo falla, se reporta y César decide.
**Archivos:** lee `app/shaders/drifting_core.glsl` (HEAD a41a997) y el de 57783cf (T58) con `git show`. Escribe solo en `D:/drifting-video/pruebas/2026-12-05-verificar-escorzo-reves/`. Reusa `render_con_shader.py`, `hacer_mascara.py`, `medir.py`, `render_todo.sh` de `D:/drifting-video/pruebas/2026-12-02-tono-sin-bandas/`.
**Criterio:**
1. Regresión de lo cercano: capa Geometry en PNG, shader 57783cf contra HEAD, en calle (item `2026-12-01-cadena-completa/items/cadena`, cuadros 20/100/155), bosque mixkit-50847 (0/29) y foto (0/29). Tabla con % de px distintos, cuántos caen dentro de la zona donde `geoBandsLod` estira (máscara de MEDIDA, 0 y 3 px de dilatación) y cuántos fuera. Pasa si fuera de la máscara dilatada hay 0 px distintos (o se explica cada uno).
2. Movimiento: calle 161 cuadros con T58 y con T59. Medida del «respirar» entre octavas en la zona estirada (cambio entre cuadros consecutivos, contra T58 y contra la zona cercana del mismo render) y tira de cuadros consecutivos vista por el worker. Dice SÍ/NO respira, con cuadros y lugar.
3. Entregable para César: MP4 lado a lado T58 | T59 (161 cuadros, `--calidad edicion`) y un recorte ampliado del suelo lejano en video.
**Vista previa WebGL2 desde main:** la hace el Manager (puerto 8765), no el worker.
**ADR 0011:** el Manager redacta la consecuencia con los números de 1 y 2 (sin commit hasta el OK).

## T45 (2.º intento, 2026-12-05) — Separar las luminarias redondas del farol sobre la cadena actual (ADR 0011) — opus high, worktree nuevo desde main
**Estado previo:** f5 (`separar_fotometrico.py`, sin commit en `.claude/worktrees/agent-a8722298fdfbadf11/herramientas/posicion/`) bajó la membrana ~40 % sobre r5v3 y dejó 34–46 % del hueco a la z del farol; no se supo si lo que queda sale de huecos que la prueba no decide o del relleno de Poisson. Detalle: `D:/drifting-video/pruebas/2026-11-30-silueta-bordes/LEEME.md`, sección «T45».
**Qué cambió desde entonces:** la cadena (`herramientas/posicion/cadena_pase_posicion.py`, 20 pasos) ahora cierra huecos interiores con Laplace en 1/z (T52) y rellena con VDA alineada (T53/T54/T56), con solve de T50. Base de comparación: el pase de `D:/drifting-video/pruebas/2026-12-01-cadena-completa/` (no r5v3).
**Hipótesis del Manager (sin probar, el worker las confirma o descarta con una sonda barata antes de construir):**
1. El cierre de T52 interpola 1/z a través del hueco entre luminarias y puede volver a tender la membrana: medir la membrana en el pase actual por origen (malla / cierre T52 / VDA) con `origen/`.
2. La VDA ve las luminarias separadas del muro (borde limpio en monocular). Donde el pase dice «z del farol» y la VDA alineada dice «fondo» por más que el ruido de la alineación de ese cuadro, el píxel es membrana. El umbral sale de la distribución de (pase − VDA alineada) del propio cuadro, sin número por clip.
3. f5 colocado en la cadena actual, solo o combinado con 2.
**Criterio (carpeta `D:/drifting-video/pruebas/2026-12-05-luminarias-redondas/`):**
1. Membrana (`t45/membrana.py` de la prueba vieja, mismo rectángulo de 612 px) en 150/155/160: baja ≥ 80 % contra el pase actual, y un recorte del pase lo muestra. Luminarias, fuste y base no empeoran (`medir_engorde.py`).
2. Fuera de la cabeza del farol: px que cambian de z por cuadro (0, 80, 155, 239), con explicación; el suelo cercano del 239 no se va al fondo.
3. Residuo pareado p95 y error contra COLMAP no peores que el pase actual; cobertura sin cielo 100 %.
4. Paso nuevo en la cadena, reanudable y con opción de apagarlo; con él apagado el pase sale igual que el de main.
5. Recorte del render con Geometry (shader de HEAD) de la cabeza del farol, antes / después, cuadros 150/155/160, para César.
Si la sonda muestra que ninguna hipótesis separa, el worker para y reporta el diagnóstico (de dónde sale la membrana) en vez de seguir.

## T61 — Verificar en la app real (pywebview) lo que T41, T56 y T57 probaron solo con el servidor de prueba (ADR 0004, 0011) — opus high, sin worktree (no toca el repo)
**Objetivo:** cerrar «sin verificar: pywebview real, clic real del botón, salida por plazo del candado vista desde la app, app con el pase de la cadena completa». Solo verifica; un fallo se reporta con evidencia, no se arregla.
**Cómo sin tocar la biblioteca real ni la GPU ajena:** lanzador en `D:/drifting-video/pruebas/2026-12-05-app-real-pywebview/` que importa `app.config`, cambia `VIDEOS_DIR`, `PASES_DIR` y `GPU_LOCK` a rutas de esa carpeta (item `calle` copiado o enlazado desde `2026-12-01-cadena-completa/items/cadena` con su pase) y arranca la app de verdad (`app.main`, ventana pywebview/WebView2). Observación por CDP (`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=<puerto libre>`) o capturas de pantalla.
**Criterio:**
1. La ventana real abre el item con el pase de la cadena completa: estado «Listo», vista previa con Geometry dibujando (captura), consola sin errores, fps.
2. Clic real en el botón del pase con un candado ajeno puesto en el `GPU_LOCK` de prueba y plazo corto: la app muestra la salida por plazo con un mensaje legible (captura y texto) y queda usable; el candado ajeno sigue intacto.
3. Clic real con el candado libre: la corrida arranca, se ve el avance por pasos, se cancela desde la UI y suelta su candado. No se deja correr la cadena completa.
4. Lista de lo que se comporta distinto del servidor de prueba (`servir.py`), si algo.

## T65 — Color shifting (opus high)
Definición en ADR 0010 (±15°, ciclo ~2,5 s, por zonas grandes) y `ANALISIS.md` §4 de `D:/drifting-video/pruebas/2026-11-28-referencia-lokavision/`. Efecto textural: se evalúa en la coordenada de origen, como Geometry en el paso 5 de `main()`, y el drifting lo arrastra.
- Aceptación: 1. intensidad 0 = HEAD; 2. el tono medio por zona oscila con la amplitud y el periodo pedidos (medido en ≥ 3 zonas a lo largo de ≥ 2 ciclos); 3. zonas vecinas van desfasadas; 4. la luminancia cambia < 1 %; 5. cuadros para César.

## T66 — Environmental patterning (fable high; lo difícil)
Glosario: la textura del propio material reorganizada en motivos (arcos concéntricos estriados, hileras de puntos, encajes); sin color propio, grisáceo y translúcido; fijo sobre la superficie; efecto textural aparte de Geometry. Referencia: 4 recortes en `D:/drifting-video/pruebas/2026-11-28-referencia-lokavision/evidencia/` (`recorte_7m10_mano_bandas.png`, `recorte_3m23_encaje_en_barro.png`, `recorte_6m01_zarcillos_superpuestos.png`, `recorte_1m20_doble_exposicion_arcos.png`).
Hipótesis del Manager (el worker las confirma o las cambia, y dice por qué):
1. Coordenadas: las mismas de superficie que usa Geometry (`geoPos`, `geometryEn` con el pase de posición, ADR 0011) para que quede fijo en el mundo; sin pase, como Geometry sin anclaje. Reusar, no duplicar.
2. Sin periodo: centros de celda con jitter por hash (tipo Worley); cada celda elige por hash su familia (arcos concéntricos cortados a un sector y estriados en el radio, hilera de puntos sobre un arco, zarcillo). Sin espejos, para que no se lea la repetición.
3. «Hecho del material»: no se pinta color. El motivo (a) modula la luminancia de la base (más y menos, como un grabado) y (b) desplaza un poco la coordenada de lectura de la imagen a lo largo del gradiente del motivo, para que el grano siga al dibujo. Se pondera por el detalle local de la imagen (luma de mip fino menos mip grueso).
4. No toca lo que no es superficie: cobertura del pase; sin pase, saltos de profundidad.
5. Lejos no hace aliasing: mismo criterio de `geoBandsLod` (ADR 0011, escorzo al revés).
6. Aparece y desaparece entero, a ratos (parámetro; 0 = siempre).
- Aceptación: 1. intensidad 0 = HEAD; 2. en la calle con pase, el motivo queda en el mismo punto del mundo en 3 cuadros separados (error ≤ el de Geometry en el mismo punto); 3. en los píxeles tocados el tono no cambia y la saturación no sube; 4. no se lee periodo (autocorrelación de la máscara sin picos secundarios marcados); 5. tiempo por cuadro ≤ 1,5× HEAD; 6. recortes lado a lado contra los 4 de referencia para César, en calle y en una foto.

## T67 — Brechas contra Loka (Neon medium, solo lectura)
Lee `ANALISIS.md` de la referencia y `docs/GLOSSARY.md`, ADR 0005/0010/0011 y la lista de parámetros de `app/config.py`; entrega una tabla: rasgo visto en Loka → efecto del wiki → existe / parcial / falta → qué lo haría verse mejor. Salida en `D:/drifting-video/pruebas/2026-12-05-brechas-loka/BRECHAS.md`.

## T63a — Mensajes del candado (Neon medium)
Hallazgos 1 y 3 de T61, solo `app/pase_worker.py`: el mensaje de plazo sin líneas repetidas (~línea 286) y el aviso de espera con quién tiene el candado (~línea 206). El hallazgo 2 (dos fuentes del candado) espera a T45.
- Aceptación: una función pura que arma el mensaje a partir de la cola del log, y un script en `D:/drifting-video/pruebas/2026-12-05-mensajes-candado/` que la llama con la cola real de `D:/drifting-video/pruebas/2026-12-05-app-real-pywebview/` (consola_c2.log) y muestra el mensaje: una sola vez la línea del plazo, sin «reintento cada 20 s».

## T66b — Environmental patterning orgánico y con motivos sobrepuestos (fable high, worktree desde b95e017)
Pedido de César (2026-12-05 21:50): «los patrones deberían tener más variaciones orgánicas, sobrepuestas unas con otras» (confirmó: Environmental patterning). Coincide con el juicio del propio T66: arcos regulares, motivos sueltos con contorno, más oscuros y grandes que la referencia, se leen dibujados encima; los zarcillos de referencia son cintas anchas translúcidas.
Dirección del Manager (el worker la confirma o la cambia, y dice por qué):
1. Deformar el dominio de cada motivo con ruido de baja frecuencia en coordenadas de superficie (sigue anclado al mundo): arcos que ondulan, bandas de ancho y separación variables, centros que no son círculos perfectos.
2. Trazo irregular: ancho de línea, cortes y densidad de puntos modulados por ruido; nada de arcos idénticos repetidos.
3. Sobrepuestos: 2–3 capas de celdas con otra semilla, escala (p. ej. ×1, ×1,7, ×2,9) y giro, que se cruzan. Se combinan en la ganancia de luminancia (suma con saturación suave), no se tapan unas a otras.
4. Zarcillos como cintas anchas, translúcidas, que siguen líneas de flujo curvas (rizo de ruido) y pasan por encima de los motivos.
5. Más claro y fino: más motivos claros que oscuros, trazos más finos que en T66, densidad más alta por defecto.
6. Controles nuevos solo si hacen falta (p. ej. «Capas», «Orgánico»); los presets se actualizan.
Aceptación (carpeta `D:/drifting-video/pruebas/2026-12-05-ep-organico/`): los 6 de T66 (sección arriba), con 2 y 5 medidos igual que en T66, más: 7. fracción de los px tocados donde se superponen ≥ 2 capas con peso ≥ 20 %: ≥ 30 %; 8. lámina antes (T66) / después en los mismos cuadros (calle 20/100/155, foto) y contra `recorte_3m23_encaje_en_barro.png` y `recorte_6m01_zarcillos_superpuestos.png`, para César.

## T64b — Rehacer Diffraction: más fuerte, menos azul, menos lecturas (opus high, worktree desde b95e017)
OK de César (2026-12-05). Estado de T64 (`D:/drifting-video/pruebas/2026-12-05-vista-acuity-diffraction/LEEME.md` §4 y §5): débil, 50–60 % del color agregado cae en 210–240°, el píxel brillante pierde saturación, 37 lecturas por fase; foto 2000×1500 a 1,99× HEAD.
Dirección del Manager: menos anillos (3–4) o una estimación de distancia a lo brillante con 2–3 mips de la máscara de brillo, y el tono sale de esa distancia; que el espectro recorra los tonos de forma pareja (el primer anillo no azul pálido, pesos por anillo igualados); que el borde sume croma sin bajar la saturación de lo brillante. Visual acuity suppression no se toca.
Aceptación (carpeta `D:/drifting-video/pruebas/2026-12-05-diffraction-v2/`, método y scripts de la carpeta de T64): 1. intensidad 0 = HEAD; 2. dfAmt 0,5: ΔS en zona brillante > +3 en calle y foto, ΔS oscuro ≈ 0, ΔS del px brillante ≥ 0; 3. ningún sector de 30° > 30 % y ≥ 5 sectores ≥ 5 %; 4. tiempo de GPU con `ambos_geo` ≤ 1,5× HEAD en foto y calle; 5. lámina antes (T64) / después para César (calle y cielo de la foto).
