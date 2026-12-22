"""Transforma sinais do Django em eventos de auditoria.

Sinais nos modelos, e não chamadas nas views: excluir pelo site, pela API,
pelo admin ou por um comando deixa o mesmo rastro, e uma view nova já nasce
auditada. Limite: `QuerySet.update()`, `bulk_create()` e SQL direto não
disparam sinais; o projeto não os usa nos modelos auditados.
"""

from functools import partial

from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth import signals as auth_signals
from django.contrib.auth.models import Group
from django.db.models import Model
from django.db.models.signals import m2m_changed
from django.db.models.signals import post_delete
from django.db.models.signals import post_save
from django.db.models.signals import pre_save

from .context import current
from .context import is_admin_request
from .models import Action
from .models import Outcome
from .registry import AUDITED_MODELS
from .registry import AuditedModel
from .services import mask_email
from .services import record

CHANGED = "alterado"
_BEFORE = "_audit_before"

ACCOUNT_LABELS = {"users.User", "accounts.Profile", "accounts.Block"}
ACCOUNT_ACTIONS = {
    Action.DATA_CREATED: Action.ACCOUNT_CREATED,
    Action.DATA_UPDATED: Action.ACCOUNT_UPDATED,
    Action.DATA_DELETED: Action.ACCOUNT_DELETED,
}
PRIVILEGE_FIELDS = {"is_staff", "is_superuser"}


def connect():
    for config in AUDITED_MODELS:
        model = apps.get_model(config.label)
        for signal, handler in (
            (pre_save, _before_save),
            (post_save, _after_save),
            (post_delete, _after_delete),
        ):
            signal.connect(
                partial(handler, config),
                sender=model,
                weak=False,
                dispatch_uid=f"audit.{handler.__name__}.{config.label}",
            )
    user_model = get_user_model()
    for through in (
        user_model.groups.through,
        user_model.user_permissions.through,
        Group.permissions.through,
    ):
        m2m_changed.connect(
            _permissions_changed,
            sender=through,
            dispatch_uid=f"audit.permissions.{through.__name__}",
        )
    auth_signals.user_logged_in.connect(_logged_in, dispatch_uid="audit.login")
    auth_signals.user_logged_out.connect(_logged_out, dispatch_uid="audit.logout")
    auth_signals.user_login_failed.connect(
        _admin_login_failed,
        dispatch_uid="audit.login_failed",
    )


# ------------------------------------------------------------------- modelos


def _applies(config: AuditedModel) -> bool:
    if config.always:
        return True
    ctx = current.get()
    return ctx is not None and is_admin_request(ctx.request)


def _values(instance, config, names=None) -> dict:
    """Valor de cada coluna auditável, por nome do campo."""
    return {
        f.name: getattr(instance, f.attname)
        for f in instance._meta.concrete_fields  # noqa: SLF001
        if not f.primary_key
        and f.name not in config.ignored
        and (names is None or {f.name, f.attname} & set(names))
    }


def _before_save(config, sender, instance, *, raw=False, update_fields=None, **kwargs):
    """Guarda como o registro está no banco, para comparar depois do save."""
    setattr(instance, _BEFORE, None)
    if raw or instance._state.adding or not _applies(config):  # noqa: SLF001
        return
    if update_fields is not None and set(update_fields) <= set(config.ignored):
        return
    stored = sender._default_manager.filter(pk=instance.pk).first()  # noqa: SLF001
    if stored is not None:
        setattr(instance, _BEFORE, _values(stored, config, update_fields))


