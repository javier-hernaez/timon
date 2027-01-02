# Cambios

## 2.5.2 (02-01-2027)

- Encargos a Claude: seguir con un mensaje que empiece por un guion (una lista, por ejemplo) ya no falla. El mensaje va
  por la entrada y tampoco se ve en la lista de procesos.
- Tras un apagón, un encargo a medias no se confunde con otro programa que lleve ahora su número: ni se queda
  «trabajando» ni, al pararlo, se para lo que no es.
- Un número raro en la dirección (`/api/bitacora?limite=abc`) usa el de serie en vez de dar un fallo del servidor.

## 2.5.1 (01-01-2027)

- Si un servicio que está en el docker-compose.yml no tiene contenedor, se dice en Pendientes con la orden para volver a
  crearlo. Antes solo se miraban los contenedores que había: al que faltaba no lo echaba en falta nadie.
- Avisa si nunca se ha probado a restaurar una copia, no solo si hace mucho.
- Escritura rápida: «por la mañana» no es mañana, «3/4 de madera» no es el 3 de abril y «24/7» no es una fecha. Entiende
  2027-12-15, el 29 de febrero y los días de Semana Santa, y «la reunión del lunes» no se queda en «la reunión del».

## 2.5.0 (29-12-2026)

- Con `clave_propia = true`, además de la contraseña de Centinela vale una de Timón. Cambiar cualquiera de las dos cierra
  las sesiones.
- `python3 -m timon clave --generar` crea una contraseña aleatoria.

## 2.4.4 (27-12-2026)

- Si un simulacro o la revisión de la semana fallan y la siguiente vez salen bien, su aviso se quita solo.

## 2.4.3 (27-12-2026)

- El simulacro de ataque tira la puerta a propósito para ver que vuelve sola. Ese reinicio ya no sale como una caída.

## 2.4.2 (27-12-2026)

- En el móvil y con la red lenta, la lista de contenedores y las demás páginas del servidor ya no saltan al llegar las
  medidas: la pulsación se perdía o caía en otro botón.

## 2.4.1 (27-12-2026)

- Si falta el cortafuegos de Rompeolas, sale en Pendientes con la orden para ponerlo, y en Seguridad se ve si está puesto.
- Lo que para el cortafuegos se avisa con su propio título.

## 2.4.0 (27-12-2026)

- Seguridad dice qué contenedores llevan dentro fallos ya publicados que tienen arreglo, cuántos y desde cuándo. Rompeolas
  lo mira cada semana y avisa de lo que no puede esperar; también se puede mirar en el momento.

## 2.3.0 (27-12-2026)

- Los simulacros se ven en Seguridad, y desde ahí se repiten: el de un ataque, que hace Rompeolas, y el de restaurar la
  copia de seguridad. De cada uno se dice qué se probó, cómo acabó y cuánto tardó; si algo falla, está a la vista. Mientras
  se hace uno, por dónde va.
- Cuando una copia falla se dice por qué, y si al menos hay una en este equipo. Una copia hecha con avisos ya no sale como
  una que ha fallado.
- Un simulacro que falla dice en qué, y los dos quedan en la bitácora.
- Una petición que llega con cuentagotas se corta a los diez segundos, para que nadie ocupe conexiones a base de esperar.

## 2.2.0 (27-12-2026)

- Sección nueva, Seguridad, para las webs que pasan por la puerta de Rompeolas: cuántas peticiones ha parado, a quién ha
  bloqueado y por qué, y qué ha hecho sola.
- Desde ella se corta un ataque, en una web o en todas: modo ataque, cerrar las sesiones, cerrar o congelar la web y
  guardar pruebas. El botón de emergencia lo hace todo a la vez y después dice qué pasos dar.
- Cada navegador con el que se entra en Timón queda apuntado como tuyo, y la puerta no le cierra nunca. Al olvidarlo se
  cierra también su sesión de Timón.
- Lo que hace la puerta sola sale en Pendientes, en la bitácora y en los avisos del navegador. Lo que ya has visto se quita
  con «Visto».
- Una app cerrada o congelada a propósito lo dice en su ficha, en vez de salir como caída.
- Bajar la guardia pide confirmar quién eres, y ahora esa pregunta dice para qué es.
- Arreglado un fallo de seguridad: a veces Timón contestaba sin leer la petición entera, y lo que sobraba se tomaba por otra.
  Por la conexión del túnel, que es la misma para todos, eso dejaba colar peticiones entre las de otra persona.

## 2.1.0 (27-12-2026)

- Llaves de acceso: se entra con la cara, la huella o el PIN del móvil o del ordenador. En cuanto hay una, la contraseña
  sola deja de valer desde internet. Se añaden en Ajustes, con diez códigos de recuperación por si se pierde.
- Añadir o quitar llaves y crear códigos pide confirmar quién eres.
- Una sesión que aparece en otro país no vale hasta que se vuelve a entrar, y al cerrar una sesión sus páginas abiertas
  dejan de recibir datos en el acto.
- Las cookies llevan el prefijo `__Host-`, así que ninguna otra web del mismo dominio puede ponerlas ni cambiarlas. Tras
  actualizar hay que volver a entrar una vez.
- Las contraseñas se comprueban de dos en dos, y cada intento se cuenta antes de comprobarla: lanzar muchos a la vez ya no
  sirve para probar más de los que tocan ni para llenar la memoria.
- La bitácora apunta el navegador y el país de cada entrada.
- Al parar el servicio ya no salen errores de base de datos cerrada en el registro.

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
