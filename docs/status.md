# Status

**Runs now:** four pieces of [the brief](brief.md). The bot draws one of about 90 stations, with 241 places, one of 26
hikes, with a map of the way, or half a day out, which is sometimes a hike, in private chats and groups. With `/mrt` you
choose one of all 155 stations, for a hike or half a day there or nearby. `scripts/prove.py` proves it against stand-ins
for Telegram, the weather office, the city's and the national park's notices, and Google. Production is always on, and
staging has a test bot. On the first of every month, GitHub makes the data again, and opens a pull request if that
changes something.

**Next:**

- **Type a station's name:** 台北車站 or 頂溪, by itself in a private chat, and after `/mrt` in a group.
- **Hikes in New Taipei,** so that more stations have their own. It needs a list of the trails, which I haven't found, the
  terrain, and the weather office's forecast F-D0047-069.
- **Later, opening hours:** Google's key is off, on staging too, so 半日遊 says that nobody checked them. Production needs a
  key with a billing account, since the demo key is only for tests.
