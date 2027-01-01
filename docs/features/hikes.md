# Hikes: `/hike`

Which hikes the bot draws, on which days, and what it can't tell you. The [README](../../README.md) shows such a message.

About 40 hikes are in Taipei and New Taipei, made of the two cities' trails. Each takes a few hours, and begins and ends at
a metro station, or at a stop with a bus all day, every day.

- **A map in the message:** the way, its stops in order, the other paths, and a line for every 20 metres up. It's a
  picture, so your phone still has it on a hill without signal, once you have opened it.
- **🗺 看路線** opens the way in BRouter, and **🚇 怎麼去** the way there in Google Maps.
- **No repeats:** a chat doesn't get any of its last 10 hikes again, unless nothing else will do.

## When: not in heavy rain, and down before dark

It draws a hike for the first of today, tomorrow and the day after that will do:

| What | The rule |
|---|---|
| Daylight | You are down half an hour before sunset. Nobody sets off before 6:00, or sooner than an hour after the draw |
| Thunder, or a warning of rain or a typhoon | It ends the hiking day, since the trails stay bad after it. You are down before it, or go on another day |
| Rain at 70% or more | It looks for dry hours on all three days first. Only if there are none, it gives a hike with rain, and says so |
| Rock and ropes | A few hikes have a note about them. They are out when rain is likely, and under any warning, also for wind |
| A forecast that it can't read | It draws no hike that goes to that city |

The forecasts and warnings are the weather office's, for the districts that the hike goes through.

**On a day that you choose, the same rules hold.** If the idea won't do then, the bot says why and shows the calendar
again. The forecast reaches about three days ahead. A hike for a later day comes without one, and says so.

## Whether the trail is open: nobody checked

Every hike says so, with a link to where you can look. The bot leaves out a hike

- that a notice named in the last two weeks: one of Taipei, of Yangmingshan National Park for the hikes that are partly in
  it, or of the scenic area around 觀音山 if it says that something is closed;
- that New Taipei's list calls closed on that day;
- that is closed for long, as far as [`places/hikes.csv`](../data.md#add-or-change-a-hike) knows.

An older notice, or a line of that list about something near the way, comes with the hike.

## The last bus home

For a hike that ends at a bus stop, the bot says when the last bus leaves its first stop, on the day of the week when
that's earliest. It comes by the hike's stop later than that.
