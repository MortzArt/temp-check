import { device } from "@shared/device";
import { loadValues, type SettingsValues } from "@shared/settings";
import manifest from "./appmeta/manifest.json";

/** The name the app draws under; the device clears elements by this id. */
const APP = manifest.id;

const WHITE = "#FFFFFFFF";
const GRAY = "#8A8F9CFF";
const DIM = "#3A3D45FF";

/** Moods 1..5, worst to best. Their faces move in animations/moods.anim (tools/make_motion.py), drawn from the ones of tools/make_faces.py. */
const MOODS = [
  { label: "Awful", color: "#FF3B30FF" },
  { label: "Bad", color: "#FF8A00FF" },
  { label: "Okay", color: "#FFD000FF" },
  { label: "Good", color: "#9BE000FF" },
  { label: "Great", color: "#00D26AFF" },
] as const;
const mood = (n: number) => MOODS[n - 1]!;

const LOG_KEY = "log";
/** Days of history kept on the bar: a year (about 4 KB), so report/ on a computer can sync it now and then and keep the rest. */
const KEEP_DAYS = 366;
/**
 * Lengths of the one-shot sections of animations/moods.anim, in ms (frames / 25 fps), from tools/make_motion.py:
 * a face pops in when the wheel reaches it, and the saved mood's acknowledgement plays before the home screen.
 */
const ENTER_MS = 320;
const SAVED_MS = 1500;
const CHIME = "shared/sounds/calendar_event_starts.snd";
const WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

// ------------------------------------------------------------------------------------------------------- data

/** Mood per day, by day key "YYYYMMDD". */
type Log = Record<string, number>;

const pad = (n: number) => String(n).padStart(2, "0");
const dayKey = (d: Date) => `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}`;
const daysAgo = (n: number) => {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return d;
};

/** Stored as "20261203:4,20261204:5": one short string, written only when a mood is saved. */
function loadLog(): Log {
  const log: Log = {};
  for (const part of (localStorage.getItem(LOG_KEY) ?? "").split(",")) {
    const [day, value] = part.split(":");
    const n = Number(value);
    if (day && n >= 1 && n <= 5) log[day] = n;
  }
  return log;
}

function saveLog(log: Log): void {
  const days = Object.keys(log).sort().slice(-KEEP_DAYS);
  localStorage.setItem(LOG_KEY, days.map((d) => `${d}:${log[d]}`).join(","));
}

/** Days in a row with a mood, counting back from today (or from yesterday while today is still open). */
function streak(log: Log): number {
  let n = 0;
  for (let i = log[dayKey(new Date())] ? 0 : 1; log[dayKey(daysAgo(i))]; i++) n++;
  return n;
}

type Settings = { remind: boolean; remindAt: string; sound: boolean };

function readSettings(values: SettingsValues | null): Settings {
  const at = typeof values?.remind_at === "string" && /^\d\d:\d\d$/.test(values.remind_at) ? values.remind_at : "20:00";
  return { remind: values?.remind !== false, remindAt: at, sound: values?.sound !== false };
}

const minuteOfDay = (hhmm: string) => Number(hhmm.slice(0, 2)) * 60 + Number(hhmm.slice(3, 5));

// ------------------------------------------------------------------------------------------------------- drawing

type Element = Record<string, unknown> & { id: string };

/**
 * Sends only the elements that changed since the last frame and removes the ones that are gone. One request runs at
 * a time; a frame asked for meanwhile replaces any frame still waiting.
 */
function createScreen() {
  const shown = new Map<string, string>();
  let busy = false;
  let next: { elements: Element[]; led?: string } | null = null;

  /** Set after a short Back: firmware 1.3.1 has cleared the screen by then, 1.5.1 has not. Either way, start clean. */
  let stale = false;

  async function clearAll(): Promise<void> {
    // Refused (409) on 1.5.1 while a BUSY or CUSTOM timer runs: the draw that follows still goes ahead.
    await device.DisplayClear({ application_name: APP }).catch((err: unknown) => console.error(`${APP}: clear: ${errorText(err)}`));
  }

  async function send(elements: Element[], led?: string): Promise<void> {
    if (stale) {
      stale = false;
      shown.clear();
      await clearAll();
    }
    const changed = elements.filter((e) => shown.get(e.id) !== JSON.stringify(e));
    const present = new Set(elements.map((e) => e.id));
    const gone = [...shown.keys()].filter((id) => !present.has(id));
    if (led && changed.length === 0 && elements.length > 0) changed.push(elements[0]!);
    try {
      if (gone.length > 0) await device.DisplayClear({ application_name: APP, element_ids: gone });
      if (changed.length > 0) await draw(changed, led);
    } catch (err) {
      // The screen is not what was sent (an id already gone, say): start from a clean one.
      console.error(`${APP}: redrawing everything: ${errorText(err)}`);
      await clearAll();
      await draw(elements, led);
    }
    shown.clear();
    for (const e of elements) shown.set(e.id, JSON.stringify(e));
  }

  function draw(elements: Element[], led?: string) {
    const request = { application_name: APP, priority: 50, elements, ...(led ? { led_notification_color: led } : {}) };
    // busy-lib's types are stricter about optional fields than the firmware; these shapes follow the firmware.
    return device.DisplayDraw(request as never);
  }

  return {
    async show(elements: Element[], led?: string): Promise<void> {
      next = { elements, led: led ?? next?.led };
      if (busy) return;
      busy = true;
      while (next) {
        const frame: { elements: Element[]; led?: string } = next;
        next = null;
        await send(frame.elements, frame.led).catch((err: unknown) => console.error(`${APP}: ${errorText(err)}`));
      }
      busy = false;
    },
    /** The next frame clears the screen and sends every element again. */
    reset(): void {
      stale = true;
    },
  };
}

