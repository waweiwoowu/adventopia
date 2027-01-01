# adventopia: what you must know before you change it

A Telegram bot that draws a metro station, a hike or half a day out in Taipei and New Taipei. People trust it with a walk
in the hills, and the repo is public. The parts and how they work together: [`docs/architecture.md`](docs/architecture.md).
All pages: [`docs/README.md`](docs/README.md).

## Commands

```
uv sync
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync mypy
uv run --no-sync pytest
uv run --no-sync python scripts/prove.py
```

`prove.py` needs Docker and takes about a minute. It builds the image and runs it, with no way out, against a stand-in for
Telegram and every source. GitHub runs all of these for each pull request.

Starting, staging and going back: [`docs/operations.md`](docs/operations.md). Making the data again:
[`docs/data.md`](docs/data.md#by-hand).

## Never

The bot never does any of this, whatever a new piece brings:

- Send you up a hill in heavy rain, or too late to be down before dark. If no forecast reaches the day yet, it says so.
- Show a place as open when nobody checked. It says so.
- Write first, except to tell a friend that you have let them in.
- Tell strangers more than their own id and where the code is.
- Keep where you are. It remembers only a chat's ideas and plans, where it has been if somebody says so, a person's
  language, and the ids of those you let in.
- Cost money: it stops at Google's free amount, 1,000 questions a month.

And never put a key, a token or anybody's id in the repo, not even in an example or a test.

## Traps

**Buttons and the database**

- A button carries all that the next tap needs, in at most 64 bytes, which is Telegram's limit. The format is in `plan.py`,
  and its patterns are in `bot.py`.
- Old messages keep their buttons for good, and the database keeps plans in the same format. So a changed format must still
  read the old one. A button that no pattern reads answers that 🚫 不適合我們 is gone, which is wrong for any other.
- A station is remembered by its first code, and a hike by its `id`, which is also the name of its picture. Changing one
  loses its plans and its 🏁.
- There are no migrations: `store.py` only makes the tables that are missing. Production has a database with plans in it.

**Texts**

- Every text is in `texts.py` in both languages, and a test compares the two.
- A message has at most 4,096 characters, and one under a picture 1,024. Tests try the longest.
- `prove.py` has its own copy of what the bot must say. After a changed text or button, change it there too.

**Weather and sources**

- What can't be read is `None`, and unknown counts as a no. Never let a failed source look like good weather.
- Use `TAIPEI` from `when.py` for every time, never the clock of the machine.

**Google**

- The dearest field that a request asks for sets its price, so a new one in `FIELDS` or `MORE` can cost money.
- Its terms don't let us keep what it says: it goes into the message and nowhere else.
- The Maps Demo Key is for staging only.

**Data**

- Never change `places.json` or `hikes.json` by hand. Change the table, run the scripts, and commit both with the pictures.
- After a change to how the pictures look, raise `DRAWN` in `places/maps.py`, or the old ones stay.
- A new source needs its credit in [`docs/data.md`](docs/data.md#sources-and-licences) and in the bot's own `/start`.

**The image**

- `.dockerignore` leaves out everything that it doesn't name. A new `COPY` in the `Dockerfile` needs its path there.
- uv has the same version in the `Dockerfile`, `ci.yml` and `data.yml`. Change them together.
