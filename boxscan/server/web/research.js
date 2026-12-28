// 리서치 page: the field research tasks from PokéStops and the Pokémon each gives (2026-12-15 사용자 요청: its
// own page, kinds as tabs like the 레이드 추천 tiers, nothing folded). The name search keeps the tasks that give
// that Pokémon, in every tab, and marks it.
const questStatus = document.querySelector("#status");
const questTabs = document.querySelector("#quest-tabs");
const questList = document.querySelector("#quest-list");
const questSearch = document.querySelector("#quest-search");
const questRefresh = document.querySelector("#refresh");
let research = null;
let activeKind = "all";

const matchesName = (reward, text) => !text || [reward.name, reward.species, reward.english].some(n => n?.includes(text));

function rewardTile(reward, hit) {
  return element("li", { class: `quest-reward t-${typeCode(reward.types?.[0])}${hit ? " hit" : ""}`, title: reward.english },
    avatar({ ...reward, name: reward.species ?? reward.name }, "md"),
    element("span", { class: "quest-reward-name" }, reward.name,
      reward.shiny ? element("span", { class: "quest-shiny", title: "이로치 나옴" }, " ✦") : null),
    reward.best_cp ? element("span", { class: "quest-cp", title: reward.cp_min ? `CP ${reward.cp_min}–${reward.best_cp}` : "" },
      element("small", {}, "100%"), ` CP ${reward.best_cp}`) : element("span", { class: "quest-cp none" }, "CP 모름"));
}

function questCard(task, kind, text) {
  return element("article", { class: `quest-card k-${kind}` },
    element("header", {},
      element("strong", {}, task.text),
      task.text !== task.english ? element("span", { class: "quest-english" }, task.english) : null),
    element("ul", { class: "quest-rewards" }, ...task.rewards.map(r => rewardTile(r, Boolean(text) && matchesName(r, text)))));
}

function filtered(text) {
  return research.groups.map(group => ({ ...group,
    tasks: group.tasks.filter(task => task.rewards.some(r => matchesName(r, text))) })).filter(g => g.tasks.length);
}

function showResearch() {
  const text = questSearch.value.trim();
  const groups = filtered(text);
  const total = groups.reduce((n, g) => n + g.tasks.length, 0);
  if (activeKind !== "all" && !groups.some(g => g.type === activeKind)) activeKind = "all";
  const tabs = [["all", "전체", total], ...groups.map(g => [g.type, g.name, g.tasks.length])];
  questTabs.replaceChildren(...tabs.map(([kind, label, count]) => {
    const tab = element("button", { type: "button", role: "tab", class: `tier-tab k-${kind}`, "aria-selected": String(kind === activeKind) },
      label, element("span", { class: "tab-count" }, String(count)));
    tab.addEventListener("click", () => { activeKind = kind; showResearch(); });
    return tab;
  }));
  if (!groups.length) {
    questList.replaceChildren(element("p", { class: "muted" }, text ? `'${text}'(을)를 주는 과제가 없습니다.` : "과제가 없습니다."));
    return;
  }
  const shown = activeKind === "all" ? groups : groups.filter(g => g.type === activeKind);
  questList.replaceChildren(...shown.map(group => element("section", { class: `quest-group k-${group.type}` },
    activeKind === "all" ? element("h2", {}, group.name, element("span", { class: "tab-count" }, `${group.tasks.length}개`)) : null,
    element("div", { class: "quest-grid" }, ...group.tasks.map(task => questCard(task, group.type, text))))));
}

async function loadResearch() {
  try {
    research = await jsonResponse(await fetch("api/research"));
  } catch (error) {
    research = null;
    questStatus.textContent = error.message;
  }
  const source = document.querySelector("#research-source");
  const credit = document.querySelector("#research-credit");
  if (!research?.version) {
    source.textContent = IN_APP ? "저장된 리서치 목록이 없습니다." : "리서치 목록을 아직 받지 않았습니다. 갱신을 누르면 받습니다.";
    credit.textContent = "";
    questTabs.replaceChildren();
    questList.replaceChildren();
    return;
  }
  const fetched = new Date(research.fetched_at);
  source.textContent = `과제 ${research.count}개 · ${fetched.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })} 받음`;
  credit.textContent = `출처: ${research.credit} (${research.source}). 포켓몬 보상만 실려 있고 아이템·별의모래 보상은 없습니다. `
    + "100% CP는 보상 CP 범위의 최댓값입니다. 과제 문장은 아는 형식만 한국어로 바꾸고, 나머지는 출처의 영어 그대로 둡니다. "
    + "출처의 이로치 표시는 2026-12-15에 모두 '안 나옴'이라 믿지 않습니다(표시가 있으면 ✦).";
  showResearch();
}

questSearch.addEventListener("input", showResearch);

questRefresh.addEventListener("click", async () => {
  questRefresh.disabled = true;
  questStatus.textContent = "리서치 목록을 보스 목록·이벤트 달력과 함께 내려받고 있습니다.";
  try {
    const listing = await jsonResponse(await fetch("api/raids/current/refresh", { method: "POST" }));
    await loadResearch();
    questStatus.textContent = listing.events_error ?? "";
  } catch (error) {
    questStatus.textContent = error.message;
  } finally {
    questRefresh.disabled = false;
  }
});

spriteDownloader(document.querySelector("#sprite-tools"));
loadResearch();
