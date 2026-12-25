import django.db.models.deletion
from django.db import migrations, models


def assign_existing_records_to_default_tournament(apps, schema_editor):
    Tournament = apps.get_model("scoring", "Tournament")
    Team = apps.get_model("scoring", "Team")
    Match = apps.get_model("scoring", "Match")

    has_teams = Team.objects.filter(tournament__isnull=True).exists()
    has_matches = Match.objects.filter(tournament__isnull=True).exists()
    if has_teams or has_matches:
        default_t, _ = Tournament.objects.get_or_create(
            name="Mana Heroes Cup",
            defaults={"location": "padmapuram"},
        )
        Team.objects.filter(tournament__isnull=True).update(tournament=default_t)
        Match.objects.filter(tournament__isnull=True).update(tournament=default_t)


class Migration(migrations.Migration):
    dependencies = [
        ("scoring", "0004_ball_batters_crossed_ball_dismissal_type_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="Tournament",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=100, unique=True)),
                ("location", models.CharField(blank=True, max_length=120)),
                ("created", models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.AddField(
            model_name="team",
            name="tournament",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="teams",
                to="scoring.tournament",
            ),
        ),
        migrations.AddField(
            model_name="match",
            name="tournament",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="matches",
                to="scoring.tournament",
            ),
        ),
        migrations.RunPython(assign_existing_records_to_default_tournament, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="team",
            name="name",
            field=models.CharField(max_length=80),
        ),
        migrations.AlterField(
            model_name="team",
            name="tournament",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="teams",
                to="scoring.tournament",
            ),
        ),
        migrations.AlterField(
            model_name="match",
            name="tournament",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="matches",
                to="scoring.tournament",
            ),
        ),
        migrations.AddConstraint(
            model_name="team",
            constraint=models.UniqueConstraint(
                fields=("tournament", "name"),
                name="unique_team_name_per_tournament",
            ),
        ),
    ]
