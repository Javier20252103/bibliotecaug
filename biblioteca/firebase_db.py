"""Conexión a Firebase (Firestore) del proyecto biblioteca-escolar-c05bd."""
import os

import firebase_admin
from firebase_admin import credentials, firestore

PROJECT_ID = "biblioteca-escolar-c05bd"
# Ruta a la llave de cuenta de servicio (JSON). Se puede cambiar con la variable de entorno.
RUTA_LLAVE = os.environ.get("FIREBASE_CREDENTIALS", os.path.join(os.path.dirname(__file__), "serviceAccountKey.json"))

if not firebase_admin._apps:
    if not os.path.exists(RUTA_LLAVE):
        raise SystemExit(
            f"No se encontró la llave de Firebase en '{RUTA_LLAVE}'.\n"
            "Descárgala en Firebase Console → Configuración del proyecto → Cuentas de servicio → "
            "'Generar nueva clave privada' y guárdala como serviceAccountKey.json junto a app.py."
        )
    firebase_admin.initialize_app(credentials.Certificate(RUTA_LLAVE), {"projectId": PROJECT_ID})

db = firestore.client()