const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

type Mode = "home" | "ask" | "saved";
type View = {
  mode: Mode;
  pick: number;
  log: Log;
  settings: Settings;
  /** The picked face is popping in (the wheel just reached it). */
  entering: boolean;
  /** The reminder time has passed and today is still not logged. */
  overdue: boolean;
};

/** Which part of animations/moods.anim the face plays now. */
function faceSection(v: View, today: number | undefined): { section: string; loop: boolean } {
  if (v.mode === "saved") return { section: `saved_${v.pick}`, loop: false };
  if (v.mode === "ask") return v.entering ? { section: `enter_${v.pick}`, loop: false } : { section: `idle_${v.pick}`, loop: true };
  if (today) return { section: `idle_${today}`, loop: true };
  return { section: v.overdue ? "ask" : "none", loop: true };
}

const text = (id: string, value: string, font: string, color: string, x: number, y: number, extra: object = {}): Element => ({
  id,
  type: "text",
  text: value,
  font,
  color,
  x,
  y,
  align: "top_left",
  ...extra,
});

const rect = (id: string, x: number, y: number, width: number, height: number, color: string, extra: object = {}): Element => ({
  id,
  type: "rectangle",
  x,
  y,
  width,
  height,
  fill: "solid",
  fill_colors: [color],
  border_width: 0,
  ...extra,
});

/** Front display, 72x16 in color: the face on the left, the word and a hint beside it. */
function front(v: View): Element[] {
  const today = v.log[dayKey(new Date())];
  // The firmware plays the face's motion at 25 fps; the app only says which section.
  // A drawn animation keeps playing what it started with, so a new section gets a new id: the old face is cleared, the new one starts.
  const motion = faceSection(v, today);
  const face: Element = { id: `face_${motion.section}`, type: "animation", path: "animations/moods.anim", ...motion, x: 0, y: 0 };
  const X = 19;

  if (v.mode === "ask") {
    const dots = MOODS.map((m, i) => rect(`dot${i}`, X + 1 + i * 5, 13, 3, 2, i + 1 === v.pick ? m.color : DIM));
    return [face, text("label", mood(v.pick).label, "bold", mood(v.pick).color, X, -2), ...dots];
  }
  if (v.mode === "saved") {
    return [face, text("label", mood(v.pick).label, "bold", mood(v.pick).color, X, -2), text("hint", "SAVED!", "tiny", WHITE, X, 10)];
  }
  if (today) {
    return [face, text("label", mood(today).label, "bold", mood(today).color, X, -2), text("hint", streakText(v.log), "tiny", GRAY, X, 10)];
  }
  return [face, text("label", "Today?", "bold", WHITE, X, -2), text("hint", "OK TO LOG", "tiny", GRAY, X, 10)];
}

function streakText(log: Log): string {
  const n = streak(log);
  return n > 1 ? `${n} DAY STREAK` : "TODAY";
}

/** Back display, 160x80 in gray (the right 12 px are the firmware's status bar): the last 7 days as bars. */
function back(v: View): Element[] {
  const on = { display: "back" };
  const center = { display: "back", align: "top_mid" };
  const today = v.log[dayKey(new Date())];
  const title = v.mode === "ask" ? "How was today?" : today ? `Today: ${mood(today).label}` : "Not logged yet";
  const hint =
    v.mode === "ask"
      ? "WHEEL pick   OK save   BACK later"
      : v.settings.remind
        ? `Asks daily at ${v.settings.remindAt}`
        : "Reminder off - OK to log";
  const elements: Element[] = [text("b_title", title, "normal", WHITE, 74, 0, center), text("b_hint", hint, "tiny", GRAY, 74, 13, center)];

  const BOTTOM = 66;
  for (let i = 0; i < 7; i++) {
    const day = daysAgo(6 - i);
    const value = v.log[dayKey(day)];
    const x = 4 + i * 20;
    const color = i === 6 ? WHITE : GRAY;
    const height = value ? value * 7 : 1;
    elements.push(rect(`b_bar${i}`, x + 4, BOTTOM - height, 12, height, value ? color : DIM, on));
    elements.push(text(`b_day${i}`, WEEKDAYS[day.getDay()]!, "tiny", color, x + 10, 69, center));
  }
  return elements;
}

