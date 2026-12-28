const form = document.querySelector("#upload");
const input = document.querySelector("#video");
const button = form.querySelector("button");
const MAX_UPLOAD_BYTES = 2 * 1024 ** 3;  // same limit as the server; fail before sending
const status = document.querySelector("#status");
const framesSection = document.querySelector("#frames-section");
const framesStatus = document.querySelector("#frames-status");
const gallery = document.querySelector("#frames");
const analysisSection = document.querySelector("#analysis-section");
const analysisStatus = document.querySelector("#analysis-status");
const cards = document.querySelector("#individuals");
const autoBar = document.querySelector("#auto-save-bar");
const STATS = IV_KEYS;
let currentScan = null;

// On a phone the results would start two screens down, below the form. While a scan is open the form is folded to one
// button there; wider screens show both, as the style sheet folds nothing on them.
const newScan = document.querySelector(".new-scan");
const foldNewScan = fold => newScan.classList.toggle("folded", fold);
document.querySelector("#new-scan-open").addEventListener("click", () => {
  foldNewScan(false);
  newScan.querySelector('[role="tab"][aria-selected="true"]').focus();
});

// What went wrong, in sight for whoever is at the form. A page does not jump while someone works in its results.
function showProblem(text) {
  status.textContent = text;
  const atTheForm = analysisSection.hidden
    || !newScan.classList.contains("folded") && !analysisSection.contains(document.activeElement);
  if (atTheForm) bringIntoSight(status);
}

const LIVE_RECENT = 24;  // a live capture can hold hundreds of frames; show the latest ones

function showFrames(frames) {
  gallery.replaceChildren(...frames.map(url => {
    const number = url.split("/").pop();
    return element("figure", {},
      element("a", { href: url },
        element("img", { src: url, loading: "lazy", alt: `추출 프레임 ${number}` })),
      element("figcaption", {}, `프레임 ${number}`));
  }));
}

function reading(label, item, unit = "") {
  const value = item ? `${item.value}${unit}` : "읽지 못함";
  const votes = !item ? "원본 프레임 확인 필요"
    : "corrected_from" in item ? `가장 많이 읽힌 ${item.corrected_from ?? "값"} 대신 HP·IV와 맞는 값`
    : "read_as" in item ? readAsText(item)
    : `${item.observations}장 중 ${item.votes}장 일치`;
  return element("div", { class: "reading" },
    element("dt", {}, label),
    element("dd", {}, element("strong", {}, value), element("span", {}, votes)),
  );
}

function ivBlock(appraisals) {
  const read = appraisals.filter(item => item.iv);
  const last = read.at(-1);
  if (!last) {
    const reason = appraisals.length
      ? "막대가 멈춘 구간이 짧아 판정하지 않았습니다. 조사 화면을 1초 이상 보여 주세요."
      : "조사 화면을 찾지 못했습니다.";
    return element("div", { class: "iv empty" }, element("h4", {}, "IV"), element("p", {}, reason));
  }
  const total = STATS.reduce((sum, [key]) => sum + last.iv[key], 0);
  const rows = STATS.map(([key, label]) => {
    const value = last.iv[key];
    const bar = element("span", { class: "bar", role: "img", "aria-label": `${label} ${value}/15` });
    bar.style.setProperty("--fill", `${(value / 15) * 100}%`);
    if (value === 15) bar.classList.add("full");
    return element("div", { class: "iv-row" },
      element("span", { class: "iv-label" }, label), bar, element("strong", {}, String(value)));
  });
  const note = `${last.stable_seconds.toFixed(1)}초 동안 같은 값` +
    (read.some(item => item.other_pokemon)
      ? ` · 옆 포켓몬 막대 ${read.filter(item => item.other_pokemon).length}회 제외(CP·HP와 레벨이 맞는 값)`
      : read.length > 1 ? ` · 조사 화면 ${read.length}회 중 마지막` : "");
  return element("div", { class: "iv" },
    element("h4", {}, `IV ${total}/45 (${Math.round((total / 45) * 100)}%)`),
    ...rows,
    element("p", { class: "muted" }, note),
  );
}

function moveRow(label, move) {
  const boost = move.boost ? ` +${move.boost}` : "";
  const notes = [`${move.observations}장 중 ${move.votes}장`];
  if (move.ocr_text) notes.push(`화면 글자 "${move.ocr_text}"를 기술 목록에서 가장 비슷한 이름으로 고침`);
  if (move.match === "none") notes.push("기술 사전에서 찾지 못해 화면 글자 그대로입니다");
  if (move.reference_power != null && move.power != null && move.reference_power !== move.power) {
    notes.push(`기준 데이터 위력 ${move.reference_power}와 다름`);
  }
  const name = element("strong", {}, move.name ?? move.value);
  if (move.marker) {
    name.append(element("span", { class: "marker", title: move.reason }, move.marker));
  }
  return element("div", { class: "move" },
    element("span", { class: "move-role" }, label),
    name,
    element("span", { class: "move-power" }, move.power === null ? "" : `위력 ${move.power}${boost}`),
    move.marker ? element("span", { class: "move-reason" }, `* ${move.reason}`) : null,
    move.boost_kind === "mega" ? element("span", { class: "move-reason neutral" }, `+${move.boost}은 메가진화 보너스`) : null,
    element("span", { class: "move-votes" }, notes.join(" · ")),
  );
}

function megaPlusRow(move) {
  const boost = move.boost ? ` +${move.boost}` : "";
  const notes = [`${move.observations}장 중 ${move.votes}장`];
  if (move.boost) notes.push(`+${move.boost}은 메가진화 보너스` + (move.mega_level ? ` → 메가 레벨 ${move.mega_level}` : "(메가 레벨)"));
  if (move.reference_power != null && move.power != null && move.reference_power !== move.power) {
    notes.push(`기준 데이터 위력 ${move.reference_power}와 다름`);
  }
  return element("div", { class: "move" },
    element("span", { class: "move-role" }, "메가진화 추가"),
    element("strong", {}, move.name ?? `${move.value}+`),
    element("span", { class: "move-power" }, move.power == null ? "" : `위력 ${move.power}${boost}`),
    element("span", { class: "move-reason neutral" }, move.reason ?? "메가진화 중에만 쓰는 추가 스페셜어택"),
    element("span", { class: "move-votes" }, notes.join(" · ")),
  );
}

function movesBlock(moves) {
  if (!moves || (!moves.fast && !moves.charged.length)) {
    return element("div", { class: "moves empty" }, element("h4", {}, "기술"),
      element("p", {}, "기술 화면을 찾지 못했습니다. 기술 목록이 보이게 1초 정도 멈춰 주세요."));
  }
  const rows = [];
  if (moves.fast) rows.push(moveRow("노말어택", moves.fast));
  else rows.push(element("p", { class: "muted" }, "노말어택을 읽지 못했습니다."));
  moves.charged.forEach((move, i) => rows.push(moveRow(moves.charged.length > 1 ? `스페셜어택 ${i + 1}` : "스페셜어택", move)));
  if (moves.mega_plus) rows.push(megaPlusRow(moves.mega_plus));
  (moves.locked ?? []).forEach(move => rows.push(element("p", { class: "muted" },
    `잠긴 기술 ${move.name}은(는) 뺐습니다. ${move.reason ?? ""}`)));
  const boosted = [moves.fast, ...moves.charged].some(move => move?.boost && move.boost_kind !== "mega");
  return element("div", { class: "moves" },
    element("h4", {}, "기술"),
    ...rows,
    element("p", { class: "muted" },
      (({
        species: "이 포켓몬의 기술 목록과 대조했습니다.",
        all: "종을 몰라 전체 기술 사전과만 대조했습니다. * 표시는 종을 알아야 판단할 수 있습니다.",
        unavailable: "기술 사전이 없어 화면 글자 그대로입니다. 위쪽의 '기준 데이터 받기'를 눌러 주세요.",
      })[moves.dictionary] ?? "") +
      (boosted ? " +숫자는 녹화 당시 날씨 보너스입니다." : "")),
  );
}

// The level the icons show, else a "+" move's (autosave.mega_level): none when unsure or 0.
function megaLevel(individual) {
  const icons = individual.mega_level;
  if (icons) return icons.unsure ? null : icons.value || null;
  return individual.moves?.mega_plus?.mega_level ?? null;
}

function megaLevelPicker(individual, value) {
  const icons = individual.mega_level;
  if (!icons && !value) return null;
  const title = !icons ? "메가진화 추가 기술의 보너스로 계산한 레벨"
    : icons.unsure ? "아이콘이 거의 찼거나 프레임마다 다르게 읽혀 확실하지 않습니다. 비워 두면 박스의 메가 레벨을 그대로 둡니다."
      : icons.value === 0 ? "꽉 찬 메가 아이콘이 없습니다 (아직 메가진화 안 함)" : `꽉 찬 메가 아이콘 ${icons.value}개`;
  return element("label", { class: "inline-field", title }, element("span", {}, "메가 레벨"),
    element("select", { name: "mega_level", "aria-label": "메가 레벨", class: icons?.unsure ? "doubt" : "" },
      element("option", { value: "" }, icons?.unsure ? "확인 필요" : "없음"),
      ...[1, 2, 3, 4].map(level => element("option", { value: level, selected: level === value ? "" : null }, level))));
}

