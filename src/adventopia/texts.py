"""What the bot says, in both languages, and the links to maps and notices."""

import math
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from html import escape, unescape
from itertools import groupby
from urllib.parse import quote, urlencode

from adventopia.badges import Badge, Tally
from adventopia.draw import HIKES_REMEMBERED, REMEMBERED, Outing
from adventopia.google import Restaurant
from adventopia.hikes import NEW_TAIPEI, TAIPEI_CITY, End, Hike, Hikes, Point, Stop
from adventopia.metro import Ride, Way
from adventopia.outside import CLOSURES, PARK_NOTICES, SCENIC_NOTICES, Notice
from adventopia.places import LINES, NIGHT_MARKET, Place, Places, Station, line_of
from adventopia.plan import WAITS
from adventopia.trip import Climb, Trip, Visit

CHINESE, ENGLISH = "zh", "en"

SAYS = {
    CHINESE: {
        "minutes": "走路約 {} 分鐘",
        "nothing": "走路 15 分鐘內沒有特別推薦的景點。",
        "unchecked": "營業時間沒有查，出發前請看 Google 地圖。",
        "again": "🎲 再抽一站",
        "others": "🔄 換別的景點",
        "food": "🍜 附近吃什麼",
        "choose": "🚇 選一站",
        "lines": "🚇 選一條線，或回覆站名，例如 頂溪：",
        "stations": "{line}\n選一站。⛰️ 是有山可爬的站，其他站我會找最近的山。",
        "other_lines": "⬅️ 其他路線",
        "which_station": "🚇 是哪一站？",
        "similar_station": "🚇 沒有這一站。你是說：",
        "no_station": "🚇 沒有這一站。可以打站名或編號，中文、英文都行，例如 頂溪、Dingxi、O04。",
        "trip_here": "🧭 半日遊",
        "nearest_trip": "🧭 最近的半日遊",
        "further_trip": "🧭 再遠一點",
        "hike_here": "⛰️ 爬山",
        "plan": "📅 排日期",
        "move": "📅 換日期",
        "keep": "📌 加入計畫",
        "kept": "📌 加入計畫了。打 /plans 可以看全部。",
        "over": "那天已經過了。",
        "went": "🏁 去過了",
        "did_not_go": "❌ 沒去",
        "go_later": "📅 改天再去",
        "did_you_go": "去了嗎？",
        "over_did_you_go": "那天已經過了。去了嗎？",
        "noted": "🏁 記下來了。下次再出現，我會說去過了。",
        "undo_went": "↩️ 去過了 · 復原",
        "been": "🏁 去過了，上次是 {}",
        "badges": "成就：去過幾座山、幾站",
        "see_badges": "🏅 看成就",
        "new_badges": "🏅 新徽章：{}",
        "all_badges": "🏅 <b>成就</b>",
        "done_hikes": "{of} 座山爬過 {so_far} 座",
        "on_foot": "，走了 {} 公里",
        "done_climb": "一共爬升 {so_far} 公尺",
        "done_stations": "{of} 站去過 {so_far} 站",
        "done_lines": "{of} 條線去過 {so_far} 條",
        "next_badge": "下一個：{}",
        "to_go": "，還差 {}",
        "first_hikes": "第一座山",
        "first_stations": "第一站",
        "badge_hikes": "{} 座山",
        "badge_climb": "{}的高度",
        "badge_stations": "{} 站",
        "badge_lines": "{} 條線",
        "left_hikes": "{} 座",
        "left_climb": "{} 公尺",
        "left_stations": "{} 站",
        "left_lines": "{} 條",
        "how_to_earn": "從計畫那天起，按計畫下面的 🏁 去過了，就會算進來。",
        "change_plan": "✏️ 改計畫",
        "how_to_change": "選別的點子或日期。看到喜歡的再按 ✅，計畫才會改。",
        "instead_of": "✅ {}改成這個",
        "these_places": "✅ 改去這些景點",
        "changed": "✅ 改好了。",
        "leave_it": "↩️ 不改了",
        "changed_since": "這個計畫已經改過、取消，或記成去過了。打 /plans 看現在的。",
        "plans": "看計畫、改計畫或取消",
        "see_plans": "📌 看所有計畫",
        "on_line": "💬 傳到 LINE",
        "look_before": "出發前再看一次天氣，和步道有沒有封閉。",
        "all_plans": "📌 <b>計畫</b>",
        "no_plans": "📌 還沒有計畫。在任何點子下面按「排日期」選一天，就會記在這裡。",
        "more_plans": "……還有 {} 個，日子更晚。",
        "look_at_plans": "點一個計畫，看最新的預報、改計畫、取消，或記下去過了。",
        "gone": "❔ 資料裡已經沒有的點子",
        "that_plan": "原本的計畫",
        "cancel": "❌ 取消計畫",
        "cancelled": "❌ 取消了。",
        "undo": "↩️ 已取消 · 復原",
        "which_day": "📅 {}，哪一天去？",
        "which_day_at_all": "📅 哪一天去？",
        "not_that_day": "📅 {day}不適合{what}：{why}。換哪一天？",
        "other_day": "🗓 選別天",
        "weekdays": "一二三四五六日",
        "month": "{year} 年 {month} 月",
        "earlier": "⬅️ 往前",
        "later_days": "往後 ➡️",
        "nearest_hike": "⛰️ 最近的山",
        "further_hike": "⛰️ 再遠一點",
        "from": "🚇 從{station}：{ride}",
        "ride": "（{}）",
        "stop": "{} 站",
        "stops": "{} 站",
        "change": "，轉乘 {} 次",
        "changes": "，轉乘 {} 次",
        "instead": "本來是{what}，但{why}。",
        "no_longer": "「不適合我們」已經拿掉了。不想去的話，再抽一次就好。",
        "first": "🎲 抽一站",
        "help": "🎲 大台北 {of} 個捷運與輕軌站，值得跑一趟的有 {worth} 個。我抽一站，附上走路 15 分鐘內的景點。"
        "🌙 是夜市。\n"
        "⛰️ 台北市和新北市的 {hikes} 條山路，捷運或公車都到得了。我抽一條，看氣象署的預報避開大雨，"
        "也算好最晚幾點起登，天黑前下得了山。\n"
        "🧭 半日遊：一站裡的一兩個景點，加上吃的，不排時間，只說幾點關門、幾點日落。有時是一座山，下山再吃。\n"
        "🚇 也可以自己選一站，排那裡的山或半日遊。那裡沒有的話，就找最近的。私訊時直接打站名，例如 頂溪。"
        "在群組裡打 /mrt 頂溪，或回覆我的訊息。\n"
        "📅 不是今天要去？按「排日期」選一天，我就照那天排，也記在計畫裡。天氣預報只到大約三天後，"
        "更遠的日子出發前要再看一次。約朋友的話，計畫下面有個按鈕能傳到 LINE（要用手機）。\n"
        "🏁 去過了？從那天起，計畫下面有個按鈕可以記下來，下次再出現，我會說去過了，"
        "也算進 /badges 的徽章。沒說的計畫，{waits} 天後我就忘了。\n\n"
        "/draw 抽一站\n/hike 抽一座山\n/trip 抽半日遊\n/mrt 選一站\n/plans 看計畫、改計畫或取消\n"
        "/badges 看成就\n/lang switch to English\n\n"
        "我只記得這個聊天室最近抽過的 {remembered} 站和 {hikes_remembered} 座山、計畫和去過的地方，還有你選的語言。",
        "sources": "資料來源：",
        "language": "好，之後用中文。",
        "draw": "抽一個捷運站",
        "hike": "抽一座山",
        "mrt": "選一個捷運站",
        "lang": "中文 / English",
        "start": "說明與資料來源",
        "first_hike": "⛰️ 抽一座山",
        "again_hike": "🎲 再抽一座山",
        "route": "🗺 看路線",
        "there": "🚇 怎麼去",
        "retry": "⛰️ 再試一次",
        "no_forecast": "現在讀不到氣象署的預報，不知道會不會下大雨，所以先不抽山。",
        "no_hike": "到後天都沒有合適的山：可能有雷雨或大雨，或步道剛有公告。",
        "no_hike_then": "📅 {}沒有合適的山：可能有雷雨或大雨、來不及在天黑前下山，或步道剛有公告。",
        "today": "📅 <b>{day}</b>",
        "later": "📅 {why}，所以排在<b>{day}</b>",
        "on_today": "今天{}",
        "on_tomorrow": "明天{}",
        "on_both": "今明兩天都{}",
        "and": "，",
        "not_dark": "來不及在天黑前下山",
        "not_rain": "很可能下雨",
        "not_storm": "可能有雷雨或大雨",
        "not_warning": "有氣象署的警特報",
        "not_closed": "步道還沒開放",
        "not_noticed": "步道剛有公告",
        "not_unread": "我現在讀不到那裡的天氣預報",
        "not_weather": "這三天天氣都不合適",
        "not_now": "這段時間沒有適合的景點",
        "by": "🕘 最晚 <b>{last}</b> 起登，",
        "between": "🕘 等雨過，<b>{first}</b> 到 <b>{last}</b> 之間起登，",
        "before_dark": "天黑前下山（日落 {sunset}）",
        "before_rain": "{down} 前下山：之後很可能下雨",
        "before_storm": "{down} 前下山：之後可能有雷雨或大雨",
        "before_warning": "{down} 前下山：之後有氣象署的警特報",
        "rain": "🌧 降雨機率 {}",
        "look_again": '（<a href="{}">預報</a>會變，當天再看一次）',
        "far": '🌧 那天還太遠，我沒有預報，出發前一兩天請再看<a href="{}">天氣</a>。',
        "far_in_part": '（之後還沒有預報，出發前請再看<a href="{}">天氣</a>）',
        "wet": "☔ 到後天都很可能下雨（沒有雷雨，也沒有大雨特報）。要去就帶雨具，石階和木棧道會滑。",
        "wet_then": "☔ 那天很可能下雨（沒有雷雨，也沒有大雨特報）。要去就帶雨具，石階和木棧道會滑。",
        "go": "去：{}",
        "walk": "走：{}",
        "back": "回：{}",
        "every": "約 {} 分鐘一班",
        "last": "末班車 {} 從起點站發車",
        "length": "{km} 公里 · 爬升 {up} 公尺 · 約 {time}，含休息",
        "alert": "⚠️ 氣象署：{}",
        "trail": "📋 步道是否開放沒有查，出發前請看{}",
        "city": "大地處的公告",
        "unnamed": "（最近幾則沒提到這裡）。",
        "unread": "（我現在讀不到）。",
        "named": "。{day} 有一則提到這裡：{title}",
        "in_park": "有一段在陽明山國家公園，也請看{}",
        "park": "園方的公告",
        "unnamed_park": "（近半年的沒提到這些步道）。",
        "in_scenic": "這裡是國家風景區，也請看{}",
        "scenic": "管理處的公告",
        "unnamed_scenic": "（最近的沒說這裡封閉）。",
        "in_new_taipei": "有一段在新北市，也請看{}",
        "closures": "新北市的步道封閉資訊",
        "unread_list": "（我現在讀不到）。",
        "unlisted": "（上面沒有這裡）。",
        "listed": "。上面寫著：{text}",
        "listed_until": "。上面寫著：{text}",
        "listed_beside": "。封閉的路段不在這條路上，上面寫著：{text}",
        "trip": "抽半日遊",
        "first_trip": "🧭 抽半日遊",
        "again_trip": "🎲 再抽半日遊",
        "retry_trip": "🧭 再試一次",
        "half_day": "半日遊：{}",
        "too_late": "今天太晚了",
        "opens": "{} 才開",
        "closes": "{} 關門",
        "sunset": "日落 {}",
        "unknown": "查不到營業時間",
        "eat": "附近吃點東西",
        "after": "🍜 下山後：{}",
        "eat_at": "{}站附近吃點東西",
        "loose": "順序隨意，先關的排在前面。",
        "googled": "營業時間與餐廳來自 Google Maps，出發前再看一次。",
        "no_trip": "看了幾站，這段時間都沒有開著的景點。",
        "stranger": "🔒 這是私人機器人，開通後才能用。\n\n"
        "你的 Telegram ID 是 <code>{id}</code>。是朋友介紹你來的話，把它傳給對方，開通後我會告訴你。\n\n"
        '不是的話也沒關係：程式是公開的，你可以<a href="{code}">自己架一個</a>。',
        "copy_id": "📋 複製我的 ID",
        "welcome": "✅ 開通了，可以用了！",
        "whitelist": "白名單：誰能用這個機器人",
        "all_members": "🔑 <b>白名單</b>",
        "no_members": "除了你，還沒有別人能用。",
        "how_to_let_in": "加人：請對方打開 {link} 按 START，把看到的 ID 傳給你，"
        "你再打 <code>/whitelist 123456789</code>\n"
        "移除：<code>/whitelist remove 123456789</code>\n"
        "群組：你在那裡用過我，那裡的人就都能用。",
        "who_asks_google": "下面打 ✅ 的人，能用你的 Google 金鑰查營業時間。點名字就能開關。",
        "no_key": "現在沒有設定金鑰，所以還沒有人用得到。",
        "is_in": "✅ {who} 可以用了，我也告訴對方了。",
        "is_in_unseen": "✅ {who} 在白名單上了，但我還不能傳訊息給對方。請對方打開 {link} 按 START。",
        "was_in": "{who} 本來就能用。",
        "is_off": "❌ {who} 不在白名單上了。",
        "was_off": "{who} 不在白名單上。",
        "no_id": "這不是 Telegram ID。ID 只有數字，例如 <code>/whitelist 123456789</code>",
    },
    ENGLISH: {
        "minutes": "{} min walk",
        "nothing": "There's no place that I'd recommend within 15 minutes on foot.",
        "unchecked": "Opening hours aren't checked: look at Google Maps before you go.",
        "again": "🎲 Another station",
        "others": "🔄 Other places",
        "food": "🍜 Food nearby",
        "choose": "🚇 Choose a station",
        "lines": "🚇 Choose a line, or reply with a station's name, such as Dingxi:",
        "stations": "{line}\nChoose a station. ⛰️ has a hike of its own, and for the others I look for the nearest.",
        "other_lines": "⬅️ Other lines",
        "which_station": "🚇 Which station?",
        "similar_station": "🚇 There's no such station. Did you mean:",
        "no_station": "🚇 There's no such station. Send its name in Chinese or English, or its number, such as 頂溪, "
        "Dingxi or O04.",
        "trip_here": "🧭 Half a day here",
        "nearest_trip": "🧭 Nearest half day",
        "further_trip": "🧭 A bit farther",
        "hike_here": "⛰️ Hike here",
        "plan": "📅 Plan a day",
        "move": "📅 Change the day",
        "keep": "📌 Add to plans",
        "kept": "📌 Added. Send /plans to see all of them.",
        "over": "That day is over.",
        "went": "🏁 Been there",
        "did_not_go": "❌ Didn't go",
        "go_later": "📅 Go another day",
        "did_you_go": "Did you go?",
        "over_did_you_go": "That day is over. Did you go?",
        "noted": "🏁 Noted. When it comes up again, I'll say that you've been there.",
        "undo_went": "↩️ Been there · undo",
        "been": "🏁 You've been here, last on {}",
        "badges": "Badges: the hikes and stations you've done",
        "see_badges": "🏅 See your badges",
        "new_badges": "🏅 New: {}",
        "all_badges": "🏅 <b>Badges</b>",
        "done_hikes": "{so_far} of {of} hikes",
        "on_foot": ", {} km on foot",
        "done_climb": "{so_far} m up in all",
        "done_stations": "{so_far} of {of} stations",
        "done_lines": "{so_far} of {of} lines",
        "next_badge": "Next: {}",
        "to_go": ", {} to go",
        "first_hikes": "First hike",
        "first_stations": "First station",
        "badge_hikes": "{} hikes",
        "badge_climb": "As high as {}",
        "badge_stations": "{} stations",
        "badge_lines": "{} lines",
        "left_hikes": "{}",
        "left_climb": "{} m",
        "left_stations": "{}",
        "left_lines": "{}",
        "how_to_earn": "From a plan's day on, tap 🏁 Been there below it, and it counts.",
        "change_plan": "✏️ Change the plan",
        "how_to_change": "Look for another idea or day. The plan changes once you tap ✅ on one that you like.",
        "instead_of": "✅ This instead of {}",
        "these_places": "✅ These places instead",
        "changed": "✅ Changed.",
        "leave_it": "↩️ Keep it as it is",
        "changed_since": "This plan has been changed, cancelled or done since. Send /plans to see what there is now.",
        "plans": "See, change or cancel the plans",
        "see_plans": "📌 See all plans",
        "on_line": "💬 Send on LINE",
        "look_before": "Before you go, look at the weather again, and whether the trail is open.",
        "all_plans": "📌 <b>Plans</b>",
        "no_plans": "📌 No plans yet. Tap “Plan a day” under any idea and choose one, and it's kept here.",
        "more_plans": "… and {} more, for later days.",
        "look_at_plans": "Tap a plan for the newest forecast, to change or cancel it, or to say that you went.",
        "gone": "❔ An idea that is no longer in my data",
        "that_plan": "the plan",
        "cancel": "❌ Cancel the plan",
        "cancelled": "❌ Cancelled.",
        "undo": "↩️ Cancelled · undo",
        "which_day": "📅 {}: which day?",
        "which_day_at_all": "📅 Which day?",
        "not_that_day": "📅 {day} won't do for {what}: {why}. Which other day?",
        "other_day": "🗓 Another day",
        "weekdays": "Mo Tu We Th Fr Sa Su",
        "month": "{name} {year}",
        "earlier": "⬅️ Earlier",
        "later_days": "Later ➡️",
        "nearest_hike": "⛰️ Nearest hike",
        "further_hike": "⛰️ A bit farther",
        "from": "🚇 From {station}: {ride}",
        "ride": " ({})",
        "stop": "{} stop",
        "stops": "{} stops",
        "change": ", {} change",
        "changes": ", {} changes",
        "instead": "It would have been {what}, but {why}.",
        "no_longer": "“Not for us” is gone. If you don't like an idea, just draw again.",
        "first": "🎲 Draw a station",
        "help": "🎲 Greater Taipei has {of} metro and light rail stations, and {worth} are worth a trip. I draw one, "
        "with places within 15 minutes on foot. 🌙 is a night market.\n"
        "⛰️ There are {hikes} hikes in Taipei and New Taipei that you reach by metro or bus. I draw one, keep it out "
        "of heavy rain by the weather office's forecast, and say when to start to be down before dark.\n"
        "🧭 Half a day out is one or two places at a station and something to eat, without a timetable: I only say "
        "what closes when, and when the sun sets. Sometimes it's a hike, and a meal after it.\n"
        "🚇 Or choose a station yourself, for a hike or half a day there. If it has none, I look for the nearest. In a "
        "private chat just send its name, such as Dingxi. In a group, send /mrt Dingxi, or reply to me.\n"
        "📅 Not for today? Tap “Plan a day” and choose one: I plan for that day, and keep it with the plans. The "
        "forecast reaches only about three days ahead, so for a later one look at the weather again before you go. "
        "To ask friends along, a plan has a button that sends it on LINE, from a phone.\n"
        "🏁 Been there? From that day on, a plan has a button to say so, and when the place comes up again, I tell "
        "you. It also counts for the badges in /badges. I forget a plan {waits} days after its day if nobody says.\n\n"
        "/draw a station\n/hike a hike\n/trip half a day out\n/mrt choose a station\n"
        "/plans see, change or cancel them\n/badges what you've done\n/lang 換成中文\n\n"
        "I remember only the last {remembered} stations and {hikes_remembered} hikes drawn in this chat, its plans "
        "and where it has been, and the language you chose.",
        "sources": "Data: ",
        "language": "OK, English from now on.",
        "draw": "Draw a metro station",
        "hike": "Draw a hike",
        "mrt": "Choose a metro station",
        "lang": "English / 中文",
        "start": "Help, and where the data is from",
        "first_hike": "⛰️ Draw a hike",
        "again_hike": "🎲 Another hike",
        "route": "🗺 The route",
        "there": "🚇 Getting there",
        "retry": "⛰️ Try again",
        "no_forecast": "I can't read the weather office's forecast right now. It could pour for all I know, so I draw "
        "no hike.",
        "no_hike": "No hike will do until the day after tomorrow: there may be thunder or heavy rain, or its trails "
        "have a new notice.",
        "no_hike_then": "📅 {}: no hike will do. There may be thunder or heavy rain, it may be too late to be down "
        "before dark, or its trails have a new notice.",
        "today": "📅 <b>{day}</b>",
        "later": "📅 {why}, so it's for <b>{day}</b>",
        "on_today": "{} today",
        "on_tomorrow": "{} tomorrow",
        "on_both": "{} today and tomorrow",
        "and": ", and ",
        "not_dark": "it's too late to be down before dark",
        "not_rain": "rain is likely",
        "not_storm": "there may be thunder or heavy rain",
        "not_warning": "there's a weather warning",
        "not_closed": "the trail is still closed",
        "not_noticed": "its trail has a new notice",
        "not_unread": "I can't read the forecast there right now",
        "not_weather": "the weather won't do on any of these three days",
        "not_now": "nothing there suits that time",
        "by": "🕘 Start walking by <b>{last}</b>, to be down ",
        "between": "🕘 Once the rain is over, start walking between <b>{first}</b> and <b>{last}</b>, to be down ",
        "before_dark": "before dark (sunset {sunset})",
        "before_rain": "by {down}: after that, rain is likely",
        "before_storm": "by {down}: after that, there may be thunder or heavy rain",
        "before_warning": "by {down}: after that, there's a weather warning",
        "rain": "🌧 Chance of rain {}",
        "look_again": ' (<a href="{}">look again</a> that day)',
        "far": "🌧 That's too far ahead for my forecast: a day or two before, look at "
        '<a href="{}">the weather</a> again.',
        "far_in_part": ' (no forecast yet for after that: look at <a href="{}">the weather</a> again before you go)',
        "wet": "☔ Rain is likely until the day after tomorrow (no thunder, and no heavy rain warning). If you go, "
        "take rain gear: steps and boardwalks get slippery.",
        "wet_then": "☔ Rain is likely that day (no thunder, and no heavy rain warning). If you go, take rain gear: "
        "steps and boardwalks get slippery.",
        "go": "Go: {}",
        "walk": "Walk: {}",
        "back": "Back: {}",
        "every": "about every {} min",
        "last": "the last leaves its terminal at {}",
        "length": "{km} km · {up} m up · about {time} with breaks",
        "alert": "⚠️ Weather office: {}",
        "trail": "📋 Nobody checked if the trail is open: before you go, look at {}",
        "city": "Taipei's notices",
        "unnamed": " (the latest don't mention it).",
        "unread": " (I can't read them right now).",
        "named": ". One of {day} mentions it: {title}",
        "in_park": "Part of it is in Yangmingshan National Park: look at {} too",
        "park": "the park's notices",
        "unnamed_park": " (none of the last six months mentions it).",
        "in_scenic": "It's in a national scenic area: look at {} too",
        "scenic": "its notices",
        "unnamed_scenic": " (the latest don't say it's closed).",
        "in_new_taipei": "Part of it is in New Taipei: look at {} too",
        "closures": "New Taipei's list of closed trails",
        "unread_list": " (I can't read it right now).",
        "unlisted": " (this one isn't on it).",
        "listed": ". It says: {text}",
        "listed_until": ". Its entry, closed until {day}, says: {text}",
        "listed_beside": ". The closed part isn't on this hike. It says: {text}",
        "trip": "Draw half a day out",
        "first_trip": "🧭 Draw half a day out",
        "again_trip": "🎲 Another half day",
        "retry_trip": "🧭 Try again",
        "half_day": "Half a day at {}",
        "too_late": "It's too late today",
        "opens": "opens at {}",
        "closes": "closes at {}",
        "sunset": "sunset {}",
        "unknown": "hours unknown",
        "eat": "Something to eat nearby",
        "after": "🍜 After the hike: {}",
        "eat_at": "something to eat near {}",
        "loose": "In any order: what closes first is at the top.",
        "googled": "Hours and restaurants are from Google Maps: look again before you go.",
        "no_trip": "I looked at a few stations, and nothing there is open at that time.",
        "stranger": "🔒 This is a private bot: you can use it once you're let in.\n\n"
        "Your Telegram id is <code>{id}</code>. If a friend told you about me, send it to them, and I'll tell you when "
        "you're in.\n\n"
        'If not, the code is public, and you can <a href="{code}">run your own</a>.',
        "copy_id": "📋 Copy my id",
        "welcome": "✅ You're in!",
        "whitelist": "The whitelist: who may use this bot",
        "all_members": "🔑 <b>Whitelist</b>",
        "no_members": "Nobody but you can use me yet.",
        "how_to_let_in": "To add somebody: they open {link}, press START and send you the id that they see. "
        "Then send me <code>/whitelist 123456789</code>\n"
        "To remove them: <code>/whitelist remove 123456789</code>\n"
        "A group: once you've used me there, everyone in it can.",
        "who_asks_google": "Below, ✅ is who may use your Google key for opening hours. Tap a name to change it.",
        "no_key": "There is no key right now, so nobody can yet.",
        "is_in": "✅ {who} is in, and I've told them.",
        "is_in_unseen": "✅ {who} is on the whitelist, but I can't write to them yet. "
        "Ask them to open {link} and press START.",
        "was_in": "{who} was in already.",
        "is_off": "❌ {who} is off the whitelist.",
        "was_off": "{who} isn't on the whitelist.",
        "no_id": "That's no Telegram id. It has only digits, as in <code>/whitelist 123456789</code>",
    },
}
ALERTS = {"陸上強風特報": "strong wind advisory", "濃霧特報": "dense fog advisory"}  # the others rule a hike out
CODE = "https://github.com/waweiwoowu/adventopia"  # for whoever wants a bot of their own
WEATHER_OFFICE = "https://opendata.cwa.gov.tw"
FORECAST = "https://www.cwa.gov.tw/V8/{}/W/County/County.html?CID={}"  # C is the Chinese page, E the English
COUNTIES = {TAIPEI_CITY: 63, NEW_TAIPEI: 65}  # their numbers there
CITY = "https://www.geo.gov.taipei/"
CITY_NOTICES = f"{CITY}News.aspx?n=AFC545DE0EBF76A8&sms=78D644F2755ACCAA"
PARK_SITE = "https://www.ymsnp.gov.tw/ch"
SCENIC_SITE = "https://www.northguan-nsa.gov.tw/"
NEW_TAIPEI_SITE = "https://newtaipei.travel"
UNDER_A_PICTURE = 1024
SIGNS = {"i": "⛰️", "j": "⛰️", "o": "🚇", "s": "🧭"}  # of the ideas that can be planned: plan.py says which they are
BADGES = {"hikes": "⛰️", "climb": "🧗", "stations": "🚇", "lines": "🗺"}  # badges.py says for what they are
HEIGHTS = {  # of the badges for climbing
    508: ("台北 101 ", "Taipei 101"),
    1120: ("七星山", "Mt. Qixing"),
    3952: ("玉山", "Yushan"),
    8849: ("聖母峰", "Mount Everest"),
}
LONG = 90  # characters of a line in New Taipei's list