// ------------------------------------------------------------------------------------------------------- the app

/**
 * Entry point, called at the end of the file: the device runs this script from top to bottom and starts nothing by itself.
 */
function main(): void {
  const screen = createScreen();
  let settings = readSettings(null);
  let log = loadLog();
  let mode: Mode = "home";
  let pick = 3;
  let ready = false;
  let stopped = false;
  /** The day the reminder already asked, so ignoring it with Back does not bring it straight back. */
  let askedOn = "";
  let tick: ReturnType<typeof setTimeout> | undefined;
  let savedTimer: ReturnType<typeof setTimeout> | undefined;
  let entering = false;
  let enterTimer: ReturnType<typeof setTimeout> | undefined;

  const report = (err: unknown) => console.error(`${APP}: ${errorText(err)}`);

  function render(led?: string): void {
    if (stopped || !ready) return;
    const now = new Date();
    const overdue = settings.remind && !log[dayKey(now)] && now.getHours() * 60 + now.getMinutes() >= minuteOfDay(settings.remindAt);
    const view: View = { mode, pick, log, settings, entering, overdue };
    void screen.show([...front(view), ...back(view)], led);
  }

  /** The picked face pops in, then rests in its idle loop. */
  function popIn(): void {
    entering = true;
    if (enterTimer !== undefined) clearTimeout(enterTimer);
    enterTimer = setTimeout(() => {
      enterTimer = undefined;
      entering = false;
      render();
    }, ENTER_MS);
  }

  function ask(prompted: boolean): void {
    mode = "ask";
    pick = log[dayKey(new Date())] ?? 3;
    popIn();
    render(prompted ? WHITE : undefined);
    if (prompted && settings.sound) void device.AudioPlay({ application_name: APP, stock_path: CHIME } as never).catch(report);
  }

  function save(): void {
    log[dayKey(new Date())] = pick;
    saveLog(log);
    console.log(`${APP}: saved ${mood(pick).label} for ${dayKey(new Date())}`);
    mode = "saved";
    render(mood(pick).color);
    savedTimer = setTimeout(() => {
      savedTimer = undefined;
      mode = "home";
      render();
    }, SAVED_MS);
  }

  function checkReminder(): void {
    const now = new Date();
    const today = dayKey(now);
    if (!settings.remind || mode !== "home" || log[today] || askedOn === today) return;
    if (now.getHours() * 60 + now.getMinutes() >= minuteOfDay(settings.remindAt)) {
      askedOn = today;
      ask(true);
    }
  }

  /** Wakes once a minute, on the minute: the reminder time, and the new day at midnight. */
  function scheduleTick(): void {
    tick = setTimeout(() => {
      tick = undefined;
      if (stopped) return;
      checkReminder();
      render();
      scheduleTick();
    }, 60000 - (Date.now() % 60000) + 50);
  }

  function quit(): void {
    stopped = true;
    if (tick !== undefined) clearTimeout(tick);
    if (savedTimer !== undefined) clearTimeout(savedTimer);
    if (enterTimer !== undefined) clearTimeout(enterTimer);
    // The handler calling quit() is the last handle: detach it once that callback has returned.
    setTimeout(unbind, 0);
  }

  const unbind = listen("input", (event) => {
    if (stopped || !ready) return;
    if (event.key === "encoder") {
      if (mode === "ask") {
        const next = Math.min(5, Math.max(1, pick + event.delta));
        if (next !== pick) {
          pick = next;
          popIn();
          render();
        }
      } else if (mode === "home") {
        ask(false);
      }
      return;
    }
    if (event.action !== "short") return;
    if (event.key === "ok" || event.key === "start") {
      if (mode === "ask") save();
      else if (mode === "home") ask(false);
    } else if (event.key === "back") {
      // Firmware 1.3.1 clears the app's screen on a short Back.
      screen.reset();
      if (mode === "ask") {
        mode = "home";
        render();
      } else {
        quit();
      }
    }
  });

  void loadValues()
    .then((values) => {
      settings = readSettings(values);
    })
    .catch(report)
    .finally(() => {
      if (stopped) return;
      ready = true;
      render();
      checkReminder();
      scheduleTick();
    });
}

main();