function candidateValues(individual) {
  const moves = individual.moves ?? {};
  const name = move => (move ? move.name ?? move.value : "");
  return {
    species: individual.species?.value ?? "",
    cp: individual.cp?.value ?? "",
    max_hp: individual.max_hp?.value ?? "",
    iv: individual.appraisals.filter(item => item.iv).at(-1)?.iv ?? null,
    fast_move: name(moves.fast),
    charged_moves: (moves.charged ?? []).map(name),
    lucky: individual.lucky?.value === true,
    background: individual.background?.value === true,
    shadow: individual.shadow?.value === true,
    shadow_evidence: individual.shadow?.evidence ?? [],
    max_state: individual.max_state?.value ?? "",
    temp_evolution: individual.state?.temp_evolution ?? null,
    max_moves: individual.max_moves ?? [],
    mega_move: individual.moves?.mega_plus ? (individual.moves.mega_plus.name ?? `${individual.moves.mega_plus.value}+`) : null,
    mega_level: megaLevel(individual),
    nickname: individual.nickname?.value ?? "",
    form: individual.form_from_types ?? null,  // the form the type label picked (autosave.raw_values)
    shiny: individual.shiny?.value === true,  // a recording marked "이 영상은 모두 이로치"
  };
}

const MAX_STATE_NAMES = { dynamax: "다이맥스", gigantamax: "거다이맥스" };

function stateBadges(individual) {
  const state = individual.state ?? {};
  const badges = [];
  const max = individual.max_state?.value;
  if (max) badges.push([MAX_STATE_NAMES[max], "max"]);
  if (state.mega_active) {
    const name = state.screen_name && state.screen_name !== individual.species?.value ? ` (${state.screen_name})` : "";
    badges.push([`${state.temp_name ?? "메가진화"} 중${name}`, "mega"]);
  }
  if (individual.background?.value) badges.push(["배경 ◆", "plain"]);
  if (individual.shadow?.value) badges.push(["그림자 (확인 필요)", "shadow"]);
  if (state.fusion?.length) badges.push([state.fusion.some(f => f.type === "FUSE") ? "합체 가능" : "모습 변화 가능", "plain"]);
  if (!badges.length) return null;
  return element("div", { class: "badges" }, ...badges.map(([text, kind]) => element("span", { class: `badge state ${kind}` }, text)));
}

function fusionNote(state) {
  const options = (state?.fusion ?? []).filter(f => f.component);
  if (!options.length) return null;
  return element("p", { class: "muted" }, "합체: " +
    options.map(f => `${withParticle(f.component)} 합체하면 ${f.target_name ?? f.target}`).join(", "));
}

function maxMovesBlock(moves) {
  if (!moves?.length) return null;
  return element("div", { class: "moves" },
    element("h4", {}, "맥스기술"),
    ...moves.map(move => element("div", { class: "move" },
      element("span", { class: "move-role" }, ""),
      element("strong", {}, move.name),
      element("span", { class: "move-power" }, move.level ? `레벨 ${move.level}` : move.locked ? "잠김" : "-"))),
  );
}

function readForm(formNode) {
  const get = name => formNode.elements[name].value.trim();
  const iv = STATS.map(([key]) => get(`iv_${key}`));
  return {
    species: get("species") || null,
    cp: get("cp") || null,
    max_hp: get("max_hp") || null,
    iv: iv.every(value => value === "") ? null : { attack: iv[0], defense: iv[1], stamina: iv[2] },
    fast_move: get("fast_move") || null,
    charged_moves: [get("charged_1"), get("charged_2")].filter(Boolean),
    shiny: formNode.elements.shiny.checked,
    lucky: formNode.elements.lucky.checked,
    background: formNode.elements.background.checked,
    shadow: formNode.elements.shadow.checked,
    max_state: formNode.elements.max_state.value || null,
    temp_evolution: formNode.dataset.temp || null,
    max_moves: formNode.elements.max_name_0 ? readMaxMoves(formNode) : JSON.parse(formNode.dataset.maxMoves || "[]"),
    mega_move: formNode.dataset.megaMove || null,
    mega_level: formNode.elements.mega_level?.value || null,
    form: formNode.elements.form?.value || formNode.dataset.form || null,
    nickname: get("nickname") || null,
  };
}

function previewValues(values, individual) {
  const number = value => (value === null || value === "" ? null : Number(value));
  const known = [individual.moves?.fast, ...(individual.moves?.charged ?? [])].filter(Boolean);
  const move = name => {
    if (!name) return null;
    const match = known.find(item => (item.name ?? item.value) === name);
    return { name, marker: match?.marker ?? "" };
  };
  const level = individual.level;
  return {
    species: values.species,
    shiny: values.shiny,
    lucky: values.lucky,
    background: values.background,
    shadow: values.shadow,
    max_state: values.max_state,
    cp: number(values.cp),
    max_hp: number(values.max_hp),
    iv: values.iv && Object.fromEntries(STATS.map(([key]) => [key, number(values.iv[key])])),
    level: level && {
      value: level.status === "RESOLVED_BY_CONSTRAINTS" ? level.levels[0] : null,
      candidates: level.levels,
      status: level.status,
    },
    moves: { fast: move(values.fast_move), charged: values.charged_moves.map(move) },
    nickname: values.nickname,
  };
}

// "마기라스 01번", or just the species for an entry without a number (spec 6.3).
function entryLabel(entry) {
  return entry.code ? `${entry.species ?? ""} ${entry.code}번` : `${entry.species ?? ""} (번호 없음)`;
}

// Other entries that got a number with this save: the game nickname should follow.
function numberedNote(numbered, savedId) {
  const others = (numbered ?? []).filter(item => item.id !== savedId);
  return others.length ? `같은 종이 둘이 되어 ${others.map(item => `${item.species} ${item.code}번`).join(", ")}에도 번호가 붙었습니다. ` +
    `게임 별명을 ${others.map(item => `${item.species}${item.code}`).join(", ")}(으)로 바꿔 주세요.` : null;
}

// A box entry saved before as the pre-evolution (the game keeps the nickname 미뇽01 on the evolved 신뇽).
function evolutionNote(evolution, species) {
  const why = evolution.by === "nickname" ? "별명" : "같은 계열·같은 IV";
  return `진화 의심(${why}): 박스의 ${entryLabel(evolution)}을(를) 골랐습니다. 갱신하면 종이 ` +
    `${species ?? "진화한 종"}(으)로 바뀌고 이력은 이어집니다. 다른 개체면 저장 방식을 바꾸세요.`;
}

const CODE_NOTES = {
  not_found: match => match.free
    ? `별명의 ${match.species} ${match.code}번은 박스에 없어 새 개체로 저장하면 이 번호를 그대로 씁니다. 기존 개체면 직접 고르세요.`
    : `별명에서 번호 ${match.code}을(를) 읽었지만 박스의 ${match.species}에서 이미 쓴 적 있는 번호라 새 번호를 받습니다. 기존 개체면 직접 고르세요.`,
  deleted: match => `별명의 ${match.species} ${match.code}은(는) 박스에서 제거한 개체의 번호라 자동으로 고르지 않았습니다.`,
  species_unknown: match => `별명에서 번호 ${match.code}을(를) 읽었지만 종을 읽지 못해 개체를 고르지 못했습니다. 관리번호는 종마다 따로 셉니다.`,
  match: match => `별명에서 ${match.species} ${match.code}을(를) 읽어 기존 개체를 골랐습니다. 다른 개체면 저장 방식을 바꾸세요.`,
  sole: match => `박스의 ${match.species}이(가) 한 마리뿐이고 IV가 같아 그 개체를 골랐습니다. 새로 잡은 개체면 저장 방식을 새 개체로 바꾸세요.`,
};

// One row per candidate: the values to save are inputs on a single line, with the save button at the end.
// Flags, nickname and differences sit on a thin second line; vote counts and explanations open on demand.
function doubtful(item) {
  return !item || "corrected_from" in item || "read_as" in item
    || (item.observations > 1 && item.votes / item.observations < 0.6);
}

// A species read a letter off (유츠, 상텔라) and replaced by the closest game name.
function readAsText(item) {
  return `${item.read_as.join(", ")}(으)로 읽어 가장 비슷한 이름으로 고침`;
}

function readingTitle(item) {
  if (!item) return "읽지 못했습니다. 원본 프레임을 확인하세요.";
  if ("corrected_from" in item) return `가장 많이 읽힌 ${item.corrected_from ?? "값"} 대신 HP·IV와 맞는 값`;
  if ("read_as" in item) return readAsText(item);
  return `${item.observations}장 중 ${item.votes}장 일치`;
}

