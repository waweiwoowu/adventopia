# adventopia

**A little utopia filled with adventures.**

A Telegram bot for when you want to go out and don't know where: tap once, and chance decides. Or choose a metro
station yourself, and get a hike or half a day there.

The name is *adventure* and *utopia*: a little world where any day off can become an adventure.

`/draw` gives a metro station in Taipei or New Taipei, with one to three places within 15 minutes on foot:

```
🚇 龍山寺
🔵 板南線 BL10

艋舺龍山寺 · 走路約 4 分鐘
剝皮寮歷史街區 · 走路約 6 分鐘
🌙 華西街觀光夜市 · 走路約 6 分鐘

營業時間沒有查，出發前請看 Google 地圖。

[ 🧭 半日遊 ]  [ ⛰️ 最近的山 ]
[ 🔄 換別的景點 ]  [ 🍜 附近吃什麼 ]
[ 🎲 再抽一站 ]  [ 🚇 選一站 ]
[ 📅 排日期 ]
```

`/hike` gives a hike in Taipei or New Taipei, with a map of the way, when to go and how to get there:

![A map of the hike over Battleship Rock: the way in red, with its stops in order, on paths and contour lines](src/adventopia/maps/junjianyan.jpg)

```
⛰️ 忠義山
從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。

📅 今天 12/25（五）
🕘 最晚 14:40 起登，天黑前下山（日落 17:11）
🌧 降雨機率 09–12 50% · 12–15 60% · 15–18 60%

去：🔴 忠義 R24
走：行天宮北投分宮 → 忠義山 → 楓丹白露登山口
回：🔴 關渡 R25
4.7 公里 · 爬升 210 公尺 · 約 2 小時，含休息

📋 步道是否開放沒有查，出發前請看大地處的公告（最近幾則沒提到這裡）。

[ 🎲 再抽一座山 ]  [ 🗺 看路線 ]
[ 🚇 怎麼去 ]  [ 📅 排日期 ]
```

## What it does

| Send | And you get | More |
|---|---|---|
| `/draw` | A station worth a trip, drawn by chance | [Stations](docs/features/stations.md) |
| `/mrt` | The station that you choose, with a hike and half a day there or nearby. Or just type its name | [Stations](docs/features/stations.md#mrt-you-choose) |
| `/hike` | A hike for the next dry day, with a map that also works without signal | [Hikes](docs/features/hikes.md) |
| `/trip` | Half a day out: one or two places and something to eat, without a timetable | [Half days](docs/features/half-days.md) |
| `/plans` | What this chat has planned. 📅 below any idea plans it, and 💬 asks friends along on LINE | [Plans](docs/features/plans.md) |
| `/badges` | What this chat has done, with badges on the way | [Badges](docs/features/plans.md#badges) |
| `/lang` | 繁體中文 or English, for each person. At first, it's the language of their Telegram | |

- **Not in heavy rain, and down before dark:** it reads the weather office's forecast before it sends you up a hill. If
  it can't read it, it draws no hike there.
- **Honest:** nobody checked the opening hours of a station's places, or whether a trail is open, and every draw says so.
- **Private:** it answers only its owner, and the friends and groups that the owner lets in. It keeps no names, and not
  where you are. [What it remembers](docs/features/whitelist.md#what-it-remembers) is a short list.
- **No repeats:** a chat doesn't get its last 20 stations again, nor its last 10 hikes while there are others.

## Run your own

You need Docker, and a token, which [@BotFather](https://t.me/BotFather) gives you when you send it `/newbot`.

1. Copy `.env.production.example` to `.env.production`, and put the token in it.
2. Start the bot: `docker compose up -d --build --wait --wait-timeout 90`
3. Press START in its chat. It tells you your Telegram id.
4. Put that id in `.env.production` as `OWNER_TELEGRAM_ID`, start the bot again as in step 2, and send `/draw`.

It's your bot now, and answers nobody else. It comes back by itself after a crash, and after a reboot once Docker runs.

- **To let friends in,** send it `/whitelist`: [who can use the bot](docs/features/whitelist.md).
- **Opening hours and restaurants** need a key for Google. All else works without one:
  [Google](docs/features/half-days.md#google-opening-hours-and-restaurants).
- **To update it,** rehearse a change with a test bot, or go back: [operations](docs/operations.md).

## Check it

```
uv sync
uv run --no-sync python scripts/prove.py
```

This builds the image and starts it on a network with no way out, next to a stand-in for Telegram, the weather and all
the other sources, which writes and taps as people would. It draws a thousand stations and hundreds of hikes and half
days, in fine weather, in storms and without a forecast, tries every button, and checks each answer, in about a minute.
The first run takes longer, since it downloads what the image is made of.

The other checks are in [`AGENTS.md`](AGENTS.md#commands), with what to know before you change the code. All the pages are
in [the docs](docs/README.md).

## Data and licences

The code is under the [MIT licence](LICENSE).

The places and the hikes, which are the `.csv` files in `places/` and the `.json` files in `src/adventopia/`, are under
the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). They are made from the map of the ©
[OpenStreetMap contributors](https://www.openstreetmap.org/copyright), and from the open data of Taiwan's Tourism
Administration, Taipei City and the Ministry of the Interior. The maps of the hikes are drawn from the same sources.
Each source, its licence and what the bot reads while it runs: [sources and licences](docs/data.md#sources-and-licences).

It's a hobby, with no tie to the metro companies, the cities or the Tourism Administration.
