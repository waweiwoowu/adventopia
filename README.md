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
[ 📅 排日期 ]
```

📅 排日期 is for another day. It asks whether you go today, or tomorrow if it's too late, and has a calendar for any day
of nearly half a year. You get the same idea for that day, with its sunset, and it's planned:

```
⛰️ 忠義山
從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。

📅 1/2（六）
🕘 最晚 14:40 起登，天黑前下山（日落 17:15）
🌧 那天還太遠，我沒有預報，出發前一兩天請再看天氣。

[ 🗺 看路線 ]  [ 🚇 怎麼去 ]
[ ✏️ 改計畫 ]  [ ❌ 取消計畫 ]
[ 💬 傳到 LINE ]  [ 📌 看所有計畫 ]
```

✏️ 改計畫 brings the buttons that look for something else, such as 🎲 再抽一座山, all for the same day. Nothing changes
until you tap ✅ 忠義山改成這個 below something that you like better, or choose another day with 📅. ↩️ 不改了 leaves the
plan as it is. ❌ 取消計畫 cancels it, and can be undone.

💬 傳到 LINE is for asking friends along. On a phone it opens LINE with the plan as a message, and you choose who gets it.
Your friends need no Telegram:

```
⛰️ 忠義山
📅 1/2（六）

從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。
去：🔴 忠義 R24
4.7 公里 · 爬升 210 公尺 · 約 2 小時，含休息

出發前再看一次天氣，和步道有沒有封閉。

🚇 怎麼去 https://www.google.com/maps/dir/…
```

It's the plan as it was then. If you change it, send it again. LINE on a computer can't open such a link.

`/plans` or 📌 看所有計畫 lists what this chat has planned, by day:

```
📌 計畫

📅 明天 12/29（二）
🧭 半日遊：淡水

📅 1/2（六）
⛰️ 忠義山

點一個計畫，看最新的預報、改計畫、取消，或記下去過了。

[ 🧭 淡水 · 12/29 ]
[ ⛰️ 忠義山 · 1/2 ]
```

Tap one, and it comes again, with the newest forecast and the same buttons. The list then changes with the plans. In
a group, the plans are everyone's: each of you sees them, and can change and cancel them.

From its day on, a plan also has 🏁 去過了. Once the day is over, the list asks 去了嗎？, and the plan has these buttons:

```
[ 🏁 去過了 ]  [ ❌ 沒去 ]
[ 📅 改天再去 ]
[ 📌 看所有計畫 ]
```

After 🏁, which can be undone, the bot says so whenever that hike or station comes up again:

```
⛰️ 忠義山
🏁 去過了，上次是 2027/1/2
從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。
```

`/badges` shows what this chat has done so far, with its badges and the next one of each kind:

```
🏅 成就

⛰️ 38 座山爬過 6 座，走了 31.2 公里
🏅 第一座山 · 5 座山
下一個：10 座山，還差 4 座

🧗 一共爬升 1,540 公尺
🏅 台北 101 的高度 · 七星山的高度
下一個：玉山的高度，還差 2,412 公尺

🚇 155 站去過 12 站
🏅 第一站 · 5 站 · 10 站
下一個：25 站，還差 13 站

🗺 10 條線去過 5 條
🏅 5 條線
下一個：10 條線，還差 5 條
```

When 🏁 earns a badge, the bot says so at once, and a button names it: 🏅 新徽章：⛰️ 5 座山. A hike or station counts once,
but every walk and climb adds to the kilometres and metres. Undoing 🏁 takes it all back.

`/mrt` lets you choose the station: first the line, then one of its stations. You get the same message as from `/draw`,
and its 🧭 and ⛰️ give half a day and a hike there. If the station has none of its own, you get the nearest, and the way
there. This is ⛰️ 最近的山 at 頂溪:

```
⛰️ 烘爐地–南勢角山
先上小百岳南勢角山，再到求財出名的土地公廟烘爐地，視野開闊。

📅 今天 12/27（日）
🕘 最晚 13:30 起登，天黑前下山（日落 17:12）
🌧 降雨機率 12–15 20% · 15–18 10%

去：🟠 頂溪 O04 → 🟠 南勢角 O01（3 站）
走：光明頂 → 南勢角山 → 烘爐地南山福德宮
回：🟠 南勢角 O01
7.4 公里 · 爬升 340 公尺 · 約 3 小時 10 分，含休息

📋 步道是否開放沒有查，出發前請看新北市的步道封閉資訊（上面沒有這裡）。