function textInput(name, value, attributes = {}) {
  return element("input", { name, value: value ?? "", autocomplete: "off", ...attributes });
}

function cell(area, label, ...children) {
  return element("label", { class: `cell c-${area}` }, element("span", { class: "cell-label" }, label), ...children);
}

function thumbs(individual, index, species) {
  const appraisal = individual.appraisals.filter(item => item.evidence).at(-1);
  const image = (href, alt) => element("a", { href, target: "_blank", rel: "noopener" },
    element("img", { src: href, loading: "lazy", alt }));
  return element("div", { class: "c-thumbs" },
    element("span", { class: "row-no" }, String(index + 1)),
    image(individual.detail_frame, `${species} 상세 화면`),
    appraisal ? image(appraisal.evidence, `${species} IV 판정 프레임`) : element("span", { class: "thumb-empty" }, "IV 없음"));
}

function detailPanel(individual) {
  const [first, last] = individual.frames;
  const [start, end] = individual.seconds;
  return element("div", { class: "row-detail", hidden: "" },
    element("dl", {}, reading("CP", individual.cp), reading("최대 HP", individual.max_hp), reading("종(조사 문구)", individual.species)),
    ivBlock(individual.appraisals),
    movesBlock(individual.moves),
    maxMovesBlock(individual.max_moves),
    fusionNote(individual.state),
    element("p", { class: "muted" }, `프레임 ${first}–${last} · ${start}–${end}초`));
}

function detailToggle(panel) {
  const button = element("button", { type: "button", class: "link-button" }, "세부");
  button.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    button.textContent = panel.hidden ? "세부" : "세부 닫기";
  });
  return button;
}

function movesText(moves) {
  if (!moves) return "-";
  const name = move => (move ? `${move.name ?? move.value}${move.marker ?? ""}` : "-");
  return `${name(moves.fast)} / ${(moves.charged ?? []).map(name).join(", ") || "-"}`;
}

function savedRow(individual, index, duplicate = false) {
  const approval = individual.approval;
  const values = candidateValues(individual);
  const species = values.species || "종 미확인";
  const panel = detailPanel(individual);
  const iv = values.iv;
  return element("article", { class: "cand saved" },
    element("div", { class: "cand-main" },
      thumbs(individual, index, species),
      element("div", { class: "cell c-name" }, element("strong", {}, species), stateBadges(individual)),
      element("div", { class: "cell c-cp" }, element("span", { class: "cell-label" }, "CP"), String(values.cp || "-")),
      element("div", { class: "cell c-hp" }, element("span", { class: "cell-label" }, "HP"), String(values.max_hp || "-")),
      element("div", { class: "cell c-iv" }, element("span", { class: "cell-label" }, "IV"), iv ? formatIv(iv) : "-"),
      element("div", { class: "cell c-moves-text" }, element("span", { class: "cell-label" }, "기술"), movesText(individual.moves)),
      element("div", { class: "cell c-result" },
        element("span", { class: approval.deleted ? "badge" : "badge neutral" },
          `${approval.species ?? ""} ${approval.code ?? ""}` + (approval.deleted ? " · 제거됨" : approval.auto ? " 자동 저장" : " 저장됨")),
        element("a", { href: `box#${approval.pokemon_id}` }, "박스에서 보기"))),
    element("div", { class: "cand-sub" },
      duplicate ? element("span", { class: "muted" }, "이미 저장한 후보입니다.") : null,
      approval.undoable ? undoButton(index, approval) : null,
      approval.deleted || !approval.code ? null : element("span", { class: "muted" },
        `별명을 ${approval.species ?? ""}${approval.code}(으)로 바꿔 두면 다음 스캔 때 자동으로 고릅니다.`),
      numberedNote(approval.numbered, approval.pokemon_id)
        ? element("span", { class: "warn-text" }, numberedNote(approval.numbered, approval.pokemon_id)) : null,
      detailToggle(panel)),
    panel);
}

// Take back a save while the entry is unchanged: a new entry is removed, an update gets its old values.
function undoButton(index, approval) {
  const button = element("button", { type: "button", class: "secondary" }, approval.change === "updated" ? "갱신 되돌리기" : "저장 취소");
  button.addEventListener("click", async () => {
    const what = approval.change === "updated" ? `${approval.species ?? ""} ${approval.code ?? ""}을(를) 이 저장 전 값으로 되돌릴까요?`
      : `${approval.species ?? ""} ${approval.code ?? ""}을(를) 박스에서 빼고 다시 확인할까요? 관리 번호는 다시 쓰지 않습니다.`;
    if (!confirm(what)) return;
    button.disabled = true;
    try {
      await jsonResponse(await fetch(`api/scans/${encodeURIComponent(currentScan)}/individuals/${index}/approval`, { method: "DELETE" }));
      await monitor(currentScan);
    } catch (error) {
      alert(error.message);
      button.disabled = false;
    }
  });
  return button;
}

// 모습: shown when the species has more than one form. "자동" lets the stats decide; when another form
// fits too, the select is marked so the user checks it (히스이 블레이범, 볼트로스 영물폼).
const formLists = new Map();
function formPicker(individual, species) {
  const holder = element("label", { class: "inline-field form-pick", hidden: "" }, element("span", {}, "모습"));
  if (!species) return holder;
  if (!formLists.has(species)) {
    formLists.set(species, fetch(`api/raid/options?species=${encodeURIComponent(species)}`).then(jsonResponse)
      .then(options => options.boss?.forms ?? []).catch(() => []));
  }
  formLists.get(species).then(forms => {
    if (forms.length < 2) return;
    const level = individual.level ?? {};
    const others = Object.keys(level.other_forms ?? {});
    const guess = forms.find(f => f.id === level.form)?.name ?? "기본 모습";
    const select = element("select", { name: "form", class: others.length ? "doubt" : null, "aria-label": "모습",
      title: others.length ? `${others.join(", ")}으로도 맞습니다. 게임 화면의 모습을 확인하세요.` : "" },
      element("option", { value: "" }, `자동 (${guess})`),
      ...forms.map(f => element("option", { value: f.id }, f.name)));
    holder.append(select);
    if (others.length) holder.append(element("span", { class: "warn-text" }, `${others.join(", ")}으로도 맞음`));
    holder.hidden = false;
  });
  return holder;
}

// The automatic-save rule's verdict for a candidate that is not saved yet.
function autoNote(auto) {
  if (!auto) return null;
  if (auto.status === "ready") {
    return element("span", { class: "badge neutral" }, auto.action === "update"
      ? `규칙 통과 · ${auto.target?.species ?? ""} ${auto.target?.code ?? ""} 갱신` : "규칙 통과 · 새 개체");
  }
  return element("span", { class: "warn-text" }, `확인 필요: ${auto.reasons.join(" · ")}`);
}

