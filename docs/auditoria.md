# Auditoria e rastreabilidade

Responde a quatro perguntas sobre qualquer ação importante: **quem** fez, **o quê**, **quando** e **de onde**, com o resultado (sucesso, falha ou negado). É o conjunto mínimo que a OWASP pede para um evento de segurança [1]. O código fica no app `audit`.

## O que é registrado

| Evento | Quando |
|---|---|
| `auth.login`, `auth.logout` | Entrada e saída pelo site, pela API e pelo admin |
| `auth.login_failed` | Senha errada ou e-mail sem conta |
| `auth.password_changed`, `auth.password_reset_requested` | Troca e recuperação de senha |
| `auth.code_rejected` | Código do e-mail errado (sem guardar o que foi digitado) |
| `account.activated` | Conta ativada pelo código do e-mail |
| `account.created`, `account.updated`, `account.deleted` | Conta, perfil, privacidade e bloqueios |
| `permission.changed` | `is_staff`, `is_superuser`, grupos e permissões |
| `data.created`, `data.updated`, `data.deleted` | Indicações, comentários e mensagens do fórum; no admin, também curtidas, follows, notas, listas e conversas |
| `access.denied`, `access.limit_exceeded` | Respostas `403` e `429`, no máximo uma por minuto para a mesma origem e rota |
| `admin.viewed` | Páginas do admin abertas |
| `audit.exported`, `audit.purged` | Exportação e descarte da própria trilha |

**O que fica de fora, de propósito:** mensagens privadas e notificações, e curtidas, follows, notas e listas no uso comum. A OWASP alerta para o excesso de registros, que esconde os problemas reais [1], e esses dados formariam um histórico de comportamento sem necessidade.

**O que nunca é guardado:** senhas, tokens e textos (comentário, bio, mensagem). O e-mail aparece mascarado (`t***@ifrn.edu.br`). Em `audit/registry.py`, só os campos listados em `plain` têm o valor guardado; qualquer outro, inclusive um campo novo, aparece apenas como "alterado".

## Rastrear uma requisição

Toda resposta traz `X-Request-ID`, com 32 dígitos hexadecimais, o formato do `trace-id` do W3C Trace Context [2]. O mesmo valor está nos eventos de auditoria e na página de erro 500. Para investigar, cole o id na busca de "Eventos de auditoria" no admin. O id é sempre gerado pelo servidor: aceitar o do cliente permitiria forjá-lo.

## Por que dá para confiar na trilha

1. **Mesma transação.** O evento entra na transação da requisição: ou a ação e o registro são confirmados, ou nenhum dos dois. As recusas são gravadas depois da resposta, porque o DRF desfaz a transação nesses casos.
2. **Só inclusão.** O modelo e um trigger no PostgreSQL recusam `UPDATE` e `DELETE`.
3. **Encadeamento.** Cada evento guarda o HMAC-SHA256 do próprio conteúdo com o hash do anterior, a construção de Schneier e Kelsey [3]. Mudar ou apagar um evento quebra a cadeia dali em diante. O AWS CloudTrail e o seu arquivo de resumo assinado seguem a mesma ideia [4].

### Limites conhecidos

- **Fim da cadeia:** apagar só os *últimos* eventos não quebra nenhum elo. Cada selo também sai no log (`cineclub.audit`, com número e hash). Guarde esse log em outro lugar e confira com `audit_verify --expected-head <hash>`.
- **Quem tem a chave e o banco** consegue refazer a cadeia. Por isso `DJANGO_AUDIT_HMAC_KEY` não deve ficar no backup do banco.
- **Mudanças sem sinal:** `QuerySet.update()`, `bulk_create()` e SQL direto não geram evento.
- **Verificação linear:** `audit_verify` lê a trilha inteira. Árvores de Merkle, como as de Crosby e Wallach [5], verificam em tempo logarítmico, mas não compensam neste volume.

## Alternativas avaliadas

| Biblioteca | Por que não |
|---|---|
| django-simple-history | Copia o registro inteiro a cada mudança, inclusive os textos, contra a minimização da LGPD |
| django-auditlog | Guarda só mudanças de modelo: não cobre login, recusas nem consultas, e não detecta adulteração |
| django-pghistory | Triggers pegam até SQL direto, mas o histórico é por modelo e também sem prova de integridade |

## Privacidade e prazo de guarda

- O padrão é de **seis meses** (`DJANGO_AUDIT_RETENTION_DAYS=184`), a referência do art. 15 do Marco Civil da Internet para registros de acesso [6]. A obrigação legal vale para empresas com fins econômicos; aqui o prazo serve de parâmetro.
- Depois da exclusão da conta, os eventos dela ficam até o fim do prazo, sem nenhum texto que a pessoa escreveu. A página de exclusão avisa disso.
- Cada pessoa vê o que há sobre a própria conta em `/accounts/conta/atividade/` ou `GET /api/v1/auth/activity/`, como no registro de segurança do GitHub [7]. O nome e o IP de terceiros não aparecem, exceto o IP das tentativas de login que falharam.

## Operação

```bash
make manage a=audit_verify                    # confere a cadeia; sai com erro se houver adulteração
make manage a="audit_purge --dry-run"         # quantos eventos venceram
make manage a=audit_purge                     # descarta os vencidos e registra o descarte
```

Em produção, agende os dois no `cron` do servidor. O projeto não faz isso sozinho:

```cron
0 3 * * * cd /caminho/do/projeto && docker compose -f docker-compose.production.yml exec -T django python manage.py audit_verify
30 3 * * 0 cd /caminho/do/projeto && docker compose -f docker-compose.production.yml exec -T django python manage.py audit_purge
```

Defina `DJANGO_AUDIT_HMAC_KEY` antes do primeiro uso: trocar a chave depois faz a verificação acusar todos os eventos antigos.

**Quem vê:** só o superadmin (`is_superuser`), tanto a trilha quanto o painel de monitoramento. Não há permissão para dar a outra pessoa. Um funcionário (`is_staff`) que edita usuários não consegue se promover nem mexer na conta de um superadmin. Cada pessoa vê apenas os acessos da própria conta, em "Atividade da conta".

## Fontes

1. OWASP. [Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
2. W3C. [Trace Context](https://www.w3.org/TR/trace-context/).
3. Schneier, B.; Kelsey, J. [Secure Audit Logs to Support Computer Forensics](https://www.schneier.com/academic/archives/1999/05/secure_audit_logs_to.html). ACM TISSEC, 1999.
4. AWS. [Validating CloudTrail log file integrity](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-log-file-validation-intro.html).
5. Crosby, S.; Wallach, D. [Efficient Data Structures for Tamper-Evident Logging](https://www.usenix.org/legacy/event/sec09/tech/full_papers/crosby.pdf). USENIX Security, 2009.
6. Brasil. Lei nº 12.965/2014 (Marco Civil da Internet), art. 15, e Lei nº 13.709/2018 (LGPD), arts. 6º, 15, 16 e 18.
7. GitHub. [Reviewing your security log](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/reviewing-your-security-log).
