# Cambios

## 2.0.0 (27-12-2026)

- La web es nueva entera, en claro y en oscuro, para el ordenador y para el móvil. El inicio pasa a ser el índice de tus
  apps, cada una con su icono; lo pendiente queda a un lado y el servidor, debajo. Cada app y cada repo tienen página
  propia, y Servicios es ahora parte de Servidor. Las direcciones de antes llevan a la página nueva.
- Las apps se abren desde Timón con la sesión ya iniciada, si saben recibir un pase firmado. En `docs/pases.md` está cómo
  funciona y qué hay que añadirles; el secreto de cada una se crea con `python3 -m timon pase APP`.
- Con `clave_de_centinela = true` se entra con la contraseña de Centinela. Si es corta o fácil de adivinar, avisa.
- Las apps se ordenan arrastrando y se quitan del inicio. `Ctrl K` las abre con tres letras y perdona erratas.
- Ajustes enseña las sesiones abiertas y puede cerrar las demás. Al cambiar la contraseña se cierran todas, así que tras
  actualizar hay que volver a entrar.
- Nadie puede dejarte fuera a base de fallar la contraseña: un equipo en el que ya has entrado lleva su propia cuenta de
  intentos. En IPv6 se cuenta la red entera y no cada dirección.
- La bitácora cuenta lo que ha pasado y no cada paso. Una actualización es una línea; antes eran hasta ocho, la mitad en
  rojo. Una caída se anota si al minuto no ha vuelto, y los contenedores de usar y tirar no salen. Lo que había anotado de
  contenedores se borra al actualizar.
- Si fallan los servicios que trae la distribución para la sesión de escritorio, ya no es un problema de tus apps: van
  juntos en un aviso que puede esperar. Los de otros paquetes del sistema salen como aviso.
- Avisa cuando Compose deja de reconocer un contenedor suyo, porque el siguiente `docker compose up` fallaría, y da la
  orden que lo arregla. Pasa si Watchtower cambia una imagen construida en el equipo por la del registro.
- De los worktrees solo avisa si llevan dos semanas sin usarse.
- La demo ya no toca el equipo en el que corre: sus botones de reiniciar, registros y cambios se lo inventan todo.

## 1.3.0 (26-12-2026)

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
