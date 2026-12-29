// The current bosses with their party in order: raid bosses by tier on 레이드 추천 (/raid), Max Battle
// bosses on 맥스배틀 추천 (/max, <body data-bosses="max">). A press on a boss opens its numbers in the same card;
// another boss is calculated in a panel (raid.js or max.js). Scoped so its names do not clash with those
// scripts, which run on the same page.
(() => {
const KIND = document.body.dataset.bosses === "max" ? "max" : "raid";
const form = document.querySelector("#raids-form");
const status = document.querySelector("#raids-status");
const list = document.querySelector("#boss-list");
const tabs = document.querySelector("#tier-tabs");
let listing = null;
let run = 0;
let look = () => {};  // whether there is a new list (lists.js)
let activeTab = null;  // one tier, or null for every tier
let clearOnly = false;  // only the bosses the shown party beats
let openKey = null;  // the card that is open
const chosenParty = new Map();  // key(boss) -> the way to fight picked in its open card
const limits = new Map();  // tier -> time limit in seconds, for raids
const results = new Map();  // key(boss) -> recommendation result

const TIER_ORDER = ["mega_legendary", "5", "mega", "3", "1"];
// The tiers, most played first; one without bosses is not shown.
const TABS = KIND === "max" ? [["max", "맥스배틀", b => b.kind === "max"]] : [
  ["top", "5성·메가", b => b.kind === "raid" && !b.shadow && ["mega_legendary", "5", "mega"].includes(b.tier)],
  ["3", "3성", b => b.kind === "raid" && !b.shadow && b.tier === "3"],
  ["1", "1성", b => b.kind === "raid" && !b.shadow && b.tier === "1"],
  ["shadow", "그림자", b => b.kind === "raid" && b.shadow],
];

// Whether to dodge, always shown (2026-12-09: the user could not find whether to dodge 메가팬텀's attacks; only
// "다 맞으면서 하기" had a line). Fast attacks are always taken.
function dodgeText(s, boss) {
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
    gap = Math.abs(share) < 2 ? "피해는 거의 같습니다"
      : `다 맞으면 보스 HP의 ${Math.abs(share).toFixed(0)}%만큼 ${share > 0 ? "더" : "덜"} 깎습니다`;
  }
  return tank ? `다 맞으면서 하기 (${attack}을 피하면 덜 깎음) · ${gap}`
    : `${attack}만 피하기${boss.kind === "raid" ? " (노말어택은 맞음)" : ""} · ${gap}`;
}

function range(summary, unit = "") {
  const f = value => Math.round(Number(value)).toLocaleString();
  return summary.min === summary.max ? `${f(summary.avg)}${unit}` : `${f(summary.avg)}${unit} (${f(summary.min)}–${f(summary.max)})`;
}

// What a boss is known by, here and to the server (routes/bosses.py IDENTITY): its place in the list is another one in
// the next list, which may come while the page is open.
const identity = ({ kind, species, form, temp, shadow, tier }) => ({ kind, species, form, temp, shadow, tier });
const key = boss => Object.values(identity(boss)).map(part => part || "").join("|");
const cardOf = id => document.getElementById(`boss-row-${id}`);

// Bosses that differ only in a costume (피카츄 두 가지 의상) fight the same: one card for them.
function groups() {
  const ok = (KIND === "max" ? listing.max_battles : listing.raids).filter(b => b.status === "ok");
  const found = new Map();
  for (const boss of ok) {
    if (!found.has(key(boss))) found.set(key(boss), []);
    found.get(key(boss)).push(boss);
  }
  return [...found.values()].sort((a, b) => TIER_ORDER.indexOf(a[0].tier) - TIER_ORDER.indexOf(b[0].tier));
}

function showSource() {
  const detail = document.querySelector("#source-detail");
  if (!listing.version) {
    detail.textContent = "";
    return;
  }
  const time = new Date(listing.fetched_at).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const failed = listing.raids.filter(b => b.status !== "ok");
  detail.replaceChildren("출처 ", element("a", { href: listing.source_home, target: "_blank", rel: "noopener" }, listing.source),
    ` (레이드: LeekDuck 정리, 맥스배틀: Snacknap 정리) · ${time} 받음 · 레이드 ${listing.raids.length}개 · 맥스배틀 ${listing.max_battles.length}개` +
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
    opener(url.searchParams);
  });
  return link;
}

