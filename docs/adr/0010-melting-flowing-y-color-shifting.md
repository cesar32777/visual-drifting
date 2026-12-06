---
status: proposed
---

# Melting y Flowing comparten un campo de ola en pantalla; el Color shifting tiñe todo el cuadro

César quiere los efectos de las referencias de Loka Vision en la app de video. Medimos «resurrection» (`D:/drifting-video/pruebas/2026-11-29-referencia-loka-resurrection/ANALISIS.md`) y salieron tres cosas: el melting es una ola de desplazamiento en coordenadas de pantalla, más fuerte en lo cercano; el flowing no gira, sino que es la escala chica de ese mismo campo; y el color shifting oscila ±15° de tono en zonas grandes (`D:/drifting-video/pruebas/2026-11-28-referencia-lokavision/ANALISIS.md`, §4). Por eso el Melting y el Flowing salen de un solo campo con dos escalas, y el Color shifting no depende del pase UV. Propuesto el 2026-11-29.

## Considered Options

- **Nombres:** se usan los de PsychonautWiki (Melting = la ola grande, Flowing = la escala chica). César los usaba al revés, y el slider de la app «Melting (flujo)» en realidad mueve el desplazamiento. Elegido PsychonautWiki para que el glosario siga una sola fuente.
- **Melting pegado a las superficies (pase UV) o en pantalla:** en pantalla. En «resurrection» el melting no sigue a los objetos.
- **Melting más fuerte en lo lejano** (lo que se había decidido el 2026-11-28): descartado por la medida. Lo cercano se mueve 1,3–1,45× más. Lo lejano tiene el mismo periodo, y por eso se ve más lento (0,7× de velocidad en pantalla).
- **Flowing en espiral:** no es el valor por defecto. En «resurrection» el rotacional está al nivel del ruido. El giro queda como un slider.
- **Color shifting pegado al pase UV, con manchas fijas en pantalla fuera de los planos:** descartado. El pase no cubre todo el cuadro, y la frontera de 16 px entre las dos clases de mancha se notaría al mover la cámara.
- **Flow map de dos fases para un melting que cae sin parar:** no hace falta. Las dos escalas van y vuelven, así que nada se acumula.

## Consequences

- **Capas nuevas:** el Melting y el Flowing son capas nuevas del visual drifting. César vio el resultado y considera redundante el drifting anterior (desplazamiento, velocidad de flujo, respiración, turbulencia, seguir formas, influencia de la profundidad y paralaje 3D sintético). Por eso sale de la interfaz y sus valores por defecto quedan en 0. Su código se borra del shader en un commit aparte, cuando se confirme con el uso que no hace falta (2026-11-29).
- **Interfaz:** un panel de efectos en tarjetas.
  - Se agregan con «+ Agregar efecto». Cada tarjeta se pliega y se despliega, y tiene un ojo para apagarla y una × para quitarla.
  - Las tarjetas se acomodan solas según el orden de la pila ([0005](0005-pila-de-efectos.md)). No se arrastran, porque el orden fijo es lo que permite una sola pasada del shader.
  - Cada tarjeta muestra de 1 a 3 sliders principales; el resto va en «Avanzado». Hay presets, como «Loka resurrection».
  - Los efectos se copian y se pegan entre fotos y videos, como en After Effects. Se seleccionan con clic en el nombre, Ctrl+clic o Ctrl+A, y se usan Ctrl+C / Ctrl+V o los botones del panel. Como cada efecto tiene una sola tarjeta por medio, pegar agrega las tarjetas que faltan y reemplaza los valores de las que ya están; no duplica. Se copian los parámetros y el ojo, pero nada propio del medio: profundidad, invertir ni duración de la foto. El portapapeles vive mientras la app está abierta.
  - Cada slider tiene un tooltip que dice qué hace.
  - La línea de tiempo con keyframes queda para después.