def _after_save(
    config,
    sender,
    instance,
    *,
    created=False,
    raw=False,
    **kwargs,
):
    if raw or not _applies(config):
        return
    if created:
        # O perfil nasce junto com a conta, que já tem o próprio evento.
        if config.label != "accounts.Profile":
            values = _snapshot(instance, config)
            _record_change(config, instance, Action.DATA_CREATED, values)
        return
    before = getattr(instance, _BEFORE, None)
    if before is None:
        return
    after = _values(instance, config, before.keys())
    changed = {name for name in before if _differs(before[name], after[name])}
    if "password" in changed:
        changed.discard("password")
        # Com `_password` vazio, foi só o Django atualizando o algoritmo do
        # hash durante um login; a senha continua a mesma.
        if instance._password is not None:  # noqa: SLF001
            record(Action.PASSWORD_CHANGED, target=instance, subject_id=instance.pk)
    if not changed:
        return
    details = {
        "changes": {
            name: _describe(config, name, before[name], after[name])
            for name in sorted(changed)
        },
    }
    if config.label == "users.User" and changed & PRIVILEGE_FIELDS:
        record(
            Action.PERMISSION_CHANGED,
            target=instance,
            subject_id=instance.pk,
            details=details,
        )
        return
    _record_change(config, instance, Action.DATA_UPDATED, details)


def _after_delete(config, sender, instance, *, origin=None, **kwargs):
    """Só o que alguém mandou excluir. O que cai em cascata (os posts de uma
    conta excluída) é consequência, e o evento da conta já o explica."""
    if not _applies(config):
        return
    if isinstance(origin, Model):
        cascaded = origin is not instance
    else:
        cascaded = origin is not None and origin.model is not sender
    if not cascaded:
        _record_change(
            config,
            instance,
            Action.DATA_DELETED,
            _snapshot(instance, config),
        )


def _record_change(config, instance, action, details):
    if config.label == "users.User":
        action = ACCOUNT_ACTIONS[action]
    elif config.label in ACCOUNT_LABELS:
        # Bloquear alguém ou editar o perfil é uma mudança *na* conta.
        details = {**details, "operation": action.split(".")[1]}
        action = Action.ACCOUNT_UPDATED
    owner = getattr(instance, config.owner) if config.owner else None
    record(action, target=instance, subject_id=owner, details=details)


def _snapshot(instance, config) -> dict:
    values = _values(instance, config, config.plain)
    return {"values": {name: _plain(value) for name, value in values.items()}}


def _describe(config, name, before, after):
    if name in config.plain:
        return [_plain(before), _plain(after)]
    if name == "email":
        return [mask_email(before), mask_email(after)]
    return CHANGED


def _plain(value):
    return value if isinstance(value, (int, bool, type(None))) else str(value)


def _differs(before, after) -> bool:
    # Campos de arquivo vazios são "" no formulário e None no banco.
    return (before or None) != (after or None) and str(before) != str(after)


def _permissions_changed(sender, instance, action, *, pk_set, model, **kwargs):
    if action not in {"post_add", "post_remove", "pre_clear"}:
        return
    if action != "pre_clear" and not pk_set:
        return
    names = [str(obj) for obj in model.objects.filter(pk__in=pk_set or [])]
    subject = instance.pk if isinstance(instance, get_user_model()) else None
    record(
        Action.PERMISSION_CHANGED,
        target=instance,
        subject_id=subject,
        details={"operation": action.split("_")[1], "items": sorted(names)},
    )


# -------------------------------------------------------------- autenticação


def _logged_in(sender, request, user, **kwargs):
    ctx = current.get()
    if ctx is not None:
        ctx.actor = user
        record(Action.LOGIN, actor=user, target=user, subject_id=user.pk)


def _logged_out(sender, request, user, **kwargs):
    ctx = current.get()
    if ctx is not None and user is not None:
        ctx.actor = user
        record(Action.LOGOUT, actor=user, target=user, subject_id=user.pk)


def _admin_login_failed(sender, credentials, request=None, **kwargs):
    """Só o login do admin, que é o do Django. O site e a API registram a falha
    em `accounts.throttling`, que também vê e-mails sem conta."""
    ctx = current.get()
    if ctx is None or not is_admin_request(ctx.request):
        return
    username = str(credentials.get("username") or "")
    user = get_user_model().objects.filter(username=username).first()
    record_login_failure(user)


def record_login_failure(user, email=""):
    """`user` é a conta que tentaram abrir, se existir. Quem tentou não está
    autenticado: o autor fica vazio."""
    record(
        Action.LOGIN_FAILED,
        outcome=Outcome.FAILURE,
        target=user,
        subject_id=user.pk if user else None,
        details={"email": mask_email(email)} if email else {},
        after_response=True,
    )
