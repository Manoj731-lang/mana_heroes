import { Component, useEffect, useState, useCallback, useRef } from "react";
import { api, getAuthToken, setAuthToken } from "./api";

class AppErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div className="shell">
          <div className="panel">
            <h2>Something went wrong</h2>
            <p className="error">{this.state.error.message || "Unexpected UI error."}</p>
            <button type="button" className="primary" onClick={() => window.location.reload()}>
              Reload app
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

const sanitizePhone = (value) => (value || "").replace(/[^0-9]/g, "").slice(0, 10);
const isValidPhone = (value) => /^[0-9]{10}$/.test(value || "");

const formatTime = (iso) => {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return "";
  }
};

const formatMatchOvers = (m) => {
  const o1 = m.effective_innings_1_overs ?? m.innings_1_overs ?? m.overs;
  const o2 = m.effective_innings_2_overs ?? m.innings_2_overs ?? m.overs;
  return o1 === o2 ? `${o1} overs` : `Inn 1: ${o1} ov · Inn 2: ${o2} ov`;
};

const MIN_TEAM_PLAYERS = 11;
const MAX_TEAM_PLAYERS = 15;

const getTeamIssues = (t) => {
  const players = t?.players || [];
  const missing = [];
  if (players.length < MIN_TEAM_PLAYERS) {
    missing.push(`at least ${MIN_TEAM_PLAYERS} players (${players.length}/${MIN_TEAM_PLAYERS})`);
  }
  if (players.length > MAX_TEAM_PLAYERS) {
    missing.push(`at most ${MAX_TEAM_PLAYERS} players`);
  }
  if (!players.some((p) => p.leadership === "C")) missing.push("1 Captain");
  if (!players.some((p) => p.leadership === "VC")) missing.push("1 Vice-Captain");
  if (!players.some((p) => p.role === "WK")) missing.push("1 Wicket-keeper");
  return missing;
};

const isMainAdminUser = (user) => Boolean(user && (user.is_superuser || user.is_staff || user.is_main_admin));

const canManageTournament = (user, tournament) =>
  Boolean(
    user &&
    tournament &&
    (isMainAdminUser(user) ||
      tournament.owner === null ||
      tournament.owner === undefined ||
      tournament.owner === user.id)
  );

export default function App() {
  return (
    <AppErrorBoundary>
      <ManaHeroesApp />
    </AppErrorBoundary>
  );
}

