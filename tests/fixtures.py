"""Synthetic pages for tests. A made-up member and club, never real data."""

CLUB = "Example Golf Club"
MEMBER = "Alex Golfer"

LOGIN = """<!doctype html><html><head><title>Login Required - Example Golf Club</title></head>
<body><form><input name="memberid"><input name="pin" type="password"></form></body></html>"""

NOT_FOUND = """<!doctype html><html><head>
<title>Sorry, we couldn&#039;t find this page</title></head><body></body></html>"""

HANDICAP_RECORD = f"""<!doctype html><html><head><title>WHS Handicap Record</title></head><body>
<div class="clubname"><span class="clubnametext">{CLUB}</span></div>
<h3>{MEMBER}'s WHS&reg; Full Handicap Record</h3>
<p>Home Club: {CLUB}</p>
<p>CDH Lifetime ID: 1234567</p>
<p>Low Handicap Index: 10.1</p>
<p>Current Handicap Index: 12.3</p>
<table id="hcaprecord">
  <tr><th>Date Played</th><th>Course / Tee</th><th>HI</th><th>Adj Gross</th><th>PCC</th>
      <th>Adj</th><th>Score Differential</th></tr>
  <tr><td>15/11/2026</td><td>Example (White) CR: 70.1 SR: 125</td><td>12.4</td>
      <td>88</td><td>0</td><td></td><td>15.2</td></tr>
  <tr><td>01/11/2026</td><td>Example (Yellow) CR: 69.0 SR: 120</td><td>12.2</td>
      <td>90</td><td>1</td><td></td><td>18.0</td></tr>
</table>
<script>
  var userID = '1-2';
  var properties = {{ id: userID, name: '{MEMBER}', user_level: '1', membertype: 'Full', }};
</script>
</body></html>"""

# The real round-history table does not close its <tr> elements. Keep that here:
# it is the regression this fixture exists for.
ROUND_HISTORY = """<!doctype html><html><head><title>Round History</title></head><body>
<table id="resultstable">
  <tr><th>Competition</th><th>Date</th><th>Course</th><th>Gross</th><th>Nett</th><th>Sford</th></tr>
  <tr class="odd"><td><a href="competition.php?compid=11">Spring Medal</a>
      <span title="Handicaping Round">H</span></td>
      <td>Sunday 3rd May 2026</td>
      <td>Example Golf Course <i title="White Tees were used"></i></td>
      <td><a href="viewround.php?roundid=99">82</a></td><td>70</td><td>34</td>
  <tr><td><a href="competition.php?compid=12">Club Stableford</a></td>
      <td>Saturday 2nd May 2026</td>
      <td>Example Golf Course <i title="Yellow Tees were used"></i></td>
      <td>78 + 2 holes</td><td></td><td>28</td>
</table>
</body></html>"""

UPCOMING = """<!doctype html><html><head><title>Upcoming Competitions</title></head><body>
<table>
  <tr><td class="comp-name-td">
        <div class="comp-name"><a href="/competition2.php?tab=details&amp;compid=2349">
          Christmas Mixed</a></div>
        <div class="comp-date">Sunday 6th December</div>
        <div class="comp-signup-time-info">Signup Closes at 11:59 pm on 05/12/2026</div>
      </td><td>Competition Fee: £3.50</td><td>Online Signup</td><td></td></tr>
  <tr><td class="comp-name-td">
        <div class="comp-name"><a href="/competition2.php?compid=2755">Winter Stableford</a></div>
        <div class="comp-date">Saturday 5th December</div>
      </td><td>Competition Fee: £4.00</td><td>Entered</td><td></td></tr>
  <tr><td class="comp-name-td">
        <div class="comp-name"><a href="/competition2.php?compid=3579">New Year Stableford</a></div>
        <div class="comp-date">Saturday 19th December</div>
        <div class="comp-signup-time-info">Signup Opens at 8:00 pm on 05/12/2026</div>
      </td><td>Competition Fee: £4.00</td><td>Signup Not Yet Open</td><td></td></tr>
</table>
</body></html>"""

