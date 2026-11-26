"""Crea las cuentas de acceso de demostración SIN borrar nada de lo que ya hay en Firestore.

    python crear_cuentas.py            # crea las que falten
    python crear_cuentas.py --reset    # además restablece contraseña y rol de las de demostración

Las contraseñas se guardan cifradas (hash); en Firestore nunca queda el texto original.
Estas contraseñas son solo de demostración: cámbialas desde el panel de administrador antes de usarlo en serio."""
import sys

from werkzeug.security import generate_password_hash

from firebase_db import db

CUENTAS_DEMO = [
    {"correo": "admin01@ugto.mx", "password": "admin123", "rol": "admin", "nombre": "Administrador", "nua": None},
    {"correo": "usuario01@ugto.mx", "password": "usuario123", "rol": "usuario", "nombre": "Usuario de prueba", "nua": "100001"},
]


def crear_cuentas_demo(reset=False):
    for c in CUENTAS_DEMO:
        ref = db.collection("cuentas").document(c["correo"])
        if ref.get().exists and not reset:
            print(f"  {c['correo']}: ya existe (usa --reset para restablecerla)")
            continue
        ref.set({"correo": c["correo"], "password_hash": generate_password_hash(c["password"]),
                 "rol": c["rol"], "nombre": c["nombre"], "nua": c["nua"]})
        if c["nua"] and not db.collection("usuarios").document(c["nua"]).get().exists:
            db.collection("usuarios").document(c["nua"]).set(
                {"nua": c["nua"], "nombre": c["nombre"], "correo": c["correo"], "tipo": "Estudiante", "multa": 0})
        print(f"  {c['correo']}: listo (rol {c['rol']})")


if __name__ == "__main__":
    print("Creando cuentas de acceso...")
    crear_cuentas_demo(reset="--reset" in sys.argv)
