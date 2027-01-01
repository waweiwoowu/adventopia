# Plans and badges: 📅, `/plans`, 🏁 and `/badges`

How a chat plans an idea for a day, changes it, asks friends along, and notes that it went.

In a group, the plans and the badges are everyone's: each of you sees them, and can change and cancel them. In your
private chat, you see only yours. The bot reminds nobody of a plan.

## 📅 Plan an idea for a day

📅 排日期 is below every idea. It asks whether you go today, or tomorrow if it's too late, and has a calendar for any day of
nearly half a year. You get the same idea for that day, with its sunset, and it's planned:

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

If the idea won't do on that day, the bot says why, and the calendar is still there, with another idea for that day below
it. On one day, a hike or a station is planned once. On two days, it's two plans.

## ✏️ Change or cancel it

- **✏️ 改計畫** brings the buttons that look for something else, such as 🎲 再抽一座山, all for the same day. Nothing changes
  until you tap ✅ 忠義山改成這個 below something that you like better, or choose another day with 📅. ↩️ 不改了 leaves the
  plan as it is.
- **❌ 取消計畫** cancels it, and can be undone on the same message.

## 💬 Ask friends along on LINE

On a phone, 💬 傳到 LINE opens LINE with the plan as a message, and you choose who gets it. The bot sends nothing there. Your
friends need no Telegram:

```
⛰️ 忠義山
📅 1/2（六）

從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。
去：🔴 忠義 R24
4.7 公里 · 爬升 210 公尺 · 約 2 小時，含休息

出發前再看一次天氣，和步道有沒有封閉。

🚇 怎麼去 https://www.google.com/maps/dir/…
```

It's true on any day that somebody reads it: it has the date, never 明天, and no forecast or closing time. It's the plan as
it was then, so send it again if you change it. LINE on a computer can't open such a link.

## `/plans`: all of them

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

Tap one, and it comes again, with the newest forecast and the same buttons. If it won't do any more, such as in thunder,
the bot says why and offers another day or idea. The last list changes with the plans.

## 🏁 You went

From its day on, a plan also has 🏁 去過了. Once the day is over, the list asks 去了嗎？, and the plan has these buttons:

```
[ 🏁 去過了 ]  [ ❌ 沒去 ]
[ 📅 改天再去 ]
[ 📌 看所有計畫 ]
```

If nobody says for 30 days, the plan is gone. After 🏁, which can be undone on the same message, the bot says so whenever
that hike or station comes up again:

```
⛰️ 忠義山
🏁 去過了，上次是 2027/1/2
從行天宮上山，幾乎都在樹蔭下，山頂看觀音山和淡水河。
```

It only tells: chance draws the place as often as before. After half a day at 淡水, the station 淡水 says so too.

## `/badges`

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
but every walk and climb adds to the kilometres and metres. The climbs add up to the height of Taipei 101, 七星山, 玉山 and
Mount Everest. Undoing 🏁 takes it all back, since the bot counts anew each time.
