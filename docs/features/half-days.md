# Half days: `/trip`

Half a day out, 半日遊: one or two places at a station and something to eat, in loose order and without a timetable. It
names only what won't wait:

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

- **Places that are open:** each for at least an hour of the five from when you can be there, by Google Maps. Parks are for
  daylight.
- **Something to eat:** a restaurant near the last place. A night market is the meal itself.
- **For today or tomorrow:** you can be there an hour after the draw. After five in the afternoon it's for tomorrow.
- **Sometimes a hike:** one half day in four is a hike of up to three hours, if one is dry and light then, with something
  to eat where it ends, before the last bus home. The rules are those of [the hikes](hikes.md).
- **On a later day that you choose,** half a day at a station begins in the afternoon, when a museum is still open and a
  night market soon. Google knows the hours of seven days. For a day after them, nobody checked, and the bot says so.

## Google: opening hours and restaurants

Half days work without a key for Google. They then say that nobody checked the hours, and name no restaurant. The same
happens when Google doesn't answer.

To have them, put a key for Google's Places API (New) in the env file as `GOOGLE_MAPS_API_KEY`:

- **For staging,** the [Maps Demo Key](https://developers.google.com/maps/demo-key) is free, needs no billing account and
  answers 100 questions a day. Google allows it only for tests, so only in `.env.staging`.
- **For production,** Google wants a key with a billing account. The bot stops at 1,000 questions a month, which are free.
  That holds if nothing else uses the same billing account. A half day takes three or four questions.
- **Your key is yours:** only your half days ask Google, until [you let a friend](whitelist.md#who-may-ask-google).

Google gets only the names and points of the places, and the points where hikes end.
