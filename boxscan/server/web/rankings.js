// Type rankings: raid attackers, Max Battle attackers and tanks, with the user's own box marked.
// The server sends more lines than are shown (limit), so a list without Shadow or Mega lines still fills
// `show` lines; the filters and the choice of list are kept in the address. Raid attackers come in two
// lists: every moveset with a move of the type ("전체", lists.raid_all) or both moves of it (lists.raid).
const rank = { data: null, kind: "raid", type: "ELECTRIC", all: true, shadow: true, mega: true, mine: false };
const SCORE = { raid: "ER", max: "피해", tank: "탱커 점수" };

function rankButton(label, pressed, onClick, attributes = {}) {
  const button = element("button", { type: "button", "aria-pressed": String(pressed), ...attributes }, label);
  button.addEventListener("click", onClick);
  return button;
}

function rankControls() {
  const tabs = document.getElementById("kind-tabs");
  tabs.replaceChildren(...Object.entries(rank.data.kinds).map(([kind, name]) => {
    const button = element("button", { type: "button", role: "tab", "aria-selected": String(kind === rank.kind) }, name);
    button.addEventListener("click", () => { rank.kind = kind; rankRender(); });
    return button;
  }));
  const picker = document.getElementById("type-picker");
  picker.replaceChildren(...rank.data.types.map(t => rankButton(t.name, t.code === rank.type,
    () => { rank.type = t.code; rankRender(); }, { class: `type-chip t-${typeCode(t.name)}` })));
  picker.querySelector('[aria-pressed="true"]')?.scrollIntoView({ block: "nearest", inline: "center" });
  const filters = document.getElementById("rank-filters");
  const raid = rank.kind === "raid";
  const mode = raid ? element("div", { class: "rank-mode", role: "group", "aria-label": "기술 조합" },
    rankButton("전체", rank.all, () => { rank.all = true; rankRender(); },
      { title: "노말 기술이나 스페셜 기술 중 하나라도 그 타입인 조합을 모두 셉니다" }),
    rankButton("같은 타입만", !rank.all, () => { rank.all = false; rankRender(); },
      { title: "노말 기술과 스페셜 기술이 둘 다 그 타입인 조합만 셉니다" })) : null;
  filters.replaceChildren(...[
    mode,
    raid ? rankButton("그림자 포함", rank.shadow, () => { rank.shadow = !rank.shadow; rankRender(); },
      { title: "그림자 포켓몬 줄을 보이거나 숨깁니다" }) : null,
    raid ? rankButton("메가·원시 포함", rank.mega, () => { rank.mega = !rank.mega; rankRender(); },
      { title: "메가진화·원시회귀 줄을 보이거나 숨깁니다" }) : null,
    rankButton("내 박스만", rank.mine, () => { rank.mine = !rank.mine; rankRender(); },
      { title: "내 박스에 있거나 진화시켜 만들 수 있는 포켓몬만 보입니다" })].filter(Boolean));
}

function rankMoves(item) {
  const mark = name => name + (item.elite.includes(name) ? "*" : "");
  if (rank.kind === "tank") {
    const kind = item.effective < 1 ? "반감" : item.effective > 1 ? "약점" : "보통";
    return `받는 피해 ×${item.effective} (${kind}) · HP ${item.hp} · 방어 ${item.defense}`;
  }
  if (rank.kind === "max") {
    if (item.special) return `${item.charged} · 다이맥스 없이 쓰는 전용 맥스 기술`;
    if (!item.fast) return item.state === "gigantamax" ? "거다이맥스 전용 기술" : item.charged;
    return `${mark(item.fast)} → ${item.charged}`;
  }
  // a move of another type (전체 list) is named with its type
  const typed = (name, type) => mark(name) + (type ? ` (${type})` : "");
  return `${typed(item.fast, item.fast_type)} / ${typed(item.charged, item.charged_type)}`;
}

function rankIv(iv) {
  if (!iv) return "";
  const sum = (iv.attack ?? 0) + (iv.defense ?? 0) + (iv.stamina ?? 0);
  return ` ${Math.round(sum / 45 * 100)}%`;
}

function rankMine(o) {
  return `#${o.code ?? "?"}${o.level ? ` Lv${o.level}` : ""}${rankIv(o.iv)}`;
}

function rankPills(kind, label, list, text, most = 3) {
  if (!list.length) return null;
  const shown = list.slice(0, most).map(o => element("span", { class: "rank-pill" }, text(o)));
  if (list.length > most) shown.push(element("span", { class: "rank-pill more" }, `외 ${list.length - most}`));
  return element("div", { class: `rank-pills ${kind}` }, element("span", { class: "rank-pill-label" }, label), ...shown);
}

function rankRow(item, number, top) {
  const bar = element("span", { class: "rank-bar" });
  bar.style.width = `${Math.max(4, item.score / top * 100)}%`;
  const evolve = item.evolve ?? [];
  const detail = rank.kind === "raid" ? `DPS ${item.dps} · TDO ${item.tdo}` : rank.kind === "max" ? "맥스 기술 1레벨" : null;
  // An earlier stage in the box: evolve the best one (IV first) instead of catching this Pokémon.
  const box = element("div", { class: "rank-box" },
    rankPills("owned", "내 박스", item.owned, rankMine),
    rankPills("evolve", item.owned.length ? "진화로 하나 더" : "진화시켜 키우기", evolve,
      o => `${o.species} ${rankMine(o)}`, 2));
  return element("li", { class: "rank-row" + (number <= 3 ? " podium" : "") + (item.owned.length ? " owned" : ""), "data-keep": item.label },
    element("span", { class: "rank-no" }, String(number)),
    avatar({ species: item.species, name: item.label, dex: item.dex, form: item.form, temp: item.temp, types: item.types }),
    element("div", { class: "rank-who" },
      element("div", { class: "rank-name" }, element("strong", {}, item.label), typeChips(item.types)),
      element("div", { class: "rank-moves" }, rankMoves(item))),
    element("div", { class: "rank-score" },
      element("div", { class: "rank-value" }, element("strong", {}, rank.kind === "max" ? String(item.score) : item.score.toFixed(1)),
        element("span", {}, ` ${SCORE[rank.kind]}`), detail ? element("small", {}, detail) : null),
      element("span", { class: "rank-track" }, bar)),
    box.childElementCount ? box : element("div", { class: "rank-box empty" }));
}

