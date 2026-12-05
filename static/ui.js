// Small DOM and formatting helpers for the dashboard.
// el() only ever creates text nodes for content, so transcript or model text can never inject HTML.

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "dataset") Object.assign(node.dataset, value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

const pad = (number) => String(number).padStart(2, "0");

// Recording times keep the zone the recorder sent (2026-12-01T10:05:00+05:30). The date and clock are
// read from the string itself, so a meeting at 10:05 in Kolkata shows 10:05 on any laptop.
export function localParts(iso) {
  const [, date, time] = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/) ?? [];
  return { date, time };
}

const dayFormat = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

function todayText() {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function shiftDays(date, days) {
  const moment = new Date(`${date}T00:00:00Z`);
  moment.setUTCDate(moment.getUTCDate() + days);
  return moment.toISOString().slice(0, 10);
}

export function dayLabel(date) {
  const today = todayText();
  if (date === today) return "Today";
  if (date === shiftDays(today, -1)) return "Yesterday";
  return dayFormat.format(new Date(`${date}T00:00:00Z`));
}

export function stamp(ms) {
  const seconds = Math.floor((ms || 0) / 1000);
  return `${pad(Math.floor(seconds / 60))}:${pad(seconds % 60)}`;
}

export function length(ms) {
  if (ms === null || ms === undefined) return "";
  const seconds = Math.round(ms / 1000);
  return `${Math.floor(seconds / 60)}:${pad(seconds % 60)}`;
}

export const titleOf = (recording) => recording.title || `Clip from ${recording.device_id}`;

const STATUS_TEXT = {
  queued: "Waiting to transcribe",
  transcribing: "Transcribing…",
  analysing: "Finding action items…",
};

export function statusText(recording) {
  if (recording.status === "failed") return `Could not process: ${recording.error || "unknown error"}`;
  if (recording.error) return recording.error; // the transcript is fine, the analysis is not
  return STATUS_TEXT[recording.status] ?? "";
}
