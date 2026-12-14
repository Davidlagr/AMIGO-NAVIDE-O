"""Capa de almacenamiento permanente (Supabase REST) con respaldo local SQLite."""

from __future__ import annotations

import re
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from src.config import AppConfig

EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
DEFAULT_EVENT_NAME = "Amigo Navideño en Familia"
DEFAULT_RULES = (
    "- Participa toda la familia y, de forma secreta y aleatoria, a cada persona se le asigna un Amigo Navideño (nadie queda consigo mismo ni repetido).\n"
    "- El regalo para tu Amigo Navideño debe tener un valor superior a **$100.000**.\n"
    "- Al registrarte puedes dejar pistas de tus gustos (colores favoritos, tallas, preferencias) y también lo que no te gusta o tus alergias.\n"
    "- Cuando cierre la inscripción se realizará el sorteo automático y recibirás por correo únicamente el nombre de tu Amigo Navideño junto con sus pistas."
)


class StorageError(Exception):
    """Error base de almacenamiento."""


class DuplicateEmailError(StorageError):
    """El correo electrónico ya está registrado."""


def validar_email(email: str) -> str:
    email_limpio = email.strip().lower()
    if not EMAIL_REGEX.match(email_limpio):
        raise ValueError("Ingresa un correo electrónico válido.")
    return email_limpio


def normalizar_y_validar(
    nombre: str, email: str, gustos: str = ""
) -> tuple[str, str, str]:
    nombre_limpio = " ".join(nombre.strip().split())
    email_limpio = validar_email(email)
    gustos_limpios = gustos.strip()

    if len(nombre_limpio) < 2:
        raise ValueError("Ingresa un nombre válido (mínimo 2 caracteres).")
    if len(gustos_limpios) > 1000:
        raise ValueError("Las pistas de gustos no deben superar los 1000 caracteres.")

    return nombre_limpio, email_limpio, gustos_limpios


def _parse_iso_tz(valor: str | None, fallback: datetime, tz) -> datetime:
    if not valor:
        return fallback
    normalizado = valor.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalizado)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


