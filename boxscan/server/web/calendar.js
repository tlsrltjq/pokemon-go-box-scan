// Event calendar on the 이벤트 page: today at the top, what is on now as a list (raids first, long
// seasons and research folded), and the next 14 days one after another. The 레이드 추천 page loads it too, for
// each boss's schedule, the next raids and the boss list check, without the calendar card.
const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];
const CALENDAR_DAYS = 14;
const LONG_MS = 26 * 3_600_000;
let calendar = null;

const parseLocal = text => (text ? new Date(text) : null);  // "2026-12-01T22:00" is local time
const dayKey = date => `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`;
const shortDate = date => `${date.getMonth() + 1}/${date.getDate()}(${WEEKDAYS[date.getDay()]})`;
const clock = date => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;

function eventCategory(event) {
  if (event.raid) return "raid";
  if (["pokemon-spotlight-hour", "community-day"].includes(event.type)) return "catch";
  if (["season", "go-pass", "go-battle-league"].includes(event.type)) return "season";
  return "event";
}

// A costume is the same boss; a form (영물폼) is another one, so it stays in the name.
const withoutCostume = name => name.replace(/\s*\(의상\)$/, "");

// A Korean headline from the details when there are any (forms of one boss counted: 테오키스 (4가지 모습));
// the published English name stays below it. Events without Pokémon keep the English name.
function eventTitle(event) {
  const seen = new Map();
  for (const boss of event.bosses) {
    const plain = boss.name.replace(/\s*\(.*\)$/, "");
    seen.set(plain, [...(seen.get(plain) ?? []), boss.name]);
  }
  const names = [...seen].map(([plain, all]) => all.length > 1 ? `${plain} (${all.length}가지 모습)` : withoutCostume(all[0]));
  if (names.length) return `${names.slice(0, 3).join(", ")}${names.length > 3 ? ` 외 ${names.length - 3}` : ""}`;
  if (event.spotlight) return event.spotlight.name;
  if (event.spawns.length) return event.spawns.slice(0, 3).join(", ");
  if (event.featured?.length) return event.featured.map(p => p.name).join(", ");  // named in the title only
  return event.name;
}

function eventPokemon(event) {
  const unique = new Map();
  for (const p of [...event.bosses, ...(event.spotlight ? [event.spotlight] : []), ...(event.featured ?? [])]) {
    if (p.dex && !unique.has(p.dex)) unique.set(p.dex, p);
  }
  return [...unique.values()].slice(0, 3);
}

function remaining(end, now) {
  const hours = (end - now) / 3_600_000;
  if (hours < 1) return `${Math.max(1, Math.round(hours * 60))}분 남음`;
  if (hours < 24) return `${Math.round(hours)}시간 남음`;
  return `${Math.floor(hours / 24)}일 남음`;
}

// Pokémon images when the event has Pokémon; otherwise a sign of its kind instead of a letter.
const CATEGORY_MARK = { raid: "⚔", catch: "◎", season: "▤", event: "★" };
function spriteStack(event) {
  const list = eventPokemon(event);
  if (!list.length) return element("span", { class: `event-mark ${eventCategory(event)}`, "aria-hidden": "true" }, CATEGORY_MARK[eventCategory(event)]);
  return element("span", { class: "sprite-stack" }, ...list.map(p => avatar({ ...p, name: p.species ?? p.name }, "sm")));
}

function linked(event, attrs, ...children) {
  return event.link ? element("a", { ...attrs, href: event.link, target: "_blank", rel: "noopener", title: event.name }, ...children)
    : element("div", { ...attrs, title: event.name }, ...children);
}

const isLong = event => {
  const start = parseLocal(event.start);
  const end = parseLocal(event.end);
  return Boolean(start && end && end - start > 14 * 24 * 3_600_000) || ["season", "go-pass", "go-battle-league"].includes(event.type)
    || /research/.test(event.type ?? "");
};

// One event as a row: sign or images, Korean title, kind, and when (left time for live, time for the agenda).
function eventRow(event, when, now) {
  const start = parseLocal(event.start);
  const end = parseLocal(event.end);
  const title = eventTitle(event);
  const share = event.status === "live" && start && end ? Math.min(1, Math.max(0, (now - start) / (end - start))) : null;
  return linked(event, { class: `event-row ${eventCategory(event)}` }, spriteStack(event),
    element("span", { class: "event-text" },
      element("strong", {}, title),
      element("span", { class: "event-kind" }, [event.type_name, title !== event.name ? event.name : null,
        event.spotlight?.bonus].filter(Boolean).join(" · ")),
      share === null ? null : element("span", { class: "progress", style: `--done:${Math.round(share * 100)}%` })),
    element("span", { class: "event-when" }, when));
}

