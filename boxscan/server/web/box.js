const list = document.querySelector("#pokemon");
const status = document.querySelector("#status");
const search = document.querySelector("#search");
const sort = document.querySelector("#sort");
const CHANGES = { created: "새로 저장", updated: "갱신", deleted: "박스에서 제거" };
let entries = [];
let candies = {};

function moveLine(label, move) {
  if (!move) return null;
  return element("div", { class: "move" },
    element("span", { class: "move-role" }, label),
    element("strong", {}, move.name, move.marker ? element("span", { class: "marker", title: move.reason }, move.marker) : null),
    element("span", {}, ""),
    move.marker ? element("span", { class: "move-reason neutral" }, `* ${move.reason}`) : null,
  );
}

function revisionItem(revision) {
  const source = revision.source;
  const manual = source?.kind === "manual_edit";
  const codeChange = source?.kind === "code_change";
  const origin = manual ? (source.note ? ` · 메모: ${source.note}` : "")
    : source?.filename ? ` · ${source.filename} 프레임 ${source.frames[0]}–${source.frames.at(-1)}` : "";
  const label = codeChange ? `관리 번호 ${source.from ?? "-"} → ${source.to}${source.swapped ? " (맞바꿈)" : ""}`
    : manual ? "직접 수정" : source?.kind === "undo_approval" ? `저장 되돌리기 · ${CHANGES[revision.change]}`
    : source?.kind === "auto_save" ? `자동 저장 · ${CHANGES[revision.change]}` : CHANGES[revision.change];
  const item = element("li", {},
    element("p", {}, element("strong", {}, `${revision.revision}번째 기록 · ${label}`),
      ` · ${new Date(revision.created_at).toLocaleString("ko-KR")}${origin}`));
  if (revision.change !== "deleted" && !codeChange) item.append(comparisonTable(revision.before, revision.after));
  return item;
}

// Edit form for a saved entry; with no entry it adds a Pokémon typed in by hand.
const CANDY_FIELDS = new Set(["candy", "candy_xl", "candy_energy"]);

// The family's candy in the edit form (2026-12-09, user request: candy was only in a long table under the
// list). Candy belongs to the family, not to this Pokémon: it is saved apart and keeps no Pokémon history.
function candyFields(entry) {
  const family = entry?.candy_family;
  if (!family) return null;
  const saved = candies[family] ?? {};
  const energy = saved.energy_kind || (entry.mega ? (entry.mega.kind_ids.includes("PRIMAL") ? "원시" : "메가") : null);
  const numeric = { inputmode: "numeric" };
  return element("fieldset", { class: "candy-fields" },
    element("legend", {}, `${family} 사탕 `, element("span", { class: "muted" }, "· 같은 계열이 함께 씀")),
    element("div", { class: "fields" },
      field("사탕", "candy", saved.candy, numeric),
      field("사탕XL", "candy_xl", saved.xl, numeric),
      energy ? field(`${energy} 에너지`, "candy_energy", saved.energy, { ...numeric, "data-kind": energy }) : null));
}