class BaseStorage(ABC):
    @abstractmethod
    def registrar_participante(
        self, nombre: str, email: str, gustos: str = ""
    ) -> dict:
        raise NotImplementedError

    @abstractmethod
    def listar_participantes(self) -> list[dict]:
        raise NotImplementedError

    @abstractmethod
    def actualizar_email_participante(
        self,
        participante_id: int,
        nuevo_email: str,
        *,
        marcar_envio_pendiente: bool = False,
    ) -> dict:
        raise NotImplementedError

    @abstractmethod
    def eliminar_participante(self, participante_id: int) -> None:
        raise NotImplementedError

    @abstractmethod
    def agregar_sugerencia_participante(
        self, participante_id: int, sugerencia: str
    ) -> dict:
        raise NotImplementedError

    @abstractmethod
    def sorteo_ejecutado(self) -> tuple[bool, str | None]:
        raise NotImplementedError

    @abstractmethod
    def obtener_config_juego(self, config: AppConfig) -> dict:
        raise NotImplementedError

    @abstractmethod
    def actualizar_config_juego(
        self,
        *,
        nombre_evento: str,
        fecha_limite_registro: datetime,
        fecha_sorteo: datetime,
        reglas_juego: str | None = None,
    ) -> None:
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

    @abstractmethod
    def reiniciar_juego(self) -> None:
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
        return requests.request(
            method,
            f"{self.base_url}/{endpoint.lstrip('/')}",
            headers=headers,
            params=params,
            json=json_body,
            timeout=self.timeout,
        )

    def registrar_participante(
        self, nombre: str, email: str, gustos: str = ""
    ) -> dict:
        nombre_limpio, email_limpio, gustos_limpios = normalizar_y_validar(
            nombre, email, gustos
        )
        resp = self._request(
            "POST",
            "participantes",
            json_body={
                "nombre": nombre_limpio,
                "email": email_limpio,
                "gustos": gustos_limpios,
            },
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
            params={"select": "id,nombre,email,gustos,creado_en", "order": "id.asc"},
        )
        if not resp.ok and resp.status_code == 400 and "gustos" in resp.text.lower():
            resp = self._request(
                "GET",
                "participantes",
                params={"select": "id,nombre,email,creado_en", "order": "id.asc"},
            )
        if not resp.ok:
            raise StorageError(
                f"Error consultando participantes ({resp.status_code}): {resp.text}"
            )
        rows = resp.json()
        for row in rows:
            row.setdefault("gustos", "")
        return rows

    def actualizar_email_participante(
        self,
        participante_id: int,
        nuevo_email: str,
        *,
        marcar_envio_pendiente: bool = False,
    ) -> dict:
        email_limpio = validar_email(nuevo_email)
        resp = self._request(
            "PATCH",
            "participantes",
            params={"id": f"eq.{participante_id}"},
            json_body={"email": email_limpio},
        )
        if resp.status_code == 409 or (
            resp.status_code == 400 and "duplicate" in resp.text.lower()
        ):
            raise DuplicateEmailError(
                "Ese correo electrónico ya está registrado por otro participante."
            )
        if not resp.ok:
            raise StorageError(
                f"Error actualizando correo en Supabase ({resp.status_code}): {resp.text}"
            )
        rows = resp.json()
        if not rows:
            raise StorageError("No se encontró el participante seleccionado.")

        if marcar_envio_pendiente:
            resp_asig = self._request(
                "PATCH",
                "asignaciones",
                params={"giver_id": f"eq.{participante_id}"},
                json_body={"correo_enviado": False, "enviado_en": None},
            )
            if not resp_asig.ok:
                raise StorageError(
                    f"Correo actualizado, pero falló al marcar reenvío pendiente ({resp_asig.status_code}): {resp_asig.text}"
                )

        return rows[0]

    def eliminar_participante(self, participante_id: int) -> None:
        ejecutado, _ = self.sorteo_ejecutado()
        if ejecutado:
            raise StorageError(
                "No se puede eliminar un participante individual después de realizado el sorteo."
            )
        resp = self._request(
            "DELETE",
            "participantes",
            params={"id": f"eq.{participante_id}"},
        )
        if not resp.ok:
            raise StorageError(
                f"Error eliminando participante en Supabase ({resp.status_code}): {resp.text}"
            )

    def agregar_sugerencia_participante(
        self, participante_id: int, sugerencia: str
    ) -> dict:
        texto = sugerencia.strip()
        if len(texto) < 3:
            raise ValueError("Escribe una sugerencia de al menos 3 caracteres.")
        if len(texto) > 1000:
            raise ValueError("La sugerencia no debe superar los 1000 caracteres.")

        participantes = {p["id"]: p for p in self.listar_participantes()}
        actual = participantes.get(participante_id)
        if not actual:
            raise StorageError("No se encontró el participante seleccionado.")

        previos = (actual.get("gustos") or "").strip()
        nuevo_texto = f"{previos}\n• {texto}" if previos else f"• {texto}"
        resp = self._request(
            "PATCH",
            "participantes",
            params={"id": f"eq.{participante_id}"},
            json_body={"gustos": nuevo_texto},
        )
        if not resp.ok:
            # Si la columna gustos no existe aún en Supabase, no bloqueamos el envío del correo
            if resp.status_code == 400 and "gustos" in resp.text.lower():
                return actual
            raise StorageError(
                f"Error guardando sugerencia en Supabase ({resp.status_code}): {resp.text}"
            )
        rows = resp.json()
        return rows[0] if rows else actual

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

    def obtener_config_juego(self, config: AppConfig) -> dict:
        fallback_sorteo = config.fecha_limite + timedelta(minutes=16)
        resp = self._request(
            "GET",
            "estado_sorteo",
            params={
                "select": "ejecutado,ejecutado_en,nombre_evento,fecha_limite_registro,fecha_sorteo,reglas_juego",
                "id": "eq.1",
            },
        )
        if not resp.ok and resp.status_code == 400:
            ejecutado, ejecutado_en = self.sorteo_ejecutado()
            return {
                "ejecutado": ejecutado,
                "ejecutado_en": ejecutado_en,
                "nombre_evento": DEFAULT_EVENT_NAME,
                "fecha_limite_registro": config.fecha_limite,
                "fecha_sorteo": fallback_sorteo,
                "reglas_juego": DEFAULT_RULES,
                "esquema_actualizado": False,
            }
        if not resp.ok:
            raise StorageError(
                f"Error consultando configuración del juego ({resp.status_code}): {resp.text}"
            )
        rows = resp.json()
        row = rows[0] if rows else {}
        reglas_db = (row.get("reglas_juego") or "").strip()
        return {
            "ejecutado": bool(row.get("ejecutado", False)),
            "ejecutado_en": row.get("ejecutado_en"),
            "nombre_evento": (row.get("nombre_evento") or DEFAULT_EVENT_NAME).strip(),
            "fecha_limite_registro": _parse_iso_tz(
                row.get("fecha_limite_registro"), config.fecha_limite, config.zona_horaria
            ),
            "fecha_sorteo": _parse_iso_tz(
                row.get("fecha_sorteo"), fallback_sorteo, config.zona_horaria
            ),
            "reglas_juego": reglas_db or DEFAULT_RULES,
            "esquema_actualizado": True,
        }

    def actualizar_config_juego(
        self,
        *,
        nombre_evento: str,
        fecha_limite_registro: datetime,
        fecha_sorteo: datetime,
        reglas_juego: str | None = None,
    ) -> None:
        if fecha_sorteo < fecha_limite_registro:
            raise ValueError(
                "La fecha y hora del sorteo debe ser igual o posterior al cierre de inscripciones."
            )
        nombre_limpio = " ".join(nombre_evento.strip().split()) or DEFAULT_EVENT_NAME
        body = {
            "nombre_evento": nombre_limpio,
            "fecha_limite_registro": fecha_limite_registro.isoformat(),
            "fecha_sorteo": fecha_sorteo.isoformat(),
        }
        if reglas_juego is not None:
            body["reglas_juego"] = reglas_juego.strip() or DEFAULT_RULES

        resp = self._request(
            "PATCH",
            "estado_sorteo",
            params={"id": "eq.1"},
            json_body=body,
        )
        if not resp.ok:
            raise StorageError(
                "No se pudo guardar la configuración en Supabase. Verifica que hayas ejecutado "
                f"el script actualizado `supabase_schema.sql` ({resp.status_code}): {resp.text}"
            )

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

    def reiniciar_juego(self) -> None:
        for tabla in ("asignaciones", "participantes"):
            resp = self._request("DELETE", tabla, params={"id": "gt.0"})
            if not resp.ok:
                raise StorageError(
                    f"Error limpiando tabla {tabla} ({resp.status_code}): {resp.text}"
                )
        resp_estado = self._request(
            "PATCH",
            "estado_sorteo",
            params={"id": "eq.1"},
            json_body={"ejecutado": False, "ejecutado_en": None},
        )
        if not resp_estado.ok:
            raise StorageError(
                f"Error reiniciando estado del sorteo ({resp_estado.status_code}): {resp_estado.text}"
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
                    gustos TEXT NOT NULL DEFAULT '',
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
                    ejecutado_en TEXT,
                    nombre_evento TEXT,
                    fecha_limite_registro TEXT,
                    fecha_sorteo TEXT,
                    reglas_juego TEXT
                );
                INSERT OR IGNORE INTO estado_sorteo (id, ejecutado) VALUES (1, 0);
                """
            )
            p_cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(participantes)").fetchall()
            }
            if "gustos" not in p_cols:
                conn.execute("ALTER TABLE participantes ADD COLUMN gustos TEXT NOT NULL DEFAULT ''")

            e_cols = {
                r["name"]
                for r in conn.execute("PRAGMA table_info(estado_sorteo)").fetchall()
            }
            for col in ("nombre_evento", "fecha_limite_registro", "fecha_sorteo", "reglas_juego"):
                if col not in e_cols:
                    conn.execute(f"ALTER TABLE estado_sorteo ADD COLUMN {col} TEXT")

    def registrar_participante(
        self, nombre: str, email: str, gustos: str = ""
    ) -> dict:
        nombre_limpio, email_limpio, gustos_limpios = normalizar_y_validar(
            nombre, email, gustos
        )
        ahora_utc = datetime.now(timezone.utc).isoformat()
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "INSERT INTO participantes (nombre, email, gustos, creado_en) VALUES (?, ?, ?, ?)",
                    (nombre_limpio, email_limpio, gustos_limpios, ahora_utc),
                )
                return {
                    "id": cur.lastrowid,
                    "nombre": nombre_limpio,
                    "email": email_limpio,
                    "gustos": gustos_limpios,
                    "creado_en": ahora_utc,
                }
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError("Ese correo electrónico ya está registrado.") from exc

    def listar_participantes(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, nombre, email, gustos, creado_en FROM participantes ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def actualizar_email_participante(
        self,
        participante_id: int,
        nuevo_email: str,
        *,
        marcar_envio_pendiente: bool = False,
    ) -> dict:
        email_limpio = validar_email(nuevo_email)
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "UPDATE participantes SET email = ? WHERE id = ?",
                    (email_limpio, participante_id),
                )
                if cur.rowcount == 0:
                    raise StorageError("No se encontró el participante seleccionado.")
                if marcar_envio_pendiente:
                    conn.execute(
                        "UPDATE asignaciones SET correo_enviado = 0, enviado_en = NULL WHERE giver_id = ?",
                        (participante_id,),
                    )
                row = conn.execute(
                    "SELECT id, nombre, email, gustos, creado_en FROM participantes WHERE id = ?",
                    (participante_id,),
                ).fetchone()
                return dict(row)
        except sqlite3.IntegrityError as exc:
            raise DuplicateEmailError(
                "Ese correo electrónico ya está registrado por otro participante."
            ) from exc

    def eliminar_participante(self, participante_id: int) -> None:
        ejecutado, _ = self.sorteo_ejecutado()
        if ejecutado:
            raise StorageError(
                "No se puede eliminar un participante individual después de realizado el sorteo."
            )
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM participantes WHERE id = ?",
                (participante_id,),
            )
            if cur.rowcount == 0:
                raise StorageError("No se encontró el participante seleccionado.")

    def agregar_sugerencia_participante(
        self, participante_id: int, sugerencia: str
    ) -> dict:
        texto = sugerencia.strip()
        if len(texto) < 3:
            raise ValueError("Escribe una sugerencia de al menos 3 caracteres.")
        if len(texto) > 1000:
            raise ValueError("La sugerencia no debe superar los 1000 caracteres.")

        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, nombre, email, gustos, creado_en FROM participantes WHERE id = ?",
                (participante_id,),
            ).fetchone()
            if not row:
                raise StorageError("No se encontró el participante seleccionado.")
            previos = (row["gustos"] or "").strip()
            nuevo_texto = f"{previos}\n• {texto}" if previos else f"• {texto}"
            conn.execute(
                "UPDATE participantes SET gustos = ? WHERE id = ?",
                (nuevo_texto, participante_id),
            )
            updated = conn.execute(
                "SELECT id, nombre, email, gustos, creado_en FROM participantes WHERE id = ?",
                (participante_id,),
            ).fetchone()
            return dict(updated)

    def sorteo_ejecutado(self) -> tuple[bool, str | None]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT ejecutado, ejecutado_en FROM estado_sorteo WHERE id = 1"
            ).fetchone()
            if not row:
                return False, None
            return bool(row["ejecutado"]), row["ejecutado_en"]

    def obtener_config_juego(self, config: AppConfig) -> dict:
        fallback_sorteo = config.fecha_limite + timedelta(minutes=16)
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT ejecutado, ejecutado_en, nombre_evento, fecha_limite_registro,
                       fecha_sorteo, reglas_juego
                FROM estado_sorteo WHERE id = 1
                """
            ).fetchone()
        if not row:
            return {
                "ejecutado": False,
                "ejecutado_en": None,
                "nombre_evento": DEFAULT_EVENT_NAME,
                "fecha_limite_registro": config.fecha_limite,
                "fecha_sorteo": fallback_sorteo,
                "reglas_juego": DEFAULT_RULES,
                "esquema_actualizado": True,
            }
        reglas_db = (row["reglas_juego"] or "").strip()
        return {
            "ejecutado": bool(row["ejecutado"]),
            "ejecutado_en": row["ejecutado_en"],
            "nombre_evento": (row["nombre_evento"] or DEFAULT_EVENT_NAME).strip(),
            "fecha_limite_registro": _parse_iso_tz(
                row["fecha_limite_registro"], config.fecha_limite, config.zona_horaria
            ),
            "fecha_sorteo": _parse_iso_tz(
                row["fecha_sorteo"], fallback_sorteo, config.zona_horaria
            ),
            "reglas_juego": reglas_db or DEFAULT_RULES,
            "esquema_actualizado": True,
        }

    def actualizar_config_juego(
        self,
        *,
        nombre_evento: str,
        fecha_limite_registro: datetime,
        fecha_sorteo: datetime,
        reglas_juego: str | None = None,
    ) -> None:
        if fecha_sorteo < fecha_limite_registro:
            raise ValueError(
                "La fecha y hora del sorteo debe ser igual o posterior al cierre de inscripciones."
            )
        nombre_limpio = " ".join(nombre_evento.strip().split()) or DEFAULT_EVENT_NAME
        with self._connect() as conn:
            if reglas_juego is not None:
                conn.execute(
                    """
                    UPDATE estado_sorteo
                    SET nombre_evento = ?, fecha_limite_registro = ?, fecha_sorteo = ?, reglas_juego = ?
                    WHERE id = 1
                    """,
                    (
                        nombre_limpio,
                        fecha_limite_registro.isoformat(),
                        fecha_sorteo.isoformat(),
                        reglas_juego.strip() or DEFAULT_RULES,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE estado_sorteo
                    SET nombre_evento = ?, fecha_limite_registro = ?, fecha_sorteo = ?
                    WHERE id = 1
                    """,
                    (
                        nombre_limpio,
                        fecha_limite_registro.isoformat(),
                        fecha_sorteo.isoformat(),
                    ),
                )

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
                        "enviado_en": row["enviado_en"],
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

    def reiniciar_juego(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM asignaciones")
            conn.execute("DELETE FROM participantes")
            conn.execute(
                "UPDATE estado_sorteo SET ejecutado = 0, ejecutado_en = NULL WHERE id = 1"
            )


def crear_storage(config: AppConfig) -> BaseStorage:
    if config.usa_supabase:
        return SupabaseStorage(config.supabase_url, config.supabase_key)
    return SQLiteStorage(config.sqlite_path)
