# Handoff: Adaptación del Efecto Visual Drifting a Video con Blender

Contexto técnico y de arquitectura para llevar el efecto actual de [`index.html`](index.html) (filtro 2.5D sobre imagen estática en WebGL2) a video en movimiento usando **Blender** (Motion Tracking + Cámara Virtual + Python/`gpu` o Shader Nodes).

---

## 1. Diagnóstico del Estado Actual

El proyecto actual ([`index.html`](index.html), documentado en [`README.md`](README.md) y [`DESARROLLO.md`](DESARROLLO.md)) aplica *visual drifting / melting* sobre una foto fija en dos etapas:
1. **Estimación de profundidad:** [`Depth Anything V2 Small`](index.html#L351-L396) genera un mapa 0–255 (blanco = cerca) una sola vez por foto (~1.6 s en WebGPU).
2. **Fragment Shader ([`FS`](index.html#L80-L214)):** Shader *stateless* (sin memoria entre cuadros) que corre en **2.5 a 6.0 ms por cuadro** (160–400 FPS). Combina:
   - Respiración por capas y paralaje ([`index.html:173-179`](index.html#L173-L179)).
   - Búsqueda de oclusión estilo *parallax occlusion mapping* ([`u_steps`, `index.html:181-195`](index.html#L181-L195)).
   - Campo de flujo [`flow()`](index.html#L131-L157): contornos de luminancia (`tL`), curvas de nivel de profundidad (`tD`) y *curl noise* analítico ([`noised` / `curl`, `index.html:110-122`](index.html#L110-L122)).
   - Integración por subpasos ([`trace()`, `index.html:159-164`](index.html#L159-L164)) con advección de doble fase (`phA`, `phB`) y corte en siluetas de profundidad ([`index.html:201-213`](index.html#L201-L213)).

---

## 2. Problemas al Pasar de Foto Fija a Video en Movimiento

El coste de cómputo del shader GLSL en video es despreciable (~4 a 11 s de GPU por minuto de video a 30 FPS). Los problemas reales son tres:

1. **Incoherencia temporal de la profundidad por IA (*flickering*):**
   Inferir `Depth Anything V2` cuadro por cuadro además de lento (~45 min por minuto de video en WebGPU) normaliza el mínimo y máximo (0–255) de forma independiente en cada fotograma. Si algo entra o sale del encuadre, la escala de profundidad salta y hace parpadear la oclusión ([`index.html:186-194`](index.html#L186-L194)) y el recorte de siluetas ([`index.html:206-207`](index.html#L206-L207)).
2. **Efecto "vidrio de ducha" (ruido pegado a la pantalla):**
   En [`main()`](index.html#L170) y [`flow()`](index.html#L150-L152), el ruido se evalúa en coordenadas de pantalla (`p = v_uv * A`). En un video con movimiento de cámara, los remolinos se quedan fijos en el monitor mientras la escena pasa por detrás.
3. **Dependencia de mipmaps en GPU (`textureLod`):**
   El cálculo de gradientes suaves de luminancia (`u_lod` a ~256 px) y profundidad (`u_dlod` a ~160 px) en [`flow()`](index.html#L136-L148) depende de que el motor genere mipmaps de las texturas de entrada en cada fotograma. Sin mipmaps ni pre-suavizado, los bordes se deshilachan por ruido de alta frecuencia.

---

## 3. Por Qué Usar Blender (Motion Tracking + Cámara Virtual + Entorno Open Source)

Usar el **Motion Tracking** de Blender con una cámara virtual resuelta (*Camera Solve*) y geometría proxy proyectada (*Camera Projection*) ataca los problemas de raíz y deja la escena lista para añadir nuevos efectos 3D sobre las superficies:

### Qué resuelve directamente
- **El flujo queda anclado físicamente a las superficies del mundo:** Al proyectar el video sobre planos/mallas 3D alineadas con paredes, suelos o estructuras, el ruido ([`noised`](index.html#L110-L120) / [`curl`](index.html#L122)) se puede evaluar en **coordenadas 3D del mundo (World Space) o UV de cada superficie** (o desplazarse usando el *Vector Pass* de la cámara virtual). Cuando la cámara se mueve, la distorsión viaja pegada a la pared o al piso.
- **Profundidad y oclusión exactas sin parpadeo:** La geometría 3D entrega gratis el pase **Mist / Z-Pass** y el pase **Vector** (flujo óptico de cámara) en < 1 ms por cuadro en EEVEE, con estabilidad temporal perfecta.
- **Escalabilidad a efectos futuros sobre las superficies:** Al contar con mallas 3D, normales y posición real en escena, se pueden añadir sobre las mismas superficies del video:
  - *Geometry Nodes* (estructuras o patrones que brotan de las superficies).
  - Simulaciones de partículas o fluidos con colisión real contra el piso/paredes del video.
  - Iluminación y reflejos virtuales que respetan la perspectiva y las normales de cada plano.

### Limitación del Motion Tracking y cómo cubrirla (Flujo Híbrido)
- **Límite:** El tracker de Blender (*Structure from Motion*) resuelve la pose de la cámara y una nube de puntos dispersa sobre **escenarios rígidos**, pero no reconstruye mallas densas automáticamente ni sirve para objetos que se mueven o deforman por su cuenta (personas caminando, manos, árboles al viento).
- **Solución práctica (Híbrida):**
  - **Superficies rígidas / arquitectura / planos donde se anclarán efectos 3D:** Se modelan con geometría proxy simple sobre los puntos del *Camera Solve* y el modificador `UV Project`.
  - **Sujetos dinámicos u orgánicos:** Si hace falta profundidad fina en personas o follaje sin modelarlos, se pre-procesa el clip con **Video Depth Anything** (o **DepthCrafter**) desde Python y se combina en Blender con la profundidad de la geometría proxy (`min(Z_proxy, Z_IA)`).

---

## 4. Dos Arquitecturas de Implementación en Blender

Ambas son 100% programables en Python (`bpy`) dentro de Blender:

### Opción A: Post-proceso GLSL nativo con el módulo `gpu` de Blender (Más fiel al shader actual)
Blender incluye el módulo `gpu` (`gpu.types.GPUShader`, `GPUOffScreen`), que compila y ejecuta **GLSL 330** directamente en la GPU desde un script de Python.

- **Qué se reutiliza:** El código de [`FS`](index.html#L80-L214) se porta casi íntegro (cambiando `#version 300 es` a `#version 330`).
- **Entradas por fotograma:**
  1. `u_tex`: Fotograma del video (o render de la escena proyectada).
  2. `u_depth`: Pase `Mist` / `Z` de la escena trackeada (o combinado con profundidad de video por IA).
  3. `u_flow_cam` (nuevo): Pase `Vector` de Blender o matriz de cámara para compensar el movimiento de cámara en las coordenadas del ruido y modular `u_fix` automáticamente según la velocidad de movimiento del cuadro.
- **Nota sobre mipmaps en `gpu`:** Como `GPUOffScreen` / `GPUTexture` en algunos flujos no autogenera mipmaps para `textureLod`, si no se activan mipmaps en la textura se puede pasar una versión pre-suavizada (blur de 256 px y 160 px desde el Compositor de Blender) como texturas auxiliares para `gL` y `gD` en [`flow()`](index.html#L136-L148).
- **Paralaje sintético (`u_parallax`):** En videos que ya tienen movimiento de cámara real, poner `u_parallax = 0` ([`sway` en `index.html:177`](index.html#L177)) para no competir con el paralaje real del video.

### Opción B: Efecto en Espacio 3D / UV sobre Materiales de las Superficies (EEVEE / OSL)
En vez de deformar la imagen 2D al final, el efecto se aplica dentro del **Material** de cada objeto proxy sobre el que se proyecta el video:

- **Flujo:** La cámara virtual proyecta el video sobre las mallas 3D (`UV Project`). El shader de cada superficie deforma esas coordenadas UV usando la advección de doble fase (`phA`, `phB`, [`index.html:202-213`](index.html#L202-L213)) evaluando el ruido en coordenadas 3D del objeto/mundo.
- **Ventaja clave:** Al ocurrir la deformación **dentro de cada malla 3D antes de que la cámara renderice**, el propio motor 3D (EEVEE/Cycles) resuelve la oclusión y los bordes de las siluetas de forma exacta. Para los objetos modelados deja de ser necesario el bucle de búsqueda de oclusión ([`u_steps`, `index.html:186-L194`](index.html#L186-L194)) y el freno de siluetas ([`index.html:206-207`](index.html#L206-L207)).

---

## 5. Mejoras Clave para "Siguiente Nivel" en Video

1. **Anclaje espacial del ruido (World-Space / Optical Flow):** Evaluar `noised()` y `curl()` en coordenadas 3D de la geometría proyectada o acumular el desplazamiento del *Vector Pass* para que los remolinos viajen con los objetos.
2. **Fijación automática por movimiento (`u_fix` dinámico):** Sustituir la velocidad del ratón ([`index.html:443-447`](index.html#L443-L447)) por la velocidad media del movimiento de cámara/objetos (magnitud del *Vector Pass*). Cuando la cámara se mueve rápido, `u_fix` baja; cuando el encuadre se estabiliza, `u_fix` sube gradualmente en ~5 s.
3. **Capas de efectos 3D adicionales sobre la geometría proxy:** Aprovechar las mallas del *Camera Solve* para superponer *Geometry Nodes*, emisión de partículas o shaders reactivos que compartan el mismo campo de flujo `flow()` que deforma la textura del video.
