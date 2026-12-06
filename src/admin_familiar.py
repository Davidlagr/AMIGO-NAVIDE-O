"""Módulo Administrador Familiar: configura fechas, reglas y gestiona inscritos sin revelar parejas."""

from __future__ import annotations

from datetime import datetime

import streamlit as st

from sorteo_cron import ejecutar_flujo_sorteo
from src.config import AppConfig
from src.mailer import enviar_correos_pendientes
from src.storage import BaseStorage, DuplicateEmailError, StorageError


def reenviar_solo_participante(
    config: AppConfig,
    storage: BaseStorage,
    participante_id: int,
    nuevo_email: str,
) -> dict:
    """Actualiza el correo de un participante y le reenvía únicamente su asignación actual.

    No modifica ni repite el sorteo ni envía correos a los demás participantes.
    """
    actualizado = storage.actualizar_email_participante(
        participante_id,
        nuevo_email,
        marcar_envio_pendiente=True,
    )
    asignaciones = [
        a
        for a in storage.listar_asignaciones_detalladas()
        if a["giver"]["id"] == participante_id
    ]
    if not asignaciones:
        raise StorageError(
            "No se encontró una asignación guardada para este participante."
        )

    resumen = enviar_correos_pendientes(
        config=config,
        asignaciones=asignaciones,
        marcar_enviado_cb=storage.marcar_correo_enviado,
    )
    return {"participante": actualizado, **resumen}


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
        "en la pantalla principal, la fecha máxima de inscripción, la fecha/hora del sorteo automático "
        "y corregir o eliminar registros de familiares inscritos. Las parejas nunca se muestran aquí."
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

    feedback = st.session_state.pop("admin_feedback", None)
    if feedback:
        tipo, texto = feedback
        if tipo == "success":
            st.success(texto)
        elif tipo == "warning":
            st.warning(texto)
        else:
            st.error(texto)

    if not juego.get("esquema_actualizado", True):
        st.warning(
            "Tu base de datos en Supabase aún no tiene las columnas nuevas (`reglas_juego` / `gustos`). "
            "Ejecuta el archivo actualizado `supabase_schema.sql` en Supabase → SQL Editor para guardar cambios."
        )

    # 1. Gestión de familiares inscritos: corregir correo y reenviar sin repetir el sorteo
    st.markdown("#### ✏️ Gestionar familiares inscritos")
    if not participantes:
        st.caption("Aún no hay familiares registrados.")
    else:
        opciones = {
            f"{p['nombre']} ({p['email']})": p for p in participantes
        }
        etiqueta_sel = st.selectbox(
            "Selecciona el familiar",
            options=list(opciones.keys()),
        )
        participante_sel = opciones[etiqueta_sel]

        with st.form("form_corregir_correo"):
            nuevo_email = st.text_input(
                "Correo electrónico",
                value=participante_sel["email"],
                placeholder="nuevo@correo.com",
            )
            if juego["ejecutado"]:
                st.caption(
                    "El sorteo ya fue realizado: al pulsar el botón se actualizará el correo y se "
                    "reenviará únicamente a esta persona su mismo Amigo Navideño, sin volver a sortear."
                )
                etiqueta_boton = "Actualizar correo y reenviar su Amigo Navideño ahora ✉️"
            else:
                etiqueta_boton = "Actualizar correo"

            guardar_correo = st.form_submit_button(
                etiqueta_boton, type="primary", use_container_width=True
            )

        if guardar_correo:
            try:
                if juego["ejecutado"]:
                    res = reenviar_solo_participante(
                        config, storage, participante_sel["id"], nuevo_email
                    )
                    act = res["participante"]
                    if res.get("enviados", 0) == 1:
                        st.session_state["admin_feedback"] = (
                            "success",
                            f"¡Listo! Se actualizó el correo de **{act['nombre']}** a `{act['email']}` "
                            "y se le reenvió su Amigo Navideño sin modificar el sorteo.",
                        )
                    else:
                        st.session_state["admin_feedback"] = (
                            "warning",
                            f"El correo de **{act['nombre']}** se actualizó a `{act['email']}`, "
                            "pero no se pudo confirmar el envío. Puedes reintentar desde este botón.",
                        )
                else:
                    act = storage.actualizar_email_participante(
                        participante_sel["id"],
                        nuevo_email,
                        marcar_envio_pendiente=False,
                    )
                    st.session_state["admin_feedback"] = (
                        "success",
                        f"Correo de **{act['nombre']}** actualizado a `{act['email']}`.",
                    )
                st.rerun()
            except (ValueError, DuplicateEmailError, StorageError, RuntimeError) as err:
                st.error(str(err))

        with st.expander("🗑️ Eliminar este registro"):
            if juego["ejecutado"]:
                st.info(
                    "El sorteo ya fue ejecutado. Para evitar romper las parejas asignadas, "
                    "no se puede borrar un participante individual; si necesitas volver a sortear, "
                    "usa **Reiniciar juego** más abajo."
                )
            else:
                confirmar_borrado = st.checkbox(
                    f"Confirmo que quiero eliminar el registro de {participante_sel['nombre']} ({participante_sel['email']})",
                    key=f"confirm_del_{participante_sel['id']}",
                )
                if st.button(
                    "Eliminar registro seleccionado",
                    disabled=not confirmar_borrado,
                    key=f"btn_del_{participante_sel['id']}",
                ):
                    try:
                        storage.eliminar_participante(participante_sel["id"])
                        st.session_state["admin_feedback"] = (
                            "success",
                            f"Registro de **{participante_sel['nombre']}** eliminado. Ya puede volver a inscribirse.",
                        )
                        st.rerun()
                    except StorageError as err:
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
                    st.session_state["admin_feedback"] = (
                        "success",
                        f"Reenvío completado: {res.get('enviados', 0)} enviado(s), "
                        f"{res.get('errores', 0)} error(es).",
                    )
                    st.rerun()
                except Exception as err:
                    st.error(f"Error al reenviar correos: {err}")
    else:
        if st.button("Ejecutar sorteo ahora (manual)", type="primary"):
            try:
                res = ejecutar_flujo_sorteo(config, storage, force=True)
                if res.get("estado") == "insuficientes_participantes":
                    st.warning(res["mensaje"])
                else:
                    st.session_state["admin_feedback"] = (
                        "success",
                        f"Sorteo realizado: {res.get('enviados', 0)} correo(s) enviado(s), "
                        f"{res.get('errores', 0)} error(es).",
                    )
                    st.rerun()
            except Exception as err:
                st.error(f"No se pudo completar el sorteo: {err}")

    # 3. Configuración de fechas y reglas del juego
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
            st.session_state["admin_feedback"] = (
                "success",
                "Configuración y reglas guardadas correctamente.",
            )
            st.rerun()
        except (ValueError, StorageError) as err:
            st.error(str(err))

    # 4. Reinicio seguro para nuevas ediciones o después de pruebas
    with st.expander("🔄 Reiniciar juego (para pruebas o próxima Navidad)"):
        st.warning(
            "Esta acción borra todos los participantes y asignaciones actuales para empezar un juego nuevo."
        )
        confirmar = st.checkbox("Confirmo que quiero borrar los registros y reiniciar el sorteo")
        if st.button("Reiniciar juego completo", disabled=not confirmar):
            try:
                storage.reiniciar_juego()
                st.session_state["admin_feedback"] = (
                    "success",
                    "El juego fue reiniciado correctamente.",
                )
                st.rerun()
            except StorageError as err:
                st.error(str(err))