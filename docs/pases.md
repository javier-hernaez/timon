# Pases: abrir una app sin volver a escribir su contraseña

Timón puede abrir tus apps con la sesión ya iniciada. No comparte cookies con
ellas ni guarda sus contraseñas: firma un **pase**, una nota que dice «quien
trae esto acaba de entrar en Timón», y la app decide si se fía.

1. Pulsas la app. El navegador pide `/abrir/tienda` a Timón, que comprueba tu
   sesión.
2. Timón contesta con un formulario que se manda solo a la app, con el pase
   dentro.
3. La app comprueba el pase, abre su propia sesión, igual que si hubieras
   escrito la contraseña, y te lleva a su portada.

La contraseña de cada app sigue valiendo para entrar en ella directamente. Una
app que no sabe de pases se abre igual: pedirá su contraseña si la tiene.

## Qué lleva un pase

Es un JWT firmado con HS256, así que se puede comprobar con cualquier
biblioteca o, como más abajo, sin ninguna:

| campo | |
|---|---|
| `iss` | siempre `timon` |
| `aud` | el origen de la app, sin ruta ni barra final: `https://tienda.ejemplo.com` |
| `iat` y `exp` | cuándo se firmó y cuándo caduca, un minuto después |
| `jti` | un identificador que no se repite |

Llega por POST en un formulario normal (`application/x-www-form-urlencoded`),
en el campo `pase`. Nunca va en la dirección, que se queda en historiales y
registros.

## Qué tiene que comprobar la app

- La firma, con el secreto que comparte con Timón, y que la cabecera es la de
  HS256: el algoritmo no se elige según lo que diga el propio pase.
- Que lo firma `timon` y que es para ella.
- Que no ha caducado, que dura poco y que no se ha usado ya.

No hace falta mirar de qué web viene el formulario: eso lo demuestra la firma.
Si tu app rechaza los formularios de otros orígenes (y hace bien), deja fuera
solo esta ruta.

```python
import base64
import hmac
import json
import threading
import time

CABECERA = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"  # {"alg":"HS256","typ":"JWT"}


class Pases:
    """Comprueba los pases de Timón. Hay uno por app: recuerda los que ya se han usado."""

    def __init__(self, secreto: str) -> None:
        if len(secreto) < 32:  # con uno vacío, cualquiera podría firmar pases
            raise ValueError("falta el secreto que comparte con Timón")
        self.secreto = secreto.encode()
        self.desde = int(time.time())  # de los firmados antes de arrancar no se sabe si ya se usaron
        self.usados: dict[str, int] = {}
        self.cerrojo = threading.Lock()

    def vale(self, pase: str, origen: str) -> bool:
        firmado, _, firma = pase.rpartition(".")
        buena = base64.urlsafe_b64encode(hmac.digest(self.secreto, firmado.encode(), "sha256")).rstrip(b"=")
        if not hmac.compare_digest(buena, firma.encode()):
            return False
        cabecera, _, cuerpo = firmado.partition(".")
        datos = json.loads(base64.urlsafe_b64decode(cuerpo + "=" * (-len(cuerpo) % 4)))
        if cabecera != CABECERA or datos["iss"] != "timon" or datos["aud"] != origen:
            return False
        ahora = time.time()
        if not (self.desde <= datos["iat"] <= ahora + 30 and ahora < datos["exp"] <= datos["iat"] + 120):
            return False
        with self.cerrojo:
            self.usados = {jti: exp for jti, exp in self.usados.items() if exp > ahora}
            if datos["jti"] in self.usados:
                return False
            self.usados[datos["jti"]] = datos["exp"]
        return True
```

La ruta que lo recibe hace lo mismo que la de la contraseña:

```
POST /api/entrar/timon
    si ya hay una sesión, o pases.vale(formulario["pase"], "https://tienda.ejemplo.com"):
        abrir una sesión, si no la había
        redirigir a «/» con un 303
    si no:
        contestar 403: «Este pase ya no vale. Vuelve a abrir la app desde Timón.»
```

Cinco detalles que se olvidan con facilidad:

- **Varios procesos.** Los usados se guardan en memoria. Si la app atiende con
  más de un proceso, guárdalos en su base de datos.
- **Cookies `SameSite=Strict`.** Si Timón y la app no comparten dominio, el
  navegador no manda la cookie recién puesta en la redirección y la app vuelve a
  pedir la contraseña. En ese caso contesta con una página que lleve
  `<meta http-equiv="refresh" content="0;url=/">` en vez de con un 303.
- **Contesta páginas.** Lo que devuelva esta ruta lo ve una persona en su
  navegador, también cuando algo va mal: nada de JSON.
- **Los intentos.** Un pase no se adivina probando, así que uno malo no tiene
  que contar como contraseña fallada. La ruta acepta formularios de cualquier
  web: si contara, bastaría con visitar una para quedarte sin poder entrar un
  rato.
- **Lo delicado.** Un pase demuestra que has entrado en Timón, no que acabas de
  escribir la contraseña de la app. Si pide confirmarla para borrar datos o
  cambiar la propia contraseña, que la siga pidiendo.

## Ponerlo en marcha

En `~/.config/timon/timon.toml`, la ruta de la app que recibe el pase:

```toml
[[app]]
id = "tienda"
url = "https://tienda.ejemplo.com"
pase = "/api/entrar/timon"
```

Y el secreto, que se crea en la terminal y se deja donde lo lea la app:

```sh
python3 -m timon pase tienda --en ~/tienda/.env --variable TIENDA_TIMON_SECRETO
python3 -m timon pase tienda --en ~/tienda/datos/timon     # o en un fichero suelto
```

Timón guarda su copia en `~/.config/timon/pases/tienda`. Los dos ficheros solo
los puede leer tu usuario. Reinicia la app para que lea el secreto y después
Timón, para que lea `timon.toml`.

- **Cambiarlo:** la misma orden con `--nuevo`, y reinicia solo la app. Los pases
  firmados con el anterior dejan de valer.
- **Quitarlo:** borra los dos ficheros, o la línea del `.env`. Timón volverá a
  abrir la app sin pase.

## Hasta dónde llega

- Cada app tiene su secreto. Quien se haga con el de una no puede entrar en las
  demás ni en Timón.
- La contraseña de Timón pasa a abrir todas las apps con pase. Tiene que ser
  larga y no usarse en ningún otro sitio.
- Salir de Timón no cierra las sesiones que ya están abiertas en las apps: cada
  una caduca a su manera.
- Los pases dependen de la hora. Si Timón y la app están en equipos distintos,
  los dos tienen que tenerla bien (con NTP basta).
