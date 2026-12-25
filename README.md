# Timón

Un solo sitio desde el que llevar un servidor propio y los proyectos que viven
en él: qué está caído, qué falta por commitear o por subir, qué PR esperan, si
el CI está en rojo, si la última copia se hizo, cuánto disco queda y cuándo se
fue la luz. Y, desde el mismo sitio, abrir cualquier app, leer sus registros o
reiniciarla.

![Inicio de Timón](docs/inicio.png)

La portada lo resume en una frase («Todo en orden.», «Hay 2 problemas ahora
mismo.») y debajo pone **lo que te toca**: una lista ordenada por gravedad en
la que cada aviso trae los botones que hacen falta para resolverlo (ver los
registros, reiniciar, ver los cambios del repo, abrir el PR, copiar la orden).
Lo menor queda plegado. Cualquier aviso se puede silenciar una hora, hasta
mañana, una semana o hasta que cambie, o convertirse en pendiente.

Está escrito solo con la biblioteca estándar de Python (3.11 o posterior) y
una web sin paso de compilación (Preact y htm, incluidos en el repo). No hay
nada que instalar.

## Qué mira

- **Apps.** Las descubre solo: proyectos de Docker Compose, repos de la
  carpeta de proyectos, servicios de systemd del usuario y, si existe, la
  configuración de [Centinela](https://github.com/javier-hernaez/centinela).
  Cada app junta su web pública, su dirección local, sus contenedores, sus
  servicios, su repo, su CI y sus comprobaciones.
- **Código.** Por cada repo: ficheros sin commitear (y desde cuándo), commits
  sin subir y por bajar, ramas que solo existen en local o cuyo remoto ya se
  borró, stash, worktrees, fusiones o rebases a medias y, con Git Flow, lo que
  hay en `develop` sin publicar. Se pueden ver los diffs de cada fichero y de
  cada commit. Cada media hora hace `git fetch` en segundo plano; nunca toca
  el árbol de trabajo ni toma el índice (`GIT_OPTIONAL_LOCKS=0`).
- **GitHub**, a través de la sesión que ya tenga `gh`: PR abiertos (los de
  Dependabot aparte), el estado del CI en la rama principal y en `develop`,
  qué paso ha fallado, y las notificaciones sin leer.
- **Despliegues.** Si la imagen lleva la etiqueta
  `org.opencontainers.image.revision`, Timón sabe qué commit está desplegado y
  cuántos de la rama principal faltan. También detecta cuándo un
  `docker-compose.yml` ha cambiado y sus contenedores siguen con la
  configuración anterior (Watchtower actualiza la imagen, no el compose).
- **Imágenes.** Cada 6 horas pregunta al registro de cada imagen (Docker Hub,
  GHCR…) si la etiqueta ya apunta a otra más nueva y dice qué contenedores se
  han quedado atrás. No usa ninguna cuenta ni descarga nada, y las imágenes
  construidas en el equipo no se consultan. `imagenes = false` lo quita.
- **Caídas.** Lee la base de datos de Centinela (no repite sus comprobaciones)
  y además mira Docker en directo por su flujo de eventos, las unidades de
  systemd que fallan y las tareas programadas cuya última ejecución salió mal.
- **Acceso desde internet**, por IPv4 y por IPv6 por separado. Algunos
  operadores bloquean IP de Cloudflare solo por IPv4 en días de partido; el
  servidor no lo nota porque sale por IPv6. Timón lo detecta por el
  certificado falso de la página de bloqueo.
- **Servidor.** CPU, memoria, disco, temperatura y red con su evolución, los
  cortes del enlace, cada encendido con lo que estuvo apagado antes y si fue
  un apagado ordenado o de golpe, el espacio que Docker podría liberar y los
  puertos abiertos con quién escucha en cada uno.
- **Consumo.** CPU y memoria de cada contenedor, ahora y en la última semana,
  con un aviso si alguno está a punto de llegar a su límite de memoria.
- **Copias.** El resultado de la última copia y de la última prueba de
  restauración, leídos de un `estado.json`.

Todo lo que pasa queda en la **bitácora**: caídas y recuperaciones, contenedores
que se reinician o se actualizan a una imagen nueva, commits, PR, CI que se
pone en rojo, copias hechas, arranques del servidor.

![Detalle de una app](docs/app.png)

Los **registros** de cualquier contenedor o servicio se abren sin salir de la
página: con filtro, solo los errores, en directo, o los de todos los
contenedores de una app mezclados por hora.

## Pendientes

Una lista de cosas por hacer que entiende castellano: «Subir la app a GitHub
#tienda !alta mañana» crea el pendiente para la app Tienda, importante, con
fecha de mañana. Entiende `hoy`, `mañana`, `pasado mañana`, `el viernes`,
`15/12`, `en 3 días` y `la semana que viene`. Los vencidos y los de hoy salen
en la portada. Cada app tiene además sus notas.

## Pedir a Claude

Si en el equipo está [Claude Code](https://claude.com/claude-code), cada aviso, app y
repo tiene un botón «Pedir a Claude». Timón le pasa lo que sabe (el aviso, la app,
sus contenedores, servicios y repo) y lanza `claude -p` en la carpeta de
proyectos, con las mismas instrucciones y memoria que cuando lo usas a mano. En la
sección Claude ves en directo qué lee, qué órdenes ejecuta y qué cambia, y puedes
seguir hablando con él (cada mensaje reanuda la misma sesión, que también se
puede abrir en la terminal con `claude --resume`).

- **Arreglar** usa los permisos automáticos de Claude Code: hace lo necesario y su
  propio control frena lo delicado o irreversible.
- **Solo mirar** usa el modo plan: investiga y explica, sin cambiar nada.

Encargar algo pide una clave aparte, distinta de la del panel, que solo se crea
en la terminal del equipo (`python3 -m timon clave-claude --generar`). Sin ella el
botón explica cómo crearla y no se puede encargar nada. Una vez escrita, vale
unos minutos en esa sesión (`desbloqueo_minutos`, 5 por defecto).

Trabaja en un encargo a la vez (el resto espera en cola) y como mucho una hora
por encargo. Con systemd corre en su propio *scope*, fuera de `timon.service`: si
Timón se reinicia, el trabajo sigue y Timón lo retoma al arrancar.

## Ponerlo en marcha

```sh
git clone https://github.com/javier-hernaez/timon.git && cd timon
python3 -m timon clave      # la clave para entrar
deploy/instalar.sh          # servicio systemd de usuario, en http://127.0.0.1:8040/
python3 -m timon clave-claude --generar   # opcional: para encargar trabajos a Claude
```

`python3 -m timon sesiones` lista las sesiones abiertas y `--cerrar` las cierra
todas.

Timón corre fuera de Docker a propósito: necesita ver los repos, el socket de
Docker, systemd y el diario del sistema, y tiene que seguir en pie aunque
Docker se caiga. Tu usuario tiene que estar en el grupo `docker`.

Para verlo sin tocar nada real:

```sh
python3 -m timon demo       # http://127.0.0.1:8041/, clave timon-demo-1 (y timon-demo-claude-1)
```

`python3 -m timon resumen` hace una pasada por todo e imprime lo que te toca
en la terminal.

## Configuración

Todo es opcional. La primera vez se crea `~/.config/timon/timon.toml` con
todas las claves comentadas. Lo más habitual es completar lo que no se puede
descubrir:

```toml
[general]
proyectos = "~/proyectos"          # una carpeta por repo
centinela_url = "https://centinela.ejemplo.com"

[[app]]
id = "tienda"                      # el de Centinela o el del proyecto de Compose
url = "https://tienda.ejemplo.com"
favorita = true

[[app]]
id = "panel-router"                # una app que no está en ningún sitio
nombre = "Router"
local = "http://192.168.1.1"
```

| clave | por defecto | |
|---|---|---|
| `escuchar` | `"127.0.0.1:8040"` | dirección de la web |
| `dominios` | `[]` | nombres por los que se entra a través de un túnel o proxy |
| `proyectos` | `"~/work"` | carpeta con los repos |
| `fetch_minutos` | `30` | cada cuánto se hace `git fetch`; `0` para no hacerlo |
| `github` | `true` | consultar GitHub con `gh` |
| `centinela` / `centinela_apps` | rutas de Centinela | de dónde leer sus comprobaciones |
| `copias` | `"~/.local/share/copias"` | carpeta con `estado.json` y `ultima-prueba.json` |
| `unidades_sistema` | `[]` | servicios del sistema que vigilar además de los de Centinela |
| `comprobar_publicos` | `true` | probar las webs públicas por IPv4 e IPv6 |

En `[avisos]` se ajustan los umbrales: `disco` (85 %), `temperatura` (85 °C)
y `cambios_horas` (24: a partir de ahí, los cambios sin commitear pasan de
nota a aviso). En `[claude]`: `activo`, `carpeta`, `modelo`, `esfuerzo`,
`minutos` (60), `desde_internet` (`false`) y `desbloqueo_minutos` (5; 0 para
pedir la clave en cada encargo).

## Seguridad

Desde Timón se pueden reiniciar contenedores y servicios, así que:

- Escucha solo en `127.0.0.1` y solo responde a sus nombres en la cabecera
  `Host` (`127.0.0.1`, `localhost` y los de `dominios`), así que una web
  maliciosa no puede llegar a él apuntando su dominio a `127.0.0.1` (*DNS
  rebinding*). Para entrar desde fuera, ponle delante un túnel o proxy con
  HTTPS (Cloudflare Tunnel, Caddy…) y añade su nombre a `dominios`; la cookie
  se marca `Secure` y se manda HSTS gracias a `X-Forwarded-Proto`.
- Las claves se guardan con scrypt, en ficheros que solo puede leer tu usuario
  (si alguien abre los permisos, Timón los vuelve a cerrar; si el fichero es de
  otro usuario, no lo usa). La del panel necesita al menos 16 caracteres y no
  ser predecible. Las sesiones son un token aleatorio en una cookie `HttpOnly` y
  `SameSite=Strict`; en la base de datos solo queda su SHA-256. Caducan tras 7
  días sin usarse y, en cualquier caso, a los 30. Tras 5 intentos fallidos
  desde una IP hay que esperar 15 minutos. Cada entrada, fallida o no, queda en
  la bitácora con su IP.
- Toda petición que cambia algo exige una cabecera propia y el mismo origen, y
  la API no responde a peticiones lanzadas desde otras webs (`Sec-Fetch-Site`).
  La web se sirve con una CSP estricta (nada en línea ni de terceros, sin
  marcos) y aislada de otros orígenes (COOP, COEP y CORP).
- Encargar trabajo a Claude pide **su propia clave**, de al menos 20
  caracteres, muy difícil de adivinar y distinta de la del panel. Solo se crea
  en la terminal, así que quien robe una sesión no puede ponerla ni cambiarla.
  Cada intento con una clave mala cierra la sesión que lo hizo y queda en la
  bitácora como problema; 3 fallos en una hora bloquean los encargos una hora,
  y 5 en un día los bloquean hasta que se pone una clave nueva en la terminal.
  Además, solo se aceptan desde el propio equipo, la red de casa o Tailscale,
  no a través de un túnel público (`desde_internet = true` lo cambia). Lo que
  Timón le pasa del aviso va marcado como datos, no como instrucciones.
- No se puede tener abierto más de un número limitado de conexiones a la vez, y
  una conexión que no manda su petición en 30 segundos se cierra.
- El servicio de systemd corre con `NoNewPrivileges`, `UMask=0077` y sin
  tiempo real, cambios de personalidad ni bits setuid.
- Solo actúa sobre lo que conoce: contenedores que existen, servicios de tu
  usuario y ficheros que aparecen en el `git status`. Solo deja eliminar
  contenedores parados que no son de ningún proyecto.

## Uso diario

- `Ctrl K` (o `/`) abre el buscador: apps, repos, registros de cualquier
  contenedor o servicio, y acciones. Si lo que escribes no coincide con nada,
  lo crea como pendiente.
- `g` y una letra salta de sección (`g c`, código; `g s`, servicios), `n`
  crea un pendiente y `r` vuelve a comprobarlo todo.
- La web se actualiza sola en cuanto cambia algo (eventos del servidor), sin
  recargar. Con el aviso del navegador activado en Ajustes, avisa cuando algo
  se cae aunque estés en otra pestaña.
- En el móvil se instala como app desde «Añadir a pantalla de inicio».

<img src="docs/movil.png" alt="Timón en el móvil" width="300">

## Cómo está hecho

```
timon/
  fuentes/        una por origen de datos: git, docker, systemd, centinela, github, sistema…
  nucleo.py       planificador de las fuentes, estado compartido y lo derivado
  catalogo.py     junta lo descubierto en apps
  atencion.py     convierte el estado en «lo que te toca»
  bitacora.py     detecta lo que ha pasado comparando cada lectura con la anterior
  pendientes.py   tareas y la escritura rápida en castellano
  almacen.py      SQLite: pendientes, notas, bitácora, silencios, métricas, sesiones
  seguridad.py    claves, sesiones, freno a los intentos y clave de Claude
  web/            servidor HTTP, API, eventos en directo y la web (sin compilación)
  demo.py         datos inventados para la demo y las pruebas
```

Cada fuente se ejecuta a su ritmo en un grupo de hilos (el sistema cada 10 s,
Docker cada 20 s y en cuanto llega un evento, git cada 45 s, GitHub cada 10
min) y una fuente que falla no tumba a las demás: sale como aviso. La web
recibe por SSE un aviso solo cuando cambia algo visible.

```sh
python3 -m unittest discover -s tests -t .
```

La fuente Bricolage Grotesque se distribuye con licencia OFL
(`timon/web/estaticos/fuentes/OFL.txt`); Preact y htm, con licencia MIT y
Apache 2.0.