function liveWhen(event, now) {
  const end = parseLocal(event.end);
  return end ? `${remaining(end, now)} · ${shortDate(end)} ${clock(end)}까지` : "진행 중";
}

function agendaWhen(event) {
  const start = parseLocal(event.start);
  const end = parseLocal(event.end);
  if (!end) return `${clock(start)} 시작`;
  return end - start > LONG_MS ? `${clock(start)} 시작 · ${shortDate(end)}까지` : `${clock(start)}–${clock(end)}`;
}

// The saved list against the saved calendar (both as last fetched), in this device's local time.
function atLocal(text) {
  const date = parseLocal(text);
  return date ? `${shortDate(date)} ${clock(date)}` : "";
}

function renderListCheck(box, check) {
  if (!box) return;
  if (!check) { box.hidden = true; box.replaceChildren(); return; }
  const lines = [];
  // The server already applies the calendar (raid_bosses.with_calendar): bosses of rotations on now are
  // added and bosses of ended rotations left out, so these lines say what it changed.
  if (check.missing.length) {
    lines.push(element("p", { class: "muted" }, "출처 목록에 아직 없어 이벤트 달력·이벤트 페이지에서 넣은 보스: " +
      check.missing.map(m => `${m.name} (${atLocal(m.end)}까지)`).join(", ") + "."));
  }
  const ended = check.not_in_calendar.filter(b => b.ended);
  const other = check.not_in_calendar.filter(b => !b.ended);
  if (ended.length) {
    lines.push(element("p", { class: "muted" }, "달력상 끝나서 목록에서 뺀 보스: " +
      ended.map(b => `${b.label} (${atLocal(b.ended.end)} 종료)`).join(", ") + "."));
  }
  const byEvent = new Map();
  for (const b of check.replaced ?? []) {
    const head = `${b.event}, ${atLocal(b.start)} 시작`;
    byEvent.set(head, [...(byEvent.get(head) ?? []), b.label]);
  }
  for (const [head, labels] of byEvent) {
    lines.push(element("p", { class: "muted" }, `이벤트 레이드로 바뀌어 목록에서 뺀 보스 (${head}): ${labels.join(", ")}.`));
  }
  if (other.length) {
    lines.push(element("p", { class: "muted" }, "달력의 진행 중 레이드 일정에 없는 목록 보스: " +
      other.map(b => b.label).join(", ") + ". 달력에 따로 실리지 않은 보스이거나 바뀐 보스일 수 있습니다."));
  }
  if (check.started_after_fetch.length) {
    lines.push(element("p", { class: "warn-text" }, `목록을 받은 ${atLocal(check.list_fetched_at)} 뒤에 시작한 레이드 일정이 있습니다: ` +
      check.started_after_fetch.map(e => `${e.bosses.join(", ") || e.name} (${atLocal(e.start)} 시작)`).join(", ") +
      ". 5성·메가·그림자 보스와 이벤트 페이지에 실린 1성·3성 보스는 맞췄지만, 그 밖의 1성·3성 보스는 출처 목록에서만 "
      + (IN_APP ? "오므로 게임과 다를 수 있습니다." : "오므로 갱신해 보세요.")));
  }
  if (check.unmapped.length) {
    lines.push(element("p", { class: "muted" }, `이름을 바꾸지 못해 비교하지 못한 달력 보스: ${check.unmapped.join(", ")}`));
  }
  if (!lines.length) { box.hidden = true; box.replaceChildren(); return; }
  lines.push(element("p", { class: "muted" }, `이 기기 시각 ${atLocal(check.now)} 기준 · 보스 목록 ${atLocal(check.list_fetched_at)} 받음` +
    ` · 이벤트 달력 ${atLocal(check.calendar_fetched_at)} 받음 · 종과 메가·그림자 여부로 비교합니다 (모습은 비교하지 않음)`));
  box.replaceChildren(...lines);
  box.hidden = false;
}