def language(code: str | None) -> str:
    """The one for a person's Telegram, which gives a code such as zh-hant or en. Chinese if it gives none."""
    return CHINESE if not code or code.startswith("zh") else ENGLISH


def station(
    station: Station, walks: list[tuple[Place, int]], language: str, day: str = "", been: date | None = None
) -> str:
    """A station with some of its places, in Telegram's HTML, and the day that somebody chose, in words. With the last
    day on which the chat has `been` there, as have the others below."""
    says, lines = SAYS[language], _lines(station, language)
    places = []
    for place, minutes in walks:
        moon = "🌙 " if place.kind == NIGHT_MARKET else ""
        name = _link(on_the_map(place), _named(place, language))
        places.append(f"{moon}{name} · {says['minutes'].format(minutes)}")
    title = f"🚇 <b>{_named(station, language)}</b>"
    about = [places, [f"<i>{says['unchecked']}</i>"]] if places else [[says["nothing"]]]
    return _message(
        [title, *_been(been, language), *lines], *([[says["today"].format(day=first_up(day))]] if day else []), *about
    )


def which_day(what: Station | Hike | None, language: str) -> str:
    """The question for the day of an idea. It has no name if chance still has to find it."""
    says = SAYS[language]
    return says["which_day_at_all"] if what is None else says["which_day"].format(f"<b>{_named(what, language)}</b>")


