from django.db import migrations
from django.db import models


def open_messages(apps, schema_editor):
    # O padrão anterior ("só quem eu sigo") ainda não chegou à produção, então
    # ninguém escolheu esse valor de propósito: todo mundo passa ao novo padrão.
    Profile = apps.get_model("accounts", "Profile")
    Profile.objects.filter(message_privacy="following").update(
        message_privacy="everyone",
    )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_profile_message_privacy_block"),
    ]

    operations = [
        migrations.AlterField(
            model_name="profile",
            name="message_privacy",
            field=models.CharField(
                choices=[
                    ("everyone", "Qualquer pessoa"),
                    ("following", "Só pessoas que eu sigo"),
                    ("nobody", "Ninguém"),
                ],
                default="everyone",
                max_length=10,
                verbose_name="quem pode me enviar mensagens",
            ),
        ),
        migrations.RunPython(open_messages, migrations.RunPython.noop),
    ]
