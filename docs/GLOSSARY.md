# Visual Drifting

Efecto visual que hace que una imagen fluya, respire y se derrita respetando su profundidad, como en los estados psicodélicos. Empezó sobre foto fija y ahora se lleva a video.

## Language

### El efecto

**Visual drifting**:
El efecto completo: la suma de sus estilos (Melting y Flowing) y el respeto a la profundidad. Su nombre y sus estilos son los de PsychonautWiki.
_Avoid_: melting (para el efecto completo), derretido, filtro

**Desplazamiento**:
El movimiento de la imagen a lo largo del flujo; es el componente principal del visual drifting.
_Avoid_: melting (para este concepto), distorsión

**Melting**:
Estilo de visual drifting en el que la escena ondula en olas grandes apiladas a lo alto del cuadro: unas franjas suben mientras sus vecinas bajan, y la imagen se estira y se comprime entre ellas. Es lento y se nota más en lo cercano.
_Avoid_: goteo, derretido, drifting (para este estilo)

**Flowing**:
Estilo de visual drifting de escala chica: dentro de las formas la textura se infla y se desinfla, o gira en remolinos. Llega por episodios.
_Avoid_: corriente, melting (para este estilo)

**Episodio**:
Tramo en que el Flowing crece, llega a su máximo y se apaga. Entre dos episodios queda la calma.
_Avoid_: pulso, ráfaga

**Morphing**:
Estilo de visual drifting en el que las formas cambian de tamaño y de figura sin un orden.
_Avoid_: deformación

**Respiración**:
El relieve (Visual acuity enhancement y Forma (normales)) sube y baja lento, como respirando, fijo a las superficies: cada zona lleva su fase pegada al mundo. No deforma la imagen ni cambia el brillo. Sin relieve encendido no hace nada.
_Avoid_: pulso, latido, inflar

**Hinchazón**:
La imagen entera se infla y desinfla lento, distinta en lo cercano y lo lejano (el «breathing» de PsychonautWiki). Hasta T87 se llamaba Respiración; ADR 0010 la sacó de la interfaz y en el código sigue como `breath`, en 0.
_Avoid_: respiración (para este concepto)

**Flujo**:
La dirección en la que se mueve cada punto de la imagen en un instante.
_Avoid_: corriente, movimiento

**Turbulencia**:
La parte del flujo que forma remolinos libres, sin relación con el contenido de la imagen.
_Avoid_: ruido (para este concepto), remolinos

**Seguir formas**:
La parte del flujo que corre a lo largo de los contornos de la imagen y de los cambios de profundidad.
_Avoid_: contornos, bordes

**Geometry**:
Patrones de formas simétricas y colores tendidos sobre las superficies de la escena, que cambian de forma y de color con el tiempo. Es un efecto aparte del visual drifting y con intensidad 0 no existe. Es un efecto textural: va antes del drifting en la pila de efectos y el drifting lo deforma (decidido el 2026-11-23; hasta entonces se dibujaba encima de la imagen ya derretida). El nombre es el de PsychonautWiki: tendido sobre las superficies es su nivel 5; sus niveles 3 y 4 son un velo plano delante de los ojos, que es lo que hace Geometry sin escorzo ni anclaje.
_Avoid_: patrones, mandalas, fractales, filtro

**Pulsación**:
Onda de brillo que recorre los patrones de Geometry de lo cercano a lo lejano. No mueve la imagen; eso es la hinchazón.
_Avoid_: pulso, latido, respiración (para este concepto)

**Fusión con la superficie**:
Cuánto se pinta Geometry con los colores y el relieve de la propia textura en lugar de como un velo de color encima.
_Avoid_: mezcla, opacidad

**Máscara de superficie**:
Qué tanto un punto cuenta como superficie donde puede asentarse Geometry: lisa y cercana sí; siluetas, follaje suelto y fondo lejano no. La activa el slider «Solo en superficies».
_Avoid_: máscara (sola), recorte

**Pieza**:
Una unidad de la textura con contorno cerrado y contraste suficiente: un ladrillo, una losa, una placa de corteza, una hoja grande, una nube. Cada pieza lleva su propia figura de Geometry, igual a la de las demás piezas; donde no hay piezas, el patrón es continuo sobre el plano.
_Avoid_: celda (para este concepto), bloque, segmento

