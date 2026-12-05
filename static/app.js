// Dashboard: polls the recording list, routes by the URL hash (#/r/<id>?t=<ms>, #/search?q=<text>, #/ask),
// keeps the transcript in step with the audio, and runs the chat whose answers link to the moments they cite.
import { el, localParts, dayLabel, stamp, length, titleOf, statusText } from "./ui.js";

const POLL_MS = 4000;
const SEARCH_DELAY_MS = 250;
const WIDE = window.matchMedia("(min-width: 900px)");
const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)");

const shell = document.querySelector(".shell");
const listNode = document.getElementById("recording-list");
const reader = document.getElementById("reader");
const searchInput = document.getElementById("search-input");
const player = document.getElementById("player");

const state = { recordings: null, listKey: "", listError: null, open: null, lines: [], activeLine: null, chat: [] };

const ASK_EXAMPLES = ["What do I need to do this week?", "Which meetings are coming up?", "Who did I talk to yesterday?"];

async function getJSON(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
  return response.json();
}

function route() {
  const [path, query = ""] = location.hash.slice(1).split("?");
  const params = new URLSearchParams(query);
  if (path.startsWith("/r/")) {
    return { view: "recording", id: decodeURIComponent(path.slice(3)), at: Number(params.get("t") ?? NaN) };
  }
  if (path === "/search") return { view: "search", q: params.get("q") ?? "" };
  if (path === "/ask") return { view: "ask" };
  if (path === "/saved") return { view: "saved" };
  if (path === "/orders") return { view: "orders" };
  return { view: "list" };
}

const recordingLink = (id, atMs) => `#/r/${encodeURIComponent(id)}${Number.isFinite(atMs) ? `?t=${atMs}` : ""}`;

function render() {
  const current = route();
  shell.dataset.view = current.view;
  document.getElementById("ask-link").toggleAttribute("aria-current", current.view === "ask");
  document.getElementById("saved-link").toggleAttribute("aria-current", current.view === "saved");
  document.getElementById("orders-link").toggleAttribute("aria-current", current.view === "orders");
  renderList();
  if (current.view === "recording") openRecording(current.id, current.at);
  else if (current.view === "search") showSearch(current.q);
  else if (current.view === "ask") showAsk();
  else if (current.view === "saved") showSaved();
  else if (current.view === "orders") showOrders();
  else showHome();
}

/* Recording list */

function renderList() {
  if (state.listError) {
    listNode.replaceChildren(notice("Can't reach the server.",
      "Check that python -m app is still running, then try again.",
      el("button", { class: "pill", type: "button", onclick: refreshList }, "Try again")));
    return;
  }
  if (state.recordings === null) {
    listNode.replaceChildren(el("p", { class: "muted list-note" }, "Loading recordings…"));
    return;
  }
  if (state.recordings.length === 0) {
    listNode.replaceChildren(notice("No recordings yet.",
      "Clips from the recorder show up here a few seconds after they upload."));
    return;
  }
  const openId = route().id;
  const days = new Map();
  for (const recording of state.recordings) {
    const { date } = localParts(recording.recorded_at);
    if (!days.has(date)) days.set(date, []);
    days.get(date).push(recording);
  }
  listNode.replaceChildren(...[...days].map(([date, recordings]) =>
    el("section", { class: "day" },
      el("h2", { class: "day-label" }, dayLabel(date)),
      el("ul", { role: "list" }, recordings.map((recording) =>
        el("li", {}, recordingRow(recording, recording.id === openId)))))));
}

function recordingRow(recording, isOpen) {
  const status = statusText(recording);
  return el("a", { class: "row", href: recordingLink(recording.id), "aria-current": isOpen ? "page" : null },
    el("span", { class: "row-time mono" }, localParts(recording.recorded_at).time),
    el("span", { class: "row-main" },
      el("span", { class: "row-title" }, titleOf(recording)),
      status && el("span", { class: `row-status ${recording.status}` }, status)),
    el("span", { class: "row-length mono" }, length(recording.duration_ms)));
}

