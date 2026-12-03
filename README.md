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

- **Daily reminder**: Ask for today's mood at the time below while the app is open. Default: on.
- **Ask at**: When to ask, if today's mood is not logged yet. Default: 20:00.
- **Chime when asking**: Default: on.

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
