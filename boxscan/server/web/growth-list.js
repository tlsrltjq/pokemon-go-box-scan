// 육성 목록 뽑기: whom to grow next, worked out by the app from the box alone (growth_list.py). One button; the settings
// are folded. While a list is being made the page asks every second how far it is, and shows each item as it stands.
const maker = document.querySelector("#maker");
const goalBox = maker.querySelector("#maker-goals");
const capSelect = maker.querySelector("[name=cap]");
const keepSelect = maker.querySelector("[name=keep]");
const ownedBox = maker.querySelector("#maker-owned");
const candyBox = maker.querySelector("#maker-candies");
const startButton = maker.querySelector("#maker-start");
const anewButton = maker.querySelector("#maker-anew");
const makerStatus = maker.querySelector("#maker-status");
const progressBox = maker.querySelector("#maker-progress");
const listBox = maker.querySelector("#maker-list");
const GOAL_HINTS = {
  soon: "지금 열렸거나 28일 안에 열릴 레이드 보스를 두 배로 셉니다.",
  lasting: "자주 돌아오는 대표 보스로 셉니다.",
};
const STAGES = {
  look: () => "박스를 살펴보고 있습니다.",
  parties: () => "지금 박스로 보스마다 파티를 짜고 있습니다.",
  estimate: () => "키우면 나아질 포켓몬을 어림하고 있습니다.",
  choose: () => "비용에 견줘 가장 나은 것을 고르고 있습니다.",
  confirm: who => `${nameOf(who)}: 키운 파티를 제대로 계산하고 있습니다.`,
  item: () => "다음 것을 고르고 있습니다.",
};
const CHANGES = { box: "박스", resources: "별의모래·사탕·아이템 수", settings: "설정", bosses: "보스 목록",
  program: "계산 방식이나 기준 데이터" };
const numberInputs = new Map();  // "stardust" or "candy:딥상어동" -> its input
const cards = new Map();  // rank -> { text, node }: a card that did not change stays as it is, opened or not
let listView = null;
let nextLook = null;
let missed = false;  // the last look had no answer
let turn = Promise.resolve();  // see inTurn
let unanswered = 0;  // presses and changed fields that wait for their answer
let answers = 0;  // the answer to a look from before one of these is out of date
let troubles = 0;
let resting = 0;  // presses on buttons that wait for their answer
let screenLock = null;

const nameOf = label => label.split(" (")[0];
const amount = value => value.toLocaleString("ko-KR");

// ---------------------------------------------------------------- asking and answering

async function askList(path = "", method = "GET", body = null) {
  const answer = await fetch(`api/growth/list${path}`, body === null ? { method } : {
    method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(() => null);
  if (!answer) throw new Error("앱이 대답하지 않습니다. 앱이 켜져 있는지 확인해 주세요.");  // the browser's text is English
  return jsonResponse(answer);
}

// Presses and changed fields are answered one after the other, each on top of what the one before has left. Behind one
// that was refused the rest is not done: the user reads why first. Tells whether it went well.
function inTurn(work, done = () => "") {
  const before = troubles;
  unanswered += 1;
  clearTimeout(nextLook);
  const mine = turn.then(async () => {
    let view = null, trouble = null;
    if (before === troubles) {
      try {
        view = await work();
      } catch (error) {
        trouble = error;
        troubles += 1;
        // Refused for what has changed since the page was filled: that is shown next to the reason.
        if ([404, 409].includes(error.status)) view = await askList().catch(() => null);
      }
    }
    unanswered -= 1;
    answers += 1;
    if (view) showList(view);
    else if (listView?.progress) lookAgain();
    if (trouble) tell(makerStatus, trouble.message);
    else if (view) tell(makerStatus, done());
    return Boolean(view && !trouble);
  });
  turn = mine.catch(() => {});
  return mine;
}

// A press on a button: all of them rest until the answer is there. A changed field does not make them rest: it is saved
// when it is left, often by the very tap on a button, and that tap would be lost.
async function pressed(work, done) {
  const buttons = [...maker.querySelectorAll("button")].filter(button => !button.disabled);
  buttons.forEach(button => { button.disabled = true; });
  resting += 1;
  try {
    return await inTurn(work, done);
  } finally {
    resting -= 1;
    buttons.forEach(button => { button.disabled = false; });
    if (listView) showButtons();
  }
}

function lookAgain(after = 1000) {
  clearTimeout(nextLook);
  nextLook = setTimeout(async () => {
    if (document.hidden || unanswered) return;  // see visibilitychange below; an answer looks again by itself
    const asked = answers;
    let view = null, trouble = null;
    try {
      view = await askList();
    } catch (error) {
      trouble = error;
    }
    if (unanswered || asked !== answers) return;
    if (trouble) {
      makerStatus.textContent = trouble.message;
      lookAgain(5000);
    } else {
      const ended = listView?.progress && !view.progress;
      showList(view);
      // Stopped in another window before it had an item: the list from before is back.
      if (ended) makerStatus.textContent = view.list?.done && !view.list.changed.length && !view.said ? "다 뽑았습니다." : "";
      else if (missed) makerStatus.textContent = "";
    }
    missed = Boolean(trouble);
  }, after);
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && (!listView || listView.progress)) lookAgain(0);
});

