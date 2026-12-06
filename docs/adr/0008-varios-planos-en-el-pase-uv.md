---
status: superseded by 0011
---

# El pase UV admite varios planos y marca en cada píxel cuál de ellos se ve

Una escena con piso y paredes no cabe en un solo plano. En el clip de la calle (Pexels 9834836), el plano único toma la fachada izquierda (51 de 145 puntos) y proyecta el piso y el cielo sobre ella: el corrimiento en el lienzo sube a mediana 3,75 / p95 13,5 px (ladrillo: 0,81 / 2,7). Propuesto el 2026-11-26.

## Considered Options

- **Varios planos por RANSAC en secuencia:** elegida.
  1. Se ajusta un plano, se quitan sus puntos y se repite mientras queden suficientes.
  2. Cada plano se renderiza como una superficie recortada a la zona de sus puntos.
  3. El z-buffer de Blender decide qué plano se ve en cada píxel, así que las oclusiones salen solas.
  - Reusa todo lo que ya hay: tracking, solve, malla por plano, EXR y lienzo.
- **Profundidad densa** (estimador monocular o multivista): da más detalle entre puntos, pero agrega un modelo, su escala y la consistencia entre cuadros. Además, las piezas de [0007](0007-mapa-de-piezas-en-coordenadas-del-plano.md) necesitan una superficie con coordenadas (u, v) desplegables, y una nube densa no las da sin otro paso.
- **Una malla única sobre todos los puntos:** sin coordenadas (u, v) bien definidas en las esquinas entre planos; descartada.

## Consequences

- **Contrato del EXR:** R = u y G = v, en el sistema propio de cada plano. B = índice del plano (0, 1, 2…; −1 o sin cobertura donde no hay plano). A = cobertura. Un pase de un solo plano tiene B = 0, así que los lectores actuales siguen funcionando si ignoran B.
- `camara.json` lista los planos con su centro, normal, ejes u/v, extensión e inliers.
- El lienzo de [0007](0007-mapa-de-piezas-en-coordenadas-del-plano.md) se arma por plano: un lienzo y un mapa de piezas por cada índice.
- Sin verificar: cómo se comporta con 3 planos o más (piso incluido) y las piezas SAM por plano.
- Focal (2026-11-27): con la focal fija entre 500 y 1000, el error del solve y el paralelismo de las fachadas no cambian de forma clara, así que ninguna métrica elige una focal. Con la focal libre, el solve no repite la misma focal entre corridas (496,7 y 505,9), y con 505,9 aparece un tercer plano de 10 inliers.
- La malla desplazada no sirve en paredes vistas casi de canto. Sus bultos tapan la superficie de detrás y dejan manchas sin mapa en el lienzo. Con `--superficie plano`, la fachada izquierda queda sin manchas: 1,16 / 7,2 px y el doble de parches. En planos rasantes hay que usar el plano liso o limitar la altura de la malla.
- **Ejes (u, v) de cada plano:** v sale de la y de la cámara del cuadro 1, proyectada sobre el plano, y u = v × n, con n orientada desde el plano hacia la cámara. En un piso visto desde arriba se usa la x de la cámara.
  - Así el lienzo sale derecho: v hacia arriba y u hacia la derecha, vistos desde la cámara.
  - Antes, u salía de la x de la cámara proyectada; con la pared casi de canto esa proyección es corta, y el lienzo salía girado unos 180°.
  - Orientar n con el eje z de la cámara no alcanza en paredes vistas casi de canto.
  - En el ladrillo, el lienzo mejora de 0,81 / 2,7 a 0,72 / 2,3 px.
- Primera prueba (2026-11-27, calle, `--planos 4`): RANSAC se para en 2 planos, porque el tercero tendría 11 inliers y sería casi una recta.
  - Los dos planos son las dos fachadas: 51 y 38 inliers, 29 % y 35 % del cuadro.
  - Corrimiento en el lienzo (mediana / p95): 1,25 / 9,75 px y 0,60 / 8,23 px. Con el plano único era 3,75 / 13,5.
  - El piso no sale como plano: tiene pocos puntos trackeados. El piso, el cielo y el fondo (36 %) quedan sin pase.
  - El recorte (caja en u, v de los inliers con un margen del 20 %) hace que los planos se pasen un poco hacia el cielo por arriba.
  - `--margen-arriba` (2026-11-28) separa el margen del borde v máximo; `camara.json` guarda los dos márgenes. Como v no coincide con la vertical del edificio, el techo cae en diagonal y ningún margen en v sigue la cornisa. En la calle, 0 mide mejor que 0,2 y 0,05 mete outliers; por eso el default es 0. Detalle en `D:/drifting-video/pruebas/2026-11-28-piezas-por-plano/LEEME.md`.
  - `--ejes horizontales` (default desde 2026-11-28) gira (u, v) de cada plano según la dirección de bordes más frecuente en el cuadro 1 (±25° de u; si el pico queda bajo 0,025, no gira). La cornisa de la calle pasa de 6,40° a 0,49°; el ladrillo no gira y da lo mismo. Las verticales de la fachada no quedan a 90° de las horizontales (~24° de cizalla con focal 1000), así que no se pueden enderezar las dos a la vez. `--ejes camara` es el comportamiento anterior. Detalle en `D:/drifting-video/pruebas/2026-11-28-ejes-verticales/LEEME.md`.
- Cambio de contrato: B vale 0 donde hay un solo plano (antes valía 1); ningún lector lo usaba. Con `--planos 1`, el ladrillo da los mismos números que antes: 0,411 px, y lienzo 0,807 / 2,725.
- `--piso` (2026-11-28, apagado por defecto): después del solve detecta y sigue puntos solo en la mitad baja del cuadro, los triangula con las cámaras ya resueltas y busca un plano casi perpendicular a las fachadas, con la cámara encima. En la calle sale un piso de 29 inliers (~23 % del cuadro), y el lienzo de las fachadas mejora un poco porque pierden la franja de abajo. Los escalones y el muro del canal quedan dentro del piso como una rampa lisa. Detalle en `D:/drifting-video/pruebas/2026-11-28-piso-calle/LEEME.md`.
- Focal de la calle (2026-11-28): por puntos de fuga sale entre 615 y 655 px (`herramientas/tracking/focal_fuga.py`), y con eso la cizalla baja de 13–14° a 1,5–3°. El lienzo parecía empeorar con 615, pero era la medida: `lienzo_uv.py` usa una sola grilla de parches de 96 px, que cae en sitios distintos según la forma del lienzo (un parche con el farol da el p95 de 5,8 px). Con 9 grillas desfasadas, 615 y 1000 quedan iguales en la fachada izquierda (2,00 contra 2,03 px de mediana), y en la derecha 615 queda 0,05 px peor (0,42 contra 0,37), sin causa aislada; la distorsión de la lente no la explica. Con 655 se pierde la fachada izquierda (ancho < 0,15). Detalle en `D:/drifting-video/pruebas/2026-11-28-focal-calle/`, `.../2026-11-28-focal-615-calle/` y `.../2026-11-28-focal-distorsion/`.
