const list = document.querySelector("#pokemon");
const status = document.querySelector("#status");
const search = document.querySelector("#search");
const sort = document.querySelector("#sort");
const CHANGES = { created: "새로 저장", updated: "갱신", deleted: "박스에서 제거" };
let entries = [];
let candies = {};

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
      tell(message, "바뀐 값이 없습니다.");
      return;
    }
    if (candyChanged && pokemonDirty && get("species") !== (entry.species ?? "")) {
      tell(message, "종을 바꾸면 사탕 계열도 바뀝니다. 종을 먼저 저장한 뒤 사탕을 고쳐 주세요.");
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
      tell(message, error.status === 409 ? `${error.message} 목록을 새로 불러옵니다.` : error.message);
      if (error.status === 409) setTimeout(() => load(), 1500);
    } finally {
      submits.forEach(button => { button.disabled = false; });
    }
  });
  return form;
}

// The columns of the table: [sort key, heading, numbers at the right].
const COLUMNS = [
  ["species", "포켓몬"], ["cp", "CP", true], [null, "공/방/HP", true], ["iv", "IV", true], ["level", "Lv", true], ["hp", "HP", true],
  [null, "노말어택"], [null, "스페셜어택"], ["candy", "사탕/XL", true], ["recent", "갱신", true],
];
const wide = matchMedia("(min-width: 900px)");  // the box as a table, else a list
const roomy = matchMedia("(min-width: 1240px)");  // and the chosen Pokémon beside it, else in a sheet

const ivClass = iv => (percent => percent === 100 ? "iv-full" : percent >= 90 ? "iv-high" : "")(iv ? ivPercent(iv) : 0);
const ivText = iv => iv ? `${iv.attack}/${iv.defense}/${iv.stamina}` : "–";
const percentText = iv => iv ? `${ivPercent(iv)}%` : "–";
const fullName = entry => `${entry.species ?? "종 미확인"}${entry.form_name ? ` (${entry.form_name})` : ""}`;
// "31?" when the values fit more than one level; the details name them.
const shortLevel = level => level?.value != null ? String(level.value) : level?.candidates?.length ? `${level.candidates[0]}?` : "–";

// What a Pokémon is, in words: 이로치, 그림자, 메가 2, 다이맥스, 반짝, 배경. The details also say what it could be.
function tags(entry, all = false) {
  const names = [entry.shiny === true && "이로치", entry.shadow === true && "그림자",
    entry.mega && (entry.mega.evolved || all) && megaChip(entry.mega).replace("Lv.", ""),
    entry.max_state && formatMaxState(entry.max_state), entry.lucky === true && "반짝", entry.background === true && "배경",
    all && entry.fusion?.length && (entry.fusion.some(f => f.type === "FUSE") ? "합체" : "모습 변화")].filter(Boolean);
  return names.map(name => element("span", { class: "tag" }, name));
}

