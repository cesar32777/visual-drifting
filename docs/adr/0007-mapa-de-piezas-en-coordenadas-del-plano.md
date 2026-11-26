---
status: accepted
---

# El mapa de piezas se saca una vez en la vista de frente del plano y el pase UV lo lleva a cada cuadro

Con cámara trackeada ([0006](0006-blender-entrega-pase-uv.md)), el [mapa de piezas](../GLOSSARY.md) no se sigue en el video: se arma la vista de frente de cada plano (suelo, pared), SAM 2.1 la segmenta una sola vez con su generador de fotos y el mapa queda en coordenadas del plano. En cada cuadro, el pase UV dice qué punto del plano se ve en cada píxel y, con eso, a qué pieza pertenece. Propuesto el 2026-11-25; aceptado el 2026-11-26 tras el prototipo con homografías.

## Considered Options

- **Propagar las piezas en el video con el predictor de SAM 2:** medido el 2026-11-25 en el clip de los pinos, 120 cuadros a 1280×720, RTX 3060. Funciona, pero tarda ~5 s por cuadro con 72-80 piezas (unos 25 min por 10 s de video), conserva el 66-69 % de las piezas al cuadro 119 y tiene un pico de 11,5 de 12 GB al arrancar. En fotos falla cuando las piezas se ven chicas por la perspectiva (ladrillo en perspectiva: 1-3 % de cobertura).
- **Filtro de contraste por cuadro (juntas → regiones cerradas):** no probado. Es casi gratis, pero parte las piezas con grietas o manchas, funde las que tienen junta del mismo tono, y los ids cambian de un cuadro a otro sin un seguimiento aparte.
- **SAM 2 sobre la vista de frente + pase UV:** elegida. Segmenta una vez, sin perspectiva (las piezas del fondo tienen el mismo tamaño que las de adelante) y los ids quedan pegados a la superficie porque los lleva el tracking. Prototipo del 2026-11-26 (clip de pared de ladrillo, 120 cuadros, homografía en lugar del pase UV): ~156 s en total (SAM una vez 128 s por 9 mosaicos, llevar ids ~1 ms por cuadro) contra ~660 s de la propagación; en los cuadros 60 y 119 cada pieza sigue sobre el mismo ladrillo.

## Consequences

- Depende del tracking y del pase UV de 0006, que aún no existen. Mientras tanto se prueba con una homografía de OpenCV por cuadro sobre un clip de pared plana, que hace el papel del pase UV.
- La orientación de cada pieza se mide sobre el plano, no sobre la pantalla.
- Sin Blender (solo profundidad, sin anclaje) no hay coordenadas del plano. Para ese caso queda la propagación de video o no usar piezas; sin decidir.
- La cobertura del prototipo fue baja (17-22 % de cada cuadro): los ladrillos con junta del mismo tono no pasan el filtro de piezas y la zona que la vista de frente estira más de 2,5× queda fuera. Es un límite de la segmentación, no del método.
- Sin verificar: que una sola vista de frente cubra todo lo que la cámara recorre, y que el pase UV de Blender tenga la precisión necesaria para no correr los bordes de las piezas.
- Script y resultados de la prueba: `herramientas/piezas/` en el repo; imágenes, métricas y clips en `D:\drifting-video\pruebas\2026-11-24-mapa-de-piezas\`.
