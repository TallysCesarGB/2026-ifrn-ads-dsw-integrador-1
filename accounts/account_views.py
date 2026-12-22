"""Fluxos de conta do site: trocar e recuperar a senha e excluir a conta (#151)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.shortcuts import render
from django.urls import reverse
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_http_methods
from django.views.decorators.http import require_POST
from django.views.generic import FormView
from django.views.generic import TemplateView

from audit.selectors import activity_for
from audit.selectors import describe

from . import codes
from .activation import ACTIVATION
from .activation import PASSWORD_RESET
from .activation import account_for_reset
from .activation import activate
from .activation import finish_password_reset
from .activation import pending_account
from .activation import request_password_reset
from .forms import CodeForm
from .forms import DeleteAccountForm
from .forms import MessagePrivacyForm
from .forms import PasswordResetRequestForm
from .forms import StyledPasswordChangeForm
from .forms import StyledSetPasswordForm
from .models import Block
from .throttling import clear_login_failures
from .throttling import rate_limited
from .tokens import revoke_refresh_tokens

ACTIVITY_PAGE_SIZE = 25

FORM_TEMPLATE = "accounts/account_form.html"
MESSAGE_TEMPLATE = "accounts/account_message.html"
CODE_TEMPLATE = "accounts/code_form.html"

LOGIN_BACKEND = "django.contrib.auth.backends.ModelBackend"
ACTIVATION_SESSION = "account_activation"
RESET_SESSION = "password_reset"

CODE_REFUSED = "Código incorreto ou vencido. Confira o último e-mail ou peça outro."
SEND_FAILED = "Não conseguimos enviar o e-mail agora. Peça outro código em instantes."
WAIT_TO_RESEND = (
    "Já enviamos um código há pouco. Confira também a caixa de spam ou espere "
    "um minuto para pedir outro."
)


def _profile_url(user):
    return reverse("accounts:profile", kwargs={"username": user.username})


@method_decorator(rate_limited("account", ajax=False), name="dispatch")
class PasswordChangeView(auth_views.PasswordChangeView):
    """A sessão atual continua logada; as outras sessões e os refresh tokens
    da API deixam de valer."""

    form_class = StyledPasswordChangeForm
    template_name = FORM_TEMPLATE
    extra_context = {
        "page_title": "Trocar senha",
        "heading": "Trocar senha",
        "submit_label": "Salvar nova senha",
    }

    def form_valid(self, form):
        response = super().form_valid(form)
        revoke_refresh_tokens(self.request.user)
        messages.success(self.request, "Senha alterada.")
        return response

    def get_success_url(self):
        return reverse(
            "accounts:profile",
            kwargs={"username": self.request.user.username},
        )


def start_activation(request, user, next_url=""):
    """Manda o código e leva à tela que o pede. O e-mail fica na sessão: a tela
    só atende quem acabou de se cadastrar ou acertou a senha."""
    result = codes.issue(user, ACTIVATION)
    request.session[ACTIVATION_SESSION] = {"email": user.email, "next": next_url}
    if result is codes.Issue.FAILED:
        messages.error(request, SEND_FAILED)
    return redirect("accounts:activate")


@require_http_methods(["GET", "POST"])
@rate_limited("code_check", ajax=False)
def activate_account(request):
    pending = request.session.get(ACTIVATION_SESSION)
    if pending is None:
        messages.info(request, "Entre com seu e-mail e senha para ativar a conta.")
        return redirect("accounts:login")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = activate(pending["email"], form.cleaned_data["code"])
        if user is not None:
            del request.session[ACTIVATION_SESSION]
            auth_login(request, user, backend=LOGIN_BACKEND)
            messages.success(request, f"Conta ativada. Bem-vindo(a), {user.username}!")
            return redirect(pending["next"] or "posts:feed")
        form.add_error("code", CODE_REFUSED)
    return render(
        request,
        CODE_TEMPLATE,
        {
            "form": form,
            "page_title": "Ativar conta",
            "heading": "Confirme seu e-mail",
            "intro": "Enviamos um código de 6 dígitos para",
            "email": pending["email"],
            "submit_label": "Ativar minha conta",
            "resend_url": reverse("accounts:activate_resend"),
            "back_url": reverse("accounts:login"),
            "back_label": "Voltar para o login",
        },
    )


@require_POST
@rate_limited("code_send", ajax=False)
def resend_activation(request):
    pending = request.session.get(ACTIVATION_SESSION)
    user = pending_account(pending["email"]) if pending else None
    if user is None:
        return redirect("accounts:login")
    result = codes.issue(user, ACTIVATION)
    if result is codes.Issue.SENT:
        messages.success(request, "Enviamos um código novo. O anterior não vale mais.")
    elif result is codes.Issue.WAIT:
        messages.info(request, WAIT_TO_RESEND)
    else:
        messages.error(request, SEND_FAILED)
    return redirect("accounts:activate")


@method_decorator(rate_limited("password_reset", ajax=False), name="dispatch")
class PasswordResetView(FormView):
    """Passo 1: o e-mail. A resposta é a mesma, exista ou não a conta."""

    form_class = PasswordResetRequestForm
    template_name = FORM_TEMPLATE
    success_url = reverse_lazy("accounts:password_reset_code")
    extra_context = {
        "page_title": "Recuperar senha",
        "heading": "Recuperar senha",
        "intro": (
            "Informe o e-mail da sua conta. Vamos enviar um código para criar "
            "uma senha nova."
        ),
        "submit_label": "Enviar código",
        "back_url": reverse_lazy("accounts:login"),
        "back_label": "Voltar para o login",
    }

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        request_password_reset(email)
        self.request.session[RESET_SESSION] = {"email": email}
        return super().form_valid(form)


@require_http_methods(["GET", "POST"])
@rate_limited("code_check", ajax=False)
def password_reset_code(request):
    """Passo 2: o código."""
    reset = request.session.get(RESET_SESSION)
    if reset is None:
        return redirect("accounts:password_reset")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = account_for_reset(reset["email"])
        row = codes.check(user, PASSWORD_RESET, form.cleaned_data["code"])
        if row is not None:
            codes.confirm(row)
            request.session[RESET_SESSION] = {**reset, "code_id": row.pk}
            return redirect("accounts:password_reset_new")
        form.add_error("code", CODE_REFUSED)
    return render(
        request,
        CODE_TEMPLATE,
        {
            "form": form,
            "page_title": "Digite o código",
            "heading": "Verifique seu e-mail",
            "intro": "Se houver uma conta, enviamos um código de 6 dígitos para",
            "email": reset["email"],
            "submit_label": "Continuar",
            "back_url": reverse("accounts:password_reset"),
            "back_label": "Pedir outro código",
        },
    )


@require_http_methods(["GET", "POST"])
def password_reset_new(request):
    """Passo 3: a senha nova. Só abre com um código confirmado nesta sessão."""
    reset = request.session.get(RESET_SESSION) or {}
    row = codes.confirmed(reset.get("code_id"), PASSWORD_RESET)
    if row is None:
        messages.error(request, "O código venceu ou já foi usado. Peça um novo.")
        return redirect("accounts:password_reset")
    form = StyledSetPasswordForm(row.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        finish_password_reset(row.user, form.cleaned_data["new_password1"])
        clear_login_failures(request, row.user.email)
        del request.session[RESET_SESSION]
        return redirect("accounts:password_reset_complete")
    return render(
        request,
        FORM_TEMPLATE,
        {
            "form": form,
            "page_title": "Nova senha",
            "heading": "Crie uma senha nova",
            "submit_label": "Salvar senha",
        },
    )


class PasswordResetCompleteView(TemplateView):
    template_name = MESSAGE_TEMPLATE
    extra_context = {
        "page_title": "Senha alterada",
        "heading": "Senha alterada",
        "text": "Pronto! Entre com a senha nova.",
        "link_url": reverse_lazy("accounts:login"),
        "link_label": "Entrar",
    }


@login_required
@require_http_methods(["GET", "POST"])
@rate_limited("account", ajax=False)
def delete_account(request):
    """Exclui a conta e tudo o que ela publicou (LGPD, art. 18). Os dados
    ligados ao usuário saem por CASCADE."""
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        revoke_refresh_tokens(user)
        auth_logout(request)
        user.delete()
        messages.success(request, "Sua conta e seus dados foram excluídos.")
        return redirect("accounts:login")
    return render(
        request,
        FORM_TEMPLATE,
        {
            "form": form,
            "page_title": "Excluir conta",
            "heading": "Excluir conta",
            "intro": (
                "Isso apaga de vez o seu perfil, indicações, comentários, mensagens "
                "no fórum, notas e lista. Não dá para desfazer. Os registros de "
                "segurança (data, IP e tipo de ação, sem o que você escreveu) são "
                "guardados por prazo limitado e depois descartados."
            ),
            "submit_label": "Excluir minha conta",
            "danger": True,
            "back_url": reverse(
                "accounts:profile",
                kwargs={"username": request.user.username},
            ),
            "back_label": "Cancelar",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def privacy(request):
    """Quem pode me mandar mensagem e a lista de quem eu bloqueei."""
    profile = request.user.profile
    form = MessagePrivacyForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Privacidade atualizada.")
        return redirect("accounts:privacy")
    blocked = (
        Block.objects.filter(blocker=request.user)
        .select_related("blocked__profile")
        .order_by("-created_at")
    )
    return render(
        request,
        "accounts/privacy.html",
        {"form": form, "blocked": blocked, "back_url": _profile_url(request.user)},
    )


@login_required
@require_GET
def activity(request):
    """Acessos e mudanças na própria conta (LGPD, art. 18, II): a pessoa vê o
    que o site registrou sobre ela e percebe um acesso que não foi dela."""
    page_obj = Paginator(activity_for(request.user), ACTIVITY_PAGE_SIZE).get_page(
        request.GET.get("page", 1),
    )
    return render(
        request,
        "accounts/activity.html",
        {
            "page_obj": page_obj,
            "entries": [describe(event, request.user) for event in page_obj],
            "retention_days": settings.AUDIT_RETENTION_DAYS,
            "back_url": _profile_url(request.user),
        },
    )
