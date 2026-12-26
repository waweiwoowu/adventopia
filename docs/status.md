# Status

**Runs now:** three pieces of [the brief](brief.md). The bot draws one of about 90 stations, with 235 places, one of 26
hikes, with a map of the way, or half a day out, which is sometimes a hike, in private chats and groups, and never again
what a chat says isn't for it. `scripts/prove.py` proves it against stand-ins for Telegram, the weather office, the
city's and the national park's notices, and Google. Production is always on, and staging has a test bot. On the first of
every month, GitHub makes the data again, and opens a pull request if that changes something.

**Next:**

- **Frozen food isn't a meal:** Google calls 阿琴水餃 a restaurant, but its name says that it sells frozen dumplings.
- **Later, opening hours:** Google's key is off, on staging too, so 半日遊 says that nobody checked them. Production needs a
  key with a billing account, since the demo key is only for tests.
