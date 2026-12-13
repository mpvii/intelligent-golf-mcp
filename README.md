# intelligent-golf-mcp

An MCP server for your **Intelligent Golf** club website — WHS handicap, the
handicap record, every round you have played with hole-by-hole scorecards, the
competitions you have entered (with tee times, partners and published results),
your own tee bookings, and the club's course status, news and diary — so an agent
can answer "how am I playing?", "who am I playing with?" and "what's on at the
club?" without you opening the member site.

> **Unofficial.** Intelligent Golf publishes no API for individual members. This
> uses the club's own website with a session you create yourself by logging in
> normally. It is fine for your own data; it is not an integration and is not
> endorsed by Intelligent Golf.

## Why it works this way

Intelligent Golf runs a member website for each club on its own subdomain, and
those sites are server-rendered PHP. There is no OAuth and no JSON API for
members: the sign-in is a form asking for a **member id** and a **PIN**, and the
member pages are HTML.

So the MCP:

- opens a **real browser** for you to sign in, and stores only the resulting
  cookies;
- never receives your member id or PIN in this process;
- keeps the session in the **operating system's credential store** — the
  macOS Keychain or the Windows Credential Manager — not in a plain file;
- parses the member pages, and returns small, stable dictionaries.

One quirk matters: with no live session a member page still answers `200`, but
serves the login page. The **page title** is the only reliable signal —
`Login Required` means "sign in again", `Sorry, we couldn't find this page` means
the site moved. Status codes cannot tell them apart.

## Pages used

All relative to your club's host (`https://<club>.intelligentgolf.co.uk`).

| Page | Gives |
| --- | --- |
| `/hcaprecord.php` | name, club, CDH id, current and low Handicap Index, the WHS record |
| `/roundmgmt.php` | every round: competition, date, course, tee, gross, nett, Stableford points |
| `/competition2.php?time=future` | upcoming competitions, fee and whether you are entered |
| `/competition2.php?tab=details&compid=N` | one competition: entry, tee time, partners and team |
| `/competition.php?compid=N` | published results and your finishing position |
| `/viewround.php?roundid=N` | one round, hole by hole |
| `/memberbooking/?date=DD-MM-YYYY&course=1&group=1` | the tee sheet (`group=2` is the 10th tee) |
| `/course_status`, `/news.php`, `/diary.php` | course status, news and the club diary |

`handicap.php`, `teetimes.php` and `booking.php` are administrative pages and
answer `Access Denied` to ordinary members, so the member-facing routes above are
the ones used.

## Install

```sh
git clone https://github.com/mpvii/intelligent-golf-mcp.git
cd intelligent-golf-mcp

uv sync --extra login
uv run playwright install chromium   # one-time browser download
```

`--extra login` is only needed to sign in; reading works with the base install
once a session exists.

### Windows

