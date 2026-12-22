from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_POST

from posts.models import Post

from .account_views import start_activation
from .activation import discard_expired_accounts
from .activation import pending_account
from .blocking import block_user
from .blocking import is_blocked
from .blocking import unblock_user
from .forms import LoginForm
from .forms import ProfileEditForm
from .forms import RegisterForm
from .models import Block
from .models import Follow
from .models import annotate_profile_counts
from .throttling import LOCKOUT_MESSAGE
from .throttling import REGISTER_LIMIT_MESSAGE
from .throttling import clear_login_failures
from .throttling import login_locked
from .throttling import rate_limited
from .throttling import register_login_failure
from .throttling import throttle_allows

User = get_user_model()

MIN_SEARCH_LENGTH = 2

# Abas da grade do perfil: valor de ?tipo= -> media_type (None = todos).
PROFILE_TABS = {"todos": None, "filmes": "movie", "series": "tv"}

# Posts por página na grade do perfil (múltiplo de 3, as colunas da grade).
PROFILE_PAGE_SIZE = 24

# Pessoas por página no popup de seguidores/seguindo.
FOLLOW_LIST_PAGE_SIZE = 30


def registration_open():
    """Cadastro aberto? Mesma flag do POST /api/v1/auth/register/."""
    return getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True)


def get_next_url(request):
    """Destino pedido em ?next= (ou no campo oculto do formulário). Vazio se
    apontar para fora do site, para evitar open redirect (#104)."""
    next_url = request.POST.get("next", request.GET.get("next", ""))
    if url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""


def auth_view(request):
    """Página única com abas de Entrar / Criar conta (equivalente à
    Auth.jsx do front-end original)."""
    if request.user.is_authenticated:
        return redirect("posts:feed")

    mode = request.POST.get("mode", request.GET.get("mode", "login"))
    next_url = get_next_url(request)
    login_form = LoginForm(request)
    register_form = RegisterForm()
    status = 200

    if request.method == "POST":
        if mode == "register" and not registration_open():
            messages.error(request, "O cadastro de novas contas está desativado.")
        elif mode == "register" and not throttle_allows(request, "register"):
            # Mesmo limite por IP do POST /api/v1/auth/register/ (#99).
            messages.error(request, REGISTER_LIMIT_MESSAGE)
            status = 429
        elif mode == "register":
            discard_expired_accounts()
            register_form = RegisterForm(request.POST)
            if register_form.is_valid():
                return start_activation(request, register_form.save(), next_url)
        else:
            email = request.POST.get("username", "")
            # Limite por IP e bloqueio após N senhas erradas, como na API (#99).
            if not throttle_allows(request, "login") or login_locked(request, email):
                messages.error(request, LOCKOUT_MESSAGE)
                status = 429
            else:
                login_form = LoginForm(request, data=request.POST)
                if login_form.is_valid():
                    clear_login_failures(request, email)
                    auth_login(request, login_form.get_user())
                    return HttpResponseRedirect(next_url or reverse("posts:feed"))
                pending = pending_account(email)
                password = request.POST.get("password", "")
                if pending is not None and pending.check_password(password):
                    # Só com a senha certa: antes disso, não conta que existe.
                    clear_login_failures(request, email)
                    return start_activation(request, pending, next_url)
                register_login_failure(request, email)
                messages.error(request, "Credenciais inválidas.")

    return render(
        request,
        "accounts/auth.html",
        {
            "mode": mode,
            "next_url": next_url,
            "login_form": login_form,
            "register_form": register_form,
        },
        status=status,
    )


@require_POST
def logout_view(request):
    auth_logout(request)
    return redirect("accounts:login")


def _profile_posts_page(request, profile_user):
    """Aba ativa (?tipo=) e página (?page=) da grade de posts do perfil."""
    active_tab = request.GET.get("tipo", "todos")
    if active_tab not in PROFILE_TABS:
        active_tab = "todos"
    posts = Post.objects.filter(user=profile_user).order_by("-created_at", "-id")
    if PROFILE_TABS[active_tab]:
        posts = posts.filter(media_type=PROFILE_TABS[active_tab])
    paginator = Paginator(posts, PROFILE_PAGE_SIZE)
    return active_tab, paginator.get_page(request.GET.get("page", 1))


BLOCKED_FOLLOW_MESSAGE = "Não é possível seguir este perfil."


