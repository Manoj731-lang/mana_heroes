import math
import re
from django.db import transaction
from rest_framework import serializers
from rest_framework.validators import UniqueValidator
from .models import Tournament, Team, Player, Match, Ball


def compute_completed_runs(ball):
    if ball.extra_type in ("B", "LB"):
        return ball.extra_runs
    if ball.extra_type in ("WD", "NB"):
        return ball.runs + max(ball.extra_runs - 1, 0)
    return ball.runs


def compute_strike_rotation(ball, over_ended, player_names):
    """Return (next_striker_email, next_non_striker_email, summary_text)."""
    a = ball.batter_id
    b = ball.non_striker_id
    name_a = player_names.get(a, a or "Striker")
    name_b = player_names.get(b, b or "Non-striker") if b else "non-striker"

    if ball.is_wicket:
        dtype = ball.dismissal_type or "OTHER"
        out_email = ball.dismissed_batter_id or a
        if dtype == "CAUGHT":
            end_s, end_ns = None, b
            reason = f"Caught (MCC 2022): new batter takes {name_a}'s end"
        elif dtype == "RUN_OUT":
            if out_email == b and b is not None:
                if ball.batters_crossed:
                    end_s, end_ns = None, a
                    reason = f"Run out (crossed, {name_b} out): {name_a} holds non-striker's end"
                else:
                    end_s, end_ns = a, None
                    reason = f"Run out (no cross, {name_b} out): {name_a} holds striker's end"
            else:
                if ball.batters_crossed:
                    end_s, end_ns = b, None
                    reason = f"Run out (crossed, {name_a} out): {name_b} reaches striker's end"
                else:
                    end_s, end_ns = None, b
                    reason = f"Run out (no cross, {name_a} out): {name_b} stays at non-striker's end"
        elif out_email == b and b is not None:
            end_s, end_ns = a, None
            reason = f"{name_b} out: new batter needed at non-striker's end"
        else:
            end_s, end_ns = None, b
            reason = f"{name_a} out: new batter takes striker's end"
    else:
        completed = compute_completed_runs(ball)
        swapped = completed % 2 == 1
        if swapped:
            end_s, end_ns = b, a
        else:
            end_s, end_ns = a, b
        if ball.extra_type in ("WD", "NB"):
            extra_lbl = "Wide" if ball.extra_type == "WD" else "No-ball"
            if completed == 0:
                reason = f"{extra_lbl}: over continues, {name_a} keeps strike"
            elif swapped:
                reason = f"{extra_lbl} + {completed}: strike swapped, over continues"
            else:
                reason = f"{extra_lbl} + {completed}: even runs, {name_a} keeps strike"
        elif completed == 0:
            reason = "Dot ball"
        elif ball.extra_type in ("B", "LB"):
            lbl = "bye" if ball.extra_type == "B" else "leg bye"
            reason = f"{completed} {lbl}{'s' if completed != 1 else ''}"
        elif completed in (4, 6):
            reason = f"Boundary {completed}"
        else:
            reason = f"{completed} run{'s' if completed != 1 else ''}"

    if over_ended:
        next_s, next_ns = end_ns, end_s
        next_s_name = player_names.get(next_s, "New batter") if next_s else "New batter"
        next_ns_name = player_names.get(next_ns, "New batter") if next_ns else "New batter"
        if ball.non_striker_id:
            note = f"{reason} · End of over: {next_s_name} faces next over ({next_ns_name} non-striker)"
        else:
            note = f"{reason} · End of over: ends flip for next over"
    else:
        next_s, next_ns = end_s, end_ns
        next_s_name = player_names.get(next_s, "New batter") if next_s else "New batter"
        if ball.is_wicket:
            note = f"{reason} · Next to face: {next_s_name}"
        else:
            note = f"{reason} · On strike: {next_s_name}" if ball.non_striker_id else reason

    return next_s, next_ns, note


