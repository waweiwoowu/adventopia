# Brief: adventopia, a little utopia filled with adventures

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

## Second piece

`/hike` draws a 郊山 in Taipei or New Taipei, for the first of three days that will do:

- **38 hikes,** made of 63 of Taipei's 154 trails (data.gov.tw 145689) and 16 of New Taipei's (in 7777), and one on a
  ridge trail without a number. Each goes from one metro station or bus stop to another.
- **When:** the chance of rain, and the latest start to be down half an hour before sunset. No hike in thunder or under
  a heavy rain warning, or if nobody knows.
- **How:** the ride there and back, the points on the way, length, climb and time, and a map of the route: a picture
  in the message, and a link.
- **Whether it's open:** nobody checked. It says so, with a link to Taipei's notices, to the national park's for the
  five hikes that are partly in Yangmingshan, to the scenic area's for 觀音山, and to New Taipei's list of closed
  trails. It doesn't draw a hike that a notice named in the last two weeks, or that the list calls closed. The scenic
  area's count only if they say that something is closed, since most are about festivals.

## Third piece

`/trip` draws half a day out, 半日遊: one or two places at a station and something to eat, in loose order.

- **It names only what won't wait:** when a place closes or opens, and the sunset. No timetable.
- **Open for at least an hour** of the five from when you can be there, by Google Maps. After 17:00 it's for tomorrow.
- **A night market is the meal.** Otherwise it's one of the restaurants near the last place.
- **One in four is a hike** of up to three hours, if one is dry and light then, with something to eat where it ends.
- **The last bus home:** the timetable says when it leaves its first stop. The meal is before that.
- **Without a key, or if Google is silent,** it still draws, and says that nobody checked the hours.

## Fourth piece

`/mrt` is for when you know the station: choose a line, then a station, all in one message.

- **Or type it:** its name in Chinese or English, its number, or a part of the name. In a private chat that is all, and
  in a group it comes after `/mrt` or as a reply to the bot. If it isn't clear which station it is, the bot asks.
- **The same message as from `/draw`,** with two more buttons: 🧭 half a day and ⛰️ a hike.
- **Every station has both:** 88 of the 155 have half a day of their own, and 37 a hike. The others give the nearest,
  and say how many stops and changes it is.
- **Nearest** counts the stops, the changes and the bus up the hill. 再遠一點 gives the next nearest.
- **The same rules for weather, daylight and notices.** If a nearer one is out, it says which and why.

## Fifth piece

📅 排日期 is under every idea, for when you meet friends on another day.

- **It asks:** today, or tomorrow if it's too late, or another day. For that it shows a calendar of nearly half a year.
- **The same idea on that day:** the same station, hike or half day, with that day's sunset.
- **If it won't do then,** it says why, and the calendar is still there, with another idea for that day below it.
- **A hike for a later day comes without a forecast,** which reaches about three days ahead. It says so. Closed trails
  and daylight count on every day.
- **Google knows the hours of seven days.** For a later half day, nobody checked them.
- **Nobody is reminded,** since the bot never writes first.

## Sixth piece

`/plans` shows what a chat has planned, by day. Tap a plan to see it with the newest forecast, to change it or to cancel
it.

- **An idea is planned once you choose a day for it.** From then on, its message has only two buttons that do something
  with the plan, ✏️ 改計畫 and ❌ 取消計畫, links such as the route, and 📌 看所有計畫, which goes back to the list.
- **✏️ 改計畫 looks for something else,** with the buttons of 🎲, ⛰️ and 🧭, for the same day. The plan changes only with
  ✅, or with another day from the calendar. So looking around never loses a plan.
- **❌ 取消計畫 can be undone** on the same message.
- **If a plan won't do any more,** such as in thunder, it says why, with the calendar and another idea for that day.
- **On one day, a hike or a station is planned once.** On two days, it's two plans.
- **They are the chat's:** in a group, everyone sees, changes and cancels them. In your private chat, you see only yours.
- **Once the day is over,** the plan waits 30 days for somebody to say whether you went.

## Seventh piece

🏁 去過了 is under a plan from its day on. Tap it, and whenever that hike or station comes up again, the bot says when
you were there.

