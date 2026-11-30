---
status: proposed
---

# Geometry se tiende sobre una reconstrucción densa con un pase de posición, no sobre planos

Los planos trackeados del pase UV ([0006](0006-blender-entrega-pase-uv.md), [0008](0008-varios-planos-en-el-pase-uv.md), [0009](0009-geometry-lee-el-pase-uv.md)) piden trabajo manual: decidir cuántos planos hay, dónde va cada uno y cómo se recorta. Desde el 2026-11-24, cada prueba arregla un caso y abre otro: fachadas, focal, ejes, el piso como rampa que se come las escaleras y las banquetas, el recorte por profundidad, los oclusores como el farol y la medida del lienzo. Se decide reconstruir la escena densa, con un punto 3D por píxel calculado de forma programática, y entregar un **pase de posición**: la posición en el mundo y la normal de cada píxel. Geometry se proyecta en triplanar desde esa posición. Criterio de César: nada de trabajo manual por clip. Propuesto el 2026-11-29.

## Considered Options

- **Seguir con planos** (T27 escaleras y muro del canal, T28 oclusores, T30 lienzo): descartada. Cada superficie nueva es un plano más colocado a mano.
- **Malla fusionada + UV automático** (xatlas o similar): conserva el contrato UV de hoy, pero hay que desplegar una malla ruidosa y el patrón se corta en las costuras.
- **Pase de posición + normal, con Geometry en triplanar:** elegida. No hay que desplegar nada ni hay costuras entre planos. Cambia el contrato del pase y de `app/shaders/drifting_core.glsl`.

## Consequences

- **Solo lo visible:** el pase lleva, por píxel, la superficie que se ve en ese cuadro; lo que queda detrás no tiene patrón.
- **Salida:** el render final sigue dando el MP4 horneado y, además, puede sacar Geometry como capa aparte con alfa, recortada a lo visible, para componerla en el editor de video.
- **Objetos en movimiento:** la meta es que personas y coches también lleven su patrón pegado, y eso es un frente aparte (reconstruirlos y seguirlos por separado). En la primera prueba se enmascaran con SAM 2, porque su posición en el mundo no es fija.
- **Planos congelados:** el código de 0008 y 0009 (`herramientas/tracking/pase_uv.py`, `app/pase_uv.py`, el camino `geoConPase` del shader) no se borra ni se extiende. Se quita cuando lo denso iguale o mejore su residuo. T27, T28 y T30 quedan descartadas.
- **Primera prueba:** la candidata 1 de `D:/drifting-video/pruebas/2026-11-28-reconstruccion-multivista/LEEME.md`, es decir, Video Depth Anything alineado a las poses de Blender con la escala del SfM, sobre la calle (Pexels 9834836). Mide los puntos SfM por cuadro y por zona, el salto de escala entre cuadros contiguos y el residuo por correlación de fase de `herramientas/tracking/comparar_pase_uv.py` en los cuadros 0, 60 y 119, adaptado al pase de posición para que se pueda comparar con el de los planos. Si la profundidad por cuadro no basta (el patrón nada), se decide entre fusionarla en una malla o pasar a la candidata 2 o 3.
- **Resultado (2026-11-29):** la profundidad VDA de cada cuadro, alineada al SfM, no basta. No tiembla entre cuadros (salto de escala de 0,06 %), pero se despega poco a poco, porque la forma de VDA tiene un error de 8 % de mediana y 60 % de p95 que ningún ajuste de escala corrige. Se pasa a estéreo multivista con las poses de Blender (COLMAP denso). Detalle en `D:/drifting-video/pruebas/2026-11-29-pase-de-posicion/LEEME.md`.
