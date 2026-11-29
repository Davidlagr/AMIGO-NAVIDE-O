"""Capa de almacenamiento permanente (Supabase REST) con respaldo local SQLite."""

from __future__ import annotations

import re
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

import requests

from src.config import AppConfig

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


class StorageError(Exception):
    """Error base de almacenamiento."""


class DuplicateEmailError(StorageError):
    """El correo electrónico ya está registrado."""


def normalizar_y_validar(nombre: str, email: str) -> tuple[str, str]:
    nombre_limpio = " ".join(nombre.strip().split())
    email_limpio = email.strip().lower()

    if len(nombre_limpio) < 2:
        raise ValueError("Ingresa un nombre válido (mínimo 2 caracteres).")
    if not EMAIL_REGEX.match(email_limpio):
        raise ValueError("Ingresa un correo electrónico válido.")

    return nombre_limpio, email_limpio


class BaseStorage(ABC):
    @abstractmethod
    def registrar_participante(self, nombre: str, email: str) -> dict:
        raise NotImplementedError

    @abstractmethod
    def listar_participantes(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def sorteo_ejecutado(self) -> tuple[bool, str | None]:
        raise NotImplementedError

    @abstractmethod
    def guardar_asignaciones(self, pares: list[tuple[dict, dict]]) -> None:
        raise NotImplementedError

    @abstractmethod
    def listar_asignaciones_detalladas(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def marcar_correo_enviado(self, asignacion_id: int) -> None:
        raise NotImplementedError


class SupabaseStorage(BaseStorage):
    """Almacenamiento permanente en PostgreSQL vía API REST de Supabase."""

    def __init__(self, url: str, key: str, timeout: int = 15) -> None:
        self.base_url = f"{url.rstrip('/')}/rest/v1"
        self.timeout = timeout
        self.headers = {
            "apikey": key,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }
        # Las nuevas claves secretas de Supabase (sb_secret_...) NO son JWT y deben
        # enviarse solo en el header `apikey`. Las claves legacy JWT (eyJ...) sí
        # aceptan `Authorization: Bearer`.
        if not key.startswith("sb_"):
            self.headers["Authorization"] = f"Bearer {key}"

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict | None = None,
        json_body: dict | list | None = None,
        extra_headers: dict | None = None,
    ) -> requests.Response:
        headers = {**self.headers, **(extra_headers or {})}
        resp = requests.request(
            method,
            f"{self.base_url}/{endpoint.lstrip('/')}",
            headers=headers,
            params=params,
            json=json_body,
            timeout=self.timeout,
        )
        return resp

    def registrar_participante(self, nombre: str, email: str) -> dict:
        nombre_limpio, email_limpio = normalizar_y_validar(nombre, email)
        resp = self._request(
            "POST",
            "participantes",
            json_body={"nombre": nombre_limpio, "email": email_limpio},
        )
        if resp.status_code == 409 or (
            resp.status_code == 400 and "duplicate" in resp.text.lower()
        ):
            raise DuplicateEmailError("Ese correo electrónico ya está registrado.")
        if not resp.ok:
            raise StorageError(
                f"Error guardando registro en Supabase ({resp.status_code}): {resp.text}"
            )
        data = resp.json()
        return data[0] if isinstance(data, list) else data

    def listar_participantes(self) -> list[dict]:
        resp = self._request(
            "GET",
            "participantes",
            params={"select": "id,nombre,email,creado_en", "order": "id.asc"},
        )
        if not resp.ok:
            raise StorageError(
                f"Error consultando participantes ({resp.status_code}): {resp.text}"
            )
        return resp.json()

    def sorteo_ejecutado(self) -> tuple[bool, str | None]:
        resp = self._request(
            "GET",
            "estado_sorteo",
            params={"select": "ejecutado,ejecutado_en", "id": "eq.1"},
        )
        if not resp.ok:
            raise StorageError(
                f"Error consultando estado del sorteo ({resp.status_code}): {resp.text}"
            )
        rows = resp.json()
        if not rows:
            return False, None
        return bool(rows[0].get("ejecutado")), rows[0].get("ejecutado_en")

    def guardar_asignaciones(self, pares: list[tuple[dict, dict]]) -> None:
        ejecutado, _ = self.sorteo_ejecutado()
        if ejecutado:
            return

        payload = [
            {
                "giver_id": giver["id"],
                "receiver_id": receiver["id"],
                "correo_enviado": False,
            }
            for giver, receiver in pares
        ]
        resp = self._request("POST", "asignaciones", json_body=payload)
        if not resp.ok:
            raise StorageError(
                f"Error guardando asignaciones ({resp.status_code}): {resp.text}"
            )

        ahora_utc = datetime.now(timezone.utc).isoformat()
        resp_estado = self._request(
            "PATCH",
            "estado_sorteo",
            params={"id": "eq.1"},
            json_body={"ejecutado": True, "ejecutado_en": ahora_utc},
        )
        if not resp_estado.ok:
            raise StorageError(
                f"Error actualizando estado del sorteo ({resp_estado.status_code}): {resp_estado.text}"
            )

    def listar_asignaciones_detalladas(self) -> list[dict]:
        participantes = {p["id"]: p for p in self.listar_participantes()}
        resp = self._request(
            "GET",
            "asignaciones",
            params={
                "select": "id,giver_id,receiver_id,correo_enviado,enviado_en",
                "order": "id.asc",
            },
        )
        if not resp.ok:
            raise StorageError(
                f"Error consultando asignaciones ({resp.status_code}): {resp.text}"
            )

        resultado = []
        for row in resp.json():
            giver = participantes.get(row["giver_id"])
            receiver = participantes.get(row["receiver_id"])
            if giver and receiver:
                resultado.append(
                    {
                        "id": row["id"],
                        "giver": giver,
                        "receiver": receiver,
                        "correo_enviado": bool(row["correo_enviado"]),
                        "enviado_en": row.get("enviado_en"),
                    }
                )
        return resultado

    def marcar_correo_enviado(self, asignacion_id: int) -> None:
        ahora_utc = datetime.now(timezone.utc).isoformat()
        resp = self._request(
            "PATCH",
            "asignaciones",
            params={"id": f"eq.{asignacion_id}"},
            json_body={"correo_enviado": True, "enviado_en": ahora_utc},
        )
        if not resp.ok:
            raise StorageError(
                f"Error marcando correo enviado ({resp.status_code}): {resp.text}"
            )


class SQLiteStorage(BaseStorage):
    """Almacenamiento local SQLite para desarrollo y pruebas en tu equipo."""

    def __init__(self, db_path: str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS participantes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nombre TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    creado_en TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS asignaciones (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    giver_id INTEGER NOT NULL UNIQUE REFERENCES participantes(id) ON DELETE CASCADE,
                    receiver_id INTEGER NOT NULL UNIQUE REFERENCES participantes(id) ON DELETE CASCADE,
                    correo_enviado INTEGER NOT NULL DEFAULT 0,
                    enviado_en TEXT,
                    creado_en TEXT NOT NULL,
                    CHECK (giver_id <> receiver_id)
                );
                CREATE TABLE IF NOT EXISTS estado_sorteo (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    ejecutado INTEGER NOT NULL DEFAULT 0,
                    ejecutado_en TEXT
                );
                INSERT OR IGNORE INTO estado_sorteo (id, ejecutado) VALUES (1, 0);
                """
            )

    def registrar_participante(self, nombre: str, email: str) -> dict:
        nombre_limpio, email_limpio = normalizar_y_validar(nombre, email)
        ahora_utc = datetime.now(timezone.utc).isoformat()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO participantes (nombre, email, creado_en) VALUES (?, ?, ?)",
                    (nombre_limpio, email_limpio, ahora_utc),
                )
                return {
                    "id": cur.lastrowid,
                    "nombre": nombre_limpio,
                    "email": email_limpio,
                    "creado_en": ahora_utc,
                }
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError("Ese correo electrónico ya está registrado.") from exc

    def listar_participantes(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, nombre, email, creado_en FROM participantes ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def sorteo_ejecutado(self) -> tuple[bool, str | None]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT ejecutado, ejecutado_en FROM estado_sorteo WHERE id = 1"
            ).fetchone()
            if not row:
                return False, None
            return bool(row["ejecutado"]), row["ejecutado_en"]

    def guardar_asignaciones(self, pares: list[tuple[dict, dict]]) -> None:
        ejecutado, _ = self.sorteo_ejecutado()
        if ejecutado:
            return

        ahora_utc = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO asignaciones (giver_id, receiver_id, correo_enviado, creado_en)
                VALUES (?, ?, 0, ?)
                """,
                [(g["id"], r["id"], ahora_utc) for g, r in pares],
            )
            conn.execute(
                "UPDATE estado_sorteo SET ejecutado = 1, ejecutado_en = ? WHERE id = 1",
                (ahora_utc,),
            )

    def listar_asignaciones_detalladas(self) -> list[dict]:
        participantes = {p["id"]: p for p in self.listar_participantes()}
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, giver_id, receiver_id, correo_enviado, enviado_en
                FROM asignaciones
                ORDER BY id ASC
                """
            ).fetchall()

        resultado = []
        for row in rows:
            giver = participantes.get(row["giver_id"])
            receiver = participantes.get(row["receiver_id"])
            if giver and receiver:
                resultado.append(
                    {
                        "id": row["id"],
                        "giver": giver,
                        "receiver": receiver,
                        "correo_enviado": bool(row["correo_enviado"]),
                        "enviado_en": row.get("enviado_en") if isinstance(row, dict) else row["enviado_en"],
                    }
                )
        return resultado

    def marcar_correo_enviado(self, asignacion_id: int) -> None:
        ahora_utc = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE asignaciones SET correo_enviado = 1, enviado_en = ? WHERE id = ?",
                (ahora_utc, asignacion_id),
            )


def crear_storage(config: AppConfig) -> BaseStorage:
    if config.usa_supabase:
        return SupabaseStorage(config.supabase_url, config.supabase_key)
    return SQLiteStorage(config.sqlite_path)