// A phone's screen would go dark in the middle, and the calculation waits for as long as nobody looks at the app.
async function keepScreenOn(on) {
  if (on && !screenLock && IN_APP && navigator.wakeLock) {
    screenLock = await navigator.wakeLock.request("screen").catch(() => null);
    screenLock?.addEventListener("release", () => { screenLock = null; });
  } else if (!on) {
    screenLock?.release();
  }
}

// ---------------------------------------------------------------- the settings

function numberField(key, label, value, assumed, save) {
  let input = numberInputs.get(key);
  if (!input) {
    const box = field(label, key, "", { inputmode: "numeric", maxlength: "13" });
    input = box.querySelector("input");
    input.addEventListener("change", () => {
      const text = input.value.replace(/[\s,]/g, "");  // as it is now, not when its turn comes
      inTurn(async () => {
        await save(text);
        return askList();
      });
    });
    numberInputs.set(key, input);
  }
  input.placeholder = `모름 → ${amount(assumed)}`;
  if (document.activeElement !== input && !unanswered) input.value = value == null ? "" : amount(value);
  return input.closest(".field");
}

async function patch(path, body) {
  await jsonResponse(await fetch(path, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }));
}

function showSettings() {
  const { settings, goals, caps, keeps, resources, list, progress } = listView;
  if (!goalBox.children.length) {
    goalBox.append(...Object.entries(goals).map(([key, name]) => element("label", { class: "goal-choice" },
      element("input", { type: "radio", name: "goal", value: key }),
      element("span", {}, element("b", {}, name), element("small", {}, GOAL_HINTS[key])))));
    capSelect.append(...caps.map(cap => element("option", { value: cap }, `${cap}까지`)));
    keepSelect.append(...keeps.map(keep => element("option", { value: keep }, keep ? `${amount(keep)} 남기기` : "남기지 않기")));
  }
  if (!unanswered) {  // else one of them may just have been changed
    goalBox.querySelector(`[value=${settings.goal}]`).checked = true;
    capSelect.value = settings.cap;
    keepSelect.value = settings.keep;
  }
  const owned = resources.map(({ key, name, value, assumed }) => numberField(key, name, value, assumed,
    text => patch("api/items", { [key]: text })));
  if (!ownedBox.children.length) ownedBox.append(...owned);
  const candies = (list?.candies ?? []).map(({ family, candy }) =>
    numberField(`candy:${family}`, `${family} 사탕`, candy, listView.assumed_candy,
      text => patch(`api/candies/${encodeURIComponent(family)}`, { candy: text })));
  if (candies.length !== candyBox.children.length || candies.some((node, at) => candyBox.children[at] !== node)) {
    candyBox.replaceChildren(...candies);
  }
  maker.querySelector("#maker-candies-none").hidden = candies.length > 0;
  maker.querySelector("#maker-settings-now").textContent = [`레벨 ${settings.cap}까지`,
    settings.keep ? `별의모래 ${amount(settings.keep)} 남기기` : null,
    `별의모래 ${amount(resources[0].value ?? resources[0].assumed)}${resources[0].value == null ? "(기본값)" : ""}`]
    .filter(Boolean).join(" · ");
  maker.querySelectorAll("input, select").forEach(node => { node.disabled = Boolean(progress); });
}

const saveSettings = change => () => askList("/settings", "PUT", { ...listView.settings, ...change });

goalBox.addEventListener("change", event => inTurn(saveSettings({ goal: event.target.value })));
capSelect.addEventListener("change", () => inTurn(saveSettings({ cap: Number(capSelect.value) })));
keepSelect.addEventListener("change", () => inTurn(saveSettings({ keep: Number(keepSelect.value) })));
maker.querySelector("#maker-reset").addEventListener("click", () => {
  const { cap, keep } = listView.defaults;
  pressed(saveSettings({ cap, keep }));
});

// ---------------------------------------------------------------- the button, and how far it is

