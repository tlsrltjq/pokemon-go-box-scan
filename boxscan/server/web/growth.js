// 육성 목표 page: the stored plan, each goal with how far its box entries have got. Goals whose entries have
// reached every target move to 달성 on their own (checked by the server on each load).
const growthStatus = document.querySelector("#status");
const openList = document.querySelector("#growth-open");
const doneList = document.querySelector("#growth-done");
const jsonBox = document.querySelector("#growth-json");
const editStatus = document.querySelector("#growth-edit-status");
let currentPlan = null;

function conditionChip(condition) {
  const text = condition.ok ? `${condition.what} ${condition.want}` : `${condition.what} ${condition.now} → ${condition.want}`;
  return element("span", { class: `growth-cond${condition.ok ? " ok" : ""}` }, (condition.ok ? "✓ " : "") + text);
}

function stepLine(step) {
  const who = step.now
    ? element("a", { href: `box#${step.now.pokemon_id}` }, step.now.label)
    : element("span", { class: "growth-missing" }, `${step.label} — 박스에서 찾지 못함`);
  const moved = step.now && step.now.label !== step.label
    ? element("span", { class: "muted" }, ` (목표를 정할 때: ${step.label})`) : null;
  return element("li", { class: "growth-step" }, element("div", {}, who, moved),
    element("div", { class: "growth-conds" }, ...step.conditions.map(conditionChip)));
}

function goalCard(goal, rank) {
  const left = goal.steps.flatMap((step) => step.conditions).filter((condition) => !condition.ok).length;
  const badge = goal.state === "done" ? element("span", { class: "badge done" }, "달성")
    : goal.state === "missing" ? element("span", { class: "badge" }, "개체 없음")
    : element("span", { class: "badge neutral" }, `남은 조건 ${left}`);
  const remove = element("button", { type: "button", class: "secondary small" }, "목록에서 빼기");
  const message = element("div", { class: "save-message", role: "status" });
  remove.addEventListener("click", async () => {
    if (!confirm(`"${goal.title}" 목표를 목록에서 뺄까요?`)) return;
    remove.disabled = true;
    try {
      show(await jsonResponse(await fetch(`api/growth/goals/${encodeURIComponent(goal.id)}`, { method: "DELETE" })));
    } catch (error) {
      tell(message, error.message);
      remove.disabled = false;
    }
  });
  const facts = [["효과", goal.effect], ["비용", goal.cost], ["메모", goal.note]].filter(([, value]) => value);
  return element("li", { class: `growth-goal ${goal.state}` },
    element("header", {}, element("span", { class: "growth-rank" }, String(rank)), element("h3", {}, goal.title), badge),
    facts.length ? element("dl", { class: "growth-facts" },
      ...facts.flatMap(([label, value]) => [element("dt", {}, label), element("dd", {}, value)])) : null,
    element("ul", { class: "growth-steps" }, ...goal.steps.map(stepLine)),
    goal.done_at ? element("p", { class: "muted" }, `달성 확인: ${new Date(goal.done_at).toLocaleString()}`) : null,
    element("div", { class: "growth-actions" }, remove), message);
}

function show({ plan }) {
  currentPlan = plan;
  openList.replaceChildren();
  doneList.replaceChildren();
  const goals = plan?.goals ?? [];
  const open = goals.filter((goal) => goal.state !== "done");
  const done = goals.filter((goal) => goal.state === "done");
  goals.forEach((goal, index) => (goal.state === "done" ? doneList : openList).append(goalCard(goal, index + 1)));
  document.querySelector("#growth-empty").hidden = !plan || open.length > 0;
  document.querySelector("#growth-done-box").hidden = done.length === 0;
  document.querySelector("#growth-done-count").textContent = `${done.length}개`;
  const meta = plan ? [plan.basis && `근거: ${plan.basis}`, plan.made_at && `만든 날: ${plan.made_at}`,
    plan.made_by && `만든 이: ${plan.made_by}`, plan.updated_at && `저장: ${new Date(plan.updated_at).toLocaleString()}`]
    .filter(Boolean).join(" · ") : "";
  document.querySelector("#growth-meta").textContent = meta;
  growthStatus.textContent = plan ? `목표 ${goals.length}개 중 ${done.length}개 달성` :
    "아직 정한 육성 목표가 없습니다.";
  document.querySelector("#growth-start").hidden = Boolean(plan);
}

// The stored plan as JSON to edit: the goals and their targets, without the progress the server adds.
function editableJson(plan) {
  if (!plan) return "";
  const keep = ({ title, basis, made_at, made_by }) => ({ title, basis, made_at, made_by });
  return JSON.stringify({
    ...keep(plan),
    goals: plan.goals.map(({ id, title, effect, cost, note, steps }) => ({
      id, title, effect, cost, note,
      steps: steps.map(({ pokemon_id, species, level, fast, charged }) => ({ pokemon_id, species, level, fast, charged })),
    })),
  }, (key, value) => (value === null || (Array.isArray(value) && !value.length) ? undefined : value), 2);
}

document.querySelector("#growth-fill").addEventListener("click", () => { jsonBox.value = editableJson(currentPlan); });

document.querySelector("#growth-save").addEventListener("click", async (event) => {
  let payload;
  tell(editStatus, "");
  try {
    payload = JSON.parse(jsonBox.value);
  } catch {
    tell(editStatus, "JSON 형식이 올바르지 않습니다.");
    return;
  }
  event.target.disabled = true;
  try {
    show(await jsonResponse(await fetch("api/growth", {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })));
    document.querySelector("#growth-edit").open = false;
  } catch (error) {
    tell(editStatus, error.message);
  } finally {
    event.target.disabled = false;
  }
});

document.querySelector("#growth-clear").addEventListener("click", async () => {
  if (!currentPlan || !confirm("육성 목표 목록을 모두 지울까요?")) return;
  tell(editStatus, "");
  try {
    show(await jsonResponse(await fetch("api/growth", { method: "DELETE" })));
  } catch (error) {
    tell(editStatus, error.message);
  }
});

(async () => {
  try {
    show(await jsonResponse(await fetch("api/growth")));
  } catch (error) {
    growthStatus.textContent = error.message;
  }
})();