async function refreshList() {
  try {
    const recordings = await getJSON("/api/recordings");
    state.listError = null;
    const key = JSON.stringify(recordings);
    if (key === state.listKey) return;
    state.listKey = key;
    state.recordings = recordings;
    renderList();
    reloadOpenRecordingIfChanged(recordings);
    if (route().view === "list") showHome();
  } catch (error) {
    state.listError = error;
    renderList();
  }
}

// A recording that is still being processed is reloaded when its status, title, error or analysis changes.
function reloadOpenRecordingIfChanged(recordings) {
  const current = route();
  if (current.view !== "recording" || !state.open) return;
  const latest = recordings.find((recording) => recording.id === state.open.id);
  const changed = latest && ["status", "title", "error", "analysed"].some((key) => latest[key] !== state.open[key]);
  if (changed) {
    state.open = null;
    openRecording(current.id, NaN);
  }
}

/* Reader: home, one recording, search results */

function showHome() {
  if (WIDE.matches && state.recordings?.length) {
    location.replace(recordingLink(state.recordings[0].id));
    return;
  }
  reader.replaceChildren(el("div", { class: "notice" },
    el("h1", {}, "Pick a recording"),
    el("p", { class: "muted" }, "Choose one from the list, or search what was said.")));
}

async function openRecording(id, atMs) {
  if (state.open?.id !== id) {
    reader.replaceChildren(el("p", { class: "muted" }, "Opening…"));
    try {
      state.open = await getJSON(`/api/recordings/${encodeURIComponent(id)}`);
    } catch (error) {
      state.open = null;
      reader.replaceChildren(notice("This recording could not be opened.", error.message,
        el("a", { class: "pill", href: "#/" }, "Back to all recordings")));
      return;
    }
    loadAudio(state.open.id);
  }
  renderRecording(state.open);
  if (Number.isFinite(atMs)) playFrom(atMs);
}

function renderRecording(recording) {
  const { date, time } = localParts(recording.recorded_at);
  const status = statusText(recording);
  state.lines = [];
  state.activeLine = null;
  const transcript = recording.segments.length
    ? el("ol", { class: "transcript", role: "list" }, recording.segments.map((segment) => {
        const line = el("button", { class: "line", type: "button", onclick: () => playFrom(segment.start_ms) },
          el("span", { class: "stamp mono" }, stamp(segment.start_ms)),
          el("span", { class: "words" },
            segment.speaker ? el("span", { class: "line-speaker" }, speakerLabel(recording.speakers, segment.speaker)) : null,
            segment.text));
        state.lines.push({ start: segment.start_ms, node: line });
        return el("li", {}, line);
      }))
    : el("p", { class: "muted" }, status || "No speech was found in this clip.");

  reader.replaceChildren(
    el("header", { class: "reader-head" },
      el("p", { class: "back" }, el("a", { class: "back-link", href: "#/" }, "All recordings")),
      el("h1", {}, titleOf(recording)),
      el("dl", { class: "facts" },
        fact("Recorded", `${dayLabel(date)}, ${time}`),
        fact("Device", recording.device_id),
        fact("Length", length(recording.duration_ms) || "Unknown"),
        fact("Battery", recording.battery_pct === null ? "USB power" : `${recording.battery_pct}%`)),
      status && el("p", { class: `status-line ${recording.status}` }, status)),
    playerControls(),
    ...insights(recording),
    el("section", { class: "block", "aria-labelledby": "transcript-title" },
      el("h2", { id: "transcript-title" }, "Transcript"),
      transcript));
  syncPlayer();
}

const fact = (label, value) => el("div", {}, el("dt", {}, label), el("dd", {}, value));

// "Mohan" once the analysis has named a voice, "Speaker 2" until then.
function speakerLabel(speakers, number) {
  return speakers.find((speaker) => speaker.speaker === number)?.name || `Speaker ${number}`;
}

