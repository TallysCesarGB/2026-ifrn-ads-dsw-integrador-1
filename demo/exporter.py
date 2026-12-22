"""Métricas fictícias para o Prometheus da demo, sem depender do Django.

Todo valor é uma função do horário. Assim o histórico gerado de uma vez
(`--history`) e a coleta ao vivo formam uma linha só, sem degrau.

    python -m demo.exporter                    # serve em :9200
    python -m demo.exporter --history 48       # últimas 48 h, em OpenMetrics
"""

import argparse
import math
import sys
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

PORT = 9200
INSTANCE = f"demo-metrics:{PORT}"
STEP = 60
DAY = 86_400
EPOCH = 1_767_225_600  # 01/01/2026: início da contagem

# método, rota, requisições por segundo, mediana em segundos, consultas ao banco
ROUTES = (
    ("GET", "", 1.4, 0.09, 14),
    ("GET", "filme/<media_type:media_type>/<int:tmdb_id>/", 0.8, 0.16, 9),
    ("GET", "accounts/perfil/<str:username>/", 0.5, 0.07, 11),
    ("GET", "api/v1/films/search/", 0.6, 0.22, 1),
    ("GET", "api/v1/feed/", 0.7, 0.08, 8),
    ("POST", "posts/<int:post_id>/curtir/", 0.4, 0.04, 5),
    ("POST", "accounts/login/", 0.12, 0.31, 6),
    ("POST", "accounts/conta/ativar/", 0.02, 0.06, 7),
)
HTTP_BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)
QUERY_BUCKETS = (1, 5, 10, 20, 50, 100)
TMDB_BUCKETS = (0.1, 0.25, 0.5, 1, 2.5, 5, 10)
SPREAD = 0.6  # dispersão da lognormal

# Incidentes que se repetem: (a cada, começa em, dura), em segundos.
OUTAGE = (5 * 3600, 2 * 3600, 14 * 60)
ATTACK = (7 * 3600, 3 * 3600, 12 * 60)
MAIL_FAILURE = (11 * 3600, 6 * 3600, 6 * 60)


def wave(t):
    """Fator de tráfego: pico às 21 h de Brasília, vale de manhã cedo."""
    return 1 + 0.6 * math.cos(2 * math.pi * (t - DAY) / DAY)


def total(t):
    """Integral de `wave` desde o início: segundos de tráfego acumulado."""
    amplitude = 0.6 * DAY / (2 * math.pi)
    phase = 2 * math.pi / DAY
    return (t - EPOCH) + amplitude * (math.sin(phase * t) - math.sin(phase * EPOCH))


def during(t, incident):
    """Segundos já passados dentro do incidente, somando as repetições."""
    period, start, length = incident
    elapsed = t - EPOCH
    inside = min(max(elapsed % period - start, 0), length)
    return elapsed // period * length + inside


def active(t, incident):
    period, start, length = incident
    return start <= (t - EPOCH) % period < start + length


def below(limit, median):
    """Parte das observações abaixo do limite, numa lognormal."""
    return 0.5 * (1 + math.erf(math.log(limit / median) / (SPREAD * math.sqrt(2))))


def histogram(name, labels, buckets, groups):
    """`groups`: pares (quantidade, mediana). Normal e incidente se somam."""
    for limit in buckets:
        value = sum(count * below(limit, median) for count, median in groups)
        yield f"{name}_bucket", {**labels, "le": str(float(limit))}, int(value)
    count = int(sum(count for count, _ in groups))
    yield f"{name}_bucket", {**labels, "le": "+Inf"}, count
    yield f"{name}_count", labels, count
    mean = math.exp(SPREAD**2 / 2)
    yield f"{name}_sum", labels, round(sum(c * m * mean for c, m in groups), 3)


def http_samples(t):
    seconds, broken = total(t), during(t, OUTAGE)
    for method, route, rate, median, queries in ROUTES:
        labels = {"method": method, "route": route}
        normal = rate * seconds
        # As lentas se somam às normais: subtrair faria um contador diminuir.
        slow = rate * broken
        requests = normal + slow
        attack = 0.5 * during(t, ATTACK) if route == "accounts/login/" else 0
        name = "cineclub_http_requests_total"
        errors = 0.22 * slow + 0.001 * requests
        denied = 0.015 * requests + attack
        yield name, {**labels, "status": "200"}, int(requests)
        yield name, {**labels, "status": "404"}, int(0.02 * requests)
        yield name, {**labels, "status": "429"}, int(denied)
        yield name, {**labels, "status": "500"}, int(errors)
        yield from histogram(
            "cineclub_http_request_duration_seconds",
            labels,
            HTTP_BUCKETS,
            [(normal, median), (slow, median * 9)],
        )
        yield from histogram(
            "cineclub_http_request_db_queries",
            {"route": route},
            QUERY_BUCKETS,
            [(requests, queries)],
        )
    busy = wave(t) * (1.2 + 0.5 * math.sin(t / 97))
    if active(t, OUTAGE):
        busy += 6
    yield "cineclub_http_requests_in_progress", {}, max(0, round(busy))