def not_that_day(what: Station | Hike, day: date, today: date, why: str, language: str) -> str:
    """The same question, once the day that somebody chose won't do."""
    says = SAYS[language]
    return says["not_that_day"].format(
        day=first_up(the_day(day, today, language)),
        what=f"<b>{_named(what, language)}</b>",
        why=says[f"not_{why}"],
    )


def plans(
    ideas: Sequence[tuple[str, date, Station | Hike | None]],
    more: int,
    today: date,
    language: str,
) -> str:
    """What the chat plans, by day: each idea as a button carries it, its day, and the hike or the station, unless
    that's gone."""
    says = SAYS[language]
    parts = [[says["all_plans" if ideas else "no_plans"]]]
    for day, those in groupby(ideas, key=lambda one: one[1]):
        title = says["today"].format(day=first_up(the_day(day, today, language)))
        if day < today:
            title += f" · {says['did_you_go']}"
        parts.append([title, *(_planned(idea, what, language) for idea, _, what in those)])
    if more:
        parts.append([says["more_plans"].format(more)])
    if ideas:
        parts.append([f"<i>{says['look_at_plans']}</i>"])
    return _message(*parts)


def _planned(idea: str, what: Station | Hike | None, language: str) -> str:
    says = SAYS[language]
    if what is None:
        return says["gone"]
    name = _named(what, language)
    return f"{SIGNS[idea[0]]} {says['half_day'].format(name) if idea[0] in 'js' else name}"