TEE_SHEET = """<!doctype html><html><head><title>Member's Teetime Booking</title></head><body>
<input type="text" name="date" value="02-12-2026">
<table id="member_teetimes">
  <tr><th>Time</th><th></th><th></th></tr>
  <tr><th>07:00</th><td class="row-content"><div class="slot-content"></div></td>
      <td class="slot-actions"></td></tr>
  <tr><th>08:44</th><td class="row-content"><div class="slot-content">
        Spring Stableford Competition in Progress</div></td><td class="slot-actions"></td></tr>
  <tr><th>12:28</th><td class="row-content"><div class="slot-content">4 slots available</div></td>
      <td class="slot-actions"><a href="?date=02-12-2026&amp;book=12:28:00">Book</a></td></tr>
  <tr><th>12:36</th><td class="row-content"><div class="slot-content">
        <span class="player-name"><span>RESERVED RESERVED</span></span>
        <span class="player-name"><span>Anonymous</span></span></div></td>
      <td class="slot-actions"></td></tr>
  <tr><th>12:44</th><td class="row-content"><div class="slot-content">
        <span class="player-name"><span>A Player</span></span>
        <span class="player-name"><span>Anonymous</span></span></div></td>
      <td class="slot-actions"></td></tr>
  <tr><th>13:00</th><td class="row-content"><div class="slot-content">
        <span class="player-name"><span>Alex Golfer</span></span>
        <span class="player-name"><span>Sam Partner</span></span></div></td>
      <td class="slot-actions"></td></tr>
</table>
<script>var properties = { name: 'Alex Golfer', membertype: 'Full' };</script>
</body></html>"""


def _scorecard() -> str:
    """An 18-hole card with one no-return, composed rather than typed."""
    pars = [4, 4, 3, 4, 5, 4, 3, 4, 4, 3, 4, 4, 4, 3, 4, 3, 4, 5]
    yards = [
        341, 264, 172, 287, 453, 369, 217, 274, 390,
        145, 435, 348, 284, 179, 378, 125, 319, 412,
    ]
    sis = [7, 17, 5, 9, 15, 1, 13, 3, 11, 16, 2, 8, 14, 12, 6, 18, 4, 10]
    scores = [5, 4, 4, 4, 5, 4, 4, 4, "NR", 3, 5, 4, 4, 3, 4, 3, 4, 5]
    points = [1, 2, 1, 2, 2, 3, 1, 3, 0, 2, 2, 2, 2, 2, 2, 2, 2, 2]
    holes = [str(i) for i in range(1, 10)] + ["OUT"] + [
        str(i) for i in range(10, 19)
    ] + ["IN", "TOTAL"]

    def line(label: str, values: list[object]) -> str:
        cells = "".join(f"<td>{value}</td>" for value in values)
        return f"<tr><td>{label}</td>{cells}</tr>"

    return (
        "<table class='table table-striped'>"
        "<tr><td>Alex Golfer (12) (95% allowance) : Winter Stableford "
        "Sunday 29th November 2026</td><td>Example Golf Course - White Tees</td></tr>"
        + line("Hole", holes)
        + line("Yards", yards[:9] + [2767] + yards[9:] + [2625, 5392])
        + line("SI", sis[:9] + ["OUT"] + sis[9:] + ["IN", "TOTAL"])
        + line("Par", pars[:9] + [35] + pars[9:] + [34, 69])
        + line("Score", scores[:9] + ["NR"] + scores[9:] + [35, "NR"])
        + line("Stableford", points[:9] + [15] + points[9:] + [18, 33])
        + "</table><p>Result: 33 Points</p>"
        + f"<script>var properties = {{ name: '{MEMBER}', membertype: 'Full' }};</script>"
    )


ROUND_DETAIL = (
    "<!doctype html><html><head>"
    "<title>33 Points scored by Alex Golfer (Winter Stableford)</title>"
    f"</head><body>{_scorecard()}</body></html>"
)

