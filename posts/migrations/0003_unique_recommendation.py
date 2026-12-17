from django.db import migrations
from django.db import models
from django.db.models import F
from django.db.models import Min


def remove_invalid_recommendations(apps, schema_editor):
    """Antes da constraint (#45): mantém só a primeira recomendação de cada
    pessoa por post e apaga as recomendações do próprio post."""
    Recommendation = apps.get_model("posts", "Recommendation")
    Recommendation.objects.filter(original_post__user_id=F("recommended_by_id")).delete()
    keep_ids = (
        Recommendation.objects.values("original_post_id", "recommended_by_id")
        .annotate(first_id=Min("id"))
        .values_list("first_id", flat=True)
    )
    Recommendation.objects.exclude(id__in=list(keep_ids)).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("posts", "0002_poster_url_tmdb_validator"),
    ]

    operations = [
        migrations.RunPython(remove_invalid_recommendations, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="recommendation",
            constraint=models.UniqueConstraint(
                fields=("original_post", "recommended_by"),
                name="unique_recommendation",
            ),
        ),
    ]