def on_a_plan(idea: str, day: date, what: Station | Hike | None, language: str) -> str:
    """The same on a button, which has less room, with its day."""
    name = SAYS[language]["gone"] if what is None else f"{SIGNS[idea[0]]} {_short(what, language)}"
    return f"{name} · {day.month}/{day.day}" if language == CHINESE else f"{name} · {day.day} {day:%b}"


def on_line(idea: str, day: date, what: Station | Hike, walks: Sequence[tuple[Place, int]], language: str) -> str:
    """The link that opens LINE on a phone with a plan as a message, for whoever they choose there. A station's plan
    comes with its places. It has nothing that is only true now, such as the forecast, and nothing from Google. LINE
    documents the link: developers.line.biz/en/docs/line-login/using-line-url-scheme"""
    says = SAYS[language]
    title = [_planned(idea, what, language), says["today"].format(day=first_up(the_day(day, None, language)))]
    if isinstance(what, Hike):
        about = [_safe(what.why if language == CHINESE else what.why_english)]
        about += [says["go"].format(_ride(what.start, language, there=True)), _how_long(what, language)]
        if what.note:
            about.append(f"⚠️ {_safe(what.note if language == CHINESE else what.note_english)}")
        if idea[0] == "j":
            about.append(
                says["after"].format(says["eat_at"].format(_both(what.end.station, what.end.station_english, language)))
            )
        parts = [title, about, [says["look_before"]], [f"{says['there']} {way_there(what)}"]]
    else:
        places = []
        for place, minutes in walks:
            moon = "🌙 " if place.kind == NIGHT_MARKET else ""
            places.append(f"{moon}{_named(place, language)} · {says['minutes'].format(minutes)}")
        if idea[0] == "s" and all(place.kind != NIGHT_MARKET for place, _ in walks):
            places.append(f"🍜 {says['eat']}")
        parts = [title, _lines(what, language), *([places, [says["unchecked"]]] if places else [])]
    return "https://line.me/R/share?text=" + quote(_bare(_message(*parts)), safe="")


