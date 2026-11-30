---
status: accepted
---

# El render final lo genera Python, cuadro por cuadro, con el mismo shader que la vista previa

El render final no es una grabación de la vista previa: Python recorre el clip cuadro por cuadro, aplica el shader y codifica el resultado con ffmpeg. El shader es uno solo y lo usan la vista previa y el render final, para que lo que se ajusta sea lo que sale. Por eso el tiempo del efecto avanza con el tiempo del clip y no con el reloj.

## Considered Options

- **Grabar la vista previa en tiempo real:** descartado. Pierde cuadros si la máquina no alcanza y ata la calidad del resultado a la velocidad de la vista previa.
- **Que el navegador genere el archivo cuadro por cuadro:** descartado. Tiene menos piezas, pero la profundidad por cuadro ya vive en Python y el usuario pidió que el proceso no dependa de la web.

## Consequences

- El render final siempre sale a la resolución y cuadros por segundo del clip, sin importar la calidad de la vista previa.
- **Capa de Geometry con alfa** ([ADR 0011](0011-reconstruccion-densa-con-pase-de-posicion.md), «Salida»). Opción `--capa-geometry png|prores` de `app/render_worker.py`, apagada por defecto (sin ella el MP4 sale byte a byte igual), solo para video y con Geometry encendido. Junto al MP4 horneado salen `<stem>_sin_geometry.mp4` (el mismo render con Geometry apagado: el fondo) y la capa: `<stem>_geometry/capa_NNNNN.png` (RGBA, alfa recto) o `<stem>_geometry.mov` (ProRes 4444 con alfa, `prores_ks`). El render entra en `meta.json` con `capa_geometry`. Cuesta dos pasadas más del shader por cuadro. En la interfaz todavía no hay interruptor.
- **Geometry no es una capa encima, y la capa es una aproximación honesta:** el velo tiñe la imagen (la multiplica) y la Fusión con la superficie la ilumina y la oscurece, así que el resultado depende del fondo. El shader (`u_capa = 1`) calcula en la misma pasada la mezcla de fases con y sin Geometry, de modo que la capa ya sale deformada por el drifting, y despeja el alfa más chico que, puesto en modo normal sobre ese fondo, da el horneado (alfa redondeado hacia arriba a 1/255). El recorte a lo visible sale solo: donde Geometry no pinta (máscara de superficie, fuera del peso del pase UV) el alfa es 0. Consecuencia: la capa reproduce el horneado solo sobre **su** fondo; si en el editor se corrige el color del fondo o se pone otro, el patrón no lo sigue. Con Fusión el alfa es bajo y amplio (relieve de luces y sombras sobre toda la superficie) y el color de la capa lleva la propia textura; sin Fusión el alfa es más alto y se concentra en las bandas. Medido en la calle, 60 cuadros, sin pérdida: diferencia máxima 1–2 niveles de 8 bits con y sin Fusión (`D:/drifting-video/pruebas/2026-11-29-capa-geometry-alfa/LEEME.md`).
- **Calidad de color del MP4:** el patrón saturado y fino pierde el croma en H.264 4:2:0, y bajar el crf casi no lo arregla. Por eso `--calidad edicion` de `app/render_worker.py` saca H.264 4:4:4 con crf 12, para el MP4 horneado y también para el fondo de la capa. Medido en la calle sin Fusión: 36,6 dB contra 27,2 de 4:2:0 crf 17 y 37,8 de ProRes 4444, que pesa 9 veces más. Por defecto (`estandar`) se queda en 4:2:0 con crf 17, porque se abre en cualquier reproductor, y las redes de todos modos recodifican a 4:2:0. Medido en `D:/drifting-video/pruebas/2026-11-29-calidad-color/LEEME.md`. En la interfaz todavía no hay selector.
- **Enganche del pase de posición (ADR 0011):** cuando exista, su cobertura entra en `geoConPase` como hoy el peso del pase UV, y la capa la hereda sin cambios en `capaSobre` ni en el worker.
- La forma de la interfaz (ventana nativa en Python, sin HTML) seguía abierta al escribir esto; ver [HANDOFF_APP_VIDEO.md](../historial/HANDOFF_APP_VIDEO.md).
