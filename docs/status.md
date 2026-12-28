# Status

**Runs now:** seven pieces of [the brief](brief.md). The bot draws one of about 90 stations, with 241 places, one of 38
hikes, with a map of the way, or half a day out, which is sometimes a hike, in private chats and groups. With `/mrt`, or
by typing its name, you choose one of all 155 stations, for a hike or half a day there or nearby. 📅 plans any of them
for another day, and `/plans` lists, changes and cancels them. 🏁 notes where a chat has been, and the bot says so when
that place comes up again. `scripts/prove.py` proves it against stand-ins for Telegram, the weather office, the pages of
both cities, the national park and the scenic area, and Google. Production is always on, and staging has a test bot. On
the first of every month, GitHub makes the data again, and opens a pull request if that changes something.

**Next:**

- **Achievements:** how many hikes and stations a chat has done, from what 🏁 has kept, with badges on the way.
- **Later, opening hours:** Google's key is off, on staging too, so 半日遊 says that nobody checked them. Production needs a
  key with a billing account, since the demo key is only for tests.
- **Later, 義學坑步道–尖凍山:** its note tells of building works beside 泰林路. They are to end in 2027, and then it goes.
