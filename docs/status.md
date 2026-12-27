# Status

**Runs now:** four pieces of [the brief](brief.md). The bot draws one of about 90 stations, with 241 places, one of 35
hikes, with a map of the way, or half a day out, which is sometimes a hike, in private chats and groups. With `/mrt`, or
by typing its name, you choose one of all 155 stations, for a hike or half a day there or nearby. `scripts/prove.py`
proves it against stand-ins for Telegram, the weather office, the pages of both cities and the national park, and
Google. Production is always on, and staging has a test bot. On the first of every month, GitHub makes the data again,
and opens a pull request if that changes something.

**Next:**

- **觀音山,** by bus 785 or 橘20 from 蘆洲 to 凌雲寺. It needs New Taipei's timetables (`ntpcbus`, beside Taipei's
  `blobbus`), its trails (data.gov.tw 41653), and a way round a path that the map calls faint.
- **Later, opening hours:** Google's key is off, on staging too, so 半日遊 says that nobody checked them. Production needs a
  key with a billing account, since the demo key is only for tests.