// Summary, speakers, action items, meetings and people. Shown once the analysis has run; every item opens the moment it was said.
function insights(recording) {
  if (recording.summary === null) return [];
  const block = (id, title, ...content) =>
    el("section", { class: "block", "aria-labelledby": id }, el("h2", { id }, title), ...content);
  const list = (items, empty, toLine) => (items.length
    ? el("ul", { class: "transcript", role: "list" }, items.map((item) => el("li", {}, toLine(item))))
    : el("p", { class: "muted" }, empty));
  const sections = [block("summary-title", "Summary", el("p", { class: "summary" }, recording.summary))];
  if (!recording.segments.length) return sections;
  if (recording.speakers.length) {
    const total = recording.speakers.reduce((sum, speaker) => sum + speaker.talk_ms, 0) || 1;
    const people = recording.speakers.length === 1 ? "1 person" : `${recording.speakers.length} people`;
    sections.push(block("speakers-title", `Speakers: ${people}`, list(recording.speakers, "",
      (speaker) => el("div", { class: "line is-static" },
        el("span", { class: "stamp mono" }, `${Math.round((100 * speaker.talk_ms) / total)}%`),
        el("span", { class: "words" }, speakerLabel(recording.speakers, speaker.speaker),
          speaker.role && el("span", { class: "line-meta" }, speaker.role))))));
  }
  sections.push(
    block("actions-title", "Action items", list(recording.action_items, "Nobody committed to anything in this recording.",
      (item) => momentLine(recording.id, item.said_at_ms, item.task,
        [item.owner, item.assigned_by && `asked by ${item.assigned_by}`, dueText(item.due_phrase, item.due_date)]))),
    ...(recording.orders.length
      ? [block("orders-title", "Orders", el("div", { class: "orders" }, recording.orders.map((order) => orderView(order, false))))]
      : []),
    block("meetings-title", "Meetings and dates", list(recording.meetings, "No meetings or dates were mentioned.",
      (meeting) => momentLine(recording.id, meeting.said_at_ms, meeting.what,
        [dueText(meeting.date_phrase, meeting.date, meeting.time)]))));
  if (recording.people.length) {
    sections.push(block("people-title", "People", el("p", {},
      recording.people.map((person) => (person.role ? `${person.name} (${person.role})` : person.name)).join(", "))));
  }
  return sections;
}

function momentLine(recordingId, atMs, text, details) {
  const meta = details.filter(Boolean).join(" · ");
  const content = [
    el("span", { class: "stamp mono" }, atMs === null ? "" : stamp(atMs)),
    el("span", { class: "words" }, text, meta && el("span", { class: "line-meta" }, meta))];
  return atMs === null
    ? el("div", { class: "line is-static" }, ...content)
    : el("a", { class: "line", href: recordingLink(recordingId, atMs), onclick: (event) => playIfOpen(event, recordingId, atMs) },
      ...content);
}

// A second click on the same moment would not change the hash, so the open recording plays it directly.
function playIfOpen(event, recordingId, atMs) {
  if (state.open?.id !== recordingId) return;
  event.preventDefault();
  history.replaceState(null, "", recordingLink(recordingId, atMs));
  playFrom(atMs);
}

// "by Thursday, Thursday 3 December": the words as said, then the day they were resolved to.
function dueText(phrase, date, time) {
  const day = date ? `${dayLabel(date)}${time ? `, ${time}` : ""}` : time ?? "";
  if (phrase && day) return `${phrase}, ${day}`;
  return phrase || day;
}