function rankItems() {
  const raid = rank.kind === "raid";
  const lists = rank.data.lists;
  const all = ((raid && rank.all && lists.raid_all) || lists[rank.kind])[rank.type] ?? [];
  return all.filter(i => !raid || ((rank.shadow || !i.shadow) && (rank.mega || !i.temp))).slice(0, rank.data.show)
    .map((item, index) => ({ item, number: index + 1 }));
}

function rankRender() {
  rankControls();
  const lines = rankItems();
  const type = rank.data.types.find(t => t.code === rank.type);
  const name = type?.name ?? rank.type;
  const mine = lines.filter(({ item }) => item.owned.length).length;
  const evolvable = lines.filter(({ item }) => !item.owned.length && (item.evolve ?? []).length).length;
  const hidden = [rank.kind === "raid" && !rank.shadow ? "그림자" : null, rank.kind === "raid" && !rank.mega ? "메가" : null]
    .filter(Boolean);
  document.getElementById("rank-note").replaceChildren(
    element("strong", {}, `${name} ${rank.data.kinds[rank.kind]}`),
    ` 상위 ${lines.length}` + (rank.kind === "tank" ? ` · ${name} 공격을 받을 때` : "")
    + (rank.kind === "raid" ? (rank.all ? ` · 기술 하나라도 ${name}` : ` · 두 기술 모두 ${name}`) : "")
    + (hidden.length ? ` · ${hidden.join("·")} 제외` : "")
    + ` · 내 박스 ${mine}종` + (evolvable ? ` · 진화로 ${evolvable}종` : ""));
  const shown = rank.mine ? lines.filter(({ item }) => item.owned.length || (item.evolve ?? []).length) : lines;
  const top = lines[0]?.item.score || 1;
  const list = document.getElementById("rank-list");
  list.className = `rank-list t-${typeCode(name)}`;
  list.replaceChildren(...shown.map(({ item, number }) => rankRow(item, number, top)));
  document.getElementById("rank-empty").hidden = shown.length > 0;
  const query = new URLSearchParams({ kind: rank.kind, type: rank.type });
  if (!rank.all) query.set("moves", "same");
  if (!rank.shadow) query.set("shadow", "0");
  if (!rank.mega) query.set("mega", "0");
  if (rank.mine) query.set("mine", "1");
  history.replaceState(null, "", `?${query}`);
}

function rankSources() {
  const when = text => new Date(text).toLocaleDateString("ko-KR");
  const releases = rank.data.releases;
  const forms = rank.data.availability;
  const parts = [];
  if (releases) parts.push(`메가·다이맥스 출시: ${releases.credit}, ${when(releases.fetched_at)} 받음`
    + ` (다이맥스 ${releases.counts.dynamax} · 거다이맥스 ${releases.counts.gigantamax} · 메가 ${releases.counts.mega})`);
  if (forms) parts.push(`포켓몬·폼·그림자 출시: ${forms.credit}, ${when(forms.fetched_at)} 받음 (출시된 폼 ${forms.released})`);
  document.getElementById("rank-source").textContent = parts.join(" · ");
  const missing = [!releases ? "메가·다이맥스" : null, !forms ? "포켓몬·폼·그림자" : null].filter(Boolean);
  const warn = document.getElementById("rank-warn");
  warn.hidden = !missing.length;
  warn.textContent = missing.length
    ? `${missing.map((name, n) => n + 1 < missing.length ? withParticle(name) : name).join(" ")} 출시 목록이 없어 게임에 없는 포켓몬도 순위에 나올 수 있습니다. 레이드 추천에서 갱신을 누르면 함께 받습니다.`
    : "";
}

async function rankLoad() {
  rank.data = await fetch("api/rankings").then(jsonResponse);
  if (!rank.data.kinds[rank.kind]) rank.kind = "raid";
  if (!rank.data.types.some(t => t.code === rank.type)) rank.type = "ELECTRIC";
  rank.data.show ??= rank.data.limit;
  rankSources();
  keepingPlace(rankRender);
}

document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(location.search);
  rank.kind = params.get("kind") ?? rank.kind;
  rank.type = params.get("type") ?? rank.type;
  rank.all = params.get("moves") !== "same";
  rank.shadow = params.get("shadow") !== "0";
  rank.mega = params.get("mega") !== "0";
  rank.mine = params.get("mine") === "1";
  const status = document.getElementById("status");
  try {
    await rankLoad();
    status.hidden = true;
  } catch (error) {
    status.textContent = error.message;
    return;
  }
  // The lists of what is released change by themselves (lists.js).
  watchLists({
    line: document.getElementById("rank-lists"),
    status,
    showing: () => ({ availability: rank.data.availability?.version ?? null, releases: rank.data.releases?.version ?? null }),
    reload: rankLoad,
  });
});
