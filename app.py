"""Aplicación Streamlit para el juego familiar de Amigo Navideño."""

from __future__ import annotations

import streamlit as st

from sorteo_cron import ejecutar_flujo_sorteo
from src.config import cargar_config
from src.storage import DuplicateEmailError, StorageError, crear_storage

st.set_page_config(
    page_title="Amigo Navideño Familiar",
    page_icon="🎄",
    layout="centered",
)

config = cargar_config()
storage = crear_storage(config)

st.title("🎄 Amigo Navideño en Familia")
st.caption(
    f"Fecha máxima de registro: **7 de diciembre ({config.fecha_limite.strftime('%d/%m/%Y %H:%M')} hora Colombia — Día de las Velitas)**"
)

if not config.usa_supabase:
    st.warning(
        "Modo local de prueba (SQLite). Para que los registros sean permanentes en Streamlit Cloud, "
        "configura `SUPABASE_URL` y `SUPABASE_KEY` en Secrets."
    )

ahora = config.ahora()
abierto = config.registro_abierto(ahora)
sorteo_listo, ejecutado_en = storage.sorteo_ejecutado()

# Indicador de estado y cuenta regresiva
if sorteo_listo:
    st.success(
        "🎁 ¡El sorteo ya fue realizado! Revisa tu correo electrónico (y la carpeta de spam) para ver quién es tu Amigo Navideño."
    )
elif abierto:
    restante = config.fecha_limite - ahora
    dias = restante.days
    horas = restante.seconds // 3600
    minutos = (restante.seconds % 3600) // 60
    st.info(
        f"🕯️ Registro abierto — Faltan **{dias} días, {horas} h y {minutos} min** para el cierre del Día de las Velitas."
    )
else:
    st.info(
        "🕯️ El registro cerró el Día de las Velitas. El sorteo automático está programado para ejecutarse y enviar los correos muy pronto."
    )

st.subheader("📝 Regístrate para participar")

if abierto and not sorteo_listo:
    with st.form("form_registro", clear_on_submit=True):
        nombre = st.text_input("Nombre completo", placeholder="Ej. María Fernanda Gómez")
        email = st.text_input("Correo electrónico", placeholder="Ej. maria@correo.com")
        enviado = st.form_submit_button("Registrarme en el sorteo 🎄", type="primary", use_container_width=True)

    if enviado:
        try:
            nuevo = storage.registrar_participante(nombre, email)
            st.success(
                f"¡Listo, **{nuevo['nombre']}**! Quedaste registrado(a). "
                "Después del Día de las Velitas recibirás por correo el nombre de tu Amigo Navideño."
            )
            st.balloons()
        except ValueError as err:
            st.error(str(err))
        except DuplicateEmailError:
            st.warning("Ese correo electrónico ya estaba registrado. ¡Ya estás participando!")
        except StorageError as err:
            st.error(f"No se pudo guardar el registro: {err}")
else:
    st.write("El formulario de registro ya se encuentra cerrado.")

# Lista de familiares inscritos (solo nombres para proteger correos y privacidad)
st.subheader("👨‍👩‍👧‍👦 Familiares registrados")
try:
    participantes = storage.listar_participantes()
    if not participantes:
        st.write("Aún no hay familiares registrados. ¡Sé el primero!")
    else:
        st.write(f"Total registrados: **{len(participantes)}**")
        cols = st.columns(2)
        for idx, p in enumerate(participantes):
            cols[idx % 2].markdown(f"- 🎁 {p['nombre']}")
except StorageError as err:
    st.error(f"No se pudo consultar la lista de participantes: {err}")

# Panel discreto de administración (nunca muestra los emparejamientos para no dañar la sorpresa)
if config.admin_password:
    with st.sidebar:
        st.header("⚙️ Administración")
        clave = st.text_input("Clave de administrador", type="password")
        if clave and clave == config.admin_password:
            st.success("Acceso concedido")
            st.write(f"Almacenamiento: **{'Supabase' if config.usa_supabase else 'SQLite local'}**")
            st.write(f"SMTP configurado: **{'Sí' if config.smtp_configurado else 'No'}**")
            st.write(f"Sorteo ejecutado: **{'Sí' if sorteo_listo else 'No'}**")

            if sorteo_listo:
                asignaciones = storage.listar_asignaciones_detalladas()
                enviados = sum(1 for a in asignaciones if a["correo_enviado"])
                st.write(f"Correos enviados: **{enviados}/{len(asignaciones)}**")
                if enviados < len(asignaciones):
                    if st.button("Reenviar correos pendientes"):
                        res = ejecutar_flujo_sorteo(config, storage, force=True)
                        st.write(res)
            else:
                if st.button("Ejecutar sorteo ahora (manual)", type="primary"):
                    res = ejecutar_flujo_sorteo(config, storage, force=True)
                    st.write(res)
        elif clave:
            st.error("Clave incorrecta")
