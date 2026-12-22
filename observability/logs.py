"""Formatos de log. Os dois trazem o `request_id`, o mesmo do `X-Request-ID`
e da trilha de auditoria: com ele se junta tudo o que uma requisição fez."""

import json
import logging
from datetime import UTC
from datetime import datetime

from audit.context import get_request_id

# O que o `logging` já põe em todo registro; o resto veio de `extra=`.
_STANDARD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "request_id"}
# O django.request anexa a requisição inteira, com cookies e corpo.
_SKIPPED = _STANDARD | {"request"}


class ContextFormatter(logging.Formatter):
    """Texto, para ler no terminal. Use `%(request_id)s` no formato."""

    def format(self, record):
        record.request_id = get_request_id() or "-"
        return super().format(record)


class JsonFormatter(logging.Formatter):
    """Um objeto JSON por linha, que qualquer coletor de logs sabe filtrar."""

    def format(self, record):
        data = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "process": record.process,
        }
        if request_id := get_request_id():
            data["request_id"] = request_id
        data |= {k: v for k, v in vars(record).items() if k not in _SKIPPED}
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)