function candidateRow(individual, index) {
  if (individual.approval) return savedRow(individual, index);
  const values = candidateValues(individual);
  const species = values.species || "종 미확인";
  const iv = values.iv ?? {};
  const numeric = { inputmode: "numeric" };
  const panel = detailPanel(individual);
  const ivPercent = element("span", { class: "iv-percent" });
  const target = element("select", { name: "target", "aria-label": "저장 방식" },
    element("option", { value: "" }, "새 개체로 저장"));
  const submit = element("button", { type: "submit" }, "저장");
  const diff = element("div", { class: "cand-diff" });
  const message = element("div", { class: "save-message", role: "status" });
  const moves = individual.moves ?? {};
  const maxEditor = maxMovesEditor(values.max_moves);
  maxEditor.hidden = !values.max_state && !values.max_moves.length;
  const moveInput = (name, move, label) => textInput(name, move ? move.name ?? move.value : "", {
    maxlength: "30", "aria-label": label, title: move ? [readingTitle(move), move.marker ? `* ${move.reason}` : ""].filter(Boolean).join(" · ") : "",
    class: move && (move.match === "none" || ["not_in_learnset", "other_slot"].includes(move.marker_kind)) ? "doubt" : move?.marker ? "marked" : null });
  const formNode = element("form", { class: "cand-main" },
    thumbs(individual, index, species),
    cell("name", "종", textInput("species", values.species, { maxlength: "30", "aria-label": "종", class: doubtful(individual.species) ? "doubt" : null,
      title: readingTitle(individual.species) }), stateBadges(individual)),
    cell("cp", values.temp_evolution ? "CP(메가)" : "CP", textInput("cp", values.cp, { ...numeric, "aria-label": "CP",
      class: doubtful(individual.cp) ? "doubt" : null, title: readingTitle(individual.cp) })),
    cell("hp", "HP", textInput("max_hp", values.max_hp, { ...numeric, "aria-label": "최대 HP",
      class: doubtful(individual.max_hp) ? "doubt" : null, title: readingTitle(individual.max_hp) })),
    element("div", { class: "cell c-iv" }, element("span", { class: "cell-label" }, "IV 공/방/체"),
      element("div", { class: "iv-inputs" },
        ...STATS.map(([key, label]) => textInput(`iv_${key}`, iv[key], { ...numeric, "aria-label": `IV ${label}`, class: values.iv ? null : "doubt" })),
        ivPercent)),
    cell("fast", "노말어택", moveInput("fast_move", moves.fast, "노말어택")),
    cell("c1", "스페셜어택", moveInput("charged_1", moves.charged?.[0], "스페셜어택 1")),
    cell("c2", "스페셜어택 2", moveInput("charged_2", moves.charged?.[1], "스페셜어택 2")),
    element("div", { class: "cell c-save" }, target, submit),
    element("div", { class: "cand-sub" },
      checkbox("이로치 *", "shiny", values.shiny),
      checkbox("반짝 ♣", "lucky", values.lucky),
      checkbox("배경 ◆", "background", values.background),
      checkbox("그림자", "shadow", values.shadow),
      element("select", { name: "max_state", "aria-label": "다이맥스" },
        element("option", { value: "" }, "다이맥스 아님"),
        element("option", { value: "dynamax", selected: values.max_state === "dynamax" ? "" : null }, "다이맥스"),
        element("option", { value: "gigantamax", selected: values.max_state === "gigantamax" ? "" : null }, "거다이맥스")),
      element("label", { class: "inline-field" }, element("span", {}, "별명"),
        textInput("nickname", values.nickname, { maxlength: "30", "aria-label": "게임 별명" })),
      maxEditor,
      individual.code_match && !individual.evolution
        ? element("span", { class: ["match", "sole"].includes(individual.code_match.status) ? "muted" : "warn-text" },
          CODE_NOTES[individual.code_match.status](individual.code_match)) : null,
      individual.evolution ? element("span", { class: "warn-text" }, evolutionNote(individual.evolution, values.species)) : null,
      values.mega_move ? element("span", { class: "muted" }, `메가진화 추가 ${values.mega_move} 함께 저장`) : null,
      megaLevelPicker(individual, values.mega_level),
      individual.resources?.candy != null || individual.resources?.xl != null
        ? element("span", { class: "muted", title: "저장할 때 이 계열의 사탕 기록도 갱신합니다" },
          formatCandy(individual.resources.family, individual.resources)) : null,
      values.shadow_evidence.length ? element("span", { class: "muted" }, `그림자 단서: ${values.shadow_evidence.join(", ")}`) : null,
      formPicker(individual, values.species),
      autoNote(individual.auto),
      detailToggle(panel)),
    diff, message);
  if (values.temp_evolution) formNode.dataset.temp = values.temp_evolution;
  if (values.form) formNode.dataset.form = values.form;
  formNode.dataset.maxMoves = JSON.stringify(values.max_moves);
  if (values.mega_move) formNode.dataset.megaMove = values.mega_move;
  const existing = new Map();
  let acknowledge = false;

  const updatePercent = () => {
    const parts = STATS.map(([key]) => Number(formNode.elements[`iv_${key}`].value));
    ivPercent.textContent = parts.every(n => Number.isInteger(n) && n >= 0 && n <= 15)
      && STATS.every(([key]) => formNode.elements[`iv_${key}`].value !== "")
      ? `${Math.round(parts.reduce((a, b) => a + b, 0) / 45 * 100)}%` : "";
  };

  const syncFlags = () => {
    // Updating keeps the saved shiny/lucky/background unless the user changes them.
    const entry = existing.get(target.value);
    formNode.elements.shiny.checked = entry?.shiny === true || values.shiny;
    formNode.elements.background.checked = entry?.background === true || values.background;
    formNode.elements.shadow.checked = entry?.shadow === true || values.shadow;
    formNode.elements.lucky.checked = entry?.lucky === true || values.lucky;
    formNode.elements.max_state.value = values.max_state || entry?.max_state || "";
  };

  const refresh = () => {
    const entry = existing.get(target.value);
    acknowledge = false;
    message.replaceChildren();
    diff.replaceChildren();
    updatePercent();
    if (entry) {
      // What the update changes, in one line; empty inputs keep the saved value.
      const after = previewValues(readForm(formNode), individual);
      const changes = BOX_FIELDS.filter(([key]) => after[key] != null && after[key] !== "")
        .map(([key, label, format]) => [label, format(entry[key]), format(after[key])])
        .filter(([, before, next]) => before !== next);
      diff.append(element("span", { class: "muted" }, `${entryLabel(entry)} 갱신: `),
        ...(changes.length ? changes.map(([label, before, next]) => element("span", { class: "chip" }, `${label} ${before} → ${next}`))
          : [element("span", { class: "muted" }, "바뀌는 값 없음")]));
    }
    submit.textContent = entry ? "갱신" : "저장";
  };

  // The entry to pick on its own: the nickname's number in this species, the species' only entry with
  // the same IV, or the pre-evolution it was saved as.
  const match = ["match", "sole"].includes(individual.code_match?.status) ? individual.code_match : individual.evolution;
  const addOption = entry => {
    existing.set(entry.id, entry);
    const same = values.iv && entry.iv && STATS.every(([key]) => entry.iv[key] === values.iv[key]);
    const evolved = values.species && entry.species && entry.species !== values.species;
    target.append(element("option", { value: entry.id },
      (evolved ? `${entryLabel(entry)} → ${values.species} 진화 갱신` : `${entry.code ? `${entry.code}번` : "번호 없는 개체"} 갱신`) +
      ` · CP ${entry.cp ?? "-"}${same ? " · IV 일치" : ""}` +
      (entry.id === match?.pokemon_id && match?.by !== "iv" && match?.status !== "sole" ? " · 별명 일치" : "")));
  };
  const listed = values.species
    ? fetch(`api/pokemon?species=${encodeURIComponent(values.species)}`).then(jsonResponse)
      .then(({ pokemon }) => pokemon.forEach(addOption))
    : Promise.resolve();
  listed.then(async () => {
    if (!match) return;
    if (!existing.has(match.pokemon_id)) addOption(await jsonResponse(await fetch(`api/pokemon/${match.pokemon_id}`)));
    target.value = match.pokemon_id;
    syncFlags();
    refresh();
  }).catch(() => {});
  updatePercent();
  target.addEventListener("change", () => { syncFlags(); refresh(); maxEditor.hidden = !formNode.elements.max_state.value && !readMaxMoves(formNode).length; });
  formNode.elements.max_state.addEventListener("change", () => {
    maxEditor.hidden = !formNode.elements.max_state.value && !readMaxMoves(formNode).length;
  });
  formNode.addEventListener("input", event => {
    row.dataset.edited = "1";  // a live capture keeps re-reading: keep this card until it is saved
    if (event.target !== target) refresh();
  });
  formNode.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    message.replaceChildren();
    const entry = existing.get(target.value);
    try {
      const saved = await jsonResponse(await fetch(
        `api/scans/${encodeURIComponent(currentScan)}/individuals/${index}/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            values: readForm(formNode),
            target: entry?.id ?? null,
            expected_revision: entry?.revision ?? null,
            acknowledge,
          }),
        }));
      individual.approval = { pokemon_id: saved.id, code: saved.code, species: saved.species, deleted: false, auto: false,
        change: entry ? "updated" : "created", undoable: !saved.duplicate, numbered: saved.numbered };
      delete row.dataset.edited;
      row.replaceWith(savedRow(individual, index, saved.duplicate));
      markSaved(index, individual.approval);
    } catch (error) {
      if (error.payload?.warnings) {
        acknowledge = true;
        message.append(
          element("ul", { class: "warnings" }, ...error.payload.warnings.map(text => element("li", {}, text))),
          element("p", {}, "같은 개체가 맞으면 한 번 더 누르세요."));
        submit.textContent = "확인 후 저장";
      } else {
        message.textContent = error.message;
      }
      bringIntoSight(message);  // on a phone it is some rows below the button
    } finally {
      submit.disabled = false;
    }
  });
  const row = element("article", { class: "cand" }, formNode, panel);
  row.dataset.start = String(individual.start_seconds);
  return row;
}

const CANDIDATE_HEAD = ["#", "종", "CP", "HP", "IV 공/방/체", "노말어택", "스페셜어택", "스페셜어택 2", "저장"];

function candidateHead() {
  return element("div", { class: "cand-head", "aria-hidden": "true" },
    ...CANDIDATE_HEAD.map((text, i) => element("span", { class: `h-${i}` }, text)));
}

let renderedCards = [];  // [key, node]: unchanged cards keep their node (and any typing) between polls
let liveIndividuals = [];  // the candidates of the last poll, for the live result line

// A finished scan is shown by what is left to do (2026-12-23): the candidates to check first, then the ones that
// passed the automatic-save rules, then the saved ones, the last two closed. A live capture stays one list in
// the order of the capture. Before, all were one long list under the text of the rules.
let shown = { scan: null, analysis: null, info: null, layout: "", groups: [] };
const CHECK_NOTE = "자동으로 읽은 값이라 틀릴 수 있습니다. 저장하기 전에 사진과 비교하세요.";
const openParts = new Set();  // the closed parts the user opened in this scan

function groupOf(individual, node) {
  if (individual.approval) return "saved";
  // A card being corrected stays in sight even if its values pass the rules meanwhile.
  return individual.auto?.status === "ready" && !node.dataset.edited ? "ready" : "check";
}

function foldable(key, attributes, summary, ...content) {
  const node = element("details", { ...attributes, open: openParts.has(key) ? "" : null }, element("summary", {}, ...summary), ...content);
  node.addEventListener("toggle", () => { if (node.open) openParts.add(key); else openParts.delete(key); });
  return node;
}

function shortName(individual) {
  const { species, cp } = candidateValues(individual);
  return `${species || "종 미확인"}${cp ? ` CP ${cp}` : ""}`;
}

function candidateGroup(kind, items) {
  const nodes = [candidateHead(), ...items.map(item => item.node)];
  const count = element("span", { class: "badge neutral" }, `${items.length}마리`);
  const hint = kind !== "check" ? null
    : element("p", { class: "muted" }, "주황색 칸을 사진과 비교해, 틀리면 고치세요.");
  shown.groups.push({ kind, count, hint, indexes: items.map(item => item.index) });
  if (kind === "check") {
    return element("section", { class: "cand-group" }, element("h3", {}, "확인할 포켓몬", count), hint, ...nodes);
  }
  if (kind === "ready") {
    return foldable("ready", { class: "cand-group" }, [element("strong", {}, "바로 저장할 수 있는 포켓몬"), count,
      element("span", { class: "cand-preview" }, items.map(item => shortName(item.individual)).join(" · "))],
    ...nodes);
  }
  return foldable("saved", { class: "cand-group" }, [element("strong", {}, "저장한 포켓몬"), count], ...nodes);
}

function candidateGroups(items) {
  shown.groups = [];
  return ["check", "ready", "saved"].map(kind => [kind, items.filter(item => item.kind === kind)])
    .filter(([, members]) => members.length).map(([kind, members]) => candidateGroup(kind, members));
}

// A card saved by hand stays where it is, with its undo button and advice; only the counts change.
function markSaved(index, approval) {
  const individual = shown.analysis?.individuals[index];
  if (!individual) return;
  individual.approval = approval;
  showAutoSave(shown.analysis, shown.info);
  if (shown.analysis.individuals.every(item => item.approval)) {
    analysisStatus.textContent = analysisStatus.textContent.replace(CHECK_NOTE, "").trim();
  }
  shown.groups.filter(group => group.kind !== "saved" && group.indexes.includes(index)).forEach(group => {
    const left = group.indexes.filter(i => !shown.analysis.individuals[i].approval).length;
    group.count.textContent = left ? `${left}마리` : "모두 저장함";
    if (group.hint) group.hint.hidden = !left;
  });
}

function scanSummary(total, checks, ready, saved, removed) {
  if (!checks && !ready) {
    return [element("strong", {}, `${total}마리를 모두 저장했습니다.`), " ",
      removed ? `그중 ${removed}마리는 저장한 뒤 박스에서 제거했습니다. ` : "", element("a", { href: "box" }, "내 박스 보기")];
  }
  const rest = !ready ? (saved ? `${checks}마리만 확인하면 됩니다.` : `${checks}마리를 확인해 주세요.`)
    : !checks ? `${saved ? `남은 ${ready}마리는` : "모두"} 검사를 통과해 한꺼번에 저장할 수 있습니다.`
    : `${ready}마리는 검사를 통과해 한꺼번에 저장할 수 있고, ${checks}마리는 확인이 필요합니다.`;
  return [element("strong", {}, `${total}마리를 읽었습니다.`), ` ${rest}`, saved ? ` (저장함 ${saved}마리)` : ""];
}

// What is left to do in a finished scan, the one-press save, and the automatic-save setting with its rules.
function showAutoSave(analysis, info) {
  if (!info || analysis.status !== "done" || !analysis.individuals.length) {
    autoBar.replaceChildren();
    return;
  }
  const open = analysis.individuals.filter(item => !item.approval);
  const ready = open.filter(item => item.auto?.status === "ready");
  const saved = analysis.individuals.length - open.length;
  const removed = analysis.individuals.filter(item => item.approval?.deleted).length;
  const save = element("button", { type: "button" }, `${ready.length}마리 한꺼번에 저장`);
  const message = element("span", { class: "muted", role: "status" });
  // What an app has read is always looked at first (video.run_next), so there the setting has nothing to set.
  const toggle = checkbox("다음부터 검사를 통과한 포켓몬은 자동으로 저장", "auto_save", info.enabled);
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      await jsonResponse(await fetch(`api/scans/${encodeURIComponent(currentScan)}/auto-save`, { method: "POST" }));
      await monitor(currentScan);
    } catch (error) {
      message.textContent = error.message;
      save.disabled = false;
    }
  });
  toggle.querySelector("input").addEventListener("change", async event => {
    try {
      await jsonResponse(await fetch("api/settings", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ auto_save: event.target.checked }),
      }));
      info.enabled = event.target.checked;
      message.textContent = info.enabled ? "다음 분석부터 검사를 통과한 포켓몬을 자동으로 저장합니다." : "자동 저장을 껐습니다.";
    } catch (error) {
      event.target.checked = !event.target.checked;
      message.textContent = error.message;
    }
  });
  autoBar.replaceChildren(element("div", { class: "auto-save" },
    element("p", {}, ...scanSummary(analysis.individuals.length, open.length - ready.length, ready.length, saved, removed)),
    info.reference ? null : element("p", { class: "warn-text" }, "기준 데이터가 없어 레벨을 확인할 수 없으므로 저장하지 않습니다. 위쪽의 '기준 데이터 받기'를 눌러 주세요."),
    ready.length && info.reference ? element("div", { class: "actions" }, save) : null,
    foldable("settings", { class: "help" }, [IN_APP ? "검사 기준" : "자동 저장 설정과 검사 기준"],
      ...(IN_APP ? [] : [toggle]),
      element("p", {}, "종·CP·최대 HP·IV로 레벨이 하나로 정해지고, 배울 수 있는 기술이며, 여러 장의 판독이 일치하고, " +
        "별명 번호의 개체와 값이 맞거나(갱신) 박스에 같은 종·IV 개체가 없을 때(새 개체) 통과합니다. " +
        `저장한 개체는 바뀌기 전까지 되돌릴 수 있습니다. (규칙 ${info.rule})`)),
    message));
}

function showAnalysis(analysis, autoSave = null) {
  analysisSection.hidden = false;
  if (shown.scan !== currentScan) {
    openParts.clear();
    renderedCards = [];  // a card being corrected belongs to its own scan, even when it starts at the same second
  }
  Object.assign(shown, { scan: currentScan, analysis, info: autoSave });
  const messages = {
    none: "이 스캔은 아직 분석하지 않았습니다.",
    queued: "분석을 기다리는 중입니다.",
    running: "스캔한 화면을 읽어 포켓몬별로 정리하고 있습니다.",
    failed: analysis.error,
    skipped: analysis.error,
  };
  showAutoSave(analysis, autoSave);
  if (!["done", "live"].includes(analysis.status)) {
    analysisStatus.textContent = messages[analysis.status] ?? "";
    cards.replaceChildren();
    renderedCards = [];
    return;
  }
  const count = analysis.individuals.length;
  const live = analysis.status === "live";
  const left = analysis.individuals.some(individual => !individual.approval);
  analysisStatus.textContent = count
    ? (live ? `캡처하면서 ${count}개체를 찾았습니다. 마지막 개체는 화면을 더 보여 주면 값이 바뀔 수 있습니다.`
      : left ? CHECK_NOTE : "") +
      (analysis.unassigned ? ` 개체에 연결하지 못한 조사 화면 ${analysis.unassigned}개가 있습니다.` : "")
    : live ? "캡처하고 있습니다. 포켓몬 상세 화면을 보여 주세요."
      : "읽은 값이 없습니다. 상세 화면과 조사 화면이 선명하게 찍혔는지 확인하세요.";
  liveIndividuals = analysis.individuals;
  const next = analysis.individuals.map((individual, index) => {
    const key = `${index}:${JSON.stringify(individual)}`;
    const kept = renderedCards[index];
    // A card the user is correcting stays while the capture re-reads the same Pokémon.
    const editing = kept?.[1].dataset.edited && kept[1].dataset.start === String(individual.start_seconds)
      && !individual.approval;
    return [key, kept && (kept[0] === key || editing) ? kept[1] : candidateRow(individual, index)];
  });
  const items = next.map(([, node], index) => {
    const individual = analysis.individuals[index];
    return { node, index, individual, kind: live ? "live" : groupOf(individual, node) };
  });
  const layout = `${currentScan}:${items.map(item => item.kind)}`;
  if (layout !== shown.layout || next.length !== renderedCards.length || next.some(([, node], i) => node !== renderedCards[i][1])) {
    cards.replaceChildren(...(live ? [candidateHead(), ...next.map(([, node]) => node)] : candidateGroups(items)));
  }
  shown.layout = layout;
  renderedCards = next;
}

// The game's box list searched for 이로치 (or 반짝반짝, 그림자, 배경): mark every Pokémon on it at once.
const BOX_LIST_STATUS = {
  match: "찾음", duplicate: "같은 칸 중복", cp_mismatch: "박스와 CP가 다름", ambiguous: "고를 수 없음",
  not_in_box: "박스에 없음",
};

async function showBoxList(scanId) {
  const section = document.querySelector("#box-list-section");
  const holder = document.querySelector("#box-list");
  const { tiles, flags, search_count: searchCount } = await jsonResponse(await fetch(`api/scans/${encodeURIComponent(scanId)}/box-list`));
  section.hidden = !tiles.length;
  if (!tiles.length) return holder.replaceChildren();
  // Nothing is chosen until the user says what the search was: a normal scan may open on the box list.
  const flagSelect = element("select", { "aria-label": "표시할 항목" },
    element("option", { value: "" }, "검색한 항목 고르기"),
    ...Object.entries(flags).map(([key, name]) => element("option", { value: key }, name)));
  const message = element("p", { class: "muted", role: "status" });
  const button = element("button", { type: "button" });
  const rows = tiles.map(tile => {
    const box = element("input", { type: "checkbox", "aria-label": `${tile.name} 표시` });
    box.disabled = true;
    const target = tile.pokemon_id ? `${tile.species ?? ""} ${tile.code ?? ""}`.trim() : "";
    const row = element("tr", { class: tile.status === "match" ? "" : "muted" },
      element("td", {}, box), element("td", {}, tile.name), element("td", {}, `CP ${tile.cp}`),
      element("td", {}, BOX_LIST_STATUS[tile.status] ?? tile.status),
      element("td", {}, [target, tile.note].filter(Boolean).join(" · ")));
    return { tile, box, row };
  });
  const refresh = () => {
    const flag = flagSelect.value;
    for (const { tile, box } of rows) {
      if (tile.status !== "match") continue;
      box.disabled = !flag;
      box.checked = Boolean(flag) && !tile.flags?.[flag];
    }
    update();
  };
  const update = () => {
    const chosen = rows.filter(({ box }) => box.checked).length;
    const counts = Object.keys(BOX_LIST_STATUS).map(key => [key, tiles.filter(t => t.status === key).length])
      .filter(([, n]) => n).map(([key, n]) => `${BOX_LIST_STATUS[key]} ${n}`);
    const flag = flagSelect.value;
    const already = flag ? rows.filter(({ tile }) => tile.status === "match" && tile.flags?.[flag]).length : 0;
    const found = new Set(tiles.filter(t => t.status === "match").map(t => t.pokemon_id)).size;
    const total = searchCount ? `게임 검색 결과 ${searchCount}마리 중 ${found}마리를 박스에서 찾음 · ` : "";
    message.textContent = `${total}읽은 칸 ${tiles.length}개 · ${counts.join(" · ")}` + (already ? ` · 이미 표시됨 ${already}` : "");
    button.textContent = flag ? `선택한 ${chosen}마리에 ${flags[flag]} 표시` : "게임에서 검색한 항목을 먼저 고르세요";
    button.disabled = !flag || !chosen;
  };
  flagSelect.addEventListener("change", refresh);
  rows.forEach(({ box }) => box.addEventListener("change", update));
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const ids = rows.filter(({ box }) => box.checked).map(({ tile }) => tile.pokemon_id);
      const { changed } = await jsonResponse(await fetch(`api/scans/${encodeURIComponent(scanId)}/box-list/apply`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ flag: flagSelect.value, pokemon_ids: ids }),
      }));
      await showBoxList(scanId);
      document.querySelector("#box-list-section p[role=status]").textContent =
        `${changed.length}마리에 ${flags[flagSelect.value]} 표시를 했습니다. 내 박스의 이력에서 되돌릴 수 있습니다.`;
    } catch (error) {
      message.textContent = error.message;
      button.disabled = false;
    }
  });
  holder.replaceChildren(
    element("div", { class: "actions" }, flagSelect, button), message,
    element("div", { class: "table-wrap" }, element("table", { class: "compare" },
      element("thead", {}, element("tr", {}, ...["", "이름", "CP", "상태", "박스 개체"].map(h => element("th", { scope: "col" }, h)))),
      element("tbody", {}, ...rows.map(({ row }) => row)))));
  refresh();
}

async function monitor(id) {
  document.querySelector("#box-list-section").hidden = true;  // shown again once this scan is read
  while (true) {
    const scan = await jsonResponse(await fetch(`api/scans/${encodeURIComponent(id)}`));
    if (scan.status === "failed") {
      showProblem(scan.error);
      return;
    }
    if (scan.status === "ready") {
      currentScan = scan.id;
      status.textContent = [IN_APP ? null : scan.filename, scan.options?.all_shiny ? "모두 이로치로 읽음" : null]
        .filter(Boolean).join(" · ");  // the app has the scan's name above the page
      framesSection.hidden = false;
      const shown = scan.live ? scan.frames.slice(-LIVE_RECENT) : scan.frames;
      framesStatus.textContent = scan.live
        ? `실시간 캡처 ${scan.frames.length}장` + (shown.length < scan.frames.length ? ` 중 최근 ${shown.length}장` : "")
        : `${IN_APP ? "스캔하며 읽은 화면" : "1초마다 추출한"} ${scan.frames.length}장` + (scan.notice ? ` · ${scan.notice}` : "");
      if (gallery.lastElementChild?.querySelector("a")?.getAttribute("href") !== shown.at(-1)
          || gallery.childElementCount !== shown.length) showFrames(shown);
      showAnalysis(scan.analysis, scan.auto_save);
      showLive(scan.live);
      if (!["queued", "running", "live"].includes(scan.analysis.status)) {
        loadScans();
        showBoxList(scan.id).catch(() => {});
        return;
      }
    } else if (IN_APP) {  // the app's own Python reads it, there is no worker to start
      status.textContent = "스캔한 화면을 정리하고 있습니다.";
    } else {
      if (scan.status === "queued") await refreshSetup();  // also shows how to start the worker when it is off
      status.textContent = scan.status !== "queued" ? "프레임을 추출하고 있습니다."
        : workerMissing() ? "파일은 저장했습니다. 분석 프로그램(워커)이 꺼져 있어 기다리는 중입니다. 위쪽 안내대로 켜면 이어서 읽습니다."
        : "파일 저장 완료. 분석이 시작되기를 기다리는 중입니다.";
    }
    // While capturing, ask often so a check appears soon after the screen is read (was 700 ms). What an app has read is
    // sorted within a second or two.
    await new Promise(resolve => setTimeout(resolve, scan.live?.running ? 250 : IN_APP ? 300 : 1500));
  }
}

async function run(action) {
  button.disabled = true;
  try {
    await action();
  } catch (error) {
    showProblem(error.message);
  } finally {
    button.disabled = false;
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  run(async () => {
    const file = input.files[0];
    if (!file) return;
    if (file.size > MAX_UPLOAD_BYTES) {
      showProblem("영상은 2 GiB 이하로 잘라서 올려 주세요.");
      return;
    }
    gallery.replaceChildren();
    cards.replaceChildren();
    framesSection.hidden = true;
    analysisSection.hidden = true;
    foldNewScan(true);
    status.textContent = "파일을 앱이 켜진 컴퓨터에 저장하고 있습니다.";
    const params = new URLSearchParams({ filename: file.name });
    if (document.querySelector("#upload-shiny")?.checked) params.set("all_shiny", "true");
    const scan = await jsonResponse(await fetch(`api/scans?${params}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    }));
    history.replaceState(null, "", `./?scan=${encodeURIComponent(scan.id)}`);
    await monitor(scan.id);
  });
});

