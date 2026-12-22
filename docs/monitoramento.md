# Monitoramento

Responde a duas perguntas: **o site está bem?** e, se não estiver, **onde está o problema?** O código fica no app `observability`. O registro de quem fez o quê está em [auditoria.md](auditoria.md).

## Do sintoma à causa

1. O painel (`/admcc/monitoramento/`) ou o Prometheus mostra que algo mudou: mais erros, lentidão, falhas de login.
2. O log mostra quais requisições: filtre por `status`, `slow` ou `route`.
3. O `request_id` da linha junta tudo o que aquela requisição fez, no log e na auditoria. É o mesmo código que a pessoa vê na página de erro 500 e no cabeçalho `X-Request-ID`.

## Logs

Em produção, cada linha é um objeto JSON:

```json
{"time": "2026-12-22T20:08:04+00:00", "level": "INFO", "logger": "cineclub.access", "request_id": "191b848b…", "method": "GET", "route": "posts/<int:post_id>/", "status": 200, "duration_ms": 42, "db_queries": 9, "db_ms": 11, "user_id": 7}
```

```bash
# Requisições com erro ou lentas
docker compose -f docker-compose.production.yml logs --no-log-prefix django | grep '^{' | jq 'select(.status >= 500 or .slow)'
# Tudo de uma requisição
docker compose -f docker-compose.production.yml logs --no-log-prefix django | grep <request_id>
```

- O log de acesso do Gunicorn e o do Uvicorn estão desligados: eles gravam o caminho completo, com o token do link de recuperação de senha e o ticket do WebSocket.
- Uma requisição a partir de `DJANGO_SLOW_REQUEST_MS` (1000 ms) sai como `WARNING`.
- Cada container guarda no máximo 5 arquivos de 10 MB. Para guardar por mais tempo, envie o log a outro lugar.

## Métricas

`/metrics` segue os quatro sinais do livro de SRE do Google: latência, tráfego, erros e saturação [1].

| Métrica | Mostra |
|---|---|
| `cineclub_http_requests_total` | Tráfego e erros, por método, rota e status |
| `cineclub_http_request_duration_seconds` | Latência, por método e rota |
| `cineclub_http_requests_in_progress` | Saturação: requisições ao mesmo tempo, comparadas com `WEB_CONCURRENCY` |
| `cineclub_http_request_db_queries` | Consultas ao banco por requisição (acusa N+1) |
| `cineclub_tmdb_request_duration_seconds` | Tempo e falhas da TMDB |
| `cineclub_tmdb_cache_total` | Acertos do cache da TMDB |
| `cineclub_websocket_connections` | Conexões de tempo real abertas |
| `cineclub_realtime_publish_failures_total` | Eventos que o Redis não recebeu |
| `cineclub_audit_events_total` | Eventos de auditoria, por ação e resultado |

- Os rótulos nunca levam id, usuário ou caminho completo: cada valor novo cria uma série na memória do Prometheus [2].
- Com vários processos, os números são somados. O serviço `websocket` tem o próprio `/metrics`, na porta 8001.
- Os contadores voltam a zero quando o container reinicia, o que o Prometheus já espera.

## Saúde

| Endereço | Pergunta | Quem usa |
|---|---|---|
| `/healthz/` | O container está vivo? | Docker, que o reinicia se não |
| `/readyz/` | Banco, cache e tempo real respondem? | Monitor externo e conferência depois do deploy |

São separados porque reiniciar o Django não conserta um Redis fora do ar.

## Fontes

1. Google. [Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/), *Site Reliability Engineering*.
2. Prometheus. [Metric and label naming](https://prometheus.io/docs/practices/naming/).
3. OWASP. [A09:2021 Security Logging and Monitoring Failures](https://owasp.org/Top10/2021/A09_2021-Security_Logging_and_Monitoring_Failures/).
