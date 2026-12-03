<!-- Made by BUSY Bar Emulator from catalog.json. Edit it freely: once you change it, it is yours and is not made again. -->

# Temp Check

A daily mood check-in for BUSY Bar. At a time you choose, Temp Check asks how your day went: pick one of five moods, each with its own emoji face, and watch your week on the back screen.

<img src="screenshots/front-1@8x.png" width="576" alt="Temp Check, the front display">
<img src="screenshots/front-2@8x.png" width="576" alt="Temp Check, the front display">
<img src="screenshots/back-1@8x.png" width="480" alt="Temp Check, the back display">
<img src="screenshots/back-2@8x.png" width="480" alt="Temp Check, the back display">

## How to use

- **Start**: Same as a wheel press
- **Wheel turn**: Picks a mood: Awful, Bad, Okay, Good or Great
- **Wheel press**: Saves the mood, or opens the picker to log or change today
- **Back**: Leaves the picker without saving, or quits the app

Set the reminder time and the chime in the app's settings, on the BUSY Bar or in its web page. Keep the app open and it asks at that time, with a chime, if today is not logged yet. The front shows today's mood and your streak; the back shows the last seven days.

The faces are alive: they blink and fidget (Awful's tear rolls, Great bounces), each one pops in as the wheel reaches it, saving gets a reaction to match the mood (confetti for Great, a little heart for Awful), and once the reminder time has passed the "?" face hops to ask. The motion is in `src/animations/moods.anim`, drawn by `tools/make_motion.py` and packed with the BUSY Bar firmware's seq2anim encoder.

![Picking and saving a mood](media/pick-and-save.gif)

## Settings

Change them in the BUSY Bar's local web interface.

- **Daily reminder**: Ask for today's mood at the time below while the app is open. Default: on. Its description also points here, to the mood report.
- **Ask at**: When to ask, if today's mood is not logged yet. Default: 20:00.
- **Chime when asking**: Default: on.

## Mood report on your computer

The bar keeps a year of moods. A small program in this repository copies them to your computer and shows your whole history on a web page: a calendar, the average mood by week or month, how often each mood comes up, and each day of the week. Every day it has copied stays on your computer, even after the bar drops it.

To set it up:

1. Install [Node.js](https://nodejs.org) 18 or newer. Nothing else is needed.
2. Download this repository: on GitHub, press **Code**, then **Download ZIP**, and unzip it. Only the `report` folder is used.
3. Open a terminal in the unzipped folder and start the report, for the way your bar is connected:

   ```sh
   node report/server.mjs                                       # a BUSY Bar on USB
   node report/server.mjs --bar 192.168.1.42 --key <password>   # a BUSY Bar on Wi-Fi
   node report/server.mjs --bar 127.0.0.1:8640                  # BUSY Bar Emulator
   ```

   On Wi-Fi, put your bar's own IP address in place of `192.168.1.42`: it is on the **Network** page of the bar's web interface. `--key` is the HTTP API password, if you set one there; leave it out if not.
4. Open http://localhost:8787 in your browser. The page syncs when it opens and when you press **Sync now**. **Download CSV** gives you every day as a spreadsheet.

Leave the terminal open while you use the page; close it to stop the report. Start it again the same way next time.

- The moods are kept in `~/.temp-check/moods.json` (`--data <file>` to keep them elsewhere).
- `--once` syncs without starting the page, for a scheduled job.
- The page is only served on your computer (127.0.0.1). The only request it makes is to the bar.
- Sync at least once a year, or the oldest days will be gone from the bar before they are copied.

## Build and install

```sh
npm ci
npm run build         # dist/dev.mortzart.tempcheck.tgz
npm run app:install   # on a BUSY Bar connected over USB
```

Or open the folder in BUSY Bar Emulator and press Refresh.

## License

MIT: see [LICENSE](LICENSE).

Made for [BUSY Bar](https://busy.app).