**Mapa de piezas**:
Por cada cuadro, a qué pieza pertenece cada píxel, con el centro y la orientación de cada pieza. Se precalcula en Python, como la profundidad.
_Avoid_: segmentación, máscaras

**Simetría**:
El número de espejos de la figura dentro de cada pieza (3, 4, 6 u 8), o automática si cambia con el tiempo. Reemplaza a la tesela hexagonal y al caleidoscopio de la textura.
_Avoid_: caleidoscopio, tesela

**Escorzo**:
Que Geometry se acueste en la perspectiva de la superficie (el suelo se aleja y el patrón se encoge con él) en lugar de quedar de frente a la pantalla.
_Avoid_: perspectiva (sola), deformación

**Anclaje**:
Que Geometry se quede pegado a la superficie cuando la cámara se mueve, en lugar de quedar fijo en la pantalla. Requiere tracking.
_Avoid_: compensación de cámara (esa es para el flujo), tracking

**Environmental patterning**:
La textura del propio material (barro, corteza, pasto, un muro) reorganizada en motivos: arcos concéntricos estriados, hileras de puntos, encajes. No tiene color propio: se ve grisáceo y translúcido, con el color de lo que hay debajo, y queda fijo sobre la superficie. Es un efecto textural aparte de Geometry, que es un patrón tendido encima con sus propios colores. El nombre es el de PsychonautWiki.
_Avoid_: jeroglíficos, grabado, encaje fundido, Geometry (para este concepto)

**Color shifting**:
Variación sutil del tono de todo el cuadro que va y vuelve con el tiempo, distinta en zonas grandes del cuadro. Es un efecto textural.
_Avoid_: cambio de color, hue shift, manchas

**Visual acuity enhancement**:
Lo que ya tiene relieve (corteza, ladrillo, adoquín, tejas) se ve con más relieve: un filtro sobre todo el cuadro que sube el contraste del relieve de la imagen con una luz rasante. No usa profundidad ni normales; solo lo frenan las siluetas fuertes y la zona de Environmental patterning. La forma grande (cornisas, marcos) es otro efecto, Forma (normales). Es un efecto textural. El nombre es el de PsychonautWiki.
_Avoid_: relieve, nitidez, sharpen, unsharp mask

**Compuerta de simetría**:
En el Visual acuity enhancement de T78, la parte del detalle que se repite a los dos lados de cada par de lecturas opuestas. Vale ~1 en una textura y ~0 junto a un borde, y solo deja pasar lo primero. Ya no está en el shader desde T82 (2026-12-06).
_Avoid_: máscara de borde

**Color replacement**:
La luz de la imagen se lleva a una paleta falsa de pocos colores (o a un solo tinte, o a gris), de forma grande y sostenida. Puede cubrir todo el cuadro o zonas grandes y aparecer a ratos. No oscila como el Color shifting. Incluye Color tinting y Color depression del wiki. Es un efecto textural.
_Avoid_: reemplazo de color, paleta, tinte

**Visual acuity suppression**:
La vista pierde nitidez y detalle, entera o por zonas, como al mirar por un lente fuera de foco. Va después del visual drifting y no se derrite. El nombre es el de PsychonautWiki.
_Avoid_: desenfoque radial, blur, viñeta

**Diffraction**:
Arcoíris y espectros de color que aparecen en las partes más brillantes de lo que se ve. Va después del visual drifting y no se derrite. El nombre es el de PsychonautWiki.
_Avoid_: aberración cromática, franjas de color

**Tracers**:
Estelas que dejan detrás de sí los objetos que se mueven.
_Avoid_: estelas, motion blur

### Pila de efectos

**Pila de efectos**:
El orden fijo en que el motor aplica los efectos: texturales (Geometry, Environmental patterning, Visual acuity enhancement, colores, color shifting, Color replacement), luego visual drifting, luego lente (Visual acuity suppression, Diffraction). Cada efecto se enciende y apaga por separado.
_Avoid_: capas, cadena, pipeline

**Efecto textural**:
Un efecto que se pega a las superficies de la imagen y que el visual drifting deforma.

