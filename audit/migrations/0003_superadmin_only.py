from django.db import migrations


def drop_permissions(apps, schema_editor):
    """Tira a permissão "ver evento de auditoria" de quem já a tinha. O
    `post_migrate` não a recria, porque o modelo não declara nenhuma."""
    permission = apps.get_model("auth", "Permission")
    permission.objects.filter(
        content_type__app_label="audit",
        content_type__model="auditevent",
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0002_append_only"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="auditevent",
            options={
                "default_permissions": (),
                "ordering": ["-id"],
                "verbose_name": "evento de auditoria",
                "verbose_name_plural": "eventos de auditoria",
            },
        ),
        migrations.RunPython(drop_permissions, migrations.RunPython.noop),
    ]
