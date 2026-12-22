# ruff: noqa: S311 -- dados fictícios: `random` com semente é intencional
"""Três meses de eventos fictícios, com alguns incidentes para mostrar.

IPs dos blocos reservados para documentação (RFC 5737): não são de ninguém.
"""

import random
from datetime import timedelta

from audit.models import Action
from audit.models import AuditEvent
from audit.models import Channel
from audit.models import Outcome

DAYS = 90
SEED = 2026

ATTACKER_IP = "203.0.113.66"
BOT_IP = "198.51.100.23"
BROWSERS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Safari/604.1",
    "Mozilla/5.0 (X11; Linux x86_64) Firefox/145.0",
    "Mozilla/5.0 (Linux; Android 16) Chrome/140.0 Mobile",
)
SCRIPT = "python-requests/2.32"
REFUSED_ROUTES = (
    "posts/<int:post_id>/excluir/",
    "api/v1/posts/<int:pk>/",
    "forum/<int:message_id>/excluir/",
)
LIMITED_ROUTES = ("accounts/login/", "api/v1/auth/token/", "api/v1/films/search/")


class Story:
    def __init__(self, people, admin, moderator, now):
        self.people = people
        self.admin = admin
        self.moderator = moderator
        self.now = now
        self.random = random.Random(SEED)
        self.events: list[AuditEvent] = []

    def build(self) -> list[AuditEvent]:
        for age in range(DAYS - 1, -1, -1):
            self._ordinary_day(self.now - timedelta(days=age))
        self._brute_force(days=12, ip=ATTACKER_IP, total=140, targets=6)
        self._brute_force(days=2, ip=BOT_IP, total=65, targets=3)
        self._curious_moderator()
        self._sensitive_actions()
        # A cadeia segue a ordem de gravação, que precisa ser a do tempo.
        self.events = [e for e in self.events if e.created_at <= self.now]
        self.events.sort(key=lambda event: event.created_at)
        return self.events

    # ---------------------------------------------------------------- blocos

    def _add(self, when, action, *, actor=None, target=None, **extra):
        details = {"demo": True, **extra.pop("details", {})}
        defaults = {
            "outcome": Outcome.SUCCESS,
            "channel": Channel.SITE,
            "ip": f"192.0.2.{(actor or target).pk % 250 + 1}"
            if actor or target
            else None,
            "user_agent": self.random.choice(BROWSERS),
            "subject_id": target.pk if target else None,
            "target_type": "users.user" if target else "",
            "target_id": str(target.pk) if target else "",
            "target_label": target.username if target else "",
        }
        self.events.append(
            AuditEvent(
                created_at=when,
                action=action,
                actor_id=actor.pk if actor else None,
                actor_label=actor.username if actor else "",
                request_id=f"{self.random.getrandbits(128):032x}",
                details=details,
                **{**defaults, **extra},
            ),
        )

    def _moment(self, day):
        """Mais movimento à noite, como numa rede de filmes."""
        hour = self.random.choices(range(24), weights=[2] * 8 + [4] * 9 + [9] * 7)[0]
        return day.replace(
            hour=hour,
            minute=self.random.randrange(60),
            second=self.random.randrange(60),
        )

    def _ordinary_day(self, day):
        rnd = self.random
        weekend = day.weekday() >= 5  # noqa: PLR2004
        known = [p for p in self.people if p.date_joined <= day]
        if not known:
            return
        for _ in range(rnd.randint(22, 34) + (14 if weekend else 0)):
            person, when = rnd.choice(known), self._moment(day)
            channel = Channel.API if rnd.random() < 0.25 else Channel.SITE  # noqa: PLR2004
            self._add(
                when,
                Action.LOGIN,
                actor=person,
                target=person,
                channel=channel,
            )
            if rnd.random() < 0.35:  # noqa: PLR2004
                later = when + timedelta(minutes=rnd.randint(5, 90))
                self._add(later, Action.LOGOUT, actor=person, target=person)
        for _ in range(rnd.randint(1, 5)):
            self._failure(self._moment(day), rnd.choice(known))
        for _ in range(rnd.randint(0, 2)):
            self._refusal(self._moment(day), rnd.choice(known))
        if rnd.random() < 0.2:  # noqa: PLR2004
            self._password_reset(self._moment(day), rnd.choice(known))
        for _ in range(rnd.randint(1, 4)):
            self._add(
                self._moment(day),
                Action.ADMIN_VIEWED,
                actor=self.admin,
                channel=Channel.ADMIN,
                details={"page": "users_user_changelist"},
            )

    def _failure(self, when, target, **extra):
        self._add(
            when,
            Action.LOGIN_FAILED,
            target=target,
            outcome=Outcome.FAILURE,
            details={"email": f"{target.email[0]}***@example.com"},
            **extra,
        )

    def _refusal(self, when, actor):
        limited = self.random.random() < 0.4  # noqa: PLR2004
        routes = LIMITED_ROUTES if limited else REFUSED_ROUTES
        self._add(
            when,
            Action.LIMIT_EXCEEDED if limited else Action.ACCESS_DENIED,
            actor=actor,
            outcome=Outcome.DENIED,
            details={"method": "POST", "route": self.random.choice(routes)},
        )

    def _password_reset(self, when, person):
        self._add(when, Action.PASSWORD_RESET_REQUESTED, target=person)
        if self.random.random() < 0.4:  # noqa: PLR2004
            when += timedelta(seconds=50)
            self._add(
                when,
                Action.CODE_REJECTED,
                target=person,
                outcome=Outcome.FAILURE,
                details={"purpose": "password_reset", "attempt": 1},
            )
        when += timedelta(seconds=70)
        self._add(when, Action.PASSWORD_CHANGED, target=person)

    def signup(self, person):
        when = person.date_joined
        self._add(when, Action.ACCOUNT_CREATED, target=person)
        if person.is_active:
            when += timedelta(minutes=2)
            self._add(when, Action.ACCOUNT_ACTIVATED, actor=person, target=person)

    # ------------------------------------------------------------- incidentes

    def _brute_force(self, *, days, ip, total, targets):
        """Um robô testando senhas, até o limite de requisições o barrar."""
        when = (self.now - timedelta(days=days)).replace(hour=3, minute=12)
        victims = self.random.sample(self.people, targets)
        for n in range(total):
            when += timedelta(seconds=self.random.randint(4, 15))
            self._failure(when, victims[n % targets], ip=ip, user_agent=SCRIPT)
            if n % 10 == 9:  # noqa: PLR2004
                self._add(
                    when,
                    Action.LIMIT_EXCEEDED,
                    ip=ip,
                    user_agent=SCRIPT,
                    outcome=Outcome.DENIED,
                    details={"method": "POST", "route": "accounts/login/"},
                )

    def _curious_moderator(self):
        """Um funcionário tentando abrir o que é só do superadmin."""
        when = self.now - timedelta(days=4, hours=2)
        for route in (
            "admcc/audit/auditevent/",
            "admcc/monitoramento/",
            "admcc/users/user/<path:object_id>/change/",
        ):
            when += timedelta(minutes=1)
            self._add(
                when,
                Action.ACCESS_DENIED,
                actor=self.moderator,
                channel=Channel.ADMIN,
                outcome=Outcome.DENIED,
                details={"method": "GET", "route": route},
            )

    def _sensitive_actions(self):
        admin = {"actor": self.admin, "channel": Channel.ADMIN}
        self._add(
            self.now - timedelta(days=20),
            Action.PERMISSION_CHANGED,
            target=self.moderator,
            details={"changes": {"is_staff": [False, True]}},
            **admin,
        )
        self._add(
            self.now - timedelta(days=11, hours=5),
            Action.AUDIT_EXPORTED,
            details={"total": 140},
            **admin,
        )
        self._add(
            self.now - timedelta(days=5),
            Action.ACCOUNT_DELETED,
            target_type="users.user",
            target_id="9001",
            subject_id=9001,
            target_label="conta.excluida",
            details={"values": {"username": "conta.excluida"}},
            **admin,
        )
        self._add(
            self.now - timedelta(days=1, hours=3),
            Action.DATA_DELETED,
            target_type="posts.comment",
            target_id="77",
            details={"reason": "spam"},
            **admin,
        )
