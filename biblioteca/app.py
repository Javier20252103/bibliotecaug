import math
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta
from functools import wraps

from flask import Flask, g, jsonify, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from firebase_db import db

app = Flask(__name__, static_folder="public", static_url_path="")

# ---------------------------------------------------------------- sesiones
def _clave_secreta():
    """Clave que firma la cookie de sesión. Usa SECRET_KEY si existe; si no, genera una y la guarda en .secret_key."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".secret_key")
    if not os.path.exists(ruta):
        with open(ruta, "w") as f:
            f.write(secrets.token_hex(32))
    with open(ruta) as f:
        return f.read().strip()


app.secret_key = _clave_secreta()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=8))

# ---------------------------------------------------------------- reglas del sistema
DIAS_PRESTAMO = 7          # días que dura un préstamo
MAX_PRESTAMOS = 3          # máximo de libros prestados al mismo tiempo por usuario
MULTA_POR_DIA = 5          # pesos por cada día de retraso
ROLES = ("admin", "usuario")
MAX_INTENTOS, BLOQUEO_SEG = 5, 300   # 5 contraseñas incorrectas → bloqueo de 5 minutos
CORREO_RE = re.compile(r"[^@\s/]+@[^@\s/]+\.[^@\s/]+")

# ---------------------------------------------------------------- base de datos: Firebase Firestore
# Colecciones: libros/{id}, usuarios/{nua}, prestamos/{id}, reservas/{id}, cuentas/{correo}
# (los datos iniciales se cargan una vez con:  python seed.py ; las cuentas con:  python crear_cuentas.py)
CAMPOS_FECHA_PRESTAMO = ("fecha_prestamo", "fecha_limite", "fecha_devolucion")


def _todos(coleccion):
    return [d.to_dict() for d in db.collection(coleccion).stream()]


def _uno(coleccion, id_):
    d = db.collection(coleccion).document(str(id_)).get()
    return d.to_dict() if d.exists else None


def _guardar(coleccion, id_, datos):
    db.collection(coleccion).document(str(id_)).set(datos)


def _a_prestamo(d):
    """Convierte las fechas ISO guardadas en Firestore a datetime."""
    return {**d, **{c: (datetime.fromisoformat(d[c]) if d.get(c) else None) for c in CAMPOS_FECHA_PRESTAMO}}


def _de_prestamo(p):
    return {**p, **{c: (p[c].isoformat() if p.get(c) else None) for c in CAMPOS_FECHA_PRESTAMO}}


def todos_libros():
    return sorted(_todos("libros"), key=lambda l: l["id"])


def todos_usuarios():
    return _todos("usuarios")


def todos_prestamos():
    return [_a_prestamo(d) for d in _todos("prestamos")]


def todas_reservas():
    return sorted(({**r, "fecha": date.fromisoformat(r["fecha"])} for r in _todos("reservas")), key=lambda r: r["id"])


def todas_cuentas():
    return _todos("cuentas")


def siguiente_id(coleccion):
    return max((d["id"] for d in _todos(coleccion)), default=0) + 1


def siguiente_id_libro():
    """Como ahora se pueden quitar libros, el nuevo id debe ser mayor que cualquier id que aún
    aparezca en el historial (préstamos/reservas); así un libro nuevo nunca hereda historial ajeno."""
    ids = [l["id"] for l in _todos("libros")] + [p["libro_id"] for p in _todos("prestamos")] + [r["libro_id"] for r in _todos("reservas")]
    return max(ids, default=0) + 1


def guardar_libro(l):
    _guardar("libros", l["id"], l)


def guardar_usuario(u):
    _guardar("usuarios", u["nua"], u)


def guardar_prestamo(p):
    _guardar("prestamos", p["id"], _de_prestamo(p))


def guardar_reserva(r):
    _guardar("reservas", r["id"], {**r, "fecha": r["fecha"].isoformat()})


def guardar_cuenta(c):
    _guardar("cuentas", c["correo"], c)


# ---------------------------------------------------------------- funciones auxiliares
def libro_por_id(libro_id):
    return _uno("libros", libro_id)


def usuario_por_nua(nua):
    return _uno("usuarios", nua)


def cuenta_por_correo(correo):
    return _uno("cuentas", correo) if CORREO_RE.fullmatch(correo or "") else None


def cuenta_por_nua(nua):
    return next((c for c in todas_cuentas() if c.get("nua") == nua), None)


def prestamos_activos(nua):
    return [p for p in todos_prestamos() if p["nua"] == nua and p["fecha_devolucion"] is None]


def fmt(d):
    if not d:
        return "—"
    if isinstance(d, datetime):
        return d.strftime("%d/%m/%Y %H:%M")
    return d.strftime("%d/%m/%Y")


def dias_retraso(limite, referencia=None):
    """Días de retraso (redondeados hacia arriba). 0 si no hay retraso."""
    referencia = referencia or datetime.now()
    if referencia <= limite:
        return 0
    return math.ceil((referencia - limite).total_seconds() / 86400)


def respuesta(ok, mensaje, traza, datos=None, codigo=200):
    """Estructura estándar de respuesta que recibe el Front-End."""
    return jsonify({"ok": ok, "mensaje": mensaje, "traza": traza, "datos": datos}), codigo


def prestamo_a_dict(p, libros=None, usuarios=None):
    """libros / usuarios: diccionarios opcionales {id: doc} para no leer Firestore una vez por fila."""
    libro = libros.get(p["libro_id"]) if libros is not None else libro_por_id(p["libro_id"])
    usuario = usuarios.get(p["nua"]) if usuarios is not None else usuario_por_nua(p["nua"])
    retraso = 0
    if p["fecha_devolucion"] is None:
        retraso = dias_retraso(p["fecha_limite"])
    estado = "Devuelto" if p["fecha_devolucion"] else ("Vencido" if retraso else "Activo")
    return {
        "id": p["id"], "nua": p["nua"], "usuario": usuario["nombre"] if usuario else "—",
        "libro_id": p["libro_id"], "libro": libro["titulo"] if libro else p.get("libro_titulo", "(libro eliminado)"),
        "fecha_prestamo": fmt(p["fecha_prestamo"]), "fecha_limite": fmt(p["fecha_limite"]),
        "fecha_devolucion": fmt(p["fecha_devolucion"]), "estado": estado,
        "dias_retraso": retraso, "multa": p["multa"] if p["fecha_devolucion"] else retraso * MULTA_POR_DIA,
    }


# ---------------------------------------------------------------- autenticación y roles
_intentos = {}   # "ip|correo" -> {"n": fallos seguidos, "hasta": instante en que termina el bloqueo}


def cuenta_actual():
    """Cuenta de la sesión. Se lee de Firestore en cada solicitud: si el admin cambia un rol, aplica de inmediato."""
    if "cuenta" not in g:
        correo = session.get("correo")
        g.cuenta = cuenta_por_correo(correo) if correo else None
    return g.cuenta


def requiere_sesion(f):
    @wraps(f)
    def interno(*a, **kw):
        if not cuenta_actual():
            session.clear()
            return respuesta(False, "Inicia sesión para continuar.",
                             ["Back-End: la solicitud no trae una sesión válida → responde 401"], codigo=401)
        return f(*a, **kw)
    return interno


def requiere_admin(f):
    @requiere_sesion
    @wraps(f)
    def interno(*a, **kw):
        if cuenta_actual()["rol"] != "admin":
            return respuesta(False, "Esta acción es solo para el administrador.",
                             ["Back-End: revisa el rol de la sesión → es 'usuario', no 'admin' → responde 403"], codigo=403)
        return f(*a, **kw)
    return interno


def es_admin():
    return cuenta_actual()["rol"] == "admin"


def nua_de_la_solicitud(d, traza):
    """Admin: usa el NUA que captura. Usuario: SIEMPRE el NUA de su propia cuenta (ignora lo que mande el navegador)."""
    c = cuenta_actual()
    if c["rol"] == "admin":
        return str(d.get("nua", "")).strip(), None
    traza.append("Back-End: el rol es 'usuario' → usa el NUA de su propia sesión (ignora cualquier otro)")
    if not c.get("nua"):
        return "", respuesta(False, "Tu cuenta no está vinculada a un NUA. Pide al administrador que la configure.", traza, codigo=409)
    return c["nua"], None


def validar_password(pw):
    if not (6 <= len(pw) <= 128):
        return "La contraseña debe tener entre 6 y 128 caracteres."
    return None


def datos_sesion(c):
    return {"autenticado": True, "correo": c["correo"], "rol": c["rol"], "nombre": c.get("nombre", c["correo"]), "nua": c.get("nua")}


_HASH_FALSO = generate_password_hash("sin-cuenta")   # para tardar lo mismo aunque el correo no exista


@app.post("/api/login")
def login():
    d = request.get_json(silent=True) or {}
    correo, password = str(d.get("correo", "")).strip().lower(), str(d.get("password", ""))
    traza = ["Usuario escribe su correo y contraseña",
             "Front-End envía POST /api/login (la contraseña solo viaja al Back-End, nunca se guarda en el navegador)",
             "Back-End inicia la validación de credenciales"]
    clave = f"{request.remote_addr}|{correo}"
    reg = _intentos.get(clave)
    if reg and reg["hasta"] > time.time():
        traza.append("Back-End: demasiados intentos fallidos → bloqueo temporal")
        return respuesta(False, "Demasiados intentos fallidos. Espera unos minutos e inténtalo de nuevo.", traza, codigo=429)
    cuenta = cuenta_por_correo(correo)
    valido = check_password_hash(cuenta["password_hash"] if cuenta else _HASH_FALSO, password) and cuenta is not None
    if not valido:
        reg = _intentos.setdefault(clave, {"n": 0, "hasta": 0})
        reg["n"] += 1
        if reg["n"] >= MAX_INTENTOS:
            reg.update(n=0, hasta=time.time() + BLOQUEO_SEG)
        traza.append("Back-End: las credenciales no coinciden → rechaza el acceso")
        return respuesta(False, "Correo o contraseña incorrectos.", traza, codigo=401)
    _intentos.pop(clave, None)
    session.clear()
    session.permanent = True
    session["correo"] = cuenta["correo"]
    traza += ["Back-End: la contraseña coincide con el hash guardado en Firestore",
              f"Back-End abre la sesión con el rol '{cuenta['rol']}' y la guarda en una cookie firmada"]
    return respuesta(True, f"Bienvenido, {cuenta.get('nombre', cuenta['correo'])}.", traza, datos_sesion(cuenta))


@app.post("/api/logout")
def logout():
    session.clear()
    return respuesta(True, "Sesión cerrada.", ["Usuario presiona 'Cerrar sesión'", "Back-End borra la sesión"])


@app.get("/api/sesion")
def sesion_actual():
    c = cuenta_actual()
    return respuesta(True, "Sesión consultada", ["Back-End revisa la cookie de sesión"], datos_sesion(c) if c else {"autenticado": False})


@app.after_request
def sin_cache(resp):
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ---------------------------------------------------------------- RUTAS: pantalla
@app.route("/")
def index():
    return app.send_static_file("index.html")


# ---------------------------------------------------------------- RUTAS: back-end (API)
@app.get("/api/resumen")
@requiere_sesion
def resumen():
    c = cuenta_actual()
    libros, reservas = todos_libros(), todas_reservas()
    prestamos = todos_prestamos()
    base = {"rol": c["rol"], "titulos": len(libros), "ejemplares_disponibles": sum(l["disponibles"] for l in libros),
            "categorias": sorted({l["categoria"] for l in libros})}
    if c["rol"] == "admin":
        activos = [p for p in prestamos if p["fecha_devolucion"] is None]
        vencidos = [p for p in activos if datetime.now() > p["fecha_limite"]]
        datos = {**base, "usuarios": len(todos_usuarios()), "prestamos_activos": len(activos), "prestamos_vencidos": len(vencidos),
                 "reservas_activas": len([r for r in reservas if r["estado"] == "Activa"])}
    else:
        nua = c.get("nua")
        u = usuario_por_nua(nua) if nua else None
        mios = [p for p in prestamos if p["nua"] == nua and p["fecha_devolucion"] is None]
        datos = {**base, "mis_prestamos_activos": len(mios),
                 "mis_prestamos_vencidos": len([p for p in mios if datetime.now() > p["fecha_limite"]]),
                 "mis_reservas_activas": len([r for r in reservas if r["nua"] == nua and r["estado"] == "Activa"]),
                 "mi_multa": u["multa"] if u else 0}
    return respuesta(True, "Resumen generado", [f"Back-End: arma el resumen para el rol '{c['rol']}'"], datos)


@app.get("/api/libros")
@requiere_sesion
def consultar_libros():
    q = request.args.get("q", "").strip().lower()
    categoria = request.args.get("categoria", "").strip()
    traza = [f"Front-End envía la búsqueda: texto='{q}', categoría='{categoria or 'todas'}'",
             "Back-End recibe la solicitud GET /api/libros"]
    resultado = [l for l in todos_libros()
                 if (not q or q in l["titulo"].lower() or q in l["autor"].lower())
                 and (not categoria or l["categoria"] == categoria)]
    traza.append(f"Back-End filtra el catálogo y encuentra {len(resultado)} libro(s)")
    traza.append("Back-End regresa la lista en JSON y el Front-End la dibuja en la tabla")
    return respuesta(True, f"{len(resultado)} resultado(s) encontrado(s)", traza, resultado)


def validar_libro(d):
    """Regresa (datos_limpios, None) o (None, mensaje_de_error)."""
    titulo, autor, categoria = (str(d.get(k, "")).strip() for k in ("titulo", "autor", "categoria"))
    try:
        anio, total = int(d.get("anio")), int(d.get("total"))
    except (TypeError, ValueError):
        return None, "El año y el número de ejemplares deben ser números."
    if not (2 <= len(titulo) <= 150):
        return None, "Escribe el título del libro (entre 2 y 150 caracteres)."
    if not (2 <= len(autor) <= 100):
        return None, "Escribe el autor del libro."
    if not (2 <= len(categoria) <= 60):
        return None, "Escribe la categoría del libro."
    if not (1400 <= anio <= date.today().year + 1):
        return None, "El año de publicación no es válido."
    if not (1 <= total <= 999):
        return None, "El número de ejemplares debe estar entre 1 y 999."
    return {"titulo": titulo, "autor": autor, "categoria": categoria, "anio": anio, "total": total}, None


@app.post("/api/libros")
@requiere_admin
def agregar_libro():
    traza = ["Administrador llena el formulario 'Agregar libro'", "Front-End envía POST /api/libros",
             "Back-End confirma que la sesión es de administrador y valida los datos"]
    datos, error = validar_libro(request.get_json(silent=True) or {})
    if error:
        traza.append(f"Back-End: {error} → rechaza")
        return respuesta(False, error, traza, codigo=400)
    if any(l["titulo"].lower() == datos["titulo"].lower() and l["autor"].lower() == datos["autor"].lower() for l in todos_libros()):
        traza.append("Back-End: ya existe un libro con ese título y autor → rechaza")
        return respuesta(False, "Ese libro ya está en el catálogo. Edítalo para cambiar el número de ejemplares.", traza, codigo=409)
    libro = {"id": siguiente_id_libro(), **datos, "disponibles": datos["total"]}
    guardar_libro(libro)
    traza += [f"Back-End asigna el id {libro['id']} y deja los {libro['total']} ejemplar(es) disponibles", "Back-End guarda el libro en Firestore"]
    return respuesta(True, f"Libro «{libro['titulo']}» agregado al catálogo.", traza, libro, 201)


@app.put("/api/libros/<int:libro_id>")
@requiere_admin
def editar_libro(libro_id):
    traza = [f"Administrador edita el libro #{libro_id}", f"Front-End envía PUT /api/libros/{libro_id}", "Back-End busca el libro y valida los datos"]
    libro = libro_por_id(libro_id)
    if not libro:
        return respuesta(False, "No se encontró el libro.", traza, codigo=404)
    datos, error = validar_libro(request.get_json(silent=True) or {})
    if error:
        traza.append(f"Back-End: {error} → rechaza")
        return respuesta(False, error, traza, codigo=400)
    prestados = libro["total"] - libro["disponibles"]
    if datos["total"] < prestados:
        traza.append(f"Back-End: hay {prestados} ejemplar(es) prestado(s), el total no puede ser menor → rechaza")
        return respuesta(False, f"Hay {prestados} ejemplar(es) prestado(s) en este momento; el total no puede ser menor a eso.", traza, codigo=409)
    libro.update(datos, disponibles=datos["total"] - prestados)
    guardar_libro(libro)
    traza += [f"Back-End recalcula los disponibles: {datos['total']} totales − {prestados} prestados = {libro['disponibles']}", "Back-End guarda los cambios"]
    return respuesta(True, f"Libro «{libro['titulo']}» actualizado.", traza, libro)


@app.delete("/api/libros/<int:libro_id>")
@requiere_admin
def quitar_libro(libro_id):
    traza = [f"Administrador presiona 'Quitar' en el libro #{libro_id}", f"Front-End envía DELETE /api/libros/{libro_id}", "Back-End busca el libro"]
    libro = libro_por_id(libro_id)
    if not libro:
        return respuesta(False, "No se encontró el libro.", traza, codigo=404)
    if any(p["libro_id"] == libro_id and p["fecha_devolucion"] is None for p in todos_prestamos()):
        traza.append("Back-End: el libro tiene préstamos sin devolver → rechaza")
        return respuesta(False, "No se puede quitar: hay ejemplares prestados. Registra primero su devolución.", traza, codigo=409)
    if any(r["libro_id"] == libro_id and r["estado"] in ("Activa", "Lista para recoger") for r in todas_reservas()):
        traza.append("Back-End: el libro tiene reservas vigentes → rechaza")
        return respuesta(False, "No se puede quitar: hay reservas vigentes de este libro.", traza, codigo=409)
    db.collection("libros").document(str(libro_id)).delete()
    traza.append("Back-End elimina el libro de Firestore (el historial de préstamos conserva el título)")
    return respuesta(True, f"Libro «{libro['titulo']}» quitado del catálogo.", traza)


@app.get("/api/usuarios")
@requiere_admin
def listar_usuarios():
    datos = []
    activos = todos_prestamos()
    cuentas = {c["nua"]: c for c in todas_cuentas() if c.get("nua")}
    for u in sorted(todos_usuarios(), key=lambda x: x["nua"]):
        c = cuentas.get(u["nua"])
        datos.append({**u, "prestamos_activos": len([p for p in activos if p["nua"] == u["nua"] and p["fecha_devolucion"] is None]),
                      "rol": c["rol"] if c else None, "correo_acceso": c["correo"] if c else None})
    return respuesta(True, "Usuarios consultados", ["Back-End lee las tablas de usuarios y cuentas"], datos)


@app.post("/api/usuarios")
@requiere_admin
def registrar_usuario():
    d = request.get_json(silent=True) or {}
    nua, nombre = str(d.get("nua", "")).strip(), str(d.get("nombre", "")).strip()
    correo, tipo = str(d.get("correo", "")).strip().lower(), str(d.get("tipo", "Estudiante")).strip()
    rol, password = str(d.get("rol", "usuario")).strip(), str(d.get("password", ""))
    traza = ["Administrador captura los datos en el formulario de registro",
             f"Front-End envía POST /api/usuarios con NUA={nua or '(vacío)'}",
             "Back-End confirma que la sesión es de administrador e inicia la validación"]
    if not re.fullmatch(r"\d{6}", nua):
        traza.append("Back-End: el NUA debe tener exactamente 6 dígitos → rechaza la solicitud")
        return respuesta(False, "El NUA debe tener exactamente 6 dígitos numéricos.", traza, codigo=400)
    if len(nombre) < 5:
        traza.append("Back-End: nombre demasiado corto → rechaza la solicitud")
        return respuesta(False, "Escribe el nombre completo del usuario.", traza, codigo=400)
    if not CORREO_RE.fullmatch(correo):
        traza.append("Back-End: el correo no tiene formato válido → rechaza la solicitud")
        return respuesta(False, "El correo electrónico no es válido.", traza, codigo=400)
    if tipo not in ("Estudiante", "Docente"):
        return respuesta(False, "Tipo de usuario no válido.", traza, codigo=400)
    if rol not in ROLES:
        return respuesta(False, "Rol no válido.", traza, codigo=400)
    error_pw = validar_password(password)
    if error_pw:
        traza.append("Back-End: la contraseña no cumple el largo mínimo → rechaza la solicitud")
        return respuesta(False, error_pw, traza, codigo=400)
    if usuario_por_nua(nua):
        traza.append("Back-End: ya existe un usuario con ese NUA → rechaza la solicitud")
        return respuesta(False, f"Ya existe un usuario registrado con el NUA {nua}.", traza, codigo=409)
    if cuenta_por_correo(correo):
        traza.append("Back-End: ese correo ya tiene una cuenta de acceso → rechaza la solicitud")
        return respuesta(False, "Ya existe una cuenta con ese correo.", traza, codigo=409)
    nuevo = {"nua": nua, "nombre": nombre, "correo": correo, "tipo": tipo, "multa": 0}
    guardar_usuario(nuevo)
    guardar_cuenta({"correo": correo, "password_hash": generate_password_hash(password), "rol": rol, "nombre": nombre, "nua": nua})
    traza += ["Back-End: datos válidos, NUA y correo no repetidos", "Back-End guarda al usuario",
              f"Back-End crea su cuenta de acceso con rol '{rol}' (la contraseña se guarda cifrada, nunca en texto)",
              "Back-End responde 'ok' y el Front-End muestra el mensaje de confirmación"]
    return respuesta(True, f"Usuario {nombre} registrado con rol {rol}. Entra con {correo}.", traza, nuevo, 201)


@app.put("/api/usuarios/<nua>/acceso")
@requiere_admin
def cambiar_acceso(nua):
    """Da, cambia o quita privilegios: asigna el rol y, opcionalmente, restablece la contraseña."""
    d = request.get_json(silent=True) or {}
    rol, password = str(d.get("rol", "")).strip(), str(d.get("password", ""))
    traza = [f"Administrador edita el acceso del NUA {nua}", f"Front-End envía PUT /api/usuarios/{nua}/acceso", "Back-End busca al usuario y su cuenta"]
    u = usuario_por_nua(nua)
    if not u:
        return respuesta(False, "Usuario no encontrado.", traza, codigo=404)
    if rol not in ROLES:
        return respuesta(False, "Rol no válido.", traza, codigo=400)
    cuenta = cuenta_por_nua(nua)
    if cuenta is None:
        error_pw = validar_password(password)
        if error_pw:
            return respuesta(False, "Este usuario aún no tiene acceso: escribe una contraseña inicial (mínimo 6 caracteres).", traza, codigo=400)
        correo = u["correo"].strip().lower()
        if not CORREO_RE.fullmatch(correo) or cuenta_por_correo(correo):
            return respuesta(False, "El correo de este usuario no es válido o ya lo usa otra cuenta.", traza, codigo=409)
        cuenta = {"correo": correo, "rol": rol, "nombre": u["nombre"], "nua": nua, "password_hash": generate_password_hash(password)}
        traza.append("Back-End: el usuario no tenía cuenta → la crea con su correo registrado")
    else:
        if cuenta["rol"] == "admin" and rol != "admin" and sum(1 for c in todas_cuentas() if c["rol"] == "admin") <= 1:
            traza.append("Back-End: es el único administrador → rechaza para no dejar el sistema sin admin")
            return respuesta(False, "No puedes quitar el rol al último administrador.", traza, codigo=409)
        cuenta["rol"] = rol
        if password:
            error_pw = validar_password(password)
            if error_pw:
                return respuesta(False, error_pw, traza, codigo=400)
            cuenta["password_hash"] = generate_password_hash(password)
            traza.append("Back-End: guarda la nueva contraseña cifrada")
    guardar_cuenta(cuenta)
    traza.append(f"Back-End guarda el rol '{rol}' en Firestore; aplica desde la siguiente solicitud del usuario")
    return respuesta(True, f"Acceso de {u['nombre']} actualizado: rol {rol}.", traza, {"nua": nua, "rol": rol})


@app.post("/api/usuarios/<nua>/pagar")
@requiere_admin
def pagar_multa(nua):
    u = usuario_por_nua(nua)
    traza = [f"Usuario presiona 'Pagar multa' para el NUA {nua}", "Back-End busca al usuario"]
    if not u:
        return respuesta(False, "Usuario no encontrado.", traza, codigo=404)
    if u["multa"] == 0:
        return respuesta(False, "Este usuario no tiene multas pendientes.", traza, codigo=400)
    monto = u["multa"]
    u["multa"] = 0
    guardar_usuario(u)
    traza += [f"Back-End registra el pago de ${monto}", "Back-End deja la multa pendiente en $0 → usuario habilitado de nuevo"]
    return respuesta(True, f"Pago de ${monto} registrado. {u['nombre']} ya puede pedir libros.", traza, u)


@app.get("/api/prestamos")
@requiere_sesion
def listar_prestamos():
    c = cuenta_actual()
    prestamos = todos_prestamos()
    if c["rol"] != "admin":
        prestamos = [p for p in prestamos if p["nua"] == c.get("nua")]
    libros, usuarios = {l["id"]: l for l in todos_libros()}, {u["nua"]: u for u in todos_usuarios()}
    datos = [prestamo_a_dict(p, libros, usuarios) for p in sorted(prestamos, key=lambda x: x["id"], reverse=True)]
    alcance = "todos los préstamos" if c["rol"] == "admin" else "solo los préstamos de su propio NUA"
    return respuesta(True, "Préstamos consultados", [f"Back-End lee {alcance} y calcula estados"], datos)


@app.post("/api/prestamos")
@requiere_sesion
def registrar_prestamo():
    d = request.get_json(silent=True) or {}
    fecha_txt = str(d.get("fecha_limite", "")).strip()
    try:
        libro_id = int(d.get("libro_id"))
    except (TypeError, ValueError):
        libro_id = None
    traza = ["Usuario elige el libro y define la fecha y hora de vencimiento",
             f"Front-End envía POST /api/prestamos (libro={libro_id}, vence={fecha_txt or 'sin definir'})",
             "Back-End inicia las validaciones del préstamo"]
    nua, error = nua_de_la_solicitud(d, traza)
    if error:
        return error
    usuario, libro = usuario_por_nua(nua), libro_por_id(libro_id)
    if not usuario:
        traza.append("Back-End: no existe el usuario → rechaza el préstamo")
        return respuesta(False, "El NUA no está registrado en el sistema.", traza, codigo=404)
    if not libro:
        traza.append("Back-End: no existe el libro → rechaza el préstamo")
        return respuesta(False, "Selecciona un libro del catálogo.", traza, codigo=404)
    traza.append(f"Back-End: usuario encontrado ({usuario['nombre']}) y libro encontrado ({libro['titulo']})")
    if fecha_txt:
        try:
            fecha_limite = datetime.strptime(fecha_txt, "%Y-%m-%dT%H:%M")
        except ValueError:
            traza.append("Back-End: la fecha de vencimiento no tiene formato válido → rechaza")
            return respuesta(False, "La fecha y hora de vencimiento no es válida.", traza, codigo=400)
        if fecha_limite <= datetime.now():
            traza.append("Back-End: la fecha de vencimiento ya pasó → rechaza")
            return respuesta(False, "La fecha y hora de vencimiento debe ser posterior al momento actual.", traza, codigo=400)
        traza.append(f"Back-End: usa la fecha de vencimiento elegida ({fmt(fecha_limite)})")
    else:
        fecha_limite = datetime.now() + timedelta(days=DIAS_PRESTAMO)
        traza.append(f"Back-End: no se eligió vencimiento, usa el predeterminado de {DIAS_PRESTAMO} días")
    if usuario["multa"] > 0:
        traza.append(f"Back-End: el usuario tiene una multa pendiente de ${usuario['multa']} → rechaza")
        return respuesta(False, f"El usuario tiene una multa pendiente de ${usuario['multa']}. Debe pagarla antes de pedir libros.", traza, codigo=409)
    if len(prestamos_activos(nua)) >= MAX_PRESTAMOS:
        traza.append(f"Back-End: ya tiene {MAX_PRESTAMOS} préstamos activos (máximo permitido) → rechaza")
        return respuesta(False, f"El usuario ya tiene el máximo de {MAX_PRESTAMOS} libros prestados.", traza, codigo=409)
    if any(p["libro_id"] == libro["id"] for p in prestamos_activos(nua)):
        return respuesta(False, "El usuario ya tiene prestado este mismo libro.", traza, codigo=409)
    if libro["disponibles"] <= 0:
        traza.append("Back-End: no hay ejemplares disponibles → sugiere hacer una reserva")
        return respuesta(False, "No hay ejemplares disponibles de este libro. Puedes apartarlo en la sección Reservas.", traza, codigo=409)
    libro["disponibles"] -= 1
    guardar_libro(libro)
    p = {"id": siguiente_id("prestamos"), "nua": nua, "libro_id": libro["id"], "libro_titulo": libro["titulo"],
         "fecha_prestamo": datetime.now(), "fecha_limite": fecha_limite, "fecha_devolucion": None, "multa": 0}
    guardar_prestamo(p)
    traza += ["Back-End: pasó todas las validaciones (sin multas, sin pasar el límite, hay ejemplar)",
              f"Back-End descuenta un ejemplar (quedan {libro['disponibles']}) y registra el vencimiento ({fmt(p['fecha_limite'])})",
              "Back-End guarda el préstamo y responde 'ok' al Front-End"]
    return respuesta(True, f"Préstamo registrado. Vence el {fmt(p['fecha_limite'])}.", traza, prestamo_a_dict(p), 201)


@app.post("/api/devoluciones")
@requiere_admin
def registrar_devolucion():
    d = request.get_json(silent=True) or {}
    try:
        pid = int(d.get("prestamo_id"))
    except (TypeError, ValueError):
        pid = None
    traza = [f"Usuario presiona 'Devolver' en el préstamo #{pid}", f"Front-End envía POST /api/devoluciones (prestamo_id={pid})",
             "Back-End busca el préstamo"]
    p = next((x for x in todos_prestamos() if x["id"] == pid), None)
    if not p:
        return respuesta(False, "No se encontró el préstamo.", traza, codigo=404)
    if p["fecha_devolucion"] is not None:
        return respuesta(False, "Este préstamo ya había sido devuelto.", traza, codigo=409)
    p["fecha_devolucion"] = datetime.now()
    libro, usuario = libro_por_id(p["libro_id"]), usuario_por_nua(p["nua"])
    libro["disponibles"] += 1
    guardar_libro(libro)
    retraso = dias_retraso(p["fecha_limite"], p["fecha_devolucion"])
    p["multa"] = retraso * MULTA_POR_DIA
    guardar_prestamo(p)
    traza += ["Back-End registra la fecha de devolución de hoy", "Back-End regresa el ejemplar al inventario (disponibles +1)",
              f"Back-End compara el vencimiento ({fmt(p['fecha_limite'])}) con la hora actual → {retraso} día(s) de retraso"]
    mensaje = f"Devolución registrada: «{libro['titulo']}»."
    if retraso:
        usuario["multa"] += p["multa"]
        guardar_usuario(usuario)
        traza.append(f"Back-End calcula la multa: {retraso} día(s) × ${MULTA_POR_DIA} = ${p['multa']} y la suma al usuario")
        mensaje += f" Hubo {retraso} día(s) de retraso, multa generada: ${p['multa']}."
    else:
        traza.append("Back-End: devolución a tiempo, sin multa")
    reserva = next((r for r in todas_reservas() if r["libro_id"] == libro["id"] and r["estado"] == "Activa"), None)
    if reserva:
        reserva["estado"] = "Lista para recoger"
        guardar_reserva(reserva)
        ures = usuario_por_nua(reserva["nua"])
        nombre_res = ures["nombre"] if ures else reserva["nua"]
        traza.append(f"Back-End: había una reserva activa → se marca 'Lista para recoger' para {nombre_res}")
        mensaje += f" El libro ya está apartado para {nombre_res}."
    return respuesta(True, mensaje, traza, prestamo_a_dict(p))


@app.get("/api/reservas")
@requiere_sesion
def listar_reservas():
    c = cuenta_actual()
    reservas = todas_reservas()
    if c["rol"] != "admin":
        reservas = [r for r in reservas if r["nua"] == c.get("nua")]
    libros, usuarios = {l["id"]: l for l in todos_libros()}, {u["nua"]: u for u in todos_usuarios()}
    datos = [{"id": r["id"], "nua": r["nua"], "usuario": usuarios[r["nua"]]["nombre"] if r["nua"] in usuarios else "—",
              "libro": libros[r["libro_id"]]["titulo"] if r["libro_id"] in libros else r.get("libro_titulo", "(libro eliminado)"),
              "fecha": fmt(r["fecha"]), "estado": r["estado"]} for r in reservas]
    return respuesta(True, "Reservas consultadas", ["Back-End lee la tabla de reservas (a los usuarios solo les muestra las suyas)"], datos)


@app.post("/api/reservas")
@requiere_sesion
def crear_reserva():
    d = request.get_json(silent=True) or {}
    try:
        libro_id = int(d.get("libro_id"))
    except (TypeError, ValueError):
        libro_id = None
    traza = ["Usuario elige el libro que quiere apartar", f"Front-End envía POST /api/reservas (libro={libro_id})", "Back-End valida la reserva"]
    nua, error = nua_de_la_solicitud(d, traza)
    if error:
        return error
    usuario, libro = usuario_por_nua(nua), libro_por_id(libro_id)
    if not usuario:
        return respuesta(False, "El NUA no está registrado en el sistema.", traza, codigo=404)
    if not libro:
        return respuesta(False, "Selecciona un libro del catálogo.", traza, codigo=404)
    if libro["disponibles"] > 0:
        traza.append(f"Back-End: aún hay {libro['disponibles']} ejemplar(es) disponible(s) → no hace falta reservar")
        return respuesta(False, "Este libro sí tiene ejemplares disponibles, puedes pedirlo en préstamo directamente.", traza, codigo=409)
    if any(r["nua"] == nua and r["libro_id"] == libro_id and r["estado"] in ("Activa", "Lista para recoger") for r in todas_reservas()):
        return respuesta(False, "Ya tienes una reserva activa de este libro.", traza, codigo=409)
    r = {"id": siguiente_id("reservas"), "nua": nua, "libro_id": libro_id, "libro_titulo": libro["titulo"], "fecha": date.today(), "estado": "Activa"}
    guardar_reserva(r)
    traza += ["Back-End: libro sin ejemplares, usuario válido y sin reserva repetida", "Back-End guarda la reserva en estado 'Activa'",
              "Back-End responde 'ok'; cuando se devuelva el libro, el sistema lo apartará para este usuario"]
    return respuesta(True, f"Reserva creada para «{libro['titulo']}». Se te avisará cuando esté disponible.", traza, r["id"], 201)


@app.get("/api/recomendaciones/<nua>")
@requiere_sesion
def recomendaciones(nua):
    c = cuenta_actual()
    traza = [f"Usuario pide recomendaciones para el NUA {nua}", "Back-End busca al usuario"]
    if c["rol"] != "admin":
        if not c.get("nua"):
            return respuesta(False, "Tu cuenta no está vinculada a un NUA. Pide al administrador que la configure.", traza, codigo=409)
        if nua != c["nua"]:
            traza.append("Back-End: un usuario solo puede ver sus propias recomendaciones → rechaza")
            return respuesta(False, "Solo puedes ver tus propias recomendaciones.", traza, codigo=403)
    u = usuario_por_nua(nua)
    if not u:
        return respuesta(False, "El NUA no está registrado en el sistema.", traza, codigo=404)
    LIBROS = todos_libros()
    por_id = {l["id"]: l for l in LIBROS}
    historial = [p for p in todos_prestamos() if p["nua"] == nua]
    leidos = {p["libro_id"] for p in historial}
    cats = {}
    for p in historial:
        libro = por_id.get(p["libro_id"])
        if libro:   # el libro pudo haberse quitado del catálogo
            cats[libro["categoria"]] = cats.get(libro["categoria"], 0) + 1
    traza.append(f"Back-End revisa su historial: {len(historial)} préstamo(s) en {len(cats)} categoría(s)")
    if cats:
        favoritas = sorted(cats, key=cats.get, reverse=True)
        sugeridos = [l for l in LIBROS if l["categoria"] in favoritas and l["id"] not in leidos]
        sugeridos.sort(key=lambda l: (favoritas.index(l["categoria"]), -l["disponibles"]))
        motivo = "Por tus categorías más consultadas: " + ", ".join(favoritas)
        traza.append("Back-End busca libros de esas categorías que el usuario aún no ha pedido")
        if len(sugeridos) < 4:
            otros = sorted([l for l in LIBROS if l["id"] not in leidos and l not in sugeridos], key=lambda l: -l["disponibles"])
            sugeridos += otros[:4 - len(sugeridos)]
            traza.append("Back-End completa la lista con otros libros que tienen más ejemplares disponibles")
    else:
        sugeridos = sorted([l for l in LIBROS], key=lambda l: -l["disponibles"])
        motivo = "Aún no tienes historial, estos son libros con buena disponibilidad"
        traza.append("Back-End: sin historial → recomienda libros con más ejemplares disponibles")
    datos = {"motivo": motivo, "libros": sugeridos[:4]}
    return respuesta(True, f"{len(datos['libros'])} recomendación(es) generada(s)", traza + ["Back-End regresa la lista al Front-End"], datos)


if __name__ == "__main__":
    app.run(debug=True, port=5000)