[ ⛰️ 再遠一點 ]  [ 🗺 看路線 ]
[ 🚇 怎麼去 ]  [ 📅 排日期 ]
```

Or type the station: `頂溪` by itself in a private chat, and in a group `/mrt 頂溪`, or `頂溪` as a reply to one of the
bot's messages. Dingxi, O04 and a part of a name, such as 北車, work too. If that fits several stations, it asks which,
and for a slip such as 丁溪 it offers similar names.

- **Chance draws only stations worth a trip:** about 90 of the 155, each with two good places or a great one. With
  `/mrt` you can choose any of the 155.
- **38 hikes,** 26 in Taipei and twelve in New Taipei, made of 79 of the two cities' trails. Each begins and ends at a
  metro station, or at a stop with a bus all day, every day.
- **A map in the message:** the way, its stops in order, the other paths, and a line for every 20 metres up. It's a
  picture, so your phone still has it on a hill without signal, once you have opened it.
- **Not in heavy rain, and down before dark:** it draws a hike for today, tomorrow or the day after. It keeps out of
  thunder and heavy rain warnings, out of likely rain if it can, and has you down half an hour before sunset. If it
  can't read the forecast of one of the two cities, it draws none that goes there.
- **On a day that you choose, the same rules:** if the idea won't do then, the bot says why and shows the calendar
  again. The forecast reaches about three days ahead. A hike for a later day comes without one, and says so.
- **Half a day, with places that are open:** each is open for at least an hour of the five from when you can be there,
  by Google Maps. Parks are for daylight, and a night market is the meal. After five in the afternoon it's for tomorrow.
  Without a key for Google it still draws, and says that nobody checked the hours.
- **Sometimes with a hike:** one half day in four is a hike of up to three hours, if one is dry and light then, with
  something to eat where it ends.
- **The last bus home:** for a hike that ends at a bus stop, it says when the last bus leaves its first stop, on the day
  of the week when that's earliest. It comes by the hike's stop later than that.
- **A hike and half a day from every station:** 37 have a hike of their own, and 88 half a day. From the others it takes
  the nearest, by the stops, the changes and the bus up the hill, and 再遠一點 gives the next nearest. The rules for
  weather and daylight are the same. If it leaves out a nearer one, it says which and why.
- **No repeats:** a draw doesn't give a chat any of its last 20 stations again, nor any of its last 10 hikes.
- **繁體中文 or English,** for each person: `/lang` changes it. The names link to Google Maps.
- **Private:** it answers its owner, and the friends and groups that the owner lets in. Anybody else who presses START
  learns their own Telegram id and where this code is, and gets no other answer. It writes first only to tell a friend
  that they're in, and reminds nobody of a plan. It remembers each chat's last stations and hikes, its plans, until 30
  days after their day, those that you say came true, which of its own messages lists the plans, each person's language,
  and the ids of those whom the owner let in, and nothing else. It keeps no names, and not who planned or went. Google
  gets only the names and points of the places, and the points where hikes end. LINE gets a plan only when you send it.
- **Honest:** nobody checked the opening hours of a station's places, or whether a trail is open, and every draw says
  so. It leaves out the hikes that a notice of Taipei named in the last two weeks, and those that New Taipei's list
  calls closed. Five hikes are partly in Yangmingshan National Park, and for them the park's notices count too. So do
  the scenic area's for 觀音山, if they say that something is closed.

## Run your own

You need Docker, and a token, which [@BotFather](https://t.me/BotFather) gives you when you send it `/newbot`.

1. Copy `.env.production.example` to `.env.production`, and put the token in it.
2. Start the bot: `docker compose up -d --build --wait --wait-timeout 90`
3. Press START in its chat. It tells you your Telegram id.
4. Put that id in `.env.production` as `OWNER_TELEGRAM_ID`, start the bot again as in step 2, and send `/draw`.

It's your bot now, and answers nobody else. `/whitelist` in your chat with it shows whom you have let in, and how to
change that:

```
🔑 白名單

Ben · 123456789
👥 爬山團 · -1001234567890

