# AGENTS.md — intelligent-golf-mcp

An MCP server over an **Intelligent Golf** club website. There is no member API,
so this drives the club's own PHP pages with a session the member creates by
logging in.

## Rules

1. **Never take the member id or PIN.** The only login is the club site's form.
   The server opens a real browser, the member types their credentials there, and
   we keep only the resulting cookies. Do not add a form-post login path, do not
   store a PIN, do not log one.
2. **No club or member in the repo.** The host comes from `IG_CLUB`; the vault
   entry's account (Keychain account / Credential Manager target) is the club
   host. Never hardcode a club subdomain, a name, a CDH id or
   a membership number — not in code, tests, docs or examples.
3. **Read-only.** Do not add tools that POST, book, cancel, enter a competition or
   open a `?book=` link. Only `ig_login`/`ig_logout` change local state (the
   vault entry).
4. **The page title is the auth signal.** A gated page answers `200` with the
   login shell when signed out; status codes and redirects are useless here.
   `client.py` maps `Login Required` to `NotSignedIn` and
   `Sorry, we couldn't find this page` to `PortalError`. Keep that distinction.
5. **Shape, don't dump.** Return the small contract in `parse.py`, not raw page
   text.
6. **Other members' data stays out of bounds, except two honest cases.** Tee
   times return counts, never names. `ig_bookings` may name only the players in
   the member's own slot (who they are playing with). `ig_leaderboard` returns
   the club's published results, which necessarily name entrants. There is still
   no member-directory tool.
7. **The session lives in the OS store.** `store/` is the only place that knows
   where: the macOS Keychain through `security`, the Windows Credential Manager
   through `advapi32` (ctypes, no third-party keyring package). Every backend
   implements `load_blob` / `save_blob` / `delete_blob`; a platform with neither
   raises `StoreError` rather than writing cookies to a file. Adding a platform
   means adding a backend, not a special case above it.

8. **Two faces, one set of tools.** `serve` is stdio for local agents; `http`
   serves the same tools over Streamable HTTP for a hosted client, and is the
   only place a public URL enters the picture. It never adds authority: the
   tools stay read-only, and the only state behind them is the credential-store
   session. Authentication is not optional — a bearer token, or OAuth whose
   consent password is the same `IG_HTTP_TOKEN`. Never add an unauthenticated
   mode "for convenience"; the endpoint reads a member's whole account.

## Verified site facts

Host: `https://<club>.intelligentgolf.co.uk` (some clubs use a custom domain).

Login: `POST /login.php` with `task=login`, `memberid`, `pin`, `cachemid` and a
`_csrf_token`; the form sets `PHPSESSID`. The login shell's title is
`Login Required - <Club Name>`.

Page oracle:

| Title | Meaning |
| --- | --- |
| `Login Required - ...` | gated, and the request was not signed in |
| `Sorry, we couldn't find this page` | unknown path (still HTTP 200) |
| anything else | a real page (or `Access Denied`) |

Member pages that matter:

| Path | Gives |
| --- | --- |
| `/hcaprecord.php` | `Current Handicap Index`, `Low Handicap Index`, `CDH Lifetime ID`, `table#hcaprecord` |
| `/roundmgmt.php` | `table#resultstable`: competition, date, course + tee, gross, nett, Stableford |
| `/competition2.php?time=future` | upcoming competitions: `.comp-name`, `.comp-date`, `.comp-signup-time-info`, fee, status |
| `/competition2.php?tab=details&compid=` | one competition: `.comp-details` (name, date, course, tees), `.comp-signup-box` (entered, `Playing at HH:MM`, `Partners:`, `Team members:`, `Additional team:`), `.comp-fees-list` |
| `/competition.php?compid=` | published leaderboard: header (`Results`/`Team` + metric), rows `1st | entry | score` |
| `/viewround.php?roundid=` | one scorecard: rows `Hole/Yards/SI/Par/Score/Stableford`, `Result: N Points` |
| `/memberbooking/` | `table#member_teetimes`; form fields `date` (`DD-MM-YYYY`), `course=1`, `group` (1 = 1st tee, 2 = 10th) |
| `/course_status` | `div.courseStatus .status p`: `- COURSE OPEN.` and bullet rules, `span.updated .date` |
| `/news.php` | `.media-body` items: `.media-heading`, `.news-date`, `.news-summary`, `a.read-more[href*=newsitem]` |
| `/diary.php?month=&year=&view=calendarmonth` | `table#diaryTable`; day cells use `rowspan`, events are `a[href*=events.php?event=]` or `compid=` |

