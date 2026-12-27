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
```

`/hike` gives a hike on Taipei's hills, with a map of the way, when to go and how to get there:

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
[ 🚇 怎麼去 ]
```

`/trip` gives half a day out: one or two places at a station and something to eat, without a timetable. It names only
what won't wait:

```
🧭 半日遊：雙連
🔴 淡水信義線 R12

📅 今天 12/26（六）

某某故居 · 走路約 6 分鐘 · 17:00 關門
某某公園 · 走路約 9 分鐘 · 日落 17:12 · 查不到營業時間
🍜 某某麵店 · 麵店

順序隨意，先關的排在前面。
營業時間與餐廳來自 Google Maps，出發前再看一次。

[ 🎲 再抽半日遊 ]  [ 🍜 附近吃什麼 ]
```

`/mrt` lets you choose the station: first the line, then one of its stations. You get the same message as from `/draw`,
and its 🧭 and ⛰️ give half a day and a hike there. If the station has none of its own, you get the nearest, and the way
there. This is ⛰️ 最近的山 at 頂溪:

```
⛰️ 仙跡岩
大石上的凹痕，傳說是呂洞賓的腳印。

📅 今天 12/27（日）
🕘 最晚 15:10 起登，天黑前下山（日落 17:12）
🌧 降雨機率 12–15 20% · 15–18 10%

去：🟠 頂溪 O04 → 🟢 景美 G05（5 站，轉乘 1 次）
走：景興路登山口 → 仙跡岩
回：🟤 萬芳醫院 BR04
3.5 公里 · 爬升 140 公尺 · 約 1 小時 30 分，含休息

📋 步道是否開放沒有查，出發前請看大地處的公告（最近幾則沒提到這裡）。

[ ⛰️ 再遠一點 ]  [ 🗺 看路線 ]
[ 🚇 怎麼去 ]
```

Or type the station: `頂溪` by itself in a private chat, and in a group `/mrt 頂溪`, or `頂溪` as a reply to one of the
bot's messages. Dingxi, O04 and a part of a name, such as 北車, work too. If that fits several stations, it asks which,
and for a slip such as 丁溪 it offers similar names.

- **Chance draws only stations worth a trip:** about 90 of the 155, each with two good places or a great one. With
  `/mrt` you can choose any of the 155.
- **26 hikes,** made of 61 of the city's 154 trails. Each begins and ends at a metro station, or at a stop of a bus that
  runs all day, every day.
- **A map in the message:** the way, its stops in order, the other paths, and a line for every 20 metres up. It's a
  picture, so your phone still has it on a hill without signal, once you have opened it.
- **Not in heavy rain, and down before dark:** it draws a hike for today, tomorrow or the day after. It keeps out of
  thunder and heavy rain warnings, out of likely rain if it can, and has you down half an hour before sunset. If it
  can't read the forecast, it draws none.
- **Half a day, with places that are open:** each is open for at least an hour of the five from when you can be there,
  by Google Maps. Parks are for daylight, and a night market is the meal. After five in the afternoon it's for tomorrow.
  Without a key for Google it still draws, and says that nobody checked the hours.
- **Sometimes with a hike:** one half day in four is a hike of up to three hours, if one is dry and light then, with
  something to eat where it ends.
- **The last bus home:** for a hike that ends at a bus stop, it says when the last bus leaves its first stop, on the day
  of the week when that's earliest. It comes by the hike's stop later than that.
- **A hike and half a day from every station:** 25 have a hike of their own, and 88 half a day. From the others it takes
  the nearest, by the stops, the changes and the bus up the hill, and 再遠一點 gives the next nearest. The rules for
  weather and daylight are the same. If it leaves out a nearer one, it says which and why.
- **No repeats:** a draw doesn't give a chat any of its last 20 stations again, nor any of its last 10 hikes.
- **繁體中文 or English,** for each person: `/lang` changes it. The names link to Google Maps.
- **Private:** it answers only the people and groups on its list, and never writes first. It remembers each chat's last
  stations and hikes, and each person's language, and nothing else. Google gets only the names and points of the places,
  and the points where hikes end.
- **Honest:** nobody checked the opening hours of a station's places, or whether a trail is open, and every draw says so. It leaves out the
  hikes that a notice of the city named in the last two weeks. Five hikes are partly in Yangmingshan National Park, and
  for them the park's notices count too.

## Run your own