def get_innings_state(match, innings_num):
    balls = list(
        Ball.objects.filter(match=match, innings=innings_num)
        .select_related("batter", "non_striker", "dismissed_batter", "bowler", "batting_team")
        .order_by("id")
    )
    legal_count = 0
    prev_over_bowler = None
    out_batter_emails = set()
    player_names = {}
    next_striker_email = None
    next_non_striker_email = None
    last_ball_summary = ""

    for b in balls:
        player_names[b.batter_id] = b.batter.name
        if b.non_striker_id:
            player_names[b.non_striker_id] = b.non_striker.name
        if b.dismissed_batter_id:
            player_names[b.dismissed_batter_id] = b.dismissed_batter.name
        if b.is_wicket:
            out_batter_emails.add(b.out_batter_id)
        over_ended = False
        if b.legal:
            legal_count += 1
            if legal_count % 6 == 0:
                prev_over_bowler = b.bowler
                over_ended = True
        next_striker_email, next_non_striker_email, last_ball_summary = compute_strike_rotation(
            b, over_ended, player_names
        )

    max_overs = match.overs_for_innings(innings_num)
    wickets_count = sum(1 for b in balls if b.is_wicket)
    over_complete = legal_count > 0 and (legal_count % 6 == 0)
    innings_complete = legal_count >= max_overs * 6 or wickets_count >= 10
    needs_new_batter = bool(
        balls and balls[-1].is_wicket and (next_striker_email is None or next_non_striker_email is None)
    )
    return {
        "balls": balls,
        "legal_count": legal_count,
        "prev_over_bowler": prev_over_bowler,
        "out_batter_emails": out_batter_emails,
        "over_complete": over_complete,
        "innings_complete": innings_complete,
        "max_overs": max_overs,
        "player_names": player_names,
        "next_striker_email": next_striker_email,
        "next_non_striker_email": next_non_striker_email,
        "needs_new_batter": needs_new_batter,
        "last_ball_summary": last_ball_summary,
    }


