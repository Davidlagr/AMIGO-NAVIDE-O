"""Aplicación Streamlit para el juego familiar de Amigo Navideño."""

from __future__ import annotations

import streamlit as st

from src.admin_familiar import render_admin_familiar
from src.config import cargar_config
from src.storage import DuplicateEmailError, StorageError, crear_storage

st.set_page_config(
    page_title="Amigo Navideño Familiar",
    page_icon="🎄",
    layout="centered",
)

config = cargar_config()
storage = crear_storage(config)
juego = storage.obtener_config_juego(config)

fecha_limite = juego["fecha_limite_registro"]
fecha_sorteo = juego["fecha_sorteo"]
sorteo_listo = juego["ejecutado"]
ahora = config.ahora()
abierto = ahora <= fecha_limite and not sorteo_listo

st.title(f"🎄 {juego['nombre_evento']}")
st.caption(
    f"Cierre de registro: **{fecha_limite.strftime('%d/%m/%Y %H:%M')}** · "
    f"Sorteo automático: **{fecha_sorteo.strftime('%d/%m/%Y %H:%M')}** (hora Colombia)"
)

if not config.usa_supabase:
    st.warning(
        "Modo local de prueba (SQLite). Para que los registros sean permanentes en Streamlit Cloud, "
        "configura `SUPABASE_URL` y `SUPABASE_KEY` en Secrets."
    )

try:
    participantes = storage.listar_participantes()
except StorageError as err:
    participantes = []
    st.error(f"No se pudo consultar la lista de participantes: {err}")

tab_registro, tab_admin = st.tabs(["🎁 Registro", "⚙️ Administrador Familiar"])

with tab_registro:
    if sorteo_listo:
        st.success(
            "🎁 ¡El sorteo ya fue realizado! Revisa tu correo electrónico (y la carpeta de spam) "
            "para ver quién es tu Amigo Navideño."
        )
    elif abierto:
        restante = fecha_limite - ahora
        dias = restante.days
        horas = restante.seconds // 3600
        minutos = (restante.seconds % 3600) // 60
        st.info(
            f"🕯️ Registro abierto — Faltan **{dias} días, {horas} h y {minutos} min** para el cierre."
        )
    else:
        st.info(
            f"🕯️ El registro ya cerró. El sorteo automático está programado para el "
            f"**{fecha_sorteo.strftime('%d/%m/%Y a las %H:%M')} (hora Colombia)**."
        )

    st.subheader("📝 Regístrate para participar")

    if abierto:
        with st.form("form_registro", clear_on_submit=True):
            nombre = st.text_input("Nombre completo", placeholder="Ej. María Fernanda Gómez")
            email = st.text_input("Correo electrónico", placeholder="Ej. maria@correo.com")
            enviado = st.form_submit_button(
                "Registrarme en el sorteo 🎄",
                type="primary",
                use_container_width=True,
            )

        if enviado:
            try:
                nuevo = storage.registrar_participante(nombre, email)
                st.success(
                    f"¡Listo, **{nuevo['nombre']}**! Quedaste registrado(a). "
                    "Cuando se realice el sorteo recibirás por correo el nombre de tu Amigo Navideño."
                )
                st.balloons()
                participantes = storage.listar_participantes()
            except ValueError as err:
                st.error(str(err))
            except DuplicateEmailError:
                st.warning("Ese correo electrónico ya estaba registrado. ¡Ya estás participando!")
            except StorageError as err:
                st.error(f"No se pudo guardar el registro: {err}")
    else:
        st.write("El formulario de registro ya se encuentra cerrado.")

    st.subheader("👨‍👩‍👧‍👦 Familiares registrados")
    if not participantes:
        st.write("Aún no hay familiares registrados. ¡Sé el primero!")
    else:
        st.write(f"Total registrados: **{len(participantes)}**")
        cols = st.columns(2)
        for idx, p in enumerate(participantes):
            cols[idx % 2].markdown(f"- 🎁 {p['nombre']}")

with tab_admin:
    render_admin_familiar(config, storage, juego, participantes)