@login_required
def profile_view(request, username):
    """Perfil público — posts do usuário em grade + edição inline se for o dono."""
    profile_user = get_object_or_404(User, username=username, awaiting_activation=False)
    profile = profile_user.profile
    is_me = profile_user == request.user
    is_following = False
    blocked_by_me = blocked = can_message = False
    message_refusal = None
    if not is_me:
        is_following = Follow.objects.filter(
            follower=request.user,
            followed=profile_user,
        ).exists()
        blocked_by_me = Block.objects.filter(
            blocker=request.user,
            blocked=profile_user,
        ).exists()
        blocked = blocked_by_me or is_blocked(request.user, profile_user)
        if not blocked:
            message_refusal = _message_refusal(request.user, profile_user)
            can_message = message_refusal is None

    user_posts = Post.objects.filter(user=profile_user)
    counts = user_posts.aggregate(
        todos=Count("id"),
        filmes=Count("id", filter=Q(media_type="movie")),
        series=Count("id", filter=Q(media_type="tv")),
    )
    active_tab, page_obj = _profile_posts_page(request, profile_user)

    edit_form = ProfileEditForm(instance=profile) if is_me else None

    if request.method == "POST" and is_me:
        edit_form = ProfileEditForm(request.POST, request.FILES, instance=profile)
        if edit_form.is_valid():
            edit_form.save()
            messages.success(request, "Perfil atualizado!")
            return redirect("accounts:profile", username=username)
        for error in edit_form.errors.get("avatar", []):
            # O campo do avatar fica escondido: o erro aparece como aviso.
            messages.error(request, str(error))

    return render(
        request,
        "accounts/profile.html",
        {
            "profile_user": profile_user,
            "profile": profile,
            "page_obj": page_obj,
            "posts": page_obj.object_list,
            "active_tab": active_tab,
            "tab_counts": counts,
            "is_me": is_me,
            "is_following": is_following,
            "blocked_by_me": blocked_by_me,
            "blocked": blocked,
            "can_message": can_message,
            "message_refusal": message_refusal,
            "edit_form": edit_form,
        },
    )


@login_required
@require_GET
def profile_posts_more(request, username):
    """Próxima página da grade do perfil, via AJAX (botão "Ver mais")."""
    profile_user = get_object_or_404(User, username=username)
    active_tab, page_obj = _profile_posts_page(request, profile_user)
    html = render_to_string(
        "accounts/_post_grid_items.html",
        {"posts": page_obj.object_list, "active_tab": active_tab},
        request=request,
    )
    return JsonResponse({"html": html, "has_next": page_obj.has_next()})


@login_required
@require_POST
@rate_limited("actions")
def toggle_follow(request, user_id):
    target = get_object_or_404(User, id=user_id)
    if target == request.user:
        return JsonResponse({"error": "Você não pode seguir a si mesmo."}, status=400)
    if is_blocked(request.user, target):
        return JsonResponse({"error": BLOCKED_FOLLOW_MESSAGE}, status=403)

    follow, created = Follow.objects.get_or_create(
        follower=request.user,
        followed=target,
    )
    if not created:
        follow.delete()
        following = False
    else:
        following = True

    return JsonResponse(
        {"following": following, "followers_count": target.profile.followers_count},
    )


@login_required
@require_GET
def follow_list(request, username, kind):
    """Seguidores ou seguindo de um perfil, para o popup (follow_list.js).
    Os mais recentes vêm primeiro."""
    profile_user = get_object_or_404(User, username=username)
    if kind == "seguidores":
        follows, person = Follow.objects.filter(followed=profile_user), "follower"
    else:
        follows, person = Follow.objects.filter(follower=profile_user), "followed"
    follows = follows.select_related(f"{person}__profile").order_by(
        "-created_at",
        "-id",
    )
    page_obj = Paginator(follows, FOLLOW_LIST_PAGE_SIZE).get_page(
        request.GET.get("page", 1),
    )
    users = [getattr(follow, person) for follow in page_obj]
    return JsonResponse(
        {
            "users": [
                {
                    "username": u.username,
                    "display_name": u.profile.display_name_or_username,
                    "avatar_url": u.profile.avatar_url,
                }
                for u in users
            ],
            "has_next": page_obj.has_next(),
        },
    )


@login_required
@require_GET
def search_users(request):
    """Busca de usuários por username/nome (AJAX), usada na navbar (user_search.js)."""
    q = request.GET.get("q", "").strip().lstrip("@")
    results = []
    if len(q) >= MIN_SEARCH_LENGTH:
        users = annotate_profile_counts(
            (
                User.objects.filter(username__icontains=q)
                | User.objects.filter(profile__display_name__icontains=q)
            )
            .filter(awaiting_activation=False)
            .distinct()
            .select_related("profile"),
        )[:20]
        results = [
            {
                "id": u.id,
                "username": u.username,
                "display_name": u.profile.display_name_or_username,
                "avatar_url": u.profile.avatar_url,
                "posts_count": u.profile.posts_count,
                "followers_count": u.profile.followers_count,
            }
            for u in users
        ]
    return JsonResponse(results, safe=False)


@login_required
@require_POST
@rate_limited("actions", ajax=False)
def toggle_block(request, user_id):
    """Bloqueia ou desbloqueia (formulário no perfil e na página de privacidade)."""
    target = get_object_or_404(User, id=user_id)
    if target == request.user:
        messages.error(request, "Você não pode bloquear a si mesmo.")
    elif Block.objects.filter(blocker=request.user, blocked=target).exists():
        unblock_user(request.user, target)
        messages.success(request, f"@{target.username} foi desbloqueado.")
    else:
        block_user(request.user, target)
        messages.success(
            request,
            f"@{target.username} foi bloqueado: vocês não podem mais se seguir "
            "nem trocar mensagens.",
        )
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("accounts:profile", username=target.username)


def _message_refusal(user, target):
    """None se `user` pode mandar mensagem para `target` (já conversam ou a
    privacidade deixa); senão, o motivo, mostrado no botão desabilitado."""
    from chat import services as chat_services  # noqa: PLC0415

    if chat_services.find_direct(user, target) is not None:
        return None
    return chat_services.start_conversation_error(user, target)