def build_innings_summary(match):
    innings = {}
    for inn_num in (1, 2):
        state = get_innings_state(match, inn_num)
        balls = state["balls"]
        if not balls:
            continue
        first_team = balls[0].batting_team
        runs = 0
        wickets = 0
        legal = state["legal_count"]
        batters = {}
        bowlers = {}
        recent = []
        restricted_bowler = state["prev_over_bowler"]
        restricted_email = restricted_bowler.email if restricted_bowler else None
        player_names = state["player_names"]

        def ensure_batter(email):
            return batters.setdefault(
                email,
                {
                    "email": email,
                    "name": player_names.get(email, email),
                    "runs": 0,
                    "balls": 0,
                    "fours": 0,
                    "sixes": 0,
                    "out": False,
                    "locked": False,
                    "dismissal": "",
                },
            )

        for b in balls:
            runs += b.total
            wickets += int(b.is_wicket)
            bt = ensure_batter(b.batter_id)
            bt["runs"] += b.runs
            bt["balls"] += int(b.extra_type not in ("WD",))
            bt["fours"] += int(b.runs == 4)
            bt["sixes"] += int(b.runs == 6)

            if b.non_striker_id:
                ensure_batter(b.non_striker_id)

            if b.is_wicket:
                out_bt = ensure_batter(b.out_batter_id)
                out_bt["out"] = True
                out_bt["locked"] = True
                out_bt["dismissal"] = b.get_dismissal_type_display() if b.dismissal_type else "Out"

            bw = bowlers.setdefault(
                b.bowler_id,
                {
                    "email": b.bowler_id,
                    "name": b.bowler.name,
                    "legal": 0,
                    "runs": 0,
                    "wickets": 0,
                    "is_restricted": False,
                },
            )
            bw["legal"] += int(b.legal)
            bw["runs"] += b.runs + (b.extra_runs if b.extra_type in ("WD", "NB") else 0)
            # Run-outs are team dismissals, not credited to the bowler
            if b.is_wicket and b.dismissal_type != "RUN_OUT":
                bw["wickets"] += 1

            label = (
                "W"
                if b.is_wicket
                else (
                    b.extra_type + (str(b.total) if b.total > 1 else "")
                    if b.extra_type
                    else str(b.runs)
                )
            )
            recent.append(label)

        for bt in batters.values():
            bt["strike_rate"] = round((bt["runs"] * 100) / bt["balls"], 2) if bt["balls"] > 0 else 0.0

        for bw in bowlers.values():
            bw["overs"] = f"{bw['legal'] // 6}.{bw['legal'] % 6}"
            bw["economy"] = round((bw["runs"] * 6) / bw["legal"], 2) if bw["legal"] > 0 else 0.0
            bw["is_restricted"] = bool(restricted_email and bw["email"] == restricted_email)

        next_s = state["next_striker_email"]
        next_ns = state["next_non_striker_email"]
        run_rate = round((runs * 6) / legal, 2) if legal > 0 else 0.0
        innings[str(inn_num)] = {
            "team": first_team.name,
            "runs": runs,
            "wickets": wickets,
            "legal": legal,
            "overs": f"{legal // 6}.{legal % 6}",
            "max_overs": state["max_overs"],
            "run_rate": run_rate,
            "batters": batters,
            "bowlers": bowlers,
            "recent": recent[-12:],
            "out_batter_emails": sorted(state["out_batter_emails"]),
            "restricted_bowler_email": restricted_email,
            "restricted_bowler_name": restricted_bowler.name if restricted_bowler else None,
            "over_complete": state["over_complete"],
            "current_over_balls": legal % 6,
            "current_over_number": (legal // 6) + 1,
            "innings_complete": state["innings_complete"],
            "next_striker_email": next_s,
            "next_striker_name": player_names.get(next_s) if next_s else None,
            "next_non_striker_email": next_ns,
            "next_non_striker_name": player_names.get(next_ns) if next_ns else None,
            "needs_new_batter": state["needs_new_batter"],
            "last_ball_summary": state["last_ball_summary"],
        }
    return innings


MIN_TEAM_PLAYERS = 11
MAX_TEAM_PLAYERS = 15


class PlayerSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(
        max_length=254,
        validators=[
            UniqueValidator(
                queryset=Player.objects.all(),
                message="A player with this email already exists.",
            )
        ],
    )
    phone = serializers.CharField(
        max_length=20,
        validators=[
            UniqueValidator(
                queryset=Player.objects.all(),
                message="A player with this phone number already exists.",
            )
        ],
    )

    class Meta:
        model = Player
        fields = ["email", "phone", "team", "name", "role", "leadership"]

    def to_internal_value(self, data):
        mutable = data.copy() if hasattr(data, "copy") else dict(data)
        if "email" in mutable and isinstance(mutable["email"], str):
            mutable["email"] = mutable["email"].strip().lower()
        if "phone" in mutable and isinstance(mutable["phone"], str):
            mutable["phone"] = mutable["phone"].strip()
        if "name" in mutable and isinstance(mutable["name"], str):
            mutable["name"] = mutable["name"].strip()
        return super().to_internal_value(mutable)

    def validate_phone(self, value):
        if not value:
            raise serializers.ValidationError("Phone number is required.")
        if not re.fullmatch(r"\+?[0-9][0-9\s\-]{5,18}[0-9]", value):
            raise serializers.ValidationError("Enter a valid phone number (7–15 digits).")
        digits = re.sub(r"\D", "", value)
        if not (7 <= len(digits) <= 15):
            raise serializers.ValidationError("Phone number must contain between 7 and 15 digits.")
        return value

    def validate(self, attrs):
        if self.instance and "email" in attrs and attrs["email"] != self.instance.email:
            raise serializers.ValidationError(
                {
                    "email": "Email cannot be changed once added. Remove and re-add the player to use a different email."
                }
            )
        team = attrs.get("team") or getattr(self.instance, "team", None)
        if team and (self.instance is None or self.instance.team_id != team.id):
            if team.players.count() >= MAX_TEAM_PLAYERS:
                raise serializers.ValidationError(
                    {"team": f"{team.name} already has the maximum of {MAX_TEAM_PLAYERS} players."}
                )
        leadership = attrs.get("leadership")
        if leadership is None and self.instance:
            leadership = self.instance.leadership
        if team and leadership in ("C", "VC"):
            qs = Player.objects.filter(team=team, leadership=leadership)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            existing = qs.first()
            if existing:
                label = "Captain" if leadership == "C" else "Vice-Captain"
                raise serializers.ValidationError(
                    {"leadership": f"{team.name} already has a {label} ({existing.name})."}
                )
        return attrs


class TournamentSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source="owner.email", read_only=True, default=None)
    team_count = serializers.IntegerField(source="teams.count", read_only=True)
    match_count = serializers.IntegerField(source="matches.count", read_only=True)
    live_count = serializers.SerializerMethodField()
    upcoming_count = serializers.SerializerMethodField()
    completed_count = serializers.SerializerMethodField()

    class Meta:
        model = Tournament
        fields = [
            "id",
            "owner",
            "owner_email",
            "name",
            "location",
            "created",
            "team_count",
            "match_count",
            "live_count",
            "upcoming_count",
            "completed_count",
        ]
        read_only_fields = ["owner"]

    def to_internal_value(self, data):
        mutable = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in mutable and isinstance(mutable["name"], str):
            mutable["name"] = mutable["name"].strip()
        if "location" in mutable and isinstance(mutable["location"], str):
            mutable["location"] = mutable["location"].strip()
        return super().to_internal_value(mutable)

    def get_live_count(self, obj):
        return obj.matches.filter(status="LIVE").count()

    def get_upcoming_count(self, obj):
        return obj.matches.filter(status="UPCOMING").count()

    def get_completed_count(self, obj):
        return obj.matches.filter(status="DONE").count()