function editForm(entry, onDone) {
  const iv = entry?.iv ?? {};
  const moves = entry?.moves ?? {};
  const charged = moves.charged ?? [];
  const numeric = { inputmode: "numeric" };
  const message = element("div", { class: "save-message", role: "status" });
  const submit = element("button", { type: "submit" }, entry ? "수정 저장" : "박스에 추가");
  const cancel = element("button", { type: "button", class: "secondary" }, "취소");
  // The same save and cancel at the top: the form is long, and the row's own buttons are hidden while
  // it is open (the old top "수정" button closed the form and dropped the changes).
  const topSubmit = element("button", { type: "submit" }, entry ? "저장" : "추가");
  const topCancel = element("button", { type: "button", class: "secondary" }, "취소");
  const submits = [submit, topSubmit];
  let dirty = false;
  const form = element("form", { class: "save-form edit-form" },
    element("div", { class: "edit-bar" },
      element("strong", {}, entry ? `${displayName(entry)} ${entry.code ?? ""} 수정 중`.replace(/\s+/g, " ") : ""),
      element("div", { class: "actions" }, topSubmit, topCancel)),
    element("div", { class: "fields" },
      field("종", "species", entry?.species, { maxlength: "30" }),
      field("CP", "cp", entry?.cp, numeric),
      field("최대 HP", "max_hp", entry?.max_hp, numeric),
      field("IV 공격", "iv_attack", iv.attack, numeric),
      field("IV 방어", "iv_defense", iv.defense, numeric),
      field("IV HP", "iv_stamina", iv.stamina, numeric),
      field("노말어택", "fast_move", moves.fast?.name, { maxlength: "30" }),
      field("스페셜어택 1", "charged_1", charged[0]?.name, { maxlength: "30" }),
      field("스페셜어택 2", "charged_2", charged[1]?.name, { maxlength: "30" }),
      field("게임 별명", "nickname", entry?.nickname, { maxlength: "30" })),
    element("div", { class: "checks" },
      checkbox("이로치 *", "shiny", entry?.shiny === true),
      checkbox("반짝반짝 포켓몬 ♣", "lucky", entry?.lucky === true),
      checkbox("배경 ◆", "background", entry?.background === true),
      checkbox("그림자", "shadow", entry?.shadow === true)),
    maxStateSelect(entry?.max_state ?? ""),
    entry?.form_options?.length ? element("label", { class: "field wide" }, element("span", {}, "모습 (지방·폼이 다르면 능력치와 타입이 다름)"),
      element("select", { name: "form" }, ...entry.form_options.map(option =>
        element("option", { value: option.id, selected: (entry.form ?? "Normal") === option.id ? "" : null }, option.name)))) : null,
    // Mega and Max fields only for Pokémon that have them: 메가 레벨 when the species can mega evolve,
    // 맥스기술 when it is Dynamax or Gigantamax (shown as soon as 다이맥스 is chosen above).
    element("label", { class: "field wide", hidden: entry?.mega ? null : "" }, element("span", {}, "메가 레벨 (메가진화 화면에서 확인)"),
      element("select", { name: "mega_level" }, ...[["", "모름"], ["1", "1"], ["2", "2"], ["3", "3"], ["4", "4"]].map(([value, label]) =>
        element("option", { value, selected: String(entry?.mega_level ?? "") === value ? "" : null }, label)))),
    entry?.mega ? element("div", { class: "checks" },
      // X and Y are separate: this one may have done only one of them.
      ...(entry.mega.kind_ids.length > 1
        ? entry.mega.kind_ids.map((kind, i) => checkbox(`${megaName(entry, kind, entry.mega.kinds[i])} 해 봄`,
          `mega_kind_${kind}`, entry.mega.evolved_kinds.includes(kind)))
        : [checkbox("메가진화해 본 개체 (언제든 다시 할 수 있다고 보고 레이드에 넣음)", "mega_evolved", entry.mega.evolved)]),
      entry.mega.plus_moves.length ? checkbox(`메가진화 추가 기술 ${entry.mega.plus_moves.join("·")} 안 씀`, "mega_move_off", entry.mega.plus_off)
        : null) : null,
    element("div", { class: "field wide max-moves-field", hidden: entry?.max_state || entry?.max_moves?.length ? null : "" },
      maxMovesEditor(entry?.max_moves ?? [])),
    candyFields(entry),
    field(entry ? "수정 메모 (선택)" : "메모 (선택)", "note", "", { maxlength: "200" }),
    element("p", { class: "muted" }, entry ? "비운 칸은 값을 지웁니다. 레벨과 기술 * 표시는 저장할 때 다시 계산합니다. 이전 값은 이력에 남습니다."
      : "종은 꼭 입력하세요. 레벨과 기술 * 표시는 저장할 때 종·CP·최대 HP·IV로 계산합니다. 관리 번호는 그 종의 다음 번호가 붙습니다."),
    message,
    element("div", { class: "actions" }, submit, cancel));
  // The Pokémon is saved only when one of its own fields changed: a candy-only edit adds no history line.
  let pokemonDirty = !entry;
  const mark = event => { dirty = true; if (!CANDY_FIELDS.has(event.target.name)) pokemonDirty = true; };
  form.addEventListener("input", mark);
  form.addEventListener("change", mark);
  form.isDirty = () => dirty;  // the panel asks before closing over unsaved changes
  form.elements.max_state?.addEventListener("change", () => {
    form.querySelector(".max-moves-field").hidden = !form.elements.max_state.value;
  });
  const leave = () => {
    if (dirty && !confirm("저장하지 않은 수정 내용이 있습니다. 버리고 닫을까요?")) return;
    onDone(false);
  };
  cancel.addEventListener("click", leave);
  topCancel.addEventListener("click", leave);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const get = name => form.elements[name].value.trim();
    const ivValues = ["attack", "defense", "stamina"].map(key => get(`iv_${key}`));
    const family = form.elements.candy ? entry.candy_family : null;
    const savedCandy = family ? candies[family] ?? {} : null;
    const candy = family ? {
      candy: get("candy").replace(/,/g, ""), xl: get("candy_xl").replace(/,/g, ""),
      energy: form.elements.candy_energy ? get("candy_energy").replace(/,/g, "") : savedCandy.energy ?? "",
      energy_kind: savedCandy.energy_kind || form.elements.candy_energy?.dataset.kind || null,
    } : null;
    const candyChanged = family && ["candy", "xl", "energy"].some(key => String(candy[key] ?? "") !== String(savedCandy[key] ?? ""));
    message.replaceChildren();
    if (entry && !pokemonDirty && !candyChanged) {
      message.textContent = "바뀐 값이 없습니다.";
      return;
    }
    if (candyChanged && pokemonDirty && get("species") !== (entry.species ?? "")) {
      message.textContent = "종을 바꾸면 사탕 계열도 바뀝니다. 종을 먼저 저장한 뒤 사탕을 고쳐 주세요.";
      return;
    }
    submits.forEach(button => { button.disabled = true; });
    try {
      const added = !pokemonDirty ? null : await jsonResponse(await fetch(entry ? `api/pokemon/${entry.id}` : "api/pokemon", {
        method: entry ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_revision: entry?.revision,
          note: get("note") || null,
          values: {
            species: get("species") || null,
            cp: get("cp") || null,
            max_hp: get("max_hp") || null,
            iv: ivValues.every(v => v === "") ? null : { attack: ivValues[0], defense: ivValues[1], stamina: ivValues[2] },
            fast_move: get("fast_move") || null,
            charged_moves: [get("charged_1"), get("charged_2")].filter(Boolean),
            shiny: form.elements.shiny.checked,
            lucky: form.elements.lucky.checked,
            background: form.elements.background.checked,
            shadow: form.elements.shadow.checked,
            max_state: form.elements.max_state.value || null,
            max_moves: readMaxMoves(form),
            mega_level: form.elements.mega_level.value || null,
            ...(form.elements.form ? { form: form.elements.form.value || null } : {}),
            ...(form.elements.mega_evolved ? { mega_evolved: form.elements.mega_evolved.checked } : {}),
            ...(entry?.mega?.kind_ids.length > 1 ? (kinds => ({ mega_evolved_kinds: kinds, mega_evolved: kinds.length > 0 }))(
              entry.mega.kind_ids.filter(kind => form.elements[`mega_kind_${kind}`]?.checked)) : {}),
            ...(form.elements.mega_move_off ? { mega_move_off: form.elements.mega_move_off.checked } : {}),
            nickname: get("nickname") || null,
          },
        }),
      }));
      if (candyChanged) {
        await jsonResponse(await fetch(`api/candies/${encodeURIComponent(family)}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(candy),
        }));
      }
      onDone(true, added, [entry?.species, get("species") || null]);
    } catch (error) {
      message.textContent = error.status === 409 ? `${error.message} 목록을 새로 불러옵니다.` : error.message;
      message.scrollIntoView({ block: "center", behavior: "smooth" });  // saved from the top bar: show why
      if (error.status === 409) setTimeout(() => load(), 1500);
    } finally {
      submits.forEach(button => { button.disabled = false; });
    }
  });
  return form;
}

// The box as a table: one row per Pokémon, sortable by column. Clicking a row opens its details
// (edit form, history, notes) in a row right below.
const COLUMNS = [
  ["species", "종·번호"], ["cp", "CP"], ["iv", "IV"], ["level", "레벨"], ["hp", "최대 HP"],
  ["fast", "노말어택"], ["charged", "스페셜어택"], ["candy", "사탕 / XL"], ["state", "상태"], ["nickname", "별명"], ["recent", "갱신"], [null, ""],
];

function ivPill(iv) {
  if (!iv) return element("span", { class: "muted" }, "-");
  const percent = ivPercent(iv);
  return element("span", {}, `${iv.attack}/${iv.defense}/${iv.stamina}`,
    element("span", { class: `iv-pill${percent === 100 ? " top" : percent >= 90 ? " high" : ""}` }, `${percent}%`));
}

function stateChips(entry) {
  const chips = [];
  if (entry.max_state) chips.push([formatMaxState(entry.max_state), "max"]);
  if (entry.shadow) chips.push(["그림자", "shadow"]);
  if (entry.mega) chips.push([megaChip(entry.mega), entry.mega.evolved ? "mega" : "plain",
    (entry.mega.forms ?? []).map(f => `${f.name} CP ${f.cp}`).join(" · ")]);
  if (entry.fusion?.length) chips.push([entry.fusion.some(f => f.type === "FUSE") ? "합체" : "모습 변화", "plain"]);
  return chips.length ? element("span", { class: "badges" }, ...chips.map(([text, kind, title]) =>
    element("span", { class: `badge state ${kind}`, title: title || null }, text)))
    : element("span", { class: "muted" }, "");
}

// 메가리자몽X  CP 2673 · 최대 HP 130 · 불꽃/드래곤 — the moves it fights with once mega evolved; 자속 when
// the mega's types boost the move (a move can gain or lose it: 드래곤클로 on 메가리자몽X but not Y).
function megaForm(form) {
  return element("div", { class: "mega-form" },
    element("p", {}, element("strong", {}, form.name), ` CP ${form.cp.toLocaleString()} · 최대 HP ${form.max_hp} · ${form.types.join("/")} `,
      element("span", { class: `badge state ${form.evolved ? "mega" : "plain"}` }, form.evolved ? "해 봄" : "안 해 봄")),
    form.moves.length ? element("p", { class: "muted" }, form.moves.map(m =>
      `${m.role === "메가진화 추가" ? "＋" : ""}${m.name}(${m.type ?? "?"}${m.power != null ? ` ${m.power}` : ""}${m.stab ? " · 자속" : ""})`).join("  ")) : null);
}

// 메가리자몽X from the preview when there is one, else the kind's generic name (메가진화 X).
function megaName(entry, kind, fallback) {
  return (entry.mega.forms ?? []).find(f => f.kind === kind)?.name ?? fallback;
}

// 메가 Lv.2 / 메가진화해 봄 / 메가 X 해 봄 / 메가 가능 (the species can, this one has not yet)
function megaChip(mega) {
  if (!mega.evolved) return "메가 가능";
  if (mega.level) return `메가 Lv.${mega.level}`;
  if (mega.kind_ids?.length > 1 && mega.evolved_kinds.length < mega.kind_ids.length)
    return `메가 ${mega.evolved_kinds.map(k => k.replace("MEGA_", "")).join("·")} 해 봄`;
  return "메가진화해 봄";
}

function moveName(move) {
  return move ? element("span", { title: move.reason ?? "" }, move.name, move.marker ? element("span", { class: "marker" }, move.marker) : null)
    : element("span", { class: "muted" }, "-");
}

// One Pokémon opens in a panel over the list (a sheet from the bottom on a phone) instead of a row
// squeezed between table rows. The panel shows everything the narrow phone list leaves out.
const dialog = document.querySelector("#entry-dialog");
let shownId = null;

function panelHead(title, sub) {
  const close = element("button", { type: "button", class: "secondary icon-button", "aria-label": "닫기" }, "✕");
  close.addEventListener("click", () => closePanel());
  return element("div", { class: "sheet-head" }, title, sub, close);
}

function openEntry(entry) {
  shownId = entry.id;
  dialog.replaceChildren(panelHead(
    element("span", { class: "name-cell" },
      avatar({ dex: entry.dex, form: entry.form, shiny: entry.shiny === true, types: entry.types, name: entry.species }, "md"),
      element("strong", {}, displayName(entry)), element("span", { class: "code-chip" }, entry.code ?? "-")),
    stateChips(entry)), entryPanel(entry));
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  history.replaceState(null, "", `#${entry.id}`);
  document.querySelectorAll("tr.entry.highlight").forEach(row => row.classList.remove("highlight"));
  drawUntil(entry.id);
  document.getElementById(entry.id)?.classList.add("highlight");
}

function openAdd() {
  shownId = null;
  dialog.replaceChildren(panelHead(element("strong", {}, "포켓몬 직접 추가"), null), editForm(null, async (saved, added) => {
    closePanel(true);
    if (saved && added) {
      const others = (added.numbered ?? []).filter(item => item.id !== added.id);
      status.textContent = (added.code ? `${added.species} ${added.code}번으로 추가했습니다.` : `${added.species}을(를) 번호 없이 추가했습니다.`) +
        (others.length ? ` 같은 종이 둘이 되어 ${others.map(item => `${item.species} ${item.code}번`).join(", ")}에도 번호가 붙었습니다. 게임 별명도 바꿔 주세요.` : "");
      await load({ species: [added.species] });
      const fresh = entries.find(entry => entry.id === added.id);
      if (fresh) openEntry(fresh);
    }
  }));
  if (!dialog.open) dialog.showModal();
  dialog.querySelector("input[name=species]")?.focus();
}

// Closing asks first when an edit has unsaved changes (Esc, ✕, a click outside the panel).
function closePanel(force = false) {
  const form = dialog.querySelector(".edit-form");
  if (!force && form?.isDirty?.() && !confirm("저장하지 않은 수정 내용이 있습니다. 버리고 닫을까요?")) return false;
  dialog.close();
  return true;
}
dialog.addEventListener("cancel", event => {
  event.preventDefault();
  closePanel();
});
dialog.addEventListener("click", event => { if (event.target === dialog) closePanel(); });
dialog.addEventListener("close", () => {
  shownId = null;
  dialog.replaceChildren();
  history.replaceState(null, "", location.pathname + location.search);
});

function fact(label, value) {
  return element("div", { class: "fact" }, element("span", {}, label), element("strong", {}, value));
}

function entryPanel(entry) {
  const history = element("ol", { class: "history", hidden: "" });
  const toggle = element("button", { type: "button", class: "secondary" }, "이력 보기");
  const remove = element("button", { type: "button", class: "danger" }, "박스에서 제거");
  const editButton = element("button", { type: "button" }, "수정");
  const editArea = element("div", {});
  const view = element("div", { class: "detail-view" });
  // While editing, the details and these buttons are hidden: the form shows the same values with its own
  // save and cancel (a second "수정" button above the form read like a save button but closed it).
  editButton.addEventListener("click", () => {
    view.hidden = true;
    editArea.replaceChildren(editForm(entry, async (saved, added, changedSpecies) => {
      editArea.replaceChildren();
      view.hidden = false;
      if (saved) await load({ species: changedSpecies });  // load() shows the saved values in this panel
    }));
    dialog.scrollTop = 0;
  });
  toggle.addEventListener("click", async () => {
    if (!history.hidden) {
      history.hidden = true;
      toggle.textContent = "이력 보기";
      return;
    }
    const detail = await jsonResponse(await fetch(`api/pokemon/${entry.id}`));
    history.replaceChildren(...detail.revisions.map(revisionItem));
    history.hidden = false;
    toggle.textContent = "이력 닫기";
  });
  remove.addEventListener("click", async () => {
    const name = `${displayName(entry)} ${entry.code ?? ""}`.trim();
    if (!confirm(`${name}을(를) 박스에서 제거할까요? 이력과 관리 번호는 남고, 번호는 다시 쓰지 않습니다.`)) return;
    try {
      await jsonResponse(await fetch(`api/pokemon/${entry.id}?revision=${entry.revision}`, { method: "DELETE" }));
      closePanel(true);
      await load({ species: [entry.species] });
    } catch (error) {
      status.textContent = error.message;
    }
  });
  const moves = entry.moves ?? {};
  const temp = entry.temp_observation;
  const codeForm = codeChanger(entry);
  const facts = element("div", { class: "facts" },
    fact("CP", String(entry.cp ?? "-")), fact("IV", entry.iv ? `${entry.iv.attack}/${entry.iv.defense}/${entry.iv.stamina} · ${ivPercent(entry.iv)}%` : "-"),
    fact("레벨", formatLevel(entry.level)), fact("최대 HP", String(entry.max_hp ?? "-")),
    fact("사탕 / XL", candyCell(entry)), fact("별명", entry.nickname || "-"));
  const notes = [
    hasCode(entry) || !entry.code ? null : element("p", {}, element("span", { class: "hint-chip" },
      `추천 별명 ${entry.species ?? ""}${entry.code}`), " 게임 별명을 이렇게 바꾸면 다음 스캔 때 자동으로 고릅니다."),
    element("div", { class: "moves" },
      moveLine("노말어택", moves.fast),
      ...(moves.charged ?? []).map((move, i, all) => moveLine(all.length > 1 ? `스페셜어택 ${i + 1}` : "스페셜어택", move))),
    entry.mega ? element("p", {}, element("span", { class: "muted" }, `${entry.mega.kinds.join("·")} `), megaChip(entry.mega),
      entry.mega.plus_moves.length ? element("span", { class: "muted" }, ` · 추가 기술 ${entry.mega.plus_moves.join("·")} ` +
        (entry.mega.plus_off ? "(안 씀)" : entry.mega.plus_confirmed ? "(화면에서 확인)" : "(쓸 수 있다고 가정)")) : null)
      : entry.mega_move ? element("p", {}, element("span", { class: "muted" }, "메가진화 추가 "), entry.mega_move.name) : null,
    ...(entry.mega?.forms ?? []).map(megaForm),
    entry.max_moves?.length ? element("p", {}, element("span", { class: "muted" }, "맥스기술 "),
      entry.max_moves.map(m => `${m.name} ${m.level ? `레벨 ${m.level}` : m.locked ? "잠김" : ""}`.trim()).join(", ")) : null,
    entry.cp_source === "calculated" ? element("p", { class: "muted" }, "CP·최대 HP는 메가진화 중 기록과 레벨로 계산한 기본 모습 값입니다.") : null,
    temp ? element("p", { class: "muted" }, `${temp.temp_name} 중 기록: CP ${temp.cp ?? "-"}, 최대 HP ${temp.max_hp ?? "-"}`) : null,
    element("p", { class: "muted" }, `처음 저장 ${new Date(entry.created_at).toLocaleString("ko-KR")} · 마지막 갱신 ${new Date(entry.updated_at).toLocaleString("ko-KR")}`),
  ];
  view.append(element("div", { class: "actions sheet-actions" }, editButton, toggle, remove), facts,
    element("div", { class: "detail-grid" }, ...notes.filter(Boolean)), codeForm, history);
  return element("div", { class: "entry-panel" }, view, editArea);
}

// Change the management number within the species; a number in use can be swapped after a confirm.
function codeChanger(entry) {
  const number = element("input", { name: "code", value: entry.code ?? "", inputmode: "numeric", maxlength: "3",
    "aria-label": "새 관리 번호", class: "code-input" });
  const button = element("button", { type: "submit", class: "secondary" }, "번호 바꾸기");
  const message = element("span", { class: "muted", role: "status" });
  const form = element("form", { class: "code-form" },
    element("span", { class: "max-edit-label" }, `${entry.species ?? ""} 관리 번호`), number, button, message);
  const send = swap => fetch(`api/pokemon/${entry.id}/code`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ number: Number(number.value), expected_revision: entry.revision, swap }),
  }).then(jsonResponse);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const wanted = Number(number.value);
    if (!Number.isInteger(wanted) || wanted < 1 || wanted > 999) {
      message.textContent = "1~999 사이 숫자로 입력하세요.";
      return;
    }
    button.disabled = true;
    try {
      let saved;
      let other = null;
      try {
        saved = await send(false);
      } catch (error) {
        if (!error.payload?.holder) throw error;
        other = error.payload.holder;
        const who = `${other.species ?? ""} ${other.code}번(CP ${other.cp ?? "-"}${other.nickname ? `, 별명 ${other.nickname}` : ""}${other.deleted ? ", 제거된 개체" : ""})`;
        if (!confirm(`${who}이(가) 이미 쓰고 있습니다. 두 개체의 번호를 서로 바꿀까요?`)) {
          message.textContent = "바꾸지 않았습니다.";
          return;
        }
        saved = await send(true);
      }
      const species = entry.species ?? "";
      alert(`${species} ${entry.code ?? "-"} → ${saved.code}번으로 바꿨습니다.\n게임 별명도 ${species}${saved.code}(으)로 바꿔 주세요.` +
        (other ? `\n맞바꾼 개체(지금 ${entry.code}번)의 별명은 ${species}${entry.code}(으)로 바꿔 주세요.` : ""));
      location.hash = entry.id;
      await load({ species: [entry.species] });
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return form;
}

