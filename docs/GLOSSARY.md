# Visual Drifting

Efecto visual que hace que una imagen fluya, respire y se derrita respetando su profundidad, como en los estados psicodélicos. Empezó sobre foto fija y ahora se lleva a video.

## Language

### El efecto

**Visual drifting**:
El efecto completo: la suma de melting, respiración, turbulencia y el respeto a la profundidad.
_Avoid_: melting (para el efecto completo), derretido, filtro

**Melting**:
El desplazamiento de la imagen a lo largo del flujo; es el componente principal del visual drifting.
_Avoid_: visual drifting, distorsión

**Respiración**:
Hinchazón lenta y amplia de toda la imagen, distinta en lo cercano y en lo lejano.
_Avoid_: pulso, latido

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
Patrones de formas simétricas y colores tendidos sobre las superficies de la escena, que cambian de forma y de color con el tiempo. Es un efecto aparte del visual drifting: se dibuja encima de la imagen ya derretida y con intensidad 0 no existe. El nombre es el de PsychonautWiki.
_Avoid_: patrones, mandalas, fractales, filtro

**Pulsación**:
Onda de brillo que recorre los patrones de Geometry de lo cercano a lo lejano. No mueve la imagen; eso es la respiración.
_Avoid_: pulso, latido, respiración (para este concepto)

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