class TeamSerializer(serializers.ModelSerializer):
    players = PlayerSerializer(many=True, read_only=True)
    tournament_name = serializers.CharField(source="tournament.name", read_only=True)

    class Meta:
        model = Team
        fields = ["id", "tournament", "tournament_name", "name", "city", "players"]

    def to_internal_value(self, data):
        mutable = data.copy() if hasattr(data, "copy") else dict(data)
        if "name" in mutable and isinstance(mutable["name"], str):
            mutable["name"] = mutable["name"].strip()
        return super().to_internal_value(mutable)

    def validate(self, attrs):
        tournament = attrs.get("tournament") or getattr(self.instance, "tournament", None)
        name = attrs.get("name") if "name" in attrs else getattr(self.instance, "name", "")
        if tournament and name:
            qs = Team.objects.filter(tournament=tournament, name__iexact=name)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(
                    {"name": f'A team named "{name}" already exists in {tournament.name}.'}
                )
        return attrs


def compute_man_of_the_match(match):
    """Return (Player | None, stats_dict | None) for the top performer in a match."""
    balls = list(
        Ball.objects.filter(match=match)
        .select_related("batter", "batter__team", "bowler", "bowler__team")
        .order_by("id")
    )
    if not balls:
        return None, None

    stats = {}

    def entry(player):
        return stats.setdefault(
            player.email,
            {
                "player": player,
                "runs": 0,
                "balls": 0,
                "fours": 0,
                "sixes": 0,
                "legal_balls": 0,
                "runs_conceded": 0,
                "wickets": 0,
            },
        )

    for b in balls:
        bt = entry(b.batter)
        bt["runs"] += b.runs
        if b.extra_type != "WD":
            bt["balls"] += 1
        if b.runs == 4:
            bt["fours"] += 1
        if b.runs == 6:
            bt["sixes"] += 1

        bw = entry(b.bowler)
        bw["legal_balls"] += int(b.legal)
        bw["runs_conceded"] += b.runs + (b.extra_runs if b.extra_type in ("WD", "NB") else 0)
        if b.is_wicket and b.dismissal_type != "RUN_OUT":
            bw["wickets"] += 1

    best_key = None
    best_item = None
    best_points = 0

    for item in stats.values():
        pts = item["runs"] + item["fours"] + (2 * item["sixes"])
        if item["runs"] >= 100:
            pts += 50
        elif item["runs"] >= 50:
            pts += 25
        elif item["runs"] >= 30:
            pts += 10
        if item["balls"] >= 6:
            sr = (item["runs"] * 100) / item["balls"]
            if sr >= 200:
                pts += 10
            elif sr >= 150:
                pts += 5

        pts += item["wickets"] * 25
        if item["wickets"] >= 5:
            pts += 25
        elif item["wickets"] >= 3:
            pts += 10
        if item["legal_balls"] >= 6:
            econ = (item["runs_conceded"] * 6) / item["legal_balls"]
            if econ <= 5.0:
                pts += 10
            elif econ <= 7.0:
                pts += 5

        sort_key = (
            pts,
            item["runs"] + (item["wickets"] * 25),
            item["wickets"],
            item["runs"],
            -item["runs_conceded"],
            item["player"].email,
        )
        if best_key is None or sort_key > best_key:
            best_key = sort_key
            best_item = item
            best_points = pts

    if not best_item:
        return None, None

    p = best_item["player"]
    parts = []
    if best_item["balls"] > 0 or best_item["runs"] > 0:
        parts.append(f"{best_item['runs']} ({best_item['balls']})")
    if best_item["legal_balls"] > 0 or best_item["wickets"] > 0:
        ov = f"{best_item['legal_balls'] // 6}.{best_item['legal_balls'] % 6}"
        parts.append(f"{best_item['wickets']}/{best_item['runs_conceded']} ({ov} ov)")

    detail = {
        "email": p.email,
        "name": p.name,
        "team_name": p.team.name,
        "runs": best_item["runs"],
        "balls": best_item["balls"],
        "wickets": best_item["wickets"],
        "runs_conceded": best_item["runs_conceded"],
        "overs": f"{best_item['legal_balls'] // 6}.{best_item['legal_balls'] % 6}",
        "points": best_points,
        "summary": " · ".join(parts),
    }
    return p, detail