// The check as a small badge ("목록 확인 필요 1") that opens the lines below it; used on both pages.
function listCheckBadge(check) {
  const box = document.querySelector("#list-check");
  const toggle = document.querySelector("#list-check-toggle");
  if (!box || !toggle) return;
  const wasOpen = !box.hidden;
  renderListCheck(box, check);
  const lines = box.querySelectorAll("p").length;
  const warnings = box.querySelectorAll(".warn-text").length;
  toggle.hidden = !lines;
  toggle.classList.toggle("warn", warnings > 0);
  toggle.textContent = warnings ? `목록 확인 필요 ${warnings}` : "목록 참고";
  box.hidden = !lines || !wasOpen;
  toggle.setAttribute("aria-expanded", String(!box.hidden));
  if (!toggle.dataset.bound) {
    toggle.dataset.bound = "1";
    toggle.addEventListener("click", () => {
      box.hidden = !box.hidden;
      toggle.setAttribute("aria-expanded", String(!box.hidden));
    });
  }
}

function showCalendar() {
  const source = document.querySelector("#calendar-source");
  const todayBox = document.querySelector("#calendar-today");
  const nowBox = document.querySelector("#calendar-now");
  const daysBox = document.querySelector("#calendar-days");
  const later = document.querySelector("#calendar-later");
  if (!nowBox) return;  // a page without the calendar
  if (!calendar?.version) {
    source.textContent = `저장된 이벤트 달력이 없습니다.${IN_APP ? "" : " 갱신을 누르면 보스 목록과 함께 받습니다."}`;
    [todayBox, nowBox, daysBox, later].forEach(node => node.replaceChildren());
    return;
  }
  const now = new Date();
  const fetched = new Date(calendar.fetched_at);
  source.textContent = `달력 ${shortDate(fetched)} ${clock(fetched)} 받음`;
  document.querySelector("#calendar-credit")?.replaceChildren("출처 ",
    element("a", { href: calendar.source_home, target: "_blank", rel: "noopener" }, calendar.credit));
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
  const live = calendar.events.filter(e => e.status === "live");

  // 오늘: the raid bosses on now and what else happens today (raid hour, spotlight, community day, max monday).
  const raidBosses = new Map();
  for (const event of live.filter(e => e.raid || e.page_raids?.length)) {
    for (const boss of [...event.bosses, ...(event.page_raids ?? [])]) {
      const name = withoutCostume(boss.name);
      if (!raidBosses.has(name)) raidBosses.set(name, { boss, event });
    }
  }
  const todays = calendar.events.filter(e => {
    const start = parseLocal(e.start);
    const end = parseLocal(e.end);
    return e.status !== "ended" && start && start < tomorrow && (end ?? start) >= today && !isLong(e) && (!end || end - start <= LONG_MS);
  }).sort((a, b) => (a.start < b.start ? -1 : 1));
  todayBox.replaceChildren(...[
    element("div", { class: "row-head" }, element("h2", {}, `오늘 ${shortDate(today)}`)),
    raidBosses.size ? element("div", { class: "today-raids" },
      element("span", { class: "today-label" }, "지금 레이드"),
      ...[...raidBosses.values()].map(({ boss, event }) => element("a", { class: "today-boss", href: "raid",
        title: `${boss.name} · ${liveWhen(event, now)} · 레이드 추천에서 파티 보기` },
        // A name the game data does not know has no image: the raid sign, not its first letter.
        boss.dex ? avatar({ ...boss, name: boss.species ?? boss.name }, "sm")
          : element("span", { class: "event-mark raid", "aria-hidden": "true" }, CATEGORY_MARK.raid),
        element("span", {}, withoutCostume(boss.name)))),
      element("a", { class: "today-more", href: "raid" }, "추천 파티 →")) : null,
    todays.length ? element("div", { class: "event-list" }, ...todays.map(e => eventRow(e,
      e.status === "live" ? `지금 · ${clock(parseLocal(e.end))}까지` : agendaWhen(e), now)))
      : element("p", { class: "muted" }, "오늘 따로 시작하는 짧은 이벤트(레이드 아워·스포트라이트 아워 등)는 없습니다."),
  ].filter(Boolean));

  // 진행 중: raids first, then events; seasons, passes and long research folded.
  const byEnd = (a, b) => ((a.end ?? "9") < (b.end ?? "9") ? -1 : 1);
  const liveRaids = live.filter(e => e.raid).sort(byEnd);
  const liveEvents = live.filter(e => !e.raid && !isLong(e)).sort(byEnd);
  const liveLong = live.filter(e => !e.raid && isLong(e)).sort(byEnd);
  const group = (title, events) => events.length ? element("section", { class: "event-group" },
    element("h3", {}, title, element("span", { class: "tab-count" }, String(events.length))),
    element("div", { class: "event-list" }, ...events.map(e => eventRow(e, liveWhen(e, now), now)))) : null;
  nowBox.replaceChildren(element("div", { class: "row-head" }, element("h2", {}, "지금 진행 중")),
    ...(live.length ? [group("레이드·맥스배틀", liveRaids), group("이벤트", liveEvents),
      liveLong.length ? element("details", { class: "event-group long" },
        element("summary", {}, `시즌·패스·리서치 ${liveLong.length}개`),
        element("div", { class: "event-list" }, ...liveLong.map(e => eventRow(e, liveWhen(e, now), now)))) : null].filter(Boolean)
      : [element("p", { class: "muted" }, "지금 진행 중인 이벤트가 없습니다.")]));

  // 다가오는 일정: the next 14 days one after another, each event on the day it starts.
  const lastDay = new Date(today.getFullYear(), today.getMonth(), today.getDate() + CALENDAR_DAYS);
  const upcoming = calendar.events.filter(e => e.status === "upcoming" && parseLocal(e.start) >= tomorrow && parseLocal(e.start) < lastDay)
    .sort((a, b) => (a.start < b.start ? -1 : 1));
  const perDay = new Map();
  for (const event of upcoming) {
    const key = dayKey(parseLocal(event.start));
    if (!perDay.has(key)) perDay.set(key, []);
    perDay.get(key).push(event);
  }
  daysBox.replaceChildren(element("div", { class: "row-head" }, element("h2", {}, "다가오는 일정"),
    element("span", { class: "muted" }, `${shortDate(tomorrow)} – ${shortDate(new Date(lastDay - 1))}`)),
    ...(perDay.size ? [...perDay].map(([, events]) => {
      const day = parseLocal(events[0].start);
      return element("section", { class: "agenda-day" },
        element("h3", {}, shortDate(day), element("span", { class: "muted" }, ` · ${Math.round((new Date(day.getFullYear(), day.getMonth(), day.getDate()) - today) / 86_400_000)}일 뒤`)),
        element("div", { class: "event-list" }, ...events.map(e => eventRow(e, agendaWhen(e), now))));
    }) : [element("p", { class: "muted" }, "2주 안에 새로 시작하는 일정이 없습니다.")]));

  const after = calendar.events.filter(e => e.status === "upcoming" && parseLocal(e.start) >= lastDay)
    .sort((a, b) => (a.start < b.start ? -1 : 1));
  later.replaceChildren(...(after.length ? [element("details", { class: "cal-later" },
    element("summary", {}, `그 뒤 일정 ${after.length}개`),
    element("div", { class: "event-list" }, ...after.map(e => eventRow(e, `${shortDate(parseLocal(e.start))} ${clock(parseLocal(e.start))}`, now))))] : []));
}

