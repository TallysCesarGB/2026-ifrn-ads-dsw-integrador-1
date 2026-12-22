# 🎬 CineClub

[English](README.md) | **Português**

Rede social para cinéfilos: indique filmes e séries, siga outras pessoas, curta, comente e avalie títulos, com dados do catálogo vindos da [TMDB](https://www.themoviedb.org/).

> **Branch `demo`.** Só para apresentação, com dados fictícios de auditoria e monitoramento: rode `make demo-up` e siga [docs/demo.md](docs/demo.md). Não faça o merge dela na `develop`.

[![CI](https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1/actions/workflows/ci.yml/badge.svg)](https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1/actions)
[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Projeto Integrador I do curso de **Análise e Desenvolvimento de Sistemas** do **IFRN — Campus Pau dos Ferros**.

<p align="center">
  <img src="docs/images/demo.gif" alt="Navegação pelo CineClub: feed, curtir, salvar, fórum do filme, lista e busca de pessoas" width="800">
</p>

## Telas

| Feed | Página do título |
|---|---|
| ![Feed com os top 10 e as indicações de quem você segue](docs/images/feed.png) | ![Página do filme com nota da comunidade, trailer e onde assistir](docs/images/filme.png) |
| **Fórum do filme** | **Minha lista** |
| ![Fórum de um filme com mensagens e respostas](docs/images/forum.png) | ![Lista de títulos salvos para assistir](docs/images/lista.png) |
| **Perfil** | **Top 10 em stories** |
| ![Perfil com indicações, seguidores e botão de salvos](docs/images/perfil.png) | ![Ranking de filmes em formato de stories](docs/images/stories.png) |

No celular:

<p align="center">
  <img src="docs/images/celular-feed.png" alt="Feed no celular" width="240">
  <img src="docs/images/celular-filme.png" alt="Página do filme no celular" width="240">
  <img src="docs/images/celular-lista.png" alt="Minha lista no celular" width="240">
</p>

As imagens usam os dados de demonstração do projeto.

## Autor

Tallys Cesar Gurgel Batista

## Funcionalidades

- Cadastro e login por e-mail e senha; perfil com foto, bio e contadores; ativar a conta e recuperar a senha com código por e-mail; trocar a senha e excluir a conta.
- Seguir e deixar de seguir usuários; busca de pessoas na barra do topo, em todas as páginas; lista de seguidores e seguindo em popup no perfil.
- Salvar títulos para assistir em "Minha lista", marcar como assistido e ver os assistidos (só você vê a sua).
- Fórum por filme/série, aberto a todos os usuários (não só a quem se segue), com respostas.
- Indicar filmes e séries (busca na TMDB) com comentário; título e pôster são confirmados no servidor pela TMDB.
- Feed das pessoas seguidas, com curtidas, comentários e recomendações: o post que alguém que você segue recomenda aparece no seu feed com "@fulano recomendou".
- Página do título com sinopse, elenco, trailer e onde assistir no Brasil.
- Notas de 1 a 10 e média da comunidade.
- Rankings em formato de *stories*: em alta no Brasil e no mundo, lançamentos, mais indicados e mais bem avaliados no CineClub.
- Chat privado em tempo real: envie uma indicação (um post ou qualquer título) no privado e converse, com "digitando…", "visto", apagar para todos e uma opção de quem pode te mandar mensagem; bloqueio de usuários.
- Notificações em tempo real (novo seguidor, curtida, comentário, recomendação, resposta no fórum) com contador na barra do topo.
- API REST com JWT e documentação OpenAPI (Swagger e Redoc).

## Arquitetura

O CineClub é um **monolito Django** gerado com o [cookiecutter-django](https://github.com/cookiecutter/cookiecutter-django). Uma única aplicação atende o site (Django Templates + JavaScript sem frameworks, autenticado por sessão) e a API REST (Django REST Framework, autenticada por JWT).

```mermaid
flowchart LR
    U[Usuário<br/>navegador] -- sessão --> APP
    C[Cliente externo<br/>app ou script] -- JWT --> APP
    A[Administrador] -- /admcc/ --> APP

    subgraph APP[Aplicação Django]
        ACC[accounts<br/>contas e seguidores]
        POS[posts<br/>indicações e feed]
        RAT[ratings<br/>notas e médias]
        FIL[films<br/>catálogo TMDB]
        FOR[forum<br/>discussão por título]
        WAT[watchlist<br/>salvos e assistidos]
    end

    APP -- ORM --> DB[(PostgreSQL 19)]
    FIL -- HTTP + cache --> TMDB[API da TMDB]
```

| App | Responsabilidade | Tabelas |
|---|---|---|
| `accounts` | Perfil (`Profile`), seguir (`Follow`), login, cadastro e API de usuários | `Profile`, `Follow`, `EmailCode` |
| `posts` | Indicações, curtidas, comentários, recomendações, feed | `Post`, `Like`, `Comment`, `Recommendation` |
| `films` | Camada de serviço da TMDB (busca, detalhes, trailer, streaming, rankings) com cache | nenhuma |
| `forum` | Fórum de cada filme/série, com respostas | `ForumMessage` |
| `watchlist` | Lista para assistir e assistidos | `WatchlistItem` |
| `ratings` | Notas dos usuários por título | `Rating` |
| `chat` | Chat privado: conversas, mensagens, regras de privacidade | `Conversation`, `ConversationMember`, `Message` |
| `notifications` | Notificações geradas pelas ações | `Notification` |
| `audit` | Trilha de auditoria: quem fez o quê, quando e de onde | `AuditEvent` |
| `observability` | Logs, métricas, prontidão e painel de monitoramento | nenhuma |
| `realtime` | WebSocket (consumer do Channels, autenticação, publicação depois do commit) | nenhuma |
| `cineclub.users` | Modelo de usuário do template (`users.User`) | `User` |

Os dados de filmes e séries não são guardados no banco: são consultados na TMDB e mantidos em cache.


### Tempo real: chat privado e notificações

Mensagens privadas e notificações chegam **na hora, por WebSocket** (Django Channels), sem polling. Gravar e entregar são etapas separadas de propósito:

```mermaid
sequenceDiagram
    participant A as Quem envia (navegador)
    participant G as Gunicorn (WSGI)
    participant DB as PostgreSQL
    participant R as Redis (channel layer)
    participant W as serviço websocket (Uvicorn, ASGI)
    participant B as Quem recebe (navegador)
    B->>W: wss://<host>/ws/ (cookie de sessão, Origin conferido)
    A->>G: POST /api/v1/conversations/<id>/messages/ (client_id)
    G->>DB: valida, limita a taxa, grava
    G-->>R: depois do commit: evento no grupo user.<id>
    R-->>W: evento
    W-->>B: {"type": "message", ...}
    Note over B,W: ao reconectar, a página busca o que perdeu: ?after=<último id>
```

- **Tudo passa pela API REST** (validação, limite de requisições, permissões); o WebSocket só entrega eventos publicados **depois do commit**. Ninguém recebe mensagem que não foi gravada, e o socket nunca é a única fonte da verdade.
- **Uma conexão por aba**, multiplexada (mensagens, notificações, "digitando…", "visto"), no grupo `user.<id>` da pessoa. O cliente reconecta com espera exponencial e aleatória e ressincroniza pela API.
- **Serviço ASGI separado**: o Gunicorn continua servindo as páginas; as conexões longas ficam no serviço `websocket` (Uvicorn), e o Traefik manda só `/ws/` para ele. Os dois conversam pelo Redis.
- **Segurança**: `AllowedHostsOriginValidator` (impede que outro site abra o WebSocket com o seu cookie), sessão no site e, para clientes da API, um **ticket de uso único de 30 s** (`POST /api/v1/realtime/ticket/`) em vez do JWT na URL.
- **Envio idempotente**: cada mensagem leva um `client_id`; reenviar depois de uma falha de rede não duplica.
- **Privacidade**: por padrão, só quem você segue pode começar uma conversa com você (página Privacidade: qualquer pessoa / quem eu sigo / ninguém); bloquear desfaz os follows nas duas direções e corta mensagens e notificações. Mensagens privadas não aparecem no admin.
- **Notificações** (novo seguidor, curtida, comentário, recomendação, resposta no fórum) saem de sinais nos modelos, então site e API se comportam igual; desfazer a curtida ou o follow retira a notificação, e repetir não empilha duplicadas.
## Stack

| Camada | Tecnologia |
|---|---|
| Linguagem e framework | Python 3.14, Django 6.1 |
| Admin | django-jazzmin |
| API | Django REST Framework, SimpleJWT, drf-spectacular |
| Interface | Django Templates, CSS e JavaScript sem frameworks |
| Banco de dados | PostgreSQL 19 |
| Ambiente | Docker Compose, uv, WhiteNoise, Gunicorn (produção) |
| Qualidade | pytest, pytest-django, pytest-mock, pre-commit (ruff, djLint), GitHub Actions |
| Dados externos | API v3 da TMDB |

## Estrutura do repositório

```text
.
├── config/                  # settings (base, local, production, test) e urls.py
├── cineclub/
│   ├── users/               # modelo de usuário do template
│   ├── templates/           # templates do site
│   └── static/              # css/, js/, fontes e imagens
├── accounts/                # contas, perfis e seguidores
├── posts/                   # indicações e feed (+ comando seed_demo_data)
├── films/                   # integração com a TMDB
├── ratings/                 # avaliações
├── forum/                   # fórum de cada filme/série
├── watchlist/               # salvos para assistir e assistidos
├── chat/                    # chat privado
├── notifications/           # notificações
├── audit/                   # trilha de auditoria
├── observability/           # logs, métricas e painel
├── realtime/                # WebSocket (Channels) e config/asgi.py
├── docs/images/             # capturas de tela e o GIF de demonstração deste README
├── fixtures/demo_data.json  # dados de demonstração
├── compose/                 # Dockerfiles de desenvolvimento e produção
├── .envs/                   # variáveis de ambiente por ambiente
├── docker-compose.local.yml
├── docker-compose.production.yml
├── Makefile                 # atalhos de comandos (`make` lista todos)
├── pyproject.toml / uv.lock # dependências
├── conftest.py              # fixtures de teste compartilhadas
└── manage.py
```

## Rodando localmente com Docker

Pré-requisitos: Git, [Docker Desktop](https://docs.docker.com/get-docker/) e [pre-commit](https://pre-commit.com/).

Com a chave da TMDB configurada (passo 2), `make local` faz os passos 3 e 4 de uma vez. O passo a passo completo:

```bash
# 1. Clonar e instalar os hooks de formatação
git clone https://github.com/TallysCesarGB/2026-ifrn-ads-dsw-integrador-1.git cineclub
cd cineclub
pre-commit install

# 2. Configurar a chave da TMDB (gratuita em https://www.themoviedb.org/settings/api)
cp .envs/.local/.tmdb.example .envs/.local/.tmdb
# edite .envs/.local/.tmdb e preencha TMDB_READ_ACCESS_TOKEN (ou, como alternativa, TMDB_API_KEY)

# 3. Buildar e subir o Django, o serviço WebSocket (porta 8001), o PostgreSQL e o Redis
export COMPOSE_FILE=docker-compose.local.yml
docker compose build
docker compose up -d

# 4. Criar as tabelas e carregar os dados de demonstração
docker compose run --rm django python manage.py migrate
docker compose run --rm django python manage.py loaddata fixtures/demo_data.json

# 5. (opcional) Criar um superusuário para o /admcc/
docker compose run --rm django python manage.py createsuperuser
```

Acesse **http://localhost:8000**. Usuário de demonstração: **demo@cineclub.com** / **cineclub123** (os demais usuários da fixture usam a senha `senha123456`).

> ⚠️ A chave da TMDB fica só em `.envs/.local/.tmdb`, que está no `.gitignore`. Nunca a coloque em `.envs/.local/.django`, que é versionado.

> Se alternar entre branches, mantenha uma cópia local de `.envs/.local/.tmdb` fora do repositório enquanto alguma branch ainda versionar esse caminho. O Git pode remover ou substituir o arquivo ao trocar de branch; depois, restaure a cópia em `.envs/.local/.tmdb`.

### Problemas comuns

**Django tenta conectar em `localhost:5432`.** O `config/settings/base.py` usa `DATABASE_URL` sempre que essa variável existe, e ela tem prioridade sobre `POSTGRES_HOST=postgres`. Não defina `DATABASE_URL` em nenhum arquivo de `.envs/.local/`. O `docker-compose.local.yml` já força `DATABASE_URL` vazia no container django para evitar isso.

**Postgres não sobe: "in 18+, these Docker images are configured to store database data in a format..."** O volume foi criado com uma versão maior anterior do PostgreSQL (16 ou 18) e a imagem agora é a 19. Uma versão maior não abre os dados de outra: é preciso fazer um dump com a versão antiga e restaurar na nova. O log da 19 mostra onde estão os dados antigos:

- `there appears to be PostgreSQL data in: /var/lib/postgresql/18/docker`: o volume é da **18**;
- sem essa linha (dados direto em `/var/lib/postgresql`): o volume é da **16**.

Para migrar mantendo os dados:

```bash
export COMPOSE_FILE=docker-compose.local.yml
VOLUME=cineclub_cineclub_local_postgres_data
docker compose down
# 1. Dump com um Postgres temporário da versão antiga sobre o volume antigo
#    Volume da 18:
docker run -d --name pg_dump_antigo --env-file .envs/.local/.postgres \
  -v $VOLUME:/var/lib/postgresql postgres:18
#    Volume da 16 (use este no lugar do comando acima):
# docker run -d --name pg_dump_antigo --env-file .envs/.local/.postgres \
#   -e PGDATA=/var/lib/postgresql -v $VOLUME:/var/lib/postgresql postgres:16
docker exec pg_dump_antigo pg_isready   # repita até responder "accepting connections"
docker exec pg_dump_antigo pg_dumpall -U <POSTGRES_USER> > backup_pg.sql
docker rm -f pg_dump_antigo
# 2. Recriar só o volume do banco (apaga os dados antigos; confira o backup antes)
docker volume rm $VOLUME
docker compose up -d postgres
# 3. Restaurar antes de subir o Django (erros de "already exists" são esperados)
docker compose exec -T postgres psql -U <POSTGRES_USER> -d postgres < backup_pg.sql
docker compose up -d
```

Se não precisar dos dados, basta `docker compose down -v`, depois `up -d` e o `migrate`.

Em produção, o procedimento é o mesmo, com `COMPOSE_FILE=docker-compose.production.yml`, `.envs/.production/.postgres` e o volume `cineclub_production_postgres_data` (confira o nome com `docker volume ls`). Faça antes um backup com `docker compose exec postgres backup`.

O Dependabot não propõe mais saltos de versão maior do Postgres (veja `.github/dependabot.yml`). Para atualizar, mude a versão em `compose/production/postgres/Dockerfile` à mão e siga os passos acima.

### Atalhos com `make`

O `make` já vem no macOS e no Linux, sem instalar nada. Na raiz do projeto:

```bash
make local              # checa Docker e TMDB, builda, sobe, migra e carrega a demo se o banco estiver vazio
make                    # lista todos os comandos
make logs s=django      # logs de um serviço
make monitoring         # sobe também o Prometheus e o Grafana
make down               # derruba os containers (mantém o banco)
make test a="films -x"  # testes com argumentos do pytest
make manage a=createsuperuser
```

## Testes

```bash
make test
# ou
docker compose run --rm django pytest
```

Os testes cobrem models, views e API de todos os apps. As chamadas à TMDB são simuladas com `pytest-mock`, então a suíte roda sem internet e sem chave da TMDB.

## Rotas do site

| Rota | Descrição |
|---|---|
| `/` | Feed com os top 10 em stories e as indicações |
| `/accounts/login/` | Login e criação de conta |
| `/accounts/perfil/<username>/` | Perfil, indicações, editar perfil, seguir |
| `/indicar/` | Nova indicação (busca na TMDB) |
| `/filmes/<media_type>/<tmdb_id>/` | Detalhes do filme/série, avaliar, onde assistir |
| `/filmes/<media_type>/<tmdb_id>/forum/` | Fórum do filme/série |
| `/lista/` e `/lista/assistidos/` | Títulos para assistir e já assistidos |
| `/mensagens/` e `/mensagens/<id>/` | Chat privado |
| `/notificacoes/` | Notificações |
| `/posts/<id>/` | Uma indicação |
| `/accounts/conta/atividade/` | Acessos e mudanças na minha conta |
| `/accounts/conta/privacidade/` | Quem pode me mandar mensagem e bloqueados |
| `/admcc/monitoramento/` | Painel de monitoramento |
| `/healthz/`, `/readyz/`, `/metrics` | Saúde e métricas, para ferramentas |
| `/admcc/` | Administração Django |

## Auditoria e rastreabilidade

O CineClub registra acessos, mudanças de conta e de permissão, exclusões, recusas (`403` e `429`) e tudo o que é feito no admin. Só o superadmin vê a trilha. Detalhes, fontes e operação em [docs/auditoria.md](docs/auditoria.md).

- **Id por requisição**: toda resposta traz `X-Request-ID`, gravado também nos eventos de auditoria e mostrado na página de erro 500.
- **Só inclusão**: o PostgreSQL recusa alterar ou apagar um evento, e os eventos são encadeados por HMAC; `make manage a=audit_verify` acusa qualquer adulteração.
- **Privacidade**: senhas, textos e mensagens nunca são guardados, e o e-mail aparece mascarado. O prazo de guarda é de seis meses (`make manage a=audit_purge` descarta o que venceu).
- **Transparência**: cada pessoa vê os acessos e as mudanças da própria conta em `/accounts/conta/atividade/`.
- **Consulta**: "Eventos de auditoria" no admin, só leitura, com filtros, busca pelo id da requisição e exportação em CSV.

## Monitoramento

Detalhes em [docs/monitoramento.md](docs/monitoramento.md).

- **Painel** em `/admcc/monitoramento/`: estado do banco, cache, tempo real e TMDB, migrations pendentes, logins, falhas, recusas e conferência da auditoria. Só o superadmin abre.
- **Logs** em JSON na produção, uma linha por requisição, com o `X-Request-ID`, a duração e o número de consultas ao banco. O log de acesso guarda o padrão da rota, e não o caminho, que pode ter tokens.
- **Métricas** em `/metrics`, no formato do Prometheus. Pede `DJANGO_METRICS_TOKEN`; sem ele, responde `404`.
- **Saúde**: `/healthz/` diz se o container está vivo; `/readyz/`, se banco, cache e tempo real respondem.
- **Prometheus e Grafana**, opcionais, com alertas e um painel pronto: `make monitoring` e <http://localhost:3000/d/cineclub>.

## Cadastro e login

Há um único fluxo de conta, no app `accounts`:

- **Site:** `/accounts/login/` tem as abas "Entrar" (e-mail + senha) e "Criar conta" (nome, username, e-mail e senha). A sessão é do Django; o logout é um `POST` em `/accounts/logout/`. Páginas que exigem login mandam para cá com `?next=` e voltam para a página pedida depois de entrar.
- **API:** `POST /api/v1/auth/register/` cria a conta e `POST /api/v1/auth/token/` devolve o par JWT (detalhes abaixo).

Os dois lados usam as mesmas regras: mesmos campos obrigatórios, e-mail e username únicos sem diferenciar maiúsculas, o mesmo limite de tentativas, e a variável `DJANGO_ACCOUNT_ALLOW_REGISTRATION=False` fecha o cadastro nos dois. Não há login social.

**Ativação por código.** A conta nova só entra depois de confirmar o e-mail com um código de 6 dígitos, na tela que abre após o cadastro ou em `POST /api/v1/auth/activate/`. Um cadastro não confirmado em 48 horas libera o e-mail e o username. Uma conta desativada pela administração não consegue se reativar.

**Recuperação de senha.** "Esqueci minha senha" (`/accounts/conta/recuperar-senha/`) manda um código para o e-mail registrado; com ele, a pessoa cria a senha nova, os outros aparelhos saem e chega um e-mail avisando da troca. A tela responde igual, exista ou não a conta.

O código vale 15 minutos, aceita 5 tentativas e só funciona uma vez; cada conta recebe no máximo 5 por hora e 10 por dia. No banco fica só o HMAC dele. As regras estão em `accounts/codes.py`.

**E-mails.** No ambiente local, chegam ao Mailpit, em **http://localhost:8026**, sem sair do seu computador. Para receber no e-mail de verdade, copie `.envs/.local/.email.example` para `.envs/.local/.email` (fora do git) e preencha com o seu SMTP. Em produção, configure `DJANGO_EMAIL_*`: sem isso ninguém consegue ativar a conta.

No perfil ("Editar perfil") ficam os links para **trocar a senha** (`/accounts/conta/senha/`) e **excluir a conta** (`/accounts/conta/excluir/`, pede a senha e apaga perfil, indicações, comentários, fórum, notas e lista). Trocar a senha ou excluir a conta invalida os refresh tokens da API. Contas de administração são criadas com `python manage.py createsuperuser` e entram em `/admcc/`.

As rotas de conta que vinham do cookiecutter (`/allauth/`, `/users/`, `/api/users/` e `/api/auth-token/`) foram removidas (#105).

## API REST

Autenticação por JWT: faça login em `/api/v1/auth/token/` e envie `Authorization: Bearer <access>` nas demais chamadas.

Como no site, usuários, posts e comentários só aparecem para quem está logado (`401` sem token). Ficam abertas só as rotas de filmes (dados da TMDB) e a nota média.

Toda a API tem limite de requisições (`429`): 60/min por IP sem login e 300/min por usuário. Rotas que consultam a TMDB (busca, detalhe, streaming e rankings) têm 30/min; criar indicação, comentário ou mensagem no fórum, 20/min; curtir, recomendar, avaliar, salvar e seguir, 60/min. O site usa as mesmas taxas. Variáveis: `DJANGO_THROTTLE_ANON`, `DJANGO_THROTTLE_USER`, `DJANGO_THROTTLE_TMDB`, `DJANGO_THROTTLE_CONTENT` e `DJANGO_THROTTLE_ACTIONS`.

Login e cadastro têm limite de tentativas por IP (`429 Too Many Requests`): 10 logins por minuto, 10 cadastros por hora e bloqueio de 15 minutos depois de 5 senhas erradas para o mesmo e-mail. O login do site segue as mesmas regras. Os valores mudam pelas variáveis `DJANGO_THROTTLE_LOGIN`, `DJANGO_THROTTLE_REGISTER`, `DJANGO_LOGIN_FAILURE_LIMIT` e `DJANGO_LOGIN_FAILURE_WINDOW`.

| Rota | Descrição |
|---|---|
| `POST /api/v1/auth/register/` | Criar conta e receber o código por e-mail |
| `POST /api/v1/auth/activate/` | Ativar a conta (`email`, `code`) |
| `POST /api/v1/auth/activate/resend/` | Receber outro código de ativação (`email`) |
| `POST /api/v1/auth/token/` | Login (e-mail + senha) → par de tokens JWT |
| `POST /api/v1/auth/token/refresh/` | Renovar o token de acesso (o refresh antigo é invalidado) |
| `POST /api/v1/auth/logout/` | Logout: invalida o refresh token enviado em `{"refresh": ...}` |
| `GET /api/v1/auth/me/` | Dados do usuário autenticado (inclui o e-mail) |
| `PATCH /api/v1/auth/me/` | Editar nome, bio e foto (`multipart` para a foto; `avatar: null` remove) |
| `DELETE /api/v1/auth/me/` | Excluir a conta e os dados (corpo `{"password": ...}`) |
| `POST /api/v1/auth/password/` | Trocar a senha (`old_password`, `new_password`); invalida os refresh tokens |
| `POST /api/v1/auth/password/reset/` | Receber o código para criar uma senha nova (`email`) |
| `POST /api/v1/auth/password/reset/confirm/` | Criar a senha nova (`email`, `code`, `new_password`) |
| `GET /api/v1/users/search/?q=` | Buscar usuários (sem e-mail) |
| `GET /api/v1/users/<username>/` | Perfil de um usuário (sem e-mail) |
| `POST/DELETE /api/v1/users/id/<id>/follow/` | Seguir / deixar de seguir |
| `GET/POST /api/v1/posts/` | Linha do tempo de todos / criar indicação (`tmdb_id`, `media_type` e `comment` de até 1000 caracteres; título e pôster vêm da TMDB) |
| `GET /api/v1/feed/` | Feed do usuário autenticado (posts de quem segue e os que essas pessoas recomendaram, com `recommended_by`) |
| `POST /api/v1/posts/<id>/like/` | Curtir / descurtir |
| `POST /api/v1/posts/<id>/recommend/` | Recomendar / desfazer (toggle; o próprio post responde 400) |
| `GET/DELETE /api/v1/posts/<id>/` | Uma indicação / excluí-la (só o autor) |
| `GET/POST /api/v1/posts/<id>/comments/` | Comentários |
| `GET/DELETE /api/v1/posts/<id>/comments/<comment_id>/` | Um comentário / excluí-lo (autor do comentário ou dono do post) |
| `GET/POST /api/v1/conversations/` | Caixa de entrada / abrir conversa (`{"username": ...}`; respeita a privacidade de quem recebe) |
| `GET/DELETE /api/v1/conversations/<id>/` | Uma conversa / apagá-la só para você |
| `GET/POST /api/v1/conversations/<id>/messages/` | Mensagens (`?before=<id>` pagina para trás, `?after=<id>` sincroniza) / enviar texto, um título (`tmdb_id` + `media_type`, confirmado na TMDB) ou um post (`post_id`), com `client_id` opcional |
| `DELETE /api/v1/conversations/<id>/messages/<message_id>/` | Apagar para todos (só quem enviou) |
| `POST /api/v1/conversations/<id>/read/` | Marcar como lido até `message_id` |
| `GET /api/v1/conversations/recipients/?q=` | Para quem você pode enviar uma indicação |
| `GET /api/v1/notifications/` | Notificações, mais recentes primeiro |
| `GET /api/v1/notifications/unread/` | Notificações e conversas não lidas |
| `POST /api/v1/notifications/read/` | Marcar como lidas (`ids`, ou todas) |
| `POST /api/v1/realtime/ticket/` | Ticket de uso único para abrir `wss://<host>/ws/?ticket=...` |
| `POST/DELETE /api/v1/users/id/<id>/block/` | Bloquear / desbloquear |
| `GET /api/v1/auth/activity/` | Acessos e mudanças na minha conta |
| `GET/PATCH /api/v1/auth/privacy/` | Quem pode me mandar mensagem (`everyone`, `following`, `nobody`) |
| `GET /api/v1/films/search/?q=&type=` | Buscar filme/série na TMDB |
| `GET /api/v1/films/<media_type>/<id>/` | Detalhes do título |
| `GET /api/v1/films/rankings/<categoria>/` | Rankings (`movies`, `series`, `world`, `upcoming`, `app`, `rated`) |
| `GET /api/v1/streaming/<media_type>/<id>/` | Onde assistir |
| `POST /api/v1/ratings/` | Avaliar |
| `GET /api/v1/ratings/<id>/` | Nota média |
| `GET /api/v1/ratings/<id>/me/` | Minha nota |

Documentação interativa: **Swagger** em `/api/docs/` e **Redoc** em `/api/redoc/`.

```bash
curl -X POST http://localhost:8000/api/v1/auth/token/ \
  -H "Content-Type: application/json" \
  -d '{"email": "demo@cineclub.com", "password": "cineclub123"}'
```

## Fluxo de trabalho (Git)

- `main`: versão estável, apresentada à banca.
- `develop`: integração; toda branch nova sai daqui.
- `feature/<nome>`, `fix/<nome>`, `docs/<nome>`, `chore/<nome>`: uma por tarefa, mesclada na `develop` por Pull Request depois do CI verde.
- O CI (GitHub Actions) roda o pre-commit e os testes em todo PR e push para `develop` e `main`.

## Deploy

Planejado para a **AWS**, em uma instância EC2 com `docker-compose.production.yml` (Django com Gunicorn, o serviço WebSocket com Uvicorn, PostgreSQL, Redis, Nginx para as mídias e Traefik com HTTPS via Let's Encrypt).

1. Copie os modelos e preencha (os arquivos sem `.example` nunca são versionados):

   ```bash
   for f in .envs/.production/.*.example; do cp -n "$f" "${f%.example}"; done
   ```

   - `.django`: `DJANGO_SECRET_KEY` nova, `DJANGO_ADMIN_URL`, o domínio em `DJANGO_ALLOWED_HOSTS` (obrigatório), `TMDB_READ_ACCESS_TOKEN` e o SMTP em `DJANGO_EMAIL_*`. Sem SMTP, os códigos vão só para o log do container e ninguém consegue se cadastrar.
   - `.postgres`: usuário e senha do banco.
   - `.metrics`: o token do `/metrics`. `.grafana`: a senha do Grafana, só para quem ligar o monitoramento (`--profile monitoring`).
   - `.traefik`: `CINECLUB_DOMAIN`, o domínio sem `www.`, usado nas rotas do Traefik e no certificado.

2. Suba com `docker compose -f docker-compose.production.yml up -d --build` e aplique as migrations com o comando `migrate` do `manage.py` dentro do container `django` (`docker compose -f docker-compose.production.yml run --rm django python manage.py migrate`).

Todos os serviços têm `restart: unless-stopped` (voltam depois de reiniciar a instância) e healthcheck: o Django só sobe com o Postgres e o Redis saudáveis, e o Traefik só depois do Django (`/healthz/` testa o banco). O Gunicorn usa `WEB_CONCURRENCY` workers (padrão 2 × CPUs + 1) e `GUNICORN_TIMEOUT` (30 s), em `config/gunicorn_conf.py`. O CI builda a imagem de produção a cada PR.

O serviço `websocket` usa a mesma imagem e roda `compose/production/django/start-websocket` (Uvicorn, `WEBSOCKET_WORKERS` workers, padrão 2, com pings de WebSocket a cada 20 s); o Traefik manda `wss://<domínio>/ws/` para ele. O envio de mensagens é limitado por `DJANGO_THROTTLE_MESSAGES` (padrão 40/min).

## Licença

MIT. Dados de filmes e séries fornecidos pela TMDB; este produto usa a API da TMDB, mas não é endossado nem certificado por ela.
