// The current bosses with their party in order: raid bosses by tier on 레이드 추천 (/raid), Max Battle
// bosses on 맥스배틀 추천 (/max, <body data-bosses="max">). A boss opens in a panel with the details;
// another boss is calculated in a second panel (raid.js or max.js). Scoped so its names do not clash
// with those scripts, which run on the same page.
(() => {
const KIND = document.body.dataset.bosses === "max" ? "max" : "raid";
const form = document.querySelector("#raids-form");
const status = document.querySelector("#raids-status");
const list = document.querySelector("#boss-list");
const tabs = document.querySelector("#tier-tabs");
const dialog = document.querySelector("#boss-dialog");
const refreshButton = document.querySelector("#refresh");
let listing = null;
let run = 0;
let activeTab = null;
let shownGroup = null;
const results = new Map();  // "raid-3" -> recommendation result

const TIER_ORDER = ["mega_legendary", "5", "mega", "3", "1"];
// The tabs, most played first; a tab without bosses is not shown.
const TABS = KIND === "max" ? [["max", "맥스배틀", b => b.kind === "max"]] : [
  ["top", "5성·메가", b => b.kind === "raid" && !b.shadow && ["mega_legendary", "5", "mega"].includes(b.tier)],
  ["3", "3성", b => b.kind === "raid" && !b.shadow && b.tier === "3"],
  ["1", "1성", b => b.kind === "raid" && !b.shadow && b.tier === "1"],
  ["shadow", "그림자", b => b.kind === "raid" && b.shadow],
];

// Which way the card's party fights, always shown (2026-12-09: the user could not find whether to dodge
// 메가팬텀's attacks; only "다 맞으면서 하기" had a line). Fast attacks are always taken.
function dodgeNote(s, boss) {
  const cmp = s.dodge_comparison;
  if (!cmp) return null;
  const attack = boss.kind === "raid" ? "스페셜어택" : "노림 공격";
  const other = cmp.other;
  const tank = cmp.chosen === "tank";
  const mine = { damage: s.damage, clear_s: s.clear_s };
  const [dodged, taken] = tank ? [other, mine] : [mine, other];
  let gap;
  if (dodged.clear_s && taken.clear_s) {
    const seconds = taken.clear_s.avg - dodged.clear_s.avg;
    gap = Math.abs(seconds) < 1 ? "처치 시간은 거의 같습니다"
      : `다 맞으면 평균 ${Math.abs(seconds).toFixed(1)}초 ${seconds > 0 ? "느립니다" : "빠릅니다"}`;
  } else {
    const share = ((taken.damage?.avg ?? 0) - (dodged.damage?.avg ?? 0)) / s.boss_hp * 100;
    gap = Math.abs(share) < 2 ? `피해는 거의 같습니다 (피하면 ${Math.round(dodged.damage?.avg ?? 0).toLocaleString()}, ` +
      `다 맞으면 ${Math.round(taken.damage?.avg ?? 0).toLocaleString()})`
      : `다 맞으면 보스 HP의 ${Math.abs(share).toFixed(0)}%만큼 ${share > 0 ? "더" : "덜"} 깎습니다`;
  }
  return tank
    ? element("p", { class: "mega-note" }, `다 맞으면서 하기 추천: ${attack}을 피하면 시간 안에 덜 깎습니다 · ${gap}.`)
    : element("p", { class: "muted" }, `회피: ${attack}만 피하는 기준${boss.kind === "raid" ? " (노말어택은 맞음)" : ""} · ${gap}.`);
}

function range(summary, unit = "") {
  const f = value => Math.round(Number(value)).toLocaleString();
  return summary.min === summary.max ? `${f(summary.avg)}${unit}` : `${f(summary.avg)}${unit} (${f(summary.min)}–${f(summary.max)})`;
}

function ago(iso) {
  const hours = (Date.now() - new Date(iso).getTime()) / 3_600_000;
  if (hours < 1) return "1시간 이내";
  if (hours < 48) return `${Math.floor(hours)}시간 전`;
  return `${Math.floor(hours / 24)}일 전`;
}

const key = boss => `${boss.kind}-${boss.index}`;

// Bosses that differ only in a costume (피카츄 두 가지 의상) fight the same: one card for them.
function groups() {
  const ok = (KIND === "max" ? listing.max_battles : listing.raids).filter(b => b.status === "ok");
  const found = new Map();
  for (const boss of ok) {
    const id = [boss.kind, boss.species, boss.form ?? "", boss.temp ?? "", boss.shadow, boss.tier].join("|");
    if (!found.has(id)) found.set(id, []);
    found.get(id).push(boss);
  }
  return [...found.values()].sort((a, b) => TIER_ORDER.indexOf(a[0].tier) - TIER_ORDER.indexOf(b[0].tier));
}

function showSource() {
  const source = document.querySelector("#source");
  const detail = document.querySelector("#source-detail");
  if (!listing.version) {
    source.textContent = "저장된 보스 목록이 없습니다. 갱신을 눌러 오늘 목록을 받으세요.";
    detail.textContent = "";
    return;
  }
  const fetched = new Date(listing.fetched_at);
  const old = (Date.now() - fetched.getTime()) / 3_600_000 >= 24;
  source.replaceChildren(`보스 목록 ${fetched.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })} 받음 (${ago(listing.fetched_at)})`,
    old ? element("span", { class: "warn-text" }, " · 하루 넘게 지났습니다. 갱신하세요.") : "",
    ...Object.entries(listing.errors || {}).map(([name, error]) => element("span", { class: "warn-text" }, ` · ${name}을(를) 받지 못함: ${error}`)));
  const failed = listing.raids.filter(b => b.status !== "ok");
  detail.replaceChildren("출처 ", element("a", { href: listing.source_home, target: "_blank", rel: "noopener" }, listing.source),
    ` (레이드: LeekDuck 정리, 맥스배틀: Snacknap 정리) · 레이드 ${listing.raids.length}개 · 맥스배틀 ${listing.max_battles.length}개` +
    (failed.length ? ` · 이름을 맞추지 못한 보스 ${failed.length}개: ${failed.map(b => `${b.source.id} (${b.reason})`).join(", ")}` : ""));
}

// The list-versus-calendar check is a small badge; the lines open below it on a click (calendar.js).
function showCalendarCheck() {
  listCheckBadge(listing?.calendar_check);
}

function detailParams(boss) {
  const params = new URLSearchParams({ species: boss.species, tier: boss.tier });
  if (boss.form) params.set("form", boss.form);
  if (boss.temp) params.set("temp", boss.temp);
  if (boss.shadow) params.set("shadow", "1");
  const options = readOptions();
  if (options.weather) params.set("weather", options.weather);
  if (options.trainers && options.trainers !== "1") params.set("trainers", options.trainers);
  if (KIND === "raid") {  // always sent: the calculator's defaults (mega, rejoin) are not "off"
    params.set("mega", options.mega);
    if (options.style) params.set("style", options.style);
    params.set("rejoin", options.rejoin_delay_s == null ? "off" : String(options.rejoin_delay_s));
  }
  return params;
}

// Links that open a boss in the 직접 계산 panel (raid.js) instead of reloading the page.
function openInForm(link, href) {
  link.addEventListener("click", event => {
    const url = new URL(href(), location.href);
    const opener = KIND === "max" ? (typeof openMaxBoss === "function" ? openMaxBoss : null)
      : (typeof openRaidBoss === "function" ? openRaidBoss : null);
    if (!opener || url.pathname !== location.pathname) return;
    event.preventDefault();
    if (dialog.open) dialog.close();
    opener(url.searchParams);
  });
  return link;
}

// "혼자 194초 처치" / "혼자 28% · 4명이면 처치 (어림)": what to do next, not only how far one gets.
function outcome(result, boss) {
  const s = result?.summary;
  if (!s) return { text: "계산 중", kind: "" };
  if (!s.damage) return { text: "쓸 수 있는 개체 없음", kind: "warn" };
  if (s.clear_s) return { text: `혼자 ${Math.round(s.clear_s.avg)}초 처치`, kind: "clear" };
  const percent = Math.round((s.damage.avg / s.boss_hp) * 100);
  const trainers = Number(readOptions().trainers) || 1;
  const need = trainers === 1 && s.damage.avg > 0 ? Math.ceil(s.boss_hp / s.damage.avg) : null;
  // A Max Battle takes at most 4 trainers, so a count beyond that says it is out of reach.
  const limit = boss?.kind === "max" ? 4 : 20;
  const help = need && need <= limit ? ` · 약 ${need}명이면 처치` : need ? ` · ${limit}명으로도 어려움` : "";
  return { text: trainers > 1 ? `${trainers}명이 ${percent}%` : `혼자 ${percent}%` + help, kind: "" };
}

// When a boss is on: the raid rotation it belongs to, or for a Max Battle from the calendar its own event.
function bossSchedule(boss) {
  const fromCalendar = typeof scheduleFor === "function" ? scheduleFor(boss) : null;
  if (fromCalendar || !boss.calendar_event) return fromCalendar;
  const event = boss.calendar_event;
  const start = parseLocal(event.start);
  const end = parseLocal(event.end);
  return event.status === "upcoming" && start ? `${event.type_name} · ${shortDate(start)} ${clock(start)}부터`
    : end ? `${event.type_name} · ${remaining(end, new Date())} · ${shortDate(end)} ${clock(end)}까지` : event.type_name;
}

// The three ways to play a raid that the card can show (the 카드에 보일 파티 setting).
const PARTY_CHOICES = ["off", "evolved", "loop"];
const PARTY_TITLES = { off: "메가 없이 6마리", evolved: "메가 포함 6마리", all: "메가 되는 개체 모두 포함", loop: "강한 1~2마리 반복" };
const PARTY_ALT = { off: "메가 없이", evolved: "메가 넣으면", all: "메가 넣으면", loop: "1~2마리 반복이면" };

function optionOutcome(option, bossHp) {
  if (!option) return "";
  return option.clear_s ? `혼자 ${Math.round(option.clear_s)}초 처치` : `혼자 ${Math.round((option.damage / bossHp) * 100)}%`;
}

// Each way of playing it as a short result ({ choice: brief }), and which one the card shows. A mega
// party without a mega member is the plain party, so it is left out.
function partyChoices(s) {
  const megas = s?.mega_comparison?.options ?? {};
  const shown = s?.style === "loop" ? "loop" : s?.mega_comparison?.mode ?? "off";
  const options = { off: megas.off, evolved: megas.evolved?.member ? megas.evolved : null, loop: s?.loop_comparison };
  if (shown === "all") options.all = megas.all;  // an older link that asked for every mega
  return { options, shown };
}

// The other ways of playing it, on the card: "메가 넣으면 혼자 144초 처치", "1~2마리 반복이면 혼자 52%".
function alternatives(s) {
  if (!s) return [];
  const { options, shown } = partyChoices(s);
  const current = (s.party ?? []).map(m => m.name).join("|");
  return PARTY_CHOICES.filter(choice => choice !== shown && options[choice] && options[choice].party.join("|") !== current)
    .map(choice => `${PARTY_ALT[choice]} ${optionOutcome(options[choice], s.boss_hp)}`);
}

// "도망 평균 3번 · 기절 0번 · 10초 뒤 재입장": how often the loop goes out and comes back.
function loopText(option) {
  return `도망 평균 ${option.flees}번 · 기절 ${option.faints}번 · ${option.rejoin_delay_s}초 뒤 재입장`;
}

// Revives and potions the run would use, roughly: a fainted one needs both, one that fled a potion.
function itemLine(faints, flees) {
  const revives = Math.round(faints);
  const potions = Math.round(faints + flees);
  return element("p", { class: "muted" }, `회복 아이템 어림: 기력의조각 ${revives}개 · 상처약 ${potions}개 (추천 순위에는 안 씀)`);
}

// The parties side by side, each with its result and members (in order).
function partyBlocks(s) {
  const { options, shown } = partyChoices(s);
  const blocks = [];
  for (const choice of [...PARTY_CHOICES, "all"]) {
    const option = options[choice];
    if (!option?.members) continue;
    blocks.push(element("div", { class: `mega-party${choice === shown ? " chosen" : ""}` },
      element("p", {}, element("strong", {}, PARTY_TITLES[choice]), ` · ${optionOutcome(option, s.boss_hp)}` +
        (option.member ? ` · ${option.member}${option.code ? ` ${option.code}` : ""}${option.evolved === false ? " (아직 메가진화 안 함)" : ""}` : "") +
        (choice === "loop" ? ` · ${loopText(option)}` : "") +
        (choice === shown ? " · 카드에 보이는 파티" : "")),
      element("div", { class: "boss-party" }, ...option.members.map(memberChip))));
  }
  return blocks.length > 1 ? [element("h3", {}, "파티 고르기"),
    element("p", { class: "muted" }, "메가는 한 파티에 하나만 넣습니다(다른 개체를 메가진화하면 앞의 메가가 풀림). " +
      "1~2마리 반복은 메가진화해 본 개체도 후보에 넣고, 마지막 개체가 한 번 더 맞으면 쓰러질 만큼 체력이 줄면 도망쳐 회복하고 다시 들어갑니다."),
    ...blocks] : [];
}

function memberChip(m) {
  return element("span", { class: "quick-member", title: `${m.order}. ${m.name} ${m.code ?? ""}` },
    avatar({ dex: m.dex, form: m.form, temp: m.temp, shiny: m.shiny, name: m.name }, "sm"),
    element("span", {}, m.code ? `${m.name.replace(/\s*\(.*\)$/, "")} ${m.code}` : m.name));
}

// A boss the list still has although its calendar rotation ended (the source updates late).
function endedRotation(group) {
  const labels = new Set(group.map(b => b.label));
  return listing?.calendar_check?.not_in_calendar?.find(b => b.ended && labels.has(b.label))?.ended ?? null;
}

function endedText(ended) {
  return `달력상 ${atLocal(ended.end)} 종료`;
}

function bossRow(group) {
  const boss = group[0];
  const result = results.get(key(boss));
  const { text, kind } = outcome(result, boss);
  const ended = endedRotation(group);
  const schedule = ended ? null : bossSchedule(boss);
  const party = result?.summary?.party ?? [];
  const others = alternatives(result?.summary);
  const row = element("article", { class: `boss-row t-${typeCode(boss.types?.[0])}${ended ? " ended" : ""}`, id: `boss-row-${key(boss)}`, tabindex: "0",
    role: "button", "aria-haspopup": "dialog" },
    avatar({ dex: boss.pokemon_id, form: boss.form, temp: boss.temp, types: boss.types, name: boss.species ?? boss.label }, "lg"),
    element("div", { class: "boss-main" },
      element("strong", {}, boss.label, group.length > 1 ? element("span", { class: "muted" }, ` · 모습 ${group.length}가지`) : ""),
      element("span", { class: "boss-meta" }, [boss.tier_name, boss.kind === "max" && !boss.calendar_event ? "맥스배틀" : null, schedule]
        .filter(Boolean).join(" · "), ended ? element("span", { class: "warn-text" }, ` · ${endedText(ended)}`) : "")),
    element("span", { class: `boss-outcome ${kind}` }, text,
      ...others.map(text => element("span", { class: "boss-alt" }, text))),
    element("div", { class: "boss-party" }, ...party.map(memberChip)));
  row.addEventListener("click", () => openBoss(group));
  row.addEventListener("keydown", event => { if (event.key === "Enter") openBoss(group); });
  return row;
}

function tabCounts() {
  const all = groups();
  return TABS.map(([id, label, test]) => [id, label, all.filter(g => test(g[0]))]).filter(([, , found]) => found.length);
}

function renderList() {
  if (!listing?.version) {
    tabs.replaceChildren();
    list.replaceChildren(element("p", { class: "muted" }, "저장된 보스 목록이 없습니다. 갱신을 눌러 받으세요."));
    renderNext();
    return;
  }
  const available = tabCounts();
  if (!available.some(([id]) => id === activeTab)) activeTab = available[0]?.[0] ?? null;
  tabs.hidden = available.length <= 1;  // the Max Battle page has a single list
  tabs.replaceChildren(...available.map(([id, label, found]) => {
    const tab = element("button", { type: "button", role: "tab", class: "tier-tab", "aria-selected": String(id === activeTab) },
      label, element("span", { class: "tab-count" }, String(found.length)));
    tab.addEventListener("click", () => { activeTab = id; renderList(); });
    return tab;
  }));
  // Ended bosses go after the open ones: they stay until the source drops them.
  const shown = [...(available.find(([id]) => id === activeTab)?.[2] ?? [])]
    .sort((a, b) => Number(Boolean(endedRotation(a))) - Number(Boolean(endedRotation(b))));
  list.replaceChildren(...(shown.length ? shown.map(bossRow)
    : [element("p", { class: "muted" }, KIND === "max"
      ? "지금 맥스배틀 보스가 없습니다. 출처의 현재 목록과 이벤트 달력(진행 중이거나 7일 안에 시작)을 봅니다. 평소 파워스폿 보스는 '다른 보스 계산'으로 계산하세요."
      : "출처의 현재 레이드 보스 목록이 비어 있습니다.")]));
  renderNext();
}

// The panel for one boss: what the card shows, and the details behind it.
function openBoss(group) {
  shownGroup = group;
  const boss = group[0];
  const close = element("button", { type: "button", class: "secondary icon-button", "aria-label": "닫기" }, "✕");
  close.addEventListener("click", () => dialog.close());
  const badges = [element("span", { class: "badge neutral" }, boss.tier_name ?? "등급 미확인")];
  if (boss.shadow) badges.push(element("span", { class: "badge state shadow" }, "그림자"));
  if (boss.temp_name) badges.push(element("span", { class: "badge state mega" }, boss.temp_name));
  const ended = endedRotation(group);
  if (ended) badges.push(element("span", { class: "badge" }, "종료"));
  const schedule = ended ? `${endedText(ended)} (${ended.name}) · 출처 목록에 아직 남아 있음` : bossSchedule(boss);
  const body = element("div", { class: "sheet-body" },
    element("p", { class: "muted" }, [schedule, boss.types.join("/"),
      boss.source.cp_range ? `잡을 때 CP ${boss.source.cp_range[0]}–${boss.source.cp_range[1]}` : null,
      group.length > 1 ? `출처 모습 ${group.map(b => b.variant ?? "기본").join(", ")} (같은 능력치)` : boss.variant ? `출처 모습 ${boss.variant}` : null]
      .filter(Boolean).join(" · ")),
    ...boss.notes.map(note => element("p", { class: "muted" }, note)),
    ...(boss.tier_source ? [tierPicker(boss)] : []),
    element("div", { class: "boss-result" }, ...detailLines(boss, results.get(key(boss)))));
  const page = boss.kind === "max" ? "max" : "raid";
  body.append(element("p", {}, openInForm(element("a", { class: "button secondary", href: `${page}?${detailParams(boss)}` },
    boss.kind === "max" ? "이 보스 직접 계산 (회피·구슬·제한 시간 등)" : "이 보스 직접 계산 (날씨·회피·재입장 등)"),
  () => `${page}?${detailParams(boss)}`)));
  dialog.replaceChildren(element("div", { class: "sheet-head" },
    avatar({ dex: boss.pokemon_id, form: boss.form, temp: boss.temp, types: boss.types, name: boss.species ?? boss.label }, "md"),
    element("strong", {}, boss.label), element("span", { class: "badges" }, ...badges, typeChips(boss.types)), close), body);
  if (!dialog.open) dialog.showModal();
}
dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
dialog.addEventListener("close", () => { shownGroup = null; dialog.replaceChildren(); });

function detailLines(boss, result) {
  if (!result) return [element("p", { class: "muted" }, "계산하고 있습니다.")];
  if (result.error) return [element("p", { class: "warn-text" }, result.error)];
  const s = result.summary;
  if (!s.damage) return [element("p", { class: "warn-text" }, `추천에 쓸 수 있는 개체가 없습니다 (제외 ${s.excluded}마리).`)];
  const percent = Math.round((s.damage.avg / s.boss_hp) * 100);
  const moveList = items => items.map(m => `${m.name}(${m.type})`).join(", ");
  const lines = [
    s.clear_s
      ? element("p", {}, element("strong", {}, `혼자 처치 ${range(s.clear_s, "초")}`),
        ` · ${s.defeated_scenarios}/${s.scenarios}가지 기술 조합에서 처치`)
      : element("p", {}, element("strong", {}, `${outcome(result, boss).text}`), ` · 예상 피해 ${range(s.damage)} / 보스 HP ${s.boss_hp.toLocaleString()}` +
        (s.defeated_scenarios ? ` · ${s.defeated_scenarios}/${s.scenarios}가지 기술 조합에서 처치` : "")),
    s.style === "loop"
      ? element("p", { class: "muted" }, `마지막 개체가 한 번 더 맞으면 쓰러질 만큼 체력이 줄면 도망 → 회복 → ${s.rejoin_delay_s}초 뒤 재입장` +
        ` · 평균 도망 ${s.flees?.avg ?? 0}번 · 기절 ${s.faints?.avg ?? 0}번`)
      : s.rejoin_delay_s != null
      ? element("p", { class: "muted" }, `6마리가 모두 기절하면 ${s.rejoin_delay_s}초 뒤 같은 파티로 재입장` +
        (s.rejoins?.avg ? ` · 평균 ${s.rejoins.avg}번 재입장` : " · 재입장 없이 끝남")) : null,
    boss.kind === "raid" && s.faints ? itemLine(s.faints.avg, s.flees?.avg ?? 0) : null,
    element("h3", {}, "출전 순서"),
    element("ol", { class: "party-list" }, ...s.party.map(m => element("li", {},
      avatar({ dex: m.dex, form: m.form, temp: m.temp, shiny: m.shiny, name: m.name }, "xs"),
      element("strong", {}, m.name), m.code ? ` ${m.code}` : "",
      element("span", { class: "muted" }, ` · Lv ${m.level} · ${m.fast} / ${m.charged ?? "스페셜어택 안 씀"}` +
        (m.mega ? ` · ${m.mega}${m.mega_evolved ? "" : " (아직 메가진화 안 함)"}` : "") + (m.max_move ? ` · ${m.max_move} · ${m.plan}` : "") +
        (m.damage.max > 0 ? ` · 피해 ${Math.round(m.damage.avg).toLocaleString()}` : " · 나오기 전에 끝남"))))),
    dodgeNote(s, boss),
  ];
  if (s.mega_comparison?.options || s.loop_comparison) {
    const parties = partyBlocks(s);
    lines.push(...(parties.length ? parties : megaLines(s.mega_comparison)));
  }
  if (s.shadow) {
    const when = s.shadow.enraged_s == null ? "이 피해로는 격앙하지 않습니다" : `평균 ${s.shadow.enraged_s}초에 격앙`;
    const other = s.shadow.comparison ? ` · 바로 진정하면 ${Math.round(s.shadow.comparison.damage).toLocaleString()}` : "";
    lines.push(element("p", { class: "mega-note" }, `그림자 레이드 · 진정 안 함 · ${when}${other}`));
  }
  if (s.shortfall) lines.push(element("p", { class: "warn-text" }, s.shortfall));
  if (s.boss_moves) {
    lines.push(element("h3", {}, "보스 기술"), element("p", { class: "muted" }, [
      s.boss_moves.fast.length ? `노말어택: ${moveList(s.boss_moves.fast)}` : null,
      `스페셜어택: ${moveList(s.boss_moves.charged)}`].filter(Boolean).join(" · ")));
  }
  lines.push(element("details", { class: "help" }, element("summary", {}, "계산 정보"),
    element("p", { class: "muted" }, (result.cached ? "저장된 결과" : "새로 계산") +
      ` · ${s.engine} · ${s.ruleset} · 기준 데이터 ${s.reference}` + (s.search_approximate ? " · 후보를 줄인 근사 탐색" : ""))));
  return lines.filter(Boolean);
}

// Bosses of raid events that start later, with a link that opens them in the 직접 계산 panel.
function renderNext() {
  const holder = document.querySelector("#quick-next");
  if (!holder) return;
  if (typeof calendar === "undefined" || !calendar?.events) { holder.replaceChildren(); return; }
  const upcoming = calendar.events.filter(e => e.status === "upcoming" && e.raid && e.bosses.some(b => b.mapped));
  if (!upcoming.length) { holder.replaceChildren(); return; }
  const items = upcoming.flatMap(e => e.bosses.filter(b => b.mapped).map(b => ({ boss: b, event: e })));
  holder.replaceChildren(element("div", { class: "row-head" }, element("h3", {}, "다음 레이드"),
    element("span", { class: "muted" }, "누르면 그 보스로 파티를 미리 계산합니다 (등급은 짐작값)")),
    element("div", { class: "next-rail" }, ...items.slice(0, 12).map(({ boss, event }) => {
      const tier = boss.temp === "PRIMAL" ? "mega_legendary" : boss.temp ? "mega" : "5";
      const params = new URLSearchParams({ species: boss.species, tier });
      if (boss.temp) params.set("temp", boss.temp);
      if (boss.shadow) params.set("shadow", "1");
      const start = parseLocal(event.start);
      return openInForm(element("a", { class: "next-card", href: `raid?${params}` },
        avatar({ ...boss, name: boss.species }, "md"),
        element("span", {}, element("strong", {}, boss.name), element("span", {}, `${shortDate(start)} ${clock(start)}부터`))),
        () => `raid?${params}`);
    })));
}

const MAX_TIERS = [["1", "1성"], ["2", "2성"], ["3", "3성"], ["4", "4성"], ["5", "5성 (전설)"], ["gmax", "거다이맥스 (6성)"]];

// A max battle boss from the event calendar has no published tier: the user picks the one the
// Power Spot shows in the game, it is saved, and that boss is calculated again.
function tierPicker(boss) {
  const select = element("select", { "aria-label": "게임에서 본 등급" },
    element("option", { value: "" }, { calendar: "달력대로 (거다이맥스)", page: "이벤트 페이지대로" }[boss.tier_source] ?? "모름 (3성으로 짐작)"),
    ...MAX_TIERS.map(([id, name]) => element("option", { value: id }, name)));
  select.value = boss.tier_source === "chosen" ? boss.tier : "";
  const note = element("span", { class: "muted" });
  select.addEventListener("change", async () => {
    select.disabled = true;
    note.textContent = "저장하고 다시 계산하는 중";
    try {
      listing = await jsonResponse(await fetch("api/raids/current/max-tier", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ species: boss.species, form: boss.form, tier: select.value || null }),
      }));
      const updated = listing.max_battles.find(b => key(b) === key(boss));
      results.delete(key(boss));
      renderList();
      if (updated) {
        shownGroup = groups().find(g => key(g[0]) === key(updated)) ?? [updated];
        openBoss(shownGroup);
        await recommendOne(updated);
      }
    } catch (error) {
      note.textContent = error.message;
      select.disabled = false;
    }
  });
  return element("label", { class: "tier-picker" }, element("span", {}, "게임에서 본 등급"), select, note);
}

