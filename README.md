# 🎄 Amigo Navideño Familiar (Streamlit + Supabase + GitHub Actions)

Aplicación web en **Streamlit** para organizar el juego de Amigo Navideño en familia, con:

- **Registro simple**: solicita únicamente **Nombre** y **Correo electrónico** (sin duplicados).
- **Cierre automático el Día de las Velitas**: `7 de diciembre de 2026 a las 23:59 (hora Colombia)`.
- **Persistencia permanente**: usa **Supabase (PostgreSQL)** para que ningún registro se pierda cuando Streamlit Cloud se reinicie o entre en reposo.
- **Sorteo automático y correo individual**: **GitHub Actions** ejecuta `sorteo_cron.py` automáticamente el **8 de diciembre**, garantiza que nadie quede consigo mismo ni reciba el amigo de otra persona, y envía por correo a cada participante únicamente su resultado.

---

## Arquitectura

1. **Streamlit Community Cloud (`app.py`)**: interfaz de registro y lista de familiares inscritos (solo nombres, sin exponer correos ni resultados).
2. **Supabase (`supabase_schema.sql`)**: base de datos PostgreSQL gratuita con persistencia permanente y Row Level Security activado.
3. **GitHub Actions (`.github/workflows/sorteo_automatico.yml`)**: ejecuta el sorteo automático el 8 de diciembre (`00:15` y respaldo idempotente a las `08:15` hora Colombia).
4. **SMTP (Gmail App Password)**: envía a cada participante un correo privado con su Amigo Navideño.

---

## Guía de despliegue paso a paso (100% gratis)

### 1. Crear la base de datos en Supabase
1. Crea un proyecto gratuito en [Supabase](https://supabase.com/).
2. Abre **SQL Editor -> New query**, pega el contenido de `supabase_schema.sql` y haz clic en **Run**.
3. Ve a **Project Settings -> API** y copia:
   - **Project URL** (`SUPABASE_URL`)
   - **service_role secret** (`SUPABASE_KEY`)

### 2. Configurar correo saliente (Gmail)
1. Activa la verificación en 2 pasos en tu cuenta de Gmail.
2. Genera una **Contraseña de aplicación** (16 caracteres) en la seguridad de tu cuenta Google.
3. Usarás `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER=tu.correo@gmail.com` y `SMTP_PASSWORD=<tu-clave-de-16-caracteres>`.

### 3. Subir el código a GitHub y activar el sorteo automático
1. Crea un repositorio en GitHub (puede ser privado o público) y sube todos los archivos de esta carpeta.
2. En GitHub, ve a **Settings -> Secrets and variables -> Actions -> New repository secret** y agrega:
   - `SUPABASE_URL`
   - `SUPABASE_KEY`
   - `SMTP_HOST` (`smtp.gmail.com`)
   - `SMTP_PORT` (`587`)
   - `SMTP_USER`
   - `SMTP_PASSWORD`
   - `SMTP_FROM_NAME` (`Amigo Navideño Familiar`)
   - `FECHA_LIMITE_ISO` (`2026-12-07T23:59:59-05:00`)
3. En la pestaña **Actions**, verifica que el workflow **Sorteo Automático Amigo Navideño** esté habilitado. Puedes probarlo antes del 7 de diciembre usando **Run workflow** con `dry_run=true`.

### 4. Desplegar la app en Streamlit Community Cloud
1. Entra a [Streamlit Community Cloud](https://share.streamlit.io/), conecta tu repositorio de GitHub y selecciona `app.py`.
2. En **Advanced settings -> Secrets**, pega la configuración basada en `.streamlit/secrets.toml.example` con tus valores reales.
3. ¡Despliega y comparte el enlace con tu familia!

---

## Prueba local rápida (sin configurar Supabase)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

En modo local sin `SUPABASE_URL`, la aplicación crea automáticamente una base de datos SQLite en `data/amigo_navideno.db` para que puedas probar el formulario y el sorteo.

## Pruebas unitarias

```bash
python3 -m unittest discover -s tests -v
```
