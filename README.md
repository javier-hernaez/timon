# Timón

La portada de un servidor propio: todas tus apps a un toque, ya con la sesión
iniciada, y debajo cómo está la máquina que las mueve. Desde el mismo sitio ves
qué se ha caído, qué falta por subir, qué PR esperan o si la última copia se
hizo, y lo arreglas: leer los registros, reiniciar, ver los cambios de un repo.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/inicio-noche.png">
  <img src="docs/inicio.png" alt="Inicio de Timón: las apps arriba, lo pendiente a un lado y el servidor debajo de la línea de agua">
</picture>

Está escrito solo con la biblioteca estándar de Python (3.11 o posterior) y
una web sin paso de compilación (Preact y htm, incluidos en el repo). No hay
nada que instalar.

## Las apps

Timón las descubre solo y las pone en el inicio con el icono que declara su
propia web.

- **Se abren sin volver a escribir una contraseña.** Timón le entrega a la app
  un pase firmado, que vale un minuto y una sola vez, y la app abre su sesión.
  [Cómo funciona y qué hay que añadir a la app](docs/pases.md): unas cuarenta
  líneas. Las que no saben de pases se abren igual y piden la suya.
- **Con el teclado**, `Ctrl K`, tres letras e Intro. Perdona alguna errata.
- **En el orden que quieras.** Se arrastran para ordenarlas y las que no usas
  se quitan del inicio. Con el botón derecho, o dejando el dedo encima: sus
  detalles, sus registros o reiniciarla.
- Si una se ha caído, lo pone en su ficha. Si solo escucha en el servidor,
  también, en vez de abrir una página que no va a cargar.

Encima de las apps, una frase con lo que importa ahora: «Todo funciona» o
«Tienda no responde». A su lado, lo **pendiente**: una lista por gravedad en la
que cada aviso trae lo que hace falta para resolverlo (ver los registros,
reiniciar, ver los cambios, abrir el PR, copiar la orden). Un aviso se puede
silenciar una hora, hasta mañana, una semana o hasta que cambie.

La línea que separa las apps del servidor es la CPU de las últimas 24 horas,
con una boya donde hubo un incidente.

## Qué mira

