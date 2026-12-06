---
status: accepted
---

# Los efectos se aplican en una pila de orden fijo: texturales, drifting, lente

El motor aplica los efectos en tres bloques y siempre en este orden:

1. **Texturales:** Geometry (con su aparecer y desaparecer entero), colores y color shifting. Se pegan a las superficies de la imagen.
2. **Visual drifting:** deforma todo lo anterior, imagen y patrones juntos.
3. **Lente:** aberración cromática y desenfoque radial en los bordes del cuadro. Son efectos de cámara y no se derriten.

Cada efecto se puede encender y apagar por separado. La salida sigue siendo un solo render final en MP4. Decidido el 2026-11-23 en el grilling de Geometry.

Hasta este ADR, Geometry se dibujaba después del drifting, encima de la imagen ya derretida, y por eso el patrón no se deformaba con el flujo. Para invertirlo, los efectos texturales se evalúan en la coordenada de la imagen original de la que el drifting toma el color, dentro de la misma pasada del shader.

## Considered Options

- **Geometry encima de la imagen derretida (lo que había):** descartado. El patrón queda plano sobre la pantalla y no participa del derretido.
- **Renderizar cada efecto como capa aparte y componer en otro programa:** fuera por ahora. Se retoma solo si hace falta componer fuera del motor.

## Consequences

- Los efectos texturales se calculan una vez por cada fase del flujo, no una vez por píxel. Costo sin medir.
- Todo efecto nuevo declara en qué bloque vive.
- Bloque de lente (2026-12-05): en lugar de aberración cromática y desenfoque radial, el tercer bloque lleva **Visual acuity suppression** y **Diffraction**, con el nombre y la definición de PsychonautWiki. Son efectos de la vista y no de cámara; siguen después del drifting y no se derriten. Motivos: el proyecto usa el vocabulario del wiki, y en la referencia de Loka se midió que no hay aberración cromática (desfase rojo–azul menor que 0,05 px). El wiki no dice en qué zonas se pierde la nitidez, si va y viene, ni si los espectros se mueven: eso se decide al construirlos. Ninguno de los dos está construido.
- Environmental patterning (2026-12-05): 3 capas de motivos que se cruzan y se suman con saturación suave, más cintas por curvas de nivel de ruido; el dibujo se deforma con ruido en coordenadas de superficie, así sigue fijo al mundo. Las capas, los planos y las dos fases van en bucles con el cuerpo compartido: si cada llamada se inlinea aparte, ANGLE (Direct3D 11) no enlaza el shader.
- Diffraction (2026-12-05): mide lo brillante con min(r,g,b) y no con la luminancia, con umbrales fijos por escala (0,92·th y 0,88·th; defecto 0,46), así los faroles tienen halo y los muros al sol no. Dos mips desenfocados con un disco hexagonal de 7 lecturas, para que el halo de una luz chica salga redondo y caiga suave; el tono sale del cociente entre escalas, con dos órdenes de espectro. T64e (2026-12-06): el halo se desenfoca en un círculo de 13 lecturas de 1 texel, llega a pleno desde M2 = 0,006 (antes 0,03) y deja un solo orden de espectro, porque el grano salía de los dos órdenes; el anillo del farol pasa de ΔS +4,3 a +29,9.
- Visual acuity enhancement (T78, T78b, 2026-12-06): efecto textural nuevo, después de Environmental patterning y antes de Color shifting, que da más relieve a lo que ya lo tiene, con una ganancia de luminancia por píxel (el tono no cambia). No usa la normal del pase de posición, porque su ruido salía en manchas. Solo realza el detalle simétrico: una cresta o un valle que difiere con el mismo signo de sus dos vecinos opuestos. Así la textura gana +26–29 % de relieve a 0,7 y el borde de un objeto no se contornea: el contorno del farol bajó a menos de la mitad que en v3. Tiempo por cuadro: 1,02× en el render completo con todos los efectos, y 1,10× de GPU por dibujo con el relieve a 0,7 (mediana de 3 pares, de 1,07 a 1,18×, con ~30 % de carga de escritorio; regresión en `D:/drifting-video/pruebas/2026-12-06-regresion-lote/RESULTADO.md`). Medidas en `D:/drifting-video/pruebas/2026-12-06-relieve/LEEME.md`.
- Symmetrical texture repetition (T77c, 2026-12-06): efecto textural, el primero de la pila (antes de Geometry), que repite el borde de cada pieza de la superficie en líneas finas paralelas (referencia: Loka «bleach»). Las líneas son curvas de nivel de la distancia al borde de pieza más cercano. Esa distancia la arma fuera de línea `herramientas/piezas/campo_eco.py`, con las piezas de SAM 2.1 en 5 cuadros clave, y se guarda en el mundo con el pase de posición (en una foto, en la imagen). Así el eco queda tan fijo como Geometry (p50 ~0,1 px, frente a 1,4–2,1 px cuando se leía la luma de cada cuadro) y no parpadea. Sin campo no hay eco. El ángulo de las líneas contra los bordes da 16,3° en el cuadro 20 de la calle, con un límite de 15°; César lo aprobó viéndolo. Tiempo: 1,04× en el render completo, y 60 FPS en la vista previa con Geometry y el relieve. Campo de la calle: ~247 s y 36 MB. Medidas en `D:/drifting-video/pruebas/2026-12-06-eco-piezas/LEEME.md`; regresión sobre main en `2026-12-06-t77c-integracion/RESULTADO.md`.