function entryRows(entry) {
  const moves = entry.moves ?? {};
  const row = element("tr", { class: `entry${entry.id === shownId ? " highlight" : ""}`, id: entry.id, tabindex: "0",
    "aria-haspopup": "dialog" },
    element("td", { class: "sticky-col c-name" }, element("span", { class: "name-cell" },
      avatar({ dex: entry.dex, form: entry.form, shiny: entry.shiny === true, types: entry.types, name: entry.species }, "sm"),
      element("span", { class: "name" }, displayName(entry)),
      element("span", { class: "code-chip" }, entry.code ? `${entry.code}` : "-"))),
    element("td", { class: "num c-cp" }, String(entry.cp ?? "-")),
    element("td", { class: "num c-iv" }, ivPill(entry.iv)),
    element("td", { class: "num c-level" }, formatLevel(entry.level)),
    element("td", { class: "num c-hp" }, String(entry.max_hp ?? "-")),
    element("td", { class: "c-fast" }, moveName(moves.fast)),
    element("td", { class: "c-charged" }, ...(moves.charged?.length ? moves.charged.flatMap((move, i) => [i ? ", " : null, moveName(move)]).filter(Boolean)
      : [element("span", { class: "muted" }, "-")])),
    element("td", { class: "num c-candy", title: entry.candy_family ? `${entry.candy_family}의 사탕` : "" }, candyCell(entry)),
    element("td", { class: "c-state" }, stateChips(entry)),
    element("td", { class: "c-nick" }, entry.nickname ?? "", hasCode(entry) || !entry.code ? null
      : element("span", { class: "muted", title: "추천 별명" }, ` → ${entry.species ?? ""}${entry.code}`)),
    element("td", { class: "muted c-recent" }, new Date(entry.updated_at).toLocaleDateString("ko-KR", { month: "numeric", day: "numeric" })),
    element("td", { class: "c-open" }, element("span", { class: "muted" }, "›")));
  row.addEventListener("click", () => openEntry(entry));
  row.addEventListener("keydown", event => { if (event.key === "Enter") openEntry(entry); });
  return [row];
}

