# The places and the hikes: updates, sources and licences

How the bot's data is made and kept fresh, how you rate a place or add a hike, and whose data it is.

The data is in the repo and gets into the image, so the bot needs no database of places. Two tables hold what only a
person can say, and the scripts in `places/` measure the rest:

| You write | The script | It makes |
|---|---|---|
| `places/review.csv` | [`places/build.py`](../places/build.py) | `src/adventopia/places.json` |
| `places/hikes.csv` | [`places/hikes.py`](../places/hikes.py), then [`places/maps.py`](../places/maps.py) | `src/adventopia/hikes.json`, and a picture of each hike in `src/adventopia/maps/` |

Never change the `.json` files by hand: the next run writes them again.

## Every month, by itself

GitHub makes the data again on the first of every month, with [`data.yml`](../.github/workflows/data.yml). If a place
closed, opened again or is new, or a hike's bus or trail changed, it opens a pull request that says so. A hike whose bus
or trail no longer works is left out until it does again. New sights come with 0 stars, so they aren't shown until you
rate them.

- To let it open pull requests: Settings > Actions > General > "Allow GitHub Actions to create and approve pull
  requests".
- To start it now: `gh workflow run data.yml`
- It waits while its last pull request is open. After 60 days without any change in the repo, GitHub stops it, and
  `gh workflow enable data.yml` starts it again.

## By hand

You need this after a change to one of the two tables. It takes three or four minutes, and needs Docker:

```
uv run --no-sync python places/build.py --fresh
uv run --no-sync python -m places.hikes
```

The first command downloads the newest data, measures the walks, and lists the sights that nobody has rated yet. The
second measures the hikes on the same map: how far, how steep, how long, and how often the buses come. With `--fresh` it
downloads the trails and the buses again too. Last, it draws the pictures of the hikes that changed.

The downloads stay in `.cache/`, which takes 1.7 GB. Commit the table together with what the scripts made of it.

### Rate a place

Put its stars in `places/review.csv`, which opens in Excel, and run the first command again without `--fresh`. The top of
[`places/build.py`](../places/build.py) explains the columns:

- **3** for a place that is worth the trip by itself, **2** for one that is good to see when you're there, and **0** for
  one that is left out, with the reason in the note.
- Chance draws a station with one 3, or with two 2s.

### Add or change a hike

Each row of `places/hikes.csv` joins a few of the cities' trails into a hike. The top of
[`places/hikes.py`](../places/hikes.py) explains the columns. The script writes nothing, and says why, if

- the map or the tourism database calls a trail closed, or the map calls it hard to find;
- a point is off the paths;
- a bus doesn't make the ride every day until the evening;
- the way has a rope or a climb, and the hike has no note about it.

A hike outside Taipei and the sheets in `places/terrain-newtaipei.zip` also needs more of the terrain model.

## Sources and licences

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

The pictures of the hikes, in `src/adventopia/maps/`, are made from OpenStreetMap and the Interior Ministry's terrain
model, and say so. Their letters are Google's and Adobe's
[Noto Sans TC](https://github.com/notofonts/noto-cjk), under the SIL Open Font License.

While it runs, the bot also reads the forecasts and the warnings of the 中央氣象署
([open data](https://opendata.cwa.gov.tw)), and the [notices](https://www.geo.gov.taipei/) of the 大地工程處. Of all these
government sources: 此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，
得利用之。政府資料開放授權條款：https://data.gov.tw/license

For the hikes in Yangmingshan National Park, it also reads the [notices](https://www.ymsnp.gov.tw/ch/titlelist/news)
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
names are this project's own choice.