- **Identidad:** todos los sliders nuevos arrancan en 0. Con todos en 0, el cuadro sale idéntico byte a byte al de antes.
- **Melting**, en coordenadas de pantalla. Sliders (con el valor medido en Loka entre paréntesis):
  - Intensidad (≈ 0,6 % del alto, unos 6–7 px a 1080p);
  - Franjas: cuántas olas caben a lo alto (4–5 franjas de signo alterno, longitud de onda ≈ 0,5 del alto);
  - Ritmo: el periodo de subir y bajar (≈ 16 s);
  - Viaje: la velocidad con signo a la que se mueven las franjas (1,5–3 % del alto por segundo). El sentido en Loka no quedó resuelto. El espectro de `franjas.py` y el tronco dicen que bajan; `onda.py` dice que suben. Esto pasa porque la etiqueta «viaja +» de `franjas.py` estaba invertida: lo mostró una onda sintética, en `D:/drifting-video/pruebas/2026-11-29-melting-flowing/LEEME.md` §3. Lo que César ve es que bajan.
  - Horizontal: el peso de la ola horizontal (≈ 0,25 de la vertical);
  - Variación de dirección: la dirección se desvía despacio con el tiempo y por zonas;
  - Peso por cercanía (lejano ≈ 0,7× del cercano);
  - Desfase por profundidad (0 = todo en fase; no está confirmado en Loka).
  En los bordes entre capas de profundidad, cada lado toma su propio movimiento: respeta las siluetas.
- **Flowing:** es una octava más chica del mismo campo. Dentro de las formas infla y desinfla, en horizontal y en vertical a la vez (en Loka, el árbol: +0,76 de correlación). Respeta las siluetas. Lleva el pase UV donde lo hay y la pantalla donde no. Sliders:
  - Intensidad;
  - Escala;
  - Giro (0 = comprime y expande, 1 = remolinos);
  - Velocidad de giro;
  - Duración del episodio (~4 s);
  - Calma entre episodios (~6 s; con 0 queda siempre activo).
  Cada episodio lleva ±20 % de azar en su duración.
- **Color shifting:** tiñe todo el cuadro, incluido Geometry. Son zonas grandes y suaves (del orden de un tercio del cuadro), fijas en pantalla. Sliders: Amplitud (Loka ±15°) y Velocidad (ciclo de ~2,5 s).
- **Alcance:** solo en la app de video, no en `index.html`.
- **Orden de trabajo:**
  1. Un agente hace el Melting y el Flowing juntos, porque comparten el campo.
  2. Después va el Color shifting.
- **Validación:** MP4 lado a lado de la calle (Pexels 9834836) y del bosque de «resurrection» con los valores medidos, contra el original. Los mira César.
- Color shifting construido (2026-12-05): se aplica después de Geometry en el bloque textural, así que también tiñe el patrón; gira el tono en Oklab y conserva la luminancia. Las zonas quedan fijas en la imagen y el drifting las arrastra. Medido: con intensidad 0 la salida es idéntica; en la foto, 13–15° de amplitud y 2,5 s de periodo; el brillo cambia menos de 1 %. Sin verificar: tiempo por cuadro. Prueba en `D:/drifting-video/pruebas/2026-12-05-color-shifting/`.
- Color replacement (2026-12-06, T80): es un efecto aparte del Color shifting (mapa de paleta, no giro de tono). Va después de él en la pila y tiñe también Geometry y los motivos de EP; con intensidad 0 el render es idéntico al de HEAD. Presets: Paleta falsa, Neón verde, Rojo a ratos, Lila y Gris. Neón verde cubre todo el cuadro (Cobertura 1), porque con zonas de ruido la mancha caía sobre el cielo sin seguir a ningún objeto; teñir por objeto pediría el mapa de piezas. Medido: paleta a ΔE76 0,16; ×1,14 por cuadro en la calle; 60 FPS en la vista previa con los 8 efectos. Prueba en `D:/drifting-video/pruebas/2026-12-06-color-replacement/`.