function candyCell(entry) {
  const found = candies[entry.candy_family];
  if (!found || (found.candy == null && found.xl == null)) return element("span", { class: "muted" }, "-");
  return `${found.candy ?? "-"} / ${found.xl ?? "-"}`;
}

function tableHead() {
  return element("thead", {}, element("tr", {}, ...COLUMNS.map(([key, label], i) => {
    if (!key || !SORTS[key]) return element("th", { scope: "col", class: i === 0 ? "sticky-col" : null }, label);
    const active = sort.value === key;
    const th = element("th", { scope: "col", class: i === 0 ? "sticky-col" : null,
      "aria-sort": active ? (key === "species" ? "ascending" : "descending") : null },
      element("button", { type: "button" }, label));
    th.querySelector("button").addEventListener("click", () => {
      sort.value = key;
      sort.dispatchEvent(new Event("change"));
    });
    return th;
  })));
}

// A management code as a number: "01", "1", "001" and the earlier "PK1" are all number 1.
function codeNumber(value) {
  const match = String(value ?? "").trim().match(/^(?:PK)?\s?0*([1-9]\d{0,3})$/i);
  return match ? Number(match[1]) : null;
}

// The nickname already carries this entry's number: 망나뇽01 (or the earlier 망나뇽PK1).
function hasCode(entry) {
  const number = codeNumber(entry.code);
  const nickname = (entry.nickname ?? "").replace(/\s+/g, "").replace(/^R(?=[가-힣])/, "");
  // Only what follows the species name counts, so 폴리곤2 alone is not number 2.
  const rest = entry.species && nickname.startsWith(entry.species) ? nickname.slice(entry.species.length) : null;
  const tail = (rest ?? "").match(/^(?:PK)?0*([1-9]\d{0,3})$/i) ?? nickname.match(/PK0*([1-9]\d{0,3})$/i);
  return Boolean(number) && Boolean(tail) && Number(tail[1]) === number;
}

