---
status: superseded by 0011
---

# Geometry lee el pase UV dentro de los planos y la profundidad fuera de ellos

Hoy Geometry se dibuja en coordenadas de pantalla y el patrón se desliza cuando la cámara se mueve. El pase UV ([0006](0006-blender-entrega-pase-uv.md), [0008](0008-varios-planos-en-el-pase-uv.md)) da para cada píxel su (u, v) en un plano de la escena, pero ningún camino de `app/` lo lee: el render solo carga la profundidad (`app/render_worker.py`). Propuesto el 2026-11-28.

## Considered Options

- **Prototipo en `herramientas/` que parchea el shader en memoria**, como `herramientas/compensacion/geometry_compensado.py` con su `u_coord`: elegida. No toca la app hasta ver el resultado, y el patrón sigue saliendo del único `app/shaders/drifting_core.glsl`.
- **Directo en `drifting_core.glsl` y `render_worker.py`:** queda para después del prototipo.
- **El pase entrega la posición 3D de cada píxel y Geometry la proyecta en triplanar:** sin costuras entre planos y sirve para un entorno denso, pero cambia el contrato del EXR. Se decide junto con el entorno 3D (reconstrucción multivista), que es otro alcance.

## Consequences

- **Reparto:** el plano es para el patrón y la profundidad es para el drifting. El drifting usa siempre la profundidad del video original, sin el patrón.
- **Dentro de un plano** (B ≥ 0 en el EXR): Geometry usa el (u, v) de ese plano, normalizado al alto de la pantalla en el cuadro de referencia para que el slider de escala signifique lo mismo que hoy. El escorzo y la máscara de superficie salen del pase.
- **Fuera de los planos:** Geometry sigue como hoy, en pantalla y con el escorzo de la profundidad. En el borde hay una mezcla suave (unos 16 px de arranque) entre los dos lados.
- **Orden:** el pase se lee en el punto ya desplazado por el drifting. Equivale a pintar el patrón primero y derretir todo después.
- **Piezas:** un solo patrón continuo por plano, sin el mapa de piezas de [0007](0007-mapa-de-piezas-en-coordenadas-del-plano.md). En las referencias de Loka Vision, el patrón es el mismo para toda un área y las piezas se ven por el contraste de las juntas. El 0007 se revisa después de ver el MP4.
- **Cada plano con su (u, v):** en la frontera entre dos planos el patrón se corta. Si se nota, el desfase entre planos se decide viendo el MP4.
- **Prueba:** la calle (Pexels 9834836) con profundidad de Video Depth Anything, más el ladrillo como control de un solo plano. Con el pase apagado, el shader parcheado debe dar el mismo cuadro, byte a byte, que el original. El MP4 lado a lado lo mira César. Que el patrón quede pegado depende de lo pegado que esté el pase, y eso ya lo mide el lienzo (calle, plano 1: p95 1,5 px).
- Prototipo (2026-11-28): `herramientas/pase/geometry_pase.py`. Con el pase apagado da el mismo cuadro, byte a byte, en la calle y en el ladrillo. César validó las fachadas de la calle en el MP4. Se ven tres defectos: una arista recta donde termina la caja de recorte de un plano, los objetos delante del plano (el farol) que se quedan con su patrón, y moaré en las paredes vistas de lado, porque `geoBands` recibe `cpp = 0` dentro del plano. Detalle en `D:/drifting-video/pruebas/2026-11-28-pase-en-render/LEEME.md`.
- En la app (2026-11-28): el camino con pase vive en `app/shaders/drifting_core.glsl`. `geometryEn(base, q, ps, plano)` es el único cuerpo del patrón: `geometry()` lo llama con `plano = false`, y `geoConPase()` mezcla con `plano = true` por el peso del pase cuando `u_paseOn > 0` (uniforms `u_pase`, unidad 2, y `u_paseD[8]`). La normalización por plano está en `app/pase_uv.py`.
  - **Registro en el item:** `meta.json` lleva `"pase_uv": {"dir": "<carpeta de pase_uv.py>", "borde_px": 16}`, con `dir` relativo al item (por defecto `<item>/pase_uv/`) o absoluto. Si está, `app/render_worker.py` lo carga por cuadro junto con la profundidad. Sin esa clave, el render sale byte a byte igual que antes.
  - **Moaré:** dentro del plano `geoBands` recibe `length(fwidth(p0))` en vez de `cpp = 0`, así apaga las capas con celdas de pocos píxeles en las paredes vistas de lado. En el ladrillo quita el granulado de la capa fina, pero en el extremo rasante la capa 0 sigue con aliasing y deja puntos sueltos donde se apaga.
  - `herramientas/pase/geometry_pase.py` ya no parchea el shader: arma el lado a lado con `u_paseOn` en 0 y 1.
  - La vista previa (`app/ui/`) compila el shader nuevo, pero todavía no lee el pase. Detalle en `D:/drifting-video/pruebas/2026-11-28-pase-en-app/LEEME.md`.
- **Congelado (2026-11-29):** la opción triplanar sobre posición 3D se eligió en [0011](0011-reconstruccion-densa-con-pase-de-posicion.md), porque los planos piden trabajo manual por clip. Este camino no se extiende ni se borra hasta que lo denso iguale o mejore su residuo.
