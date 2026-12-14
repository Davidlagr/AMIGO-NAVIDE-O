"""Módulo de sugerencias de regalos posteriores al sorteo (envío secreto al Amigo Navideño)."""

from __future__ import annotations

import streamlit as st

from src.config import AppConfig
from src.mailer import enviar_sugerencia_regalo
from src.storage import BaseStorage, StorageError


def procesar_y_enviar_sugerencia(
    config: AppConfig,
    storage: BaseStorage,
    participante_id: int,
    email_confirmacion: str,
    sugerencia: str,
) -> dict:
    """Valida identidad del participante, guarda la sugerencia y la envía en secreto a quien le regala."""
    asignaciones = storage.listar_asignaciones_detalladas()
    asignacion_destino = next(
        (a for a in asignaciones if a["receiver"]["id"] == participante_id),
        None,
    )
    if not asignacion_destino:
        raise StorageError(
            "No se encontró a este participante dentro del sorteo actual."
        )

    participante = asignacion_destino["receiver"]
    quien_regala = asignacion_destino["giver"]

    if email_confirmacion.strip().lower() != participante["email"].strip().lower():
        raise ValueError(
            "El correo electrónico ingresado no coincide con el correo con el que te registraste."
        )

    texto_limpio = sugerencia.strip()
    if len(texto_limpio) < 3:
        raise ValueError("Escribe una sugerencia de regalo (mínimo 3 caracteres).")
    if len(texto_limpio) > 1000:
        raise ValueError("La sugerencia no debe superar los 1000 caracteres.")

    # Guarda la sugerencia en el historial de gustos y la envía en secreto a quien le regala
    storage.agregar_sugerencia_participante(participante["id"], texto_limpio)
    enviar_sugerencia_regalo(
        config=config,
        nombre_quien_regala=quien_regala["nombre"],
        email_quien_regala=quien_regala["email"],
        nombre_amigo=participante["nombre"],
        sugerencia=texto_limpio,
    )
    return {"participante": participante["nombre"]}


def render_sugerencias(
    config: AppConfig,
    storage: BaseStorage,
    juego: dict,
    participantes: list[dict],
) -> None:
    """Renderiza el menú para que los jugadores envíen sugerencias de regalos a su Amigo Navideño."""
    st.subheader("💡 Enviar sugerencias de regalo")
    st.caption(
        "¿Quieres darle nuevas ideas, tallas, colores o enlaces de posibles detalles a la persona "
        "que te tiene como Amigo Navideño? Selecciona tu nombre y la app le enviará tu mensaje en secreto."
    )

    if not juego["ejecutado"]:
        st.info(
            "Esta opción se habilita automáticamente después de que se realice el sorteo."
        )
        return

    try:
        asignaciones = storage.listar_asignaciones_detalladas()
    except StorageError as err:
        st.error(f"No se pudo cargar la lista de jugadores del sorteo: {err}")
        return

    jugadores = sorted(
        [a["receiver"] for a in asignaciones],
        key=lambda p: p["nombre"].lower(),
    )
    if not jugadores:
        st.info("No hay participantes registrados en el sorteo.")
        return

    # Evita colisiones si dos familiares tienen exactamente el mismo nombre
    conteo_nombres: dict[str, int] = {}
    for p in jugadores:
        conteo_nombres[p["nombre"]] = conteo_nombres.get(p["nombre"], 0) + 1

    opciones: dict[str, dict] = {}
    for idx, p in enumerate(jugadores, start=1):
        etiqueta = (
            f"{p['nombre']} (#{idx})"
            if conteo_nombres[p["nombre"]] > 1
            else p["nombre"]
        )
        opciones[etiqueta] = p

    with st.form("form_sugerencia_regalo", clear_on_submit=True):
        nombre_sel = st.selectbox(
            "¿Quién eres? (jugadores del sorteo)",
            options=list(opciones.keys()),
        )
        email_confirmacion = st.text_input(
            "Confirma tu correo electrónico registrado",
            placeholder="Ej. maria@correo.com",
            help="Solo lo usamos para verificar que eres tú; nunca se comparte con nadie.",
        )
        sugerencia = st.text_area(
            "Tus sugerencias de detalles o regalos",
            placeholder=(
                "Ej. Me encantaría un bolso pequeño color negro, una pijama talla M en algodón "
                "o un bono de librería. También me gusta el café de origen."
            ),
            height=130,
            max_chars=1000,
        )
        enviar = st.form_submit_button(
            "Enviar sugerencias a mi Amigo Navideño 🎁",
            type="primary",
            use_container_width=True,
        )

    if enviar:
        participante_sel = opciones[nombre_sel]
        try:
            res = procesar_y_enviar_sugerencia(
                config=config,
                storage=storage,
                participante_id=participante_sel["id"],
                email_confirmacion=email_confirmacion,
                sugerencia=sugerencia,
            )
            st.success(
                f"¡Listo, **{res['participante']}**! Tus sugerencias fueron enviadas en secreto "
                "al correo de la persona que te tiene como Amigo Navideño."
            )
            st.balloons()
        except (ValueError, StorageError, RuntimeError) as err:
            st.error(str(err))
