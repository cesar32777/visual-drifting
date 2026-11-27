---
status: accepted
---

# Blender entrega un pase UV y comparte el mismo shader; el render final sale de nuestro motor

Para que Geometry tome la perspectiva del suelo y las paredes y se quede pegado a ellas cuando la cámara se mueve hace falta conocer la cámara. En las tomas con cámara en movimiento, Blender hace el tracking, arma la cámara 3D y en su escena se colocan los planos (suelo, paredes). De Blender sale un **pase UV** por cuadro: por cada píxel, qué punto de cada plano se ve ahí. Nuestro motor dibuja Geometry con esas coordenadas en lugar de las de pantalla y aplica después el drifting y la lente ([0005](0005-pila-de-efectos.md)). Decidido el 2026-11-23.

Funciona con y sin Blender:

- **Sin Blender:** el motor usa la profundidad para el escorzo (acostar el patrón en el suelo), sin anclaje.
- **Con pase UV:** la app carga el pase junto a la toma y los sliders se mueven con vista previa en tiempo real sobre la perspectiva de Blender.
- **Add-on de Blender:** muestra y ajusta los bloques texturales sobre los planos trackeados, con los mismos sliders. Lee el mismo `app/shaders/drifting_core.glsl` con una envoltura para el módulo `gpu`; no hay copia del patrón. El drifting y la lente se aplican después en nuestra app, porque Blender 5.3 no genera mipmaps y «seguir formas» los necesita.

Los valores de los sliders se guardan en el mismo `meta.json` del elemento, los mueva la app o el add-on.

## Considered Options

- **Pasar el shader entero a Blender y renderizar ahí:** descartado. Dos copias del patrón que mantener iguales, y los mipmaps habría que rehacerlos.
- **Exportar Geometry como video plano con transparencia y pegarlo en Blender como capa 3D:** descartado como camino principal. La capa no ve la imagen de debajo y pierde la fusión con la superficie, la máscara de superficie y las piezas. Queda como atajo.
- **Blender exporta cámara y planos y el motor hace la proyección:** equivalente al pase UV, pero mete matemáticas de cámara en el motor.
- **Compensación por flujo óptico acumulado:** probada el 2026-11-22 y descartada; a los 5 s el 42 % del cuadro tenía más de 20 px de error.

## Consequences

- Orden de construcción: primero tracking y pase UV cargado en la app; después el add-on.
- Sin verificar: que el cuerpo del shader compile en el módulo `gpu` de Blender 5.3 con solo cambiar las declaraciones.
- Primera prueba (2026-11-26, clip de ladrillo, `herramientas/tracking/pase_uv.py`): una pared real no es un plano exacto. Con un solo plano el pase se corre hasta ~14 px donde la pared se aparta 2-3 % de la profundidad. La superficie es el plano desplazado a lo largo de su normal según los puntos 3D del tracking (`--superficie malla`); sigue saliendo un EXR con las coordenadas en el plano. Residuo contra el cuadro 0: 0,81 px con malla, 1,03 px con plano y 0,75 px con la homografía del prototipo del [0007](0007-mapa-de-piezas-en-coordenadas-del-plano.md). Entre cuadros cercanos la malla queda en 0,53-0,68 px y la homografía en 1,5-2,8 px. El mapa de piezas del 0007 se dibuja sobre un lienzo armado con homografías; con el pase UV, el lienzo debería armarse en las coordenadas del pase.
- La malla es el default de `pase_uv.py`. Con el lienzo propio de cada método (`herramientas/tracking/lienzo_uv.py`), el corrimiento p95 es 2,7 px con la malla y 8,5 px con la homografía.
- Pendientes cerrados el 2026-11-26:
  - Con la malla corregida, el residuo contra el cuadro 0 queda igual (0,82 px).
  - SAM saca 113 piezas sobre el lienzo de la malla.
  - El tamaño de celda casi no influye. Un sigma más chico (0,75 × separación) baja el p95 lejos de los puntos de 3,6 a 2,5 px. El valor por defecto no cambió: es un solo clip.
- Límite: en un clip de calle con la cámara avanzando (Pexels 9834836), el solve automático de Blender no arranca. Con focal libre da 54 px de error. Con focal fija responde «no good keyframes».
  - Antes de cargar el pase en la app hace falta elegir los keyframes a mano o pedir clips con más paralaje lateral.
  - En esa calle, además, un solo plano (o la malla sobre él) no cubriría el piso y las dos paredes.
- Con `--keyframes 1 30` y `--detectar-cada 20` (más umbral 0,1), el solve de la calle funciona: 0,34 px y 145 pistas. Pero la focal libre cae a 495 px.
  - El plano único toma solo la fachada izquierda (51 de 145 puntos) y el corrimiento sube a 3,75 / 13,5 px.
  - Para escenas con piso y paredes, una sola superficie no basta: se decide aparte entre varios planos y profundidad densa.
