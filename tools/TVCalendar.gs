/**
 * TV Calendar -> Google Calendar bridge (runs in YOUR Google account).
 *
 * The PC app (tv_calendar/sync/gcal.py) sends the day's events here once a
 * day; this script makes the "TV Calendar" calendar match them. It only ever
 * touches events it tagged itself, so anything you add by hand stays.
 *
 * Setup: script.google.com > New project > paste this whole file >
 * Deploy > New deployment > type "Web app" > Execute as "Me",
 * Who has access "Anyone" > Deploy > Authorize > copy the Web app URL.
 * (The secret below keeps everyone else out: without it nothing happens.)
 */
const SECRET = '__SECRET__';
const TAG = 'tvc';

function doPost(e) {
  let req;
  try {
    req = JSON.parse(e.postData.contents);
  } catch (err) {
    return out_({ok: false, error: 'bad request'});
  }
  if (!req || req.secret !== SECRET) return out_({ok: false, error: 'wrong secret'});
  if (req.action === 'ping') return out_({ok: true, pong: true});
  const lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    return out_(sync_(req));
  } catch (err) {
    return out_({ok: false, error: String(err)});
  } finally {
    lock.releaseLock();
  }
}

function doGet() {
  return out_({ok: true, service: 'tv-calendar'});
}

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
      .setMimeType(ContentService.MimeType.JSON);
}

const TZ = Session.getScriptTimeZone();

function day_(iso) {
  return Utilities.parseDate(iso, TZ, 'yyyy-MM-dd');
}

function iso_(d) {
  return Utilities.formatDate(d, TZ, 'yyyy-MM-dd');
}

/** Our own calendar: remembered by id, created on first use (or if deleted). */
function calendar_(name) {
  const props = PropertiesService.getScriptProperties();
  const id = props.getProperty('calendarId');
  let cal = id ? CalendarApp.getCalendarById(id) : null;
  if (!cal) {
    cal = CalendarApp.createCalendar(name, {timeZone: TZ, color: CalendarApp.Color.PURPLE});
    cal.setDescription('Episodes, movies and games from TV Calendar Tracker. ' +
        'Updated by the app once a day.');
    props.setProperty('calendarId', cal.getId());
  }
  return cal;
}

function sync_(req) {
  const cal = calendar_(req.calendar || 'TV Calendar');
  const start = day_(req.start);
  const end = day_(req.end);
  end.setDate(end.getDate() + 2);

  // What the calendar holds now (ours only), de-duplicated.
  const have = {};
  cal.getEvents(start, end).forEach(function (ev) {
    const k = ev.getTag(TAG);
    if (!k) return;                        // yours: never touched
    if (have[k]) { ev.deleteEvent(); return; }
    have[k] = ev;
  });

  const want = {};
  (req.events || []).forEach(function (w) { want[w.key] = w; });

  let added = 0, updated = 0, removed = 0;
  Object.keys(want).forEach(function (k) {
    const w = want[k];
    const ev = have[k];
    if (!ev) {
      const created = cal.createAllDayEvent(w.title, day_(w.date), {description: w.description});
      created.setTag(TAG, k);
      created.removeAllReminders();
      added++;
      Utilities.sleep(120);                // stay under Calendar's burst limits
      return;
    }
    const sameDay = ev.isAllDayEvent() && iso_(ev.getAllDayStartDate()) === w.date;
    const sameTitle = ev.getTitle() === w.title;
    const sameText = (ev.getDescription() || '') === w.description;
    if (sameDay && sameTitle && sameText) return;
    if (!sameDay) ev.setAllDayDate(day_(w.date));
    if (!sameTitle) ev.setTitle(w.title);
    if (!sameText) ev.setDescription(w.description);
    updated++;
  });
  Object.keys(have).forEach(function (k) {
    if (!want[k]) { have[k].deleteEvent(); removed++; }
  });
  return {ok: true, added: added, updated: updated, removed: removed,
          total: Object.keys(want).length, calendar: cal.getName()};
}