const previous = new URLSearchParams(location.search).get("scan");
if (previous) {
  foldNewScan(true);
  run(() => monitor(previous));
}

// Live capture of a mirrored iPhone window.
const liveForm = document.querySelector("#live");
const liveSelect = liveForm.elements.window;
const liveStart = document.querySelector("#live-start");
const liveStop = document.querySelector("#live-stop");
const liveStatus = document.querySelector("#live-status");

let liveWasRunning = false;
const liveProgress = document.querySelector("#live-progress");
const liveSound = document.querySelector("#live-sound");
const announced = new Set();  // Pokémon already announced as complete in this page
let audio = null;

try { liveSound.checked = localStorage.getItem("boxscan-live-sound") !== "off"; } catch { /* storage blocked */ }
liveSound.addEventListener("change", () => {
  try { localStorage.setItem("boxscan-live-sound", liveSound.checked ? "on" : "off"); } catch { /* storage blocked */ }
  if (liveSound.checked) unlockAudio();
});

// Browsers only play sound after a click on the page, so the start button unlocks it.
function unlockAudio() {
  try {
    audio = audio ?? new AudioContext();
    if (audio.state === "suspended") audio.resume();
  } catch { audio = null; }
}

// Three sounds the user can tell apart without looking at the Mac: a short tick when one screen is
// read, a rising chime when a Pokémon is complete, and a low falling buzz when the user moved on
// before the previous Pokémon was complete. Each note is [frequency, delay, length, volume, wave].
const SOUNDS = {
  tick: [[1760, 0, 0.06, 0.12, "sine"]],
  chime: [[880, 0, 0.25, 0.25, "sine"], [1320, 0.16, 0.25, 0.25, "sine"]],
  missed: [[440, 0, 0.3, 0.3, "triangle"], [330, 0.32, 0.3, 0.3, "triangle"], [262, 0.64, 0.45, 0.3, "triangle"]],
};