- **Apps.** Las descubre solo: proyectos de Docker Compose, repos de la
  carpeta de proyectos, servicios de systemd del usuario y, si existe, la
  configuración de [Centinela](https://github.com/javier-hernaez/centinela).
  Cada app junta su web pública, su dirección local, sus contenedores, sus
  servicios, su repo, su CI y sus comprobaciones.
- **Código.** Por cada repo: ficheros sin commitear (y desde cuándo), commits
  sin subir y por bajar, ramas que solo existen en local o cuyo remoto ya se
  borró, stash, worktrees olvidados, fusiones o rebases a medias y, con Git
  Flow, lo que hay en `develop` sin publicar. Se pueden ver los diffs de cada
  fichero y de cada commit. Cada media hora hace `git fetch` en segundo plano;
  nunca toca el árbol de trabajo ni toma el índice (`GIT_OPTIONAL_LOCKS=0`).
- **GitHub**, a través de la sesión que ya tenga `gh`: PR abiertos (los de
  Dependabot aparte), el estado del CI en la rama principal y en `develop`,
  qué paso ha fallado, y las notificaciones sin leer.
- **Despliegues.** Si la imagen lleva la etiqueta
  `org.opencontainers.image.revision`, Timón sabe qué commit está desplegado y
  cuántos de la rama principal faltan. También detecta cuándo un
  `docker-compose.yml` ha cambiado y sus contenedores siguen con la
  configuración anterior (Watchtower actualiza la imagen, no el compose), y
  cuándo Compose ha dejado de reconocer un contenedor suyo, que es lo que hace
  fallar el siguiente `docker compose up`.
- **Imágenes.** Cada 6 horas pregunta al registro de cada imagen (Docker Hub,
  GHCR…) si la etiqueta ya apunta a otra más nueva y dice qué contenedores se
  han quedado atrás. No usa ninguna cuenta ni descarga nada, y las imágenes
  construidas en el equipo no se consultan. `imagenes = false` lo quita.
- **Caídas.** Lee la base de datos de Centinela (no repite sus comprobaciones)
  y además mira Docker en directo por su flujo de eventos, las unidades de
  systemd que fallan y las tareas programadas cuya última ejecución salió mal.
  Los servicios que trae la distribución para la sesión de escritorio no
  cuentan como caídas: si fallan, van juntos en un aviso que puede esperar.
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
- **Copias.** El resultado de la última copia y del último simulacro de
  restauración, leídos de dos ficheros JSON ([cuáles](#las-copias-de-seguridad)).

Todo lo que pasa queda en la **bitácora**: caídas y recuperaciones, apps que se
actualizan o se reinician, commits, PR, CI que se pone en rojo, copias hechas,
arranques del servidor. Cada cosa es una línea, y los contenedores de usar y
tirar no salen.

![La página de una app, con todo lo suyo](docs/app.png)

Los **registros** de cualquier contenedor o servicio se abren sin salir de la
página: con filtro, solo los errores, en directo, o los de todos los
contenedores de una app mezclados por hora.

![La página del servidor](docs/servidor.png)

## Prevenir y cortar ataques

Si tus webs pasan por la puerta de Rompeolas, Timón tiene una sección más,
Seguridad, desde la que se ve y se maneja. Va aparte porque las webs tienen que
seguir protegidas aunque Timón esté parado: aquí solo se lee lo que hace y se le
dan órdenes.

- **Prevención.** Cuántas peticiones ha parado cada hora y en cada web, a quién
  ha bloqueado, por qué y hasta cuándo. Una dirección se bloquea o se desbloquea
  a mano.
- **Extinción**, para un ataque que ya está en marcha. En una web o en todas:
  modo ataque (durante una hora solo pasan tus equipos y quien ya tenga la
  sesión abierta), cerrar las sesiones, cerrar la web o congelarla, que la para
  en el sitio sin perder lo que tenga en memoria. El botón **Emergencia** hace
  todo a la vez y guarda antes las pruebas; después, la página dice por orden
  qué hay que hacer hasta volver a abrir.
- **Simulacros.** Cómo ha ido el último de un ataque y el último de restaurar la
  copia de seguridad, ejercicio a ejercicio, y un botón para repetirlos.
- **Fallos conocidos.** Qué contenedores llevan dentro fallos ya publicados que
  tienen arreglo. Lo mira Rompeolas cada semana.
- **Tus equipos** son los navegadores con los que has entrado en Timón. A esos
  no se les cierra nunca la puerta.

Lo que la puerta hace sola llega también a Pendientes, a la bitácora y a los
avisos del navegador. Bajar la guardia (desbloquear, abrir, quitar el modo
ataque) pide confirmar quién eres; subirla, no.

![La sección Seguridad](docs/seguridad.png)

## Apuntar cosas

En Pendientes, junto a los avisos, puedes apuntar lo tuyo escribiendo como
hablas: «Subir la app a GitHub #tienda !alta mañana» lo apunta para la app
Tienda, importante, con fecha de mañana. Entiende `hoy`, `mañana`, `pasado
mañana`, `el viernes`, `15/12`, `en 3 días` y `la semana que viene`. Lo vencido
y lo de hoy sale en el inicio. Cada app tiene además sus notas.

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
python3 -m timon clave      # la contraseña para entrar
deploy/instalar.sh          # servicio systemd de usuario, en http://127.0.0.1:8040/
python3 -m timon clave-claude --generar   # opcional: para encargar trabajos a Claude
```

Si ya usas Centinela, no hace falta otra contraseña: con `clave_de_centinela =
true` en la configuración se entra con la suya. Si quieres que valga además una
de Timón, añade `clave_propia = true` y créala con `python3 -m timon clave`.

Si vas a entrar desde internet, añade una **llave de acceso** en Ajustes en
cuanto entres: se entra con la cara, la huella o el PIN del móvil o del
ordenador, y la contraseña sola deja de valer desde fuera.

Timón corre fuera de Docker a propósito: necesita ver los repos, el socket de
Docker, systemd y el diario del sistema, y tiene que seguir en pie aunque
Docker se caiga. Tu usuario tiene que estar en el grupo `docker`.

Para verlo sin tocar nada real:

```sh
python3 -m timon demo       # http://127.0.0.1:8041/, contraseña timon-demo-1 (y timon-demo-claude-1)
```

Todo lo que se ve ahí es inventado y ninguno de sus botones toca tu equipo.

En la terminal, `python3 -m timon resumen` hace una pasada por todo e imprime
lo pendiente, y `python3 -m timon sesiones` lista las sesiones abiertas (con
`--cerrar`, las cierra todas). `python3 -m timon llaves` lista las llaves de
acceso; con `--codigos` crea códigos de recuperación y con `--quitar` las quita
todas, por si pierdes la llave y también los códigos.

## Configuración

Todo es opcional. La primera vez se crea `~/.config/timon/timon.toml` con
todas las claves comentadas. Lo más habitual es completar lo que no se puede
descubrir:

```toml
[general]
proyectos = "~/proyectos"          # una carpeta por repo
dominios = ["timon.ejemplo.com"]   # si se entra por un túnel o un proxy
clave_de_centinela = true          # se entra con la contraseña de Centinela

[[app]]
id = "tienda"                      # el de Centinela o el del proyecto de Compose
url = "https://tienda.ejemplo.com"
pase = "/api/entrar/timon"         # la ruta que recibe el pase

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
| `imagenes` | `true` | preguntar si hay imágenes nuevas |
| `centinela` / `centinela_apps` | rutas de Centinela | de dónde leer sus comprobaciones |
| `clave_de_centinela` | `false` | entrar con la contraseña de Centinela en vez de con una propia |
| `clave_propia` | `false` | con la anterior, vale también la contraseña de Timón |
| `copias` | `"~/.local/share/copias"` | carpeta con el [resultado de las copias](#las-copias-de-seguridad) |
| `rompeolas` | | carpeta de Rompeolas, la puerta de las webs; sin ella no sale la sección Seguridad |
| `unidades_sistema` | `[]` | servicios del sistema que vigilar además de los de Centinela |
| `comprobar_publicos` | `true` | probar las webs públicas por IPv4 e IPv6 |

Cada `[[app]]` puede llevar además `nombre`, `icono` (una dirección o un
fichero, si no te gusta el que declara su web), `color`, `repo`, `docker`,
`unidades` o `enlaces`.

En `[avisos]` se ajustan los umbrales: `disco` (85 %), `temperatura` (85 °C) y
`cambios_horas` (24: a partir de ahí, los cambios sin commitear pasan de nota a
aviso). En `[claude]`: `activo`, `carpeta`, `modelo`, `esfuerzo`, `minutos`
(60), `desde_internet` (`false`) y `desbloqueo_minutos` (5; 0 para pedir la
clave en cada encargo).

### Las copias de seguridad

Timón no hace copias: enseña cómo le ha ido a lo que las haga. Basta con que deje
en su carpeta `estado.json`, con `resultado` (`ok`, `aviso` o `error`) y `Fecha`.
Todo lo demás se enseña tal cual, y tres claves salen además en el aviso si algo
va mal: `Motivo`, `Avisos` y `En este equipo` (si la copia está hecha aquí pero no
ha llegado a la nube).

`ultima-prueba.json` es igual, para la última vez que se probó a restaurar. Si
lleva `ejercicios`, una lista de `{nombre, bien, texto, segundos}`, y `dura`, en
segundos, sale entera en Seguridad. Mientras se hace,
`simulacro-en-marcha.json` dice por dónde va (`hechos`, `total` y `ahora`). El
botón de repetirlo lanza `copias-prueba.service`, si existe.

## Seguridad

Desde Timón se abren tus apps y se reinician contenedores y servicios, así que:

- Escucha solo en `127.0.0.1` y solo responde a sus nombres en la cabecera
  `Host` (`127.0.0.1`, `localhost` y los de `dominios`), así que una web
  maliciosa no puede llegar a él apuntando su dominio a `127.0.0.1` (*DNS
  rebinding*). Para entrar desde fuera, ponle delante un túnel o proxy con
  HTTPS (Cloudflare Tunnel, Caddy…) y añade su nombre a `dominios`; la cookie
  se marca `Secure` y se manda HSTS gracias a `X-Forwarded-Proto`.
- Las contraseñas se guardan con scrypt, en ficheros que solo puede leer tu
  usuario (si alguien abre los permisos, Timón los vuelve a cerrar; si el
  fichero es de otro usuario, no lo usa). La del panel necesita al menos 16
  caracteres y no ser predecible. Con `clave_de_centinela`, Timón lee el
  fichero de Centinela sin copiarlo. Centinela las admite más cortas, así que si
  la suya es débil sale un aviso: abre todas tus apps.
- Con una **llave de acceso** (WebAuthn) puesta, desde internet hace falta la
  llave: quien consiga la contraseña no entra. No hay nada que copiar ni que
  escribir en una web falsa, porque la llave no sale del equipo y solo firma
  para la dirección de Timón. Si la pierdes, se entra con la contraseña y uno
  de los diez códigos de recuperación, que valen una vez. En el propio servidor
  basta la contraseña. Hasta que haya una llave, Timón lo recuerda en Pendientes.
- Añadir o quitar llaves, crear códigos y bajar la guardia de la puerta pide
  confirmar quién eres, aunque la sesión esté abierta.
- Las sesiones son un token aleatorio en una cookie `HttpOnly`,
  `SameSite=Strict` y, por HTTPS, con el prefijo `__Host-`; en la base de datos
  solo queda su SHA-256. Caducan tras 7 días sin usarse y, en cualquier caso, a
  los 30, y se cierran todas al cambiar la contraseña o al añadir la primera
  llave. Detrás de Cloudflare, una sesión que aparece en otro país no vale
  hasta que se vuelve a entrar. En Ajustes se ven y se pueden cerrar las demás.
  Cada entrada, fallida o no, queda en la bitácora con su IP.
- Tras 5 intentos fallidos desde una red hay que esperar 15 minutos. Un equipo
  en el que ya has entrado lleva su propia cuenta: nadie puede dejarte fuera a
  base de fallar. Las contraseñas se comprueban de dos en dos, para que una
  avalancha de intentos no se quede con la memoria del servidor.
- Los pases van firmados, con un secreto distinto para cada app, y nunca en la
  dirección. Quien se haga con el secreto de una no puede entrar en las demás.
- Toda petición que cambia algo exige una cabecera propia y el mismo origen, y
  la API no responde a peticiones lanzadas desde otras webs (`Sec-Fetch-Site`).
  La web se sirve con una CSP estricta (nada en línea ni de terceros, sin
  marcos) y aislada de otros orígenes (COOP, COEP y CORP). Los iconos de las
  apps los descarga y los sirve Timón.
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

- `Ctrl K` (o `/`) abre o busca: apps, páginas, repos, registros de cualquier
  contenedor o servicio, y acciones. Si lo que escribes no coincide con nada,
  lo apunta.
- `g` y una letra salta de sección (`g c`, código; `g s`, servidor), `n` apunta
  algo, `r` lo comprueba todo otra vez y `?` enseña la lista completa.
- La web se actualiza sola en cuanto cambia algo, sin recargar. Con el aviso
  activado en Ajustes, avisa cuando algo se cae aunque estés en otra pestaña.
- En el móvil se instala desde «Añadir a pantalla de inicio». Las apps se abren
  ahí mismo y con «atrás» se vuelve a Timón.

<img src="docs/movil.png" alt="Timón en el móvil" width="300">

## Cómo está hecho

```
timon/
  fuentes/        una por origen de datos: git, docker, systemd, centinela, github, puerta, sistema…
  nucleo.py       planificador de las fuentes, estado compartido y lo derivado
  catalogo.py     junta lo descubierto en apps
  atencion.py     convierte el estado en avisos, de más a menos grave
  bitacora.py     detecta lo que ha pasado comparando cada lectura con la anterior
  pendientes.py   tareas y la escritura rápida en castellano
  almacen.py      SQLite: pendientes, notas, bitácora, silencios, métricas, sesiones
  seguridad.py    contraseñas, sesiones, freno a los intentos y clave de Claude
  llaves.py       llaves de acceso (WebAuthn) y códigos de recuperación
  pases.py        firma los pases que abren las demás apps
  equipo.py       lo que se hace en el equipo cuando se pide: registros, reiniciar, diffs
  web/            servidor HTTP, API, eventos en directo y la web (sin compilación)
  demo.py         datos inventados para la demo y las pruebas (demo_puerta.py, los de Seguridad)
```

Cada fuente se ejecuta a su ritmo en un grupo de hilos (el sistema cada 10 s,
Docker cada 20 s y en cuanto llega un evento, git cada 45 s, GitHub cada 10
min) y una fuente que falla no tumba a las demás: sale como aviso. La web
recibe por SSE un aviso solo cuando cambia algo visible.

```sh
python3 -m unittest discover -s tests -t .
```

La web entera se prueba aparte, en Chromium y en WebKit, con ordenador y con
móvil. Hace falta Docker; la orden está al principio de `tests/navegador.py`.

La letra es B612, dibujada para las pantallas de las cabinas de Airbus, con
licencia OFL (`timon/web/estaticos/fuentes/OFL.txt`). Preact y htm van con
licencia MIT y Apache 2.0.