- **On the day or later:** `/plans` keeps a plan whose day is over, and asks 去了嗎？ The answers are 🏁 去過了, ❌ 沒去
  and 📅 改天再去. If nobody says for 30 days, the plan is gone.
- **It only tells.** Chance draws the place as often as before.
- **The same place** is the same hike or the same station: after half a day at 淡水, the station 淡水 says so too.
- **It's the chat's, like the plans:** in a group, one of you says it for all. The bot doesn't keep who.
- **🏁 can be undone** on the same message.

## Eighth piece

`/whitelist` lets your friends in. Only you have it, as the owner whose id is in the env file.

- **By their Telegram id:** a friend presses START, gets their id with a button that copies it, and sends it to you on
  LINE. You send `/whitelist` and the id, and the bot tells them that they're in.
- **On their own:** each friend has their own plans, history and language.
- **A group comes in when you use the bot there,** and then everyone in it can use it. Friends can't let in others.
- **Google's free questions are yours.** You let a friend use them with a tap on their name. Until then, their half days
  come with hours that nobody checked.
- **Strangers** learn their own id and where the code is, since anybody can run a bot of their own.

## Ninth piece

💬 傳到 LINE is under a plan, since that's where you talk with friends.

- **You choose who gets it:** on your phone, it opens LINE with the plan as a message. The bot sends nothing there.
- **In the message:** the hike or station, the date, how long and how to get there, or the places. It's plain text, so
  friends need no Telegram.
- **True on any day:** it says 1/2（六）, never 明天, and no forecast or closing time. It asks to look again before going.
- **Only on phones,** since LINE on a computer can't open such a link.

## Tenth piece

`/badges` shows what a chat has done, from what 🏁 has kept.

- **Four kinds:** hikes, metres climbed, stations, and lines of the metro. Each shows how far you are, its badges, and
  the next one.
- **Told at once:** when 🏁 earns a badge, the bot says which. It never writes by itself about one.
- **Climbs add up** to the height of Taipei 101, 七星山, 玉山 and Mount Everest. Going again counts for these, but not as
  another hike or station.
- **Nothing new is remembered:** it's counted each time, so ↩️ takes a badge back.
- **A group has its own,** as it has its own plans.

## Done when

- You have drawn ten stations in your group, on staging, and would go to most of them.
- 1,000 test draws never repeat a chat's last 20 stations, and show no place marked closed.
- From each of the 155 stations, the buttons give a hike and half a day.
- You have planned a day out with friends on staging, for a day that isn't today, and changed one in `/plans`.
- A stranger gets only their own id, and where the code is.
- You have asked a friend along on LINE, with a plan from the bot.
- You have tapped 🏁 after a day out, and got your first badge.
- You have let a friend in, and they have drawn something on their own.
- It still draws after a restart, and without its data sources.

## Not now

- A vote in the group, typed wishes.
- A friend system: who your friends are, and whom you went with. In a group, you already share your plans. The command
  `/friends` is free for it.
- A button for "never again". 不適合我們 was one for two days: drawing again is enough for whoever is open to anything.

## Never

- Send you up a hill in heavy rain, or too late to be down before dark. If no forecast reaches the day yet, it says so.
- Show a place as open when nobody checked. It says so.
- Write first, except to tell a friend that you have let them in.
- Tell strangers more than their own id and where the code is.
- Keep where you are. It remembers only a chat's ideas and plans, where it has been if somebody says so, a person's
  language, and the ids of those you let in.
- Cost money: it stops at Google's free amount, 1,000 questions a month.
- Put a key or a friend's id in the repo.

## Unknown

None left. Tested on 2026-12-25: official sights are good, OpenStreetMap's shops and stages are not. Straight lines
mislead: 87 m was a 33-minute walk.

## Decided for you

- A public repo, with GitHub's free checks.
- Python, python-telegram-bot, SQLite, one container.
- A script writes the places into the repo: sights from the national tourism database (data.gov.tw 7777); stations, and
  sights with a Wikidata entry, from OpenStreetMap. Each keeps its licence and credit. A route planner (OSRM) measures
  the walks. Another script does the same for the hikes.
- I check the 289 places once: doubles, a cemetery, 172 missing English names.
- Buses need no account (tcgbusfs.blob.core.windows.net).