async function recommendOne(boss) {
  try {
    showResult(boss, await jsonResponse(await fetch("api/raids/current/recommend", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: listing.version, kind: boss.kind, index: boss.index, ...readOptions() }),
    })));
  } catch (error) {
    showResult(boss, { error: error.message });
  }
}

function showResult(boss, result) {
  results.set(key(boss), result);
  const group = groups().find(g => g.some(b => key(b) === key(boss)));
  if (group && key(group[0]) === key(boss)) {
    document.querySelector(`#boss-row-${key(boss)}`)?.replaceWith(bossRow(group));
    if (shownGroup && key(shownGroup[0]) === key(boss)) openBoss(group);
  }
}

function readOptions() {
  // Raids: by default six without a mega (the user's choice, 2026-12-03) and, when all six faint, the
  // same party again 10 s later. "loop" is one or two strong ones (megas evolved before allowed) going in
  // and out. Max Battles have neither setting.
  const rejoin = form.elements.rejoin?.value;
  const party = form.elements.party?.value ?? "off";
  return { weather: form.elements.weather.value, trainers: form.elements.trainers.value.trim() || "1",
           mega: party === "loop" ? "evolved" : party, ...(party === "loop" ? { style: "loop" } : {}),
           rejoin_delay_s: rejoin ? Number(rejoin) : null };
}