COMPETITION_DETAIL = f"""<!doctype html><html><head>
<title>Winter League Matchday 5 - Competition Details</title></head><body>
<div class="comp-details">Winter League Matchday 5 Sunday 13th December
  Example Golf Course , Tees - White (Men), Red (Ladies) Fourball Better Ball</div>
<div class="comp-fees-list">£4.00 Per Member (Required On Entry)</div>
<div class="comp-signup-box">You are entered into the competition
  Team members: Alex Golfer &amp; Jo Partner Additional team: Sam Partner &amp; Chris Rival
  Playing at 9:32 Withdraw</div>
<p>Current Entries: 24</p>
<script>var properties = {{ name: '{MEMBER}', membertype: 'Full' }};</script>
</body></html>"""

COMPETITION_DETAIL_OPEN = """<!doctype html><html><head>
<title>Christmas Mixed - Competition Details</title></head><body>
<div class="comp-details">Christmas Mixed Sunday 6th December
  Example Golf Course , Tees - Green (Men), Red (Ladies) Greensomes</div>
<div class="comp-fees-list">£3.50 Per Member (Required On Entry)</div>
<div class="comp-signup-box">Online Signup Signup Closes at 11:59 pm on 05/12/2026</div>
</body></html>"""

COMPETITION_RESULTS = f"""<!doctype html><html><head>
<title>Winter Stableford</title></head><body>
<h3>Sunday 29th November 2026, White Tees, Example Golf Course</h3>
<table class="table table-striped">
  <tr><td>Results</td><td>Points</td></tr>
  <tr><td>1st</td><td>Sam Partner (8)</td><td>38</td></tr>
  <tr><td>2nd</td><td>Alex Golfer (12)</td><td>35</td></tr>
  <tr><td>3rd</td><td>Jo Partner (14)</td><td>34</td></tr>
</table>
<script>var properties = {{ name: '{MEMBER}', membertype: 'Full' }};</script>
</body></html>"""

COURSE_STATUS = """<!doctype html><html><head><title>Course_status</title></head><body>
<div class="courseStatus"><h3>Course Status</h3><div class="statuses">
  <div class="status status-open"><p>- COURSE OPEN.
    - CASUAL GOLF RULES Preferred Lies 6ins in the fairways.
    - Winter Wheels required on Electric Trolleys.
    <span class="updated">Updated: <span class="date">2nd Dec 2026</span></span></p></div>
</div></div>
</body></html>"""

NEWS = """<!doctype html><html><head><title>Example Golf Club News</title></head><body>
<div class="media-body">
  <h4 class="media-heading">Christmas Party</h4>
  <p class="news-date"><span class="news-date-inner">Monday <span class="news-date-day">16</span>
    <span class="news-date-nth">th</span> <span class="news-date-month">November</span>
    <span class="news-date-year">2026</span></span></p>
  <p class="news-summary"> Join us for a festive evening.
    <br/><a class="read-more" href="news.php?newsitem=46">Read More...</a></p>
</div>
<div class="media-body">
  <h4 class="media-heading">New Year</h4>
  <p class="news-date"><span class="news-date-inner">Thursday <span class="news-date-day">22</span>
    <span class="news-date-nth">nd</span> <span class="news-date-month">October</span>
    <span class="news-date-year">2026</span></span></p>
  <p class="news-summary"> See in the New Year.
    <br/><a class="read-more" href="news.php?newsitem=45">Read More...</a></p>
</div>
</body></html>"""

DIARY = """<!doctype html><html><head><title>Diary December</title></head><body>
<table id="diaryTable" class="table diary">
  <tr><td colspan="7">December January February</td></tr>
  <tr><td rowspan="3">Tuesday 1st</td><td></td><td></td>
      <td colspan="2"><a href="events.php?event=300">Club Night</a></td></tr>
  <tr><td>09:00 - 17:00</td><td></td>
      <td colspan="2"><a href="events.php?event=301">Pro Shop</a></td></tr>
  <tr><td>12:00 - 18:00</td><td></td>
      <td colspan="2"><a href="events.php?event=302">Lunch</a></td></tr>
  <tr><td rowspan="1">Saturday 5th</td><td>08:04 - 12:44</td><td></td>
      <td colspan="2"><a href="/competition2.php?compid=2755">Winter Stableford</a></td></tr>
</table>
</body></html>"""