**Efecto de lente**:
Un efecto de la vista que va después del visual drifting y no se derrite: Visual acuity suppression y Diffraction. No es un defecto de la cámara.
_Avoid_: efecto de cámara, aberración cromática, desenfoque radial

### Profundidad

**Profundidad**:
Qué tan cerca está cada punto de la escena respecto a los demás; es relativa, no una distancia en metros.
_Avoid_: distancia, Z

**Mapa de profundidad**:
Imagen que guarda la profundidad de un cuadro o de una foto; claro es cerca.
_Avoid_: depth map, máscara

**Profundidad por cuadro**:
Un mapa de profundidad para cada cuadro de un clip, coherente de un cuadro al siguiente.
_Avoid_: profundidad del video, secuencia de profundidad

**Oclusión**:
Que lo cercano tape a lo lejano cuando los planos se desplazan.
_Avoid_: solapamiento

**Silueta**:
Frontera donde la profundidad salta de un objeto a lo que tiene detrás; el flujo no la cruza.
_Avoid_: borde, contorno (para este concepto)

**Paralaje real**:
El desplazamiento distinto de lo cercano y lo lejano que ya trae un clip por el movimiento de su cámara.

**Paralaje sintético**:
Vaivén de cámara inventado por el efecto; solo tiene sentido en fotos.
_Avoid_: vaivén, paralaje 3D

### Entrada y modos

**Clip**:
El video de entrada, tal como lo entrega el usuario.
_Avoid_: video original, fuente, material

**Clip de prueba**:
Un clip elegido para evaluar el efecto, no para publicarse.

**Foto**:
Imagen fija de entrada a la que se aplica el visual drifting.
_Avoid_: imagen, captura

**Modo foto**:
Modo de la aplicación para una foto fija; usa un único mapa de profundidad y conserva el paralaje sintético.

**Modo video**:
Modo de la aplicación para un clip; usa profundidad por cuadro y oculta el paralaje sintético.

### Vista previa y render

**Vista previa**:
El clip con el efecto, visto mientras se ajustan los valores en tiempo real.
_Avoid_: preview, editor

**Render final**:
El archivo de video (MP4) que resulta de aplicar el efecto a un clip completo o a una foto con los valores elegidos.
_Avoid_: exportación, video procesado, salida

**Vidrio de ducha**:
Defecto en el que la turbulencia se queda fija en la pantalla mientras la escena pasa por detrás.
_Avoid_: ruido pegado, ruido fijo

**Compensación de cámara**:
Hacer que el flujo viaje con la escena cuando la cámara se mueve, para eliminar el vidrio de ducha.
_Avoid_: anclaje, tracking (para este concepto)

### Blender

**Pase UV**:
Secuencia que Blender entrega por cuadro y que dice, por cada píxel, qué punto de cada plano trackeado (suelo, pared) se ve ahí. El motor dibuja Geometry con esas coordenadas para lograr escorzo y anclaje.
_Avoid_: UV map, pase de vectores
_Estado_: congelado (ADR 0011; no se extiende).

**Plano trackeado**:
Un plano (suelo, pared) colocado en la escena de Blender sobre la cámara reconstruida por tracking.
_Avoid_: proxy, geometría proxy
_Estado_: congelado (ADR 0011; no se extiende).

**Reconstrucción densa**:
La escena del clip convertida en un punto 3D por cada píxel, y no solo en unos planos, calculada sin trabajo manual.
_Avoid_: entorno 3D, nube de puntos (para el concepto completo)

**Pase de normales**:
Secuencia por cuadro con la orientación de la superficie de cada píxel, vista desde la cámara del cuadro, sacada de un modelo de normales (Marigold). Forma (normales) toma de ahí la forma grande. No trae las juntas de ladrillo.
_Avoid_: normal map, mapa de normales

**Forma (normales)**:
Efecto textural que da relieve a la forma grande de la escena (cornisas, marcos, celosías, farol) desde el Pase de normales, con una luz rasante. Va apagado por defecto y no toca el cielo. Nombre provisional.
_Avoid_: relieve de normales

**Pase de posición**:
Secuencia por cuadro que dice, por cada píxel visible, en qué punto de la reconstrucción densa está y hacia dónde mira su superficie. Geometry se tiende con eso sobre cualquier superficie. Reemplaza al pase UV.
_Avoid_: pase XYZ, world position pass
