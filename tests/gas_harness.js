// Runs tools/TVCalendar.gs under Node with a fake Google Calendar, for
// tests/test_gcal.py. stdin: {"script": path, "secret": s, "requests": [...],
// "preload": [{title, date, tag?}]}. stdout: {"responses": [...], "events": [...],
// "calendars": n}
const fs = require('fs');
const vm = require('vm');

const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const calendars = {};
let nextId = 0;

class Ev {
  constructor(cal, title, date, description) {
    this.cal = cal; this.title = title; this.date = date; this.description = description || '';
    this.tags = {}; this.reminders = true; this.id = 'e' + (++nextId);
  }
  getTag(k) { return this.tags[k] || null; }
  setTag(k, v) { this.tags[k] = v; }
  removeAllReminders() { this.reminders = false; }
  isAllDayEvent() { return true; }
  getAllDayStartDate() { return new Date(this.date + 'T00:00:00Z'); }
  setAllDayDate(d) { this.date = d.toISOString().slice(0, 10); }
  getTitle() { return this.title; }
  setTitle(t) { this.title = t; }
  getDescription() { return this.description; }
  setDescription(d) { this.description = d; }
  deleteEvent() { this.cal.events = this.cal.events.filter((e) => e !== this); }
}

class Cal {
  constructor(name) { this.name = name; this.id = 'cal' + (++nextId); this.events = []; }
  getId() { return this.id; }
  getName() { return this.name; }
  setDescription() {}
  getEvents(start, end) {
    const lo = start.toISOString().slice(0, 10), hi = end.toISOString().slice(0, 10);
    return this.events.filter((e) => e.date >= lo && e.date < hi);
  }
  createAllDayEvent(title, date, opts) {
    const ev = new Ev(this, title, date.toISOString().slice(0, 10), (opts || {}).description);
    this.events.push(ev);
    return ev;
  }
}

const props = {};
const ctx = vm.createContext({
  JSON,
  Session: {getScriptTimeZone: () => 'UTC'},
  Utilities: {
    parseDate: (iso) => new Date(iso + 'T00:00:00Z'),
    formatDate: (d) => d.toISOString().slice(0, 10),
    sleep: () => {},
  },
  CalendarApp: {
    Color: {PURPLE: 'purple'},
    getCalendarById: (id) => calendars[id] || null,
    createCalendar: (name) => { const c = new Cal(name); calendars[c.id] = c; return c; },
  },
  PropertiesService: {getScriptProperties: () => ({
    getProperty: (k) => (k in props ? props[k] : null),
    setProperty: (k, v) => { props[k] = v; },
  })},
  LockService: {getScriptLock: () => ({waitLock() {}, releaseLock() {}})},
  ContentService: {
    MimeType: {JSON: 'json'},
    createTextOutput: (s) => ({text: s, setMimeType() { return this; }}),
  },
});
const code = fs.readFileSync(input.script, 'utf8').replace('__SECRET__', input.secret);
vm.runInContext(code, ctx);

const responses = [];
for (const step of input.requests) {
  if (step.deleteCalendar) { for (const k in calendars) delete calendars[k]; continue; }
  if (step.addOwn) {
    const cal = Object.values(calendars)[0];
    cal.events.push(new Ev(cal, step.addOwn.title, step.addOwn.date));
    continue;
  }
  const res = ctx.doPost({postData: {contents: JSON.stringify(step)}});
  responses.push(JSON.parse(res.text));
}
const events = [];
for (const c of Object.values(calendars)) {
  for (const e of c.events) {
    events.push({title: e.title, date: e.date, description: e.description,
                 tag: e.getTag('tvc'), reminders: e.reminders});
  }
}
events.sort((a, b) => (a.date + a.title).localeCompare(b.date + b.title));
process.stdout.write(JSON.stringify({responses, events, calendars: Object.keys(calendars).length}));
