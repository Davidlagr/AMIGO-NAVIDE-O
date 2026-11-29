"""Configuración centralizada compatible con Streamlit Secrets y variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

DEFAULT_DEADLINE_ISO = "2026-12-07T23:59:59-05:00"
DEFAULT_TIMEZONE = "America/Bogota"


def _get_secret(key: str, default: str = "") -> str:
    env_val = os.getenv(key)
    if env_val is not None and env_val != "":
        return env_val.strip()

    try:
        import streamlit as st

        if key in st.secrets:
            val = st.secrets[key]
            return str(val).strip()
    except Exception:
        pass

    return default


@dataclass(frozen=True)
class AppConfig:
    supabase_url: str
    supabase_key: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from_name: str
    fecha_limite: datetime
    zona_horaria: ZoneInfo
    admin_password: str
    sqlite_path: str
    brevo_api_key: str = ""
    brevo_sender_email: str = ""

    @property
    def usa_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    @property
    def remitente_email(self) -> str:
        return self.brevo_sender_email or self.smtp_user

    @property
    def usa_brevo(self) -> bool:
        return bool(self.brevo_api_key and self.remitente_email)

    @property
    def smtp_configurado(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password)

    @property
    def correo_configurado(self) -> bool:
        return self.usa_brevo or self.smtp_configurado

    def ahora(self) -> datetime:
        return datetime.now(self.zona_horaria)

    def registro_abierto(self, momento: datetime | None = None) -> bool:
        actual = momento or self.ahora()
        if actual.tzinfo is None:
            actual = actual.replace(tzinfo=self.zona_horaria)
        return actual <= self.fecha_limite


def cargar_config() -> AppConfig:
    tz_name = _get_secret("ZONA_HORARIA", DEFAULT_TIMEZONE)
    tz = ZoneInfo(tz_name)

    deadline_raw = _get_secret("FECHA_LIMITE_ISO", DEFAULT_DEADLINE_ISO)
    fecha_limite = datetime.fromisoformat(deadline_raw)
    if fecha_limite.tzinfo is None:
        fecha_limite = fecha_limite.replace(tzinfo=tz)
    else:
        fecha_limite = fecha_limite.astimezone(tz)

    port_raw = _get_secret("SMTP_PORT", "465")
    try:
        smtp_port = int(port_raw)
    except ValueError:
        smtp_port = 465

    return AppConfig(
        supabase_url=_get_secret("SUPABASE_URL").rstrip("/"),
        supabase_key=_get_secret("SUPABASE_KEY"),
        smtp_host=_get_secret("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=smtp_port,
        smtp_user=_get_secret("SMTP_USER"),
        smtp_password=_get_secret("SMTP_PASSWORD"),
        smtp_from_name=_get_secret("SMTP_FROM_NAME", "Amigo Navideño Familiar"),
        fecha_limite=fecha_limite,
        zona_horaria=tz,
        admin_password=_get_secret("ADMIN_PASSWORD", ""),
        sqlite_path=_get_secret("SQLITE_PATH", "data/amigo_navideno.db"),
        brevo_api_key=_get_secret("BREVO_API_KEY", ""),
        brevo_sender_email=_get_secret("BREVO_SENDER_EMAIL", ""),
    )
