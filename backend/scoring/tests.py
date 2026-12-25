from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from .models import Tournament, Team, Player, Match, Ball

User = get_user_model()


class ScoringRulesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organizer = User.objects.create_user(
            username="org@example.com", email="org@example.com", password="password123"
        )
        self.client.force_authenticate(user=self.organizer)
        self.tournament = Tournament.objects.create(owner=self.organizer, name="Cup One", location="Ground A")
        self.team_a = Team.objects.create(tournament=self.tournament, name="Alpha")
        self.team_b = Team.objects.create(tournament=self.tournament, name="Beta")

        self.a1 = Player.objects.create(
            email="a1@example.com", phone="9000000001", team=self.team_a, name="A1", role="BAT", leadership="C"
        )
        self.a2 = Player.objects.create(
            email="a2@example.com", phone="9000000002", team=self.team_a, name="A2", role="BAT", leadership="VC"
        )
        self.b1 = Player.objects.create(
            email="b1@example.com", phone="9000000011", team=self.team_b, name="B1", role="BOWL", leadership="C"
        )
        self.b2 = Player.objects.create(
            email="b2@example.com", phone="9000000012", team=self.team_b, name="B2", role="BOWL", leadership="VC"
        )
        self.match = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=2, status="LIVE"
        )

    def _post_ball(
        self, batter, bowler, runs=0, extra_type="", extra_runs=0, is_wicket=False, innings=1, dismissal_type=""
    ):
        batting_team = self.team_a if innings == 1 else self.team_b
        return self.client.post(
            "/api/balls/",
            {
                "match": self.match.id,
                "innings": innings,
                "batting_team": batting_team.id,
                "batter": batter.email,
                "bowler": bowler.email,
                "runs": runs,
                "extra_type": extra_type,
                "extra_runs": extra_runs,
                "is_wicket": is_wicket,
                "dismissal_type": dismissal_type,
            },
            format="json",
        )

    def test_player_email_pk_and_unique_phone(self):
        # Create works and normalizes email to lowercase
        res = self.client.post(
            "/api/players/",
            {"team": self.team_a.id, "name": "A3", "email": "A3@Example.COM", "phone": "9000000003", "role": "ALL"},
            format="json",
        )
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["email"], "a3@example.com")

        # Duplicate email rejected (case-insensitive)
        dup_email = self.client.post(
            "/api/players/",
            {"team": self.team_a.id, "name": "A4", "email": "a3@example.com", "phone": "9000000004", "role": "BAT"},
            format="json",
        )
        self.assertEqual(dup_email.status_code, 400)
        self.assertIn("email", dup_email.data)

        # Duplicate phone rejected
        dup_phone = self.client.post(
            "/api/players/",
            {"team": self.team_a.id, "name": "A4", "email": "a4@example.com", "phone": "9000000003", "role": "BAT"},
            format="json",
        )
        self.assertEqual(dup_phone.status_code, 400)
        self.assertIn("phone", dup_phone.data)

        # Phone must be strictly 10 digits (0-9 only)
        for bad_phone in ("12345", "12345678901", "98765abcde", "+919876543210", "98765 43210"):
            bad = self.client.post(
                "/api/players/",
                {"team": self.team_a.id, "name": "A5", "email": "a5@example.com", "phone": bad_phone, "role": "BAT"},
                format="json",
            )
            self.assertEqual(bad.status_code, 400, f"Expected 400 for phone={bad_phone!r}")
            self.assertIn("phone", bad.data)

        # Email with '@' and '.' works in detail route
        detail = self.client.get("/api/players/a3@example.com/")
        self.assertEqual(detail.status_code, 200)

        # Changing email PK via PATCH rejected
        bad_patch = self.client.patch(
            "/api/players/a3@example.com/",
            {"email": "new@example.com"},
            format="json",
        )
        self.assertEqual(bad_patch.status_code, 400)
        self.assertIn("email", bad_patch.data)

        # Updating phone/name works via email URL
        ok_patch = self.client.patch(
            "/api/players/a3@example.com/",
            {"phone": "9000000099", "name": "A3 Updated"},
            format="json",
        )
        self.assertEqual(ok_patch.status_code, 200, ok_patch.data)
        self.assertEqual(ok_patch.data["phone"], "9000000099")

        # Delete via email URL works
        deleted = self.client.delete("/api/players/a3@example.com/")
        self.assertEqual(deleted.status_code, 204)

    def test_batsman_locked_when_out(self):
        # Record a wicket on A1
        res = self._post_ball(self.a1, self.b1, is_wicket=True)
        self.assertEqual(res.status_code, 201, res.data)

        # A1 must now be locked
        blocked = self._post_ball(self.a1, self.b1, runs=4)
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("batter", blocked.data)

        # Summary reports A1 in out_batter_emails
        summary = self.client.get(f"/api/matches/{self.match.id}/summary/")
        self.assertEqual(summary.status_code, 200)
        inn1 = summary.data["innings"]["1"]
        self.assertIn(self.a1.email, inn1["out_batter_emails"])
        self.assertTrue(inn1["batters"][self.a1.email]["locked"])

        # A2 can still bat
        ok = self._post_ball(self.a2, self.b1, runs=2)
        self.assertEqual(ok.status_code, 201, ok.data)

    def test_bowler_change_after_6_legal_deliveries_no_consecutive_overs(self):
        # Increase overs so we can test 3 overs
        self.client.patch(f"/api/matches/{self.match.id}/", {"innings_1_overs": 3}, format="json")

        # Over 1: 1 wide + 1 no-ball (not legal) + 6 legal balls by b1
        self.assertEqual(self._post_ball(self.a1, self.b1, extra_type="WD", extra_runs=1).status_code, 201)
        self.assertEqual(self._post_ball(self.a1, self.b1, runs=1, extra_type="NB", extra_runs=1).status_code, 201)
        for _ in range(6):
            r = self._post_ball(self.a1, self.b1, runs=1)
            self.assertEqual(r.status_code, 201, r.data)

        # b1 is now restricted (over 1 complete)
        summary = self.client.get(f"/api/matches/{self.match.id}/summary/").data["innings"]["1"]
        self.assertTrue(summary["over_complete"])
        self.assertEqual(summary["restricted_bowler_email"], self.b1.email)

        # b1 cannot bowl legal ball or wide in succeeding over 2
        self.assertEqual(self._post_ball(self.a1, self.b1, runs=0).status_code, 400)
        self.assertEqual(self._post_ball(self.a1, self.b1, extra_type="WD", extra_runs=1).status_code, 400)

        # b2 bowls over 2 (6 legal deliveries)
        self.assertEqual(self._post_ball(self.a1, self.b2, runs=1).status_code, 201)
        # Even mid-over 2, b1 still cannot bowl
        self.assertEqual(self._post_ball(self.a1, self.b1, runs=1).status_code, 400)
        for _ in range(5):
            self.assertEqual(self._post_ball(self.a1, self.b2, runs=1).status_code, 201)

        # Over 3: b2 is now restricted, b1 CAN bowl again!
        self.assertEqual(self._post_ball(self.a1, self.b2, runs=1).status_code, 400)
        self.assertEqual(self._post_ball(self.a1, self.b1, runs=2).status_code, 201)

        # Undo restores previous state
        self.client.post(f"/api/matches/{self.match.id}/undo/")
        self.assertEqual(
            self.client.get(f"/api/matches/{self.match.id}/summary/").data["innings"]["1"]["restricted_bowler_email"],
            self.b2.email,
        )

    def test_editable_total_overs_per_innings(self):
        # Bowl 1 over (6 legal) + 1 ball (1.1 ov) in innings 1
        for _ in range(6):
            self.assertEqual(self._post_ball(self.a1, self.b1, runs=1).status_code, 201)
        self.assertEqual(self._post_ball(self.a1, self.b2, runs=1).status_code, 201)

        # Cannot reduce innings 1 below 2 overs since 1.1 ov already bowled
        bad = self.client.patch(f"/api/matches/{self.match.id}/", {"innings_1_overs": 1}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("innings_1_overs", bad.data)

        # Finish over 2 (reaches match default 2 overs)
        for _ in range(5):
            self.assertEqual(self._post_ball(self.a1, self.b2, runs=0).status_code, 201)

        # Cannot bowl 13th legal ball
        blocked = self._post_ball(self.a1, self.b1, runs=1)
        self.assertEqual(blocked.status_code, 400)

        # Edit innings 1 overs up to 3 (innings 2 remains 2)
        ok = self.client.patch(f"/api/matches/{self.match.id}/", {"innings_1_overs": 3}, format="json")
        self.assertEqual(ok.status_code, 200, ok.data)
        self.assertEqual(ok.data["effective_innings_1_overs"], 3)
        self.assertEqual(ok.data["effective_innings_2_overs"], 2)

        # Now scoring in innings 1 is allowed again!
        self.assertEqual(self._post_ball(self.a1, self.b1, runs=4).status_code, 201)

    def test_live_matches_endpoint(self):
        done_match = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=10, status="DONE"
        )
        self._post_ball(self.a1, self.b1, runs=6)

        live_res = self.client.get(f"/api/matches/live/?tournament={self.tournament.id}")
        self.assertEqual(live_res.status_code, 200)
        self.assertEqual(live_res.data["count"], 1)
        self.assertIn("updated_at", live_res.data)
        match_ids = [item["match"]["id"] for item in live_res.data["matches"]]
        self.assertIn(self.match.id, match_ids)
        self.assertNotIn(done_match.id, match_ids)
        inn1 = live_res.data["matches"][0]["innings"]["1"]
        self.assertEqual(inn1["runs"], 6)
        self.assertEqual(inn1["overs"], "0.1")
        self.assertEqual(inn1["run_rate"], 36.0)

    def test_tournament_scoping_teams_matches_leaderboard(self):
        t2_res = self.client.post(
            "/api/tournaments/", {"name": "Cup Two", "location": "Ground B"}, format="json"
        )
        self.assertEqual(t2_res.status_code, 201, t2_res.data)
        t2_id = t2_res.data["id"]

        # Same team name allowed in a different tournament
        team_res = self.client.post(
            "/api/teams/", {"tournament": t2_id, "name": "Alpha"}, format="json"
        )
        self.assertEqual(team_res.status_code, 201, team_res.data)

        # Cannot create match mixing teams from different tournaments
        bad_match = self.client.post(
            "/api/matches/",
            {"tournament": t2_id, "team_a": team_res.data["id"], "team_b": self.team_b.id, "overs": 10},
            format="json",
        )
        self.assertEqual(bad_match.status_code, 400)

        # Record runs in Cup One; Cup Two leaderboard must stay empty
        self._post_ball(self.a1, self.b1, runs=4)
        self.assertEqual(len(self.client.get(f"/api/leaderboard/?tournament={self.tournament.id}").data["batters"]), 1)
        self.assertEqual(len(self.client.get(f"/api/leaderboard/?tournament={t2_id}").data["batters"]), 0)
        self.assertEqual(len(self.client.get(f"/api/teams/?tournament={t2_id}").data), 1)
        self.assertEqual(len(self.client.get(f"/api/matches/?tournament={t2_id}").data), 0)

        # Tournament list includes counts
        tlist = {t["id"]: t for t in self.client.get("/api/tournaments/").data}
        self.assertEqual(tlist[self.tournament.id]["team_count"], 2)
        self.assertEqual(tlist[self.tournament.id]["match_count"], 1)
        self.assertEqual(tlist[self.tournament.id]["live_count"], 1)
        self.assertEqual(tlist[t2_id]["team_count"], 1)
        self.assertEqual(tlist[t2_id]["match_count"], 0)

    def test_squad_size_min_11_max_15_and_wicket_keeper_required(self):
        t = Tournament.objects.create(owner=self.organizer, name="Squad Cup")
        ta = Team.objects.create(tournament=t, name="TA")
        tb = Team.objects.create(tournament=t, name="TB")

        # Add 10 players to TA (C, VC, WK included)
        for i in range(1, 11):
            role = "WK" if i == 3 else "BAT"
            lead = "C" if i == 1 else ("VC" if i == 2 else "")
            r = self.client.post(
                "/api/players/",
                {"team": ta.id, "name": f"TA{i}", "email": f"ta{i}@ex.com", "phone": f"9200000{i:03d}", "role": role, "leadership": lead},
                format="json",
            )
            self.assertEqual(r.status_code, 201, r.data)

        # Add 11 players to TB WITHOUT a wicket-keeper
        for i in range(1, 12):
            lead = "C" if i == 1 else ("VC" if i == 2 else "")
            r = self.client.post(
                "/api/players/",
                {"team": tb.id, "name": f"TB{i}", "email": f"tb{i}@ex.com", "phone": f"9300000{i:03d}", "role": "BAT", "leadership": lead},
                format="json",
            )
            self.assertEqual(r.status_code, 201, r.data)

        # Match creation fails: TA < 11 players and TB missing WK
        bad = self.client.post(
            "/api/matches/",
            {"tournament": t.id, "team_a": ta.id, "team_b": tb.id, "overs": 10},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)

        # Fix TA to 11 players and TB player 3 to WK -> match creation succeeds
        self.client.post(
            "/api/players/",
            {"team": ta.id, "name": "TA11", "email": "ta11@ex.com", "phone": "9200000011", "role": "BOWL"},
            format="json",
        )
        self.client.patch("/api/players/tb3@ex.com/", {"role": "WK"}, format="json")
        ok = self.client.post(
            "/api/matches/",
            {"tournament": t.id, "team_a": ta.id, "team_b": tb.id, "overs": 10},
            format="json",
        )
        self.assertEqual(ok.status_code, 201, ok.data)

        # Fill TA to max 15 players -> 16th rejected
        for i in range(12, 16):
            r = self.client.post(
                "/api/players/",
                {"team": ta.id, "name": f"TA{i}", "email": f"ta{i}@ex.com", "phone": f"9200000{i:03d}", "role": "BOWL"},
                format="json",
            )
            self.assertEqual(r.status_code, 201, r.data)
        overflow = self.client.post(
            "/api/players/",
            {"team": ta.id, "name": "TA16", "email": "ta16@ex.com", "phone": "9200000016", "role": "BAT"},
            format="json",
        )
        self.assertEqual(overflow.status_code, 400)
        self.assertIn("team", overflow.data)

    def test_player_profile_stats_and_history(self):
        self._post_ball(self.a1, self.b1, runs=4)
        self._post_ball(self.a1, self.b1, runs=6)
        self._post_ball(self.a1, self.b1, is_wicket=True, dismissal_type="CAUGHT")

        bat_prof = self.client.get(f"/api/players/{self.a1.email}/profile/")
        self.assertEqual(bat_prof.status_code, 200)
        self.assertEqual(bat_prof.data["matches_played"], 1)
        self.assertEqual(bat_prof.data["batting"]["runs"], 10)
        self.assertEqual(bat_prof.data["batting"]["balls"], 3)
        self.assertEqual(bat_prof.data["batting"]["fours"], 1)
        self.assertEqual(bat_prof.data["batting"]["sixes"], 1)
        self.assertEqual(bat_prof.data["batting"]["dismissals"], 1)
        self.assertEqual(bat_prof.data["batting"]["highest_score"], 10)
        self.assertEqual(bat_prof.data["matches"][0]["opponent"], "Beta")

        bowl_prof = self.client.get(f"/api/players/{self.b1.email}/profile/")
        self.assertEqual(bowl_prof.status_code, 200)
        self.assertEqual(bowl_prof.data["bowling"]["overs"], "0.3")
        self.assertEqual(bowl_prof.data["bowling"]["runs_conceded"], 10)
        self.assertEqual(bowl_prof.data["bowling"]["wickets"], 1)
        self.assertEqual(bowl_prof.data["bowling"]["best_bowling"], "1/10")

    def test_batting_strike_rate_and_bowling_economy(self):
        # 1 wide + 6 legal balls: 4, 2, 0, 1, 0, W (7 bat runs + 1 wide extra = 8 conceded by b1)
        self.assertEqual(self._post_ball(self.a1, self.b1, extra_type="WD", extra_runs=1).status_code, 201)
        for r in (4, 2, 0, 1, 0):
            self.assertEqual(self._post_ball(self.a1, self.b1, runs=r).status_code, 201)
        self.assertEqual(self._post_ball(self.a1, self.b1, is_wicket=True, dismissal_type="BOWLED").status_code, 201)

        summary = self.client.get(f"/api/matches/{self.match.id}/summary/").data["innings"]["1"]
        bt = summary["batters"][self.a1.email]
        bw = summary["bowlers"][self.b1.email]
        # 7 runs off 6 balls => SR 116.67; 8 runs in 1.0 ov => Econ 8.0
        self.assertEqual(bt["strike_rate"], 116.67)
        self.assertEqual(bw["economy"], 8.0)

        lb = self.client.get(f"/api/leaderboard/?tournament={self.tournament.id}").data
        self.assertEqual(lb["batters"][0]["strike_rate"], 116.67)
        self.assertEqual(lb["bowlers"][0]["economy"], 8.0)
        self.assertEqual(lb["bowlers"][0]["overs"], "1.0")

    def test_auto_man_of_the_match_on_match_end(self):
        # a1 scores 12 runs; b1 takes 2 wickets (a1, a2) -> b1 wins MOTM
        for r in (4, 4, 4):
            self.assertEqual(self._post_ball(self.a1, self.b1, runs=r).status_code, 201)
        self.assertEqual(self._post_ball(self.a1, self.b1, is_wicket=True, dismissal_type="BOWLED").status_code, 201)
        self.assertEqual(self._post_ball(self.a2, self.b1, is_wicket=True, dismissal_type="CAUGHT").status_code, 201)

        # End match -> MOTM automatically selected
        done_res = self.client.patch(f"/api/matches/{self.match.id}/", {"status": "DONE"}, format="json")
        self.assertEqual(done_res.status_code, 200, done_res.data)
        self.assertEqual(done_res.data["man_of_the_match"], self.b1.email)
        self.assertEqual(done_res.data["man_of_the_match_detail"]["email"], self.b1.email)
        self.assertEqual(done_res.data["man_of_the_match_detail"]["wickets"], 2)

        # Player profile reflects MOTM award
        prof = self.client.get(f"/api/players/{self.b1.email}/profile/").data
        self.assertEqual(prof["motm_count"], 1)
        self.assertTrue(prof["matches"][0]["is_motm"])

        # Reopening match clears MOTM
        reopen_res = self.client.patch(f"/api/matches/{self.match.id}/", {"status": "LIVE"}, format="json")
        self.assertEqual(reopen_res.status_code, 200)
        self.assertIsNone(reopen_res.data["man_of_the_match"])
        self.assertIsNone(reopen_res.data["man_of_the_match_detail"])

    def test_target_chased_auto_completes_with_wickets_margin(self):
        # Innings 1: Alpha scores 10 runs in 1 over (overs=1)
        m = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=1, status="LIVE"
        )
        for r in (4, 6):
            self.assertEqual(
                self.client.post(
                    "/api/balls/",
                    {"match": m.id, "innings": 1, "batting_team": self.team_a.id, "batter": self.a1.email, "bowler": self.b1.email, "runs": r},
                    format="json",
                ).status_code,
                201,
            )

        # Innings 2: Beta loses 2 wickets, then chases 11 (6 + 6 = 12) -> auto-DONE, won by 8 wickets
        self.assertEqual(
            self.client.post(
                "/api/balls/",
                {"match": m.id, "innings": 2, "batting_team": self.team_b.id, "batter": self.b1.email, "bowler": self.a1.email, "is_wicket": True, "dismissal_type": "BOWLED"},
                format="json",
            ).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(
                "/api/balls/",
                {"match": m.id, "innings": 2, "batting_team": self.team_b.id, "batter": self.b2.email, "bowler": self.a1.email, "runs": 6},
                format="json",
            ).status_code,
            201,
        )
        self.assertEqual(
            self.client.post(
                "/api/balls/",
                {"match": m.id, "innings": 2, "batting_team": self.team_b.id, "batter": self.b2.email, "bowler": self.a1.email, "runs": 6},
                format="json",
            ).status_code,
            201,
        )

        summary = self.client.get(f"/api/matches/{m.id}/summary/").data["match"]
        self.assertEqual(summary["status"], "DONE")
        self.assertIsNotNone(summary["man_of_the_match"])
        self.assertEqual(summary["result"]["target"], 11)
        self.assertEqual(summary["result"]["winner_team"], "Beta")
        self.assertEqual(summary["result"]["margin_type"], "wickets")
        self.assertEqual(summary["result"]["margin"], 9)
        self.assertEqual(summary["result"]["text"], "Beta won the match by 9 wickets")

        # Undo winning ball reopens match
        self.client.post(f"/api/matches/{m.id}/undo/")
        reopened = self.client.get(f"/api/matches/{m.id}/summary/").data["match"]
        self.assertEqual(reopened["status"], "LIVE")
        self.assertIsNone(reopened["man_of_the_match"])
        self.assertEqual(reopened["result"]["need_runs"], 5)

    def test_target_not_chased_first_batting_team_wins_by_runs(self):
        m = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=1, status="LIVE"
        )
        # Innings 1: Alpha scores 20 runs
        for _ in range(3):
            self.client.post(
                "/api/balls/",
                {"match": m.id, "innings": 1, "batting_team": self.team_a.id, "batter": self.a1.email, "bowler": self.b1.email, "runs": 6},
                format="json",
            )
        self.client.post(
            "/api/balls/",
            {"match": m.id, "innings": 1, "batting_team": self.team_a.id, "batter": self.a1.email, "bowler": self.b1.email, "runs": 2},
            format="json",
        )

        # Innings 2: Beta bowls out 1 over (6 legal balls) for 8 runs -> auto-DONE, Alpha wins by 12 runs
        for r in (4, 0, 2, 0, 2, 0):
            self.assertEqual(
                self.client.post(
                    "/api/balls/",
                    {"match": m.id, "innings": 2, "batting_team": self.team_b.id, "batter": self.b1.email, "bowler": self.a1.email, "runs": r},
                    format="json",
                ).status_code,
                201,
            )

        summary = self.client.get(f"/api/matches/{m.id}/summary/").data["match"]
        self.assertEqual(summary["status"], "DONE")
        self.assertIsNotNone(summary["man_of_the_match"])
        self.assertEqual(summary["result"]["winner_team"], "Alpha")
        self.assertEqual(summary["result"]["margin_type"], "runs")
        self.assertEqual(summary["result"]["margin"], 12)
        self.assertEqual(summary["result"]["text"], "Alpha won the match by 12 runs")