// "혼자", or "3명이" with other trainers.
function who() {
  const trainers = Number(readOptions().trainers) || 1;
  return trainers > 1 ? `${trainers}명이` : "혼자";
}

// A way to fight as the card says it: "253초" with "혼자 처치", or "33%" with "약 4명이면 처치" (what to do next,
// not only how far one gets).
function outcome(option, s, boss) {
  if (option.clear_s) {
    const partly = option.defeated_scenarios && option.defeated_scenarios < s.scenarios
      ? ` · 기술 ${option.defeated_scenarios}/${s.scenarios}` : "";  // some of the boss's moves prevent it
    return { clear: true, text: `${Math.round(option.clear_s)}초`, note: `${who()} 처치${partly}` };
  }
  const trainers = Number(readOptions().trainers) || 1;
  const need = option.damage > 0 ? Math.ceil(s.boss_hp / option.damage) : null;
  // A Max Battle takes at most 4 trainers, so a count beyond that says it is out of reach.
  const limit = boss.kind === "max" ? 4 : 20;
  return { clear: false, text: `${Math.min(99, Math.round((option.damage / s.boss_hp) * 100))}%`,
    note: trainers > 1 ? `${trainers}명이 할 때` : need && need <= limit ? `약 ${need}명이면 처치` : `${limit}명으로도 어려움` };
}

// The party of the card in the short form of the other ways to fight.
const shownOption = s => ({ clear_s: s.clear_s?.avg, damage: s.damage.avg, defeated_scenarios: s.defeated_scenarios });

