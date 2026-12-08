// Type rankings: raid attackers, Max Battle attackers and tanks, with the user's own box marked.
const rank = { data: null, kind: "raid", type: "ELECTRIC" };
const SCORE = { raid: "ER", max: "맥스 기술 피해", tank: "탱커 점수" };

function rankTabs() {
  const tabs = document.getElementById("kind-tabs");
  tabs.replaceChildren(...Object.entries(rank.data.kinds).map(([kind, name]) => {
    const button = element("button", { type: "button", role: "tab", "aria-selected": String(kind === rank.kind) }, name);
    button.addEventListener("click", () => { rank.kind = kind; rankRender(); });
    return button;
  }));
  const picker = document.getElementById("type-picker");
  picker.replaceChildren(...rank.data.types.map(t => {
    const button = element("button", { type: "button", class: `type-chip t-${typeCode(t.name)}`,
      "aria-pressed": String(t.code === rank.type) }, t.name);
    button.addEventListener("click", () => { rank.type = t.code; rankRender(); });
    return button;
  }));
}

function rankMoves(item) {
  const mark = name => name + (item.elite.includes(name) ? "*" : "");
  if (rank.kind === "tank") return `받는 피해 ×${item.effective} · HP ${item.hp} · 방어 ${item.defense}`;
  if (rank.kind === "max") return item.fast ? `${mark(item.fast)} → ${item.charged}` : item.charged;
  return `${mark(item.fast)} / ${mark(item.charged)}`;
}

function rankIv(iv) {
  if (!iv) return "";
  const sum = (iv.attack ?? 0) + (iv.defense ?? 0) + (iv.stamina ?? 0);
  return ` ${Math.round(sum / 45 * 100)}%`;
}

function rankMine(o) {
  return `#${o.code ?? "?"}${o.level ? ` Lv${o.level}` : ""}${rankIv(o.iv)}`;
}

function rankRow(item, index, top) {
  const score = rank.kind === "raid" ? `ER ${item.score} · DPS ${item.dps}` : `${SCORE[rank.kind]} ${item.score}`;
  const bar = element("span", { class: "rank-bar" });
  bar.style.width = `${Math.max(4, item.score / top * 100)}%`;
  const owned = item.owned.length
    ? element("span", { class: "rank-owned" }, "내 박스: " + item.owned.slice(0, 4).map(rankMine).join(", ")
        + (item.owned.length > 4 ? ` 외 ${item.owned.length - 4}` : ""))
    : null;
  // An earlier stage in the box: evolve the best one (IV first) instead of catching this Pokémon.
  const evolve = (item.evolve ?? []).length
    ? element("span", { class: "rank-evolve" }, (item.owned.length ? "진화로 하나 더: " : "진화시켜 키우기: ")
        + item.evolve.slice(0, 2).map(o => `${o.species} ${rankMine(o)}`).join(", ")
        + (item.evolve.length > 2 ? ` 외 ${item.evolve.length - 2}` : ""))
    : null;
  return element("li", { class: "rank-row" + (item.owned.length ? " owned" : (item.evolve ?? []).length ? " evolvable" : "") },
    element("span", { class: "rank-no" }, String(index + 1)),
    avatar({ species: item.species, name: item.label, dex: item.dex, form: item.form, temp: item.temp, types: item.types }),
    element("div", { class: "rank-main" },
      element("div", { class: "rank-name" }, element("strong", {}, item.label), typeChips(item.types)),
      element("div", { class: "muted" }, rankMoves(item)),
      element("div", { class: "rank-score" }, element("span", { class: "rank-track" }, bar), element("span", {}, score)),
      owned, evolve));
}

function rankRender() {
  rankTabs();
  const items = rank.data.lists[rank.kind][rank.type] ?? [];
  const name = rank.data.types.find(t => t.code === rank.type)?.name ?? rank.type;
  const mine = items.filter(i => i.owned.length).length;
  const evolvable = items.filter(i => !i.owned.length && (i.evolve ?? []).length).length;
  document.getElementById("rank-note").textContent =
    `${name} ${rank.data.kinds[rank.kind]} 상위 ${items.length}위` + (rank.kind === "tank" ? ` (${name} 공격을 받을 때)` : "")
    + ` · 내 박스 ${mine}종` + (evolvable ? ` · 진화 전 개체로 키울 수 있는 ${evolvable}종` : "");
  const top = items[0]?.score || 1;
  document.getElementById("rank-list").replaceChildren(...items.map((item, i) => rankRow(item, i, top)));
  const query = new URLSearchParams({ kind: rank.kind, type: rank.type });
  history.replaceState(null, "", `?${query}`);
}

document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(location.search);
  rank.kind = params.get("kind") ?? rank.kind;
  rank.type = params.get("type") ?? rank.type;
  const status = document.getElementById("status");
  try {
    rank.data = await fetch("api/rankings").then(jsonResponse);
    if (!rank.data.kinds[rank.kind]) rank.kind = "raid";
    if (!rank.data.types.some(t => t.code === rank.type)) rank.type = "ELECTRIC";
    status.textContent = "";
    const source = rank.data.releases;
    document.getElementById("rank-source").textContent = source
      ? `출시 목록: ${source.credit} · ${new Date(source.fetched_at).toLocaleString("ko-KR")} 받음 · 다이맥스 ${source.counts.dynamax} · 거다이맥스 ${source.counts.gigantamax} · 메가 ${source.counts.mega}`
      : "출시 목록을 아직 받지 않았습니다. 레이드 추천에서 갱신을 누르면 다이맥스·메가 출시 목록도 받습니다.";
    rankRender();
  } catch (error) {
    status.textContent = error.message;
  }
});
