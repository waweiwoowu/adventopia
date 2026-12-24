# Random Taiwalk 隨機台步

A Telegram bot for when you want to go out and don't know where. It draws a metro station in Taipei or New Taipei, and
shows one to three places within 15 minutes on foot.

```
🚇 龍山寺
🔵 板南線 BL10

艋舺龍山寺 · 走路約 4 分鐘
剝皮寮歷史街區 · 走路約 6 分鐘
🌙 華西街觀光夜市 · 走路約 6 分鐘

營業時間沒有查，出發前請看 Google 地圖。

[ 🎲 再抽一站 ]  [ 🔄 換別的景點 ]
[         🍜 附近吃什麼         ]
```

- **Only stations worth a trip:** 89 of the 155, each with two good places or a great one.
- **No repeats:** a chat doesn't get any of its last 20 stations again.
- **繁體中文 or English,** for each person: `/lang` changes it. The names link to Google Maps.
- **Private:** it answers only the people and groups on its list, and never writes first. It remembers each chat's last
  stations and each person's language, and nothing else.
- **Honest:** nobody checked the opening hours, and every draw says so.

## Run your own

You need Docker, and a token, which [@BotFather](https://t.me/BotFather) gives you when you send it `/newbot`.

1. Copy `.env.production.example` to `.env.production`, and put the token in it.
2. Start the bot: `docker compose up -d --build --wait --wait-timeout 90`
3. Send it `/draw`. It doesn't answer yet, but its log says which chat wrote: `docker compose logs`
4. Put that id in `.env.production`, start the bot again as in step 2, and send `/draw`.

In a group, send `/draw@its_name`, as Telegram's menu of commands does. Without the name, Telegram gives it to the bot
only if that was the last bot to write there.

It needs nothing but Telegram: the places are in the image. It comes back by itself after a crash, and after a reboot
once Docker runs. To update it, `git pull` and start it again as in step 2.

To rehearse a change first, give a test bot's token to `.env.staging`, and start `docker-compose.staging.yml`. Its first
lines have the commands.

## Check it

```
uv sync
uv run --no-sync python scripts/prove.py
```

This builds the image and starts it on a network with no way out, next to a stand-in for Telegram that writes and taps
as people would. It checks 1,000 draws, a restart halfway, and that strangers get no answer, in about 15 seconds. The
first run takes longer, since it downloads what the image is made of.

The other checks are `ruff check .`, `ruff format --check .`, `mypy` and `pytest`, each after `uv run --no-sync`.

## Update the places

```
uv run --no-sync python places/build.py --fresh
```

This takes two or three minutes, and needs Docker. It downloads the newest data, measures the walks, writes
`src/random_taiwalk/places.json`, and lists the sights that nobody has rated yet. Rate them in `places/review.csv`, which
opens in Excel, and run it again without `--fresh`. The top of [`places/build.py`](places/build.py) explains the columns.

## Data and licences

The code is under the [MIT licence](LICENSE).

The places, which are `places/review.csv` and `src/random_taiwalk/places.json`, are under the
[Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). They are made from:

- **Stations, some of the sights, and the map for the walks:** ©
  [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the Open Database License, from
  [Geofabrik](https://download.geofabrik.de/asia/taiwan.html)'s copy.
- **Most of the sights:** 交通部觀光署 2026 [觀光資訊資料庫](https://data.gov.tw/dataset/7777).
  此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。
  政府資料開放授權條款：https://data.gov.tw/license

[OSRM](https://project-osrm.org) measured the walks. Which places are worth it, and their English names, are this
project's own choice. It's a hobby, with no tie to the metro companies or the Tourism Administration.
