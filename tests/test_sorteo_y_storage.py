"""Pruebas unitarias para el algoritmo de sorteo, almacenamiento y flujo de ejecución."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sorteo_cron import ejecutar_flujo_sorteo
from src.config import AppConfig
from src.sorteo import generar_asignaciones
from src.storage import DuplicateEmailError, SQLiteStorage


class TestAmigoNavideno(unittest.TestCase):
    def _config_prueba(self, db_path: str, fecha_limite_iso: str) -> AppConfig:
        tz = ZoneInfo("America/Bogota")
        return AppConfig(
            supabase_url="",
            supabase_key="",
            smtp_host="",
            smtp_port=587,
            smtp_user="",
            smtp_password="",
            smtp_from_name="Amigo Navideño",
            fecha_limite=datetime.fromisoformat(fecha_limite_iso).astimezone(tz),
            zona_horaria=tz,
            admin_password="test",
            sqlite_path=db_path,
        )

    def test_sorteo_sin_autoasignacion_ni_duplicados_1000_veces(self) -> None:
        participantes = [
            {"id": i, "nombre": f"Familiar {i}", "email": f"fam{i}@ejemplo.com"}
            for i in range(1, 11)
        ]
        for _ in range(1000):
            pares = generar_asignaciones(participantes)
            self.assertEqual(len(pares), len(participantes))
            givers = {g["id"] for g, _ in pares}
            receivers = {r["id"] for _, r in pares}
            self.assertEqual(givers, receivers)
            for g, r in pares:
                self.assertNotEqual(g["id"], r["id"])

    def test_sorteo_con_dos_participantes(self) -> None:
        participantes = [
            {"id": 1, "nombre": "Ana", "email": "ana@ejemplo.com"},
            {"id": 2, "nombre": "Luis", "email": "luis@ejemplo.com"},
        ]
        pares = generar_asignaciones(participantes)
        mapa = {g["id"]: r["id"] for g, r in pares}
        self.assertEqual(mapa, {1: 2, 2: 1})

    def test_sorteo_rechaza_menos_de_dos(self) -> None:
        with self.assertRaises(ValueError):
            generar_asignaciones([{"id": 1, "nombre": "Ana", "email": "ana@ejemplo.com"}])

    def test_registro_unico_y_flujo_completo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            storage = SQLiteStorage(db_path)

            storage.registrar_participante("Carlos Pérez", "Carlos@Ejemplo.com")
            storage.registrar_participante("Ana Gómez", "ana@ejemplo.com")
            storage.registrar_participante("Sofía Ruiz", "sofia@ejemplo.com")

            # Correo duplicado con distinta capitalización debe rechazarse
            with self.assertRaises(DuplicateEmailError):
                storage.registrar_participante("Otro Carlos", "carlos@ejemplo.com")

            # Antes de la fecha límite, el cron no sortea
            cfg_abierto = self._config_prueba(db_path, "2099-12-07T23:59:59-05:00")
            res_abierto = ejecutar_flujo_sorteo(cfg_abierto, storage, dry_run=True)
            self.assertEqual(res_abierto["estado"], "esperando_cierre")

            # Después de la fecha límite en dry_run valida sin persistir
            cfg_cerrado = self._config_prueba(db_path, "2020-12-07T23:59:59-05:00")
            res_dry = ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=True)
            self.assertEqual(res_dry["estado"], "dry_run_ok")
            self.assertFalse(storage.sorteo_ejecutado()[0])

            # En ejecución real sin SMTP, persiste el sorteo y avisa que falta SMTP
            with self.assertRaises(RuntimeError):
                ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=False)
            self.assertTrue(storage.sorteo_ejecutado()[0])
            self.assertEqual(len(storage.listar_asignaciones_detalladas()), 3)

            # Reintento posterior conserva el sorteo previo y detecta los 3 envíos pendientes
            res_reintento = ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=True)
            self.assertTrue(res_reintento["sorteo_previo"])
            self.assertEqual(res_reintento["pendientes"], 3)

    def test_idempotencia_sorteo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_idem.db")
            storage = SQLiteStorage(db_path)
            for i in range(1, 5):
                storage.registrar_participante(f"Persona {i}", f"p{i}@ejemplo.com")

            cfg_cerrado = self._config_prueba(db_path, "2020-12-07T23:59:59-05:00")
            pares_iniciales = generar_asignaciones(storage.listar_participantes())
            storage.guardar_asignaciones(pares_iniciales)
            snapshot_1 = [
                (a["giver"]["id"], a["receiver"]["id"])
                for a in storage.listar_asignaciones_detalladas()
            ]

            # Ejecutar el flujo otra vez en dry_run no altera las asignaciones
            res = ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=True)
            self.assertTrue(res["sorteo_previo"])
            snapshot_2 = [
                (a["giver"]["id"], a["receiver"]["id"])
                for a in storage.listar_asignaciones_detalladas()
            ]
            self.assertEqual(snapshot_1, snapshot_2)


if __name__ == "__main__":
    unittest.main()