// The raid-rotation event a boss card belongs to: "12/1(화) 22:00까지 · 4일 남음".
function scheduleFor(boss) {
  if (!calendar?.events || boss.status !== "ok") return null;
  const match = calendar.events.find(event => event.status !== "ended" && event.raid && event.bosses.some(b =>
    b.species === boss.species && (b.temp ?? null) === (boss.temp ?? null) && b.shadow === Boolean(boss.shadow)))
    ?? calendar.events.find(event => event.status !== "ended" && (event.page_raids ?? []).some(b =>
      b.species === boss.species && b.tier === boss.tier && !boss.temp && !boss.shadow));
  if (!match) return null;
  const end = parseLocal(match.end);
  const start = parseLocal(match.start);
  return match.status === "upcoming" && start ? `${shortDate(start)} ${clock(start)}부터 (${match.type_name})`
    : end ? `${remaining(end, new Date())} · ${shortDate(end)} ${clock(end)}까지` : null;
}

function markBossSchedules(bosses) {
  for (const boss of bosses) {
    const card = document.querySelector(`#boss-${boss.kind}-${boss.index}`);
    const text = card && scheduleFor(boss);
    card?.querySelector(".boss-schedule")?.remove();
    if (text) card.querySelector(".boss-head")?.after(element("p", { class: "boss-schedule" }, text));
  }
}

async function loadCalendar() {
  try {
    calendar = await jsonResponse(await fetch("api/events"));
  } catch (error) {
    calendar = null;
    const source = document.querySelector("#calendar-source");
    if (source) source.textContent = error.message;
    return;
  }
  showCalendar();
}
