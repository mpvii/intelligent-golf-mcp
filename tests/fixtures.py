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
</table>
</body></html>"""