function clears(group) {
  return Boolean(results.get(key(group[0]))?.summary?.clear_s);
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

// The three ways to play a raid that the card can show (the 카드에 보일 파티 setting), in the open card's
// switch and in the card's last line.
const PARTY_CHOICES = ["off", "evolved", "all", "loop"];
const PARTY_TITLES = { off: "메가 없이", evolved: "메가 넣기", all: "메가 모두", loop: "1~2마리 반복" };
const PARTY_SHORT = { off: "메가 없이", evolved: "메가", all: "메가", loop: "반복" };

// Each way of playing it as a short result ({ choice: brief }), and which one the card shows. A mega
// party without a mega member is the plain party, so it is left out.
function partyChoices(s) {
  const megas = s?.mega_comparison?.options ?? {};
  const shown = s?.style === "loop" ? "loop" : s?.mega_comparison?.mode ?? "off";
  const options = { off: megas.off, evolved: megas.evolved?.member ? megas.evolved : null, loop: s?.loop_comparison };
  if (shown === "all") options.all = megas.all;  // an older link that asked for every mega
  return { options, shown };
}

// The other ways of playing it, on the card: "메가 220초 · 반복 209초".
function alternatives(s, boss) {
  const { options, shown } = partyChoices(s);
  const current = (s.party ?? []).map(m => m.name).join("|");
  return PARTY_CHOICES.filter(choice => choice !== shown && options[choice] && options[choice].party.join("|") !== current)
    .map(choice => `${PARTY_SHORT[choice]} ${outcome(options[choice], s, boss).text}`).join(" · ");
}

const plainName = name => name.replace(/\s*\(.*\)$/, "");
const memberMoves = m => `${m.fast}/${m.max_move ?? m.charged ?? "스페셜어택 안 씀"}`;

// A boss the list still has although its calendar rotation ended (the source updates late).
function endedRotation(group) {
  const labels = new Set(group.map(b => b.label));
  return listing?.calendar_check?.not_in_calendar?.find(b => b.ended && labels.has(b.label))?.ended ?? null;
}

function endedText(ended) {
  return `달력상 ${atLocal(ended.end)} 종료`;
}

// The time left on the card ("6일 남음"); the open card has the day and hour too.
function shortSchedule(schedule) {
  return schedule?.split(" · ").find(part => part.endsWith("남음")) ?? schedule;
}

function bossCard(group) {
  const boss = group[0];
  const id = key(boss);
  const result = results.get(id);
  const s = result?.summary?.damage ? result.summary : null;
  const ended = endedRotation(group);
  const open = openKey === id;
  const small = (...content) => element("small", {}, ...content);
  let answer;
  if (s) {
    const { clear, text, note } = outcome(shownOption(s), s, boss);
    answer = [element("b", { class: clear ? "clear" : "" }, text),
      element("span", { class: "dealt", "aria-hidden": "true", style: `--fill:${Math.min(100, (s.damage.avg / s.boss_hp) * 100)}%` }),
      small(note), small(alternatives(s, boss))];
  } else {
    answer = [small(!result ? "계산 중" : result.error ? "계산하지 못함" : "쓸 수 있는 개체 없음")];
  }
  const line = element("button", { type: "button", class: "boss-line", "aria-expanded": String(open) },
    element("span", { class: "boss-who" },
      avatar({ dex: boss.pokemon_id, form: boss.form, temp: boss.temp, types: boss.types, name: boss.species ?? boss.label }, "lg"),
      element("span", {}, element("b", {}, boss.label), small(typeChips(boss.types)),
        small([boss.tier_name, group.length > 1 ? `모습 ${group.length}가지` : null, ended ? null : shortSchedule(bossSchedule(boss))]
          .filter(Boolean).join(" · "), ended ? element("span", { class: "warn-text" }, ` · ${endedText(ended)}`) : null))),
    element("span", { class: "boss-outcome" }, ...answer),
    !open && s?.party.length ? element("span", { class: `boss-party${s.party.length <= 3 ? " few" : ""}` }, ...s.party.map(m =>
      element("span", { title: `${m.order}. ${m.name}` },
        avatar({ dex: m.dex, form: m.form, temp: m.temp, shiny: m.shiny, name: m.name }, "xs"),
        element("span", {}, element("b", {}, plainName(m.name), m.code ? element("i", {}, ` ${m.code}`) : null), small(memberMoves(m)))))) : null);
  line.addEventListener("click", () => {
    const ring = line.matches(":focus-visible");  // the new line gets the focus of this one; Safari would ring it after a tap too
    const before = openKey;
    openKey = open ? null : id;
    if (before && before !== id) redraw(before);
    redraw(id);
    const card = cardOf(id);
    card.querySelector(".boss-line").focus({ preventScroll: true, focusVisible: ring });
    const covered = Math.max(0, document.querySelector(".appbar").getBoundingClientRect().bottom);  // it scrolls away on a phone
    if (card.getBoundingClientRect().top < covered) card.scrollIntoView();  // one above it closed
  });
  return element("li", { class: `boss-card${open ? " open" : ""}${ended ? " ended" : ""}`, id: `boss-row-${id}`, "data-keep": "card" }, line,
    open ? bossDetail(group) : null);
}

function redraw(id) {
  const group = groups().find(g => key(g[0]) === id);
  if (group) cardOf(id)?.replaceWith(bossCard(group));
}

function tabCounts() {
  const all = groups();
  return TABS.map(([id, label, test]) => [id, label, all.filter(g => test(g[0]))]).filter(([, , found]) => found.length);
}

function renderTabs() {
  const all = groups();
  const available = tabCounts();
  if (!available.some(([id]) => id === activeTab)) activeTab = null;
  tabs.hidden = KIND === "max";  // the Max Battle page has a single list
  const chip = (label, count, pressed, press) => {
    const button = element("button", { type: "button", class: "tier-tab", "aria-pressed": String(pressed) }, label,
      element("span", { class: "tab-count" }, String(count)));
    button.addEventListener("click", () => { press(); renderList(); });
    return button;
  };
  const left = tabs.scrollLeft;
  const won = all.filter(clears).length;
  tabs.replaceChildren(chip("전체", all.length, !activeTab && !clearOnly, () => { activeTab = null; clearOnly = false; }),
    ...available.map(([id, label, found]) => chip(label, found.length, activeTab === id, () => { activeTab = activeTab === id ? null : id; })),
    ...(won || clearOnly ? [chip(`${who()} 가능`, won, clearOnly, () => { clearOnly = !clearOnly; })] : []));
  tabs.scrollLeft = left;
}

function renderList() {
  if (!listing?.version) {
    tabs.replaceChildren();
    list.replaceChildren(element("p", { class: "empty" }, "저장된 보스 목록이 없습니다. '다른 보스 계산'으로는 계산할 수 있습니다."));
    renderNext();
    return;
  }
  renderTabs();
  // Ended bosses go after the open ones: they stay until the source drops them.
  const shown = tabCounts().filter(([id]) => !activeTab || id === activeTab).map(([id, label, found]) => [id, label, found
    .filter(group => !clearOnly || clears(group))
    .sort((a, b) => Number(Boolean(endedRotation(a))) - Number(Boolean(endedRotation(b))))]).filter(([, , found]) => found.length);
  list.replaceChildren(...(shown.length ? shown.flatMap(([id, label, found]) => [
    ...(KIND === "max" ? [] : [element("h2", { class: "tier-head" }, element("img", { class: "egg", src: `/assets/art/egg-${id}.png`, alt: "" }), label, element("span", { class: "tab-count" }, String(found.length)))]),
    element("ul", { class: "boss-cards" }, ...found.map(bossCard))])
    : [element("p", { class: "empty" }, clearOnly ? `${who()} 쓰러뜨릴 수 있는 보스가 없습니다.` : KIND === "max"
      ? "지금 맥스배틀 보스가 없습니다. 출처의 현재 목록과 이벤트 달력(진행 중이거나 7일 안에 시작)을 봅니다. 평소 파워스폿 보스는 '다른 보스 계산'으로 계산하세요."
      : "출처의 현재 레이드 보스 목록이 비어 있습니다.")]));
  renderNext();
}

// One label with its value; none when there is nothing to say.
function fact(label, ...value) {
  const content = value.flat().filter(part => part !== null && part !== undefined && part !== false && part !== "");
  return content.length ? [element("dt", {}, label), element("dd", {}, ...content)] : [];
}

// The open card: when the boss is on, the ways to fight it, the party in order and the numbers behind it.
function bossDetail(group) {
  const boss = group[0];
  const result = results.get(key(boss));
  const s = result?.summary;
  const ended = endedRotation(group);
  const schedule = ended ? `${endedText(ended)} (${ended.name}) · 출처 목록에 아직 남아 있음` : bossSchedule(boss);
  const page = boss.kind === "max" ? "max" : "raid";
  const manual = openInForm(element("a", { class: "button secondary", href: `${page}?${detailParams(boss)}` },
    boss.kind === "max" ? "이 보스 직접 계산 (회피·구슬·제한 시간 등)" : "이 보스 직접 계산 (날씨·회피·재입장 등)"),
  () => `${page}?${detailParams(boss)}`);
  const problem = !result ? "계산하고 있습니다." : result.error ? result.error
    : !s?.damage ? `추천에 쓸 수 있는 개체가 없습니다 (제외 ${s?.excluded ?? 0}마리).` : null;
  return element("div", { class: "boss-open" },
    boss.tier_source ? tierPicker(boss) : null,
    element("div", { class: "boss-columns" },
      element("div", {}, ...(problem ? [element("p", { class: result ? "warn-text" : "muted" }, problem)] : partyDetail(boss, s))),
      element("dl", { class: "facts" },
        ...(problem ? [] : partyFacts(boss, s)),
        ...fact("일정", schedule),
        ...fact("잡을 때", boss.source.cp_range ? `CP ${boss.source.cp_range[0]}–${boss.source.cp_range[1]}` : null),
        ...fact("출처 모습", group.length > 1 ? `${group.map(b => b.variant ?? "기본").join(", ")} (같은 능력치)` : boss.variant),
        ...fact("참고", ...boss.notes.map(note => element("small", {}, note))),
        ...fact("계산", s?.engine ? element("small", {}, `${result.cached ? "저장된 결과" : "새로 계산"} · ${s.engine} · ${s.ruleset} · 기준 데이터 ${s.reference}` +
          (s.search_approximate ? " · 후보를 줄인 근사 탐색" : "")) : null))),
    element("p", {}, manual));
}

// The way to fight that the open card shows: the card's own party unless another one was picked.
function pickedParty(boss, s) {
  const { options, shown } = partyChoices(s);
  const choices = PARTY_CHOICES.filter(choice => options[choice]?.members);
  const picked = choices.includes(chosenParty.get(key(boss))) ? chosenParty.get(key(boss)) : shown;
  return { options, choices, picked, own: picked === shown };
}

function partyDetail(boss, s) {
  const { options, choices, picked, own } = pickedParty(boss, s);
  // The other parties come with less about each member; what the card's own party knows is filled in.
  const known = new Map(s.party.map(m => [`${m.name}|${m.code}`, m]));
  const members = own ? s.party : options[picked].members.map(m => ({ ...known.get(`${m.name}|${m.code}`), damage: null, ...m }));
  const rows = members.map(m => element("tr", {}, element("td", {}, String(m.order)),
    element("td", {}, element("div", { class: "member" },
      avatar({ dex: m.dex, form: m.form, temp: m.temp, shiny: m.shiny, name: m.name }, "xs"),
      element("div", {}, element("b", {}, m.name), m.code ? ` ${m.code}` : "",
        m.iv ? element("small", {}, `Lv ${m.level} · ${m.iv.attack}/${m.iv.defense}/${m.iv.stamina}`) : null,
        m.fast ? element("small", {}, `${m.fast} / ${m.charged ?? "스페셜어택 안 씀"}`) : null,
        m.max_move ? element("small", {}, [m.max_move, m.plan].filter(Boolean).join(" · ")) : null,
        m.mega && !m.mega_evolved ? element("small", { class: "warn-text" }, "아직 메가진화 안 함") : null))),
    element("td", { class: "right" }, ...(!m.damage ? [] : m.damage.max > 0 || boss.kind === "max"
      ? [element("b", {}, Math.round(m.damage.avg).toLocaleString()), m.damage.min === m.damage.max ? null
        : element("small", {}, `${Math.round(m.damage.min).toLocaleString()}–${Math.round(m.damage.max).toLocaleString()}`)]
      : [element("small", {}, "나오기 전에 끝남")]))));
  const modes = choices.length > 1 ? element("div", { class: "boss-modes", role: "group", "aria-label": "싸우는 방법" }, ...choices.map(choice => {
    const { clear, text } = outcome(options[choice], s, boss);
    const button = element("button", { type: "button", "aria-pressed": String(choice === picked) }, PARTY_TITLES[choice],
      element("b", { class: clear ? "clear" : "" }, text));
    button.addEventListener("click", () => {
      const ring = button.matches(":focus-visible");
      chosenParty.set(key(boss), choice);
      redraw(key(boss));
      cardOf(key(boss))?.querySelector(".boss-modes [aria-pressed=true]")?.focus({ preventScroll: true, focusVisible: ring });
    });
    return button;
  })) : null;
  return [modes, element("table", { class: "party-table" },
    element("thead", {}, element("tr", {}, element("th", {}, ""), element("th", { scope: "col" }, "출전 순서"),
      element("th", { scope: "col", class: "right" }, own ? "평균 피해" : ""))),
    element("tbody", {}, ...rows)), nameHelp(members),
  own && s.shortfall ? element("p", { class: "warn-text" }, s.shortfall) : null,
  // Without the other parties to pick from (older results) the difference a mega makes is a line.
  ...(modes || boss.kind === "max" ? [] : megaLines(s.mega_comparison))].filter(Boolean);
}

function partyFacts(boss, s) {
  const { options, picked, own } = pickedParty(boss, s);
  const option = own ? { ...shownOption(s), faints: s.faints?.avg, flees: s.flees?.avg, rejoins: s.rejoins?.avg } : options[picked];
  const number = value => Math.round(value).toLocaleString();
  const limit = boss.kind === "raid" && limits.has(boss.tier) ? ` · 제한 ${limits.get(boss.tier)}초` : "";
  const partly = option.defeated_scenarios < s.scenarios;
  const moves = found => found?.map(m => element("span", { class: `type-chip t-${typeCode(m.type)}`, title: m.type }, m.name));
  const loop = picked === "loop";
  const delay = s.rejoin_delay_s ?? option.rejoin_delay_s;
  // Revives and potions the run would use, roughly: a fainted one needs both, one that fled a potion.
  const items = boss.kind === "raid" && option.faints != null
    ? `기력의조각 ${Math.round(option.faints)}개 · 상처약 ${Math.round(option.faints + (option.flees ?? 0))}개` : null;
  const shadow = own ? s.shadow : null;
  return [
    ...fact("처치 시간", option.clear_s ? `${own ? range(s.clear_s, "초") : `${number(option.clear_s)}초`}${limit}` : null),
    ...fact("깎는 양", option.clear_s ? null : `${own ? range(s.damage) : number(option.damage)} / ${number(s.boss_hp)}${limit}`),
    ...fact("보스 HP", option.clear_s ? number(s.boss_hp) : null),
    ...fact("보스 기술", option.clear_s ? element("span", { class: partly ? "warn-text" : "" },
      `${s.scenarios}가지 조합 중 ${option.defeated_scenarios}가지에서 처치`) : `${s.scenarios}가지 조합의 평균`),
    ...fact("노말어택", moves(s.boss_moves?.fast)),
    ...fact("스페셜어택", moves(s.boss_moves?.charged)),
    ...fact("회피", own ? dodgeText(s, boss) : null),
    ...fact(loop ? "반복" : "재입장", boss.kind !== "raid" ? null
      : loop ? [`체력이 한 번 더 맞으면 쓰러질 만큼 줄면 도망쳐 회복하고 ${delay ?? 10}초 뒤 다시 들어감`,
        element("small", {}, `평균 도망 ${option.flees ?? 0}번 · 기절 ${option.faints ?? 0}마리`)]
      : delay == null ? "재입장 없음"
      : [`모두 기절하면 ${delay}초 뒤 같은 파티로 · 평균 ${option.rejoins ?? 0}번`, element("small", {}, `평균 기절 ${option.faints ?? 0}마리`)]),
    ...fact("회복 아이템", items, items ? element("small", {}, "어림값이고 추천 순위에는 안 씁니다") : null),
    ...fact("그림자", shadow ? [shadow.enraged_s == null ? "이 피해로는 격앙하지 않습니다" : `평균 ${shadow.enraged_s}초에 격앙 (진정 안 함)`,
      shadow.comparison ? element("small", {}, `바로 진정하면 피해 ${number(shadow.comparison.damage)}`) : null] : null),
    ...fact("메가", picked === "evolved" || picked === "all" || (loop && option.member)
      ? [option.member ? `${option.member}${option.code ? ` ${option.code}` : ""}${option.evolved === false ? " (아직 메가진화 안 함)" : ""}` : "넣어도 나아지지 않아 안 넣음",
        element("small", {}, "메가는 한 번에 하나만 유지되어 한 파티에 하나만 넣습니다"),
        option.plus_move && !option.plus_confirmed ? element("small", {}, `${option.plus_move}는 화면으로 확인하지 않아, 게임 데이터대로 쓸 수 있다고 봤습니다`) : null] : null),
  ];
}

// What the number and the marks after the names mean, only those in this party.
function nameHelp(party) {
  const marks = NAME_MARKS.filter(([, mark]) => party.some(m => m.name.includes(mark))).map(([, mark, label]) => `${mark} ${label}`);
  const parts = [party.some(m => m.code) ? "숫자는 내 박스의 관리 번호" : null, ...marks].filter(Boolean);
  return parts.length ? element("p", { class: "muted" }, `이름 뒤 ${parts.join(" · ")}`) : null;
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
    element("div", { class: "next-rail", "data-keep": "next" }, ...items.slice(0, 12).map(({ boss, event }) => {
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
      // The tier is part of what the boss is known by: it is another one now.
      const updated = listing.max_battles.find(b => b.tier_source && b.species === boss.species && b.form === boss.form);
      openKey = updated ? key(updated) : null;
      renderList();
      if (updated && !results.has(key(updated))) await recommendOne(updated);
    } catch (error) {
      note.textContent = error.message;
      select.disabled = false;
    }
  });
  return element("label", { class: "tier-picker" }, element("span", {}, "게임에서 본 등급"), select, note);
}

async function recommendOne(boss, options = readOptions(), mine = run) {
  let result;
  try {
    result = await jsonResponse(await fetch("api/raids/current/recommend", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...identity(boss), ...options }),
    }));
  } catch (error) {
    if (error.status === 404) await look();  // the boss has just gone from the list: a new one is shown now
    result = { error: error.message };
  }
  if (mine === run) showResult(boss, result);
}

