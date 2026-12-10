import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def _auth_off_by_default(monkeypatch):
    """Los tests de datos no inician sesión; los de test_auth.py la activan explícitamente."""
    monkeypatch.setattr(settings, "auth_required", False)


@pytest.fixture(autouse=True)
def _no_real_token_files(monkeypatch):
    """Las alertas no deben leer los archivos de tokens reales de este equipo (su vencimiento cambia con el tiempo)."""
    monkeypatch.setattr("app.token_alerts.default_sources", list)


@pytest.fixture(autouse=True)
def _organic_env_isolated(monkeypatch):
    """Las pruebas no deben leer las claves reales de TikTok orgánico del .env (ni su entorno de producción)."""
    monkeypatch.setenv("TIKTOK_ORGANIC_ENV", "sandbox")
    for name in (
        "CLIENT_KEY", "CLIENT_SECRET", "SANDBOX_CLIENT_KEY", "SANDBOX_CLIENT_SECRET", "PROD_CLIENT_KEY",
        "PROD_CLIENT_SECRET", "REDIRECT_URI", "PROD_REDIRECT_URI",
    ):
        monkeypatch.setenv(f"TIKTOK_ORGANIC_{name}", "")