// Every word must match the species, the number (02 = 2) or the nickname: "마기라스 02".
function matches(entry, word) {
  const number = codeNumber(word);
  return searchMatch(entry.species, word) || (number !== null && codeNumber(entry.code) === number)
    || searchMatch(entry.nickname, word);
}

function ivPercent(iv) {
  return Math.round(((iv.attack + iv.defense + iv.stamina) / 45) * 100);
}

const levelValue = entry => entry.level?.value ?? entry.level?.candidates?.[0] ?? -1;
const SORTS = {
  recent: (a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""),
  cp: (a, b) => (b.cp ?? -1) - (a.cp ?? -1),
  iv: (a, b) => (b.iv ? ivPercent(b.iv) : -1) - (a.iv ? ivPercent(a.iv) : -1) || (b.cp ?? -1) - (a.cp ?? -1),
  level: (a, b) => levelValue(b) - levelValue(a) || (b.cp ?? -1) - (a.cp ?? -1),
  hp: (a, b) => (b.max_hp ?? -1) - (a.max_hp ?? -1),
  candy: (a, b) => (candies[b.candy_family]?.candy ?? -1) - (candies[a.candy_family]?.candy ?? -1),
  species: (a, b) => (a.species ?? "").localeCompare(b.species ?? "", "ko") || (a.code ?? "").localeCompare(b.code ?? "", "ko", { numeric: true }),
};