async function showSearch(query) {
  if (document.activeElement !== searchInput) searchInput.value = query;
  if (!query.trim()) {
    location.replace("#/");
    return;
  }
  reader.replaceChildren(el("p", { class: "muted" }, "Searching…"));
  let result;
  try {
    result = await getJSON(`/api/search?q=${encodeURIComponent(query)}`);
  } catch (error) {
    reader.replaceChildren(notice("Search failed.", error.message));
    return;
  }
  if (route().q !== query) return; // a newer search has replaced this one

  const byRecording = new Map();
  for (const hit of result.hits) {
    if (!byRecording.has(hit.recording_id)) byRecording.set(hit.recording_id, []);
    byRecording.get(hit.recording_id).push(hit);
  }
  const count = result.hits.length;
  reader.replaceChildren(
    el("header", { class: "reader-head" },
      el("h1", {}, `Results for “${query}”`),
      el("p", { class: "muted" }, count
        ? `${count} ${count === 1 ? "moment" : "moments"} in ${byRecording.size} ${byRecording.size === 1 ? "recording" : "recordings"}`
        : "Nothing in the transcripts matches that. Try fewer or different words.")),
    ...[...byRecording.values()].map((hits) => {
      const { date, time } = localParts(hits[0].recorded_at);
      return el("section", { class: "block" },
        el("h2", {}, titleOf(hits[0])),
        el("p", { class: "muted block-note" }, `${dayLabel(date)}, ${time}`),
        el("ul", { class: "transcript", role: "list" }, hits.map((hit) =>
          el("li", {}, el("a", { class: "line", href: recordingLink(hit.recording_id, hit.start_ms) },
            el("span", { class: "stamp mono" }, stamp(hit.start_ms)),
            el("span", { class: "words" }, markHits(hit.snippet)))))));
    }));
}

// The server wraps matched words in \x02 and \x03; they become <mark> elements here.
function markHits(snippet) {
  return snippet.split(/(\x02[^\x03]*\x03)/).filter(Boolean)
    .map((part) => (part.startsWith("\x02") ? el("mark", {}, part.slice(1, -1)) : part));
}

function notice(title, detail, action) {
  return el("div", { class: "notice" }, el("p", { class: "notice-title" }, title),
    detail && el("p", { class: "muted" }, detail), action);
}

/* Ask: questions answered only from the recordings */

function showAsk(focus = true) {
  const pending = state.chat.some((turn) => turn.pending);
  const input = el("input", { id: "ask-input", type: "text", autocomplete: "off", required: true,
    placeholder: "Ask about a meeting, a promise or a date", disabled: pending });
  const form = el("form", { class: "ask-form", onsubmit: (event) => { event.preventDefault(); ask(input.value); } },
    el("label", { for: "ask-input", class: "visually-hidden" }, "Your question"),
    input,
    el("button", { class: "pill play", type: "submit", disabled: pending }, pending ? "Asking…" : "Ask"));
  reader.replaceChildren(
    el("header", { class: "reader-head" },
      el("p", { class: "back" }, el("a", { class: "back-link", href: "#/" }, "All recordings")),
      el("h1", {}, "Ask your recordings"),
      el("p", { class: "muted" }, "Answers come only from what was said, and each one links to the moment it comes from.")),
    state.chat.length
      ? el("ol", { class: "chat", role: "list" }, state.chat.map(chatTurn))
      : el("div", { class: "suggestions" }, ASK_EXAMPLES.map((example) =>
          el("button", { class: "pill quiet", type: "button", onclick: () => ask(example) }, example))),
    el("div", { class: "ask-dock" }, form));
  if (focus && !pending && WIDE.matches) input.focus();
}

async function ask(text) {
  const question = text.trim();
  if (!question || state.chat.some((turn) => turn.pending)) return;
  const history = state.chat.filter((turn) => turn.answer).flatMap((turn) =>
    [{ role: "user", text: turn.question }, { role: "assistant", text: turn.answer }]);
  const turn = { question, pending: true };
  state.chat.push(turn);
  showAsk(false);
  reader.scrollTop = reader.scrollHeight;
  try {
    const response = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history }) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || `${response.status} ${response.statusText}`);
    Object.assign(turn, { answer: body.answer, sources: body.sources, found: body.found, proposals: body.proposals ?? [] });
  } catch (error) {
    turn.error = `Could not answer: ${error.message}`;
  }
  turn.pending = false;
  if (route().view === "ask") {
    showAsk();
    reader.scrollTop = reader.scrollHeight;
  }
}