class DashboardAndAuthTests(TestCase):
    def setUp(self):
        self.anon = APIClient()
        self.owner = User.objects.create_user(
            username="owner@example.com", email="owner@example.com", password="secret123"
        )
        self.t = Tournament.objects.create(owner=self.owner, name="Public Cup", location="City Stadium")
        self.ta = Team.objects.create(tournament=self.t, name="Tigers")
        self.tb = Team.objects.create(tournament=self.t, name="Lions")
        self.upcoming = Match.objects.create(
            tournament=self.t, team_a=self.ta, team_b=self.tb, overs=10, status="UPCOMING"
        )

    def test_public_dashboard_reads_without_login_and_blocks_writes(self):
        # Anonymous users can read tournaments, matches (live/upcoming/completed), teams, and leaderboard
        t_list = self.anon.get("/api/tournaments/")
        self.assertEqual(t_list.status_code, 200)
        self.assertEqual(t_list.data[0]["upcoming_count"], 1)
        self.assertEqual(self.anon.get(f"/api/matches/?tournament={self.t.id}").status_code, 200)
        self.assertEqual(self.anon.get(f"/api/matches/{self.upcoming.id}/summary/").status_code, 200)
        self.assertEqual(self.anon.get(f"/api/teams/?tournament={self.t.id}").status_code, 200)
        self.assertEqual(self.anon.get(f"/api/leaderboard/?tournament={self.t.id}").status_code, 200)

        # Anonymous users cannot create a tournament or team without logging in
        self.assertEqual(
            self.anon.post("/api/tournaments/", {"name": "Blocked Cup"}, format="json").status_code,
            401,
        )
        self.assertEqual(
            self.anon.post("/api/teams/", {"tournament": self.t.id, "name": "Hackers"}, format="json").status_code,
            401,
        )

    def test_register_with_otp_login_and_forgot_password(self):
        # 1. Send registration OTP
        otp_res = self.anon.post(
            "/api/auth/send-otp/",
            {"email": "neworg@example.com", "purpose": "REGISTER"},
            format="json",
        )
        self.assertEqual(otp_res.status_code, 200, otp_res.data)
        from .models import EmailOTP
        code = EmailOTP.objects.filter(email="neworg@example.com", purpose="REGISTER", used=False).latest("id").code

        # 2. Register with tournament name, venue, email, password, and OTP
        reg_res = self.anon.post(
            "/api/auth/register/",
            {
                "email": "neworg@example.com",
                "password": "mypassword1",
                "otp": code,
                "tournament_name": "Summer Bash",
                "venue": "Central Ground",
            },
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201, reg_res.data)
        self.assertIn("token", reg_res.data)
        new_tid = reg_res.data["tournament"]["id"]
        self.assertEqual(reg_res.data["tournament"]["name"], "Summer Bash")
        self.assertEqual(reg_res.data["tournament"]["location"], "Central Ground")

        # 3. Authenticated organizer can manage own tournament, but NOT another organizer's tournament
        org_client = APIClient()
        org_client.credentials(HTTP_AUTHORIZATION=f"Token {reg_res.data['token']}")
        self.assertEqual(
            org_client.post("/api/teams/", {"tournament": new_tid, "name": "Eagles"}, format="json").status_code,
            201,
        )
        self.assertEqual(
            org_client.post("/api/teams/", {"tournament": self.t.id, "name": "Intruders"}, format="json").status_code,
            403,
        )

        # 4. Forgot password OTP flow
        reset_otp_res = self.anon.post(
            "/api/auth/send-otp/",
            {"email": "neworg@example.com", "purpose": "RESET"},
            format="json",
        )
        self.assertEqual(reset_otp_res.status_code, 200, reset_otp_res.data)
        reset_code = EmailOTP.objects.filter(email="neworg@example.com", purpose="RESET", used=False).latest("id").code

        reset_res = self.anon.post(
            "/api/auth/forgot-password/",
            {"email": "neworg@example.com", "otp": reset_code, "new_password": "newpassword2"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, 200, reset_res.data)

        # Old password fails, new password succeeds
        self.assertEqual(
            self.anon.post(
                "/api/auth/login/", {"email": "neworg@example.com", "password": "mypassword1"}, format="json"
            ).status_code,
            401,
        )
        login_res = self.anon.post(
            "/api/auth/login/", {"email": "neworg@example.com", "password": "newpassword2"}, format="json"
        )
        self.assertEqual(login_res.status_code, 200, login_res.data)
        self.assertIn("token", login_res.data)

    def test_player_register_with_otp_login_and_old_data(self):
        p1 = Player.objects.create(
            email="hero@example.com", phone="9400000001", team=self.ta, name="Hero", role="BAT", leadership="C"
        )
        b1 = Player.objects.create(
            email="villain@example.com", phone="9400000002", team=self.tb, name="Villain", role="BOWL", leadership="C"
        )
        live_m = Match.objects.create(
            tournament=self.t, team_a=self.ta, team_b=self.tb, overs=5, status="LIVE"
        )
        Ball.objects.create(
            match=live_m, innings=1, batting_team=self.ta, batter=p1, bowler=b1, runs=6
        )

        # Non-existent player email cannot use PLAYER_REGISTER
        missing = self.anon.post(
            "/api/auth/send-otp/", {"email": "nobody@example.com", "purpose": "PLAYER_REGISTER"}, format="json"
        )
        self.assertEqual(missing.status_code, 404)

        # Existing player sends OTP and registers with their existing player email
        otp_res = self.anon.post(
            "/api/auth/send-otp/", {"email": "hero@example.com", "purpose": "PLAYER_REGISTER"}, format="json"
        )
        self.assertEqual(otp_res.status_code, 200, otp_res.data)
        from .models import EmailOTP
        code = EmailOTP.objects.filter(email="hero@example.com", purpose="PLAYER_REGISTER", used=False).latest("id").code

        reg_res = self.anon.post(
            "/api/auth/player-register/",
            {"email": "hero@example.com", "password": "playerpass1", "otp": code},
            format="json",
        )
        self.assertEqual(reg_res.status_code, 201, reg_res.data)
        self.assertEqual(reg_res.data["user"]["player_email"], "hero@example.com")

        # Player can log in later and still access their old data / profile
        login_res = self.anon.post(
            "/api/auth/login/", {"email": "hero@example.com", "password": "playerpass1"}, format="json"
        )
        self.assertEqual(login_res.status_code, 200, login_res.data)
        self.assertEqual(login_res.data["user"]["player_email"], "hero@example.com")

        p_client = APIClient()
        p_client.credentials(HTTP_AUTHORIZATION=f"Token {login_res.data['token']}")
        prof = p_client.get("/api/players/hero@example.com/profile/")
        self.assertEqual(prof.status_code, 200)
        self.assertEqual(prof.data["batting"]["runs"], 6)
        self.assertEqual(prof.data["matches_played"], 1)

        # Player cannot modify the organizer's tournament
        self.assertEqual(
            p_client.post("/api/teams/", {"tournament": self.t.id, "name": "Rogue"}, format="json").status_code,
            403,
        )

    def test_health_endpoint_and_production_owner_enforcement(self):
        health = self.anon.get("/api/health/")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.data["status"], "ok")

        # Unowned legacy tournament cannot be modified when DEBUG=False
        legacy = Tournament.objects.create(owner=None, name="Legacy Cup")
        org_client = APIClient()
        org_client.force_authenticate(user=self.owner)
        with self.settings(DEBUG=False):
            res = org_client.post("/api/teams/", {"tournament": legacy.id, "name": "X"}, format="json")
            self.assertEqual(res.status_code, 403)

    def test_superuser_registers_users_and_manages_all_dashboards(self):
        su = User.objects.create_superuser(username="admin_su", email="su@example.com", password="supassword1")

        # Non-superuser cannot access /api/superuser/users/
        org_client = APIClient()
        org_client.force_authenticate(user=self.owner)
        self.assertEqual(org_client.get("/api/superuser/users/").status_code, 403)
        self.assertEqual(
            org_client.post(
                "/api/superuser/users/",
                {"email": "main@example.com", "password": "password1", "role_type": "MAIN_USER"},
                format="json",
            ).status_code,
            403,
        )

        # Superuser can log in via unified /api/auth/login/ using username
        login_res = self.anon.post(
            "/api/auth/login/", {"email": "admin_su", "password": "supassword1"}, format="json"
        )
        self.assertEqual(login_res.status_code, 200, login_res.data)
        self.assertTrue(login_res.data["user"]["is_superuser"])

        su_client = APIClient()
        su_client.credentials(HTTP_AUTHORIZATION=f"Token {login_res.data['token']}")

        # Superuser registers a Main User
        main_res = su_client.post(
            "/api/superuser/users/",
            {"email": "main@example.com", "password": "mainpassword1", "role_type": "MAIN_USER"},
            format="json",
        )
        self.assertEqual(main_res.status_code, 201, main_res.data)
        self.assertEqual(main_res.data["user"]["email"], "main@example.com")
        self.assertIsNone(main_res.data["tournament"])

        # Superuser registers an Organizer + Tournament Dashboard
        org_res = su_client.post(
            "/api/superuser/users/",
            {
                "email": "su_org@example.com",
                "password": "orgpassword1",
                "role_type": "ORGANIZER",
                "tournament_name": "SU Premier League",
                "venue": "Main Stadium",
            },
            format="json",
        )
        self.assertEqual(org_res.status_code, 201, org_res.data)
        self.assertEqual(org_res.data["tournament"]["name"], "SU Premier League")

        # Superuser can list all users and manage another organizer's tournament
        users_res = su_client.get("/api/superuser/users/")
        self.assertEqual(users_res.status_code, 200)
        emails = {u["email"] for u in users_res.data}
        self.assertIn("main@example.com", emails)
        self.assertIn("su_org@example.com", emails)

        # Superuser can add a team inside self.t (owned by self.owner)
        self.assertEqual(
            su_client.post("/api/teams/", {"tournament": self.t.id, "name": "Admin XI"}, format="json").status_code,
            201,
        )

        # Overview counts endpoint
        ov = su_client.get("/api/superuser/overview/")
        self.assertEqual(ov.status_code, 200)
        self.assertIn("tournaments", ov.data)
        self.assertIn("users", ov.data)
        self.assertEqual(org_client.get("/api/superuser/overview/").status_code, 403)

        # Superuser can reassign tournament owner
        org_user_id = org_res.data["user"]["id"]
        reassign = su_client.patch(
            f"/api/tournaments/{self.t.id}/",
            {"owner": org_user_id, "name": "Public Cup Updated"},
            format="json",
        )
        self.assertEqual(reassign.status_code, 200, reassign.data)
        self.assertEqual(reassign.data["owner"], org_user_id)

        # Superuser can edit & delete another user, but cannot delete/demote self
        main_id = main_res.data["user"]["id"]
        patch_u = su_client.patch(
            f"/api/superuser/users/{main_id}/",
            {"is_superuser": True, "is_active": False, "password": "updatedpassword1"},
            format="json",
        )
        self.assertEqual(patch_u.status_code, 200, patch_u.data)
        self.assertTrue(patch_u.data["is_superuser"])
        self.assertFalse(patch_u.data["is_active"])
        self.assertEqual(su_client.delete(f"/api/superuser/users/{su.id}/").status_code, 400)
        self.assertEqual(
            su_client.patch(f"/api/superuser/users/{su.id}/", {"is_superuser": False}, format="json").status_code,
            400,
        )
        self.assertEqual(su_client.delete(f"/api/superuser/users/{main_id}/").status_code, 204)

    def test_main_admin_and_superuser_are_distinct_roles(self):
        su = User.objects.create_superuser(username="su_owner", email="su_owner@example.com", password="supassword1")
        su_client = APIClient()
        su_client.force_authenticate(user=su)

        # Superuser creates a Main Admin (is_staff=True, is_superuser=False)
        ma_res = su_client.post(
            "/api/superuser/users/",
            {"email": "mainadmin@example.com", "password": "mapassword1", "role_type": "MAIN_ADMIN"},
            format="json",
        )
        self.assertEqual(ma_res.status_code, 201, ma_res.data)
        self.assertTrue(ma_res.data["user"]["is_staff"])
        self.assertFalse(ma_res.data["user"]["is_superuser"])
        self.assertTrue(ma_res.data["user"]["is_main_admin"])
        self.assertEqual(ma_res.data["user"]["role"], "MAIN_ADMIN")

        ma_client = APIClient()
        ma_login = self.anon.post(
            "/api/auth/login/", {"email": "mainadmin@example.com", "password": "mapassword1"}, format="json"
        )
        self.assertEqual(ma_login.status_code, 200)
        ma_client.credentials(HTTP_AUTHORIZATION=f"Token {ma_login.data['token']}")

        # Main Admin CAN access overview, manage tournaments/teams, and create regular users
        self.assertEqual(ma_client.get("/api/superuser/overview/").status_code, 200)
        self.assertEqual(
            ma_client.post("/api/teams/", {"tournament": self.t.id, "name": "Ops Team"}, format="json").status_code,
            201,
        )
        self.assertEqual(
            ma_client.post(
                "/api/superuser/users/",
                {"email": "regular@example.com", "password": "regpassword1", "role_type": "MAIN_USER"},
                format="json",
            ).status_code,
            201,
        )

        # Main Admin CANNOT create a Superuser or another Main Admin
        self.assertEqual(
            ma_client.post(
                "/api/superuser/users/",
                {"email": "evil_su@example.com", "password": "password1", "role_type": "SUPERUSER"},
                format="json",
            ).status_code,
            403,
        )
        self.assertEqual(
            ma_client.post(
                "/api/superuser/users/",
                {"email": "evil_ma@example.com", "password": "password1", "role_type": "MAIN_ADMIN"},
                format="json",
            ).status_code,
            403,
        )

        # Main Admin CANNOT edit or delete a Superuser
        self.assertEqual(
            ma_client.patch(f"/api/superuser/users/{su.id}/", {"password": "hackedpassword"}, format="json").status_code,
            403,
        )
        self.assertEqual(ma_client.delete(f"/api/superuser/users/{su.id}/").status_code, 403)


class StrikeRotationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organizer = User.objects.create_user(
            username="strikeorg@example.com", email="strikeorg@example.com", password="password123"
        )
        self.client.force_authenticate(user=self.organizer)
        self.tournament = Tournament.objects.create(owner=self.organizer, name="Strike Cup")
        self.team_a = Team.objects.create(tournament=self.tournament, name="Strikers")
        self.team_b = Team.objects.create(tournament=self.tournament, name="Bowlers")
        self.a1 = Player.objects.create(
            email="sa1@example.com", phone="9100000001", team=self.team_a, name="A", role="BAT", leadership="C"
        )
        self.a2 = Player.objects.create(
            email="sa2@example.com", phone="9100000002", team=self.team_a, name="B", role="BAT", leadership="VC"
        )
        self.a3 = Player.objects.create(
            email="sa3@example.com", phone="9100000003", team=self.team_a, name="C", role="BAT"
        )
        self.b1 = Player.objects.create(
            email="sb1@example.com", phone="9100000011", team=self.team_b, name="Bowler1", role="BOWL", leadership="C"
        )
        self.b2 = Player.objects.create(
            email="sb2@example.com", phone="9100000012", team=self.team_b, name="Bowler2", role="BOWL", leadership="VC"
        )

    def _new_match_with_five_dots(self):
        m = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=5, status="LIVE"
        )
        for _ in range(5):
            r = self._post_ball(m, self.a1, self.a2, self.b1, runs=0)
            self.assertEqual(r.status_code, 201, r.data)
        return m

    def _post_ball(
        self,
        match,
        striker,
        non_striker,
        bowler,
        runs=0,
        extra_type="",
        extra_runs=0,
        is_wicket=False,
        dismissal_type="",
        dismissed_batter=None,
        batters_crossed=False,
    ):
        payload = {
            "match": match.id,
            "innings": 1,
            "batting_team": self.team_a.id,
            "batter": striker.email,
            "non_striker": non_striker.email if non_striker else None,
            "bowler": bowler.email,
            "runs": runs,
            "extra_type": extra_type,
            "extra_runs": extra_runs,
            "is_wicket": is_wicket,
            "dismissal_type": dismissal_type,
            "batters_crossed": batters_crossed,
        }
        if dismissed_batter is not None:
            payload["dismissed_batter"] = dismissed_batter.email
        return self.client.post("/api/balls/", payload, format="json")

    def _summary(self, match):
        return self.client.get(f"/api/matches/{match.id}/summary/").data["innings"]["1"]

    def test_end_of_over_runs_and_boundaries(self):
        cases = [
            # (runs, extra_type, extra_runs, expected_next_striker, expected_next_non_striker)
            (0, "", 0, self.a2.email, self.a1.email),   # dot -> B
            (1, "", 0, self.a1.email, self.a2.email),   # 1 run -> A
            (2, "", 0, self.a2.email, self.a1.email),   # 2 runs -> B
            (3, "", 0, self.a1.email, self.a2.email),   # 3 runs -> A
            (4, "", 0, self.a2.email, self.a1.email),   # boundary 4 -> B
            (6, "", 0, self.a2.email, self.a1.email),   # boundary 6 -> B
            (0, "B", 1, self.a1.email, self.a2.email),  # 1 bye -> A
            (0, "B", 2, self.a2.email, self.a1.email),  # 2 byes -> B
            (0, "LB", 1, self.a1.email, self.a2.email), # 1 leg bye -> A
            (0, "LB", 4, self.a2.email, self.a1.email), # 4 leg byes -> B
        ]
        for runs, extra_type, extra_runs, exp_s, exp_ns in cases:
            with self.subTest(runs=runs, extra_type=extra_type, extra_runs=extra_runs):
                m = self._new_match_with_five_dots()
                r = self._post_ball(m, self.a1, self.a2, self.b1, runs=runs, extra_type=extra_type, extra_runs=extra_runs)
                self.assertEqual(r.status_code, 201, r.data)
                s = self._summary(m)
                self.assertEqual(s["next_striker_email"], exp_s)
                self.assertEqual(s["next_non_striker_email"], exp_ns)

    def test_wide_and_no_ball_continue_over(self):
        m = self._new_match_with_five_dots()
        # Wide with 0 extra runs -> still 0.5, A keeps facing
        self.assertEqual(self._post_ball(m, self.a1, self.a2, self.b1, extra_type="WD", extra_runs=1).status_code, 201)
        s = self._summary(m)
        self.assertEqual(s["overs"], "0.5")
        self.assertEqual(s["next_striker_email"], self.a1.email)

        # Wide with 1 run -> still 0.5, strike swaps to B
        self.assertEqual(self._post_ball(m, self.a1, self.a2, self.b1, extra_type="WD", extra_runs=2).status_code, 201)
        s = self._summary(m)
        self.assertEqual(s["overs"], "0.5")
        self.assertEqual(s["next_striker_email"], self.a2.email)

        # No-ball with 1 bat run -> still 0.5, strike swaps back to A
        self.assertEqual(self._post_ball(m, self.a2, self.a1, self.b1, runs=1, extra_type="NB", extra_runs=1).status_code, 201)
        s = self._summary(m)
        self.assertEqual(s["overs"], "0.5")
        self.assertEqual(s["next_striker_email"], self.a1.email)

        # No-ball with 4 bat runs -> still 0.5, A keeps strike
        self.assertEqual(self._post_ball(m, self.a1, self.a2, self.b1, runs=4, extra_type="NB", extra_runs=1).status_code, 201)
        s = self._summary(m)
        self.assertEqual(s["overs"], "0.5")
        self.assertEqual(s["next_striker_email"], self.a1.email)

    def test_caught_last_ball_mcc_2022_even_if_crossed(self):
        m = self._new_match_with_five_dots()
        r = self._post_ball(
            m,
            self.a1,
            self.a2,
            self.b1,
            is_wicket=True,
            dismissal_type="CAUGHT",
            dismissed_batter=self.a1,
            batters_crossed=True,
        )
        self.assertEqual(r.status_code, 201, r.data)
        s = self._summary(m)
        # B faces next over, new batter slot is at non-striker's end
        self.assertEqual(s["next_striker_email"], self.a2.email)
        self.assertIsNone(s["next_non_striker_email"])
        self.assertTrue(s["needs_new_batter"])
        self.assertIn(self.a1.email, s["out_batter_emails"])

    def test_run_out_last_ball_all_four_cases(self):
        cases = [
            # (out_batter, crossed, expected_next_striker, expected_next_non_striker)
            (self.a1, False, self.a2.email, None),  # no cross, A out -> B faces next over
            (self.a1, True, None, self.a2.email),   # crossed, A out -> new batter faces next over
            (self.a2, False, None, self.a1.email),  # no cross, B out -> new batter faces next over
            (self.a2, True, self.a1.email, None),   # crossed, B out -> A faces next over
        ]
        for out_bt, crossed, exp_s, exp_ns in cases:
            with self.subTest(out=out_bt.name, crossed=crossed):
                m = self._new_match_with_five_dots()
                r = self._post_ball(
                    m,
                    self.a1,
                    self.a2,
                    self.b1,
                    is_wicket=True,
                    dismissal_type="RUN_OUT",
                    dismissed_batter=out_bt,
                    batters_crossed=crossed,
                )
                self.assertEqual(r.status_code, 201, r.data)
                s = self._summary(m)
                self.assertEqual(s["next_striker_email"], exp_s)
                self.assertEqual(s["next_non_striker_email"], exp_ns)
                self.assertIn(out_bt.email, s["out_batter_emails"])
                # Run-out should not credit a wicket to the bowler
                self.assertEqual(s["bowlers"][self.b1.email]["wickets"], 0)
                # Out batter must be locked even if non-striker was run out
                blocked = self._post_ball(m, out_bt, self.a3, self.b2, runs=0)
                self.assertEqual(blocked.status_code, 400)

    def test_striker_and_non_striker_cannot_match(self):
        m = Match.objects.create(
            tournament=self.tournament, team_a=self.team_a, team_b=self.team_b, overs=5, status="LIVE"
        )
        bad = self._post_ball(m, self.a1, self.a1, self.b1, runs=0)
        self.assertEqual(bad.status_code, 400)
        self.assertIn("non_striker", bad.data)
