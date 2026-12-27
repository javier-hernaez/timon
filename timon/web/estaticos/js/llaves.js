// Llaves de acceso (WebAuthn): el navegador habla en bytes y el servidor en base64url. Aquí se pasa de uno a otro.
import { api, cambiar } from "./almacen.js";

const aTexto = (bufer) => btoa(String.fromCharCode(...new Uint8Array(bufer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const aBytes = (texto) => Uint8Array.from(atob(texto.replace(/-/g, "+").replace(/_/g, "/")), (letra) => letra.charCodeAt(0));

export const hayLlaves = () => Boolean(window.PublicKeyCredential && navigator.credentials);

// Lo que dice el navegador cuando falla no ayuda. Casi siempre es que se ha cancelado o se ha acabado el tiempo.
function explicar(error) {
  if (error.name === "InvalidStateError") return "Este equipo ya tiene una llave de Timón.";
  if (error.name === "NotAllowedError") return "No se ha usado ninguna llave: se ha cancelado o se ha acabado el tiempo.";
  if (error.name === "SecurityError") return "El navegador no deja usar llaves en esta dirección.";
  return "El navegador no ha podido usar la llave. Prueba otra vez.";
}

async function pedir(funcion) {
  try {
    return await funcion();
  } catch (error) {
    throw Object.assign(new Error(explicar(error)), { name: "ErrorLlave" });
  }
}

// `ruta` dice para qué es la firma: /api/llave para entrar, /api/confirmar para confirmar quién eres.
export async function firmar(ruta) {
  const reto = await api(`${ruta}/reto`, { metodo: "POST" });
  const { rawId, response } = await pedir(() => navigator.credentials.get({ publicKey: { ...reto, challenge: aBytes(reto.challenge) } }));
  return { id: aTexto(rawId), cliente: aTexto(response.clientDataJSON), dispositivo: aTexto(response.authenticatorData), firma: aTexto(response.signature) };
}

// Crea una llave en este equipo y la apunta en Timón. La primera devuelve además los códigos de recuperación.
export async function anadirLlave(nombre) {
  const reto = await api("/api/llaves/reto", { metodo: "POST" });
  const { response } = await pedir(() => navigator.credentials.create({ publicKey: {
    ...reto, challenge: aBytes(reto.challenge), user: { ...reto.user, id: aBytes(reto.user.id) },
    excludeCredentials: reto.excludeCredentials.map((llave) => ({ ...llave, id: aBytes(llave.id) })),
  } }));
  return api("/api/llaves", { metodo: "POST", cuerpo: { nombre, cliente: aTexto(response.clientDataJSON), atestacion: aTexto(response.attestationObject) } });
}

// ------------------------------------------------------------ confirmar quién eres
// Hace algo delicado. Si el servidor pide antes confirmar quién eres, lo pregunta, diciendo para qué, y lo vuelve a intentar.
export async function conConfirmacion(funcion, motivo = "Vas a cambiar cómo se entra en Timón.") {
  try {
    return await funcion();
  } catch (error) {
    if (!error.datos?.confirmar) throw error;
    await new Promise((bien, mal) => cambiar({ confirmando: { bien, mal, motivo } }));
    return funcion();
  }
}