`handicap.php`, `teetimes.php` and `booking.php` answer `Access Denied` to
ordinary members — they are administrative. `myprofile.php` is only account/login
security. `directory.php` is the member directory (not exposed).

Table quirks:

- `#resultstable` rows are **not closed** (`<tr>` without `</tr>`). Python's
  `html.parser` nests them into one giant row; `lxml` repairs them. Do not switch
  the parser back.
- `#hcaprecord` columns: Date Played, Course / Tee (`Club (White) CR: 70.1
  SR: 125` shape), HI, Adj Gross, PCC, Adj, Score Differential.
- The site prints `Handicaping Round` (its spelling) as a marker on some rounds.
- `.comp-signup-time-info` says either `Signup Opens at ... on DATE` or
  `Signup Closes at ... on DATE`; the label decides `signup_opens` vs
  `signup_closes`. Do not treat the date as a deadline without reading the verb.
- Results dates are full (`Sunday 29th November 2026`); competition-list dates
  have no year and are inferred relative to today. The competition-detail page
  also omits the year (`.comp-details`), so infer it as an upcoming date.
- The scorecard puts `OUT` **between** the nines: holes 1-9, `OUT`, 10-18, then
  `IN`, `TOTAL`. Index accordingly; do not treat the tenth value as hole 10.
- The detail page's `h4` `Competition in Progress` is boilerplate on every
  competition. The signup box is the truth (`You are entered...`,
  `Online Signup`, `Signup Not Yet Open`).
- `news-date` prints the ordinal with a space (`16 th November`); normalise
  spaces before ordinal suffixes before parsing.
- There is **no "my bookings" page**: `?view=mine` returns the same tee sheet.
  `ig_bookings` scans one sheet per day per tee and matches the member's name.
- Diary dates carry no year in the table; the month/year are in the query
  (`diary.php?month=&year=`) and must be supplied by the caller.

Tee-sheet row shapes:

| Markup | State |
| --- | --- |
| `.slot-actions a[href*=book=]` / `N slots available` | `available` |
| text contains `Competition in Progress` | `competition` |
| a `span.player-name` containing `RESERVED` | `reserved` |
| one or more other `span.player-name` | `booked` |
| no content and no action | `closed` |

## Layout

```
src/intelligent_golf_mcp/config.py    IG_CLUB -> host
src/intelligent_golf_mcp/store/      the platform's credential store, one entry per club
  store/__init__.py                   pick the backend; StoredSession; StoreError
  store/macos.py                      `security` wrapper (Keychain)
  store/windows.py                    `advapi32` via ctypes (Credential Manager)
src/intelligent_golf_mcp/remote.py    Streamable HTTP, the bearer gate, /consent
src/intelligent_golf_mcp/oauth.py     one-user OAuth 2.1 server (DCR, PKCE, consent)
src/intelligent_golf_mcp/session.py   Playwright login, status, logout
src/intelligent_golf_mcp/client.py    httpx + the title oracle
src/intelligent_golf_mcp/parse.py     HTML -> tool dicts, dates and numbers
src/intelligent_golf_mcp/service.py   one function per tool
src/intelligent_golf_mcp/server.py    MCPServer tools + argparse CLI
```