function play(name) {
  if (!liveSound.checked || !audio || audio.state !== "running") return;
  SOUNDS[name].forEach(([frequency, delay, length, volume, wave]) => {
    const tone = audio.createOscillator();
    const gain = audio.createGain();
    tone.type = wave;
    tone.frequency.value = frequency;
    gain.gain.setValueAtTime(0.0001, audio.currentTime + delay);
    gain.gain.exponentialRampToValueAtTime(volume, audio.currentTime + delay + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, audio.currentTime + delay + length);
    tone.connect(gain).connect(audio.destination);
    tone.start(audio.currentTime + delay);
    tone.stop(audio.currentTime + delay + length + 0.05);
  });
}

const NEXT_STEP = {
  detail: "포켓몬 상세 화면을 열어 CP와 HP가 보이게 해 주세요.",
  moves: "아래로 스크롤해서 기술이 보이게 해 주세요.",
  appraisal: "조사 화면을 열고 IV 막대가 다 찰 때까지 기다려 주세요. 기술도 저장하려면 그 전에 아래로 스크롤하세요.",
  max_moves: "다이맥스 포켓몬입니다. 더 아래로 내려 맥스기술이 보이게 해 주세요.",
};

const SCREEN_NAMES = { detail: "상세 화면", moves: "기술", appraisal: "조사 화면", max_moves: "맥스기술" };
const heard = new Map();  // Pokémon → screens already ticked in this page
const warned = [];  // Pokémon the user was warned about, to tell a return to one of them
let firstNumber = null;  // the first Pokémon this page saw in the running capture