// 메가리자몽X  CP 2673 · HP 130 · 불꽃 드래곤 — the moves it fights with once mega evolved; 자속 when the mega's
// types boost the move (a move can gain or lose it: 드래곤클로 on 메가리자몽X but not Y).
function megaForm(form) {
  return fact(form.name, `CP ${form.cp.toLocaleString()} · HP ${form.max_hp} · ${form.evolved ? "해 봄" : "안 해 봄"}`,
    element("small", {}, typeChips(form.types)),
    form.moves.length ? element("small", {}, form.moves.map(m =>
      `${m.role === "메가진화 추가" ? "＋" : ""}${m.name}(${m.type ?? "?"}${m.power != null ? ` ${m.power}` : ""}${m.stab ? " · 자속" : ""})`).join(" ")) : null);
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

const fastText = entry => entry.moves?.fast ? formatMove(entry.moves.fast) : "–";
const chargedText = entry => (entry.moves?.charged ?? []).map(formatMove).join(", ") || "–";

// The chosen Pokémon: beside the table when the screen has room, else in a sheet over the list. Editing and
// adding always open the sheet.
const dialog = document.querySelector("#entry-dialog");
const side = document.querySelector("#entry-side");
let shownId = null;  // the Pokémon the user opened
let sideEntry = null;  // the one drawn beside the table (the first of the list until one is opened)

function panelHead(title) {
  const close = element("button", { type: "button", class: "secondary icon-button", "aria-label": "닫기" }, "✕");
  close.addEventListener("click", () => closePanel());
  return element("div", { class: "sheet-head" }, title, close);
}

function markRow(id) {
  list.querySelectorAll("[aria-current]").forEach(row => row.removeAttribute("aria-current"));
  if (id) document.getElementById(id)?.setAttribute("aria-current", "true");
}

function fillSide(entry) {
  if (entry !== sideEntry) {
    side.replaceChildren(...(entry ? [entryPanel(entry)] : []));
    side.scrollTop = 0;
  }
  sideEntry = entry;
  side.hidden = !entry;
  markRow(entry?.id);
}

function openEntry(entry) {
  shownId = entry.id;
  history.replaceState(null, "", `#${entry.id}`);
  drawUntil(entry.id);
  if (roomy.matches) {
    fillSide(entry);
    return;
  }
  dialog.replaceChildren(entryPanel(entry));
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  markRow(entry.id);
}

function openEdit(entry) {
  dialog.replaceChildren(panelHead(element("strong", {}, "포켓몬 수정")), editForm(entry, async (saved, added, changedSpecies) => {
    if (roomy.matches) closePanel(true);
    else openEntry(entry);  // back to the details; load() puts the saved values in
    if (saved) await load({ species: changedSpecies });
  }));
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}

function openAdd() {
  dialog.replaceChildren(panelHead(element("strong", {}, "포켓몬 직접 추가")), editForm(null, async (saved, added) => {
    closePanel(true);
    if (saved && added) {
      const others = (added.numbered ?? []).filter(item => item.id !== added.id);
      status.textContent = (added.code ? `${added.species} ${added.code}번으로 추가했습니다.` : `${added.species}을(를) 번호 없이 추가했습니다.`) +
        (others.length ? ` 같은 종이 둘이 되어 ${others.map(item => `${item.species} ${item.code}번`).join(", ")}에도 번호가 붙었습니다. 게임 별명도 바꿔 주세요.` : "");
      shownId = null;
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
dialog.addEventListener("click", event => { if (pressedBeside(dialog, event)) closePanel(); });
dialog.addEventListener("close", () => {
  dialog.replaceChildren();
  if (roomy.matches) return;  // the side panel keeps the chosen one
  shownId = null;
  markRow(null);
  history.replaceState(null, "", location.pathname + location.search);
});

function fact(label, ...value) {
  return [element("dt", {}, label), element("dd", {}, ...value)];
}

function moveFact(label, move) {
  return fact(label, move ? formatMove(move) : "–", move?.marker && move.reason ? element("small", {}, `* ${move.reason}`) : null);
}

// Every individual of the same species and form, the best IV first: who to raise is a choice between these.
function sameSpecies(entry) {
  const found = entries.filter(other => other.species === entry.species && (other.form ?? null) === (entry.form ?? null)).sort(SORTS.iv);
  if (found.length < 2) return [];
  const rows = found.map(other => {
    const marks = tags(other).map(tag => tag.textContent).join("·");
    const row = element("tr", { "aria-current": other.id === entry.id ? "true" : null },
      element("td", {}, element("button", { type: "button" }, other.code ?? "–", marks ? element("span", { class: "muted" }, ` ${marks}`) : null)),
      element("td", { class: "right" }, ivText(other.iv)), element("td", { class: `right ${ivClass(other.iv)}` }, percentText(other.iv)),
      element("td", { class: "right" }, String(other.cp ?? "–")), element("td", { class: "right" }, shortLevel(other.level)));
    row.addEventListener("click", () => openEntry(other));
    return row;
  });
  return [element("h3", {}, `같은 종 ${found.length}마리`), element("table", { class: "same-species" },
    element("thead", {}, element("tr", {}, ...["번호", "IV", "", "CP", "Lv"].map((label, i) => element("th", { class: i ? "right" : "" }, label)))),
    element("tbody", {}, ...rows))];
}

function entryPanel(entry) {
  const history = element("ol", { class: "history", hidden: "" });
  const toggle = element("button", { type: "button", class: "secondary" }, "이력 보기");
  const remove = element("button", { type: "button", class: "danger" }, "박스에서 제거");
  const editButton = element("button", { type: "button" }, "수정");
  const message = element("div", { class: "save-message", role: "status" });  // the page's own is behind this panel
  const close = element("button", { type: "button", class: "secondary icon-button", "aria-label": "닫기" }, "✕");
  close.addEventListener("click", () => closePanel());
  editButton.addEventListener("click", () => openEdit(entry));
  toggle.addEventListener("click", async () => {
    if (!history.hidden) {
      history.hidden = true;
      toggle.textContent = "이력 보기";
      return;
    }
    tell(message, "");
    try {
      const detail = await jsonResponse(await fetch(`api/pokemon/${entry.id}`));
      history.replaceChildren(...detail.revisions.map(revisionItem));
      history.hidden = false;
      toggle.textContent = "이력 닫기";
      history.scrollIntoView({ block: "nearest" });
    } catch (error) {
      tell(message, error.message);
    }
  });
  remove.addEventListener("click", async () => {
    const name = `${displayName(entry)} ${entry.code ?? ""}`.trim();
    if (!confirm(`${name}을(를) 박스에서 제거할까요? 이력과 관리 번호는 남고, 번호는 다시 쓰지 않습니다.`)) return;
    try {
      await jsonResponse(await fetch(`api/pokemon/${entry.id}?revision=${entry.revision}`, { method: "DELETE" }));
      closePanel(true);
      await load({ species: [entry.species] });
      status.textContent = `${name}을(를) 박스에서 제거했습니다.`;
    } catch (error) {
      tell(message.isConnected ? message : status, error.message);  // removed, but the list did not load: the panel is gone
    }
  });
  const moves = entry.moves ?? {};
  const mega = entry.mega;
  const temp = entry.temp_observation;
  const when = text => new Date(text).toLocaleString("ko-KR", { year: "2-digit", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const facts = [
    fact("IV", element("b", { class: ivClass(entry.iv) }, percentText(entry.iv))),
    fact("레벨", formatLevel(entry.level)),
    fact("최대 HP", String(entry.max_hp ?? "–")),
    moveFact("노말어택", moves.fast),
    ...(moves.charged?.length ? moves.charged.map((move, i, all) => moveFact(all.length > 1 ? `스페셜 ${i + 1}` : "스페셜어택", move))
      : [fact("스페셜어택", "–")]),
    fact("사탕/XL", candyText(entry), entry.candy_family && entry.candy_family !== entry.species ? element("small", {}, `${entry.candy_family}의 사탕`) : null),
    mega ? fact(mega.kinds.join("·"), megaChip(mega), mega.plus_moves.length ? element("small", {}, `추가 기술 ${mega.plus_moves.join("·")} ` +
      (mega.plus_off ? "(안 씀)" : mega.plus_confirmed ? "(화면에서 확인)" : "(쓸 수 있다고 가정)")) : null)
      : entry.mega_move ? fact("메가 추가", entry.mega_move.name) : [],
    ...(mega?.forms ?? []).map(megaForm),
    entry.max_moves?.length ? fact("맥스기술",
      entry.max_moves.map(m => `${m.name} ${m.level ? `레벨 ${m.level}` : m.locked ? "잠김" : ""}`.trim()).join(", ")) : [],
    fact("별명", entry.nickname || "–", hasCode(entry) || !entry.code ? null
      : element("small", {}, `추천 별명 ${entry.species ?? ""}${entry.code} — 게임에서 이렇게 바꾸면 다음 스캔 때 자동으로 고릅니다`)),
    fact("갱신", when(entry.updated_at), element("small", {}, `처음 저장 ${when(entry.created_at)}`)),
    entry.cp_source === "calculated" ? fact("참고", "CP·최대 HP는 메가진화 중 기록과 레벨로 계산한 기본 모습 값입니다.") : [],
    temp ? fact("메가 중 기록", `${temp.temp_name} CP ${temp.cp ?? "–"}, 최대 HP ${temp.max_hp ?? "–"}`) : [],
  ];
  const ivs = entry.iv ? element("div", { class: "entry-ivs" }, ...[["공격", entry.iv.attack], ["방어", entry.iv.defense], ["HP", entry.iv.stamina]]
    .flatMap(([label, value]) => [element("span", { class: "muted" }, label),
      element("span", { class: `bar${value === 15 ? " full" : ""}`, style: `--fill:${(value / 15) * 100}%`, role: "img", "aria-label": `${value}/15` }), element("b", {}, String(value))])) : null;
  return element("div", { class: "entry-panel" },
    element("div", { class: "entry-head" },
      avatar({ dex: entry.dex, form: entry.form, shiny: entry.shiny === true, types: entry.types, name: entry.species }, "lg"),
      element("div", {}, element("h2", {}, fullName(entry), entry.code ? element("span", {}, ` ${entry.code}`) : null),
        element("p", { class: "cp" }, element("small", {}, "CP "), entry.cp?.toLocaleString() ?? "–"),
        typeChips(entry.types), element("div", { class: "tags" }, ...tags(entry, true))), close),
    element("div", { class: "entry-actions" }, editButton, toggle, remove), message,
    ivs, element("dl", { class: "facts" }, ...facts.flat()), ...sameSpecies(entry), codeChanger(entry), history);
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

// One Pokémon as three short lines on a phone.
function listRow(entry) {
  const button = element("button", { type: "button" }, rowAvatar(entry),
    element("span", {}, element("span", { class: "title" }, element("b", {}, fullName(entry)),
      entry.code ? element("span", { class: "muted" }, entry.code) : null, ...tags(entry)),
      element("small", { class: "moves-line" }, `${fastText(entry)} / ${chargedText(entry)}`),
      element("small", {}, `Lv ${shortLevel(entry.level)} · HP ${entry.max_hp ?? "–"} · 사탕 ${candyText(entry)}`)),
    element("span", { class: "right" }, element("span", { class: "cp" }, element("small", {}, "CP "), String(entry.cp ?? "–")),
      element("small", {}, ivText(entry.iv)), element("span", { class: `percent ${ivClass(entry.iv)}` }, percentText(entry.iv))));
  button.addEventListener("click", () => openEntry(entry));
  return element("li", { id: entry.id }, button);
}

// And as a table row on wide screens: the whole row opens it, the name is the button for the keyboard.
function tableRow(entry) {
  const right = (text, extra = "") => element("td", { class: `right ${extra}` }, text);
  const move = text => element("td", { class: "move-cell", title: text }, text);
  const row = element("tr", { id: entry.id },
    element("td", {}, element("button", { type: "button", class: "pick" }, rowAvatar(entry), element("b", {}, fullName(entry)),
      entry.code ? element("span", { class: "muted" }, entry.code) : null, ...tags(entry))),
    right(element("b", {}, String(entry.cp ?? "–"))), right(ivText(entry.iv), "muted"),
    right(element("b", {}, percentText(entry.iv)), ivClass(entry.iv)), right(shortLevel(entry.level)), right(String(entry.max_hp ?? "–")),
    move(fastText(entry)), move(chargedText(entry)), right(candyText(entry)),
    right(new Date(entry.updated_at).toLocaleDateString("ko-KR", { month: "numeric", day: "numeric" }), "muted"));
  row.addEventListener("click", () => openEntry(entry));
  return row;
}

const rowAvatar = entry => avatar({ dex: entry.dex, form: entry.form, shiny: entry.shiny === true, types: entry.types, name: entry.species }, "sm");

function candyText(entry) {
  const found = candies[entry.candy_family];
  return !found || (found.candy == null && found.xl == null) ? "–" : `${found.candy ?? "–"}/${found.xl ?? "–"}`;
}

// A press on a heading sorts by it, a second press turns the order around.
function tableHead() {
  return element("thead", {}, element("tr", {}, ...COLUMNS.map(([key, label, right]) => {
    const active = sort.value === key;
    const ascending = (key === "species") !== reversed;
    const th = element("th", { scope: "col", class: right ? "right" : "", "aria-sort": active ? (ascending ? "ascending" : "descending") : null },
      key ? element("button", { type: "button" }, label, active ? (ascending ? " ↑" : " ↓") : "") : element("span", {}, label));
    th.querySelector("button")?.addEventListener("click", () => {
      if (active) {
        reversed = !reversed;
        render();
      } else {
        sort.value = key;
        sort.dispatchEvent(new Event("change"));
      }
      [...list.querySelectorAll("th button")].find(button => button.textContent.startsWith(label))?.focus();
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

let reversed = false;  // the order of the chosen sort turned around (a second press on its heading)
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

// Quick filters: every chip that is on must match (다이맥스 + IV 90% 이상 = both), with the type and the search.
const FILTERS = [
  ["perfect", "IV 100%", entry => Boolean(entry.iv) && ivPercent(entry.iv) === 100],
  ["high", "IV 90% 이상", entry => Boolean(entry.iv) && ivPercent(entry.iv) >= 90],
  ["mega", "메가 가능", entry => Boolean(entry.mega)],
  ["mega_evolved", "메가진화해 봄", entry => entry.mega?.evolved === true],
  ["max", "다이맥스", entry => Boolean(entry.max_state)],
  ["shadow", "그림자", entry => entry.shadow === true],
  ["shiny", "이로치", entry => entry.shiny === true],
  ["lucky", "반짝반짝", entry => entry.lucky === true],
  ["unsure", "레벨 미확정", entry => entry.level?.value == null],
  ["nocode", "별명에 번호 없음", entry => Boolean(entry.code) && !hasCode(entry)],
];
const activeFilters = new Set();

const typeFilter = element("select", { class: "filter-chip", "aria-label": "타입" });
typeFilter.addEventListener("change", () => render());
const hasType = (entry, type) => (entry.types ?? []).some(own => typeCode(own) === type);

function renderFilters() {
  const holder = document.querySelector("#filters");
  const left = holder.scrollLeft;
  const focused = holder.contains(document.activeElement) ? document.activeElement : null;
  const type = typeFilter.value;
  typeFilter.replaceChildren(element("option", { value: "" }, "타입 전체"), ...Object.entries(TYPE_NAMES_KO).map(([code, name]) =>
    element("option", { value: code }, `${name} ${entries.filter(entry => hasType(entry, code)).length}`)));
  typeFilter.value = type;
  typeFilter.classList.toggle("on", Boolean(type));
  holder.replaceChildren(typeFilter, ...FILTERS.map(([key, label, test]) => {
    const count = entries.filter(test).length;
    if (!count && !activeFilters.has(key)) return null;
    const chip = element("button", { type: "button", class: "filter-chip", "data-key": key, "aria-pressed": String(activeFilters.has(key)) },
      label, element("span", { class: "tab-count" }, String(count)));
    chip.addEventListener("click", () => {
      if (activeFilters.has(key)) activeFilters.delete(key);
      else activeFilters.add(key);
      render();
    });
    return chip;
  }).filter(Boolean));
  holder.scrollLeft = left;
  if (focused) (focused === typeFilter ? typeFilter : holder.querySelector(`[data-key="${focused.dataset.key}"]`))?.focus({ preventScroll: true });
}

// Search, filters and sorting work on the whole box; only the rows are drawn in steps (2026-12-09: drawing all
// 900+ rows took 0.4-0.5 s on a PC for the 10-20 a screen shows). More rows are added before the list's end
// comes into view, and a row opened from a link is drawn first.
const FIRST_ROWS = 60;
const MORE_ROWS = 120;
let shown = [];
let drawn = 0;
let rows = null;  // the table's body or the phone's list
const rowsEnd = element("div", { class: "rows-end", "aria-hidden": "true" });
const moreRows = new IntersectionObserver(found => {
  if (!found.some(item => item.isIntersecting)) return;
  drawRows(drawn + MORE_ROWS);
  moreRows.unobserve(rowsEnd);  // observing again reports at once if the marker is still near the screen
  if (drawn < shown.length) moreRows.observe(rowsEnd);
}, { rootMargin: "1200px 0px" });

function drawRows(upTo) {
  if (!rows || drawn >= shown.length) return;
  const end = Math.min(upTo, shown.length);
  rows.append(...shown.slice(drawn, end).map(wide.matches ? tableRow : listRow));
  drawn = end;
}

function drawUntil(id) {
  const index = shown.findIndex(entry => entry.id === id);
  if (index >= drawn) drawRows(index + 1);
}

// "123마리 · 조건 지우기" while something narrows the list; the whole count is in the heading.
function listNote(narrowed) {
  if (!narrowed) return [];
  const clear = element("button", { type: "button", class: "link-button" }, "조건 지우기");
  clear.addEventListener("click", () => {
    search.value = "";
    typeFilter.value = "";
    activeFilters.clear();
    render();
    search.focus();
  });
  return [element("p", { class: "list-note", role: "status" }, element("span", {}, `${shown.length.toLocaleString()}마리`), clear)];
}

function render() {
  renderFilters();
  document.querySelector("#box-count").textContent = entries.length ? entries.length.toLocaleString() : "";
  const words = search.value.trim().split(/\s+/).filter(Boolean);
  const tests = FILTERS.filter(([key]) => activeFilters.has(key)).map(([, , test]) => test);
  const type = typeFilter.value;
  const compare = SORTS[sort.value] ?? SORTS.recent;
  shown = entries.filter(entry => words.every(word => matches(entry, word)) && (!type || hasType(entry, type)) && tests.every(test => test(entry)))
    .sort(reversed ? (a, b) => compare(b, a) : compare);
  const narrowed = Boolean(words.length || type || tests.length);
  // A redraw after a save keeps as many rows as were drawn, so the list does not jump while scrolled down.
  const keep = Math.max(FIRST_ROWS, drawn);
  drawn = 0;
  rows = !shown.length ? null : wide.matches ? element("tbody", {}) : element("ul", { class: "entry-list" });
  list.replaceChildren(...listNote(narrowed), !rows
    ? element("p", { class: "empty" }, entries.length ? "맞는 포켓몬이 없습니다." : "아직 저장한 포켓몬이 없습니다. 스캔 화면의 판독 카드에서 저장하세요.")
    : wide.matches ? element("table", { class: "entry-table" }, tableHead(), rows) : rows, rowsEnd);
  drawRows(keep);
  moreRows.disconnect();
  if (drawn < shown.length) moreRows.observe(rowsEnd);
  if (roomy.matches) fillSide(shown.find(entry => entry.id === shownId) ?? shown[0] ?? null);
}

for (const query of [wide, roomy]) {
  query.addEventListener("change", () => {
    if (!roomy.matches && !dialog.open) shownId = null;  // the side panel is gone and no sheet took its place
    if (dialog.open && !dialog.querySelector(".edit-form")) dialog.close();
    sideEntry = null;
    render();
  });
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
  sideEntry = null;  // drawn again with the fresh values and candies
  render();
  // The open panel shows the fresh values (after a save or a number change), or closes when removed.
  // A link with #id (from other pages) opens that Pokémon.
  const linked = shownId || dialog.open ? null : location.hash.slice(1);
  const opened = shownId || linked ? entries.find(entry => entry.id === (shownId ?? linked)) : null;
  if (opened && !dialog.querySelector(".edit-form")) {
    if (linked || dialog.open) openEntry(opened);
    if (linked) document.getElementById(linked)?.scrollIntoView({ block: "center" });
  } else if (shownId && !opened) {
    closePanel(true);
    shownId = null;
    history.replaceState(null, "", location.pathname + location.search);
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
    const date = element("td", { class: "muted", "aria-live": "polite" }, new Date(values.updated_at).toLocaleDateString("ko-KR"));
    const row = element("tr", {},
      element("th", { scope: "row" }, family),
      element("td", { "data-label": "사탕" }, input("candy", values.candy)),
      element("td", { "data-label": "사탕XL" }, input("xl", values.xl)),
      element("td", { "data-label": `${values.energy_kind ?? ""} 에너지`.trim() }, input("energy", values.energy),
        values.energy_kind ? element("span", { class: "energy-kind" }, ` ${values.energy_kind}`) : ""),
      date, element("td", {}, save));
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
        date.className = "warn-text";  // said in this row: the list is long
        tell(date, error.message);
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

// 도구: the button opens a menu; a choice opens that tool in its own panel.
const toolsButton = document.querySelector("#tools-button");
const toolsMenu = document.querySelector("#tools-menu");
const toolsDialog = document.querySelector("#tools-dialog");
const TOOL_TITLES = { candy: "사탕·에너지", items: "강화 아이템", files: IN_APP ? "내보내기" : "내보내기·포켓몬 이미지", backup: "백업과 복원",
  marks: "번호와 기호 뜻" };

function showMenu(open) {
  toolsMenu.hidden = !open;
  toolsButton.setAttribute("aria-expanded", String(open));
  if (open) toolsMenu.querySelector("button")?.focus();
}

function openTool(name) {
  showMenu(false);
  if (dialog.open && !closePanel()) return;
  document.querySelector("#tools-title").textContent = TOOL_TITLES[name];
  toolsDialog.querySelectorAll(".tool").forEach(section => { section.hidden = section.dataset.tool !== name; });
  toolsDialog.showModal();
  toolsDialog.scrollTop = 0;
  if (name === "candy") candySearch.focus();
}

toolsButton.addEventListener("click", () => showMenu(toolsMenu.hidden));
toolsMenu.addEventListener("click", event => {
  const item = event.target.closest("[data-tool]");
  if (item) openTool(item.dataset.tool);
});
toolsMenu.addEventListener("keydown", event => {
  const items = [...toolsMenu.querySelectorAll("button")];
  const at = items.indexOf(document.activeElement);
  if (event.key === "Escape") { showMenu(false); toolsButton.focus(); }
  if (event.key === "ArrowDown") { event.preventDefault(); items[(at + 1) % items.length].focus(); }
  if (event.key === "ArrowUp") { event.preventDefault(); items[(at - 1 + items.length) % items.length].focus(); }
});
document.addEventListener("click", event => {
  if (!toolsMenu.hidden && !event.target.closest(".tools-wrap")) showMenu(false);
});
document.querySelector("#tools-close").addEventListener("click", () => toolsDialog.close());
toolsDialog.addEventListener("click", event => { if (pressedBeside(toolsDialog, event)) toolsDialog.close(); });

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

const APP_FILE_BYTES = 64 * 1024 * 1024;  // Pages.limit (ios/BoxScan/WebScreen.swift)
// With the pictures of a few scans a backup is larger than that, and more than Android gives an app to hold: it could
// neither be handed out there nor brought back. The scans go to another phone or a computer as files of their own.
if (IN_APP && /Android/.test(navigator.userAgent)) {
  document.querySelector("#backup-form [name=with_scans]").closest("label").hidden = true;
}

restoreInput.addEventListener("change", async () => {
  const file = restoreInput.files[0];
  restorePreview.replaceChildren();
  if (!file) return;
  restorePreview.textContent = "백업 파일을 검사하고 있습니다.";
  try {
    if (IN_APP && file.size > APP_FILE_BYTES) {
      throw new Error("휴대폰 앱에는 너무 큰 파일입니다. 판독 프레임을 빼고 만든 백업을 고르세요.");
    }
    const { token, summary } = await jsonResponse(await fetch("api/backups/preview", {
      method: "POST", headers: { "Content-Type": "application/octet-stream" },
      body: IN_APP ? await file.arrayBuffer() : file,  // an app's web view gets a file as an empty body
    }));
    const confirmButton = element("button", { type: "button", class: "danger" }, "이 백업으로 복원");
    restorePreview.replaceChildren(
      element("p", {}, `검사 통과: ${summaryText(summary)}`),
      element("p", { class: "muted" }, "복원하면 현재 박스를 이 백업으로 바꿉니다. 현재 박스는 먼저 자동으로 백업합니다. 스캔은 없는 것만 추가합니다."),
      confirmButton);
    bringIntoSight(confirmButton);
    confirmButton.addEventListener("click", async () => {
      confirmButton.disabled = true;
      try {
        const result = await jsonResponse(await fetch("api/backups/restore", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }),
        }));
        restoreInput.value = "";
        await Promise.all([load(), loadBackups()]);
        tell(restorePreview,
          `복원했습니다. 복원 전 박스는 ${result.safety_backup}로 저장했습니다. 추가한 스캔 ${result.scans_added}개.`);
      } catch (error) {
        tell(restorePreview, error.message);
      }
    });
  } catch (error) {
    tell(restorePreview, `사용할 수 없는 백업입니다: ${error.message}`);
  }
});

loadBackups().catch(error => { backupStatus.textContent = error.message; });
search.addEventListener("input", () => render());
try { sort.value = localStorage.getItem("boxscan-box-sort") || "recent"; } catch { /* storage blocked */ }
sort.addEventListener("change", () => {
  try { localStorage.setItem("boxscan-box-sort", sort.value); } catch { /* storage blocked */ }
  reversed = false;
  render();
});
load().then(() => {
  status.textContent = "";
  const tool = location.hash.slice(1);  // box#backup opens that tool, for a link from elsewhere
  if (!Object.hasOwn(TOOL_TITLES, tool)) return;
  history.replaceState(null, "", location.pathname + location.search);
  openTool(tool);
}).catch(error => { status.textContent = error.message; });
