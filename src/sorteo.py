"""Algoritmo de sorteo del Amigo Navideño con garantías matemáticas estrictas."""

from __future__ import annotations

import secrets
from typing import Sequence


def generar_asignaciones(participantes: Sequence[dict]) -> list[tuple[dict, dict]]:
    """Genera pares (quien_regala, amigo_navideno) usando un ciclo aleatorio único.

    Garantías:
    1. Ningún participante queda consigo mismo (giver != receiver).
    2. Biyección exacta: todos regalan a exactamente 1 persona y todos reciben de
       exactamente 1 persona (nadie recibe el amigo asignado a otra persona).
    3. Para N >= 3, evita subciclos cerrados de 2 personas (A <-> B).
    """
    if len(participantes) < 2:
        raise ValueError("Se necesitan al menos 2 participantes para realizar el sorteo.")

    ids = [p["id"] for p in participantes]
    if len(set(ids)) != len(ids):
        raise ValueError("Existen identificadores de participantes duplicados.")

    mezclados = list(participantes)
    rng = secrets.SystemRandom()
    rng.shuffle(mezclados)

    total = len(mezclados)
    pares = [(mezclados[i], mezclados[(i + 1) % total]) for i in range(total)]

    validar_asignaciones(participantes, pares)
    return pares


def validar_asignaciones(
    participantes: Sequence[dict], pares: Sequence[tuple[dict, dict]]
) -> None:
    """Verifica que el sorteo cumpla todas las reglas antes de persistirlo."""
    esperados = {p["id"] for p in participantes}
    if len(pares) != len(esperados):
        raise ValueError("La cantidad de asignaciones no coincide con los participantes.")

    givers = set()
    receivers = set()
    for giver, receiver in pares:
        if giver["id"] == receiver["id"]:
            raise ValueError(f"Auto-asignación detectada para id={giver['id']}.")
        givers.add(giver["id"])
        receivers.add(receiver["id"])

    if givers != esperados or receivers != esperados:
        raise ValueError("Las asignaciones no forman una correspondencia uno a uno válida.")
