# Operations

How to start, update and watch the bot, how to go back, where the backups are, and what to do when it doesn't answer.

There are two copies, each with a bot, an env file and a database of its own. One token works for one program at a time,
so never give both the same.

| | Production | Staging, the rehearsal |
|---|---|---|
| Compose file | `docker-compose.yml` | `docker-compose.staging.yml` |
| Env file | `.env.production` | `.env.staging` |
| Image | `adventopia:latest` | `adventopia:candidate` |
| Database, a Docker volume | `adventopia-data` | `adventopia-data-staging` |
| After a crash or a reboot | Comes back with Docker | Stays down |

The commands below are for production. For staging, write `docker compose -f docker-compose.staging.yml` instead of
`docker compose`.

## Start or update it

```
git pull --ff-only
docker compose build --build-arg "REVISION=$(git describe --always --dirty)"
docker compose up -d --wait --wait-timeout 90
```

The last command waits until Telegram answers the bot, and then says `Healthy`. After a change in the env file, it alone
is enough. What people wrote while the bot was down gets no answer.

## See how it is

```
docker compose ps
docker compose logs --tail 50
```

It's `healthy` while Telegram has answered it within the last minute. Its first line in the log says how many stations
and hikes it has, whether it has a key for Google, and how many are on the whitelist.

To see which commit runs, look for `org.opencontainers.image.revision` in this:

```
docker image inspect adventopia:latest --format "{{json .Config.Labels}}"
```

## When something is wrong

| The log says | What it means |
|---|---|
| `TELEGRAM_BOT_TOKEN is empty`, or `Telegram doesn't know this TELEGRAM_BOT_TOKEN` | Put the token from @BotFather in the env file, and start it again |
| `OWNER_TELEGRAM_ID is empty` | Nobody can use it. Press START in its chat, put the id that it tells you in the env file, and start it again |
| `The owner's menu has no /whitelist until the next start` | The owner had never pressed START. Press it, and restart the bot |
| `Can't read https://…` | The weather office or a page of notices didn't answer. It asks again after a minute, and meanwhile uses what it read up to 40 minutes ago. Without a forecast it draws no hike in that city |
| `Google isn't asked` | The month's free questions are used up. Half days go on without opening hours |
| `No copy of the database` | The disk may be full. The bot goes on, and tries again after an hour |
| `Chat … isn't on the whitelist` | Somebody tried the bot. Nothing to do |
| `NetworkError`, once | Telegram was away for a moment. It tries again by itself |

## Go back

```
git switch --detach <an older commit>
```

Then build and start it with the two `docker compose` commands above, without `git pull`. The database stays as it is: an
older version doesn't touch a table that it doesn't know. `git switch main` brings you forward again.

## The database

It's one SQLite file in the volume, `/data/adventopia.db`, with the chats' plans, what they have done, and the whitelist.
Everything else is in the image.

**The bot copies it every night,** in the first hour after midnight, or at its next start if it was off then. The copies are
in the same volume, as `/data/backups/adventopia-20270102.db`, each checked before it gets its name. The newest 14 stay.
The log names each new one, and says `No copy of the database` when it couldn't make one. It then tries again every hour.

**They are on the same disk,** so they help after a mistake, not after a lost disk. `docker compose down` keeps the volume,
and `docker compose down -v` deletes it with all the copies. To bring them to another disk:

```
docker compose cp bot:/data/backups/. <a folder on another disk>
```

They hold the Telegram ids of everyone who uses the bot. Never put one in the repo.

### Go back to a copy

What people planned since then is lost. First see which copies there are:

```
docker compose exec bot ls /data/backups
```

Then put the name of one in the second line, in place of this one:

```
docker compose stop
docker compose run --rm --entrypoint sh bot -c "cp /data/backups/adventopia-20270102.db /data/adventopia.db && rm -f /data/adventopia.db-journal"
docker compose up -d --wait --wait-timeout 90
```
