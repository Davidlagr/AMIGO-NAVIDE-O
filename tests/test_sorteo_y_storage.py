"""Pruebas unitarias para el algoritmo de sorteo, almacenamiento, fechas y flujo completo."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sorteo_cron import ejecutar_flujo_sorteo
from src.config import AppConfig
from src.sorteo import generar_asignaciones
from src.storage import DuplicateEmailError, SQLiteStorage, SupabaseStorage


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

    def test_supabase_headers_compatibles(self) -> None:
        s_new = SupabaseStorage("https://demo.supabase.co", "sb_secret_abc")
        self.assertNotIn("Authorization", s_new.headers)
        self.assertEqual(s_new.headers["apikey"], "sb_secret_abc")

        s_old = SupabaseStorage("https://demo.supabase.co", "eyJhbGciOiJIUzI1NiJ9.x")
        self.assertEqual(s_old.headers["Authorization"], "Bearer eyJhbGciOiJIUzI1NiJ9.x")

    def test_config_fechas_y_reinicio(self) -> None:
        tz = ZoneInfo("America/Bogota")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test_fechas.db")
            storage = SQLiteStorage(db_path)
            cfg = self._config_prueba(db_path, "2026-12-07T23:59:59-05:00")

            # Rechaza sorteo anterior al cierre de registro
            with self.assertRaises(ValueError):
                storage.actualizar_config_juego(
                    nombre_evento="Navidad Gómez",
                    fecha_limite_registro=datetime(2026, 12, 10, 23, 0, tzinfo=tz),
                    fecha_sorteo=datetime(2026, 12, 9, 20, 0, tzinfo=tz),
                )

            # Guarda fechas válidas y las lee de vuelta
            limite = datetime(2026, 12, 12, 23, 59, tzinfo=tz)
            sorteo = datetime(2026, 12, 13, 8, 0, tzinfo=tz)
            storage.actualizar_config_juego(
                nombre_evento="Navidad Familia Gómez",
                fecha_limite_registro=limite,
                fecha_sorteo=sorteo,
            )
            juego = storage.obtener_config_juego(cfg)
            self.assertEqual(juego["nombre_evento"], "Navidad Familia Gómez")
            self.assertEqual(juego["fecha_limite_registro"], limite)
            self.assertEqual(juego["fecha_sorteo"], sorteo)

            # Reinicio limpia participantes y estado
            storage.registrar_participante("Ana", "ana@ejemplo.com")
            storage.registrar_participante("Luis", "luis@ejemplo.com")
            storage.guardar_asignaciones(generar_asignaciones(storage.listar_participantes()))
            self.assertTrue(storage.sorteo_ejecutado()[0])
            storage.reiniciar_juego()
            self.assertFalse(storage.sorteo_ejecutado()[0])
            self.assertEqual(storage.listar_participantes(), [])

    def test_registro_unico_y_flujo_completo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            storage = SQLiteStorage(db_path)

            storage.registrar_participante("Carlos Pérez", "Carlos@Ejemplo.com")
            storage.registrar_participante("Ana Gómez", "ana@ejemplo.com")
            storage.registrar_participante("Sofía Ruiz", "sofia@ejemplo.com")

            with self.assertRaises(DuplicateEmailError):
                storage.registrar_participante("Otro Carlos", "carlos@ejemplo.com")

            cfg_abierto = self._config_prueba(db_path, "2099-12-07T23:59:59-05:00")
            res_abierto = ejecutar_flujo_sorteo(cfg_abierto, storage, dry_run=True)
            self.assertEqual(res_abierto["estado"], "esperando_fecha_sorteo")

            cfg_cerrado = self._config_prueba(db_path, "2020-12-07T23:59:59-05:00")
            res_dry = ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=True)
            self.assertEqual(res_dry["estado"], "dry_run_ok")
            self.assertFalse(storage.sorteo_ejecutado()[0])

            with self.assertRaises(RuntimeError):
                ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=False)
            self.assertTrue(storage.sorteo_ejecutado()[0])
            self.assertEqual(len(storage.listar_asignaciones_detalladas()), 3)

            res_reintento = ejecutar_flujo_sorteo(cfg_cerrado, storage, dry_run=True)
            self.assertTrue(res_reintento["sorteo_previo"])
            self.assertEqual(res_reintento["pendientes"], 3)


if __name__ == "__main__":
    unittest.main()
