from django.db import migrations, models


def migrate_player_pk_to_email(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        raise NotImplementedError("This migration currently handles SQLite only.")

    with schema_editor.connection.cursor() as cursor:
        cursor.execute("PRAGMA foreign_keys = OFF;")

        cursor.execute(
            'SELECT id, name, role, team_id, leadership FROM "scoring_player" ORDER BY id'
        )
        players = cursor.fetchall()

        cursor.execute(
            'SELECT id, innings, runs, extra_type, extra_runs, is_wicket, created, '
            'match_id, batter_id, bowler_id, batting_team_id FROM "scoring_ball" ORDER BY id'
        )
        balls = cursor.fetchall()

        id_to_email = {}
        new_players = []
        for pid, name, role, team_id, leadership in players:
            email = f"player{pid}@manaheroes.local"
            phone = f"000000{pid:04d}"
            id_to_email[pid] = email
            new_players.append((email, phone, name, role, team_id, leadership))

        new_balls = []
        for (
            bid,
            innings,
            runs,
            extra_type,
            extra_runs,
            is_wicket,
            created,
            match_id,
            batter_id,
            bowler_id,
            batting_team_id,
        ) in balls:
            new_balls.append(
                (
                    bid,
                    innings,
                    runs,
                    extra_type,
                    extra_runs,
                    is_wicket,
                    created,
                    match_id,
                    id_to_email[batter_id],
                    id_to_email[bowler_id],
                    batting_team_id,
                )
            )

        cursor.execute('DROP TABLE "scoring_ball"')
        cursor.execute('DROP TABLE "scoring_player"')

        cursor.execute(
            '''
            CREATE TABLE "scoring_player" (
                "email" varchar(254) NOT NULL PRIMARY KEY,
                "phone" varchar(20) NOT NULL UNIQUE,
                "name" varchar(80) NOT NULL,
                "role" varchar(5) NOT NULL,
                "team_id" bigint NOT NULL REFERENCES "scoring_team" ("id") DEFERRABLE INITIALLY DEFERRED,
                "leadership" varchar(2) NOT NULL
            )
            '''
        )
        cursor.execute(
            'CREATE INDEX "scoring_player_team_id_f8560493" ON "scoring_player" ("team_id")'
        )
        cursor.execute(
            '''
            CREATE UNIQUE INDEX "unique_team_captain_or_vc"
            ON "scoring_player" ("team_id", "leadership")
            WHERE "leadership" IN ('C', 'VC')
            '''
        )

        cursor.execute(
            '''
            CREATE TABLE "scoring_ball" (
                "id" integer NOT NULL PRIMARY KEY AUTOINCREMENT,
                "innings" smallint unsigned NOT NULL CHECK ("innings" >= 0),
                "runs" smallint unsigned NOT NULL CHECK ("runs" >= 0),
                "extra_type" varchar(2) NOT NULL,
                "extra_runs" smallint unsigned NOT NULL CHECK ("extra_runs" >= 0),
                "is_wicket" bool NOT NULL,
                "created" datetime NOT NULL,
                "match_id" bigint NOT NULL REFERENCES "scoring_match" ("id") DEFERRABLE INITIALLY DEFERRED,
                "batter_id" varchar(254) NOT NULL REFERENCES "scoring_player" ("email") DEFERRABLE INITIALLY DEFERRED,
                "bowler_id" varchar(254) NOT NULL REFERENCES "scoring_player" ("email") DEFERRABLE INITIALLY DEFERRED,
                "batting_team_id" bigint NOT NULL REFERENCES "scoring_team" ("id") DEFERRABLE INITIALLY DEFERRED
            )
            '''
        )
        cursor.execute(
            'CREATE INDEX "scoring_ball_match_id_5a9ed138" ON "scoring_ball" ("match_id")'
        )
        cursor.execute(
            'CREATE INDEX "scoring_ball_batter_id_f18a8af9" ON "scoring_ball" ("batter_id")'
        )
        cursor.execute(
            'CREATE INDEX "scoring_ball_bowler_id_845465b0" ON "scoring_ball" ("bowler_id")'
        )
        cursor.execute(
            'CREATE INDEX "scoring_ball_batting_team_id_bb64b54e" ON "scoring_ball" ("batting_team_id")'
        )

        if new_players:
            cursor.executemany(
                'INSERT INTO "scoring_player" (email, phone, name, role, team_id, leadership) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                new_players,
            )

        if new_balls:
            cursor.executemany(
                'INSERT INTO "scoring_ball" '
                '(id, innings, runs, extra_type, extra_runs, is_wicket, created, '
                'match_id, batter_id, bowler_id, batting_team_id) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                new_balls,
            )

        cursor.execute("PRAGMA foreign_key_check;")
        fk_errors = cursor.fetchall()
        cursor.execute("PRAGMA foreign_keys = ON;")
        if fk_errors:
            raise RuntimeError(f"Foreign key integrity errors after migration: {fk_errors}")


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("scoring", "0002_player_leadership_player_unique_team_captain_or_vc"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(migrate_player_pk_to_email, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.RemoveField(model_name="player", name="id"),
                migrations.AddField(
                    model_name="player",
                    name="email",
                    field=models.EmailField(max_length=254, primary_key=True, serialize=False),
                ),
                migrations.AddField(
                    model_name="player",
                    name="phone",
                    field=models.CharField(max_length=20, unique=True),
                ),
            ],
        ),
        migrations.AddField(
            model_name="match",
            name="innings_1_overs",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="match",
            name="innings_2_overs",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