def instead_of(what: Station | Hike | None, language: str) -> str:
    """On the button that puts another idea in the place of a plan."""
    says = SAYS[language]
    return says["instead_of"].format(says["that_plan"] if what is None else _short(what, language))


def gone(day: date, today: date, language: str) -> str:
    """A plan whose hike or station the data no longer has."""
    says = SAYS[language]
    return _message([says["gone"]], [says["today"].format(day=first_up(the_day(day, today, language)))])


def did_you_go(idea: str, day: date, what: Station | Hike, today: date, language: str) -> str:
    """A plan whose day is over, or nearly."""
    says = SAYS[language]
    title = says["today"].format(day=first_up(the_day(day, today, language)))
    return _message([_planned(idea, what, language)], [title], [says["did_you_go"]])


def badges(tally: Tally, language: str) -> str:
    """What a chat has done, and for each kind its badges and the next one."""
    says, parts = SAYS[language], []
    of = {"hikes": tally.all_hikes, "stations": tally.all_stations, "lines": len(LINES)}
    for what, sign in BADGES.items():
        so_far, level = tally.so_far(what), tally.next(what)
        title = says[f"done_{what}"].format(so_far=f"{so_far:,}", of=of.get(what))
        if what == "hikes" and tally.metres:
            title += says["on_foot"].format(f"{tally.metres / 1000:,.1f}")
        lines = [f"{sign} <b>{title}</b>"]
        if earned := [_badge(badge, language) for badge in tally.badges if badge[0] == what]:
            lines.append(f"🏅 {' · '.join(earned)}")
        if level is not None:
            left = says["to_go"].format(says[f"left_{what}"].format(f"{level - so_far:,}")) if level > 1 else ""
            lines.append(says["next_badge"].format(_badge((what, level), language)) + left)
        parts.append(lines)
    return _message([says["all_badges"]], *parts, [f"<i>{says['how_to_earn']}</i>"])