You need Docker, and a token, which [@BotFather](https://t.me/BotFather) gives you when you send it `/newbot`.

1. Copy `.env.production.example` to `.env.production`, and put the token in it.
2. Start the bot: `docker compose up -d --build --wait --wait-timeout 90`
3. Send it `/draw`. It doesn't answer yet, but its log says which chat wrote: `docker compose logs`
4. Put that id in `.env.production`, start the bot again as in step 2, and send `/draw`.

In a group, send `/draw@its_name`, as Telegram's menu of commands does. Without the name, Telegram gives it to the bot
only if that was the last bot to write there. Leave the bot's privacy mode on, as BotFather sets it: Telegram then gives
it only the commands and the replies to it, and not what people say to each other.

For the opening hours and restaurants of half days, give it a key for Google's Places API (New) as
`GOOGLE_MAPS_API_KEY`. The [Maps Demo Key](https://developers.google.com/maps/demo-key) is free, needs no billing
account and answers 100 questions a day, but Google allows it only for tests, so only in `.env.staging`. For production
Google wants a key with a billing account. A half day takes three or four questions, and the bot stops at 1,000 a month,
which are free. That holds if nothing else uses the same billing account.

Stations need nothing but Telegram, since the places are in the image. For a hike it also reads the weather office's
forecast, and the notices of the city and the national park, which are public and need no key. It comes back by itself
after a crash, and after a reboot once Docker runs. To update it, `git pull` and start it again as in step 2.

To rehearse a change first, give a test bot's token to `.env.staging`, and start `docker-compose.staging.yml`. Its first
lines have the commands.

## Check it

```
uv sync
uv run --no-sync python scripts/prove.py
```

This builds the image and starts it on a network with no way out, next to a stand-in for Telegram, the weather office,
the city's and the park's notices, and Google, which writes and taps as people would. It checks 1,000 stations, 750 hikes
in fine weather and storms, a typhoon, no forecast, no answer from the park or from Google, 500 half days, Google's free
limit, every button of `/mrt`, each station by its names and numbers, the nearest hike and half day from each, buttons
that are gone, three restarts, and that strangers get no answer, in about 45 seconds. The first run takes longer, since
it downloads what the image is made of.

The other checks are `ruff check .`, `ruff format --check .`, `mypy` and `pytest`, each after `uv run --no-sync`.

## Update the places and the hikes

GitHub does it on the first of every month, with [`data.yml`](.github/workflows/data.yml). If a place closed, opened
again or is new, or a hike's bus or trail changed, it opens a pull request that says so. A hike whose bus or trail no
longer works is left out until it does again. New sights come with 0 stars, so they aren't shown until you rate them.

- To let it open pull requests: Settings > Actions > General > "Allow GitHub Actions to create and approve pull
  requests".
- To start it now: `gh workflow run data.yml`
- It waits while its last pull request is open. After 60 days without any change in the repo, GitHub stops it, and
  `gh workflow enable data.yml` starts it again.

To do it yourself, which you need after a change to one of the tables:

```
uv run --no-sync python places/build.py --fresh
uv run --no-sync python -m places.hikes
```

This takes three or four minutes, and needs Docker. The first command downloads the newest data, measures the walks,
writes `src/adventopia/places.json`, and lists the sights that nobody has rated yet. Rate them in
`places/review.csv`, which opens in Excel, and run it again without `--fresh`. The top of
[`places/build.py`](places/build.py) explains the columns.

The second measures the hikes in `places/hikes.csv` on the same map: how far, how steep, how long, and how often the
buses come. It writes `src/adventopia/hikes.json`, unless the map now calls a trail closed or hard to find, or a bus
no longer makes the ride. With `--fresh` it downloads the trails and the buses again too. The top of
[`places/hikes.py`](places/hikes.py) explains the columns. Last, [`places/maps.py`](places/maps.py) draws the pictures
in `src/adventopia/maps/` of the hikes that changed.

## Data and licences

The code is under the [MIT licence](LICENSE).

The pictures of the hikes, in `src/adventopia/maps/`, are made from OpenStreetMap and the Interior Ministry's terrain
model, and say so. Their letters are Google's and Adobe's
[Noto Sans TC](https://github.com/notofonts/noto-cjk), under the SIL Open Font License.

The places and the hikes, which are the `.csv` files in `places/` and the `.json` files in `src/adventopia/`, are
under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). They are made from:

- **Stations, some of the sights, and the map for the walks and hikes:** ©
  [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the Open Database License, from
  [Geofabrik](https://download.geofabrik.de/asia/taiwan.html)'s copy.
- **Most of the sights:** 交通部觀光署 2026 [觀光資訊資料庫](https://data.gov.tw/dataset/7777).
- **The city's trails:** 臺北市政府工務局大地工程處 2026 [臺北市列管登山步道](https://data.gov.tw/dataset/145689).
- **The buses:** 臺北市公共運輸處 2026 [路線、站牌與班表](https://data.gov.tw/dataset/129028).
- **The climbs:** 內政部地政司 2026 [全臺灣20公尺網格數值地形模型DTM資料](https://data.gov.tw/dataset/178729). Its part for
  Taipei is in `places/terrain.zip`, unchanged and under its own licence, the last one below.

While it runs, the bot also reads the forecast and the warnings of the 中央氣象署
([open data](https://opendata.cwa.gov.tw)), and the [notices](https://www.geo.gov.taipei/) of the 大地工程處. Of all these
government sources: 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，
得利用之。政府資料開放授權條款：https://data.gov.tw/license

For the five hikes in Yangmingshan National Park, it also reads the [notices](https://www.ymsnp.gov.tw/ch/titlelist/news)
of the 陽明山國家公園管理處. The park has no feed that works, so this is the list behind that page. Its
[open data statement](https://www.ymsnp.gov.tw/ch/sglarticle/government-open-data-statement) lets anyone use what is on
its site, free and without asking, if they name the source.

For half days it asks Google's
[Places API](https://developers.google.com/maps/documentation/places/web-service) for opening hours and restaurants. That
content is Google's: it goes into the message, with its name, and the bot keeps none of it.

[OSRM](https://project-osrm.org) measured the walks and hikes, and the bot's links open them in
[BRouter](https://brouter.de/brouter-web/). Which places are worth it, how the trails join into hikes, and the English
names are this project's own choice. It's a hobby, with no tie to the metro companies, the city or the Tourism
Administration.
