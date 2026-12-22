"""Fluxos de conta do site: trocar e recuperar a senha e excluir a conta (#151)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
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

from audit.models import Action
from audit.selectors import activity_for
from audit.selectors import describe
from audit.services import mask_email
from audit.services import record

from .forms import DeleteAccountForm
from .forms import MessagePrivacyForm
from .forms import StyledPasswordChangeForm
from .forms import StyledPasswordResetForm
from .forms import StyledSetPasswordForm
from .models import Block
from .throttling import rate_limited
from .tokens import revoke_refresh_tokens

ACTIVITY_PAGE_SIZE = 25

FORM_TEMPLATE = "accounts/account_form.html"
MESSAGE_TEMPLATE = "accounts/account_message.html"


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


@method_decorator(rate_limited("password_reset", ajax=False), name="dispatch")
class PasswordResetView(auth_views.PasswordResetView):
    form_class = StyledPasswordResetForm
    template_name = FORM_TEMPLATE
    email_template_name = "accounts/emails/password_reset_email.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")
    extra_context = {
        "page_title": "Recuperar senha",
        "heading": "Recuperar senha",
        "intro": (
            "Informe o e-mail da sua conta. Vamos enviar um link para criar "
            "uma senha nova."
        ),
        "submit_label": "Enviar link",
        "back_url": reverse_lazy("accounts:login"),
        "back_label": "Voltar para o login",
    }

    def form_valid(self, form):
        # O link do e-mail usa o host da requisição (já validado pelo
        # ALLOWED_HOSTS), e não o domínio do Site, que vem como example.com.
        self.extra_email_context = {"site_name": "CineClub"}
        form.save(
            domain_override=self.request.get_host(),
            use_https=self.request.is_secure(),
            token_generator=self.token_generator,
            from_email=self.from_email,
            email_template_name=self.email_template_name,
            subject_template_name=self.subject_template_name,
            request=self.request,
            html_email_template_name=self.html_email_template_name,
            extra_email_context=self.extra_email_context,
        )
        email = form.cleaned_data["email"]
        account = get_user_model().objects.filter(email__iexact=email).first()
        record(
            Action.PASSWORD_RESET_REQUESTED,
            target=account,
            subject_id=account.pk if account else None,
            details={"email": mask_email(email)},
        )
        return redirect(self.get_success_url())


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = MESSAGE_TEMPLATE
    extra_context = {
        "page_title": "Verifique seu e-mail",
        "heading": "Verifique seu e-mail",
        "text": (
            "Se houver uma conta com esse e-mail, você vai receber um link para "
            "criar uma senha nova. Confira também a caixa de spam."
        ),
        "link_url": reverse_lazy("accounts:login"),
        "link_label": "Voltar para o login",
    }


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    form_class = StyledSetPasswordForm
    template_name = FORM_TEMPLATE
    success_url = reverse_lazy("accounts:password_reset_complete")
    extra_context = {
        "page_title": "Nova senha",
        "heading": "Crie uma senha nova",
        "submit_label": "Salvar senha",
        "invalid_text": (
            "Este link é inválido ou já foi usado. Peça um novo na tela de "
            "recuperação de senha."
        ),
        "back_url": reverse_lazy("accounts:password_reset"),
        "back_label": "Pedir outro link",
    }

    def form_valid(self, form):
        response = super().form_valid(form)
        revoke_refresh_tokens(form.user)
        return response


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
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
