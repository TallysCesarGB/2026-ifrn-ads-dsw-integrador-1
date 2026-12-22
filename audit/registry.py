"""O que é auditado em cada modelo.

Só os campos de `plain` têm o valor guardado. Todo o resto aparece apenas
como "alterado", inclusive campos criados no futuro: esquecer de classificar
um campo nunca vaza dado pessoal (LGPD, princípio da necessidade).

`always=False` audita o modelo só quando a ação vem do admin. Curtidas,
follows e listas são o uso normal da rede: registrar cada um encheria a trilha
de ruído e montaria um histórico de comportamento sem necessidade. Pelo mesmo
motivo, mensagens privadas (`chat.Message`) ficam de fora. Notificações também:
elas surgem e somem como consequência de ações que já têm o próprio evento.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AuditedModel:
    label: str
    # Campo com o id do dono do dado; "pk" quando é o próprio usuário.
    owner: str = ""
    plain: tuple[str, ...] = ()
    ignored: tuple[str, ...] = ()
    always: bool = True


AUDITED_MODELS = (
    AuditedModel(
        "users.User",
        owner="pk",
        plain=(
            "username",
            "is_active",
            "is_staff",
            "is_superuser",
            "awaiting_activation",
        ),
        ignored=("last_login",),
    ),
    AuditedModel(
        "accounts.Profile",
        owner="user_id",
        plain=("message_privacy",),
        ignored=("updated_at",),
    ),
    AuditedModel("accounts.Block", owner="blocker_id", plain=("blocked",)),
    AuditedModel("auth.Group", plain=("name",)),
    AuditedModel(
        "posts.Post",
        owner="user_id",
        plain=("user", "tmdb_id", "media_type", "title"),
    ),
    AuditedModel("posts.Comment", owner="user_id", plain=("user", "post")),
    AuditedModel(
        "forum.ForumMessage",
        owner="user_id",
        plain=("user", "tmdb_id", "media_type", "parent", "is_removed"),
    ),
    AuditedModel(
        "posts.Like",
        owner="user_id",
        plain=("user", "post"),
        always=False,
    ),
    AuditedModel(
        "posts.Recommendation",
        owner="recommended_by_id",
        plain=("recommended_by", "original_post"),
        always=False,
    ),
    AuditedModel(
        "accounts.Follow",
        owner="follower_id",
        plain=("follower", "followed"),
        always=False,
    ),
    AuditedModel(
        "ratings.Rating",
        owner="user_id",
        plain=("user", "tmdb_id", "media_type", "score"),
        always=False,
    ),
    AuditedModel(
        "watchlist.WatchlistItem",
        owner="user_id",
        plain=("user", "tmdb_id", "media_type"),
        always=False,
    ),
    AuditedModel("chat.Conversation", plain=("direct_key",), always=False),
)
