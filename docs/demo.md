# Demonstração da auditoria e do monitoramento

A branch `demo` sobe um ambiente à parte, com banco, Prometheus e Grafana próprios. **Todos os dados são fictícios.** Nada toca no seu banco local, e as portas só abrem neste computador. Esta branch não deve entrar na `develop`.

## Subir

```bash
git switch demo
make demo-up      # a primeira vez demora mais, por causa do build
```

| O quê | Endereço | Acesso |
|---|---|---|
| Site | http://localhost:8010 | `demo@cineclub.com` / `cineclub123` |
| Admin | http://localhost:8010/admcc/ | superadmin `superdemo` / `cineclub123` |
| Admin, sem ser superadmin | http://localhost:8010/admcc/ | `moderador` / `cineclub123` |
| Grafana | http://localhost:3010/d/cineclub | sem senha |
| Alertas | http://localhost:9091/alerts | sem senha |
| Caixa de e-mails | http://localhost:8027 | sem senha |

`make demo-down` derruba tudo e **apaga os dados da demo**. Para atualizar as datas, rode `make demo-down` e `make demo-up` no dia da apresentação.

## Roteiro sugerido (uns 8 minutos)

1. **Cadastro com código.** Crie uma conta em http://localhost:8010, abra a caixa de e-mails e use o código. Erre uma vez, para aparecer depois na trilha.
2. **Recuperação de senha.** Saia, clique em "Esqueci minha senha" e use o código novo.
3. **Painel.** Entre no admin como `superdemo`, abra Monitoramento e escolha 30 dias. Há dois picos de falhas de login: um há 12 dias e outro há 2.
4. **Investigação.** Em "Origem das falhas de login", clique em `203.0.113.66`: a trilha mostra as 140 tentativas e o limite barrando o robô.
5. **Rastreabilidade.** Abra um evento e mostre autor, IP, navegador e id da requisição.
6. **Trilha inviolável.** Clique em "Conferir integridade": está íntegra. Rode `make demo-tamper`, que muda um registro direto no banco, e confira de novo: o evento adulterado é apontado. `make demo-restore` desfaz.
7. **Só o superadmin.** Entre como `moderador`: a trilha e o painel não aparecem, e o endereço direto responde 403.
8. **Grafana.** Escolha as últimas 24 horas. A cada 5 horas há uma queda simulada, com erros, lentidão e falhas da TMDB ao mesmo tempo.

## De onde vêm os dados

- **Auditoria:** `demo/story.py` gera 90 dias de eventos, marcados com `"demo": true` nos detalhes. Os IPs são dos blocos reservados para documentação (RFC 5737).
- **Métricas:** `demo/exporter.py` calcula valores a partir do horário. O que você fizer no site da demo entra na auditoria, mas **não** no Grafana.
- Os comandos se recusam a rodar em outro banco que não o `cineclub_demo`.