def new_badges(earned: Sequence[Badge], language: str) -> str:
    """For whoever has just earned them, in plain text."""
    names = [f"{BADGES[badge[0]]} {_badge(badge, language)}" for badge in earned]
    return SAYS[language]["new_badges"].format(("、" if language == CHINESE else ", ").join(names))


def _badge(badge: Badge, language: str) -> str:
    says, (what, level) = SAYS[language], badge
    if what == "climb":
        return says["badge_climb"].format(HEIGHTS[level][language != CHINESE])
    return says[f"first_{what}"] if level == 1 else says[f"badge_{what}"].format(level)


def _been(day: date | None, language: str) -> list[str]:
    """A line that says when the chat was there, if it was."""
    if day is None:
        return []
    when = f"{day.year}/{day.month}/{day.day}" if language == CHINESE else f"{day.day} {day:%B} {day.year}"
    return [SAYS[language]["been"].format(when)]


def _short(what: Station | Hike, language: str) -> str:
    return what.name if language == CHINESE else what.english


def no_hike_then(day: date, today: date, language: str) -> str:
    return SAYS[language]["no_hike_then"].format(first_up(the_day(day, today, language)))


def weekdays(language: str) -> list[str]:
    """What stands above the columns of the calendar, from Monday on."""
    says = SAYS[language]["weekdays"]
    return says.split() if " " in says else list(says)


def month(day: date, language: str) -> str:
    """What stands above the days of its month in the calendar."""
    return SAYS[language]["month"].format(year=day.year, month=day.month, name=f"{day:%B}")


def stations(line: str, language: str) -> str:
    """What stands above the stations of a line."""
    return SAYS[language]["stations"].format(line=f"<b>{sign(line, language)}</b>")


def sign(line: str, language: str) -> str:
    """A line's, with its name."""
    colour, chinese, english = LINES[line]
    return f"{colour} {chinese if language == CHINESE else english}"


def on_a_button(station: Station, hike: bool, language: str) -> str:
    """The name, and whether there is a hike: that comes first, since a phone cuts off the end of a long one."""
    return f"{'⛰️ ' if hike else ''}{station.name if language == CHINESE else station.english}"


def trip(
    trip: Trip, language: str, way: Way | None = None, instead: Station | None = None, been: date | None = None
) -> str:
    """Half a day out, in Telegram's HTML. With the way there from the station that somebody chose, if it's another, and
    a station that would have come first, but has nothing for that time."""
    says = SAYS[language]
    ideas = []
    for place, minutes, visit in trip.sights:
        moon = "🌙 " if place.kind == NIGHT_MARKET else ""
        name = _link(on_the_map(place), _named(place, language))
        when = _when(visit, language)
        if trip.googled and not visit.known:
            when.append(says["unknown"])
        ideas.append((visit.until, " · ".join([f"{moon}{name}", says["minutes"].format(minutes), *when])))
    if trip.meal is not None:
        ideas.append((trip.meal[1].until, f"🍜 {_meal(*trip.meal, language)}"))
        ideas.sort(key=lambda idea: idea[0])  # it may close before the sights do
    elif not trip.market:
        ideas.append((datetime.max, f"🍜 {_link(food(trip.station, language), says['eat'])}"))

    day = the_day(trip.start.date(), trip.today, language)
    title = says["half_day"].format(f"<b>{_named(trip.station, language)}</b>")
    what = [f"🧭 {title}", *_been(been, language), *_lines(trip.station, language)]
    if way is not None and way.ride.stops:
        what.append(says["from"].format(station=_named(way.station, language), ride=_length(way.ride, language)))
    if instead is not None:
        what.append(_instead(instead, "now", language))
    return _message(
        what,
        [says["later"].format(why=says["too_late"], day=day) if trip.late else says["today"].format(day=first_up(day))],
        [idea for _, idea in ideas],
        [says["loose"], f"<i>{says['googled' if trip.googled else 'unchecked']}</i>"],
    )


def climb(climb: Climb, language: str, been: date | None = None) -> str:
    """Half a day with a hike, in Telegram's HTML: the hike as ever, and a meal after it."""
    says, hike = SAYS[language], climb.outing.hike
    (_, why), when, how, open_ = _hike(climb.outing, language)
    if climb.meal is not None:
        meal, checked = _meal(*climb.meal, language), [f"<i>{says['googled']}</i>"]
    else:  # around the metro station, since nobody knows whether there is anything at the stop
        home = Station(hike.end.station, hike.end.station_english, hike.end.codes, ())
        near = says["eat_at"].format(_named(home, language))
        meal, checked = _link(food(home, language), near), []
    title = f"⛰️ {says['half_day'].format(f'<b>{_named(hike, language)}</b>')}"
    return _message([title, *_been(been, language), why], when, how, [says["after"].format(meal)], [*open_, *checked])


def hike(
    outing: Outing,
    language: str,
    way: Way | None = None,
    instead: tuple[Hike, str] | None = None,
    been: date | None = None,
) -> str:
    """A hike, in Telegram's HTML. With the way there from the station that somebody chose, and a hike that would have
    come first, but for what is against it: a reason of draw.why_not."""
    (title, *what), *others = _hike(outing, language, way)
    if instead is not None:
        what.append(_instead(*instead, language))
    return _message([title, *_been(been, language), *what], *others)


def _instead(what: Hike | Station, why: str, language: str) -> str:
    says = SAYS[language]
    return says["instead"].format(what=_named(what, language), why=says[f"not_{why}"])


