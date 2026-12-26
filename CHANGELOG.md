# Cambios

## 1.3.0 (sin publicar)

- Consumo de cada contenedor en Servidor: CPU, memoria y su límite, con la evolución de 24 horas o 7 días. Aviso si
  alguno usa más del 90 % de su límite, antes de que el sistema lo mate.
- Imágenes con versión nueva: cada 6 horas se compara el digest de cada contenedor con el que tiene ahora su etiqueta
  en el registro. Lo que no actualiza Watchtower sale en «Lo que te toca», con la orden para ponerlo al día en el menú
  del contenedor; si es Watchtower quien lleva más de un día sin aplicarla, también avisa. Las imágenes construidas en
  el equipo no se consultan. Se quita con `imagenes = false`.
- Registros: se pueden seguir en directo, ver solo los errores, guardar en un fichero y leer juntos los de todos los
  contenedores de una app, mezclados por hora.
- Un contenedor cuya imagen ya no tiene etiqueta sale con su nombre (`postgres:17-alpine`) y no con un identificador.

## 1.2.0 (23-12-2026)

- `/salud` responde 503 si el planificador no avanza, si una fuente lleva más de 15 minutos sin terminar o si nadie
  atiende la cola de encargos a Claude. El motivo queda en el registro.