// Quick filters: every chip that is on must match (다이맥스 + IV 90% 이상 = both).
const FILTERS = [
  ["max", "다이맥스", entry => Boolean(entry.max_state)],
  ["shadow", "그림자", entry => entry.shadow === true],
  ["mega", "메가 가능", entry => Boolean(entry.mega)],
  ["mega_evolved", "메가진화해 봄", entry => entry.mega?.evolved === true],
  ["shiny", "이로치", entry => entry.shiny === true],
  ["lucky", "반짝반짝", entry => entry.lucky === true],
  ["perfect", "IV 100%", entry => Boolean(entry.iv) && ivPercent(entry.iv) === 100],
  ["high", "IV 90% 이상", entry => Boolean(entry.iv) && ivPercent(entry.iv) >= 90],
  ["unsure", "레벨 미확정", entry => entry.level?.value == null],
  ["nocode", "별명에 번호 없음", entry => Boolean(entry.code) && !hasCode(entry)],
];
const activeFilters = new Set();

function renderFilters() {
  const holder = document.querySelector("#filters");
  holder.replaceChildren(...FILTERS.map(([key, label, test]) => {
    const count = entries.filter(test).length;
    const chip = element("button", { type: "button", class: "filter-chip", "aria-pressed": String(activeFilters.has(key)) },
      `${label} ${count}`);
    chip.addEventListener("click", () => {
      if (activeFilters.has(key)) activeFilters.delete(key);
      else activeFilters.add(key);
      render();
    });
    return chip;
  }));
}

// Search, filters and sorting work on the whole box; only the rows are drawn in steps (2026-12-09: drawing all
// 900+ rows took 0.4-0.5 s on a PC for the 10-20 a screen shows). More rows are added before the list's end
// comes into view, and a row opened from a link is drawn first.
const FIRST_ROWS = 60;
const MORE_ROWS = 120;
let shown = [];
let drawn = 0;
let tbody = null;
const moreRows = new IntersectionObserver(found => {
  if (!found.some(item => item.isIntersecting)) return;
  drawRows(drawn + MORE_ROWS);
  moreRows.unobserve(rowsEnd);  // observing again reports at once if the marker is still near the screen
  if (rowsEnd.isConnected) moreRows.observe(rowsEnd);
}, { rootMargin: "1200px 0px" });
const rowsEnd = element("tr", { class: "rows-end", "aria-hidden": "true" }, element("td", { colspan: "99" }));

function drawRows(upTo) {
  if (!tbody || drawn >= shown.length) return;
  const end = Math.min(upTo, shown.length);
  tbody.append(...shown.slice(drawn, end).flatMap(entryRows));
  drawn = end;
  if (drawn < shown.length) tbody.append(rowsEnd);  // keep the marker last
  else rowsEnd.remove();
}

function drawUntil(id) {
  const index = shown.findIndex(entry => entry.id === id);
  if (index >= drawn) drawRows(index + 1);
}

function render() {
  renderFilters();
  const words = search.value.trim().split(/\s+/).filter(Boolean);
  const tests = FILTERS.filter(([key]) => activeFilters.has(key)).map(([, , test]) => test);
  shown = entries.filter(entry => words.every(word => matches(entry, word)) && tests.every(test => test(entry)))
    .sort(SORTS[sort.value] ?? SORTS.recent);
  status.textContent = entries.length
    ? `${entries.length}개체 중 ${shown.length}개체를 보여줍니다.`
    : "아직 저장한 개체가 없습니다. 스캔 화면의 판독 카드에서 저장하세요.";
  // A redraw after a save keeps as many rows as were drawn, so the list does not jump while scrolled down.
  const keep = Math.max(FIRST_ROWS, drawn);
  drawn = 0;
  tbody = shown.length ? element("tbody", {}) : null;
  list.replaceChildren(...(tbody ? [element("table", { class: "box-table" }, tableHead(), tbody)] : []));
  drawRows(keep);
  moreRows.disconnect();
  moreRows.observe(rowsEnd);
}

spriteDownloader(document.querySelector("#sprite-tools"));