[ ⬜ Ben ]
```

- **To let a friend in,** ask them to press START in the bot's chat and to send you the id that it tells them. Then send
  the bot `/whitelist 123456789`, and it tells them that they're in. `/whitelist remove 123456789` is the opposite. What
  they had planned stays, for when they come back.
- **A friend has plans of their own,** and their own last stations, hikes and language. Nobody sees another's.
- **A group is in once you have used the bot there,** and then everyone in it can use it. Friends can't let in others.
- **Your key for Google is yours:** only your half days ask it, until you tap a friend's name on that list. ⬜ then turns
  to ✅. The others' half days say that nobody checked the hours. In a group, it's whoever wrote or tapped that counts.

In a group, send `/draw@its_name`, as Telegram's menu of commands does. Without the name, Telegram gives it to the bot
only if that was the last bot to write there. Leave the bot's privacy mode on, as BotFather sets it: Telegram then gives
it only the commands and the replies to it, and not what people say to each other.

For the opening hours and restaurants of half days, give it a key for Google's Places API (New) as
`GOOGLE_MAPS_API_KEY`. The [Maps Demo Key](https://developers.google.com/maps/demo-key) is free, needs no billing
account and answers 100 questions a day, but Google allows it only for tests, so only in `.env.staging`. For production
Google wants a key with a billing account. A half day takes three or four questions, and the bot stops at 1,000 a month,
which are free. That holds if nothing else uses the same billing account.

Stations need nothing but Telegram, since the places are in the image. For a hike it also reads the weather office's
forecasts, the notices of Taipei, the national park and the scenic area around 觀音山, and New Taipei's list of closed
trails. They are public and need no key. It comes back by itself after a crash, and after a reboot once Docker runs. To
update it, `git pull` and start it again as in step 2.

To rehearse a change first, give a test bot's token to `.env.staging`, and start `docker-compose.staging.yml`. Its first
lines have the commands.

## Check it

```
uv sync
uv run --no-sync python scripts/prove.py
```

This builds the image and starts it on a network with no way out, next to a stand-in for Telegram, the weather office,
the pages of both cities, the park and the scenic area, and Google, which writes and taps as people would. It checks
1,000 stations, 750 hikes in fine weather and storms, a typhoon, no forecast for one city or for both, no answer from
the park, New Taipei or Google, 500 half days, Google's free limit, every button of `/mrt`, each station by its names
and numbers, the nearest hike and half day from each, plans for days up to 60 days ahead and for days that are over,
buttons that are gone, four restarts, the whitelist, and that strangers get only their id, in about a minute. The first
run takes longer, since it downloads what the image is made of.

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
buses come. It writes `src/adventopia/hikes.json`, unless the map or the tourism database now calls a trail closed, the
map calls it hard to find, or a bus no longer makes the ride. With `--fresh` it downloads the trails and the buses again
too. The top of [`places/hikes.py`](places/hikes.py) explains the columns. Last, [`places/maps.py`](places/maps.py)
draws the pictures in `src/adventopia/maps/` of the hikes that changed.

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
- **Most of the sights, and New Taipei's trails:** 交通部觀光署 2026
  [觀光資訊資料庫](https://data.gov.tw/dataset/7777).
- **Taipei's trails:** 臺北市政府工務局大地工程處 2026 [臺北市列管登山步道](https://data.gov.tw/dataset/145689).
- **The buses:** 臺北市公共運輸處 2026 路線、站牌與班表, of [Taipei](https://data.gov.tw/dataset/129028) and
  [New Taipei](https://data.gov.tw/dataset/129020).
- **The climbs:** 內政部地政司 2026 [全臺灣20公尺網格數值地形模型DTM資料](https://data.gov.tw/dataset/178729). Taipei's
  sheets are in `places/terrain.zip`, and those around New Taipei's hikes in `places/terrain-newtaipei.zip`, unchanged
  and under their own licence, the last one below.

While it runs, the bot also reads the forecasts and the warnings of the 中央氣象署
([open data](https://opendata.cwa.gov.tw)), and the [notices](https://www.geo.gov.taipei/) of the 大地工程處. Of all these
government sources: 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，
得利用之。政府資料開放授權條款：https://data.gov.tw/license

For the five hikes in Yangmingshan National Park, it also reads the [notices](https://www.ymsnp.gov.tw/ch/titlelist/news)
of the 陽明山國家公園管理處. The park has no feed that works, so this is the list behind that page. Its
[open data statement](https://www.ymsnp.gov.tw/ch/sglarticle/government-open-data-statement) lets anyone use what is on
its site, free and without asking, if they name the source.

For the hike on 觀音山, it also reads the
[notices](https://www.northguan-nsa.gov.tw/user/article.aspx?Lang=1&SNo=03000118) of the 交通部觀光署
北海岸及觀音山國家風景區管理處. Its
[open data statement](https://www.northguan-nsa.gov.tw/user/article.aspx?Lang=1&SNo=03006586) lets anyone do the same,
except with works that it marks.

For the hikes in New Taipei, it also reads the [list of closed trails](https://newtaipei.travel/zh-tw/news/detail/1480)
of the 新北市政府觀光旅遊局, whose [open data statement](https://newtaipei.travel/zh-tw/siteinformation/gwoia) lets anyone
do the same, except with photos, videos and quoted articles.

For half days it asks Google's
[Places API](https://developers.google.com/maps/documentation/places/web-service) for opening hours and restaurants. That
content is Google's: it goes into the message, with its name, and the bot keeps none of it.

[OSRM](https://project-osrm.org) measured the walks and hikes, and the bot's links open them in
[BRouter](https://brouter.de/brouter-web/). Which places are worth it, how the trails join into hikes, and the English
names are this project's own choice. It's a hobby, with no tie to the metro companies, the cities or the Tourism
Administration.