function showResult(boss, result) {
  const before = results.get(key(boss));
  if (before?.summary && (result.error || JSON.stringify(before.summary) === JSON.stringify(result.summary))) return;
  results.set(key(boss), result);
  if (clearOnly) { renderList(); return; }  // the result decides whether the boss is in the list
  redraw(key(boss));
  renderTabs();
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

// The folded settings in words, so the conditions behind the results stay visible.
function showOptions() {
  const chosen = name => form.elements[name]?.selectedOptions?.[0]?.textContent ?? null;
  const trainers = Number(form.elements.trainers.value) || 1;
  const rejoin = form.elements.rejoin?.value;
  document.querySelector("#options-now").textContent = [trainers > 1 ? `${trainers}명이 함께` : "혼자", form.elements.weather.value ? chosen("weather") : "날씨 없음", chosen("party"),
    rejoin == null ? null : rejoin ? `재입장 ${rejoin}초` : "재입장 없음"].filter(Boolean).join(" · ");
}

// How far the calculations are, in the page's status line, and nothing when they are over; other words there stay.
function showProgress(text) {
  if (text || status.dataset.progress) status.textContent = text;
  status.dataset.progress = text;
}

// Nothing is calculated for a page of a phone app that nobody looks at: the next boss waits until they are back.
const looked = () => (!IN_APP || !document.hidden ? null
  : new Promise(resolve => document.addEventListener("visibilitychange", resolve, { once: true })));

// Calculates the bosses of the tier on screen first, then the rest. `anew`: the list was read again and the settings are
// the same, so what is shown stays until something else comes for it.
async function recommendAll(anew = false) {
  const mine = ++run;
  const options = readOptions();
  showProgress("");
  if (!anew) {
    results.clear();
    renderList();
  }
  if (!listing.version) return;  // no list of bosses is stored yet: there is nothing to ask the server for
  const tabTest = TABS.find(([id]) => id === activeTab)?.[2] ?? (() => false);
  let firsts = groups().map(g => g[0]).sort((a, b) => tabTest(b) - tabTest(a));
  // Saved results (also those the server calculated ahead) all at once; only the rest one by one.
  try {
    const saved = await jsonResponse(await fetch("api/raids/current/cached", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: KIND, ...options }),
    }));
    if (mine !== run) return;
    const found = new Map(saved.results.map(result => [key(result), result]));
    for (const boss of firsts) if (found.has(key(boss))) showResult(boss, found.get(key(boss)));
    firsts = firsts.filter(boss => !found.has(key(boss)));
  } catch {
    // Then every one of them is asked for.
  }
  for (const [done, boss] of firsts.entries()) {
    await looked();
    if (mine !== run) return;  // a newer run started
    showProgress(`추천 계산 중 ${done + 1}/${firsts.length}`);
    await recommendOne(boss, options, mine);
  }
  if (mine === run) showProgress("");
}

