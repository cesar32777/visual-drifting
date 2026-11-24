---
status: superseded-in-part by 0006
---

# La primera meta se construye sin Blender

Se había elegido Blender para llevar el visual drifting a video ([HANDOFF_BLENDER.md](../historial/HANDOFF_BLENDER.md)) y quedó instalado. El 2026-11-12 se decidió que la primera meta es solo un render final que se vea bien, hecho con una aplicación local propia, y que Blender se retoma después.

Blender solo se justifica por la compensación de cámara con tracking y por los efectos 3D futuros. Antes de pagar ese costo hay que ver con un clip real si el vidrio de ducha molesta: la primera prueba va sin compensación de cámara.

## Consequences

- El entorno de Blender 5.3 y lo comprobado sobre su módulo `gpu` ([HANDOFF_CONTINUACION.md](../historial/HANDOFF_CONTINUACION.md)) quedan sin usar por ahora; no borrarlos.
- Si el vidrio de ducha resulta inaceptable, la compensación de cámara se decide entonces, y Blender es una de las opciones.
- Resultado (2026-11-20): el usuario vio el render final del clip de los pinos (cámara que avanza) y el vidrio de ducha no le molesta. No se construye compensación de cámara.
- Revisión (2026-11-23): Geometry cambió el caso. Con patrones nítidos el vidrio de ducha sí molesta, y la meta de Geometry exige que el patrón tome la perspectiva de la superficie y viaje con la escena. La compensación por flujo óptico se probó y se descartó. Blender pasa de pospuesto a planeado, con el alcance que fija [0006](0006-blender-entrega-pase-uv.md).
