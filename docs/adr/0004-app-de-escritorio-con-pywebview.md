---
status: accepted
---

# Aplicación de escritorio con pywebview y HTML, no aplicación web ni Qt

La aplicación corre como ventana de escritorio en Python con `pywebview` (WebView2 en Windows), reutilizando la interfaz HTML/WebGL2 de [index.html](../../index.html), mientras Python calcula la profundidad (en modo video y modo foto, sin internet) y genera el render final con `moderngl`. Esta decisión cierra la forma de la interfaz que quedó abierta en [0003-render-final-en-python-con-el-mismo-shader.md](0003-render-final-en-python-con-el-mismo-shader.md).

## Considered Options

- **Aplicación web local en el navegador:** descartada. El usuario pidió una aplicación de escritorio que no corra en el navegador.
- **Qt (PySide6) + `moderngl` sin HTML:** descartada. Obliga a reescribir la interfaz desde cero cuando el usuario no rechaza HTML y ya existe [index.html](../../index.html).
- **Tauri (Rust + HTML):** descartada. Agrega un segundo lenguaje y cadena de compilación cuando la profundidad y el render final ya viven en Python.

## Consequences

- La aplicación reemplaza a [index.html](../../index.html) e incluye modo foto y modo video en un mismo programa.
- Para evitar desfase en la vista previa de video dentro de WebView2, tras calcular la profundidad por cuadro se genera un video empaquetado temporal (color arriba, mapa de profundidad abajo, 8 bits); el render final usa los EXR float con `moderngl`.
- `pywebview` y `moderngl` aún no están instalados ni probados en la máquina de desarrollo; validar ambos con el shader actual es el primer paso técnico antes de construir la interfaz.