function showButtons() {
  const { list, progress, blocked, empty } = listView;
  const changed = list?.changed.length > 0;
  const halfway = list && !list.done && !changed;
  startButton.hidden = Boolean(progress);
  startButton.disabled = Boolean(blocked || empty || resting);
  startButton.textContent = !list ? "육성 목록 뽑기" : halfway ? "이어서 뽑기" : changed ? "지금 상태로 다시 뽑기" : "다시 뽑기";
  startButton.classList.toggle("secondary", Boolean(list && !halfway && !changed));
  anewButton.hidden = Boolean(progress) || !halfway;
}

function showProgress() {
  const { progress, list } = listView;
  progressBox.hidden = !progress;
  keepScreenOn(Boolean(progress));
  if (!progress) return;
  const { stage, done, of, who, held } = progress;
  progressBox.querySelector("b").textContent = held ? "다른 계산이나 스캔이 끝나기를 기다리고 있습니다." : STAGES[stage](who);
  progressBox.querySelector("#maker-count").textContent = of ? `${done}/${of}` : "";
  progressBox.querySelector(".progress").style.setProperty("--done", of ? `${Math.round(done / of * 100)}%` : "0%");
  progressBox.querySelector("small").textContent = list?.items.length
    ? "확인이 끝난 것부터 아래에 나옵니다. 취소해도 나온 것은 남습니다."
    : `몇 분 걸릴 수 있습니다. 확인이 끝난 것부터 하나씩 나옵니다.${IN_APP ? " 앱을 보고 있는 동안에만 계산합니다." : ""}`;
}

startButton.addEventListener("click", () => pressed(() => {
  const { list } = listView;
  return askList("/start", "POST", { anew: Boolean(list?.done && !list.changed.length) });
}));
anewButton.addEventListener("click", () => pressed(() => askList("/start", "POST", { anew: true })));
maker.querySelector("#maker-stop").addEventListener("click", () => pressed(() => askList("/stop", "POST"), () => {
  const { list } = listView;
  if (list?.done || !list?.items.length || list.changed.length) return "멈췄습니다.";
  return `멈췄습니다. 확인이 끝난 ${list.items.length}개는 그대로 있고, 나중에 이어서 뽑을 수 있습니다.`;
}));

// ---------------------------------------------------------------- the list

function billRow(row) {
  const what = `${row.what} ${row.about ? "약 " : ""}${amount(row.need)}${row.what === "별의모래" ? "" : "개"}`;
  const notes = [row.rare ? `모자란 ${amount(row.rare)}개는 이상한 사탕으로` : null,
    row.assumed ? "기본값으로 계산함" : null].filter(Boolean);
  return element("div", {}, what, notes.length ? element("small", {}, ` (${notes.join(", ")})`) : null);
}

function placesTable(places) {
  const when = place => place.dates ?? (place.weight === 2 ? "지금 열림" : null);
  return element("table", { class: "growth-places" },
    element("thead", {}, element("tr", {}, element("th", {}, "보스"), element("th", {}, "전"), element("th", {}, "후"))),
    element("tbody", {}, ...places.map(place => element("tr", {},
      element("td", {}, place.name, element("small", {}, [when(place), place.joins ? "새로 파티에 듦" : null]
        .filter(Boolean).join(" · "))),
      element("td", {}, `${place.before.toFixed(1)}%`),
      element("td", { class: place.after > place.before ? "up" : "down" }, `${place.after.toFixed(1)}%`)))));
}

function listCard(item, rank) {
  const badge = item.state === "done" ? element("span", { class: "badge done" }, "했음")
    : item.state === "missing" ? element("span", { class: "badge" }, "박스에 없음")
    : item.alike ? element("span", { class: "badge neutral" }, "비슷함") : null;
  const short = item.bill.filter(row => row.missing)
    .map(row => `${row.what} ${amount(row.missing)}${row.what === "별의모래" ? "" : "개"}`).join(", ");
  const leaveOut = element("button", { type: "button", class: "secondary small" }, "빼기");
  leaveOut.addEventListener("click", async () => {
    const well = await pressed(() => askList("/leave-out", "POST", { id: item.id, at: rank - 1 }));
    // What follows it is looked for. When it was refused, the reason is in sight.
    if (well) bringIntoSight([...listBox.querySelectorAll(".growth-goal")].at(-1) ?? maker, "end");
  });
  const facts = [["할 일", item.steps.map(text => element("div", {}, text))], ["드는 것", item.bill.map(billRow)],
    ["모자란 것", short ? [element("div", { class: "growth-missing" }, short)] : []]];
  const [name, about] = item.label.split(" (");
  return element("li", { class: `growth-goal ${item.state}` },
    element("header", {}, element("span", { class: "growth-rank" }, String(rank)), avatar(item.look, "sm"),
      element("h3", {}, element("a", { href: `box#${item.id}` }, name), about ? element("small", {}, about.replace(")", "")) : null),
      badge),
    element("dl", { class: "growth-facts" }, ...facts.filter(([, nodes]) => nodes.length)
      .flatMap(([label, nodes]) => [element("dt", {}, label), element("dd", {}, ...nodes)])),
    element("p", { class: "growth-why" }, item.reason),
    element("details", {}, element("summary", {}, `보스별 피해 전 → 후 (${item.places.length}종)`), placesTable(item.places)),
    element("div", { class: "growth-actions" }, leaveOut));
}

