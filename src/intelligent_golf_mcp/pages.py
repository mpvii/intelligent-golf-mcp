"""Paths on an Intelligent Golf club site.

Everything is relative: the host comes from :mod:`config`, because every club has
its own subdomain.

Two kinds of path live here:

* **Member** — pages that need a session. With no live session the site still
  answers ``200``, but serves the *login* page; the title says ``Login Required``.
  That title is the only reliable signal (status codes and redirects are not
  used).
* **Public** — news, the diary, the course status and the competition list,
  readable without signing in.

The handicap record, not ``handicap.php``, is the member's own handicap view:
``handicap.php`` is an administrative page and answers ``Access Denied`` to
ordinary members. The same is true of ``teetimes.php`` and ``booking.php``; the
member-facing booking page is ``/memberbooking/``.
"""

from __future__ import annotations

LOGIN = "/login.php"

# --- member pages ----------------------------------------------------------- #
PROFILE = "/myprofile.php"  # account/login security
HANDICAP_RECORD = "/hcaprecord.php"  # WHS record, current + low index
HANDICAP_CERTIFICATE = "/hcapcertificate.php"
ROUND_HISTORY = "/roundmgmt.php"  # every round the member has played
TEE_BOOKING = "/memberbooking/"  # tee sheet + booking form
ROUND_DETAIL = "/viewround.php"  # one round, hole by hole
COMPETITION_DETAIL = "/competition2.php"  # ?tab=details&compid=...
COMPETITION_RESULTS = "/competition.php"  # ?compid=... leaderboard
COMPETITIONS = "/competition2.php"  # ?time=future for upcoming
DIRECTORY = "/directory.php"
MESSAGES = "/messages.php"
PREFERENCES = "/prefs.php"

MEMBER_PAGES: dict[str, str] = {
    "profile": PROFILE,
    "handicap_record": HANDICAP_RECORD,
    "round_history": ROUND_HISTORY,
    "tee_booking": TEE_BOOKING,
    "competitions": COMPETITIONS,
}

# --- public pages ----------------------------------------------------------- #
COMPETITION_LIST = "/competition.php"
NEWS = "/news.php"
DIARY = "/diary.php"
COURSE_STATUS = "/course_status"

PUBLIC_PAGES: dict[str, str] = {
    "competition_list": COMPETITION_LIST,
    "news": NEWS,
    "diary": DIARY,
    "course_status": COURSE_STATUS,
}