// load() fetches the whole box; load({ species: [...] }) only those species (a save changes one entry and
// maybe the numbers of its species), load({ species: [] }) only the candies and items.
async function load({ species = null } = {}) {
  const names = species ? [...new Set(species)] : null;
  if (names && names.some(name => !name)) return load();  // an entry without a species: fetch everything
  const [parts, resources] = await Promise.all([
    names ? Promise.all(names.map(name => fetch(`api/pokemon?species=${encodeURIComponent(name)}`).then(jsonResponse)))
      : fetch("api/pokemon").then(jsonResponse).then(pokemon => [pokemon]),
    fetch("api/candies").then(jsonResponse)]);
  const fresh = parts.flatMap(part => part.pokemon);
  if (!names) {
    entries = fresh;
  } else {
    // Entries keep their place; one that changed species or was removed drops out, a new one is added.
    const byId = new Map(fresh.map(entry => [entry.id, entry]));
    const changed = new Set(names);
    entries = entries.flatMap(entry => {
      if (byId.has(entry.id)) {
        const found = byId.get(entry.id);
        byId.delete(entry.id);
        return [found];
      }
      return changed.has(entry.species) ? [] : [entry];
    }).concat([...byId.values()]);
  }
  candies = resources.candies;
  showCandies(resources);
  showItems(resources);
  render();
  // The open panel shows the fresh values (after a save or a number change), or closes when removed.
  // A link with #id (from other pages) opens that Pokémon.
  const id = shownId ?? (dialog.open ? null : location.hash.slice(1));
  const opened = id ? entries.find(entry => entry.id === id) : null;
  if (opened && !dialog.querySelector(".edit-form")) {
    openEntry(opened);
    document.getElementById(id)?.scrollIntoView({ block: "center" });
  } else if (shownId && !opened) {
    closePanel(true);
  }
}

// Account items that power up or improve a Pokémon (stardust, rare candy, TMs, ...), typed in by hand.
// A field the user is typing in keeps its text when the page reloads after another save.
const itemsForm = document.querySelector("#items-form");
const itemsStatus = document.querySelector("#items-status");

function showItems(resources) {
  const names = resources.item_names || {};
  const items = resources.items || {};
  const recorded = Object.keys(names).filter(key => items[key]);
  const summary = recorded.length
    ? recorded.slice(0, 4).map(key => `${names[key]} ${items[key].value.toLocaleString()}`).join(" · ") +
      (recorded.length > 4 ? " …" : "")
    : "아직 기록 없음";
  document.querySelector("#items-panel .summary-meta").textContent = `지금: ${summary}`;
  document.querySelector("[data-meta=items]").textContent = recorded.length
    ? (items.stardust ? `별의모래 ${items.stardust.value.toLocaleString()}` : `${recorded.length}개`) : "";
  const fields = itemsForm.querySelector(".fields");
  const focused = document.activeElement?.closest?.("#items-form") ? document.activeElement.name : null;
  fields.replaceChildren(...Object.entries(names).map(([key, name]) => {
    const old = focused === key ? fields.querySelector(`input[name=${key}]`)?.value : null;
    const saved = items[key] ? String(items[key].value) : "";
    const input = element("input", { name: key, inputmode: "numeric", autocomplete: "off", "aria-label": name,
      "data-saved": saved, value: old ?? saved });
    const when = items[key] ? new Date(items[key].updated_at).toLocaleDateString("ko-KR") : "기록 없음";
    return element("label", { class: "field", title: `기록일: ${when}` }, element("span", {}, name), input);
  }));
}

