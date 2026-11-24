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
- La forma de la interfaz (ventana nativa en Python, sin HTML) seguía abierta al escribir esto; ver [HANDOFF_APP_VIDEO.md](../historial/HANDOFF_APP_VIDEO.md).
