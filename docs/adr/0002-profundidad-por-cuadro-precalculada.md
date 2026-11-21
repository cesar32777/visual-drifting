---
status: accepted
---

# La profundidad por cuadro se calcula una vez con Video Depth Anything y se reutiliza

En video, la profundidad por cuadro se calcula antes de ver el efecto, con Video Depth Anything en Python (con xformers), y se guarda junto al clip para no repetirla. No se usa el modelo de fotos que corre en el navegador, aunque ya esté integrado en [index.html](../../index.html).

## Considered Options

- **Modelo de fotos cuadro por cuadro (Depth Anything V2 en el navegador):** descartado. Tarda unos 45 minutos por minuto de video y escala cada cuadro por separado, así que la profundidad parpadea y hace saltar la oclusión y las siluetas.
- **Profundidad del primer cuadro para todo el clip:** descartado. Solo sirve con cámara fija, y los clips del usuario tienen paneo o zoom.
- **Video Depth Anything:** elegido. Es coherente entre cuadros y tarda unos 2 minutos por minuto de video en la RTX 3060 (extrapolado, no medido en clips largos).

## Consequences

- El modelo (Small o Base) se elige comparando ambos con un clip de prueba. Base es CC-BY-NC: solo es válido mientras el uso sea no comercial.
- Resultado (2026-11-20): el usuario comparó los dos render finales del clip de los pinos y eligió Base. Es el modelo por defecto (`DEFAULT_MODEL` en [app/config.py](../../app/config.py)); Small sigue disponible en el selector.
- La profundidad del modelo es relativa y sin normalizar; hay que normalizarla por clip, no por cuadro.
