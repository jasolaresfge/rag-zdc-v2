"""
Conftest global. Inyecta variables de entorno mínimas ANTES de que pydantic
cargue Settings, para que los tests no requieran un .env real.
"""
import os

_DEFAULTS = {
    "OPENAI_API_KEY": "test-openai",
    "COLIVARA_API_KEY": "test-colivara",
    "SQL_SERVER_HOST": "localhost",
    "SQL_SERVER_DATABASE": "test_db",
    "SQL_SERVER_USER": "sa",
    "SQL_SERVER_PASSWORD": "test",
}

for k, v in _DEFAULTS.items():
    os.environ.setdefault(k, v)