itemsForm.addEventListener("submit", async event => {
  event.preventDefault();
  const button = itemsForm.querySelector("button");
  // Only the changed fields are sent, so an untouched value keeps its recorded date.
  const values = Object.fromEntries([...itemsForm.querySelectorAll("input")]
    .filter(input => input.value.trim().replace(/,/g, "") !== input.dataset.saved)
    .map(input => [input.name, input.value.trim()]));
  if (!Object.keys(values).length) {
    itemsStatus.textContent = "바뀐 값이 없습니다.";
    return;
  }
  button.disabled = true;
  itemsStatus.textContent = "저장하고 있습니다.";
  try {
    await jsonResponse(await fetch("api/items", {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(values),
    }));
    itemsStatus.textContent = `저장했습니다 (${new Date().toLocaleTimeString("ko-KR")}).`;
    await load({ species: [] });
  } catch (error) {
    itemsStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

// Candy per family and the account's stardust, editable by hand.
function showCandies(resources) {
  const panel = document.querySelector("#candy-panel");
  const families = Object.entries(resources.candies);
  panel.querySelector(".summary-meta").textContent = `기록한 계열 ${families.length}개.`;
  document.querySelector("[data-meta=candy]").textContent = `${families.length}계열`;
  const body = panel.querySelector("tbody");
  body.replaceChildren(...families.map(([family, values]) => {
    const input = (name, value) => element("input", { name, value: value ?? "", inputmode: "numeric", class: "candy-input",
      "aria-label": `${family} ${name}` });
    const save = element("button", { type: "button", class: "secondary" }, "저장");
    const row = element("tr", {},
      element("th", { scope: "row" }, family),
      element("td", {}, input("candy", values.candy)),
      element("td", {}, input("xl", values.xl)),
      element("td", {}, input("energy", values.energy), values.energy_kind ? ` ${values.energy_kind}` : ""),
      element("td", { class: "muted" }, new Date(values.updated_at).toLocaleDateString("ko-KR")),
      element("td", {}, save));
    save.addEventListener("click", async () => {
      const get = name => row.querySelector(`input[name=${name}]`).value.trim();
      save.disabled = true;
      try {
        await jsonResponse(await fetch(`api/candies/${encodeURIComponent(family)}`, {
          method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ candy: get("candy"), xl: get("xl"), energy: get("energy"), energy_kind: values.energy_kind }),
        }));
        await load({ species: [] });
      } catch (error) {
        candyStatus.textContent = error.message;
      } finally {
        save.disabled = false;
      }
    });
    return row;
  }));
  filterCandies();
}

// Find a family by its name or by any species of it in the box (마기라스 finds 애버라스).
const candySearch = document.querySelector("#candy-search");
const candyStatus = element("p", { class: "muted", role: "status" });
candySearch.closest("label").after(candyStatus);

function filterCandies() {
  const word = candySearch.value.trim();
  const families = new Set(word ? entries.filter(entry => (entry.species ?? "").includes(word))
    .map(entry => entry.candy_family) : []);
  let shown = 0;
  document.querySelectorAll("#candy-panel tbody tr").forEach(row => {
    const family = row.querySelector("th").textContent;
    row.hidden = Boolean(word) && !family.includes(word) && !families.has(family);
    shown += !row.hidden;
  });
  candyStatus.textContent = word ? `${shown}계열` : "";
}
candySearch.addEventListener("input", filterCandies);

// 도구: the round button opens a menu; a choice opens that tool in its own panel.
const fab = document.querySelector("#tools-fab");
const toolsMenu = document.querySelector("#tools-menu");
const toolsDialog = document.querySelector("#tools-dialog");
const TOOL_TITLES = { candy: "사탕·에너지", items: "강화 아이템", files: "내보내기·포켓몬 이미지", backup: "백업과 복원" };

function showMenu(open) {
  toolsMenu.hidden = !open;
  fab.setAttribute("aria-expanded", String(open));
  if (open) toolsMenu.querySelector("button")?.focus();
}

function openTool(name) {
  showMenu(false);
  if (name === "add") return openAdd();
  if (dialog.open && !closePanel()) return;
  document.querySelector("#tools-title").textContent = TOOL_TITLES[name];
  toolsDialog.querySelectorAll(".tool").forEach(section => { section.hidden = section.dataset.tool !== name; });
  toolsDialog.showModal();
  toolsDialog.scrollTop = 0;
  if (name === "candy") candySearch.focus();
}

fab.addEventListener("click", () => showMenu(toolsMenu.hidden));
toolsMenu.addEventListener("click", event => {
  const item = event.target.closest("[data-tool]");
  if (item) openTool(item.dataset.tool);
});
toolsMenu.addEventListener("keydown", event => {
  const items = [...toolsMenu.querySelectorAll("button")];
  const at = items.indexOf(document.activeElement);
  if (event.key === "Escape") { showMenu(false); fab.focus(); }
  if (event.key === "ArrowDown") { event.preventDefault(); items[(at + 1) % items.length].focus(); }
  if (event.key === "ArrowUp") { event.preventDefault(); items[(at - 1 + items.length) % items.length].focus(); }
});
document.addEventListener("click", event => {
  if (!toolsMenu.hidden && !event.target.closest(".fab-wrap")) showMenu(false);
});
document.querySelector("#tools-close").addEventListener("click", () => toolsDialog.close());
toolsDialog.addEventListener("click", event => { if (event.target === toolsDialog) toolsDialog.close(); });

// Add a Pokémon by hand (without a scan), in the same panel.
document.querySelector("#add-button").addEventListener("click", openAdd);

// Backups
const backupList = document.querySelector("#backup-list");
const backupStatus = document.querySelector("#backup-status");
const restoreInput = document.querySelector("#restore-file");
const restorePreview = document.querySelector("#restore-preview");

function summaryText(summary) {
  const box = summary.box;
  return `${new Date(summary.created_at).toLocaleString("ko-KR")}에 만든 백업 · 박스 ${box.pokemon}개체` +
    (box.removed ? `(제거 ${box.removed})` : "") + ` · 이력 ${box.revisions}개` +
    (summary.with_scans ? ` · 스캔 ${summary.scans}개${summary.with_videos ? "(원본 영상 포함)" : ""}` : "");
}

async function loadBackups() {
  const { backups } = await jsonResponse(await fetch("api/backups"));
  backupList.replaceChildren(...backups.slice(0, 10).map(item => element("li", {},
    element("a", { href: `api/backups/${encodeURIComponent(item.name)}`, download: item.name }, item.name),
    ` · ${formatBytes(item.bytes)}${item.kind === "restore_safety" ? " · 복원 전 자동 백업" : ""}`)));
  if (!backups.length) backupList.replaceChildren(element("li", { class: "muted" }, "아직 만든 백업이 없습니다."));
}

document.querySelector("#backup-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.target;
  const button = form.querySelector("button");
  button.disabled = true;
  backupStatus.textContent = "백업을 만들고 있습니다.";
  try {
    const result = await jsonResponse(await fetch("api/backups", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ with_scans: form.elements.with_scans.checked, with_videos: form.elements.with_videos.checked }),
    }));
    backupStatus.replaceChildren(`백업을 만들었습니다 (박스 ${result.box.pokemon}개체, ${formatBytes(result.bytes)}). `,
      element("a", { href: `api/backups/${encodeURIComponent(result.name)}`, download: result.name }, "내려받기"));
    await loadBackups();
  } catch (error) {
    backupStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

restoreInput.addEventListener("change", async () => {
  const file = restoreInput.files[0];
  restorePreview.replaceChildren();
  if (!file) return;
  restorePreview.textContent = "백업 파일을 검사하고 있습니다.";
  try {
    const { token, summary } = await jsonResponse(await fetch("api/backups/preview", {
      method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
    }));
    const confirmButton = element("button", { type: "button", class: "danger" }, "이 백업으로 복원");
    restorePreview.replaceChildren(
      element("p", {}, `검사 통과: ${summaryText(summary)}`),
      element("p", { class: "muted" }, "복원하면 현재 박스를 이 백업으로 바꿉니다. 현재 박스는 먼저 자동으로 백업합니다. 스캔은 없는 것만 추가합니다."),
      confirmButton);
    confirmButton.addEventListener("click", async () => {
      confirmButton.disabled = true;
      try {
        const result = await jsonResponse(await fetch("api/backups/restore", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
        }));
        restorePreview.replaceChildren(element("p", {},
          `복원했습니다. 복원 전 박스는 ${result.safety_backup}로 저장했습니다. 추가한 스캔 ${result.scans_added}개.`));
        restoreInput.value = "";
        await Promise.all([load(), loadBackups()]);
      } catch (error) {
        restorePreview.textContent = error.message;
      }
    });
  } catch (error) {
    restorePreview.textContent = `사용할 수 없는 백업입니다: ${error.message}`;
  }
});

loadBackups().catch(error => { backupStatus.textContent = error.message; });
search.addEventListener("input", render);
try { sort.value = localStorage.getItem("boxscan-box-sort") || "recent"; } catch { /* storage blocked */ }
sort.addEventListener("change", () => {
  try { localStorage.setItem("boxscan-box-sort", sort.value); } catch { /* storage blocked */ }
  render();
});
load().catch(error => { status.textContent = error.message; });
