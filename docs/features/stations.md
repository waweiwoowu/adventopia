# Stations: `/draw` and `/mrt`

How the bot draws a metro station, and how you choose one yourself.

## `/draw`: chance decides

You get a station with its line, and one to three places within 15 minutes on foot. Their names link to Google Maps, and
🌙 marks a night market. Below it are buttons:

- 🎲 再抽一站 draws another station, and 🔄 換別的景點 shows other places at this one.
- 🧭 and ⛰️ give [half a day](half-days.md) and [a hike](hikes.md) there, or the nearest.
- 🍜 附近吃什麼 opens Google Maps there.
- 📅 排日期 [plans it](plans.md) for a day.

**Chance draws only stations worth a trip:** about 90 of the 155 metro and light rail stations in Taipei and New Taipei,
each with two good places or a great one. Somebody rated each place for that, in
[`places/review.csv`](../data.md#rate-a-place).

**No repeats:** a chat doesn't get any of its last 20 stations again.

**Nobody checked the opening hours** of these places, and every draw says so.

## `/mrt`: you choose

First the line, then one of its stations. All 155 are there. You get the same message as from `/draw`.

**Or type the station:** `頂溪` by itself in a private chat, and in a group `/mrt 頂溪`, or `頂溪` as a reply to one of the
bot's messages. Dingxi, O04 and a part of a name, such as 北車, work too. If that fits several stations, it asks which,
and for a slip such as 丁溪 it offers similar names.

## A hike and half a day from every station

If the station has none of its own, 🧭 and ⛰️ give the nearest, and the way there. This is ⛰️ 最近的山 at 頂溪:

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

- **Nearest** counts the stops, the changes and the bus up the hill. 再遠一點 gives the next nearest, and after the
  farthest it begins again.
- **The same rules** for weather, daylight and notices hold as for `/hike`. If the bot leaves out a nearer hike, it says
  which and why.
