"""#106: avatar com limite e redimensionado, sem arquivo órfão, e grade do
perfil paginada."""

from io import BytesIO

import pytest
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from accounts import avatars
from accounts.views import PROFILE_PAGE_SIZE
from posts.models import Post


@pytest.fixture(autouse=True)
def _media_root(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)


@pytest.fixture
def run_on_commit(django_capture_on_commit_callbacks):
    """O arquivo antigo só é apagado no commit: roda esses callbacks."""

    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


def make_image(name="foto.jpg", size=(800, 600), fmt="JPEG", color="red"):
    buffer = BytesIO()
    mode = "RGBA" if fmt == "PNG" else "RGB"
    Image.new(mode, size, color).save(buffer, format=fmt)
    content_type = f"image/{fmt.lower()}"
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=content_type)


def upload_avatar(client, user, upload):
    url = reverse("accounts:profile", kwargs={"username": user.username})
    return client.post(
        url,
        {"display_name": "Tallys", "bio": "", "avatar": upload},
    )


@pytest.mark.django_db
class TestAvatarUpload:
    def test_avatar_is_resized_to_webp_with_random_name(self, auth_client, user):
        response = upload_avatar(auth_client, user, make_image("minha foto.jpg"))

        assert response.status_code == 302
        user.profile.refresh_from_db()
        name = user.profile.avatar.name
        assert name.startswith(f"avatars/{user.pk}/")
        assert name.endswith(".webp")
        assert "minha" not in name
        with Image.open(user.profile.avatar.path) as image:
            assert image.format == "WEBP"
            assert image.size == (avatars.AVATAR_SIZE, avatars.AVATAR_SIZE)

    def test_transparent_png_keeps_alpha(self, auth_client, user):
        upload_avatar(
            auth_client,
            user,
            make_image("foto.png", fmt="PNG", color=(255, 0, 0, 0)),
        )

        user.profile.refresh_from_db()
        with Image.open(user.profile.avatar.path) as image:
            assert "A" in image.getbands()

    def test_upload_over_limit_is_refused_with_message(
        self,
        auth_client,
        user,
        monkeypatch,
    ):
        upload = make_image()
        monkeypatch.setattr(avatars, "AVATAR_MAX_BYTES", upload.size - 1)

        response = upload_avatar(auth_client, user, upload)

        assert response.status_code == 200
        user.profile.refresh_from_db()
        assert not user.profile.avatar
        texts = [str(m) for m in get_messages(response.wsgi_request)]
        assert any("no máximo" in t and "MB" in t for t in texts)

    def test_huge_dimensions_are_refused(self, auth_client, user, monkeypatch):
        monkeypatch.setattr(avatars, "AVATAR_MAX_SOURCE_SIDE", 500)

        response = upload_avatar(auth_client, user, make_image(size=(800, 600)))

        assert response.status_code == 200
        user.profile.refresh_from_db()
        assert not user.profile.avatar

    def test_non_image_is_refused(self, auth_client, user):
        fake = SimpleUploadedFile("x.jpg", b"nada de imagem", content_type="image/jpeg")

        response = upload_avatar(auth_client, user, fake)

        assert response.status_code == 200
        user.profile.refresh_from_db()
        assert not user.profile.avatar

    def test_changing_avatar_deletes_previous_file(
        self,
        auth_client,
        user,
        run_on_commit,
    ):
        upload_avatar(auth_client, user, make_image(color="red"))
        user.profile.refresh_from_db()
        storage = user.profile.avatar.storage
        first = user.profile.avatar.name

        run_on_commit(upload_avatar, auth_client, user, make_image(color="blue"))
        user.profile.refresh_from_db()

        assert user.profile.avatar.name != first
        assert not storage.exists(first)
        assert storage.exists(user.profile.avatar.name)
        assert storage.listdir(f"avatars/{user.pk}")[1] == [
            user.profile.avatar.name.rsplit("/", 1)[1],
        ]

    def test_clearing_avatar_deletes_file(self, auth_client, user, run_on_commit):
        upload_avatar(auth_client, user, make_image())
        user.profile.refresh_from_db()
        storage = user.profile.avatar.storage
        name = user.profile.avatar.name

        url = reverse("accounts:profile", kwargs={"username": user.username})
        run_on_commit(
            auth_client.post,
            url,
            {"display_name": "Tallys", "bio": "", "avatar-clear": "on"},
        )
        user.profile.refresh_from_db()

        assert not user.profile.avatar
        assert not storage.exists(name)

    def test_editing_text_keeps_avatar_file(self, auth_client, user, run_on_commit):
        upload_avatar(auth_client, user, make_image())
        user.profile.refresh_from_db()
        name = user.profile.avatar.name

        url = reverse("accounts:profile", kwargs={"username": user.username})
        run_on_commit(
            auth_client.post,
            url,
            {"display_name": "Outro nome", "bio": "nova"},
        )
        user.profile.refresh_from_db()

        assert user.profile.avatar.name == name
        assert user.profile.avatar.storage.exists(name)

    def test_deleting_user_deletes_avatar_file(
        self,
        auth_client,
        user,
        run_on_commit,
    ):
        upload_avatar(auth_client, user, make_image())
        user.profile.refresh_from_db()
        storage = user.profile.avatar.storage
        name = user.profile.avatar.name

        run_on_commit(user.delete)

        assert not storage.exists(name)


@pytest.mark.django_db
class TestProfilePagination:
    @pytest.fixture
    def many_posts(self, user):
        total = PROFILE_PAGE_SIZE + 5
        return Post.objects.bulk_create(
            [
                Post(
                    user=user,
                    tmdb_id=1000 + i,
                    media_type="tv" if i % 2 else "movie",
                    title=f"Título {i}",
                )
                for i in range(total)
            ],
        )

    def test_profile_loads_only_first_page(self, auth_client, user, many_posts):
        url = reverse("accounts:profile", kwargs={"username": user.username})
        response = auth_client.get(url)

        assert len(response.context["posts"]) == PROFILE_PAGE_SIZE
        assert response.context["tab_counts"]["todos"] == len(many_posts)
        assert 'id="loadMoreBtn"' in response.content.decode()

    def test_more_returns_next_page(self, auth_client, user, many_posts):
        url = reverse("accounts:profile_posts_more", kwargs={"username": user.username})
        data = auth_client.get(url, {"page": 2}).json()

        assert data["has_next"] is False
        assert data["html"].count('class="post-grid-item"') == 5

    def test_more_respects_tab(self, auth_client, user, many_posts):
        url = reverse("accounts:profile_posts_more", kwargs={"username": user.username})
        data = auth_client.get(url, {"page": 1, "tipo": "series"}).json()

        series = sum(1 for p in many_posts if p.media_type == "tv")
        assert data["html"].count('class="post-grid-item"') == series
        assert 'class="post-grid-badge"' not in data["html"]

    def test_no_button_when_everything_fits(self, auth_client, user, post):
        url = reverse("accounts:profile", kwargs={"username": user.username})
        html = auth_client.get(url).content.decode()

        assert 'id="loadMoreBtn"' not in html

    def test_more_requires_login(self, client, user):
        url = reverse("accounts:profile_posts_more", kwargs={"username": user.username})
        assert client.get(url).status_code == 302
