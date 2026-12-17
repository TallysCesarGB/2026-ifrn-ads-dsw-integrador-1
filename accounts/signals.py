from django.conf import settings
from django.db.models.signals import post_delete
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile
from .models import delete_avatar_file


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_or_update_profile(sender, instance, created, **kwargs):
    """Garante que todo usuário tenha um Profile associado, assim como o
    projeto original criava as colunas extras junto do registro em `users`.

    Roda em todo save (não só na criação): se um usuário ficou sem perfil,
    ele é recriado no próximo save, por exemplo no login, que atualiza
    `last_login`. Ver #60.

    Ignora saves `raw` (loaddata): a fixture traz os próprios perfis, e
    criar um aqui conflitaria com o da fixture.
    """
    if kwargs.get("raw"):
        return
    Profile.objects.get_or_create(user=instance)


@receiver(post_delete, sender=Profile)
def delete_avatar_on_profile_delete(sender, instance, **kwargs):
    """Apagar o perfil (ou o usuário, em cascata) apaga a foto do disco (#106)."""
    delete_avatar_file(instance.avatar.storage, instance.avatar.name)
