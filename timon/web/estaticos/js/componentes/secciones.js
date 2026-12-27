// Las secciones de Timón, en el orden en que salen en la barra. La tecla va después de «g».
export const SECCIONES = [
  { vista: "inicio", a: "/", texto: "Inicio", icono: "inicio", tecla: "i" },
  { vista: "apps", a: "/apps", texto: "Apps", icono: "apps", tecla: "a" },
  { vista: "codigo", a: "/codigo", texto: "Código", icono: "codigo", tecla: "c" },
  { vista: "servidor", a: "/servidor", texto: "Servidor", icono: "servidor", tecla: "s" },
  { vista: "seguridad", a: "/seguridad", texto: "Seguridad", icono: "escudo", tecla: "e" },
  { vista: "pendientes", a: "/pendientes", texto: "Pendientes", icono: "pendientes", tecla: "p" },
  { vista: "bitacora", a: "/bitacora", texto: "Bitácora", icono: "bitacora", tecla: "b" },
  { vista: "claude", a: "/claude", texto: "Claude", icono: "claude", tecla: "l" },
];

// Partes de una página con dirección propia: solo salen al buscarlas.
export const RINCONES = [
  { a: "/servidor/contenedores", texto: "Contenedores", de: "Servidor", icono: "contenedor" },
  { a: "/servidor/servicios", texto: "Servicios y tareas programadas", de: "Servidor", icono: "reloj" },
  { a: "/servidor/red", texto: "Red y puertos", de: "Servidor", icono: "globo" },
  { a: "/servidor#copias", texto: "Copias de seguridad", de: "Servidor", icono: "copia" },
  { a: "/servidor#encendidos", texto: "Encendidos y apagones", de: "Servidor", icono: "rayo" },
  { a: "/servidor#espacio", texto: "Espacio de Docker", de: "Servidor", icono: "contenedor" },
  { a: "/seguridad#vetadas", texto: "Direcciones bloqueadas", de: "Seguridad", icono: "escudo" },
  { a: "/seguridad#extincion", texto: "Cortar un ataque", de: "Seguridad", icono: "escudo" },
  { a: "/seguridad#simulacros", texto: "Simulacros", de: "Seguridad", icono: "escudo" },
  { a: "/seguridad#fallos", texto: "Fallos conocidos", de: "Seguridad", icono: "escudo" },
  { a: "/seguridad#equipos", texto: "Tus equipos", de: "Seguridad", icono: "escudo" },
  { a: "/ajustes#llaves", texto: "Llaves de acceso", de: "Ajustes", icono: "llave" },
  { a: "/ajustes#sesiones", texto: "Sesiones abiertas", de: "Ajustes", icono: "candado" },
  { a: "/ajustes#teclado", texto: "Atajos de teclado", de: "Ajustes", icono: "tecla" },
  { a: "/ajustes#datos", texto: "De dónde salen los datos", de: "Ajustes", icono: "detalles" },
];

const NOMBRES = { ajustes: "Ajustes", abrir: "Abrir", perdida: "No está aquí" };

export function tituloDe(ruta, datos) {
  if (ruta.vista === "apps" && ruta.id) return datos?.apps?.find((a) => a.id === ruta.id)?.nombre || "App";
  if (ruta.vista === "codigo" && ruta.id) return ruta.id;
  if (ruta.vista === "inicio") return null;
  return SECCIONES.find((s) => s.vista === ruta.vista)?.texto || NOMBRES[ruta.vista] || null;
}