async function read() {
  await loadCalendar().catch(() => {});  // its dates are on the cards; without it the bosses are still shown
  listing = await jsonResponse(await fetch("api/raids/current"));
  showSource();
  showCalendarCheck();
}

// There is a new list, or an event has begun or ended: the open card, the settings and the place on the page stay.
async function reload() {
  if (!listing) return start();  // it could not be read when the page opened
  await read();
  const there = new Set(groups().map(group => key(group[0])));
  for (const id of [...results.keys()]) if (!there.has(id)) results.delete(id);
  keepingPlace(renderList);
  recommendAll(true);
}

let pending = null;
form.addEventListener("change", () => {  // the settings apply at once
  showOptions();
  clearTimeout(pending);
  pending = setTimeout(() => { if (listing) recommendAll(); }, 300);
});
form.addEventListener("submit", event => {
  event.preventDefault();
  if (listing) recommendAll();
});

spriteDownloader(document.querySelector("#sprite-tools"));

async function start() {
  try {
    const options = await jsonResponse(await fetch("api/raid/options"));
    for (const tier of options.tiers) limits.set(tier.id, tier.time_limit);
    form.elements.weather.replaceChildren(...options.weather.map(w => element("option", { value: w.id }, w.name)));
    showOptions();
    await read();
    status.textContent = "";
    recommendAll();
  } catch (error) {
    status.textContent = error.message;
    showOptions();
    // Nothing was loaded: do not leave "불러오는 중" standing under the error (first run, 2026-12-23).
    document.querySelector("#source").textContent = "보스 목록을 불러오지 못했습니다.";
    list.replaceChildren();
    throw error;
  }
}

start().catch(() => {}).finally(() => {
  look = watchLists({
    line: document.querySelector("#source"),
    status,
    showing: () => ({ bosses: listing?.version ?? null, events: calendar?.version ?? null }),
    until: () => listing?.until,
    more: () => Object.entries(listing?.errors ?? {}).map(([name, error]) =>
      element("span", { class: "warn-text" }, ` · ${name}을(를) 받지 못함: ${error}`)),
    reload,
  });
});
})();
