"""Carga los datos iniciales en Firestore. Ejecutar una sola vez:  python seed.py
(usa --forzar para borrar y volver a cargar todo)"""
import sys
from datetime import datetime, timedelta

from firebase_db import db

hoy = datetime.now()

LIBROS = [
    {"id": 1,  "titulo": "Introducción a los algoritmos", "autor": "Thomas H. Cormen", "categoria": "Computación", "anio": 2009, "total": 3, "disponibles": 3},
    {"id": 2,  "titulo": "Fundamentos de bases de datos", "autor": "Abraham Silberschatz", "categoria": "Bases de datos", "anio": 2014, "total": 2, "disponibles": 2},
    {"id": 3,  "titulo": "Ingeniería del software", "autor": "Ian Sommerville", "categoria": "Ingeniería de software", "anio": 2011, "total": 1, "disponibles": 0},
    {"id": 4,  "titulo": "Sistemas de información gerencial", "autor": "Kenneth C. Laudon", "categoria": "Sistemas de información", "anio": 2016, "total": 2, "disponibles": 2},
    {"id": 5,  "titulo": "Redes de computadoras", "autor": "Andrew S. Tanenbaum", "categoria": "Redes", "anio": 2012, "total": 2, "disponibles": 1},
    {"id": 6,  "titulo": "Sistemas operativos modernos", "autor": "Andrew S. Tanenbaum", "categoria": "Sistemas operativos", "anio": 2009, "total": 2, "disponibles": 2},
    {"id": 7,  "titulo": "Cálculo de una variable", "autor": "James Stewart", "categoria": "Matemáticas", "anio": 2018, "total": 4, "disponibles": 4},
    {"id": 8,  "titulo": "Probabilidad y estadística para ingeniería y ciencias", "autor": "Ronald E. Walpole", "categoria": "Matemáticas", "anio": 2012, "total": 3, "disponibles": 3},
    {"id": 9,  "titulo": "Matemáticas discretas", "autor": "Richard Johnsonbaugh", "categoria": "Matemáticas", "anio": 2005, "total": 2, "disponibles": 2},
    {"id": 10, "titulo": "Gráficos por computadora con OpenGL", "autor": "Donald Hearn", "categoria": "Computación gráfica", "anio": 2006, "total": 2, "disponibles": 2},
    {"id": 11, "titulo": "Inteligencia artificial: un enfoque moderno", "autor": "Stuart Russell", "categoria": "Inteligencia artificial", "anio": 2009, "total": 2, "disponibles": 2},
    {"id": 12, "titulo": "Análisis y diseño de sistemas", "autor": "Kenneth E. Kendall", "categoria": "Sistemas de información", "anio": 2011, "total": 2, "disponibles": 2},
]

USUARIOS = [
    {"nua": "412345", "nombre": "Ana Sofía Ramírez Torres", "correo": "as.ramirez@ugto.mx", "tipo": "Estudiante", "multa": 0},
    {"nua": "398765", "nombre": "Luis Fernando Mendoza Cruz", "correo": "lf.mendoza@ugto.mx", "tipo": "Estudiante", "multa": 0},
    {"nua": "405511", "nombre": "María Fernanda Ortega León", "correo": "mf.ortega@ugto.mx", "tipo": "Estudiante", "multa": 0},
    {"nua": "300210", "nombre": "Dr. Carlos Alberto Villalobos", "correo": "ca.villalobos@ugto.mx", "tipo": "Docente", "multa": 0},
]

PRESTAMOS = [
    # préstamo vencido a propósito para poder demostrar el cálculo de la multa
    {"id": 1, "nua": "412345", "libro_id": 3, "fecha_prestamo": hoy - timedelta(days=12), "fecha_limite": hoy - timedelta(days=5), "fecha_devolucion": None, "multa": 0},
    {"id": 2, "nua": "398765", "libro_id": 1, "fecha_prestamo": hoy - timedelta(days=2), "fecha_limite": hoy + timedelta(days=5), "fecha_devolucion": None, "multa": 0},
    {"id": 3, "nua": "398765", "libro_id": 5, "fecha_prestamo": hoy - timedelta(days=1), "fecha_limite": hoy + timedelta(days=6), "fecha_devolucion": None, "multa": 0},
]
# historial viejo (ya devuelto) para que el módulo de recomendaciones tenga con qué trabajar
PRESTAMOS += [
    {"id": 4, "nua": "412345", "libro_id": 4, "fecha_prestamo": hoy - timedelta(days=40), "fecha_limite": hoy - timedelta(days=33), "fecha_devolucion": hoy - timedelta(days=34), "multa": 0},
    {"id": 5, "nua": "412345", "libro_id": 2, "fecha_prestamo": hoy - timedelta(days=60), "fecha_limite": hoy - timedelta(days=53), "fecha_devolucion": hoy - timedelta(days=55), "multa": 0},
    {"id": 6, "nua": "405511", "libro_id": 7, "fecha_prestamo": hoy - timedelta(days=30), "fecha_limite": hoy - timedelta(days=23), "fecha_devolucion": hoy - timedelta(days=25), "multa": 0},
]
RESERVAS = []


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def subir(coleccion, filas, clave):
    for f in filas:
        f = {k: _iso(v) for k, v in f.items()}
        db.collection(coleccion).document(str(f[clave])).set(f)
    print(f"  {coleccion}: {len(filas)} documento(s)")


if __name__ == "__main__":
    ya_hay = any(True for _ in db.collection("libros").limit(1).stream())
    if ya_hay and "--forzar" not in sys.argv:
        raise SystemExit("Firestore ya tiene datos. Usa 'python seed.py --forzar' para reemplazarlos.")
    if "--forzar" in sys.argv:
        for c in ("libros", "usuarios", "prestamos", "reservas", "cuentas"):
            for d in db.collection(c).stream():
                d.reference.delete()
    print("Cargando datos en Firestore...")
    subir("libros", LIBROS, "id")
    subir("usuarios", USUARIOS, "nua")
    subir("prestamos", PRESTAMOS, "id")
    from crear_cuentas import crear_cuentas_demo
    crear_cuentas_demo(reset=True)
    print("Listo.")
