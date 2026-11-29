"""Módulo Administrador Familiar: configura fechas y reglas sin revelar parejas."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from sorteo_cron import ejecutar_flujo_sorteo
from src.config import AppConfig
from src.storage import BaseStorage, StorageError


def render_admin_familiar(
    config: AppConfig,
    storage: BaseStorage,
    juego: dict,
    participantes: list[dict],
) -> None:
    """Renderiza el panel protegido para el organizador familiar del juego."""
    st.subheader("👨‍👩‍👧‍👦 Módulo Administrador Familiar")
    st.caption(
        "Desde aquí el organizador puede configurar el nombre del juego, las reglas visibles "
        "en la pantalla principal, la fecha máxima de inscripción y la fecha/hora del sorteo automático. "
        "Las parejas nunca se muestran aquí para mantener la sorpresa."
    )

    if not config.admin_password:
        st.warning(
            "Configura `ADMIN_PASSWORD` en Secrets de Streamlit Cloud para habilitar este módulo."
        )
        return

    if not st.session_state.get("admin_autenticado", False):
        with st.form("form_login_admin"):
            clave = st.text_input("Clave de administrador", type="password")
            ingresar = st.form_submit_button("Ingresar", type="primary")
        if ingresar:
            if clave == config.admin_password:
                st.session_state["admin_autenticado"] = True
                st.rerun()
            else:
                st.error("Clave incorrecta. Revisa el valor de `ADMIN_PASSWORD` en Secrets.")
        return

    col_salir_1, col_salir_2 = st.columns([4, 1])
    with col_salir_1:
        st.success("Sesión de Administrador Familiar activa")
    with col_salir_2:
        if st.button("Cerrar sesión", use_container_width=True):
            st.session_state["admin_autenticado"] = False
            st.rerun()

    if not juego.get("esquema_actualizado", True):
        st.warning(
            "Tu base de datos en Supabase aún no tiene las columnas nuevas (`reglas_juego` / `gustos`). "
            "Ejecuta el archivo actualizado `supabase_schema.sql` en Supabase → SQL Editor para guardar cambios."
        )

    # 1. Configuración de fechas y reglas del juego
    st.markdown("#### 📅 Fechas y reglas del juego (hora Colombia)")
    fecha_reg_actual: datetime = juego["fecha_limite_registro"]
    fecha_sorteo_actual: datetime = juego["fecha_sorteo"]

    with st.form("form_fechas_juego"):
        nombre_evento = st.text_input(
            "Título del juego",
            value=juego["nombre_evento"],
            placeholder="Amigo Navideño en Familia",
        )

        col1, col2 = st.columns(2)
        with col1:
            reg_date = st.date_input(
                "Fecha máxima de inscripción",
                value=fecha_reg_actual.date(),
            )
            reg_time = st.time_input(
                "Hora límite de inscripción",
                value=fecha_reg_actual.time().replace(second=0, microsecond=0),
                step=900,
            )
        with col2:
            sorteo_date = st.date_input(
                "Fecha del sorteo automático",
                value=fecha_sorteo_actual.date(),
            )
            sorteo_time = st.time_input(
                "Hora del sorteo automático",
                value=fecha_sorteo_actual.time().replace(second=0, microsecond=0),
                step=900,
            )

        reglas_juego = st.text_area(
            "Reglas del juego (visibles en la pantalla principal)",
            value=juego["reglas_juego"],
            height=170,
            help="Puedes usar viñetas con `- ` y negrillas con `**texto**`.",
        )

        guardar = st.form_submit_button(
            "Guardar configuración y reglas",
            type="primary",
            use_container_width=True,
        )

    if guardar:
        nueva_limite = datetime.combine(reg_date, reg_time, tzinfo=config.zona_horaria)
        nueva_sorteo = datetime.combine(sorteo_date, sorteo_time, tzinfo=config.zona_horaria)
        try:
            storage.actualizar_config_juego(
                nombre_evento=nombre_evento,
                fecha_limite_registro=nueva_limite,
                fecha_sorteo=nueva_sorteo,
                reglas_juego=reglas_juego,
            )
            st.success(
                "Configuración y reglas guardadas correctamente."
            )
            st.rerun()
        except (ValueError, StorageError) as err:
            st.error(str(err))

    # 2. Estado operativo y acciones del sorteo
    st.markdown("#### 📊 Estado del juego")
    m1, m2, m3 = st.columns(3)
    m1.metric("Registrados", len(participantes))
    m2.metric("Base de datos", "Supabase" if config.usa_supabase else "SQLite local")
    m3.metric(
        "Correo",
        "Brevo API" if config.usa_brevo else ("SMTP" if config.smtp_configurado else "Pendiente"),
    )

    if juego["ejecutado"]:
        asignaciones = storage.listar_asignaciones_detalladas()
        enviados = sum(1 for a in asignaciones if a["correo_enviado"])
        st.info(
            f"Sorteo ejecutado. Correos enviados: **{enviados} de {len(asignaciones)}**."
        )
        if enviados < len(asignaciones):
            if st.button("Reenviar correos pendientes", type="primary"):
                try:
                    res = ejecutar_flujo_sorteo(config, storage, force=True)
                    st.success(
                        f"Reenvío completado: {res.get('enviados', 0)} enviado(s), "
                        f"{res.get('errores', 0)} error(es)."
                    )
                except Exception as err:
                    st.error(f"Error al reenviar correos: {err}")
    else:
        if st.button("Ejecutar sorteo ahora (manual)", type="primary"):
            try:
                res = ejecutar_flujo_sorteo(config, storage, force=True)
                if res.get("estado") == "insuficientes_participantes":
                    st.warning(res["mensaje"])
                else:
                    st.success(
                        f"Sorteo realizado: {res.get('enviados', 0)} correo(s) enviado(s), "
                        f"{res.get('errores', 0)} error(es)."
                    )
                    st.rerun()
            except Exception as err:
                st.error(f"No se pudo completar el sorteo: {err}")

    # 3. Reinicio seguro para nuevas ediciones o después de pruebas
    with st.expander("🔄 Reiniciar juego (para pruebas o próxima Navidad)"):
        st.warning(
            "Esta acción borra todos los participantes y asignaciones actuales para empezar un juego nuevo."
        )
        confirmar = st.checkbox("Confirmo que quiero borrar los registros y reiniciar el sorteo")
        if st.button("Reiniciar juego completo", disabled=not confirmar):
            try:
                storage.reiniciar_juego()
                st.success("El juego fue reiniciado correctamente.")
                st.rerun()
            except StorageError as err:
                st.error(str(err))