def compute_match_result(match, innings_summary=None):
    summary = innings_summary if innings_summary is not None else build_innings_summary(match)
    inn1 = summary.get("1")
    if not inn1:
        return None
    inn1_runs = inn1["runs"]
    target = inn1_runs + 1
    inn2 = summary.get("2")
    team_a_name = match.team_a.name
    team_b_name = match.team_b.name

    if not inn2:
        if match.status == "DONE":
            margin = inn1_runs
            return {
                "target": target,
                "winner_team": team_a_name,
                "margin_type": "runs",
                "margin": margin,
                "text": f"{team_a_name} won the match by {margin} {'run' if margin == 1 else 'runs'}",
                "need_runs": target,
            }
        return {
            "target": target,
            "winner_team": None,
            "margin_type": None,
            "margin": None,
            "text": None,
            "need_runs": target,
        }

    inn2_runs = inn2["runs"]
    inn2_wickets = inn2["wickets"]
    if inn2_runs >= target:
        wkts_left = max(10 - inn2_wickets, 0)
        return {
            "target": target,
            "winner_team": team_b_name,
            "margin_type": "wickets",
            "margin": wkts_left,
            "text": f"{team_b_name} won the match by {wkts_left} {'wicket' if wkts_left == 1 else 'wickets'}",
            "need_runs": 0,
        }

    if inn2["innings_complete"] or match.status == "DONE":
        if inn2_runs == inn1_runs:
            return {
                "target": target,
                "winner_team": None,
                "margin_type": "tie",
                "margin": 0,
                "text": f"Match tied ({inn1_runs} - {inn2_runs})",
                "need_runs": 0,
            }
        margin = inn1_runs - inn2_runs
        return {
            "target": target,
            "winner_team": team_a_name,
            "margin_type": "runs",
            "margin": margin,
            "text": f"{team_a_name} won the match by {margin} {'run' if margin == 1 else 'runs'}",
            "need_runs": 0,
        }

    return {
        "target": target,
        "winner_team": None,
        "margin_type": None,
        "margin": None,
        "text": None,
        "need_runs": target - inn2_runs,
    }


def should_auto_complete_match(match):
    summary = build_innings_summary(match)
    inn1 = summary.get("1")
    inn2 = summary.get("2")
    if not inn1 or not inn2:
        return False
    return inn2["runs"] > inn1["runs"] or inn2["innings_complete"]


def sync_match_completion(match):
    if match.status == "LIVE" and should_auto_complete_match(match):
        motm, _ = compute_man_of_the_match(match)
        match.status = "DONE"
        match.man_of_the_match = motm
        match.save(update_fields=["status", "man_of_the_match"])
    return match