// The detail screen shows the nickname; the species name comes from the appraisal caption.
function pokemonName(pokemon) {
  const label = pokemon.species ?? (pokemon.nickname ? `별명 ${pokemon.nickname}` : "이름 읽는 중");
  return `${pokemon.number}번째 · ${label}${pokemon.cp ? ` CP ${pokemon.cp}` : ""}`;
}

function pokemonKey(pokemon) {
  return `${pokemon.number}:${pokemon.start_seconds}`;  // not the name or CP, which fill in later
}

function samePokemon(a, b) {
  return Boolean(a.cp) && a.cp === b.cp && (a.species ?? a.nickname) === (b.species ?? b.nickname);
}

// The Pokémon just before the one on screen, when the user moved on before all its screens were
// read. Only once the new one's CP is read (a stray frame is not a new Pokémon), not for Pokémon
// before this page started watching, and not when the user went back to one already warned about
// (the one they had moved on to is then the previous one and is naturally incomplete).
function missedPrevious(current) {
  const previous = current.previous;
  if (!previous || previous.complete || !current.cp || previous.number < firstNumber) return null;
  if (warned.some(pokemon => samePokemon(pokemon, current))) return null;
  return previous;
}

function levelPart(level) {
  if (!level) return null;  // no reference data
  const levels = level.levels ?? [];
  if (levels.length === 1) return [`Lv ${levels[0]}`, false];
  if (levels.length > 1) return [`Lv ${levels[0]}~${levels.at(-1)}`, false];
  return ["레벨 안 맞음", true];  // species, CP, HP and IV do not fit together: one of them is misread
}

// The read values as short parts, each [text, doubtful]. A doubtful part is a value few frames agreed
// on, one that could not be read, a move this Pokémon cannot learn, or a level nothing fits.
function resultParts(individual) {
  const values = candidateValues(individual);
  const iv = values.iv;
  const total = iv ? STATS.reduce((sum, [key]) => sum + iv[key], 0) : 0;
  const moves = individual.moves ?? {};
  const badMove = move => !move || move.match === "none" || ["not_in_learnset", "other_slot"].includes(move.marker_kind);
  const moveName = move => (move ? `${move.name ?? move.value}${move.marker ?? ""}` : "?");
  return [
    [values.species || "종 미확인", doubtful(individual.species)],
    [`CP ${values.cp || "?"}`, doubtful(individual.cp)],
    [`HP ${values.max_hp || "?"}`, doubtful(individual.max_hp)],
    [iv ? `IV ${STATS.map(([key]) => iv[key]).join("/")} (${Math.round(total / 45 * 100)}%)` : "IV ?", !iv],
    levelPart(individual.level),
    [`${moveName(moves.fast)} / ${(moves.charged ?? []).map(moveName).join(", ") || "?"}`,
      badMove(moves.fast) || !moves.charged?.length || moves.charged.some(badMove)],
    values.max_moves.length ? [`맥스기술 ${values.max_moves.map(move => move.name).join(", ")}`, false] : null,
  ].filter(Boolean);
}

function showResult(pokemon) {
  const box = liveProgress.querySelector(".live-result");
  const index = pokemon ? pokemon.number - 1 : -1;
  const individual = liveIndividuals[index];
  box.hidden = !individual;
  if (!individual) return;
  const parts = resultParts(individual);
  const doubt = parts.some(([, flag]) => flag);
  const signature = JSON.stringify([index, parts, Boolean(individual.approval)]);
  if (box.dataset.signature === signature) return;  // keep the button under the pointer between polls
  box.dataset.signature = signature;
  box.classList.toggle("doubt", doubt);
  const fix = element("button", { type: "button", class: "secondary" }, individual.approval ? "저장한 카드 보기" : "카드에서 고치기");
  fix.addEventListener("click", () => openCard(index));
  box.replaceChildren(
    element("p", { class: "live-result-title" }, `${pokemon.number}번째 판독 결과 · `,
      element("span", {}, individual.approval ? "저장했습니다." : doubt ? "주황색 값을 확인하세요." : "맞으면 그대로 넘기세요.")),
    element("p", { class: "live-result-values" },
      ...parts.map(([text, flag]) => element("span", { class: flag ? "doubt" : null }, text))),
    fix);
}

// The candidate card for that Pokémon, scrolled to its first doubtful field: on a phone the card is taller than the screen.
function openCard(index) {
  const node = renderedCards[index]?.[1];
  if (!node) return;
  node.closest("details")?.setAttribute("open", "");
  const first = node.querySelector("input.doubt") ?? node.querySelector("input[name=species]");
  (first ?? node).scrollIntoView({ block: "center", behavior: "smooth" });
  node.classList.remove("flash");
  void node.offsetWidth;  // restart the highlight
  node.classList.add("flash");
  first?.focus({ preventScroll: true });
}

function showProgress(current, running) {
  liveProgress.hidden = !current || !running;
  if (!current || !running) return;
  firstNumber ??= current.number;
  liveProgress.querySelector(".live-now").textContent = pokemonName(current);
  liveProgress.querySelectorAll("li").forEach(item => {
    item.hidden = !(item.dataset.key in current.has);
    item.classList.toggle("ok", current.has[item.dataset.key] === true);
  });
  const missing = Object.keys(NEXT_STEP).find(key => key in current.has && !current.has[key]);
  liveProgress.classList.toggle("done", current.complete);
  liveProgress.querySelector(".live-next").textContent = current.complete
    ? "다 읽었습니다. 다음 포켓몬으로 넘기세요." : NEXT_STEP[missing];

  const missed = missedPrevious(current);
  const notice = liveProgress.querySelector(".live-missed");
  notice.hidden = !missed;
  if (missed) {
    const screens = Object.keys(SCREEN_NAMES).filter(key => key in missed.has && !missed.has[key]);
    notice.textContent = `앞 포켓몬(${pokemonName(missed)})의 ${screens.map(key => SCREEN_NAMES[key]).join("·")}을 `
      + "못 읽었습니다. 돌아가서 보여 주세요.";
  }

  // The values of the Pokémon just completed stay on show after the user swipes on, until the next one
  // is complete, so a glance tells whether to go on or fix it in its card.
  showResult(current.complete ? current : current.previous?.complete ? current.previous : null);

  // One sound per update, the most important first.
  const key = pokemonKey(current);
  const screens = heard.get(key) ?? new Set();
  heard.set(key, screens);
  const fresh = Object.keys(current.has).filter(screen => current.has[screen] && !screens.has(screen));
  fresh.forEach(screen => screens.add(screen));
  if (missed && !warned.some(pokemon => pokemonKey(pokemon) === pokemonKey(missed))) {
    warned.push(missed);
    play("missed");
  } else if (current.complete && !announced.has(key)) {
    announced.add(key);
    play("chime");
  } else if (fresh.length) {
    play("tick");
  }
}