function ManaHeroesApp() {
  const [user, setUser] = useState(null);
  const [authMode, setAuthMode] = useState(() =>
    typeof window !== "undefined" && window.location.pathname.replace(/\/+$/, "") === "/login"
      ? "login"
      : null
  ); // null | "login" | "player_register" | "register" | "forgot"
  const [superuserOpen, setSuperuserOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [selectedTournament, setSelectedTournament] = useState(null);
  const [tab, setTab] = useState("matches");
  const [matchId, setMatchId] = useState(null);
  const [profileEmail, setProfileEmail] = useState(null);
  const [totalLiveCount, setTotalLiveCount] = useState(0);
  const [tournamentLiveCount, setTournamentLiveCount] = useState(0);

  useEffect(() => {
    if (!getAuthToken()) return;
    api.get("/auth/me/")
      .then((res) => setUser(res.user))
      .catch(() => {
        setAuthToken("");
        setUser(null);
      });
  }, []);

  const pollLiveCount = useCallback(async () => {
    try {
      const allLive = await api.get("/matches/live/");
      setTotalLiveCount(allLive.count || 0);
      if (selectedTournament) {
        const scoped = (allLive.matches || []).filter(
          (item) => item.match.tournament === selectedTournament.id
        );
        setTournamentLiveCount(scoped.length);
      } else {
        setTournamentLiveCount(0);
      }
    } catch {
      // ignore background badge polling failures
    }
  }, [selectedTournament]);

  useEffect(() => {
    pollLiveCount();
    const t = setInterval(pollLiveCount, 5000);
    return () => clearInterval(t);
  }, [pollLiveCount]);

  const goTournaments = () => {
    setSelectedTournament(null);
    setMatchId(null);
    setProfileEmail(null);
    setAuthMode(null);
    setSuperuserOpen(false);
    setMenuOpen(false);
    setTab("matches");
    setTournamentLiveCount(0);
  };

  const openTournament = (tournament) => {
    setSelectedTournament(tournament);
    setTab("matches");
    setMatchId(null);
    setProfileEmail(null);
    setAuthMode(null);
    setSuperuserOpen(false);
    setMenuOpen(false);
    setTournamentLiveCount(tournament.live_count || 0);
  };

  const logout = () => {
    setAuthToken("");
    setUser(null);
    setSuperuserOpen(false);
    setMenuOpen(false);
  };

  const handleAuthSuccess = ({ token, user: nextUser, tournament, openProfile }) => {
    if (token) setAuthToken(token);
    if (nextUser) setUser(nextUser);
    setAuthMode(null);
    if (tournament) {
      openTournament(tournament);
    } else if (
      (openProfile || (nextUser?.player_email && !(nextUser?.owned_tournament_ids?.length > 0))) &&
      nextUser?.player_email
    ) {
      setProfileEmail(nextUser.player_email);
    }
    pollLiveCount();
  };

  const canManage = canManageTournament(user, selectedTournament);

  return (
    <div className="shell">
      <header>
        <div className="header-bar">
          <h1 className="brand-title" onClick={goTournaments}>Mana Heroes</h1>
          <button
            type="button"
            className="hamburger-btn"
            aria-label={menuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((o) => !o)}
          >
            <span className="hamburger-icon" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
            {(selectedTournament ? tournamentLiveCount : totalLiveCount) > 0 && (
              <span className="live-dot" />
            )}
          </button>
        </div>
        <nav className={`main-nav wrap${menuOpen ? " open" : ""}`}>
          <button
            className={!selectedTournament && !profileEmail && !authMode && !superuserOpen ? "on" : ""}
            onClick={goTournaments}
          >
            Dashboard
            {!selectedTournament && totalLiveCount > 0 && (
              <span className="nav-live-pill">
                <span className="live-dot" />
                {totalLiveCount}
              </span>
            )}
          </button>
          {isMainAdminUser(user) && (
            <button
              type="button"
              className={superuserOpen ? "on" : ""}
              onClick={() => {
                setSuperuserOpen(true);
                setSelectedTournament(null);
                setMatchId(null);
                setProfileEmail(null);
                setAuthMode(null);
                setMenuOpen(false);
              }}
            >
              {user.is_superuser ? "Superuser Admin" : "Main Admin"}
            </button>
          )}
          {selectedTournament && ["matches", "teams", "leaderboard"].map((t) => (
            <button
              key={t}
              className={tab === t && !matchId && !profileEmail && !authMode && !superuserOpen ? "on" : ""}
              onClick={() => { setTab(t); setMatchId(null); setProfileEmail(null); setAuthMode(null); setSuperuserOpen(false); setMenuOpen(false); pollLiveCount(); }}
            >
              {t[0].toUpperCase() + t.slice(1)}
              {t === "matches" && tournamentLiveCount > 0 && (
                <span className="nav-live-pill">
                  <span className="live-dot" />
                  {tournamentLiveCount}
                </span>
              )}
            </button>
          ))}
          {user ? (
            <span className="auth-chip">
              {user.is_superuser ? (
                <span className="badge c">SUPERUSER</span>
              ) : isMainAdminUser(user) ? (
                <span className="badge vc">MAIN ADMIN</span>
              ) : null}
              {user.player_email && (
                <button
                  type="button"
                  className={profileEmail === user.player_email ? "mini on" : "mini primary"}
                  onClick={() => { setAuthMode(null); setSuperuserOpen(false); setProfileEmail(user.player_email); setMenuOpen(false); }}
                >
                  My Profile
                </button>
              )}
              <small>{user.email || user.username}</small>
              <button type="button" className="mini" onClick={logout}>Logout</button>
            </span>
          ) : (
            <button
              type="button"
              className={authMode ? "on" : ""}
              onClick={() => { setAuthMode("login"); setMenuOpen(false); }}
            >
              Login
            </button>
          )}
        </nav>
      </header>
      <main>
        {authMode ? (
          <AuthPanel
            initialMode={authMode}
            onClose={() => setAuthMode(null)}
            onSuccess={handleAuthSuccess}
          />
        ) : superuserOpen && isMainAdminUser(user) ? (
          <SuperuserPanel
            currentUser={user}
            onBack={() => setSuperuserOpen(false)}
            onOpenTournament={openTournament}
            onOpenMatch={(m) => {
              const tObj = { id: m.tournament, name: m.tournament_name, owner: user.id };
              setSelectedTournament(tObj);
              setSuperuserOpen(false);
              setMatchId(m.id);
            }}
            onViewPlayer={setProfileEmail}
            onChanged={pollLiveCount}
          />
        ) : profileEmail ? (
          <PlayerProfile
            email={profileEmail}
            onBack={() => setProfileEmail(null)}
          />
        ) : !selectedTournament ? (
          <Tournaments
            user={user}
            onSelect={openTournament}
            onRequireAuth={(mode = "register") => setAuthMode(mode)}
            onChanged={pollLiveCount}
          />
        ) : matchId ? (
          <Scorer
            id={matchId}
            canManage={canManage}
            onRequireAuth={() => setAuthMode("login")}
            back={() => { setMatchId(null); pollLiveCount(); }}
            onStatusChange={pollLiveCount}
            onViewPlayer={setProfileEmail}
          />
        ) : (
          <>
            <div className="tournament-banner">
              <button type="button" className="link" onClick={goTournaments}>← All tournaments</button>
              <div className="tournament-banner-info">
                <strong>{selectedTournament.name}</strong>
                {selectedTournament.location && <span>{selectedTournament.location}</span>}
              </div>
            </div>
            {tab === "matches" ? (
              <Matches
                tournament={selectedTournament}
                canManage={canManage}
                onRequireAuth={() => setAuthMode("login")}
                open={setMatchId}
                onLiveCount={(c) => { setTournamentLiveCount(c); pollLiveCount(); }}
              />
            ) : tab === "teams" ? (
              <Teams
                tournament={selectedTournament}
                canManage={canManage}
                onViewPlayer={setProfileEmail}
              />
            ) : (
              <Leaderboard tournament={selectedTournament} onViewPlayer={setProfileEmail} />
            )}
          </>
        )}
      </main>
    </div>
  );
}

function AuthPanel({ initialMode = "login", onClose, onSuccess }) {
  const [mode, setMode] = useState(initialMode); // "login" | "player_register" | "register" | "forgot"
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [tournamentName, setTournamentName] = useState("");
  const [venue, setVenue] = useState("");
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [devOtp, setDevOtp] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setMode(initialMode);
    setErr("");
    setMsg("");
    setOtp("");
    setOtpSent(false);
    setDevOtp("");
  }, [initialMode]);

  const switchMode = (next) => {
    setMode(next);
    setErr("");
    setMsg("");
    setOtp("");
    setOtpSent(false);
    setDevOtp("");
  };

  const sendOtp = async (purpose) => {
    setErr("");
    setMsg("");
    const trimmedEmail = email.trim().toLowerCase();
    if (!trimmedEmail) {
      setErr("Enter your email address first.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.post("/auth/send-otp/", { email: trimmedEmail, purpose });
      setOtpSent(true);
      setDevOtp(res.dev_otp || "");
      setMsg(res.message || `OTP sent to ${trimmedEmail}.`);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handleLogin = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const res = await api.post("/auth/login/", {
        email: email.trim().toLowerCase(),
        password,
      });
      onSuccess(res);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePlayerRegister = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const res = await api.post("/auth/player-register/", {
        email: email.trim().toLowerCase(),
        password,
        otp: otp.trim(),
      });
      onSuccess({ ...res, openProfile: true });
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const res = await api.post("/auth/register/", {
        email: email.trim().toLowerCase(),
        password,
        otp: otp.trim(),
        tournament_name: tournamentName.trim(),
        venue: venue.trim(),
      });
      onSuccess(res);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handleForgot = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    setBusy(true);
    try {
      const res = await api.post("/auth/forgot-password/", {
        email: email.trim().toLowerCase(),
        otp: otp.trim(),
        new_password: newPassword,
      });
      switchMode("login");
      setPassword("");
      setNewPassword("");
      setMsg(res.message || "Password changed. Please log in.");
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="auth-wrap">
      <button type="button" className="link" onClick={onClose}>← Back to Dashboard</button>
      <div className="panel auth-panel">
        <div className="tabs auth-tabs">
          <button type="button" className={mode === "login" ? "on" : ""} onClick={() => switchMode("login")}>
            Login
          </button>
          <button type="button" className={mode === "player_register" ? "on" : ""} onClick={() => switchMode("player_register")}>
            Player Register
          </button>
          <button type="button" className={mode === "register" ? "on" : ""} onClick={() => switchMode("register")}>
            Conduct Tournament
          </button>
          <button type="button" className={mode === "forgot" ? "on" : ""} onClick={() => switchMode("forgot")}>
            Forgot Password
          </button>
        </div>

        {err && <p className="error">{err}</p>}
        {msg && <p className="notice">{msg}</p>}
        {devOtp && (
          <p className="hint-line">
            Local dev OTP (email printed to backend console): <b>{devOtp}</b>
          </p>
        )}

        {mode === "login" && (
          <form className="player-form" onSubmit={handleLogin}>
            <h3>Login (Player, Organizer &amp; Superuser)</h3>
            <p className="hint-inline">
              Sign in with your email (or superuser username) and password. First-time players can register with OTP using the email their team added.
            </p>
            <input
              type="text"
              placeholder="Email or username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="Password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <div className="player-actions">
              <button type="submit" className="primary" disabled={busy}>Login</button>
              <button type="button" className="mini" onClick={() => switchMode("player_register")}>
                Player Register (OTP)
              </button>
              <button type="button" className="link" onClick={() => switchMode("forgot")}>
                Forgot password?
              </button>
            </div>
          </form>
        )}

        {mode === "player_register" && (
          <form className="player-form" onSubmit={handlePlayerRegister}>
            <h3>Player Registration (Claim Your Stats)</h3>
            <p className="hint-inline">
              Enter the same email used when you were added as a player. All your existing match &amp; career data will be linked automatically.
            </p>
            <div className="row wrap">
              <input
                type="email"
                placeholder="Your player email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <button type="button" className="mini primary" disabled={busy} onClick={() => sendOtp("PLAYER_REGISTER")}>
                {otpSent ? "Resend OTP" : "Send OTP"}
              </button>
            </div>
            <input
              placeholder="Enter 6-digit email OTP"
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="Create password (min 6 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={6}
              required
            />
            <div className="player-actions">
              <button type="submit" className="primary" disabled={busy}>
                Verify OTP &amp; Open My Profile
              </button>
            </div>
          </form>
        )}

        {mode === "register" && (
          <form className="player-form" onSubmit={handleRegister}>
            <h3>Register to Conduct a Tournament</h3>
            <input
              placeholder="Tournament name"
              value={tournamentName}
              onChange={(e) => setTournamentName(e.target.value)}
              required
            />
            <input
              placeholder="Venue / Ground"
              value={venue}
              onChange={(e) => setVenue(e.target.value)}
              required
            />
            <div className="row wrap">
              <input
                type="email"
                placeholder="Organizer email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <button type="button" className="mini primary" disabled={busy} onClick={() => sendOtp("REGISTER")}>
                {otpSent ? "Resend OTP" : "Send OTP"}
              </button>
            </div>
            <input
              placeholder="Enter 6-digit email OTP"
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
              required
            />
            <input
              type="password"
              placeholder="Create password (min 6 chars)"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={6}
              required
            />
            <div className="player-actions">
              <button type="submit" className="primary" disabled={busy}>
                Verify OTP &amp; Create Tournament
              </button>
            </div>
          </form>
        )}

        {mode === "forgot" && (
          <form className="player-form" onSubmit={handleForgot}>
            <h3>Reset Password with Email OTP</h3>
            <div className="row wrap">
              <input
                type="email"
                placeholder="Registered email address"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
              <button type="button" className="mini primary" disabled={busy} onClick={() => sendOtp("RESET")}>
                {otpSent ? "Resend OTP" : "Send OTP"}
              </button>
            </div>
            {otpSent && (
              <>
                <input
                  placeholder="Enter 6-digit OTP"
                  value={otp}
                  onChange={(e) => setOtp(e.target.value)}
                  required
                />
                <input
                  type="password"
                  placeholder="New password (min 6 chars)"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  minLength={6}
                  required
                />
                <div className="player-actions">
                  <button type="submit" className="primary" disabled={busy}>Change Password</button>
                </div>
              </>
            )}
          </form>
        )}
      </div>
    </section>
  );
}

function SuperuserPanel({ currentUser, onBack, onOpenTournament, onOpenMatch, onViewPlayer, onChanged }) {
  const [section, setSection] = useState("overview");
  const [overview, setOverview] = useState(null);
  const [users, setUsers] = useState([]);
  const [tournaments, setTournaments] = useState([]);
  const [teams, setTeams] = useState([]);
  const [players, setPlayers] = useState([]);
  const [matches, setMatches] = useState([]);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  // Users CRUD state
  const [roleType, setRoleType] = useState("MAIN_USER");
  const [uEmail, setUEmail] = useState("");
  const [uPassword, setUPassword] = useState("");
  const [uTourName, setUTourName] = useState("");
  const [uVenue, setUVenue] = useState("");
  const [editUser, setEditUser] = useState(null);

  // Tournaments CRUD state
  const [tForm, setTForm] = useState({ name: "", location: "", owner: "" });
  const [editTour, setEditTour] = useState(null);

  // Teams CRUD state
  const [teamForm, setTeamForm] = useState({ tournament: "", name: "", city: "" });
  const [editTeam, setEditTeam] = useState(null);

  // Players CRUD state
  const [pForm, setPForm] = useState({ team: "", name: "", email: "", phone: "", role: "BAT", leadership: "" });
  const [editPlayer, setEditPlayer] = useState(null);

  // Matches CRUD state
  const [mForm, setMForm] = useState({ tournament: "", team_a: "", team_b: "", overs: 20, venue: "", status: "UPCOMING" });
  const [editMatch, setEditMatch] = useState(null);

  const load = useCallback(async () => {
    try {
      const [ov, uList, tList, tmList, pList, mList] = await Promise.all([
        api.get("/superuser/overview/"),
        api.get("/superuser/users/"),
        api.get("/tournaments/"),
        api.get("/teams/"),
        api.get("/players/"),
        api.get("/matches/"),
      ]);
      setOverview(ov);
      setUsers(uList);
      setTournaments(tList);
      setTeams(tmList);
      setPlayers(pList);
      setMatches(mList);
      setErr("");
    } catch (e) {
      setErr(e.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const runAction = async (fn, successMsg) => {
    setErr("");
    setMsg("");
    try {
      await fn();
      if (successMsg) setMsg(successMsg);
      await load();
      onChanged?.();
    } catch (e) {
      setErr(e.message);
    }
  };

  // --- Users handlers ---
  const createUser = (e) => {
    e.preventDefault();
    runAction(async () => {
      await api.post("/superuser/users/", {
        email: uEmail.trim().toLowerCase(),
        password: uPassword,
        role_type: roleType,
        tournament_name: roleType === "ORGANIZER" ? uTourName.trim() : "",
        venue: roleType === "ORGANIZER" ? uVenue.trim() : "",
      });
      setUEmail(""); setUPassword(""); setUTourName(""); setUVenue("");
    }, "User registered successfully.");
  };

  const saveUser = (e) => {
    e.preventDefault();
    const payload = {
      email: editUser.email.trim().toLowerCase(),
      is_active: editUser.is_active,
    };
    if (currentUser.is_superuser) {
      payload.is_superuser = editUser.is_superuser;
      payload.is_staff = editUser.is_staff || editUser.is_superuser;
    }
    if (editUser.password) payload.password = editUser.password;
    runAction(async () => {
      await api.patch(`/superuser/users/${editUser.id}/`, payload);
      setEditUser(null);
    }, "User updated.");
  };

  const deleteUser = (u) => {
    if (!window.confirm(`Delete user "${u.email || u.username}"? Their owned tournaments will also be deleted.`)) return;
    runAction(() => api.del(`/superuser/users/${u.id}/`), "User deleted.");
  };

  // --- Tournaments handlers ---
  const createTournament = (e) => {
    e.preventDefault();
    runAction(async () => {
      const payload = { name: tForm.name.trim(), location: tForm.location.trim() };
      if (tForm.owner) payload.owner = Number(tForm.owner);
      await api.post("/tournaments/", payload);
      setTForm({ name: "", location: "", owner: "" });
    }, "Tournament created.");
  };

  const saveTournament = (e) => {
    e.preventDefault();
    runAction(async () => {
      await api.patch(`/tournaments/${editTour.id}/`, {
        name: editTour.name.trim(),
        location: (editTour.location || "").trim(),
        owner: editTour.owner === "" ? null : Number(editTour.owner),
      });
      setEditTour(null);
    }, "Tournament updated.");
  };

  const deleteTournament = (t) => {
    if (!window.confirm(`Delete tournament "${t.name}" and all its teams, players, and matches?`)) return;
    runAction(() => api.del(`/tournaments/${t.id}/`), "Tournament deleted.");
  };

  // --- Teams handlers ---
  const createTeam = (e) => {
    e.preventDefault();
    if (!teamForm.tournament) { setErr("Select a tournament for the team."); return; }
    runAction(async () => {
      await api.post("/teams/", {
        tournament: Number(teamForm.tournament),
        name: teamForm.name.trim(),
        city: teamForm.city.trim(),
      });
      setTeamForm({ tournament: teamForm.tournament, name: "", city: "" });
    }, "Team created.");
  };

  const saveTeam = (e) => {
    e.preventDefault();
    runAction(async () => {
      await api.patch(`/teams/${editTeam.id}/`, {
        tournament: Number(editTeam.tournament),
        name: editTeam.name.trim(),
        city: (editTeam.city || "").trim(),
      });
      setEditTeam(null);
    }, "Team updated.");
  };

  const deleteTeam = (tm) => {
    if (!window.confirm(`Delete team "${tm.name}" and all its players?`)) return;
    runAction(() => api.del(`/teams/${tm.id}/`), "Team deleted.");
  };

  // --- Players handlers ---
  const createPlayer = (e) => {
    e.preventDefault();
    if (!pForm.team) { setErr("Select a team for the player."); return; }
    runAction(async () => {
      await api.post("/players/", {
        team: Number(pForm.team),
        name: pForm.name.trim(),
        email: pForm.email.trim().toLowerCase(),
        phone: pForm.phone.trim(),
        role: pForm.role,
        leadership: pForm.leadership,
      });
      setPForm({ ...pForm, name: "", email: "", phone: "", role: "BAT", leadership: "" });
    }, "Player created.");
  };

  const savePlayer = (e) => {
    e.preventDefault();
    runAction(async () => {
      await api.patch(`/players/${encodeURIComponent(editPlayer.email)}/`, {
        team: Number(editPlayer.team),
        name: editPlayer.name.trim(),
        phone: editPlayer.phone.trim(),
        role: editPlayer.role,
        leadership: editPlayer.leadership || "",
      });
      setEditPlayer(null);
    }, "Player updated.");
  };

  const deletePlayer = (p) => {
    if (!window.confirm(`Delete player "${p.name}" (${p.email})?`)) return;
    runAction(() => api.del(`/players/${encodeURIComponent(p.email)}/`), "Player deleted.");
  };

  // --- Matches handlers ---
  const createMatch = (e) => {
    e.preventDefault();
    if (!mForm.tournament || !mForm.team_a || !mForm.team_b) {
      setErr("Select a tournament and two teams.");
      return;
    }
    runAction(async () => {
      await api.post("/matches/", {
        tournament: Number(mForm.tournament),
        team_a: Number(mForm.team_a),
        team_b: Number(mForm.team_b),
        overs: Number(mForm.overs) || 20,
        venue: mForm.venue.trim(),
        status: mForm.status,
      });
      setMForm({ ...mForm, team_a: "", team_b: "", venue: "" });
    }, "Match created.");
  };

  const saveMatch = (e) => {
    e.preventDefault();
    runAction(async () => {
      await api.patch(`/matches/${editMatch.id}/`, {
        overs: Number(editMatch.overs) || 20,
        innings_1_overs: editMatch.innings_1_overs === "" ? null : Number(editMatch.innings_1_overs),
        innings_2_overs: editMatch.innings_2_overs === "" ? null : Number(editMatch.innings_2_overs),
        venue: (editMatch.venue || "").trim(),
        status: editMatch.status,
      });
      setEditMatch(null);
    }, "Match updated.");
  };

  const deleteMatch = (m) => {
    if (!window.confirm(`Delete match "${m.team_a_name} vs ${m.team_b_name}"?`)) return;
    runAction(() => api.del(`/matches/${m.id}/`), "Match deleted.");
  };

  const teamNameById = Object.fromEntries(teams.map((tm) => [tm.id, `${tm.name} (${tm.tournament_name})`]));
  const matchTeams = mForm.tournament ? teams.filter((tm) => String(tm.tournament) === String(mForm.tournament)) : [];

  return (
    <section>
      <div className="scorer-topbar">
        <button type="button" className="link" onClick={onBack}>← Back to Dashboard</button>
        <div className="item-actions">
          <button type="button" className="mini" onClick={load}>Refresh</button>
          {currentUser.is_superuser && (
            <a className="mini" href="http://127.0.0.1:8000/admin/" target="_blank" rel="noreferrer">
              Django Admin
            </a>
          )}
        </div>
      </div>

      <h2 className="page-title">
        {currentUser.is_superuser ? "Superuser Admin Dashboard (System Owner)" : "Main Admin Dashboard (Operations CRUD)"}
      </h2>

      <div className="tabs wrap" style={{ marginBottom: 12 }}>
        {[
          ["overview", "Overview"],
          ["users", `Users (${users.length})`],
          ["tournaments", `Tournaments (${tournaments.length})`],
          ["teams", `Teams (${teams.length})`],
          ["players", `Players (${players.length})`],
          ["matches", `Matches (${matches.length})`],
        ].map(([key, label]) => (
          <button
            key={key}
            type="button"
            className={section === key ? "mini on" : "mini"}
            onClick={() => { setSection(key); setErr(""); setMsg(""); }}
          >
            {label}
          </button>
        ))}
      </div>

      {err && <p className="error">{err}</p>}
      {msg && <p className="notice">{msg}</p>}

      {section === "overview" && overview && (
        <div className="panel">
          <h3>Platform Summary</h3>
          <div className="stat-grid">
            <div className="stat-cell"><strong>{overview.users}</strong><span>Users</span></div>
            <div className="stat-cell"><strong>{overview.superusers}</strong><span>Superusers</span></div>
            <div className="stat-cell"><strong>{overview.main_admins ?? 0}</strong><span>Main Admins</span></div>
            <div className="stat-cell"><strong>{overview.tournaments}</strong><span>Tournaments</span></div>
            <div className="stat-cell"><strong>{overview.teams}</strong><span>Teams</span></div>
            <div className="stat-cell"><strong>{overview.players}</strong><span>Players</span></div>
            <div className="stat-cell"><strong>{overview.matches}</strong><span>Matches</span></div>
            <div className="stat-cell"><strong>{overview.live_matches}</strong><span>Live</span></div>
            <div className="stat-cell"><strong>{overview.upcoming_matches}</strong><span>Upcoming</span></div>
            <div className="stat-cell"><strong>{overview.completed_matches}</strong><span>Completed</span></div>
            <div className="stat-cell"><strong>{overview.balls}</strong><span>Balls</span></div>
          </div>
        </div>
      )}

      {section === "users" && (
        <>
          <form className="panel player-form" onSubmit={createUser}>
            <h3>Create User</h3>
            <div className="player-selects">
              <select value={roleType} onChange={(e) => setRoleType(e.target.value)}>
                <option value="MAIN_USER">Main User</option>
                <option value="ORGANIZER">Organizer + Tournament Dashboard</option>
                <option value="PLAYER">Player (Existing Team Email)</option>
                {currentUser.is_superuser && (
                  <>
                    <option value="MAIN_ADMIN">Main Admin (Staff CRUD)</option>
                    <option value="SUPERUSER">Superuser (System Owner)</option>
                  </>
                )}
              </select>
            </div>
            <div className="row wrap">
              <input type="email" placeholder="Email" value={uEmail} onChange={(e) => setUEmail(e.target.value)} required />
              <input type="password" placeholder="Password (min 6)" value={uPassword} onChange={(e) => setUPassword(e.target.value)} minLength={6} required />
            </div>
            {roleType === "ORGANIZER" && (
              <div className="row wrap">
                <input placeholder="Tournament name" value={uTourName} onChange={(e) => setUTourName(e.target.value)} required />
                <input placeholder="Venue" value={uVenue} onChange={(e) => setUVenue(e.target.value)} required />
              </div>
            )}
            <div className="player-actions"><button type="submit" className="primary">+ Create User</button></div>
          </form>

          <div className="panel table-scroll">
            <h3>All Users ({users.length})</h3>
            <table>
              <thead><tr><th>Account</th><th>Role</th><th>Active</th><th>Dashboards</th><th>Actions</th></tr></thead>
              <tbody>
                {users.map((u) => editUser?.id === u.id ? (
                  <tr key={u.id}>
                    <td colSpan={5}>
                      <form className="player-form inline-edit" onSubmit={saveUser}>
                        <div className="row wrap">
                          <input type="email" value={editUser.email} onChange={(e) => setEditUser({ ...editUser, email: e.target.value })} placeholder="Email" />
                          <input type="password" value={editUser.password} onChange={(e) => setEditUser({ ...editUser, password: e.target.value })} placeholder="New password (optional)" />
                        </div>
                        <div className="row wrap">
                          {currentUser.is_superuser && (
                            <>
                              <label className="check-row">
                                <input type="checkbox" checked={editUser.is_staff} onChange={(e) => setEditUser({ ...editUser, is_staff: e.target.checked })} disabled={u.id === currentUser.id || editUser.is_superuser} />
                                <span>Main Admin</span>
                              </label>
                              <label className="check-row">
                                <input type="checkbox" checked={editUser.is_superuser} onChange={(e) => setEditUser({ ...editUser, is_superuser: e.target.checked, is_staff: e.target.checked ? true : editUser.is_staff })} disabled={u.id === currentUser.id} />
                                <span>Superuser</span>
                              </label>
                            </>
                          )}
                          <label className="check-row">
                            <input type="checkbox" checked={editUser.is_active} onChange={(e) => setEditUser({ ...editUser, is_active: e.target.checked })} disabled={u.id === currentUser.id} />
                            <span>Active</span>
                          </label>
                        </div>
                        <div className="player-actions">
                          <button type="submit" className="mini primary">Save</button>
                          <button type="button" className="mini" onClick={() => setEditUser(null)}>Cancel</button>
                        </div>
                      </form>
                    </td>
                  </tr>
                ) : (
                  <tr key={u.id}>
                    <td><b>{u.email || u.username}</b>{u.email && u.username !== u.email && <div className="tiny-muted">{u.username}</div>}</td>
                    <td>
                      {u.is_superuser ? "Superuser" : u.is_staff ? "Main Admin" : u.tournaments.length > 0 ? "Organizer" : u.player_email ? "Player" : "Main User"}
                    </td>
                    <td>{u.is_active ? "Yes" : "No"}</td>
                    <td>{u.tournaments.length > 0 ? u.tournaments.map((t) => t.name).join(", ") : "—"}</td>
                    <td>
                      <div className="item-actions">
                        {(currentUser.is_superuser || (!u.is_superuser && (!u.is_staff || u.id === currentUser.id))) && (
                          <button type="button" className="mini" onClick={() => setEditUser({ id: u.id, email: u.email || "", is_superuser: u.is_superuser, is_staff: u.is_staff, is_active: u.is_active, password: "" })}>Edit</button>
                        )}
                        {u.id !== currentUser.id && (currentUser.is_superuser || (!u.is_superuser && !u.is_staff)) && (
                          <button type="button" className="mini danger" onClick={() => deleteUser(u)}>Delete</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {section === "tournaments" && (
        <>
          <form className="panel row wrap" onSubmit={createTournament}>
            <input placeholder="Tournament name" value={tForm.name} onChange={(e) => setTForm({ ...tForm, name: e.target.value })} required />
            <input placeholder="Location / venue" value={tForm.location} onChange={(e) => setTForm({ ...tForm, location: e.target.value })} />
            <select value={tForm.owner} onChange={(e) => setTForm({ ...tForm, owner: e.target.value })}>
              <option value="">Owner (me)</option>
              {users.map((u) => <option key={u.id} value={u.id}>{u.email || u.username}</option>)}
            </select>
            <button type="submit" className="primary">+ Create Tournament</button>
          </form>

          <div className="panel table-scroll">
            <h3>All Tournaments ({tournaments.length})</h3>
            <table>
              <thead><tr><th>Name</th><th>Location</th><th>Owner</th><th>Counts</th><th>Actions</th></tr></thead>
              <tbody>
                {tournaments.map((t) => editTour?.id === t.id ? (
                  <tr key={t.id}>
                    <td colSpan={5}>
                      <form className="row wrap inline-edit" onSubmit={saveTournament}>
                        <input value={editTour.name} onChange={(e) => setEditTour({ ...editTour, name: e.target.value })} placeholder="Name" required />
                        <input value={editTour.location} onChange={(e) => setEditTour({ ...editTour, location: e.target.value })} placeholder="Location" />
                        <select value={editTour.owner} onChange={(e) => setEditTour({ ...editTour, owner: e.target.value })}>
                          <option value="">Unassigned</option>
                          {users.map((u) => <option key={u.id} value={u.id}>{u.email || u.username}</option>)}
                        </select>
                        <button type="submit" className="mini primary">Save</button>
                        <button type="button" className="mini" onClick={() => setEditTour(null)}>Cancel</button>
                      </form>
                    </td>
                  </tr>
                ) : (
                  <tr key={t.id}>
                    <td><b>{t.name}</b></td>
                    <td>{t.location || "—"}</td>
                    <td>{t.owner_email || "Unassigned"}</td>
                    <td>{t.team_count} teams · {t.match_count} matches</td>
                    <td>
                      <div className="item-actions">
                        <button type="button" className="mini primary" onClick={() => onOpenTournament(t)}>Manage</button>
                        <button type="button" className="mini" onClick={() => setEditTour({ id: t.id, name: t.name, location: t.location || "", owner: t.owner ?? "" })}>Edit</button>
                        <button type="button" className="mini danger" onClick={() => deleteTournament(t)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {section === "teams" && (
        <>
          <form className="panel row wrap" onSubmit={createTeam}>
            <select value={teamForm.tournament} onChange={(e) => setTeamForm({ ...teamForm, tournament: e.target.value })} required>
              <option value="">Select tournament</option>
              {tournaments.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
            <input placeholder="Team name" value={teamForm.name} onChange={(e) => setTeamForm({ ...teamForm, name: e.target.value })} required />
            <input placeholder="City (optional)" value={teamForm.city} onChange={(e) => setTeamForm({ ...teamForm, city: e.target.value })} />
            <button type="submit" className="primary">+ Create Team</button>
          </form>

          <div className="panel table-scroll">
            <h3>All Teams ({teams.length})</h3>
            <table>
              <thead><tr><th>Team</th><th>Tournament</th><th>City</th><th>Players</th><th>Actions</th></tr></thead>
              <tbody>
                {teams.map((tm) => editTeam?.id === tm.id ? (
                  <tr key={tm.id}>
                    <td colSpan={5}>
                      <form className="row wrap inline-edit" onSubmit={saveTeam}>
                        <select value={editTeam.tournament} onChange={(e) => setEditTeam({ ...editTeam, tournament: e.target.value })}>
                          {tournaments.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                        </select>
                        <input value={editTeam.name} onChange={(e) => setEditTeam({ ...editTeam, name: e.target.value })} placeholder="Team name" required />
                        <input value={editTeam.city} onChange={(e) => setEditTeam({ ...editTeam, city: e.target.value })} placeholder="City" />
                        <button type="submit" className="mini primary">Save</button>
                        <button type="button" className="mini" onClick={() => setEditTeam(null)}>Cancel</button>
                      </form>
                    </td>
                  </tr>
                ) : (
                  <tr key={tm.id}>
                    <td><b>{tm.name}</b></td>
                    <td>{tm.tournament_name}</td>
                    <td>{tm.city || "—"}</td>
                    <td>{tm.players?.length || 0}/15</td>
                    <td>
                      <div className="item-actions">
                        <button type="button" className="mini" onClick={() => setEditTeam({ id: tm.id, tournament: tm.tournament, name: tm.name, city: tm.city || "" })}>Edit</button>
                        <button type="button" className="mini danger" onClick={() => deleteTeam(tm)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {section === "players" && (
        <>
          <form className="panel player-form" onSubmit={createPlayer}>
            <h3>Create Player</h3>
            <div className="row wrap">
              <select value={pForm.team} onChange={(e) => setPForm({ ...pForm, team: e.target.value })} required>
                <option value="">Select team</option>
                {teams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name} ({tm.tournament_name})</option>)}
              </select>
              <input placeholder="Player name" value={pForm.name} onChange={(e) => setPForm({ ...pForm, name: e.target.value })} required />
            </div>
            <div className="row wrap">
              <input type="email" placeholder="Player email" value={pForm.email} onChange={(e) => setPForm({ ...pForm, email: e.target.value })} required />
              <input type="tel" inputMode="numeric" pattern="[0-9]{10}" maxLength={10} placeholder="10-digit phone number" value={pForm.phone} onChange={(e) => setPForm({ ...pForm, phone: sanitizePhone(e.target.value) })} required />
            </div>
            <div className="player-selects">
              <select value={pForm.role} onChange={(e) => setPForm({ ...pForm, role: e.target.value })}>
                <option value="BAT">Batter</option>
                <option value="BOWL">Bowler</option>
                <option value="ALL">All-rounder</option>
                <option value="WK">Wicket-keeper</option>
              </select>
              <select value={pForm.leadership} onChange={(e) => setPForm({ ...pForm, leadership: e.target.value })}>
                <option value="">Player</option>
                <option value="C">Captain (C)</option>
                <option value="VC">Vice-Captain (VC)</option>
              </select>
              <button type="submit" className="primary">+ Create Player</button>
            </div>
          </form>

          <div className="panel table-scroll">
            <h3>All Players ({players.length})</h3>
            <table>
              <thead><tr><th>Player</th><th>Contact</th><th>Team</th><th>Role</th><th>Actions</th></tr></thead>
              <tbody>
                {players.map((p) => editPlayer?.email === p.email ? (
                  <tr key={p.email}>
                    <td colSpan={5}>
                      <form className="player-form inline-edit" onSubmit={savePlayer}>
                        <div className="row wrap">
                          <select value={editPlayer.team} onChange={(e) => setEditPlayer({ ...editPlayer, team: e.target.value })}>
                            {teams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name} ({tm.tournament_name})</option>)}
                          </select>
                          <input value={editPlayer.name} onChange={(e) => setEditPlayer({ ...editPlayer, name: e.target.value })} placeholder="Name" required />
                          <input type="tel" inputMode="numeric" pattern="[0-9]{10}" maxLength={10} value={editPlayer.phone} onChange={(e) => setEditPlayer({ ...editPlayer, phone: sanitizePhone(e.target.value) })} placeholder="10-digit phone" required />
                        </div>
                        <div className="player-selects">
                          <select value={editPlayer.role} onChange={(e) => setEditPlayer({ ...editPlayer, role: e.target.value })}>
                            <option value="BAT">Batter</option>
                            <option value="BOWL">Bowler</option>
                            <option value="ALL">All-rounder</option>
                            <option value="WK">Wicket-keeper</option>
                          </select>
                          <select value={editPlayer.leadership} onChange={(e) => setEditPlayer({ ...editPlayer, leadership: e.target.value })}>
                            <option value="">Player</option>
                            <option value="C">Captain (C)</option>
                            <option value="VC">Vice-Captain (VC)</option>
                          </select>
                          <button type="submit" className="mini primary">Save</button>
                          <button type="button" className="mini" onClick={() => setEditPlayer(null)}>Cancel</button>
                        </div>
                      </form>
                    </td>
                  </tr>
                ) : (
                  <tr key={p.email}>
                    <td>
                      <button type="button" className="player-name-btn" onClick={() => onViewPlayer?.(p.email)}>{p.name}</button>
                      {p.leadership && <>{" "}<span className={`badge ${p.leadership.toLowerCase()}`}>{p.leadership}</span></>}
                    </td>
                    <td><div>{p.email}</div><div className="tiny-muted">{p.phone}</div></td>
                    <td>{teamNameById[p.team] || p.team}</td>
                    <td>{p.role}</td>
                    <td>
                      <div className="item-actions">
                        <button type="button" className="mini" onClick={() => setEditPlayer({ email: p.email, team: p.team, name: p.name, phone: p.phone, role: p.role, leadership: p.leadership || "" })}>Edit</button>
                        <button type="button" className="mini danger" onClick={() => deletePlayer(p)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {section === "matches" && (
        <>
          <form className="panel player-form" onSubmit={createMatch}>
            <h3>Create Match</h3>
            <div className="row wrap">
              <select value={mForm.tournament} onChange={(e) => setMForm({ ...mForm, tournament: e.target.value, team_a: "", team_b: "" })} required>
                <option value="">Select tournament</option>
                {tournaments.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
              <select value={mForm.team_a} onChange={(e) => setMForm({ ...mForm, team_a: e.target.value })} required>
                <option value="">Team A</option>
                {matchTeams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name}</option>)}
              </select>
              <select value={mForm.team_b} onChange={(e) => setMForm({ ...mForm, team_b: e.target.value })} required>
                <option value="">Team B</option>
                {matchTeams.map((tm) => <option key={tm.id} value={tm.id}>{tm.name}</option>)}
              </select>
            </div>
            <div className="row wrap">
              <input type="number" min="1" max="50" value={mForm.overs} onChange={(e) => setMForm({ ...mForm, overs: e.target.value })} title="Overs" />
              <input placeholder="Venue" value={mForm.venue} onChange={(e) => setMForm({ ...mForm, venue: e.target.value })} />
              <select value={mForm.status} onChange={(e) => setMForm({ ...mForm, status: e.target.value })}>
                <option value="UPCOMING">Upcoming</option>
                <option value="LIVE">Live</option>
              </select>
              <button type="submit" className="primary">+ Create Match</button>
            </div>
          </form>

          <div className="panel table-scroll">
            <h3>All Matches ({matches.length})</h3>
            <table>
              <thead><tr><th>Match</th><th>Tournament</th><th>Overs</th><th>Status</th><th>Actions</th></tr></thead>
              <tbody>
                {matches.map((m) => editMatch?.id === m.id ? (
                  <tr key={m.id}>
                    <td colSpan={5}>
                      <form className="row wrap inline-edit" onSubmit={saveMatch}>
                        <input type="number" min="1" max="50" value={editMatch.overs} onChange={(e) => setEditMatch({ ...editMatch, overs: e.target.value })} title="Default overs" />
                        <input type="number" min="1" max="50" value={editMatch.innings_1_overs} onChange={(e) => setEditMatch({ ...editMatch, innings_1_overs: e.target.value })} placeholder="Inn 1 ov" />
                        <input type="number" min="1" max="50" value={editMatch.innings_2_overs} onChange={(e) => setEditMatch({ ...editMatch, innings_2_overs: e.target.value })} placeholder="Inn 2 ov" />
                        <input value={editMatch.venue} onChange={(e) => setEditMatch({ ...editMatch, venue: e.target.value })} placeholder="Venue" />
                        <select value={editMatch.status} onChange={(e) => setEditMatch({ ...editMatch, status: e.target.value })}>
                          <option value="UPCOMING">Upcoming</option>
                          <option value="LIVE">Live</option>
                          <option value="DONE">Completed</option>
                        </select>
                        <button type="submit" className="mini primary">Save</button>
                        <button type="button" className="mini" onClick={() => setEditMatch(null)}>Cancel</button>
                      </form>
                    </td>
                  </tr>
                ) : (
                  <tr key={m.id}>
                    <td>
                      <b>{m.team_a_name} vs {m.team_b_name}</b>
                      {m.venue && <div className="tiny-muted">{m.venue}</div>}
                    </td>
                    <td>{m.tournament_name}</td>
                    <td>{formatMatchOvers(m)}</td>
                    <td><em className={m.status}>{m.status === "LIVE" ? "Live" : m.status === "UPCOMING" ? "Upcoming" : "Completed"}</em></td>
                    <td>
                      <div className="item-actions">
                        <button type="button" className="mini primary" onClick={() => onOpenMatch?.(m)}>Open</button>
                        <button type="button" className="mini" onClick={() => setEditMatch({
                          id: m.id,
                          overs: m.overs,
                          innings_1_overs: m.innings_1_overs ?? "",
                          innings_2_overs: m.innings_2_overs ?? "",
                          venue: m.venue || "",
                          status: m.status,
                        })}>Edit</button>
                        <button type="button" className="mini danger" onClick={() => deleteMatch(m)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Tournaments({ user, onSelect, onRequireAuth, onChanged }) {
  const [tournaments, setTournaments] = useState([]);
  const [showNewForm, setShowNewForm] = useState(false);
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [editing, setEditing] = useState(null);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      const list = await api.get("/tournaments/");
      setTournaments(list);
      setErr("");
    } catch (e) {
      setErr(e.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleNewClick = () => {
    if (!user) {
      onRequireAuth("register");
      return;
    }
    setShowNewForm((v) => !v);
  };

  const createTournament = async (e) => {
    e.preventDefault();
    if (!user) {
      onRequireAuth("register");
      return;
    }
    const trimmed = name.trim();
    if (!trimmed) {
      setErr("Enter a tournament name first.");
      return;
    }
    try {
      await api.post("/tournaments/", { name: trimmed, location: location.trim() });
      setName("");
      setLocation("");
      setShowNewForm(false);
      setErr("");
      await load();
      onChanged?.();
    } catch (e) {
      setErr(e.message);
    }
  };

  const saveEdit = async (e) => {
    e.preventDefault();
    const trimmed = editing?.name?.trim();
    if (!trimmed) {
      setErr("Tournament name cannot be empty.");
      return;
    }
    try {
      await api.patch(`/tournaments/${editing.id}/`, {
        name: trimmed,
        location: (editing.location || "").trim(),
      });
      setEditing(null);
      setErr("");
      await load();
    } catch (e) {
      setErr(e.message);
    }
  };

  const removeTournament = async (t) => {
    if (!window.confirm(`Delete tournament "${t.name}" along with all its teams, players, and matches?`)) return;
    try {
      await api.del(`/tournaments/${t.id}/`);
      setErr("");
      await load();
      onChanged?.();
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <section>
      <div className="dashboard-top">
        <div>
          <h2 className="page-title">Tournament Dashboard</h2>
          <p className="hint-inline">Browse live, upcoming, and completed matches without login — or sign in to conduct a tournament.</p>
        </div>
        <button type="button" className="primary" onClick={handleNewClick}>
          + New Tournament
        </button>
      </div>

      {user && showNewForm && (
        <form className="panel row wrap" onSubmit={createTournament}>
          <input
            placeholder="New tournament name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <input
            placeholder="Location / venue (optional)"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
          <button type="submit" className="primary">Create Tournament</button>
          <button type="button" onClick={() => setShowNewForm(false)}>Cancel</button>
        </form>
      )}
      {err && <p className="error">{err}</p>}
      {tournaments.length === 0 && !err && (
        <p className="empty">No tournaments yet. Click &quot;+ New Tournament&quot; to conduct one.</p>
      )}
      <div className="grid">
        {tournaments.map((t) => {
          const isOwner = canManageTournament(user, t);
          return (
            <div className="panel tournament-card" key={t.id}>
              {editing?.id === t.id ? (
                <form className="player-form inline-edit" onSubmit={saveEdit}>
                  <input
                    className="player-input"
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                    placeholder="Tournament name"
                    autoFocus
                  />
                  <input
                    className="player-input"
                    value={editing.location}
                    onChange={(e) => setEditing({ ...editing, location: e.target.value })}
                    placeholder="Location (optional)"
                  />
                  <div className="player-actions">
                    <button type="submit" className="mini primary">Save</button>
                    <button type="button" className="mini" onClick={() => setEditing(null)}>Cancel</button>
                  </div>
                </form>
              ) : (
                <>
                  <div className="team-head">
                    <button type="button" className="tournament-open-link" onClick={() => onSelect(t)}>
                      {t.name}
                    </button>
                    {t.live_count > 0 && (
                      <span className="live-status-badge">
                        <span className="live-dot" />
                        {t.live_count} LIVE
                      </span>
                    )}
                  </div>
                  {t.location && <p className="tournament-loc">{t.location}</p>}
                  <div className="status-pills">
                    <span className="status-pill live">{t.live_count || 0} Live</span>
                    <span className="status-pill upcoming">{t.upcoming_count || 0} Upcoming</span>
                    <span className="status-pill done">{t.completed_count || 0} Completed</span>
                    <span className="status-pill">{t.team_count} Teams</span>
                  </div>
                  <div className="player-actions">
                    <button type="button" className="mini primary" onClick={() => onSelect(t)}>View Matches</button>
                    {isOwner && (
                      <>
                        <button
                          type="button"
                          className="mini"
                          onClick={() => setEditing({ id: t.id, name: t.name, location: t.location || "" })}
                        >
                          Edit
                        </button>
                        <button type="button" className="mini danger" onClick={() => removeTournament(t)}>Delete</button>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Teams({ tournament, canManage, onViewPlayer }) {
  const [teams, setTeams] = useState([]);
  const [name, setName] = useState("");
  const [editTeam, setEditTeam] = useState(null);
  const [editPlayer, setEditPlayer] = useState(null);
  const [pl, setPl] = useState({});
  const [err, setErr] = useState("");
  const [teamErr, setTeamErr] = useState({});
  const load = useCallback(async () => {
    try {
      setTeams(await api.get(`/teams/?tournament=${tournament.id}`));
      setErr("");
    } catch (e) {
      setErr(e.message);
    }
  }, [tournament.id]);
  useEffect(() => { load(); }, [load]);

  const setTeamMessage = (teamId, msg) => setTeamErr((prev) => ({ ...prev, [teamId]: msg }));
  const setPlayerField = (teamId, patch) =>
    setPl((prev) => ({ ...prev, [teamId]: { role: "BAT", leadership: "", ...prev[teamId], ...patch } }));
  const resetPlayerForm = (teamId) =>
    setPl((prev) => ({ ...prev, [teamId]: { name: "", email: "", phone: "", role: "BAT", leadership: "" } }));

  const addTeam = async (e) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return;
    try {
      await api.post("/teams/", { tournament: tournament.id, name: trimmed });
      setName("");
      await load();
    } catch (e) {
      setErr(e.message);
    }
  };

  const saveTeam = async (e) => {
    e.preventDefault();
    const trimmed = editTeam?.name?.trim();
    if (!trimmed) {
      setTeamMessage(editTeam.id, "Team name cannot be empty.");
      return;
    }
    try {
      await api.patch(`/teams/${editTeam.id}/`, { name: trimmed });
      setTeamMessage(editTeam.id, "");
      setEditTeam(null);
      await load();
    } catch (e) {
      setTeamMessage(editTeam.id, e.message);
    }
  };

  const deleteTeam = async (team) => {
    if (!window.confirm(`Delete team "${team.name}" and all its players?`)) return;
    try {
      await api.del(`/teams/${team.id}/`);
      if (editTeam?.id === team.id) setEditTeam(null);
      if (editPlayer?.team === team.id) setEditPlayer(null);
      setTeamMessage(team.id, "");
      await load();
    } catch (e) {
      setTeamMessage(team.id, e.message);
    }
  };

  const addPlayer = async (e, teamId) => {
    e.preventDefault();
    const targetTeam = teams.find((t) => t.id === teamId);
    if (targetTeam && targetTeam.players.length >= MAX_TEAM_PLAYERS) {
      setTeamMessage(teamId, `${targetTeam.name} already has the maximum of ${MAX_TEAM_PLAYERS} players.`);
      return;
    }
    const v = pl[teamId] || {};
    const playerName = v.name?.trim();
    const playerEmail = v.email?.trim().toLowerCase();
    const playerPhone = v.phone?.trim();
    if (!playerName) {
      setTeamMessage(teamId, "Enter a player name first.");
      return;
    }
    if (!playerEmail) {
      setTeamMessage(teamId, "Enter a player email.");
      return;
    }
    if (!isValidPhone(playerPhone)) {
      setTeamMessage(teamId, "Phone number must be exactly 10 digits (0-9 only).");
      return;
    }
    try {
      await api.post("/players/", {
        team: teamId,
        name: playerName,
        email: playerEmail,
        phone: playerPhone,
        role: v.role || "BAT",
        leadership: v.leadership || "",
      });
      setTeamMessage(teamId, "");
      resetPlayerForm(teamId);
      await load();
    } catch (e) {
      setTeamMessage(teamId, e.message);
    }
  };

  const saveEditedPlayer = async (e) => {
    e.preventDefault();
    if (!editPlayer) return;
    const playerName = editPlayer.name?.trim();
    const playerPhone = editPlayer.phone?.trim();
    if (!playerName) {
      setTeamMessage(editPlayer.team, "Player name cannot be empty.");
      return;
    }
    if (!isValidPhone(playerPhone)) {
      setTeamMessage(editPlayer.team, "Phone number must be exactly 10 digits (0-9 only).");
      return;
    }
    try {
      await api.patch(`/players/${encodeURIComponent(editPlayer.email)}/`, {
        team: editPlayer.team,
        name: playerName,
        phone: playerPhone,
        role: editPlayer.role || "BAT",
        leadership: editPlayer.leadership || "",
      });
      setTeamMessage(editPlayer.team, "");
      setEditPlayer(null);
      await load();
    } catch (e) {
      setTeamMessage(editPlayer.team, e.message);
    }
  };

  const removePlayer = async (teamId, playerEmail) => {
    try {
      await api.del(`/players/${encodeURIComponent(playerEmail)}/`);
      if (editPlayer?.email === playerEmail) setEditPlayer(null);
      setTeamMessage(teamId, "");
      await load();
    } catch (e) {
      setTeamMessage(teamId, e.message);
    }
  };

  const removePlayerFromForm = async (team) => {
    const v = pl[team.id] || {};
    const typedEmail = v.email?.trim().toLowerCase();
    const typedName = v.name?.trim().toLowerCase();
    const match =
      (typedEmail && team.players.find((p) => p.email.toLowerCase() === typedEmail)) ||
      (typedName && team.players.find((p) => p.name.toLowerCase() === typedName));
    if (match) {
      await removePlayer(team.id, match.email);
      resetPlayerForm(team.id);
      return;
    }
    setTeamMessage(team.id, "Enter an existing player's email or name, or click Remove next to a player above.");
  };

  return (
    <section>
      {canManage && (
        <form className="row wrap" onSubmit={addTeam}>
          <input placeholder="New team name" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit" className="primary">Add team</button>
        </form>
      )}
      {err && <p className="error">{err}</p>}
      {teams.length === 0 && !err && <p className="empty">No teams yet. Add your first team above.</p>}
      <div className="grid">
        {teams.map((t) => {
          const v = pl[t.id] || {};
          const captain = t.players.find((p) => p.leadership === "C");
          const vc = t.players.find((p) => p.leadership === "VC");
          const wk = t.players.find((p) => p.role === "WK");
          const missing = getTeamIssues(t);
          const isFull = t.players.length >= MAX_TEAM_PLAYERS;
          const isTeamEditing = editTeam?.id === t.id;
          return (
            <div className="panel" key={t.id}>
              {isTeamEditing ? (
                <form className="row wrap team-head" onSubmit={saveTeam}>
                  <input value={editTeam.name} onChange={(e) => setEditTeam({ ...editTeam, name: e.target.value })} autoFocus />
                  <button type="submit" className="mini primary">Save</button>
                  <button type="button" className="mini" onClick={() => setEditTeam(null)}>Cancel</button>
                </form>
              ) : (
                <div className="team-head">
                  <h3>
                    {t.name}
                    <span className={t.players.length >= MIN_TEAM_PLAYERS ? "squad-count ok" : "squad-count warn"}>
                      {t.players.length}/{MAX_TEAM_PLAYERS}
                    </span>
                  </h3>
                  <div className="item-actions">
                    {canManage && (
                      <>
                        <button type="button" className="mini" onClick={() => { setTeamMessage(t.id, ""); setEditTeam({ id: t.id, name: t.name }); }}>Edit</button>
                        <button type="button" className="mini danger" onClick={() => deleteTeam(t)}>Delete</button>
                      </>
                    )}
                  </div>
                </div>
              )}
              <p className={missing.length === 0 ? "lead-ok" : "lead-warn"}>
                {missing.length === 0
                  ? `Ready · C: ${captain.name} · VC: ${vc.name} · WK: ${wk.name}`
                  : `Team needs ${missing.join(", ")}`}
              </p>
              {teamErr[t.id] && <p className="error">{teamErr[t.id]}</p>}
              <ul>
                {t.players.map((p) => (
                  editPlayer?.email === p.email ? (
                    <li key={p.email} className="editing-row">
                      <form className="player-form inline-edit" onSubmit={saveEditedPlayer}>
                        <input
                          className="player-input"
                          value={editPlayer.name}
                          onChange={(e) => setEditPlayer({ ...editPlayer, name: e.target.value })}
                          placeholder="Player name"
                          autoFocus
                        />
                        <input
                          className="player-input readonly"
                          type="email"
                          value={editPlayer.email}
                          disabled
                          title="Email cannot be changed once added"
                        />
                        <input
                          className="player-input"
                          type="tel"
                          value={editPlayer.phone}
                          inputMode="numeric"
                          pattern="[0-9]{10}"
                          maxLength={10}
                          onChange={(e) => setEditPlayer({ ...editPlayer, phone: sanitizePhone(e.target.value) })}
                          placeholder="10-digit phone number"
                          required
                        />
                        <div className="player-selects">
                          <select value={editPlayer.role} onChange={(e) => setEditPlayer({ ...editPlayer, role: e.target.value })}>
                            <option value="BAT">Batter</option>
                            <option value="BOWL">Bowler</option>
                            <option value="ALL">All-rounder</option>
                            <option value="WK">Wicket-keeper</option>
                          </select>
                          <select value={editPlayer.leadership} onChange={(e) => setEditPlayer({ ...editPlayer, leadership: e.target.value })}>
                            <option value="">Player</option>
                            <option value="C">Captain (C)</option>
                            <option value="VC">Vice-Captain (VC)</option>
                          </select>
                        </div>
                        <div className="player-actions">
                          <button type="submit" className="mini primary">Save</button>
                          <button type="button" className="mini" onClick={() => setEditPlayer(null)}>Cancel</button>
                        </div>
                      </form>
                    </li>
                  ) : (
                    <li key={p.email} className="player-row">
                      <div className="player-info">
                        <span className="player-label">
                          <button
                            type="button"
                            className="player-name-btn"
                            onClick={() => onViewPlayer?.(p.email)}
                            title="View player profile"
                          >
                            {p.name}
                          </button>
                          {p.leadership && <span className={`badge ${p.leadership.toLowerCase()}`}>{p.leadership}</span>}
                          <small>{p.role}</small>
                        </span>
                        <span className="player-meta">
                          <span>{p.email}</span>
                          <span>·</span>
                          <span>{p.phone}</span>
                        </span>
                      </div>
                      <span className="item-actions">
                        <button
                          type="button"
                          className="mini"
                          onClick={() => onViewPlayer?.(p.email)}
                        >
                          Profile
                        </button>
                        {canManage && (
                          <>
                            <button
                              type="button"
                              className="mini"
                              onClick={() => {
                                setTeamMessage(t.id, "");
                                setEditPlayer({
                                  email: p.email,
                                  phone: p.phone,
                                  team: t.id,
                                  name: p.name,
                                  role: p.role,
                                  leadership: p.leadership || "",
                                });
                              }}
                            >
                              Edit
                            </button>
                            <button type="button" className="mini danger" onClick={() => removePlayer(t.id, p.email)}>Remove</button>
                          </>
                        )}
                      </span>
                    </li>
                  )
                ))}
              </ul>
              {canManage && (
                <form className="player-form" onSubmit={(e) => addPlayer(e, t.id)}>
                  {isFull && (
                    <p className="hint-line">Squad full ({MAX_TEAM_PLAYERS}/{MAX_TEAM_PLAYERS} players max). Remove a player to add another.</p>
                  )}
                  <input
                    className="player-input"
                    placeholder="Player name"
                    value={v.name || ""}
                    onChange={(e) => setPlayerField(t.id, { name: e.target.value })}
                    disabled={isFull}
                    required
                  />
                  <input
                    className="player-input"
                    type="email"
                    placeholder="Player email"
                    value={v.email || ""}
                    onChange={(e) => setPlayerField(t.id, { email: e.target.value })}
                    disabled={isFull}
                    required
                  />
                  <input
                    className="player-input"
                    type="tel"
                    placeholder="10-digit phone number"
                    inputMode="numeric"
                    pattern="[0-9]{10}"
                    maxLength={10}
                    value={v.phone || ""}
                    onChange={(e) => setPlayerField(t.id, { phone: sanitizePhone(e.target.value) })}
                    disabled={isFull}
                    required
                  />
                  <div className="player-selects">
                    <select value={v.role || "BAT"} onChange={(e) => setPlayerField(t.id, { role: e.target.value })} disabled={isFull}>
                      <option value="BAT">Batter</option>
                      <option value="BOWL">Bowler</option>
                      <option value="ALL">All-rounder</option>
                      <option value="WK">Wicket-keeper</option>
                    </select>
                    <select value={v.leadership || ""} onChange={(e) => setPlayerField(t.id, { leadership: e.target.value })} disabled={isFull}>
                      <option value="">Player</option>
                      <option value="C">Captain (C)</option>
                      <option value="VC">Vice-Captain (VC)</option>
                    </select>
                  </div>
                  <div className="player-actions">
                    <button type="submit" className="primary" disabled={isFull}>Add player</button>
                    <button type="button" className="danger-outline" onClick={() => removePlayerFromForm(t)}>Remove player</button>
                  </div>
                </form>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Matches({ tournament, canManage, onRequireAuth, open, onLiveCount }) {
  const [matches, setMatches] = useState([]);
  const [liveData, setLiveData] = useState({ count: 0, updated_at: null, matches: [] });
  const [teams, setTeams] = useState([]);
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [f, setF] = useState({ team_a: "", team_b: "", overs: 20, venue: "", status: "LIVE" });
  const [err, setErr] = useState("");

  const loadMatches = useCallback(async () => {
    try {
      const [all, live] = await Promise.all([
        api.get(`/matches/?tournament=${tournament.id}`),
        api.get(`/matches/live/?tournament=${tournament.id}`),
      ]);
      setMatches(all);
      setLiveData(live);
      onLiveCount?.(live.count || 0);
      setErr("");
    } catch (e) {
      setErr(e.message);
    }
  }, [tournament.id, onLiveCount]);

  useEffect(() => {
    loadMatches();
    api.get(`/teams/?tournament=${tournament.id}`).then(setTeams).catch((e) => setErr(e.message));
  }, [tournament.id, loadMatches]);

  useEffect(() => {
    if ((liveData.count || 0) === 0) return undefined;
    const timer = setInterval(loadMatches, 3000);
    return () => clearInterval(timer);
  }, [liveData.count, loadMatches]);

  const create = async (e) => {
    e.preventDefault();
    if (!f.team_a || !f.team_b || f.team_a === f.team_b) {
      setErr("Pick two different teams.");
      return;
    }
    const tA = teams.find((t) => String(t.id) === String(f.team_a));
    const tB = teams.find((t) => String(t.id) === String(f.team_b));
    const issues = [];
    for (const t of [tA, tB]) {
      const m = getTeamIssues(t);
      if (m.length > 0) issues.push(`${t.name} needs ${m.join(", ")}.`);
    }
    if (issues.length > 0) {
      setErr(issues.join(" "));
      return;
    }
    try {
      const m = await api.post("/matches/", {
        ...f,
        tournament: tournament.id,
        overs: Number(f.overs) || 20,
      });
      setErr("");
      open(m.id);
    } catch (e) {
      setErr(e.message);
    }
  };

  const filteredMatches = statusFilter === "ALL" ? matches : matches.filter((m) => m.status === statusFilter);
  const liveCount = matches.filter((m) => m.status === "LIVE").length;
  const upcomingCount = matches.filter((m) => m.status === "UPCOMING").length;
  const doneCount = matches.filter((m) => m.status === "DONE").length;

  return (
    <section>
      {canManage ? (
        <form className="panel row wrap" onSubmit={create}>
          {["team_a", "team_b"].map((k) => (
            <select key={k} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>
              <option value="">{k === "team_a" ? "Team A" : "Team B"}</option>
              {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          ))}
          <input type="number" min="1" max="50" value={f.overs} onChange={(e) => setF({ ...f, overs: e.target.value })} title="Total overs per innings" />
          <input placeholder="Venue" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} />
          <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="LIVE">Start Live</option>
            <option value="UPCOMING">Schedule Upcoming</option>
          </select>
          <button className="primary">{f.status === "UPCOMING" ? "Schedule match" : "Start match"}</button>
        </form>
      ) : (
        <div className="panel viewer-bar">
          <span>Viewing tournament scores (read-only).</span>
          <button type="button" className="mini primary" onClick={onRequireAuth}>Login</button>
        </div>
      )}
      {err && <p className="error">{err}</p>}

      {liveData.matches.length > 0 && (
        <div className="panel live-panel">
          <div className="live-head">
            <span className="live-title">
              <span className="live-dot" />
              Live Matches ({liveData.count})
            </span>
            <span className="live-meta">
              {liveData.updated_at ? `Updated ${formatTime(liveData.updated_at)} · every 3s` : "Auto-updating"}
              <button type="button" className="mini" onClick={loadMatches}>Refresh</button>
            </span>
          </div>
          <div className="live-cards">
            {liveData.matches.map(({ match: m, innings }) => {
              const inn1 = innings["1"];
              const inn2 = innings["2"];
              const activeInn = inn2 || inn1;
              return (
                <button key={m.id} className="live-card" onClick={() => open(m.id)}>
                  <div className="live-card-top">
                    <b>{m.team_a_name} vs {m.team_b_name}</b>
                    <em className="LIVE">LIVE</em>
                  </div>
                  <div className="live-scores">
                    {inn1 ? (
                      <span><b>{inn1.team}</b> {inn1.runs}/{inn1.wickets} ({inn1.overs}/{inn1.max_overs} ov)</span>
                    ) : (
                      <span>Waiting for first ball ({formatMatchOvers(m)})</span>
                    )}
                    {inn2 && (
                      <span><b>{inn2.team}</b> {inn2.runs}/{inn2.wickets} ({inn2.overs}/{inn2.max_overs} ov)</span>
                    )}
                  </div>
                  <div className="live-card-foot">
                    <span>
                      {activeInn ? `RR ${activeInn.run_rate.toFixed(2)}` : formatMatchOvers(m)}
                      {inn2 && m.result?.target ? ` · Target ${m.result.target} (Need ${m.result.need_runs})` : ""}
                      {m.venue ? ` · ${m.venue}` : ""}
                    </span>
                    {activeInn?.recent?.length > 0 && (
                      <span className="mini-recent">
                        {activeInn.recent.slice(-6).map((r, idx) => (
                          <i key={idx} className={r === "W" ? "w" : r === "4" || r === "6" ? "b" : ""}>{r}</i>
                        ))}
                      </span>
                    )}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {matches.length === 0 && <p className="empty">No matches yet.</p>}
      {matches.length > 0 && (
        <div className="match-filter-bar">
          <h3 className="section-heading">Matches</h3>
          <div className="tabs">
            {[
              ["ALL", `All (${matches.length})`],
              ["LIVE", `Live (${liveCount})`],
              ["UPCOMING", `Upcoming (${upcomingCount})`],
              ["DONE", `Completed (${doneCount})`],
            ].map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={statusFilter === key ? "mini on" : "mini"}
                onClick={() => setStatusFilter(key)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      )}
      {matches.length > 0 && filteredMatches.length === 0 && (
        <p className="empty">No {statusFilter.toLowerCase()} matches in this tournament.</p>
      )}
      {filteredMatches.map((m) => (
        <button className="match" key={m.id} onClick={() => open(m.id)}>
          <b>{m.team_a_name} vs {m.team_b_name}</b>
          <span>
            {m.status === "DONE" && m.result?.text ? (
              <><b className="result-inline">{m.result.text}</b>{" · "}</>
            ) : null}
            {formatMatchOvers(m)}{m.venue ? ` at ${m.venue}` : ""}
            {m.status === "DONE" && m.man_of_the_match_detail && (
              <>{" · "}<span className="motm-pill">★ MOTM: {m.man_of_the_match_detail.name}</span></>
            )}
          </span>
          <em className={m.status}>
            {m.status === "LIVE" ? "Live" : m.status === "UPCOMING" ? "Upcoming" : "Completed"}
          </em>
        </button>
      ))}
    </section>
  );
}

function Scorer({ id, canManage, onRequireAuth, back, onStatusChange, onViewPlayer }) {
  const [data, setData] = useState(null);
  const [teams, setTeams] = useState([]);
  const [innings, setInnings] = useState(1);
  const [batter, setBatter] = useState("");
  const [nonStriker, setNonStriker] = useState("");
  const [bowler, setBowler] = useState("");
  const [extra, setExtra] = useState("");
  const [wicketOpen, setWicketOpen] = useState(false);
  const [dismissalType, setDismissalType] = useState("CAUGHT");
  const [dismissedSide, setDismissedSide] = useState("STRIKER");
  const [battersCrossed, setBattersCrossed] = useState(false);
  const [err, setErr] = useState("");
  const [notice, setNotice] = useState("");
  const [editingOvers, setEditingOvers] = useState(false);
  const [oversDraft, setOversDraft] = useState("");
  const mounted = useRef(true);
  const initSyncedRef = useRef({});

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  const syncEndsFromSummary = useCallback((summaryCur) => {
    if (!summaryCur) return;
    if (summaryCur.next_striker_email !== undefined) {
      setBatter(summaryCur.next_striker_email || "");
    }
    if (summaryCur.next_non_striker_email !== undefined) {
      setNonStriker(summaryCur.next_non_striker_email || "");
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const next = await api.get(`/matches/${id}/summary/`);
      if (mounted.current) setData(next);
      return next;
    } catch (e) {
      if (mounted.current) setErr(e.message);
      return null;
    }
  }, [id]);

  useEffect(() => {
    load();
    api.get("/teams/").then(setTeams).catch((e) => setErr(e.message));
  }, [load]);

  // Seed striker/non-striker once when an innings summary first loads
  useEffect(() => {
    const key = `${id}:${innings}`;
    const summaryCur = data?.innings?.[String(innings)];
    if (summaryCur && !initSyncedRef.current[key]) {
      initSyncedRef.current[key] = true;
      syncEndsFromSummary(summaryCur);
    }
  }, [data, id, innings, syncEndsFromSummary]);

  // Live auto-refresh every 3s while match is LIVE
  useEffect(() => {
    if (!data || data.match.status !== "LIVE") return undefined;
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [data?.match?.status, load]);

  if (!data) return <p className="empty">{err || "Loading match…"}</p>;
  const { match, innings: inn, updated_at } = data;
  const batTeam = teams.find((t) => t.id === (innings === 1 ? match.team_a : match.team_b));
  const bowlTeam = teams.find((t) => t.id === (innings === 1 ? match.team_b : match.team_a));
  const cur = inn[String(innings)];
  const maxOvers = cur?.max_overs ?? (innings === 1 ? match.effective_innings_1_overs : match.effective_innings_2_overs) ?? match.overs;
  const outSet = new Set(cur?.out_batter_emails || []);
  const restrictedBowlerEmail = cur?.restricted_bowler_email || null;
  const restrictedBowlerName = cur?.restricted_bowler_name || null;
  const inningsComplete = Boolean(cur?.innings_complete);
  const matchDone = match.status === "DONE";
  const scoringDisabled = inningsComplete || matchDone;

  const isSelectedBatterLocked = Boolean(batter && outSet.has(batter));
  const isSelectedNonStrikerLocked = Boolean(nonStriker && outSet.has(nonStriker));
  const isSelectedBowlerRestricted = Boolean(bowler && restrictedBowlerEmail && bowler === restrictedBowlerEmail);

  const batterObj = batTeam?.players.find((p) => p.email === batter);
  const nonStrikerObj = batTeam?.players.find((p) => p.email === nonStriker);
  const bowlerObj = bowlTeam?.players.find((p) => p.email === bowler);

  const swapEnds = () => {
    setBatter(nonStriker);
    setNonStriker(batter);
    setNotice("Ends swapped manually.");
    setErr("");
  };

  const ball = async (runs, wicket = false, wicketDetails = null) => {
    setErr("");
    setNotice("");
    if (matchDone) {
      setErr("This match is completed. Reopen it to record more balls.");
      return;
    }
    if (inningsComplete) {
      setErr(`Innings ${innings} has reached its ${maxOvers} overs limit. Edit total overs to continue.`);
      return;
    }
    if (!batter || !nonStriker || !bowler) {
      setErr("Choose a striker, a non-striker, and a bowler first.");
      return;
    }
    if (batter === nonStriker) {
      setErr("Striker and non-striker must be different players.");
      return;
    }
    if (outSet.has(batter) || outSet.has(nonStriker)) {
      setErr("An out/locked batter cannot be selected. Choose a different player.");
      return;
    }
    if (restrictedBowlerEmail && bowler === restrictedBowlerEmail) {
      setErr(`${restrictedBowlerName || "This bowler"} bowled 6 legal deliveries in the previous over and cannot bowl the succeeding over.`);
      return;
    }

    const payloadRuns = extra === "B" || extra === "LB" || extra === "WD" ? 0 : runs;
    const payloadExtraRuns =
      extra === "WD" ? 1 + runs : extra === "NB" ? 1 : extra === "B" || extra === "LB" ? runs : 0;

    const body = {
      match: id,
      innings,
      batting_team: batTeam.id,
      batter,
      non_striker: nonStriker,
      bowler,
      runs: payloadRuns,
      extra_type: extra,
      extra_runs: payloadExtraRuns,
      is_wicket: wicket,
    };

    if (wicket && wicketDetails) {
      body.dismissal_type = wicketDetails.dismissalType;
      body.batters_crossed = wicketDetails.dismissalType === "RUN_OUT" ? wicketDetails.battersCrossed : false;
      body.dismissed_batter =
        wicketDetails.dismissalType === "RUN_OUT" && wicketDetails.dismissedSide === "NON_STRIKER"
          ? nonStriker
          : batter;
    }

    try {
      await api.post("/balls/", body);
      setExtra("");
      setWicketOpen(false);
      setBattersCrossed(false);
      setDismissedSide("STRIKER");
      const updated = await load();
      const updatedCur = updated?.innings?.[String(innings)];
      if (updatedCur) {
        syncEndsFromSummary(updatedCur);
      }
      const messages = [];
      if (updatedCur?.last_ball_summary) {
        messages.push(updatedCur.last_ball_summary);
      }
      if (updated?.match?.status === "DONE") {
        onStatusChange?.();
        if (updated.match.result?.text) {
          messages.push(`Match complete! ${updated.match.result.text}`);
        }
        if (updated.match.man_of_the_match_detail) {
          messages.push(`★ MOTM: ${updated.match.man_of_the_match_detail.name}`);
        }
      } else if (updatedCur?.over_complete) {
        setBowler("");
        messages.push(
          `Over complete (${updatedCur.overs} ov)! ${bowlerObj?.name || "Bowler"} cannot bowl over ${updatedCur.current_over_number}. Select a different bowler.`
        );
      }
      if (messages.length > 0) setNotice(messages.join(" — "));
    } catch (e) {
      setErr(e.message);
    }
  };

  const confirmWicket = (e) => {
    e.preventDefault();
    ball(0, true, { dismissalType, dismissedSide, battersCrossed });
  };

  const undo = async () => {
    setErr("");
    setNotice("");
    setWicketOpen(false);
    try {
      await api.post(`/matches/${id}/undo/`);
      const updated = await load();
      const updatedCur = updated?.innings?.[String(innings)];
      if (updatedCur) {
        syncEndsFromSummary(updatedCur);
        if (updatedCur.last_ball_summary) setNotice(`Undid last ball. ${updatedCur.last_ball_summary}`);
      } else {
        setBatter("");
        setNonStriker("");
      }
    } catch (e) {
      setErr(e.message);
    }
  };

  const startEditOvers = () => {
    setErr("");
    setOversDraft(String(maxOvers));
    setEditingOvers(true);
  };

  const saveOvers = async (e) => {
    e.preventDefault();
    const parsed = Number(oversDraft);
    if (!Number.isInteger(parsed) || parsed < 1 || parsed > 50) {
      setErr("Total overs must be a whole number between 1 and 50.");
      return;
    }
    const field = innings === 1 ? "innings_1_overs" : "innings_2_overs";
    try {
      await api.patch(`/matches/${id}/`, { [field]: parsed });
      setEditingOvers(false);
      setErr("");
      setNotice(`Innings ${innings} total overs updated to ${parsed}.`);
      await load();
    } catch (e) {
      setErr(e.message);
    }
  };

  const toggleStatus = async () => {
    const nextStatus = matchDone ? "LIVE" : "DONE";
    try {
      const updated = await api.patch(`/matches/${id}/`, { status: nextStatus });
      setErr("");
      if (nextStatus === "DONE") {
        const motm = updated?.man_of_the_match_detail;
        setNotice(
          motm
            ? `Match completed! Man of the Match: ${motm.name} (${motm.team_name})${motm.summary ? ` — ${motm.summary}` : ""}.`
            : "Match marked as completed."
        );
      } else {
        setNotice("Match reopened as LIVE.");
      }
      await load();
      onStatusChange?.();
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <section>
      <div className="scorer-topbar">
        <button className="link" onClick={back}>Back to matches</button>
        <div className="live-meta">
          {match.status === "LIVE" ? (
            <span className="live-status-badge"><span className="live-dot" />LIVE · {formatTime(updated_at)}</span>
          ) : match.status === "UPCOMING" ? (
            <span className="upcoming-status-badge">Upcoming</span>
          ) : (
            <span className="done-status-badge">Completed</span>
          )}
          <button type="button" className="mini" onClick={load}>Refresh</button>
          {canManage ? (
            <button type="button" className={matchDone || match.status === "UPCOMING" ? "mini primary" : "mini danger"} onClick={toggleStatus}>
              {matchDone ? "Reopen match" : match.status === "UPCOMING" ? "Start match" : "End match"}
            </button>
          ) : (
            <button type="button" className="mini" onClick={onRequireAuth}>Login</button>
          )}
        </div>
      </div>

      <h2>{match.team_a_name} vs {match.team_b_name}</h2>
      {(matchDone || match.result?.text) && match.result?.text && (
        <div className="panel result-banner">
          <strong>🏆 {match.result.text}</strong>
          {match.result.target && (
            <span>Target: {match.result.target}</span>
          )}
        </div>
      )}
      {!matchDone && innings === 2 && match.result?.target && match.result?.need_runs > 0 && !match.result?.text && (
        <div className="panel chase-banner">
          <span>Target: <b>{match.result.target}</b></span>
          <span><b>{match.team_b_name}</b> needs <b>{match.result.need_runs}</b> more {match.result.need_runs === 1 ? "run" : "runs"}</span>
        </div>
      )}
      {matchDone && match.man_of_the_match_detail && (
        <div className="panel motm-card">
          <div>
            <span className="motm-label">★ Man of the Match</span>
            <div className="motm-player">
              <button
                type="button"
                className="player-name-btn"
                onClick={() => onViewPlayer?.(match.man_of_the_match_detail.email)}
              >
                {match.man_of_the_match_detail.name}
              </button>
              <small>{match.man_of_the_match_detail.team_name}</small>
            </div>
          </div>
          <div className="motm-stats">
            {match.man_of_the_match_detail.summary && <b>{match.man_of_the_match_detail.summary}</b>}
            <span>{match.man_of_the_match_detail.points} MVP pts</span>
          </div>
        </div>
      )}
      <div className="tabs">
        {[1, 2].map((n) => (
          <button
            key={n}
            className={innings === n ? "on" : ""}
            onClick={() => {
              setInnings(n);
              setBatter("");
              setNonStriker("");
              setBowler("");
              setWicketOpen(false);
              setEditingOvers(false);
              setErr("");
              setNotice("");
            }}
          >
            Innings {n}
          </button>
        ))}
      </div>

      <div className="score">
        <span className="big">{cur ? `${cur.runs}/${cur.wickets}` : "0/0"}</span>
        <span className="overs-display">
          {cur ? cur.overs : "0.0"} / {maxOvers} ov
          {canManage && !editingOvers && (
            <button type="button" className="mini edit-overs-btn" onClick={startEditOvers}>Edit overs</button>
          )}
        </span>
        {editingOvers && (
          <form className="overs-edit-form" onSubmit={saveOvers}>
            <input
              type="number"
              min="1"
              max="50"
              value={oversDraft}
              onChange={(e) => setOversDraft(e.target.value)}
              aria-label={`Innings ${innings} total overs`}
              autoFocus
            />
            <button type="submit" className="mini primary">Save</button>
            <button type="button" className="mini" onClick={() => setEditingOvers(false)}>Cancel</button>
          </form>
        )}
        {cur && (
          <span className="rr-chip">
            RR {cur.run_rate.toFixed(2)} · {cur.over_complete ? `Over ${cur.legal / 6} done` : `Over ${cur.current_over_number}: ${cur.current_over_balls}/6 legal`}
          </span>
        )}
        <div className="recent">
          {(cur?.recent || []).map((r, i) => (
            <i key={i} className={r === "W" ? "w" : r === "4" || r === "6" ? "b" : ""}>{r}</i>
          ))}
        </div>
      </div>

      {err && <p className="error">{err}</p>}
      {notice && <p className="notice">{notice}</p>}
      {!notice && cur?.last_ball_summary && (
        <p className="hint-line">Last ball: {cur.last_ball_summary}</p>
      )}
      {matchDone && <p className="notice">This match is completed. Click &quot;Reopen match&quot; above to continue scoring.</p>}
      {inningsComplete && !matchDone && (
        <p className="notice">
          Innings {innings} complete ({cur.overs} / {maxOvers} ov). Click &quot;Edit overs&quot; to increase total overs, or switch innings.
        </p>
      )}
      {!inningsComplete && !matchDone && cur?.over_complete && restrictedBowlerName && (
        <p className="notice">
          Over {cur.legal / 6} complete! {restrictedBowlerName} cannot bowl over {cur.current_over_number}. Select another bowler.
        </p>
      )}
      {!inningsComplete && !matchDone && !cur?.over_complete && restrictedBowlerName && (
        <p className="hint-line">
          Previous over bowler locked: <b>{restrictedBowlerName}</b> cannot bowl in over {cur.current_over_number}.
        </p>
      )}

      {canManage && match.status === "UPCOMING" && (
        <p className="notice">This match is scheduled as Upcoming. Click &quot;Start match&quot; above when play begins.</p>
      )}
      {!canManage && (
        <p className="hint-line">Live scorecard view (read-only). Log in as the tournament organizer to score balls.</p>
      )}
      {canManage && batTeam && bowlTeam && match.status === "LIVE" && (
        <div className="panel">
          <div className="crease-grid">
            <label className="field-label">
              <span>Striker (facing) *</span>
              <select value={batter} onChange={(e) => { setBatter(e.target.value); setErr(""); }}>
                <option value="">Select striker ({batTeam.name})</option>
                {batTeam.players.map((p) => {
                  const locked = outSet.has(p.email);
                  const isOther = p.email === nonStriker;
                  return (
                    <option key={p.email} value={p.email} disabled={locked || isOther}>
                      {p.name}{p.leadership ? ` (${p.leadership})` : ""}{locked ? " — OUT (locked)" : isOther ? " — non-striker" : ""}
                    </option>
                  );
                })}
              </select>
            </label>
            <label className="field-label">
              <span>Non-striker</span>
              <select value={nonStriker} onChange={(e) => { setNonStriker(e.target.value); setErr(""); }}>
                <option value="">Select non-striker ({batTeam.name})</option>
                {batTeam.players.map((p) => {
                  const locked = outSet.has(p.email);
                  const isOther = p.email === batter;
                  return (
                    <option key={p.email} value={p.email} disabled={locked || isOther}>
                      {p.name}{p.leadership ? ` (${p.leadership})` : ""}{locked ? " — OUT (locked)" : isOther ? " — striker" : ""}
                    </option>
                  );
                })}
              </select>
            </label>
            <label className="field-label">
              <span>Bowler</span>
              <select value={bowler} onChange={(e) => { setBowler(e.target.value); setErr(""); }}>
                <option value="">Select bowler ({bowlTeam.name})</option>
                {bowlTeam.players.map((p) => {
                  const blocked = Boolean(restrictedBowlerEmail && p.email === restrictedBowlerEmail);
                  return (
                    <option key={p.email} value={p.email} disabled={blocked}>
                      {p.name}{p.leadership ? ` (${p.leadership})` : ""}{blocked ? " — bowled prev over" : ""}
                    </option>
                  );
                })}
              </select>
            </label>
          </div>
          <div className="crease-tools">
            <button type="button" className="mini" onClick={swapEnds} disabled={!batter && !nonStriker}>
              ⇄ Swap ends
            </button>
            <span className="hint-inline">
              {cur?.over_complete
                ? "New over: ends flip automatically after each over."
                : "Odd runs swap strike; boundaries & dots keep ends."}
            </span>
          </div>
          {(isSelectedBatterLocked || isSelectedNonStrikerLocked) && (
            <p className="error">An out/locked batter is selected. Choose another batter.</p>
          )}
          {isSelectedBowlerRestricted && (
            <p className="error">{restrictedBowlerName} bowled the previous over and cannot bowl consecutive overs.</p>
          )}
          <div className="row wrap extras">
            {[["WD", "Wide"], ["NB", "No ball"], ["B", "Bye"], ["LB", "Leg bye"]].map(([k, l]) => (
              <button key={k} disabled={scoringDisabled} className={extra === k ? "on" : ""} onClick={() => setExtra(extra === k ? "" : k)}>{l}</button>
            ))}
          </div>
          <div className="pad">
            {[0, 1, 2, 3, 4, 6].map((r) => (
              <button key={r} disabled={scoringDisabled} className={r >= 4 ? "hit" : ""} onClick={() => ball(r)}>{r}</button>
            ))}
            <button
              disabled={scoringDisabled}
              className="out"
              onClick={() => {
                setErr("");
                if (!batter || !nonStriker || !bowler) {
                  setErr("Choose a striker, a non-striker, and a bowler first.");
                  return;
                }
                setDismissedSide("STRIKER");
                setBattersCrossed(false);
                setWicketOpen((v) => !v);
              }}
            >
              Wicket
            </button>
            <button disabled={matchDone} onClick={undo}>Undo</button>
          </div>

          {wicketOpen && (
            <form className="wicket-box" onSubmit={confirmWicket}>
              <div className="row wrap">
                <label className="field-label">
                  <span>Dismissal type</span>
                  <select value={dismissalType} onChange={(e) => setDismissalType(e.target.value)}>
                    <option value="CAUGHT">Caught (MCC 2022)</option>
                    <option value="BOWLED">Bowled</option>
                    <option value="LBW">LBW</option>
                    <option value="STUMPED">Stumped</option>
                    <option value="RUN_OUT">Run out</option>
                    <option value="HIT_WICKET">Hit wicket</option>
                    <option value="OTHER">Other</option>
                  </select>
                </label>
                {dismissalType === "RUN_OUT" && (
                  <label className="field-label">
                    <span>Who is out?</span>
                    <select value={dismissedSide} onChange={(e) => setDismissedSide(e.target.value)}>
                      <option value="STRIKER">Striker ({batterObj?.name || "A"})</option>
                      <option value="NON_STRIKER">Non-striker ({nonStrikerObj?.name || "B"})</option>
                    </select>
                  </label>
                )}
              </div>
              {dismissalType === "CAUGHT" && (
                <p className="hint-line">
                  MCC 2022: Even if batters crossed, the new batter takes {batterObj?.name || "the striker"}&apos;s end. On the last ball of an over, {nonStrikerObj?.name || "the non-striker"} faces the next over and the new batter starts at the non-striker&apos;s end.
                </p>
              )}
              {dismissalType === "RUN_OUT" && (
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={battersCrossed}
                    onChange={(e) => setBattersCrossed(e.target.checked)}
                  />
                  <span>Batters crossed before the run out</span>
                </label>
              )}
              <div className="player-actions">
                <button type="submit" className="mini out-confirm">Confirm wicket</button>
                <button type="button" className="mini" onClick={() => setWicketOpen(false)}>Cancel</button>
              </div>
            </form>
          )}
        </div>
      )}

      {cur && (
        <div className="grid">
          <div className="panel table-scroll">
            <h3>Batting</h3>
            <table>
              <thead>
                <tr>
                  <th>Batter</th>
                  <th>R (B)</th>
                  <th>4s/6s</th>
                  <th>SR</th>
                </tr>
              </thead>
              <tbody>
                {Object.values(cur.batters).map((b) => (
                  <tr key={b.email} className={b.locked ? "locked-row" : ""}>
                    <td>
                      <button type="button" className="player-name-btn" onClick={() => onViewPlayer?.(b.email)}>
                        {b.name}
                      </button>
                      {!b.out && b.email === batter ? " *" : ""}
                      {b.out && <>{" "}<span className="lock-badge">{b.dismissal ? `${b.dismissal} · locked` : "OUT · locked"}</span></>}
                    </td>
                    <td>{b.runs} ({b.balls})</td>
                    <td>{b.fours}x4 {b.sixes}x6</td>
                    <td><b>{(b.strike_rate ?? 0).toFixed(1)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="panel table-scroll">
            <h3>Bowling</h3>
            <table>
              <thead>
                <tr>
                  <th>Bowler</th>
                  <th>Ov</th>
                  <th>R</th>
                  <th>W</th>
                  <th>Econ</th>
                </tr>
              </thead>
              <tbody>
                {Object.values(cur.bowlers).map((b) => (
                  <tr key={b.email}>
                    <td>
                      <button type="button" className="player-name-btn" onClick={() => onViewPlayer?.(b.email)}>
                        {b.name}
                      </button>
                      {b.is_restricted && <>{" "}<span className="rest-badge">prev over</span></>}
                    </td>
                    <td>{b.overs}</td>
                    <td>{b.runs}</td>
                    <td>{b.wickets}</td>
                    <td><b>{(b.economy ?? 0).toFixed(2)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

function Leaderboard({ tournament, onViewPlayer }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    api.get(`/leaderboard/?tournament=${tournament.id}`).then(setD);
  }, [tournament.id]);
  if (!d) return <p className="empty">Loading…</p>;
  return (
    <section className="grid">
      <div className="panel">
        <h3>Top run scorers</h3>
        {d.batters.length === 0 && <p className="empty">Score a match to see runs here.</p>}
        <ol>
          {d.batters.map((p) => (
            <li key={p.email}>
              <button type="button" className="player-name-btn" onClick={() => onViewPlayer?.(p.email)}>
                {p.name}
              </button>
              <small>{p.team}</small>
              <b>{p.runs} ({p.balls}) · SR {(p.strike_rate ?? 0).toFixed(1)}</b>
            </li>
          ))}
        </ol>
      </div>
      <div className="panel">
        <h3>Top wicket takers</h3>
        {d.bowlers.length === 0 && <p className="empty">No wickets recorded yet.</p>}
        <ol>
          {d.bowlers.map((p) => (
            <li key={p.email}>
              <button type="button" className="player-name-btn" onClick={() => onViewPlayer?.(p.email)}>
                {p.name}
              </button>
              <small>{p.team}</small>
              <b>{p.wickets} wkt · Econ {(p.economy ?? 0).toFixed(2)}</b>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function PlayerProfile({ email, onBack }) {
  const [profile, setProfile] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    setProfile(null);
    setErr("");
    api.get(`/players/${encodeURIComponent(email)}/profile/`)
      .then(setProfile)
      .catch((e) => setErr(e.message));
  }, [email]);

  if (err) {
    return (
      <section>
        <button type="button" className="link" onClick={onBack}>← Back</button>
        <p className="error">{err}</p>
      </section>
    );
  }
  if (!profile) return <p className="empty">Loading player profile…</p>;

  const { player, matches_played, motm_count = 0, batting, bowling, matches } = profile;

  return (
    <section>
      <button type="button" className="link" onClick={onBack}>← Back</button>
      <div className="panel profile-header">
        <div>
          <h2 className="profile-name">
            {player.name}
            {player.leadership && <span className={`badge ${player.leadership.toLowerCase()}`}>{player.leadership}</span>}
          </h2>
          <p className="profile-sub">
            {player.role_display} · <b>{player.team_name}</b> · {player.tournament_name}
          </p>
          <p className="player-meta">
            <span>{player.email}</span>
            <span>·</span>
            <span>{player.phone}</span>
          </p>
        </div>
        <div className="profile-badges-row">
          <div className="profile-matches-box">
            <strong>{matches_played}</strong>
            <span>{matches_played === 1 ? "Match" : "Matches"}</span>
          </div>
          <div className="profile-matches-box motm-box">
            <strong>{motm_count}</strong>
            <span>★ MOTM</span>
          </div>
        </div>
      </div>

      <div className="grid">
        <div className="panel">
          <h3>Batting Career</h3>
          <div className="stat-grid">
            <div className="stat-cell"><strong>{batting.innings}</strong><span>Innings</span></div>
            <div className="stat-cell"><strong>{batting.runs}</strong><span>Runs</span></div>
            <div className="stat-cell"><strong>{batting.balls}</strong><span>Balls</span></div>
            <div className="stat-cell"><strong>{batting.strike_rate.toFixed(1)}</strong><span>Strike Rate</span></div>
            <div className="stat-cell"><strong>{batting.average !== null ? batting.average.toFixed(2) : "—"}</strong><span>Average</span></div>
            <div className="stat-cell"><strong>{batting.highest_score}</strong><span>High Score</span></div>
            <div className="stat-cell"><strong>{batting.fours} / {batting.sixes}</strong><span>4s / 6s</span></div>
            <div className="stat-cell"><strong>{batting.fifties} / {batting.hundreds}</strong><span>50s / 100s</span></div>
            <div className="stat-cell"><strong>{batting.not_outs}</strong><span>Not Outs</span></div>
          </div>
        </div>

        <div className="panel">
          <h3>Bowling Career</h3>
          <div className="stat-grid">
            <div className="stat-cell"><strong>{bowling.innings}</strong><span>Innings</span></div>
            <div className="stat-cell"><strong>{bowling.overs}</strong><span>Overs</span></div>
            <div className="stat-cell"><strong>{bowling.wickets}</strong><span>Wickets</span></div>
            <div className="stat-cell"><strong>{bowling.runs_conceded}</strong><span>Runs</span></div>
            <div className="stat-cell"><strong>{bowling.economy.toFixed(2)}</strong><span>Economy</span></div>
            <div className="stat-cell"><strong>{bowling.average !== null ? bowling.average.toFixed(2) : "—"}</strong><span>Average</span></div>
            <div className="stat-cell"><strong>{bowling.best_bowling}</strong><span>Best</span></div>
          </div>
        </div>
      </div>

      <div className="panel">
        <h3>Match Performance</h3>
        {matches.length === 0 ? (
          <p className="empty">No match appearances yet.</p>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Opponent</th>
                  <th>Tournament</th>
                  <th>Batting</th>
                  <th>Bowling</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {matches.map((m) => (
                  <tr key={m.match_id}>
                    <td>
                      <b>vs {m.opponent}</b>
                      {m.is_motm && <>{" "}<span className="motm-pill">★ MOTM</span></>}
                      {m.venue ? <div className="tiny-muted">{m.venue}</div> : null}
                    </td>
                    <td>{m.tournament_name}</td>
                    <td>
                      {m.batted
                        ? `${m.runs} (${m.balls})${m.out ? ` · ${m.dismissal || "Out"}` : " *"}`
                        : "—"}
                    </td>
                    <td>
                      {m.bowled
                        ? `${m.wickets}/${m.runs_conceded} (${m.overs} ov)`
                        : "—"}
                    </td>
                    <td><em className={m.status}>{m.status === "LIVE" ? "Live" : "Done"}</em></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