def _hike(outing: Outing, language: str, way: Way | None = None) -> list[list[str]]:
    """What, when, how, and what nobody checked."""
    says, hike, window = SAYS[language], outing.hike, outing.window
    chinese = language == CHINESE

    chances = " · ".join(f"{start:%H}–{end:%H} {chance}%" for start, end, chance in window.rain)
    day = the_day(window.day, outing.today, language)
    office = FORECAST.format("C" if chinese else "E", COUNTIES[hike.cities[0]])
    again = "" if window.day == outing.today else says["look_again" if window.known else "far_in_part"]
    rain = f"{says['rain'].format(chances)}{again.format(office)}" if chances else says["far"].format(office)
    when = [
        says["later"].format(why=_why(outing.skipped, language), day=day)
        if outing.skipped
        else says["today"].format(day=first_up(day)),
        says["between" if window.waits else "by"].format(first=f"{window.first:%H:%M}", last=f"{window.last:%H:%M}")
        + says[f"before_{window.before}"].format(sunset=f"{window.sunset:%H:%M}", down=f"{window.down:%H:%M}"),
        rain,
    ]
    if outing.wet:
        when.append(says["wet_then" if outing.chosen else "wet"])
    for name in dict.fromkeys(alert.name for alert in outing.alerts):  # both cities can have it
        words = name if chinese else f"{ALERTS.get(name, '')} {name}".strip()
        when.append(says["alert"].format(_safe(words)))

    names = [_link(_pin(stop.at), _named(stop, language)) for stop in hike.via if stop.name]
    how = [
        says["go"].format(_ride(hike.start, language, there=True, way=way)),
        says["walk"].format(" → ".join(names)),
        says["back"].format(_ride(hike.end, language, there=False)),
        _how_long(hike, language),
    ]
    if hike.note:
        how.append(f"⚠️ {_safe(hike.note if chinese else hike.note_english)}")

    title = f"⛰️ <b>{_named(hike, language)}</b>"
    return [[title, _safe(hike.why if chinese else hike.why_english)], when, how, _open(outing, language)]


def _how_long(hike: Hike, language: str) -> str:
    time = _time(hike.minutes, language == CHINESE)
    return SAYS[language]["length"].format(km=f"{hike.metres / 1000:.1f}", up=round(hike.up, -1), time=time)


def _open(outing: Outing, language: str) -> list[str]:
    """Where to see whether the trails are open, and what it says there now: a line for each that has a part of it."""
    says, chinese = SAYS[language], language == CHINESE

    def told(notices: Sequence[Notice] | None, site: str, page: str, unnamed: str) -> str:
        if not notices:
            return says["unread" if notices is None else unnamed]
        newest = notices[0]
        link = newest.link if newest.link.startswith(site) else page
        posted = f"{newest.date.month}/{newest.date.day}" if chinese else f"{newest.date.day} {newest.date:%b}"
        return says["named"].format(day=posted, title=_link(link, _safe(newest.title)))

    lines = []
    if TAIPEI_CITY in outing.hike.cities:
        lines.append(says["trail"].format(_link(CITY_NOTICES, says["city"])))
        lines[-1] += told(outing.notices, CITY, CITY_NOTICES, "unnamed")
    if outing.hike.park:
        lines.append(says["in_park"].format(_link(PARK_NOTICES, says["park"])))
        lines[-1] += told(outing.park, PARK_NOTICES, PARK_NOTICES, "unnamed_park")
    if NEW_TAIPEI in outing.hike.cities:
        lines.append(says["in_new_taipei" if lines else "trail"].format(_link(CLOSURES, says["closures"])))
        if not outing.closures:
            lines[-1] += says["unread_list" if outing.closures is None else "unlisted"]
        else:
            day = outing.window.day
            line = next((line for line in outing.closures if line.on(day)), outing.closures[0])
            what = "listed_beside" if line.on(day) else "listed_until" if line.until else "listed"
            until = f"{line.until.day} {line.until:%B}" if line.until else ""
            text = line.text if len(line.text) <= LONG else f"{line.text[: LONG - 1]}…"
            lines[-1] += says[what].format(text=_safe(text), day=until)
    if outing.hike.scenic:
        lines.append(says["in_scenic"].format(_link(SCENIC_NOTICES, says["scenic"])))
        lines[-1] += told(outing.scenic, SCENIC_SITE, SCENIC_NOTICES, "unnamed_scenic")
    return lines


def _message(*parts: Sequence[str]) -> str:
    return "\n\n".join("\n".join(part) for part in parts)


def _when(visit: Visit, language: str) -> list[str]:
    """What won't wait."""
    clocks = (("opens", visit.opens), ("sunset", visit.sunset), ("closes", visit.closes))
    return [SAYS[language][what].format(f"<b>{clock:%H:%M}</b>") for what, clock in clocks if clock is not None]


def _meal(restaurant: Restaurant, visit: Visit, language: str) -> str:
    kind = _safe(restaurant.kind if language == CHINESE else restaurant.kind_english)
    return " · ".join([_link(restaurant.link, _safe(restaurant.name)), kind, *_when(visit, language)])


def fits_under_a_picture(text: str) -> bool:
    """Telegram takes 1,024 characters there, without the tags, and 4,096 in a message without a picture. An emoji may
    count as two."""
    return len(_bare(text).encode("utf-16-le")) // 2 <= UNDER_A_PICTURE


def _bare(text: str) -> str:
    """As people read it, without Telegram's tags."""
    return unescape(re.sub(r"<[^>]+>", "", text))


def about(places: Places, hikes: Hikes, language: str) -> str:
    """The help, which also credits the data as its licences ask."""
    says = SAYS[language]
    help = says["help"].format(
        of=len(places.stations),
        worth=len(places.worth),
        hikes=len(hikes.hikes),
        remembered=REMEMBERED,
        hikes_remembered=HIKES_REMEMBERED,
        waits=WAITS,
    )
    chinese = language == CHINESE
    sources = {source["url"]: source for source in (*places.sources, *hikes.sources)}  # both have the map
    credits = [
        f"{_link(source['url'], _safe(source['name' if chinese else 'english']))} {source['date']}"
        for source in sources.values()
    ]
    credits += [
        _link(WEATHER_OFFICE, "中央氣象署" if chinese else "Central Weather Administration"),
        _link(PARK_SITE, "陽明山國家公園管理處" if chinese else "Yangmingshan National Park Headquarters"),
        _link(NEW_TAIPEI_SITE, "新北市政府觀光旅遊局" if chinese else "New Taipei's Tourism and Travel Department"),
        _link(
            SCENIC_SITE,
            "北海岸及觀音山國家風景區管理處"
            if chinese
            else "North Coast and Guanyinshan National Scenic Area Headquarters",
        ),
        "OSRM",
        "Google Maps",
    ]
    return "\n".join([help, "", says["sources"] + ("、" if chinese else ", ").join(credits)])


def stranger(id: int, language: str) -> str:
    """What the bot tells whoever isn't on the whitelist: their id, which its owner needs for that."""
    return SAYS[language]["stranger"].format(id=id, code=CODE)