// Calculates the bosses of the tab on screen first, then the rest.
async function recommendAll() {
  const mine = ++run;
  const options = readOptions();
  results.clear();
  renderList();
  const tabTest = TABS.find(([id]) => id === activeTab)?.[2] ?? (() => false);
  let firsts = groups().map(g => g[0]).sort((a, b) => tabTest(b) - tabTest(a));
  // Saved results (also those the server calculated ahead) all at once; only the rest one by one.
  try {
    const saved = await jsonResponse(await fetch("api/raids/current/cached", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: listing.version, ...options }),
    }));
    if (mine !== run) return;
    const found = new Map(saved.results.map(r => [`${r.kind}-${r.index}`, r]));
    for (const boss of firsts) if (found.has(key(boss))) showResult(boss, found.get(key(boss)));
    firsts = firsts.filter(boss => !found.has(key(boss)));
  } catch (error) {
    if (error.status === 409) { status.textContent = error.message; return; }
  }
  let done = 0;
  for (const boss of firsts) {
    if (mine !== run) return;  // a newer run started
    status.textContent = `추천 계산 중 ${done + 1}/${firsts.length}`;
    try {
      const result = await jsonResponse(await fetch("api/raids/current/recommend", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ version: listing.version, kind: boss.kind, index: boss.index, ...options }),
      }));
      if (mine === run) showResult(boss, result);
    } catch (error) {
      if (mine === run) showResult(boss, { error: error.message });
      if (error.status === 409) { status.textContent = error.message; return; }
    }
    done += 1;
  }
  if (mine === run) status.textContent = "";
}