function keptCard(item, rank) {
  const text = JSON.stringify(item);
  if (cards.get(rank)?.text !== text) cards.set(rank, { text, node: listCard(item, rank) });
  return cards.get(rank).node;
}

function place(box, nodes) {
  if (nodes.length !== box.children.length || nodes.some((node, at) => box.children[at] !== node)) box.replaceChildren(...nodes);
}

function notes(list) {
  const { goals, progress } = listView;
  const out = [];
  if (list.changed.length) out.push(`바뀐 것: ${list.changed.map(part => CHANGES[part]).join(", ")}. 아래는 그 전에 뽑은 목록입니다.`);
  if (list.usable < 6) out.push(`IV·레벨·기술이 모두 있는 포켓몬이 ${list.usable}마리뿐이라 파티를 다 채우지 못한 채 계산했습니다. ` +
    "더 스캔하면 목록이 달라집니다.");
  if (list.settings.goal === "soon" && !list.near) out.push(`곧 열릴 보스를 몰라 "${goals.lasting}"과 같은 보스로 계산했습니다. ` +
    "보스 목록을 받은 뒤 다시 뽑아 보세요.");
  if (list.done && !progress && !list.items.length) out.push("피해가 눈에 띄게 늘어나는 것을 찾지 못했습니다.");
  return out;
}

function showItems() {
  const { list, goals } = listView;
  listBox.hidden = !list;
  if (!list) return;
  const { goal, cap, keep } = list.settings;
  listBox.querySelector("#maker-made-with").textContent = [`${goals[goal]}: ${list.near + list.far}종`, `레벨 ${cap}까지`,
    keep ? `별의모래 ${amount(keep)} 남기기` : null, "혼자 싸울 때 기준"].filter(Boolean).join(" · ");
  listBox.querySelector("#maker-made-of").textContent = `박스 ${amount(list.box)}마리 중 IV·레벨·기술이 모두 있는 ` +
    `${amount(list.usable)}마리로 계산 · ${new Date(list.made_at).toLocaleString("ko-KR", { dateStyle: "medium", timeStyle: "short" })}`;
  listBox.querySelector("#maker-notes").replaceChildren(...notes(list).map(text => element("p", { class: "growth-missing" }, text)));
  for (const group of ["now", "later"]) {
    const items = list.items.flatMap((item, at) => item.group === group ? [keptCard(item, at + 1)] : []);
    place(listBox.querySelector(`#maker-${group}`), items);
    listBox.querySelector(`#maker-${group}-box`).hidden = !items.length;
  }
  listBox.querySelector("#maker-explained").hidden = !list.items.length;
  const unknown = listBox.querySelector("#maker-unknown");
  unknown.hidden = !list.unknown.length;
  unknown.textContent = `보스를 아직 몰라 넣지 못한 레이드: ${list.unknown.join(", ")}`;
  listBox.querySelector("#maker-left-out-box").hidden = !list.left_out.length;
  listBox.querySelector("#maker-left-out").replaceChildren(...list.left_out.map(({ id, label, steps }) => {
    const back = element("button", { type: "button", class: "secondary small" }, "되돌리기");
    back.addEventListener("click", () => pressed(() => askList("/leave-out", "POST", { id, out: false })));
    // Without steps it is left out altogether, else only from these on: an earlier item of it is still in the list.
    return element("li", {}, element("span", {}, label, steps.length
      ? element("small", {}, `이 단계부터: ${steps.join(", ")}`) : null), back);
  }));
  const stale = list.changed.length > 0;
  listBox.querySelectorAll(".growth-actions button, #maker-left-out button").forEach(button => { button.hidden = stale; });
}

function showList(view) {
  listView = view;
  showSettings();
  showButtons();
  showProgress();
  showItems();
  const said = maker.querySelector("#maker-said");
  said.textContent = view.empty ? "박스가 비어 있습니다. 먼저 스캔으로 포켓몬을 저장해 주세요." : view.blocked ?? view.said ?? "";
  clearTimeout(nextLook);
  if (view.progress) lookAgain();
}

askList().then(showList, error => {
  makerStatus.textContent = error.message;
  missed = true;
  lookAgain(5000);
});