The same commands work in PowerShell or Windows Terminal; nothing else is
needed. Install [uv](https://docs.astral.sh/uv/) first if you have not
(`winget install --id=astral-sh.uv -e`), then:

```powershell
git clone https://github.com/mpvii/intelligent-golf-mcp.git
cd intelligent-golf-mcp

uv sync --extra login
uv run playwright install chromium
uv run intelligent-golf-mcp --club myclub login
```

The session goes to **Windows Credential Manager** — one generic credential per
club, named `intelligent-golf-mcp/<club host>`, encrypted by Windows for the
signed-in user. It shows up under *Control Panel → Credential Manager →
Windows Credentials*, and `logout` (or deleting it there) removes it. There is
no third-party package behind it: the server calls `advapi32` directly.

Two Windows-only notes:

- If the browser does not appear, check that the machine is not in a session
  with no desktop (a service or a remote shell without a GUI): the sign-in
  window is a real Chromium window and needs to be visible to whoever types the
  member id and PIN.
- `ig_login` saves the cookies for the *Windows user* that ran it, so run the
  MCP server as that same user.

## Configure your club

Every club has its own host, so the club is configuration, not code — the
repository stays generic. Set `IG_CLUB` to the subdomain (or a full host/custom
domain):

```sh
# macOS / Linux
export IG_CLUB=myclub                       # myclub.intelligentgolf.co.uk
export IG_CLUB=myclub.intelligentgolf.co.uk # the same host, explicitly
export IG_CLUB=https://golf.example.com     # a club on its own domain
```

```powershell
# Windows
$env:IG_CLUB = "myclub"
```

Set it permanently with `setx IG_CLUB myclub` in a new terminal (or put it in
the MCP client's environment instead, below).

Pass `--club` to override it for one command.

## Sign in

```sh
uv run intelligent-golf-mcp --club myclub login
```

A Chromium window opens at the club's login. Enter your member id and PIN there.
When the member area loads, the window closes and the session is saved.

```sh
uv run intelligent-golf-mcp --club myclub status   # is the session still live?
uv run intelligent-golf-mcp --club myclub logout   # forget it
```

If a page changes shape, capture the raw pages:

```sh
uv run intelligent-golf-mcp --club myclub discover --out samples
```

## Use it as an MCP server

It speaks stdio by default (no arguments is `serve`).

**OpenCode / Claude Code** — add to your MCP config:

```json
{
  "mcp": {
    "servers": {
      "ig": {
        "type": "local",
        "command": ["/absolute/path/to/intelligent-golf-mcp/.venv/bin/intelligent-golf-mcp", "serve"],
        "environment": {
          "IG_CLUB": "myclub",
          "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        }
      }
    }
  }
}
```

Replace the path with your clone and `myclub` with your club's subdomain. On
Windows the command is the same shape with a Windows path — JSON needs the
backslashes escaped, and the entry point is `.venv\Scripts\intelligent-golf-mcp.exe`:

```json
{
  "mcp": {
    "servers": {
      "ig": {
        "type": "local",
        "command": ["C:\\Users\\you\\repos\\intelligent-golf-mcp\\.venv\\Scripts\\intelligent-golf-mcp.exe", "serve"],
        "environment": {
          "IG_CLUB": "myclub"
        }
      }
    }
  }
}
```

## Use it from the ChatGPT app (or any hosted assistant)

A hosted assistant cannot start a local process, so stdio will never reach it.
The same tools are served over **Streamable HTTP** on a port instead, for a
tunnel to publish over HTTPS:

```sh
export IG_CLUB=myclub
export IG_HTTP_TOKEN=$(openssl rand -hex 32)   # the one secret
export IG_PUBLIC_URL=https://ig.example.com    # the URL the world will see
uv run intelligent-golf-mcp http                # listens on 127.0.0.1:8000/mcp
```

`IG_PUBLIC_URL` decides the authentication:

| Mode | When | How the client gets in |
| --- | --- | --- |
| **OAuth** (`IG_PUBLIC_URL` set) | ChatGPT's connectors — the web app accepts OAuth or nothing, and there is no field for a static key | The connector registers, opens `/consent`, and you type `IG_HTTP_TOKEN` there |
| **Bearer** (no public URL) | Codex, Claude, `curl` | `Authorization: Bearer $IG_HTTP_TOKEN` on every request, no browser |

Publishing the port is the tunnel's job, not the server's — do not bind a public
interface:

```sh
# any tunnel that gives you an https URL; ngrok is the shortest path
ngrok http 8000        # -> https://<something>.ngrok-free.app
```

### Adding it in ChatGPT

1. Turn on the plan's custom-connector flow (Plugins → *Add custom MCP server*;
   on workspace plans an admin has to allow it first).
2. **Server URL**: `https://<your tunnel host>/mcp`.
3. **Authentication**: OAuth. ChatGPT registers itself, then opens the consent
   page in a browser tab; enter `IG_HTTP_TOKEN` there and allow.
4. Scan the tools and create the app. Then @mention it in a chat.

What you get is one user, one password, one grant: the token lives in
`~/.cache/intelligent-golf-mcp/oauth.json` (mode 600) so a tunnel restart does
not force a re-connect, and removing the app — or deleting that file — revokes
access.

Three honest limits:

- **The Mac is the client.** `ig_login` still opens a Chromium window on this
  machine, so a session expires while the Assistant is asleep and cannot be
  renewed from a chat. Run `login` in a terminal when `ig_status` reports
  `signed_in: false`.
- **The Mac has to be awake** and the tunnel running; nothing in ChatGPT can
  start it for you.
- **The URL is the account.** A free ngrok URL changes on every restart — use a
  stable hostname (a named Cloudflare tunnel, or any reverse proxy you already
  run) for daily use, and keep `IG_HTTP_TOKEN` long.

Anything that speaks Streamable HTTP and a bearer token can also use the bearer
mode directly: `url: http://127.0.0.1:8000/mcp`, header
`Authorization: Bearer <token>`.

## Tools

| Tool | Returns |
| --- | --- |
| `ig_status` | Whether a live session is stored, for which club, and the member's name |
| `ig_login` / `ig_logout` | Start the browser sign-in / remove the stored session |
| `ig_profile` | Name, club, CDH id, current and low Handicap Index, member type |
| `ig_handicap` | Current and low index, scores in the record, last score date, best differential |
| `ig_scores` | The WHS record: date, course, tee, gross, PCC, differential |
| `ig_results` | Your round history: competition, date, course, gross, nett, Stableford |
| `ig_competitions` | Upcoming competitions with fee, entry status and signup opening/closing dates |
| `ig_competition` | One competition: entry status, fee, tee time, partners and team members |
| `ig_leaderboard` | Published results for one competition, with your own row |
| `ig_round` | Hole-by-hole scorecard: par, SI, score, points, front/back splits |
| `ig_bookings` | Your own tee reservations over the next N days, on both tees |
| `ig_course_status` | Course status, winter rules and the update date |
| `ig_news` | Club news: title, date, summary and link |
| `ig_diary` | The club diary for a month: events, times and competition links |
| `ig_tee_times` | Bookable tee slots for a date, by 1st or 10th tee |

Everything is read-only. The tools never book, cancel or enter anything: only
`ig_login`/`ig_logout` change local state.

`ig_tee_times` returns **counts** for taken slots, never other members' names.
The two honest exceptions: `ig_bookings` names the players in your own slot (so
you can see who you are playing with), and `ig_leaderboard` returns the club's
published results, which name entrants. There is deliberately no
member-directory tool.

## Notes and limits

- **Session lifetime is the club's call.** When the site expires the cookies,
  the tools return a `not signed in` error — run `login` again.
- **This is markup, not an API.** Intelligent Golf can change a page at any time;
  if a field disappears, `discover` shows the current markup and `parse.py` is
  the one place to adjust.
- **The round-history table is malformed.** Its rows are not closed with `</tr>`,
  so the parser uses `lxml` (libxml2), which repairs them the way a browser does.
- **Competition dates on the lists have no year.** They are placed in the next or
  previous year relative to today; the round history does print a full date.
- **`ig_bookings` scans the tee sheets.** There is no "my bookings" page, so it
  fetches one sheet per day per tee: 14 days is the default, 60 the maximum.
  `ig_tee_times` is the cheap way to look at a single date.
- **`ig_news` reads the front page.** Older items need the site's own archive;
  the tool does not page through it.
- **`ig_leaderboard` follows the field size.** `limit` trims the returned rows,
  but `mine` is always filled in from the full table.
- **One vault entry per club**, so sessions for different clubs can coexist: on
  macOS a Keychain item with service `intelligent-golf-mcp` and account = your
  club's host; on Windows a Credential Manager generic credential named
  `intelligent-golf-mcp/<club host>`. Either way it holds bearer cookies — treat
  it like a password.
- **One member per machine.** A session belongs to you; there is no shared
  account, and the HTTP face has no idea who is calling it beyond its own
  token — one endpoint, one account, whatever the transport.
- **`http` is a second process.** It serves the same tools as `serve`; running
  both is fine (stdio for local agents, HTTP for the hosted one), and neither
  changes the club site.

## Privacy

- The only credential stored is the session cookie, in the operating system's
  credential store (macOS Keychain or Windows Credential Manager).
- Traffic goes to your club's Intelligent Golf host and nowhere else. There is no
  telemetry, no server component and no shared account.
- Other members' names appear only where they are part of your own golf: the
  players in your booking, and the club's published competition results.
- `samples/` holds raw pages from *your* account; it is git-ignored. Never commit
  it.
- Tests use a made-up member and club.

## Development

```sh
uv sync --extra login
uv run pytest
uv run ruff check .
```

Layout:

```
src/intelligent_golf_mcp/config.py          club host from IG_CLUB
src/intelligent_golf_mcp/store/__init__.py  the OS credential store, one entry per club
src/intelligent_golf_mcp/store/macos.py     macOS: Keychain through `security`
src/intelligent_golf_mcp/store/windows.py   Windows: Credential Manager through ctypes
src/intelligent_golf_mcp/remote.py          Streamable HTTP, the bearer gate, the consent route
src/intelligent_golf_mcp/oauth.py           one-user OAuth 2.1 authorization server
src/intelligent_golf_mcp/session.py         browser login + status
src/intelligent_golf_mcp/client.py          httpx client; login-page title -> not signed in
src/intelligent_golf_mcp/parse.py           HTML -> small, stable tool dicts
src/intelligent_golf_mcp/service.py         page fetch per tool
src/intelligent_golf_mcp/server.py          MCP tools + CLI
```

## Licence

MIT.