def members(names: Mapping[int, str], bot: str, key: bool, language: str) -> str:
    """The whitelist, for the owner: the people and groups by their ids, with their names, and how to change it. `bot`
    is the bot's own name, and `key` says whether it has one for Google."""
    says = SAYS[language]
    parts = [[says["all_members"]], [member(*one) for one in names.items()] or [says["no_members"]]]
    parts.append([says["how_to_let_in"].format(link=_chat_with(bot))])
    if any(id > 0 for id in names):
        parts.append([says["who_asks_google"], *([] if key else [says["no_key"]])])
    return _message(*parts)


def member(id: int, name: str) -> str:
    """Somebody on the whitelist, or a group, whose id begins with a minus. The name is empty if Telegram told none."""
    group = "👥 " if id < 0 else ""
    return f"{group}{_safe(name)} · <code>{id}</code>" if name else f"{group}<code>{id}</code>"


def on_the_whitelist(what: str, id: int, name: str, bot: str, language: str) -> str:
    """What the bot answers once its owner has let somebody in or taken them off."""
    return SAYS[language][what].format(who=member(id, name), link=_chat_with(bot))


def _chat_with(bot: str) -> str:
    return _link(f"https://t.me/{bot}", f"t.me/{bot}")


def _safe(text: str) -> str:
    return escape(text, quote=False)


def _link(url: str, text: str) -> str:
    return f'<a href="{escape(url)}">{text}</a>'


def _named(thing: Station | Place | Hike | Stop, language: str) -> str:
    return _both(thing.name, thing.english, language)


def _both(name: str, english: str, language: str) -> str:
    """In English with the Chinese name after it, which is what the signs say."""
    return _safe(name if language == CHINESE or name == english else f"{english} {name}")


def _lines(station: Station, language: str) -> list[str]:
    return [f"{sign(line_of(code), language)} {code}" for code in station.codes]


def _metro(name: str, codes: Sequence[str]) -> str:
    """A station in a line of text, with the signs of its lines."""
    signs = "".join(dict.fromkeys(LINES[line_of(code)][0] for code in codes))
    return f"{signs} <b>{name}</b> {' '.join(codes)}"


def _length(ride: Ride, language: str) -> str:
    """How many stops, and how many changes if there are any."""
    says = SAYS[language]
    stops = says["stop" if ride.stops == 1 else "stops"].format(ride.stops)
    return stops + (says["change" if ride.changes == 1 else "changes"].format(ride.changes) if ride.changes else "")


def _ride(end: End, language: str, there: bool, way: Way | None = None) -> str:
    """The metro station, and the bus between it and the trail if it takes one. Before that, the metro from the station
    that somebody chose, if it's another."""
    metro = _metro(_both(end.station, end.station_english, language), end.codes)
    if way is not None and way.ride.stops:
        chosen = _metro(_named(way.station, language), way.station.codes)
        metro = f"{chosen} → {metro}{SAYS[language]['ride'].format(_length(way.ride, language))}"
    if not end.lines:
        return metro
    says, comma = SAYS[language], "、" if language == CHINESE else ", "
    buses = f"🚌 {comma.join(_both(name, english, language) for name, english in end.lines)}"
    stop = _link(_pin(end.at), _both(end.name, end.english, language))
    ride = " → ".join([metro, buses, stop] if there else [stop, buses, metro])
    last = [says["last"].format(f"<b>{end.last:%H:%M}</b>")] if end.last is not None else []
    return " · ".join([ride, says["every"].format(end.every), *last])


def the_day(day: date, today: date | None, language: str) -> str:
    """With its weekday, and what one calls it if it's near. Without `today`, it's right whenever somebody reads it."""
    ahead = 99 if today is None else (day - today).days
    if language == CHINESE:
        soon = {-1: "昨天 ", 0: "今天 ", 1: "明天 ", 2: "後天 "}.get(ahead, "")
        return f"{soon}{day.month}/{day.day}（{'一二三四五六日'[day.weekday()]}）"
    soon = {-1: "yesterday, ", 0: "Today, ", 1: "tomorrow, "}.get(ahead, "")
    return f"{soon}{day:%A} {day.day} {day:%B}"


def first_up(text: str) -> str:
    return text[:1].upper() + text[1:]


def _why(skipped: Sequence[str], language: str) -> str:
    """Why it isn't sooner: what is wrong with today, and with tomorrow."""
    says = SAYS[language]
    reasons = [says[f"not_{why}"] for why in skipped]
    if len(reasons) == 2 and reasons[0] == reasons[1]:
        why = says["on_both"].format(reasons[0])
    else:
        days = ("on_today", "on_tomorrow")[: len(reasons)]
        why = says["and"].join(says[day].format(why) for day, why in zip(days, reasons, strict=True))
    return first_up(why)


def _time(minutes: int, chinese: bool) -> str:
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} 小時" if chinese else f"{hours} h"] if hours else []
    parts += [f"{rest} 分" if chinese else f"{rest} min"] if rest else []
    return " ".join(parts)


# Google's documented links, which need no key: developers.google.com/maps/documentation/urls


def _search(words: str) -> str:
    return "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": words})


def _pin(at: Point) -> str:
    return _search(f"{at[0]},{at[1]}")


def on_the_map(place: Place) -> str:
    return _search(f"{place.name} {place.town}")


def food(station: Station, language: str) -> str:
    """What there is to eat around the station."""
    lines = [line for line in map(line_of, station.codes) if line not in ("A", "V", "K")]
    rail = "捷運" if lines else LINES[line_of(station.codes[0])][1]
    return _search(f"{'美食' if language == CHINESE else 'restaurants'} {rail}{station.name.removesuffix('站')}站")


def way_there(hike: Hike) -> str:
    """From wherever they are to where the walk starts, by metro and bus."""
    at = f"{hike.start.at[0]},{hike.start.at[1]}"
    return "https://www.google.com/maps/dir/?" + urlencode({"api": 1, "destination": at, "travelmode": "transit"})


def route(hike: Hike) -> str:
    """The walk, drawn on OpenStreetMap by BRouter. Its "shortest" follows the trails as places/hikes.py measured them,
    while Google's walk left them on ten of the first 26 hikes: it doesn't know those paths."""
    points = [hike.start.at, *(stop.at for stop in hike.via), hike.end.at]
    south, north = min(lat for lat, _ in points), max(lat for lat, _ in points)
    west, east = min(lon for _, lon in points), max(lon for _, lon in points)
    # The closest zoom at which all of it fits on a phone: at zoom 0, the world's 360 degrees are 256 pixels.
    wide, high = (east - west) / 300, (north - south) / math.cos(math.radians(north)) / 450
    zoom = min(16, math.floor(math.log2(360 / 256 / max(wide, high))))
    way = ";".join(f"{lon},{lat}" for lat, lon in points)
    view = f"{zoom}/{(south + north) / 2:.4f}/{(west + east) / 2:.4f}/standard"
    return f"https://brouter.de/brouter-web/#map={view}&lonlats={way}&profile=shortest"