def other_samples(t):
    seconds, broken = total(t), during(t, OUTAGE)
    tmdb = "cineclub_tmdb_request_duration_seconds"
    yield from histogram(
        tmdb,
        {"outcome": "ok"},
        TMDB_BUCKETS,
        [(0.35 * seconds, 0.3)],
    )
    yield from histogram(
        tmdb,
        {"outcome": "error"},
        TMDB_BUCKETS,
        [(0.003 * seconds + 0.3 * broken, 4)],
    )
    yield "cineclub_tmdb_cache_total", {"result": "hit"}, int(1.6 * seconds)
    yield "cineclub_tmdb_cache_total", {"result": "miss"}, int(0.35 * seconds)
    for action, outcome, value in (
        ("auth.login", "success", 0.012 * seconds),
        ("auth.logout", "success", 0.004 * seconds),
        ("auth.login_failed", "failure", 0.001 * seconds + 0.12 * during(t, ATTACK)),
        ("auth.code_rejected", "failure", 0.0004 * seconds),
        ("account.created", "success", 0.0009 * seconds),
        ("account.activated", "success", 0.0008 * seconds),
        ("access.denied", "denied", 0.0007 * seconds),
        ("data.created", "success", 0.006 * seconds),
    ):
        labels = {"action": action, "outcome": outcome}
        yield "cineclub_audit_events_total", labels, int(value)
    for kind, rate in (("activation", 0.0011), ("password_reset", 0.0005)):
        failed = 0.02 * during(t, MAIL_FAILURE)
        name = "cineclub_emails_total"
        yield name, {"kind": kind, "outcome": "ok"}, int(rate * seconds)
        yield name, {"kind": kind, "outcome": "error"}, int(failed)
    yield "cineclub_realtime_publish_failures_total", {}, 0


def websocket_samples(t):
    open_now = 24 * wave(t) + 4 * math.sin(t / 410) + 2 * math.sin(t / 53)
    yield "cineclub_websocket_connections", {}, max(0, round(open_now))
    yield "cineclub_realtime_publish_failures_total", {}, 0


JOBS = {
    "django": lambda t: [*http_samples(t), *other_samples(t)],
    "websocket": lambda t: [*websocket_samples(t)],
}


def family_of(name):
    for suffix in ("_bucket", "_count", "_sum"):
        if name.endswith(suffix):
            return name.removesuffix(suffix), "histogram"
    return name, "counter" if name.endswith("_total") else "gauge"


def line(name, labels, value, when=None):
    # O texto dos rótulos é nosso e não tem aspas nem barras a escapar.
    text = ",".join(f'{key}="{val}"' for key, val in labels.items())
    stamp = "" if when is None else f" {when}"
    return f"{name}{{{text}}} {value}{stamp}"


def scrape(job, t):
    families = defaultdict(list)
    for name, labels, value in JOBS[job](t):
        families[family_of(name)].append(line(name, labels, value))
    out = []
    for (family, kind), lines in families.items():
        out += [f"# TYPE {family} {kind}", *lines]
    return "\n".join(out) + "\n"


def history(hours, now, out):
    """Arquivo para o `promtool tsdb create-blocks-from openmetrics`."""
    end = int(now) // STEP * STEP
    times = range(end - hours * 3600, end + 1, STEP)
    series: defaultdict = defaultdict(lambda: defaultdict(list))
    for job, samples in JOBS.items():
        extra = {"job": job, "instance": INSTANCE}
        for t in times:
            for name, labels, value in [*samples(t), ("up", {}, 1)]:
                full = {**labels, **extra}
                key = (name, tuple(full.items()))
                series[family_of(name)][key].append(line(name, full, value, t))
    for (family, kind), by_series in series.items():
        # No OpenMetrics, a família do contador não leva o `_total`.
        out.write(f"# TYPE {family.removesuffix('_total')} {kind}\n")
        for lines in _grouped(kind, by_series):
            out.write("\n".join(lines) + "\n")
    out.write("# EOF\n")


def _grouped(kind, by_series):
    """O OpenMetrics pede as faixas de um histograma juntas, por horário."""
    if kind != "histogram":
        return by_series.values()
    groups = defaultdict(list)
    for (_, labels), lines in by_series.items():
        groups[tuple(kv for kv in labels if kv[0] != "le")].append(lines)
    return [
        [text for moment in zip(*columns, strict=True) for text in moment]
        for columns in groups.values()
    ]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        job = self.path.strip("/")
        if job not in JOBS:
            self.send_error(404)
            return
        body = scrape(job, time.time()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=int, metavar="HORAS")
    options = parser.parse_args()
    if options.history:
        history(options.history, time.time(), sys.stdout)
    else:
        ThreadingHTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
