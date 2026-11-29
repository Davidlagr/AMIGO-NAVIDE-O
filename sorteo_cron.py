#!/usr/bin/env python3
"""Script de sorteo automático ejecutado por GitHub Actions según la fecha configurada."""

from __future__ import annotations

import argparse
import sys

from src.config import AppConfig, cargar_config
from src.mailer import enviar_correos_pendientes
from src.sorteo import generar_asignaciones
from src.storage import BaseStorage, crear_storage


def ejecutar_flujo_sorteo(
    config: AppConfig,
    storage: BaseStorage,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> dict:
    ahora = config.ahora()
    juego = storage.obtener_config_juego(config)
    fecha_sorteo = juego["fecha_sorteo"]

    if ahora < fecha_sorteo and not force:
        return {
            "estado": "esperando_fecha_sorteo",
            "mensaje": (
                f"El sorteo está programado para {fecha_sorteo.isoformat()}. "
                "Todavía no ha llegado la fecha/hora configurada."
            ),
        }

    ejecutado = juego["ejecutado"]
    ejecutado_en = juego["ejecutado_en"]
    if not ejecutado:
        participantes = storage.listar_participantes()
        if len(participantes) < 2:
            return {
                "estado": "insuficientes_participantes",
                "mensaje": f"Solo hay {len(participantes)} participante(s). Se requieren mínimo 2.",
            }
        pares = generar_asignaciones(participantes)
        if not dry_run:
            storage.guardar_asignaciones(pares)
        else:
            return {
                "estado": "dry_run_ok",
                "mensaje": f"Simulación válida para {len(pares)} participantes (sin guardar ni enviar correos).",
            }

    asignaciones = storage.listar_asignaciones_detalladas()
    resumen_envio = enviar_correos_pendientes(
        config=config,
        asignaciones=asignaciones,
        marcar_enviado_cb=storage.marcar_correo_enviado,
        dry_run=dry_run,
    )
    return {
        "estado": "completado" if resumen_envio["errores"] == 0 else "completado_con_errores",
        "sorteo_previo": ejecutado,
        "ejecutado_en": ejecutado_en,
        "total_asignaciones": len(asignaciones),
        **resumen_envio,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta el sorteo automático del Amigo Navideño.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ejecuta el sorteo aunque no haya llegado la fecha programada.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida el sorteo sin guardar asignaciones ni enviar correos.",
    )
    args = parser.parse_args()

    config = cargar_config()
    storage = crear_storage(config)
    resultado = ejecutar_flujo_sorteo(
        config, storage, force=args.force, dry_run=args.dry_run
    )
    print(resultado)

    if resultado.get("errores", 0) > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
