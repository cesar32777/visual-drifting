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

- **Capas nuevas:** el Melting y el Flowing son capas nuevas del visual drifting. El slider viejo «Melting (flujo)» pasa a llamarse «Desplazamiento». La turbulencia actual no se toca; después de ver el MP4 se decide si el Flowing la reemplaza.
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
