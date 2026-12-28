// The first-run checklist on the scan page: the game data and the worker, the two things without which a scan
// stays waiting or cannot name what it read. Shown only while one of them is missing.
const setupCard = document.querySelector("#setup");
const SETUP_POLL_MS = 5000;
const setupSeen = { state: null, shown: false, busy: false, error: "", drawn: "" };

const workerMissing = () => setupSeen.state?.worker.running === false;

async function refreshSetup() {
  try {
    setupSeen.state = await jsonResponse(await fetch("api/setup"));
    showSetup();
  } catch { /* an older server, or it was closed: the scan page itself says so */ }
}

function setupStep(done, title, ...body) {
  return element("li", { class: done ? "done" : "" },
    element("strong", {}, title, element("span", { class: `badge${done ? " done" : ""}` }, done ? "됐음" : "할 일")),
    ...(done ? [] : body));
}

function referenceStep({ ready, downloading }) {
  const busy = setupSeen.busy || downloading;
  const button = element("button", { type: "button", disabled: busy ? "" : null }, busy ? "받는 중…" : "기준 데이터 받기");
  button.addEventListener("click", downloadReference);
  return setupStep(ready, "기준 데이터 받기",
    element("p", {}, "포켓몬·기술 이름과 능력치 표입니다(약 20MB). 영상을 올리기 전에 받아야 종·기술·레벨을 제대로 맞춥니다."),
    element("div", { class: "actions" }, button),
    element("p", { class: "muted" }, "공개된 표를 내려받기만 하고, 내 박스나 영상은 보내지 않습니다."),
    setupSeen.error ? element("p", { class: "warn-text" }, setupSeen.error) : null);
}

function workerStep(worker, customDataDir) {
  const command = "uv run --locked python -m boxscan worker";
  const copy = element("button", { type: "button", class: "secondary" }, "명령 복사");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(command);
      copy.textContent = "복사했습니다";
    } catch { copy.textContent = "직접 골라 복사해 주세요"; }
  });
  return setupStep(worker.running && !worker.ocr_problem, "분석 프로그램(워커) 켜기",
    ...(worker.running ? [element("p", { class: "warn-text" }, `켜져 있지만 글자를 읽지 못합니다. ${worker.ocr_problem}`)] : [
      element("p", {}, "올린 영상을 읽는 프로그램입니다. 앱을 켠 컴퓨터에서 터미널(Windows는 PowerShell) 창을 하나 더 열고, " +
        "앱 폴더에서 아래 명령을 실행한 뒤 창을 그대로 두세요."),
      element("div", { class: "setup-command" }, element("code", {}, command),
        navigator.clipboard ? copy : null),  // browsers allow copying only on localhost or https
      customDataDir ? element("p", { class: "muted" },
        "앱을 켤 때 --data-dir를 썼다면 boxscan 바로 뒤에 같은 값을 넣으세요.") : null,
      element("p", { class: "muted" }, "켜면 몇 초 안에 여기에 표시됩니다."),
    ]));
}

function showSetup() {
  const { reference, worker, custom_data_dir: customDataDir } = setupSeen.state;
  const ready = reference.ready && worker.running && !worker.ocr_problem;
  if (ready && !setupSeen.shown) return;  // nothing to do, as on most visits
  const drawn = JSON.stringify([setupSeen.state, setupSeen.busy, setupSeen.error]);
  if (drawn === setupSeen.drawn) return;  // leave the page alone, so a half-selected command stays selected
  setupSeen.drawn = drawn;
  setupSeen.shown = true;
  setupCard.hidden = false;
  setupCard.classList.toggle("ready", ready);
  setupCard.replaceChildren(...(ready
    ? [element("p", { role: "status" }, element("strong", {}, "준비가 끝났습니다."), " 아래 순서대로 녹화해서 올리면 됩니다.")]
    : [element("h2", { id: "setup-title" }, "스캔하기 전에"),
      element("ol", { class: "setup-steps" }, referenceStep(reference), workerStep(worker, customDataDir))]));
}

async function downloadReference() {
  setupSeen.busy = true;
  setupSeen.error = "";
  showSetup();
  try {
    setupSeen.state = await jsonResponse(await fetch("api/reference/update", { method: "POST" }));
  } catch (error) {
    setupSeen.error = error.message;
  }
  setupSeen.busy = false;
  showSetup();
}

if (!IN_APP) (async () => {
  await refreshSetup();
  // Looks again only while the checklist is on screen with something left to do.
  const timer = setInterval(() => {
    if (!setupSeen.shown || setupCard.classList.contains("ready")) clearInterval(timer);
    else if (!document.hidden) refreshSetup();
  }, SETUP_POLL_MS);
})();
