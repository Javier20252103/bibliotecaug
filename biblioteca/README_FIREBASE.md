# Conexión a Firebase (proyecto `biblioteca-escolar-c05bd`)

1. Firebase Console → **Compilación → Firestore Database → Crear base de datos**.
2. Firebase Console → ⚙ **Configuración del proyecto → Cuentas de servicio → Generar nueva clave privada**. Guarda el JSON como `serviceAccountKey.json` junto a `app.py` (ya está en `.gitignore`; no lo subas a GitHub ni lo compartas en un zip).
3. Instalar y cargar los datos iniciales (una sola vez):
   ```
   pip install -r requirements.txt
   python seed.py
   ```
   Si Firestore ya tenía datos y no quieres borrarlos, solo crea las cuentas de acceso:
   ```
   python crear_cuentas.py
   ```
4. Ejecutar: `python app.py` → http://127.0.0.1:5000

Colecciones: `libros`, `usuarios`, `prestamos`, `reservas`, `cuentas`.

## Roles e inicio de sesión

| Rol | Correo de demostración | Qué puede hacer |
|---|---|---|
| Administrador | `admin01@ugto.mx` | Todo: ver todas las pestañas, agregar/editar/quitar libros, registrar usuarios, asignar roles y contraseñas, registrar devoluciones y cobrar multas. |
| Usuario | `usuario01@ugto.mx` | Ver el catálogo y los libros disponibles, pedir libros en préstamo, ver sus propios préstamos y reservas, apartar libros y ver sus recomendaciones. |

Las contraseñas de demostración las define `crear_cuentas.py` y se guardan cifradas (hash) en la colección `cuentas`. Cámbialas desde **Usuarios → Editar acceso**.

Los permisos se validan en el Back-End (no solo se ocultan botones): un usuario no puede llamar a las rutas de administrador ni pedir libros a nombre de otro NUA.

Recomendado: en Firebase Console → Firestore → **Reglas**, deja `allow read, write: if false;` para que nadie pueda leer `cuentas` desde un cliente; el servidor entra con la cuenta de servicio y no depende de las reglas.

Variable opcional `SECRET_KEY`: firma las sesiones. Si no la defines, se genera sola en `.secret_key`.
