# Status

**Runs now:** the bot draws [stations](features/stations.md), [hikes](features/hikes.md) and
[half days](features/half-days.md), in private chats and groups. It [plans them](features/plans.md) for a day, notes
where a chat has been, and gives badges. Its owner [lets friends in](features/whitelist.md). Production is always on, and
staging has a test bot. On the first of every month, GitHub [makes the data again](data.md#every-month-by-itself).

**Next:**

- **With friends:** let one in, plan a day out together and change it in `/plans`, ask one along on LINE, and tap 🏁 after
  it. Only people can try this, and nobody has noted yet that it went well.
- **A backup of the database:** there is none, so a lost volume takes the plans, the badges and the whitelist along.
- **Later, opening hours:** Google's key is off, on staging too, so 半日遊 says that nobody checked them. Production needs a
  key with a billing account, since the demo key is only for tests.
- **Later, 義學坑步道–尖凍山:** its note tells of building works beside 泰林路. They are to end in 2027, and then it goes.

**Not now:**

- A friend system: who your friends are, and whom you went with. In a group, you already share your plans. The command
  `/friends` is free for it.
- A button for "never again". 不適合我們 was one for two days: drawing again is enough for whoever is open to anything.
