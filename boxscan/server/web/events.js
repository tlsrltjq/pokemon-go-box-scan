// 이벤트 page: the saved event calendar, the boss list check, and the refresh button (which fetches
// the calendar together with the raid boss list, as the 레이드 추천 page does).
const eventStatus = document.querySelector("#status");
const eventRefresh = document.querySelector("#refresh");

// The boss list is only read for the check; without game data or a list the check is left out.
async function loadListCheck(url = "api/raids/current", init) {
  const listing = await jsonResponse(await fetch(url, init));
  listCheckBadge(listing.calendar_check);
  return listing;
}

eventRefresh.addEventListener("click", async () => {
  eventRefresh.disabled = true;
  eventStatus.textContent = "이벤트 달력과 보스 목록을 내려받고 있습니다.";
  try {
    const listing = await loadListCheck("api/raids/current/refresh", { method: "POST" });
    await loadCalendar();
    await loadResearch();
    eventStatus.textContent = listing.events_error ?? "";
  } catch (error) {
    eventStatus.textContent = error.message;
  } finally {
    eventRefresh.disabled = false;
  }
});

// 필드 리서치: the tasks from PokéStops grouped by kind (folded), each with the Pokémon it can give, a
// shiny mark and the 100% CP. Typing a Pokémon name keeps only the tasks that give it and opens them.
const researchBox = document.querySelector("#research");
let research = null;

function rewardChip(reward, hit) {
  return element("span", { class: `research-reward${hit ? " hit" : ""}`,
    title: [reward.english, reward.cp_min && reward.best_cp ? `CP ${reward.cp_min}–${reward.best_cp}` : null].filter(Boolean).join(" · ") },
    avatar({ ...reward, name: reward.species ?? reward.name }, "sm"),
    element("span", { class: "research-name" }, reward.name, reward.shiny ? element("span", { class: "research-shiny", title: "이로치 나옴" }, "✦") : null),
    reward.best_cp ? element("span", { class: "research-cp", title: "개체값 100%일 때 CP" }, `100% CP ${reward.best_cp}`) : null);
}

function showResearch() {
  if (!research?.groups?.length) {
    researchBox.hidden = true;
    return;
  }
  const search = researchBox.querySelector("#research-search")?.value.trim() ?? "";
  const shinyOnly = researchBox.querySelector("#research-shiny")?.checked ?? false;
  const matches = reward => (!search || [reward.name, reward.species, reward.english].some(n => n?.includes(search)))
    && (!shinyOnly || reward.shiny);
  const groups = research.groups.map(group => ({ ...group,
    tasks: group.tasks.filter(task => task.rewards.some(matches)) })).filter(group => group.tasks.length);
  const filtering = Boolean(search || shinyOnly);
  const list = element("div", { class: "research-groups" }, ...(groups.length ? groups.map(group => {
    const box = element("details", { class: "event-group research-group" },
      element("summary", {}, group.name, element("span", { class: "tab-count" }, `${group.tasks.length}개`)),
      element("ul", { class: "research-list" }, ...group.tasks.map(task => element("li", { class: "research-task" },
        element("strong", { title: task.english }, task.text),
        element("div", { class: "research-rewards" }, ...task.rewards.filter(r => !shinyOnly || r.shiny)
          .map(r => rewardChip(r, Boolean(search) && matches(r))))))));
    box.open = filtering;
    return box;
  }) : [element("p", { class: "muted" }, "조건에 맞는 과제가 없습니다.")]));
  const old = researchBox.querySelector(".research-groups");
  if (old) {
    old.replaceWith(list);
    return;
  }
  const input = element("input", { id: "research-search", type: "search", placeholder: "포켓몬 이름으로 찾기", autocomplete: "off" });
  const shiny = element("input", { id: "research-shiny", type: "checkbox" });
  input.addEventListener("input", showResearch);
  shiny.addEventListener("change", showResearch);
  researchBox.replaceChildren(
    element("div", { class: "row-head" }, element("h2", {}, "필드 리서치"),
      element("span", { class: "muted" }, `포켓스톱 과제 ${research.count}개 · 보상 포켓몬`)),
    element("div", { class: "research-tools" }, input,
      // the source marked no reward shiny on 2026-12-15, so the filter shows only when some reward is
      research.groups.some(g => g.tasks.some(t => t.rewards.some(r => r.shiny)))
        ? element("label", { class: "research-toggle" }, shiny, element("span", {}, "이로치 나오는 것만")) : null),
    list);
  researchBox.hidden = false;
}

async function loadResearch() {
  try {
    research = await jsonResponse(await fetch("api/research"));
  } catch {
    research = null;
  }
  const credit = document.querySelector("#research-credit");
  if (credit) credit.textContent = research?.version
    ? `필드 리서치: ${research.credit} · ${new Date(research.fetched_at).toLocaleString("ko-KR")} 받음. 포켓몬 보상만 실려 있고(아이템·별의모래 없음), 100% CP는 보상 CP 범위의 최댓값입니다. 과제 문장은 아는 형식만 한국어로 바꾸고 나머지는 출처의 영어 그대로 둡니다.`
    : "필드 리서치 목록은 아직 받지 않았습니다. 갱신을 누르면 함께 받습니다.";
  showResearch();
}

spriteDownloader(document.querySelector("#sprite-tools"));

(async () => {
  await loadCalendar();
  await loadResearch();
  try {
    await loadListCheck();
  } catch {
    // no game data or boss list yet: the calendar is still shown
  }
})();
