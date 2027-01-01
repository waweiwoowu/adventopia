# Brief: adventopia, a little utopia filled with adventures

What the first piece was to be, before it was built. What the bot does today is in the
[README](../README.md) and on the [pages about its features](README.md).

## Problem

You and your friends want ideas for Taipei and New Taipei: a random MRT station, a 郊山, or a loose half-day plan.

## First piece

A Telegram bot in Docker that draws a station:

- **One tap** shows the station, its line and one to three places within 15 minutes on foot, with Google Maps links.
  🌙 marks night markets.
- **Buttons:** 再抽一站, 換別的景點, and 附近吃什麼, which opens Google Maps there.
- **Only stations worth a trip:** about 90 of 155 have two good places, or a great one.
- **繁體中文 or English,** each person's setting; at first, their Telegram's. The Chinese name always shows.
- **For you and friends you let in,** in private chats and your group.

## Done when

- You have drawn ten stations in your group, on staging, and would go to most of them.
- 1,000 test draws never repeat a chat's last 20 stations, and show no place marked closed.
- A stranger gets only their own id, and where the code is.
- It still draws after a restart, and without its data sources.

## Not now

- A vote in the group, typed wishes.

## Never

What the bot never does holds for every piece, so it's in [`AGENTS.md`](../AGENTS.md#never).

## Unknown

None left. Tested on 2026-12-25: official sights are good, OpenStreetMap's shops and stages are not. Straight lines
mislead: 87 m was a 33-minute walk.

## Decided for you

- A public repo, with GitHub's free checks.
- Python, python-telegram-bot, SQLite, one container.
- A script writes the places into the repo: sights from the national tourism database (data.gov.tw 7777); stations, and
  sights with a Wikidata entry, from OpenStreetMap. Each keeps its licence and credit. A route planner (OSRM) measures
  the walks.
- I check the 289 places once: doubles, a cemetery, 172 missing English names.
- Buses need no account (tcgbusfs.blob.core.windows.net).