async function load(url, init) {
  listing = await jsonResponse(await fetch(url, init));
  showSource();
  showCalendarCheck();
  recommendAll();
}

refreshButton.addEventListener("click", async () => {
  refreshButton.disabled = true;
  status.textContent = "보스 목록과 이벤트 달력을 내려받고 있습니다.";
  try {
    await load("api/raids/current/refresh", { method: "POST" });
    await loadCalendar();
    renderList();
    const problems = [listing.events_error, listing.releases_error].filter(Boolean);
    if (problems.length) status.textContent = problems.join(" ");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    refreshButton.disabled = false;
  }
});
let pending = null;
form.addEventListener("change", () => {  // the settings bar applies at once
  clearTimeout(pending);
  pending = setTimeout(() => { if (listing) recommendAll(); }, 300);
});
form.addEventListener("submit", event => {
  event.preventDefault();
  if (listing) recommendAll();
});

spriteDownloader(document.querySelector("#sprite-tools"));

(async () => {
  try {
    const options = await jsonResponse(await fetch("api/raid/options"));
    form.elements.weather.replaceChildren(...options.weather.map(w => element("option", { value: w.id }, w.name)));
    await loadCalendar();
    await load("api/raids/current");
  } catch (error) {
    status.textContent = error.message;
    // Nothing was loaded: do not leave "불러오는 중" standing under the error (first run, 2026-12-23).
    if (!listing) {
      document.querySelector("#source").textContent = "보스 목록을 불러오지 못했습니다.";
      document.querySelector("#boss-list").replaceChildren();
    }
  }
})();
})();
