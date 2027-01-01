# Architecture

The parts of the bot, how a tap becomes an answer, and where the data is.

It's one process in one container. It asks Telegram for news, so it needs no open port. The stations, the places and the
hikes are files inside the package. What it remembers is in one SQLite file.

```
Telegram ⇄ bot.py ─┬─ draw, trip, when, metro, names, plan, badges    the rules
                   ├─ places.json, hikes.json, maps/                  the data, made by places/
                   ├─ store.py ── /data/adventopia.db                 what it remembers
                   ├─ outside.py ── forecasts, warnings, notices      public, no key
                   └─ google.py ── opening hours, restaurants         only with a key
```

## The parts

| In `src/adventopia/` | What it does |
|---|---|
| `__main__.py` | Reads the settings and starts the bot. Keeps the token and the key out of the log |
| `bot.py` | Every command and button, and who may use them. It puts the other parts together |
| `texts.py` | All that the bot says, in Chinese and English |
| `draw.py` | Which station and places, or which hike on which day |
| `when.py` | When a hike can be walked: weather and daylight |
| `trip.py` | Half a day out |
| `metro.py` | The metro as a network: what is nearest to a station |
| `names.py` | Which station somebody means by what they typed |
| `plan.py` | What a button carries: the idea, the day and the plan. Also the calendar |
| `badges.py` | What a chat has done, counted from the plans that came true |
| `store.py` | The database |
| `backup.py` | The database's nightly copy |
| `outside.py` | Reads the forecasts, the warnings, the notices and the list of closed trails |
| `google.py` | Asks Google, up to what is free |
| `places.py`, `hikes.py` | Read the data files |

`places/` makes the data, on a PC or once a month on GitHub, and isn't in the image: see [the data](data.md).
`scripts/prove.py` runs the finished image against a stand-in for everything outside.

## How a tap becomes an answer

1. `bot.py` lets through only the owner and the whitelist.
2. The button itself says what to do. It carries the idea, the day, and the plan that it changes, such as
   `h@20270102~12`. So the bot keeps no state for a message, and old buttons work after a restart.
3. For a hike, `outside.py` gives what is known now. It reads each source at most every ten minutes. What it can't read
   is unknown, and unknown counts as a no.
4. `draw.py` or `trip.py` finds the idea, and `texts.py` puts it into words.
5. `store.py` notes the draw or the plan. A plan is the same text that the button carried, with its day.

## Where things are kept

- **In the database:** what [the whitelist's page](features/whitelist.md#what-it-remembers) lists, and nothing else.
  Beside it are [its copies](operations.md#the-database) of the last nights.
- **In memory, until a restart:** the last answer of each source, and the ids of strangers who tried.
- **In `/tmp`:** the time of Telegram's last answer, for the health check.

The container can write nowhere else.