class MatchSerializer(serializers.ModelSerializer):
    tournament_name = serializers.CharField(source="tournament.name", read_only=True)
    team_a_name = serializers.CharField(source="team_a.name", read_only=True)
    team_b_name = serializers.CharField(source="team_b.name", read_only=True)
    effective_innings_1_overs = serializers.SerializerMethodField()
    effective_innings_2_overs = serializers.SerializerMethodField()
    man_of_the_match_detail = serializers.SerializerMethodField()
    result = serializers.SerializerMethodField()

    class Meta:
        model = Match
        fields = "__all__"

    def get_effective_innings_1_overs(self, obj):
        return obj.overs_for_innings(1)

    def get_effective_innings_2_overs(self, obj):
        return obj.overs_for_innings(2)

    def get_result(self, obj):
        return compute_match_result(obj)

    def get_man_of_the_match_detail(self, obj):
        if not obj.man_of_the_match_id:
            return None
        _, detail = compute_man_of_the_match(obj)
        if detail and detail["email"] == obj.man_of_the_match_id:
            return detail
        p = obj.man_of_the_match
        return {
            "email": p.email,
            "name": p.name,
            "team_name": p.team.name,
            "runs": 0,
            "balls": 0,
            "wickets": 0,
            "runs_conceded": 0,
            "overs": "0.0",
            "points": 0,
            "summary": "",
        }

    def update(self, instance, validated_data):
        prev_status = instance.status
        instance = super().update(instance, validated_data)
        if instance.status == "DONE" and prev_status != "DONE":
            motm, _ = compute_man_of_the_match(instance)
            if instance.man_of_the_match_id != (motm.email if motm else None):
                instance.man_of_the_match = motm
                instance.save(update_fields=["man_of_the_match"])
        elif instance.status == "LIVE" and instance.man_of_the_match_id is not None:
            instance.man_of_the_match = None
            instance.save(update_fields=["man_of_the_match"])
        return instance

    def _validate_over_value(self, value, field_name):
        if value is not None and not (1 <= value <= 50):
            raise serializers.ValidationError({field_name: "Overs must be between 1 and 50."})

    def validate(self, attrs):
        tournament = attrs.get("tournament") or getattr(self.instance, "tournament", None)
        team_a = attrs.get("team_a") or getattr(self.instance, "team_a", None)
        team_b = attrs.get("team_b") or getattr(self.instance, "team_b", None)
        if team_a and team_b and team_a.id == team_b.id:
            raise serializers.ValidationError({"team_b": "Pick two different teams."})
        if tournament and team_a and team_a.tournament_id != tournament.id:
            raise serializers.ValidationError({"team_a": f"{team_a.name} does not belong to {tournament.name}."})
        if tournament and team_b and team_b.tournament_id != tournament.id:
            raise serializers.ValidationError({"team_b": f"{team_b.name} does not belong to {tournament.name}."})

        if self.instance is None:
            for team_obj, field in ((team_a, "team_a"), (team_b, "team_b")):
                if not team_obj:
                    continue
                players = list(team_obj.players.all())
                missing = []
                if len(players) < MIN_TEAM_PLAYERS:
                    missing.append(f"at least {MIN_TEAM_PLAYERS} players (currently {len(players)})")
                if len(players) > MAX_TEAM_PLAYERS:
                    missing.append(f"at most {MAX_TEAM_PLAYERS} players (currently {len(players)})")
                if not any(p.leadership == "C" for p in players):
                    missing.append("1 Captain")
                if not any(p.leadership == "VC" for p in players):
                    missing.append("1 Vice-Captain")
                if not any(p.role == "WK" for p in players):
                    missing.append("1 Wicket-keeper")
                if missing:
                    raise serializers.ValidationError(
                        {field: f"{team_obj.name} needs {', '.join(missing)}."}
                    )

        base_overs = attrs.get("overs", getattr(self.instance, "overs", 20))
        inn1 = attrs.get("innings_1_overs", getattr(self.instance, "innings_1_overs", None))
        inn2 = attrs.get("innings_2_overs", getattr(self.instance, "innings_2_overs", None))
        self._validate_over_value(base_overs, "overs")
        self._validate_over_value(inn1, "innings_1_overs")
        self._validate_over_value(inn2, "innings_2_overs")

        if self.instance:
            for inn_num, field_name, eff_val in (
                (1, "innings_1_overs", inn1 if inn1 is not None else base_overs),
                (2, "innings_2_overs", inn2 if inn2 is not None else base_overs),
            ):
                legal = sum(
                    1
                    for b in self.instance.balls.filter(innings=inn_num)
                    if b.legal
                )
                min_overs = math.ceil(legal / 6) if legal > 0 else 1
                if eff_val < min_overs:
                    overs_str = f"{legal // 6}.{legal % 6}"
                    raise serializers.ValidationError(
                        {
                            field_name: f"Cannot set Innings {inn_num} overs below {min_overs} because {overs_str} overs have already been bowled."
                        }
                    )
        return attrs


class BallSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ball
        fields = "__all__"

    def validate(self, attrs):
        match = attrs.get("match") or getattr(self.instance, "match", None)
        innings = attrs.get("innings") or getattr(self.instance, "innings", 1)
        batter = attrs.get("batter") or getattr(self.instance, "batter", None)
        non_striker = attrs.get("non_striker") if "non_striker" in attrs else getattr(self.instance, "non_striker", None)
        bowler = attrs.get("bowler") or getattr(self.instance, "bowler", None)
        is_wicket = attrs.get("is_wicket", getattr(self.instance, "is_wicket", False))
        dismissal_type = attrs.get("dismissal_type", getattr(self.instance, "dismissal_type", ""))
        dismissed_batter = (
            attrs.get("dismissed_batter")
            if "dismissed_batter" in attrs
            else getattr(self.instance, "dismissed_batter", None)
        )

        if innings not in (1, 2):
            raise serializers.ValidationError({"innings": "Innings must be 1 or 2."})

        if self.instance is None and match and batter and bowler:
            if match.status == "UPCOMING":
                raise serializers.ValidationError(
                    {"detail": "This match is Upcoming. Start the match before recording balls."}
                )
            if match.status == "DONE":
                raise serializers.ValidationError(
                    {"detail": "This match is marked as completed. Reopen it to record more balls."}
                )

            if non_striker and non_striker.email == batter.email:
                raise serializers.ValidationError(
                    {"non_striker": "Striker and non-striker must be different players."}
                )

            state = get_innings_state(match, innings)

            if state["innings_complete"]:
                raise serializers.ValidationError(
                    {
                        "detail": f"Innings {innings} has reached its limit of {state['max_overs']} overs. Edit the total overs for this innings to continue."
                    }
                )

            if batter.email in state["out_batter_emails"]:
                raise serializers.ValidationError(
                    {
                        "batter": f"{batter.name} is already out and locked for this innings. Please select a different batter."
                    }
                )

            if non_striker and non_striker.email in state["out_batter_emails"]:
                raise serializers.ValidationError(
                    {
                        "non_striker": f"{non_striker.name} is already out and locked for this innings. Please select a different non-striker."
                    }
                )

            restricted = state["prev_over_bowler"]
            if restricted and bowler.email == restricted.email:
                raise serializers.ValidationError(
                    {
                        "bowler": f"{bowler.name} bowled 6 legal deliveries in the previous over and cannot bowl the succeeding over. Please select a different bowler."
                    }
                )

            if is_wicket:
                if dismissal_type == "RUN_OUT":
                    if dismissed_batter is None:
                        attrs["dismissed_batter"] = batter
                    elif dismissed_batter.email not in {
                        batter.email,
                        *( [non_striker.email] if non_striker else [] ),
                    }:
                        raise serializers.ValidationError(
                            {"dismissed_batter": "Run-out batter must be either the striker or the non-striker."}
                        )
                else:
                    attrs["dismissed_batter"] = batter
            else:
                attrs["dismissal_type"] = ""
                attrs["dismissed_batter"] = None
                attrs["batters_crossed"] = False

        return attrs

    def create(self, validated_data):
        with transaction.atomic():
            ball = super().create(validated_data)
            if ball.innings == 2 and ball.match.status == "LIVE" and should_auto_complete_match(ball.match):
                motm, _ = compute_man_of_the_match(ball.match)
                ball.match.status = "DONE"
                ball.match.man_of_the_match = motm
                ball.match.save(update_fields=["status", "man_of_the_match"])
            return ball
