# Who can use the bot, and what it remembers

The bot answers its owner, and the friends and groups that the owner lets in. The owner is the one whose id is in the env
file as `OWNER_TELEGRAM_ID`.

Anybody else who presses START learns their own Telegram id and where this code is, and gets no other answer.

## `/whitelist`: let friends in

Only the owner has this command, in their private chat with the bot. It shows whom they have let in, and how to change that:

```
🔑 白名單

Ben · 123456789
👥 爬山團 · -1001234567890

[ ⬜ Ben ]
```

- **To let a friend in,** ask them to press START in the bot's chat and to send you the id that it tells them. Then send
  the bot `/whitelist 123456789`, and it tells them that they're in.
- **`/whitelist remove 123456789`** is the opposite. What they had planned stays, for when they come back.
- **A friend has plans of their own,** and their own last stations, hikes and language. Nobody sees another's.
- **A group is in once the owner has used the bot there,** and then everyone in it can use it. Friends can't let in others.

## Who may ask Google

Only the owner's half days ask [Google](half-days.md#google-opening-hours-and-restaurants), until they tap a friend's name
on that list. ⬜ then turns to ✅. The others' half days say that nobody checked the hours. In a group, it's whoever wrote
or tapped that counts.

## In a group

Send `/draw@its_name`, as Telegram's menu of commands does. Without the name, Telegram gives it to the bot only if that was
the last bot to write there. Leave the bot's privacy mode on, as BotFather sets it: Telegram then gives it only the
commands and the replies to it, and not what people say to each other.

## What it remembers

- each chat's last 20 stations and 10 hikes;
- its plans, until 30 days after their day, and for good those that you say came true;
- which of its own messages lists the plans;
- each person's language;
- the ids of those whom the owner let in, and who of them may ask Google.

Nothing else of anybody: no names, no messages, not who planned or went, and not where you are. Besides that, it counts
its questions to Google, and keeps Telegram's name for each map that it has sent. Its log has the id of a chat that isn't
let in, so that the owner sees that somebody tried.

It copies all of that [every night](../operations.md#the-database), so what it has forgotten is still in the older copies
until they are deleted.

It writes first only to tell a friend that they're in. Google gets only the names and points of the places, and the points
where hikes end. LINE gets a plan only when you send it.