function chatTurn(turn) {
  let reply;
  if (turn.pending) reply = el("p", { class: "muted" }, "Looking through your recordings…");
  else if (turn.error) reply = el("p", { class: "status-line failed" }, turn.error);
  else {
    reply = [el("p", { class: `answer${turn.found ? "" : " muted"}` }, citeLinks(turn.answer, turn.sources)),
      turn.sources.length > 0 && el("ol", { class: "transcript", role: "list", "aria-label": "Sources" },
        turn.sources.map((source, index) => {
          const { date, time } = localParts(source.recorded_at);
          return el("li", {}, el("a", { class: "line", href: recordingLink(source.recording_id, source.start_ms) },
            el("span", { class: "stamp mono" }, `[${index + 1}]`),
            el("span", { class: "words" }, `“${source.text}”`,
              el("span", { class: "line-meta" }, `${titleOf(source)} · ${dayLabel(date)}, ${time} · at ${stamp(source.start_ms)}`))));
        })),
      turn.proposals.length > 0 && el("div", { class: "proposals" }, turn.proposals.map(proposalCard))];
  }
  return el("li", { class: "turn" }, el("p", { class: "question" }, turn.question), reply);
}

// The server numbers citations [1], [2] in the order of the sources list; each becomes a link to that moment.
function citeLinks(answer, sources) {
  return answer.split(/(\[\d+\])/).filter(Boolean).map((part) => {
    const source = /^\[\d+\]$/.test(part) ? sources[Number(part.slice(1, -1)) - 1] : null;
    return source
      ? el("a", { class: "cite mono", href: recordingLink(source.recording_id, source.start_ms),
          "aria-label": `Source ${part.slice(1, -1)}` }, part)
      : part;
  });
}

/* Proposals: a calendar event or an email draft becomes saved only when Confirm is pressed */

const STATUS_NOTE = {
  events: { proposed: "Waiting for your Confirm.", confirmed: "Saved to your calendar here. Nobody was invited or emailed.", cancelled: "Cancelled." },
  drafts: { proposed: "Waiting for your Confirm.", confirmed: "Saved as a draft. Nothing was sent; open it in Gmail to send it yourself.", cancelled: "Cancelled." },
};

function proposalCard(item) {
  const isEvent = item.kind === "events";
  const details = isEvent
    ? [el("p", { class: "proposal-title" }, item.title),
       el("p", {}, eventTime(item.start_at, item.end_at)),
       item.attendees && el("p", { class: "muted" }, `With ${item.attendees}`)]
    : [el("p", { class: "proposal-title" }, item.subject),
       el("p", { class: "muted" }, `To ${item.to_address}`),
       el("p", { class: "proposal-body" }, item.body)];
  const button = (label, action, quiet) => el("button", { class: `pill${quiet ? " quiet" : " play"}`, type: "button",
    onclick: (event) => press(item, action, event.currentTarget.closest(".proposal")) }, label);
  const buttons = item.status === "proposed" ? [button("Confirm", "confirm"), button("Cancel", "cancel", true)]
    : item.status === "confirmed" ? [!isEvent && gmailLink(item), button("Remove", "cancel", true)].filter(Boolean) : [];
  return el("article", { class: `proposal is-${item.status}`, "aria-label": isEvent ? "Calendar event" : "Email draft" },
    el("p", { class: "proposal-kind" }, isEvent ? "Calendar event" : "Email draft"),
    ...details,
    el("p", { class: "proposal-note", role: "status" }, STATUS_NOTE[item.kind][item.status]),
    buttons.length > 0 && el("div", { class: "proposal-actions" }, buttons));
}

