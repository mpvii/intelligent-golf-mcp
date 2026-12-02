# AGENTS.md — intelligent-golf-mcp

An MCP server over an **Intelligent Golf** club website. There is no member API,
so this drives the club's own PHP pages with a session the member creates by
logging in.

## Rules

1. **Never take the member id or PIN.** The only login is the club site's form.
   The server opens a real browser, the member types their credentials there, and
   we keep only the resulting cookies. Do not add a form-post login path, do not
   store a PIN, do not log one.
2. **No club or member in the repo.** The host comes from `IG_CLUB`; the Keychain
   account is the club host. Never hardcode a club subdomain, a name, a CDH id or
   a membership number — not in code, tests, docs or examples.
3. **Read-only.** Do not add tools that POST, book, cancel, enter a competition or
   open a `?book=` link. Only `ig_login`/`ig_logout` change local state (the
   Keychain item).
4. **The page title is the auth signal.** A gated page answers `200` with the
   login shell when signed out; status codes and redirects are useless here.
   `client.py` maps `Login Required` to `NotSignedIn` and
   `Sorry, we couldn't find this page` to `PortalError`. Keep that distinction.
5. **Shape, don't dump.** Return the small contract in `parse.py`, not raw page
   text.
6. **No other members' data.** Tee times return counts, never names; there is no
   member-directory tool, and competition winners are not exposed.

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
| `/memberbooking/` | `table#member_teetimes`; form fields `date` (`DD-MM-YYYY`), `course=1`, `group` (1 = 1st tee, 2 = 10th) |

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
  have no year and are inferred relative to today.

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
src/intelligent_golf_mcp/keychain.py  `security` wrapper, one account per club
src/intelligent_golf_mcp/session.py   Playwright login, status, logout
src/intelligent_golf_mcp/client.py    httpx + the title oracle
src/intelligent_golf_mcp/parse.py     HTML -> tool dicts, dates and numbers
src/intelligent_golf_mcp/service.py   one function per tool
src/intelligent_golf_mcp/server.py    MCPServer tools + argparse CLI
```