function showLive(session) {
  const running = Boolean(session?.running);
  if (running) foldNewScan(false);  // the button that ends the capture is in the form
  if (running && document.querySelector("#tab-live").getAttribute("aria-selected") !== "true") selectTab("tab-live");
  liveStart.hidden = running;
  liveStop.hidden = !running;
  liveSelect.disabled = running;
  if (running && !liveWasRunning) {  // a new capture (or this page joined one): numbering starts over
    firstNumber = null;
    heard.clear();
    warned.length = 0;
    announced.clear();
  }
  showProgress(session?.current, running);
  if (running) {
    liveStatus.textContent = `캡처 중 · ${Math.floor(session.seconds)}초 · 프레임 ${session.frames}장 · 조사 화면 ${session.appraisals}번`;
  } else if (session?.error) {
    liveStatus.textContent = session.error;
  } else if (liveWasRunning) {
    liveStatus.textContent = "캡처를 마쳤습니다. 아래 후보를 확인하고 저장하세요.";
    foldNewScan(true);
  }
  liveWasRunning = running;
}

async function loadWindows() {
  liveStatus.textContent = "창 목록을 읽고 있습니다.";
  try {
    const { windows } = await jsonResponse(await fetch("api/live/windows"));
    liveSelect.replaceChildren(...windows.map(w => element("option", { value: w.id },
      `${w.suggested ? "★ " : ""}${w.app}${w.title && w.title !== w.app ? ` · ${w.title}` : ""} (${w.width}×${w.height})`)));
    liveStatus.textContent = windows.length
      ? (windows[0].suggested ? "★ 표시가 iPhone 화면으로 보이는 창입니다." : "iPhone을 케이블로 연결해 QuickTime의 새로운 동영상 녹화(카메라: iPhone) 창을 열거나 iPhone 미러링 창을 열고 새로고침하세요.")
      : "캡처할 수 있는 창이 없습니다. iPhone을 케이블로 연결해 QuickTime의 새로운 동영상 녹화(카메라: iPhone) 창을 열거나 iPhone 미러링 창을 열고 새로고침하세요.";
  } catch (error) {
    liveSelect.replaceChildren();
    liveStatus.textContent = error.message;
  }
}

liveForm.addEventListener("submit", event => {
  event.preventDefault();
  unlockAudio();
  run(async () => {
    if (!liveSelect.value) return;
    liveStart.disabled = true;
    try {
      const label = liveSelect.selectedOptions[0]?.textContent.replace(/^★ /, "").split(" (")[0];
      const scan = await jsonResponse(await fetch("api/live/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ window_id: Number(liveSelect.value), label,
          all_shiny: document.querySelector("#live-shiny")?.checked === true }),
      }));
      gallery.replaceChildren();
      cards.replaceChildren();
      renderedCards = [];
      history.replaceState(null, "", `./?scan=${encodeURIComponent(scan.id)}`);
      showLive({ running: true, seconds: 0, frames: 0, appraisals: 0 });
      await monitor(scan.id);
    } finally {
      liveStart.disabled = false;
    }
  });
});

liveStop.addEventListener("click", async () => {
  liveStop.disabled = true;
  liveStatus.textContent = "남은 프레임을 읽고 마무리하고 있습니다.";
  try {
    await jsonResponse(await fetch("api/live/stop", { method: "POST" }));
    liveStatus.textContent = "캡처를 마쳤습니다. 아래 후보를 확인하고 저장하세요.";
  } catch (error) {
    liveStatus.textContent = error.message;
  } finally {
    liveStop.disabled = false;
  }
});

document.querySelector("#live-refresh").addEventListener("click", loadWindows);
if (!IN_APP) fetch("api/live").then(jsonResponse).then(({ session, unavailable }) => {
  if (unavailable) {
    // Live capture needs a Mac: say so where the button would be and open the upload tab. The window list
    // is not asked for then (it answered 409 on every visit on Windows, 2026-12-10).
    liveStatus.textContent = unavailable;
    liveStart.disabled = true;
    document.querySelector("#live-refresh").disabled = true;
    selectTab("tab-upload");
  } else {
    loadWindows();
  }
  if (session?.running && !previous) {
    history.replaceState(null, "", `./?scan=${encodeURIComponent(session.scan_id)}`);
    run(() => monitor(session.scan_id));
  }
}).catch(() => loadWindows());

// Past scans and disk use. Nothing is removed without the user's confirmation.
const scanList = document.querySelector("#scan-list");
const storageSummary = document.querySelector("#storage-summary");
const referenceCleanup = document.querySelector("#reference-cleanup");

// Why it did not work is said in "place", next to the button: the list of past scans can be long.
async function cleanupAction(url, method, message, place) {
  if (!confirm(message)) return;
  tell(place, "");
  try {
    const { freed } = await jsonResponse(await fetch(url, { method }));
    storageSummary.textContent = `${formatBytes(freed)}를 비웠습니다.`;
    await loadScans(false);
  } catch (error) {
    tell(place, error.message);
  }
}

function scanItem(scan) {
  const date = new Date(scan.created_at * 1000).toLocaleString("ko-KR", { dateStyle: "short", timeStyle: "short" });
  const found = scan.individuals == null ? "판독 없음" : `${scan.individuals}개체 · 저장 ${scan.saved}`;
  const kept = scan.trimmed ? "비운 스캔" : [scan.video ? "원본 영상" : null, scan.frames ? `프레임 ${scan.frames}장` : null]
    .filter(Boolean).join(" · ") || "파일 없음";
  const name = scan.filename;
  const trim = element("button", { type: "button", class: "secondary" }, "비우기");
  const remove = element("button", { type: "button", class: "danger" }, "삭제");
  const refused = element("div", { class: "save-message", role: "status" });
  trim.hidden = scan.trimmed || (!scan.video && !scan.frames);
  trim.disabled = remove.disabled = scan.busy;
  trim.addEventListener("click", () => cleanupAction(`api/scans/${scan.id}/trim`, "POST",
    `${name}의 원본 영상과 프레임을 지울까요?\n판독 결과와 개체별 대표 이미지는 남고, 이 스캔은 다시 판독할 수 없습니다.`, refused));
  remove.addEventListener("click", () => cleanupAction(`api/scans/${scan.id}`, "DELETE",
    `${name} 스캔을 통째로 지울까요? 되돌릴 수 없습니다.` +
    (scan.saved ? `\n박스에 저장한 ${scan.saved}개체의 값은 남지만, 이력의 출처 링크는 열리지 않습니다.` : ""), refused));
  return element("li", { class: scan.id === currentScan ? "current" : null },
    element("div", { class: "scan-title" }, element("a", { href: `./?scan=${encodeURIComponent(scan.id)}` }, name)),
    element("div", { class: "muted" }, `${date} · ${formatBytes(scan.bytes)} · ${found} · ${kept}` +
      (scan.busy ? " · 처리 중" : "")),
    element("div", { class: "actions" }, trim, remove), refused);
}

async function loadScans(updateSummary = true) {
  if (IN_APP) return;  // the app lists the scans itself
  try {
    const data = await jsonResponse(await fetch("api/scans"));
    if (updateSummary) {
      storageSummary.textContent = `스캔 ${data.scans.length}개 ${formatBytes(data.bytes)} · 기준 데이터 ${formatBytes(data.reference.bytes)}`;
    }
    scanList.replaceChildren(...data.scans.map(scanItem));
    const old = data.reference.versions.filter(v => !v.keep);
    const refused = element("div", { class: "save-message", role: "status" });
    referenceCleanup.replaceChildren(...(old.length ? [
      element("p", { class: "muted" }, `예전 기준 데이터 ${old.length}개(${formatBytes(data.reference.prunable)})는 쓰지 않습니다. 지금 쓰는 버전과 바로 전 버전은 남깁니다.`),
      Object.assign(element("button", { type: "button", class: "secondary" }, "예전 기준 데이터 지우기"), {
        onclick: () => cleanupAction("api/reference/prune", "POST",
          `예전 기준 데이터 ${old.length}개(${formatBytes(data.reference.prunable)})를 지울까요?`, refused),
      }), refused] : []));
  } catch (error) {
    storageSummary.textContent = error.message;
  }
}

loadScans();

// Tabs: live capture or video upload. The last choice is remembered on this browser.
const tabs = [...document.querySelectorAll('.tabs [role="tab"]')];

function selectTab(id) {
  tabs.forEach(tab => {
    const selected = tab.id === id;
    tab.setAttribute("aria-selected", String(selected));
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !selected;
  });
  try { localStorage.setItem("boxscan-scan-tab", id); } catch { /* storage blocked */ }
}

tabs.forEach(tab => tab.addEventListener("click", () => selectTab(tab.id)));
try { selectTab(localStorage.getItem("boxscan-scan-tab") === "tab-upload" ? "tab-upload" : "tab-live"); }
catch { selectTab("tab-live"); }