// The app never sends mail. A confirmed draft opens in the owner's own Gmail, filled in, and they press Send.
// The To field is filled only when the draft names an address; a bare name is left for them to complete.
const EMAIL_ADDRESS = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function gmailLink(draft) {
  const params = new URLSearchParams({ view: "cm", fs: "1", su: draft.subject, body: draft.body });
  if (EMAIL_ADDRESS.test(draft.to_address.trim())) params.set("to", draft.to_address.trim());
  return el("a", { class: "pill play", href: `https://mail.google.com/mail/?${params}`, target: "_blank",
    rel: "noopener" }, "Open in Gmail");
}

async function press(item, action, card) {
  card.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(`/api/${item.kind}/${item.id}/${action}`, { method: "POST" });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || response.statusText);
    Object.assign(item, body);
    card.replaceWith(proposalCard(item));
  } catch (error) {
    card.querySelectorAll("button").forEach((button) => { button.disabled = false; });
    card.querySelector(".proposal-note").textContent = `That did not work: ${error.message}`;
  }
}

function eventTime(startAt, endAt) {
  const [date, start] = startAt.split("T");
  return `${dayLabel(date)}, ${start} to ${endAt.split("T")[1]}`;
}

async function showSaved() {
  reader.replaceChildren(el("p", { class: "muted" }, "Loading…"));
  let saved;
  try {
    saved = await getJSON("/api/saved");
  } catch (error) {
    reader.replaceChildren(notice("Saved items could not be loaded.", error.message));
    return;
  }
  if (route().view !== "saved") return;
  const all = [...saved.events, ...saved.drafts];
  const section = (id, title, items, empty) => el("section", { class: "block", "aria-labelledby": id },
    el("h2", { id }, title),
    items.length ? el("div", { class: "proposals" }, items.map(proposalCard)) : el("p", { class: "muted" }, empty));
  reader.replaceChildren(
    el("header", { class: "reader-head" },
      el("p", { class: "back" }, el("a", { class: "back-link", href: "#/" }, "All recordings")),
      el("h1", {}, "Calendar and drafts"),
      el("p", { class: "muted" }, "The Ask page can propose an event or an email. Only what you confirm is kept, and nothing here is ever sent.")),
    section("waiting-title", "Waiting for your Confirm", all.filter((item) => item.status === "proposed"), "Nothing is waiting."),
    section("calendar-title", "Calendar", saved.events.filter((item) => item.status === "confirmed"), "No confirmed events yet."),
    section("drafts-title", "Email drafts", saved.drafts.filter((item) => item.status === "confirmed"), "No confirmed drafts yet."));
}

/* Orders: the model copies quantities and prices as said; the server does every sum shown here */

const MONEY = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0, maximumFractionDigits: 2 });

function orderView(order, withSource) {
  const delivery = dueText(order.delivery_phrase, order.delivery_date);
  const head = momentLine(order.recording_id, order.said_at_ms, order.customer || "Customer not named",
    [withSource && order.title, delivery && `delivery ${delivery}`]);
  const lines = el("ul", { class: "order-lines", role: "list" }, order.lines.map((line) => {
    const amount = [line.quantity, line.unit].filter((part) => part !== null).join(" ");
    const price = line.unit_price === null ? "price not said" : `${MONEY.format(line.unit_price)} each`;
    return el("li", {}, el("span", {}, `${amount ? `${amount} ` : ""}${line.item}, ${price}`),
      el("span", { class: "mono" }, line.total === null ? "" : MONEY.format(line.total)));
  }));
  const money = [
    order.total === null ? "Total unknown: a quantity or price was not said" : `Total ${MONEY.format(order.total)}`,
    order.advance !== null && `advance ${MONEY.format(order.advance)}`,
    order.due !== null && `due ${MONEY.format(order.due)}`];
  return el("div", { class: "order" }, head, lines, el("p", { class: "order-total" }, money.filter(Boolean).join(" · ")));
}

async function showOrders() {
  reader.replaceChildren(el("p", { class: "muted" }, "Loading…"));
  let board;
  try {
    board = await getJSON("/api/orders");
  } catch (error) {
    reader.replaceChildren(notice("Orders could not be loaded.", error.message));
    return;
  }
  if (route().view !== "orders") return;
  const { summary } = board;
  const figures = [`${summary.orders} ${summary.orders === 1 ? "order" : "orders"}`, `${MONEY.format(summary.value)} ordered`,
    `${MONEY.format(summary.advance)} advance`, `${MONEY.format(summary.due)} due`,
    summary.unpriced && `${summary.unpriced} without a full price`];
  reader.replaceChildren(
    el("header", { class: "reader-head" },
      el("p", { class: "back" }, el("a", { class: "back-link", href: "#/" }, "All recordings")),
      el("h1", {}, "Orders"),
      el("p", { class: "muted" }, summary.orders ? figures.filter(Boolean).join(" · ")
        : "No orders yet. They appear when someone in a recording orders goods with quantities.")),
    ...(board.orders.length ? [el("section", { class: "block", "aria-label": "Orders by delivery day" },
      el("div", { class: "orders" }, board.orders.map((order) => orderView(order, true))))] : []));
}

/* Audio */

function loadAudio(id) {
  const source = `/api/recordings/${encodeURIComponent(id)}/audio`;
  if (!player.src.endsWith(source)) player.src = source;
}

function playFrom(ms) {
  player.currentTime = ms / 1000;
  player.play().catch(() => syncPlayer()); // the browser may block play until the page has been clicked
}

function playerControls() {
  return el("div", { class: "player" },
    el("button", { class: "pill play", type: "button", id: "play-toggle",
      onclick: () => (player.paused ? player.play().catch(() => {}) : player.pause()) }, "Play"),
    el("input", { type: "range", id: "scrub", min: 0, max: 1000, value: 0, "aria-label": "Position in the recording",
      oninput: (event) => {
        if (Number.isFinite(player.duration)) player.currentTime = (event.target.value / 1000) * player.duration;
      } }),
    el("span", { class: "mono position", id: "position" }, ""));
}

function syncPlayer() {
  const total = Number.isFinite(player.duration) ? player.duration * 1000 : state.open?.duration_ms ?? 0;
  const toggle = document.getElementById("play-toggle");
  if (toggle) toggle.textContent = player.paused ? "Play" : "Pause";
  const position = document.getElementById("position");
  if (position) position.textContent = `${stamp(player.currentTime * 1000)} / ${stamp(total)}`;
  const scrub = document.getElementById("scrub");
  if (scrub && document.activeElement !== scrub && total) scrub.value = Math.round((player.currentTime * 1000 / total) * 1000);
  highlightLine();
}

function highlightLine() {
  const ms = player.currentTime * 1000;
  const started = !player.paused || player.currentTime > 0;
  const line = started ? state.lines.findLast((candidate) => candidate.start <= ms + 50) : null;
  const node = line?.node ?? null;
  if (node === state.activeLine) return;
  state.activeLine?.classList.remove("is-playing");
  state.activeLine?.removeAttribute("aria-current");
  state.activeLine = node;
  if (!node) return;
  node.classList.add("is-playing");
  node.setAttribute("aria-current", "time");
  if (!player.paused) node.scrollIntoView({ block: "nearest", behavior: REDUCED_MOTION.matches ? "auto" : "smooth" });
}

for (const event of ["timeupdate", "play", "pause", "loadedmetadata", "ended"]) {
  player.addEventListener(event, syncPlayer);
}

/* Search box */

let searchTimer;
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    const query = searchInput.value.trim();
    history.replaceState(null, "", query ? `#/search?q=${encodeURIComponent(query)}` : "#/");
    render();
  }, SEARCH_DELAY_MS);
});
document.getElementById("search-form").addEventListener("submit", (event) => event.preventDefault());

window.addEventListener("hashchange", render);
render();
refreshList();
setInterval(refreshList, POLL_MS);
