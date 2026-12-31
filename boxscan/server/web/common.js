// Helpers shared by the scan page and the box page.

// Whether a phone app shows this page: its Python marks every page (server/phone.py). The app has bars of its own for the
// menu, the search and the profiles, reads the screen itself and gets nothing but the lists from the internet. The style
// sheet hides what it has no use for (html.in-app, .only-computer); in the scripts this is about words and about what is
// not even asked.
const IN_APP = document.documentElement.classList.contains("in-app");
// Its Python works ahead only while somebody looks, and an app that does not say so itself is known by its pages asking
// (server/presence.py). Those with a list ask anyway (lists.js).
if (IN_APP) setInterval(() => {
  if (!document.hidden && typeof watchLists === "undefined") fetch("api/lists").catch(() => {});
}, 60_000);
const IV_KEYS = [["attack", "공격"], ["defense", "방어"], ["stamina", "HP"]];
// Marks after the species name: 이로치 *, 반짝반짝 포켓몬 ♣, 배경 ◆ (in this order).
const NAME_MARKS = [["shiny", "*", "이로치"], ["lucky", "♣", "반짝반짝 포켓몬"], ["background", "◆", "배경"]];

function nameMarks(values) {
  return NAME_MARKS.filter(([key]) => values?.[key] === true).map(([, mark]) => mark).join("");
}

function displayName(values) {
  const form = values?.form_name ? ` (${values.form_name})` : "";
  const shadow = values?.shadow === true ? " (그림자)" : "";
  return `${values?.species ?? "종 미확인"}${nameMarks(values)}${form}${shadow}`;
}

// 제크로무와 / …과: choose 와 or 과 by the last syllable's final consonant.
function withParticle(name) {
  const code = name.charCodeAt(name.length - 1) - 0xac00;
  return `${name}${code >= 0 && code < 11172 && code % 28 !== 0 ? "과" : "와"}`;
}

const MAX_NAMES = { dynamax: "다이맥스", gigantamax: "거다이맥스" };

function formatMaxState(value) {
  return MAX_NAMES[value] ?? "-";
}

function formatFlag(value) {
  return value === true ? "예" : value === false ? "아니요" : "-";
}

async function jsonResponse(response) {
  if (response.status === 204) return null;
  // An error of the program itself is answered in a plain text that nobody has to read.
  const payload = response.ok ? await response.json() : await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(typeof payload.detail === "string" ? payload.detail : "요청을 처리하지 못했습니다.");
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

function element(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") node.className = value;
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(name, value);
  }
  node.append(...children.filter(child => child !== null && child !== undefined));
  return node;
}

// What a press led to, written where it is seen: on a phone the text can be screens away from the button.
function tell(node, text) {
  node.textContent = text;
  if (text) bringIntoSight(node);
}

// The page moves only as far as it must. A phone's keyboard does not make the page smaller, it covers it: closed first.
function bringIntoSight(node, block = "nearest") {
  const seen = window.visualViewport;
  if (seen && seen.height * seen.scale < innerHeight - 120) document.activeElement?.blur();
  node.scrollIntoView({ block });
}

// A part of the page that a press has filled: read from its heading on, when most of it would be below the screen.
function showFrom(heading) {
  if (heading.getBoundingClientRect().top > innerHeight * 0.6) bringIntoSight(heading, "start");
}

// The return key sends a form by itself. Only the browsers of an iPhone keep it, in a field that suggests names (list=…),
// for those suggestions, and nothing happens: the form is sent from here.
function sendOnReturn(input) {
  if (!CSS.supports("-webkit-touch-callout", "none")) return;  // a property that nothing but those browsers knows
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    input.form.requestSubmit(input.form.querySelector("button"));
  });
}

// A press beside a dialog closes it. One on its own empty part, below a short content, has the same target and does not.
function pressedBeside(dialog, event) {
  if (event.target !== dialog) return false;
  const { left, right, top, bottom } = dialog.getBoundingClientRect();
  return event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom;
}

function field(label, name, value, attributes = {}) {
  return element("label", { class: "field" }, element("span", {}, label),
    element("input", { name, value: value ?? "", autocomplete: "off", ...attributes }));
}

function checkbox(label, name, checked) {
  return element("label", { class: "check" },
    element("input", { type: "checkbox", name, checked: checked ? "" : null }), element("span", {}, label));
}

function maxStateSelect(value) {
  return element("label", { class: "field wide" }, element("span", {}, "다이맥스"),
    element("select", { name: "max_state" },
      element("option", { value: "" }, "해당 없음"),
      element("option", { value: "dynamax", selected: value === "dynamax" ? "" : null }, "다이맥스"),
      element("option", { value: "gigantamax", selected: value === "gigantamax" ? "" : null }, "거다이맥스")));
}

// 맥스기술 editor: up to three moves, each a name and a level (1-3) or locked.
function maxMovesEditor(moves = []) {
  const rows = [0, 1, 2].map(i => {
    const move = moves[i] ?? {};
    const level = move.locked ? "locked" : move.level ? String(move.level) : "";
    return element("span", { class: "max-move" },
      element("input", { name: `max_name_${i}`, value: move.name ?? "", maxlength: "20", autocomplete: "off",
        placeholder: i === 0 ? "예: 다이웜" : "", "aria-label": `맥스기술 ${i + 1}` }),
      element("select", { name: `max_level_${i}`, "aria-label": `맥스기술 ${i + 1} 레벨` },
        ...[["", "레벨?"], ["1", "Lv.1"], ["2", "Lv.2"], ["3", "Lv.3"], ["locked", "잠김"]].map(([value, label]) =>
          element("option", { value, selected: value === level ? "" : null }, label))));
  });
  return element("span", { class: "max-edit" }, element("span", { class: "max-edit-label" }, "맥스기술"), ...rows);
}

function readMaxMoves(form) {
  return [0, 1, 2].map(i => {
    const name = form.elements[`max_name_${i}`].value.trim();
    const level = form.elements[`max_level_${i}`].value;
    return name ? { name, level: level && level !== "locked" ? Number(level) : null, locked: level === "locked" } : null;
  }).filter(Boolean);
}

// "애버라스 사탕 98 · XL 12 · 원시에너지 0"
function formatCandy(family, values) {
  if (!values) return "";
  const parts = [];
  if (values.candy != null) parts.push(`사탕 ${values.candy.toLocaleString()}`);
  if (values.xl != null) parts.push(`XL ${values.xl.toLocaleString()}${values.xl_hidden ? " (화면에 없어 0)" : ""}`);
  if (values.energy != null) parts.push(`${values.energy_kind ?? ""}에너지 ${values.energy.toLocaleString()}`);
  return parts.length ? `${family ? `${family} ` : ""}${parts.join(" · ")}` : "";
}

function formatBytes(bytes) {
  return bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)}GB`
    : bytes >= 1024 ** 2 ? `${(bytes / 1024 ** 2).toFixed(1)}MB` : `${Math.max(1, Math.round(bytes / 1024))}KB`;
}

function formatIv(iv) {
  if (!iv) return "-";
  const total = iv.attack + iv.defense + iv.stamina;
  return `${iv.attack}/${iv.defense}/${iv.stamina} (${Math.round((total / 45) * 100)}%)`;
}

function formatLevel(level) {
  if (!level) return "-";
  if (level.value != null) return String(level.value);
  if (level.candidates?.length) return `${level.candidates.join(" 또는 ")} (후보)`;
  return level.status === "CONFLICT" ? "맞는 레벨 없음" : "-";
}

function formatMove(move) {
  return move ? `${move.name}${move.marker ?? ""}` : "-";
}

function formatMoves(moves) {
  if (!moves) return "-";
  const charged = (moves.charged ?? []).map(formatMove).join(", ");
  return `${formatMove(moves.fast)} / ${charged || "-"}`;
}

const BOX_FIELDS = [
  ["species", "종", value => value ?? "-"],
  ["nickname", "게임 별명", value => value ?? "-"],
  ["shiny", "이로치 *", formatFlag],
  ["lucky", "반짝반짝 ♣", formatFlag],
  ["background", "배경 ◆", formatFlag],
  ["shadow", "그림자", formatFlag],
  ["max_state", "다이맥스", formatMaxState],
  ["cp", "CP", value => value ?? "-"],
  ["max_hp", "최대 HP", value => value ?? "-"],
  ["iv", "IV", formatIv],
  ["level", "레벨", formatLevel],
  ["moves", "기술", formatMoves],
];

function comparisonTable(before, after) {
  const rows = BOX_FIELDS.map(([key, label, format]) => {
    const old = format(before?.[key]);
    const next = format(after?.[key]);
    return element("tr", { class: old !== next ? "changed" : null },
      element("th", { scope: "row" }, label), element("td", {}, old), element("td", {}, next));
  });
  return element("table", { class: "compare" },
    element("thead", {}, element("tr", {}, element("th", {}, ""), element("th", { scope: "col" }, "기존"),
      element("th", { scope: "col" }, "새 값"))),
    element("tbody", {}, ...rows));
}

// 메가독침붕을 / 메가리자몽Y를: 을 or 를 for the name's last syllable (a final consonant or not).
function objectParticle(name) {
  const code = name.charCodeAt(name.length - 1) - 0xac00;
  const consonant = code >= 0 && code < 11172 ? code % 28 !== 0 : /[LMNR0136789]$/i.test(name);
  return consonant ? "을" : "를";
}

const MEGA_MODE_NAMES = { off: "메가 안 씀", evolved: "메가진화해 본 개체만", all: "메가진화되는 개체 모두" };

// "메가물몬(03 · 메가 Lv.2)을", "메가물몬(메가진화해 봄)을", "메가물몬(아직 메가진화 안 함)을"
function megaWho(info) {
  const status = !info.evolved ? "아직 메가진화 안 함" : info.level ? `메가 Lv.${info.level}` : "메가진화해 봄";
  return `${info.member}(${info.code ? `${info.code} · ` : ""}${status})${objectParticle(info.member)}`;
}

// How much better outcome a is than b: more boss movesets cleared, else a faster clear, else more damage.
function megaGain(a, b) {
  if (!a || !b) return null;
  if (a.defeated_scenarios !== b.defeated_scenarios) {
    return { clears: a.defeated_scenarios - b.defeated_scenarios, clear_s: a.clear_s };
  }
  if (a.clear_s != null && b.clear_s != null) return { seconds: b.clear_s - a.clear_s };
  return { damage: a.damage - b.damage };
}

function megaBetter(gain) {
  if (!gain) return false;
  if (gain.clears) return gain.clears > 0;
  return gain.seconds != null ? gain.seconds > 0.5 : gain.damage >= 1;
}

function megaGainText(gain) {
  if (gain.clears) {
    return `처치하는 보스 기술 조합이 ${gain.clears}가지 늘어납니다` + (gain.clear_s != null ? ` (평균 ${gain.clear_s.toFixed(1)}초에 처치)` : "");
  }
  if (gain.seconds != null) return `평균 ${gain.seconds.toFixed(1)}초 빨리 처치합니다`;
  return `평균 ${Math.round(gain.damage).toLocaleString()} 더 줍니다`;
}

// Lines for a raid result's mega_comparison: what the mega-evolved (or not yet evolved) Pokémon would change.
function megaLines(comparison) {
  if (!comparison) return [];
  const { off, evolved, all } = comparison.options;
  const note = text => element("p", { class: "mega-note" }, text);
  const muted = text => element("p", { class: "muted" }, text);
  if (!comparison.candidates.all) return [muted("박스에 메가진화·원시회귀할 수 있는 개체가 없습니다.")];
  const lines = [];
  const chosen = comparison.options[comparison.mode];
  if (comparison.mode === "off") {
    const gain = evolved?.member ? megaGain(evolved, off) : null;
    if (megaBetter(gain)) lines.push(note(`${megaWho(evolved)} 넣으면 ${megaGainText(gain)}.`));
    else if (comparison.candidates.evolved) lines.push(muted("메가진화해 본 개체를 넣어도 처치 결과가 거의 같습니다."));
  } else if (chosen?.member) {
    const gain = megaGain(chosen, off);
    lines.push(megaBetter(gain) ? note(`${megaWho(chosen)} 넣어서 메가 없이 할 때보다 ${megaGainText(gain)}.`)
      : muted(`${megaWho(chosen)} 넣어도 메가 없이 할 때와 거의 같습니다.`));
  } else {
    lines.push(muted(comparison.mode === "evolved" && !comparison.candidates.evolved
      ? "메가진화해 본 개체가 없어 메가 없이 계산했습니다. 내 박스의 수정에서 메가진화해 본 개체를 표시할 수 있습니다."
      : "메가진화 개체를 넣어도 나아지지 않아 메가 없이 추천합니다."));
  }
  if (comparison.mode !== "all" && all?.member && !all.evolved) {
    const base = evolved?.member ? evolved : off;
    const gain = megaGain(all, base);
    if (megaBetter(gain)) {
      lines.push(note(`${megaWho(all)} 메가진화해서 넣으면 ` +
        `${evolved?.member ? "메가진화해 본 개체를 쓸 때보다 " : ""}${megaGainText(gain)}.`));
    }
  }
  const shown = chosen?.member ? chosen : null;
  if (shown?.plus_move && !shown.plus_confirmed) {
    lines.push(muted(`${shown.plus_move}${shown.plus_move.endsWith("+") ? "는" : objectParticle(shown.plus_move) === "을" ? "은" : "는"} ` +
      "메가 상태로 스캔해 확인하지 않아, 게임 데이터대로 쓸 수 있다고 가정했습니다."));
  }
  return lines;
}

// ---------------------------------------------------------------- Pokémon images and type colours

const TYPE_CODES = { 노말: "normal", 불꽃: "fire", 물: "water", 풀: "grass", 전기: "electric", 얼음: "ice", 격투: "fighting",
  독: "poison", 땅: "ground", 비행: "flying", 에스퍼: "psychic", 벌레: "bug", 바위: "rock", 고스트: "ghost", 드래곤: "dragon",
  악: "dark", 강철: "steel", 페어리: "fairy" };
const TYPE_NAMES_KO = Object.fromEntries(Object.entries(TYPE_CODES).map(([ko, code]) => [code, ko]));

// "WATER" or "물" -> "water"
function typeCode(type) {
  if (!type) return "none";
  return TYPE_CODES[type] ?? String(type).toLowerCase();
}

// The stored image (downloaded with the 포켓몬 이미지 받기 button); the API answers 404 before that.
function spriteUrl({ dex, form, temp, shiny }) {
  const params = new URLSearchParams({ dex });
  if (form && form !== "Normal") params.set("form", form);
  if (temp) params.set("temp", temp);
  if (shiny) params.set("shiny", "1");
  return `api/sprite?${params}`;
}

// A round avatar tinted by the first type; the first letter stands in until the image is downloaded.
function avatar(info, size = "md") {
  const name = info.name ?? info.species ?? "?";
  const letter = element("span", { class: "avatar-letter" }, name.replace(/^(메가|원시|그림자\s*)/, "").slice(0, 1));
  const box = element("span", { class: `avatar ${size} t-${typeCode((info.types ?? [])[0])}`, "aria-hidden": "true" }, letter);
  if (info.dex) {
    const img = element("img", { src: spriteUrl(info), alt: "", loading: "lazy", decoding: "async" });
    // Not seen before it is there: until it is told that a picture is missing, a page shows the mark of a broken one.
    img.style.visibility = "hidden";
    img.addEventListener("load", () => { img.style.visibility = ""; });
    img.addEventListener("error", () => img.remove());
    box.prepend(img);
  }
  return box;
}

function typeChips(types = []) {
  return element("span", { class: "type-chips" },
    ...types.map(t => element("span", { class: `type-chip t-${typeCode(t)}` }, TYPE_NAMES_KO[typeCode(t)] ?? t)));
}

// ---------------------------------------------------------------- 초성 search

const CHOSUNG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";

function chosung(text) {
  return [...String(text ?? "")].map(ch => {
    const code = ch.charCodeAt(0) - 0xac00;
    return code >= 0 && code < 11172 ? CHOSUNG[Math.floor(code / 588)] : ch;
  }).join("");
}

// "마기", "ㅁㄱㄹ" both find 마기라스; spaces are ignored.
function searchMatch(text, query) {
  const q = String(query ?? "").replace(/\s+/g, "").toLowerCase();
  if (!q) return true;
  const t = String(text ?? "").replace(/\s+/g, "").toLowerCase();
  if (t.includes(q)) return true;
  return /^[ㄱ-ㅎ]+$/.test(q) && chosung(t).includes(q);
}

// ---------------------------------------------------------------- quick search: Ctrl+K, Cmd+K or the slash key

const PAGES = [
  ["./", "스캔", "영상·실시간 캡처로 박스 읽기"], ["box", "내 박스", "저장한 포켓몬 목록"],
  ["raid", "레이드 추천", "지금 열린 보스와 보스별 혼자 최단 처치 파티"],
  ["max", "맥스배틀 추천", "다이맥스·거다이맥스 파티"], ["events", "이벤트", "이벤트 달력·레이드 일정"],
  ["research", "리서치", "포켓스톱 필드 리서치 과제별 보상 포켓몬과 100% CP"],
  ["rankings", "순위", "타입별 레이드 어태커·맥스배틀 어태커·탱커 순위"],
  ["growth", "육성 목표", "키울 순서 뽑기, 저장한 목표"],
];
const palette = { node: null, items: [], active: 0, box: null, species: null };

async function paletteData() {
  if (!palette.box) {
    palette.box = fetch("api/pokemon").then(jsonResponse).then(r => r.pokemon).catch(() => []);
    palette.species = palette.species ?? fetch("api/raid/options").then(jsonResponse).then(r => r.species).catch(() => []);
  }
  return [await palette.box, await palette.species];
}

function paletteResults(query, box, species) {
  const results = [];
  for (const [href, title, note] of PAGES) {
    if (searchMatch(title, query) || searchMatch(note, query)) results.push({ group: "화면", href, title, note });
  }
  if (query.trim()) {
    const words = query.trim().split(/\s+/);
    const found = box.filter(e => words.every(w => searchMatch(e.species, w) || searchMatch(e.nickname, w)
      || (/^\d+$/.test(w) && Number(e.code) === Number(w))));
    for (const e of found.slice(0, 8)) {
      const iv = e.iv ? `${e.iv.attack}/${e.iv.defense}/${e.iv.stamina}` : "IV -";
      results.push({ group: "내 박스", href: `box#${e.id}`, title: `${e.species ?? "종 미확인"} ${e.code ?? ""}`,
        note: `CP ${e.cp ?? "-"} · ${iv}` + (e.nickname ? ` · ${e.nickname}` : ""), pokemon: { ...e, name: e.species } });
    }
    for (const name of species.filter(n => searchMatch(n, query)).slice(0, 5)) {
      results.push({ group: "레이드 추천 열기", href: `raid?species=${encodeURIComponent(name)}&tier=5`, title: name, note: "이 보스로 파티 계산" });
    }
  }
  return results;
}

function renderPalette() {
  const list = palette.node.querySelector(".palette-list");
  if (!palette.items.length) {
    list.replaceChildren(element("p", { class: "palette-empty" }, "찾는 결과가 없습니다. 초성(ㅁㄱㄹㅅ)이나 관리 번호로도 찾을 수 있습니다."));
    return;
  }
  let group = null;
  const nodes = [];
  palette.items.forEach((item, i) => {
    if (item.group !== group) {
      group = item.group;
      nodes.push(element("div", { class: "palette-group" }, group));
    }
    const row = element("a", { class: `palette-item${i === palette.active ? " active" : ""}`, href: item.href, role: "option",
      "aria-selected": String(i === palette.active) },
      item.pokemon ? avatar(item.pokemon, "sm") : element("span", { class: "palette-icon" }, item.group === "화면" ? "→" : searchIcon()),
      element("span", { class: "palette-text" }, element("strong", {}, item.title), element("span", {}, item.note)));
    row.addEventListener("mousemove", () => { if (palette.active !== i) { palette.active = i; renderPalette(); } });
    row.addEventListener("click", event => { event.preventDefault(); goTo(item.href); });
    nodes.push(row);
  });
  list.replaceChildren(...nodes);
  list.querySelector(".active")?.scrollIntoView({ block: "nearest" });
}

function goTo(href) {
  closePalette();
  const url = new URL(href, location.href);
  if (url.pathname === location.pathname && url.hash) {
    location.hash = url.hash;
    location.reload();  // the box page opens the row named in the hash when it loads
  } else {
    location.href = href;
  }
}

async function updatePalette() {
  const query = palette.node.querySelector("input").value;
  const [box, species] = await paletteData();
  palette.items = paletteResults(query, box, species);
  palette.active = 0;
  renderPalette();
}

function openPalette() {
  if (!palette.node) {
    const input = element("input", { type: "search", placeholder: "포켓몬·번호·보스·화면 (초성도 됨)", autocomplete: "off",
      "aria-label": "빠른 검색" });
    const close = element("button", { type: "button", class: "secondary icon-button palette-close", "aria-label": "닫기" }, "✕");
    close.addEventListener("click", closePalette);
    palette.node = element("div", { class: "palette-backdrop", hidden: "" },
      element("div", { class: "palette", role: "dialog", "aria-modal": "true", "aria-label": "빠른 검색" },
        element("div", { class: "palette-input" }, searchIcon(), input, element("kbd", {}, "Esc"), close),
        element("div", { class: "palette-list", role: "listbox" }),
        element("div", { class: "palette-foot" },
          element("span", {}, element("kbd", {}, "↑"), element("kbd", {}, "↓"), " 이동"),
          element("span", {}, element("kbd", {}, "Enter"), " 열기"),
          element("span", {}, element("kbd", {}, "/"), " 어디서나 열기"))));
    palette.node.addEventListener("click", event => { if (event.target === palette.node) closePalette(); });
    input.addEventListener("input", updatePalette);
    input.addEventListener("keydown", event => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const step = event.key === "ArrowDown" ? 1 : -1;
        palette.active = (palette.active + step + palette.items.length) % Math.max(1, palette.items.length);
        renderPalette();
      } else if (event.key === "Enter" && palette.items[palette.active]) {
        event.preventDefault();
        goTo(palette.items[palette.active].href);
      } else if (event.key === "Escape") {
        closePalette();
      }
    });
    document.body.append(palette.node);
  }
  palette.box = null;  // the box may have changed since the last time
  palette.node.hidden = false;
  const input = palette.node.querySelector("input");
  input.value = "";
  input.focus();
  updatePalette();
}

function closePalette() {
  if (palette.node) palette.node.hidden = true;
}

document.addEventListener("keydown", event => {
  const tag = document.activeElement?.tagName ?? "";
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(tag) || document.activeElement?.isContentEditable;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    if (palette.node && !palette.node.hidden) closePalette();
    else openPalette();
  } else if (event.key === "/" && !typing) {
    event.preventDefault();
    openPalette();
  }
});

// A search button in the app bar of every page.
document.addEventListener("DOMContentLoaded", () => {
  const bar = document.querySelector(".appbar-inner");
  if (!bar || bar.querySelector(".search-trigger")) return;
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  const trigger = element("button", { type: "button", class: "search-trigger", "aria-label": "빠른 검색 열기" },
    searchIcon(), element("span", { class: "search-label" }, "검색"),
    element("kbd", {}, mac ? "⌘K" : "Ctrl K"));
  trigger.addEventListener("click", openPalette);
  bar.append(trigger);
});

// "포켓몬 이미지 받기": shows how many images are missing and fetches them on a press. The images that the source did not
// have are looked for again after a month; then the button offers that.
function spriteDownloader(holder) {
  if (IN_APP) { holder.hidden = true; return; }
  const button = element("button", { type: "button", class: "secondary" }, "포켓몬 이미지 확인 중");
  const note = element("span", { class: "muted sprite-note", role: "status" });
  holder.replaceChildren(button, note);
  const show = info => {
    button.disabled = !info.missing && !info.again;
    button.textContent = info.missing ? `포켓몬 이미지 받기 (${info.missing.toLocaleString()}개, 인터넷 접속)`
      : info.again ? "새 포켓몬 이미지 확인 (인터넷 접속)" : info.wanted ? "포켓몬 이미지 모두 받음" : "포켓몬 이미지 받기";
    note.textContent = !info.wanted ? "기준 데이터를 받은 뒤에 받을 수 있습니다."
      : info.stored ? `저장된 이미지 ${info.stored.toLocaleString()}개 · ${info.bytes < 1024 * 1024 ? `${Math.ceil(info.bytes / 1024)}KB` : `${(info.bytes / 1024 / 1024).toFixed(1)}MB`}` : "";
  };
  // Asked only once the button is on screen (a folded section or the box's tool window): five pages have it, and few
  // visits need it.
  const seen = new IntersectionObserver(found => {
    if (!found.some(item => item.isIntersecting)) return;
    seen.disconnect();
    fetch("api/sprites").then(jsonResponse).then(show).catch(error => { note.textContent = error.message; });
  });
  seen.observe(holder);
  button.addEventListener("click", async () => {
    button.disabled = true;
    button.textContent = "이미지를 받고 있습니다";
    note.textContent = "처음 받을 때는 몇 분 걸릴 수 있습니다.";
    try {
      const result = await jsonResponse(await fetch("api/sprites/download", { method: "POST" }));
      show(result);
      if (result.failed && !result.saved) {
        note.textContent = `이미지를 받지 못했습니다. 인터넷 연결을 확인하고 다시 눌러 주세요: ${result.errors[0]}`;
        return;
      }
      note.textContent = (result.saved ? `${result.saved.toLocaleString()}개 받음` : "새로 받을 이미지가 없습니다") +
        (result.not_found ? ` · 출처에 없는 모습 ${result.not_found.toLocaleString()}개는 기본 모습으로 보입니다` : "") +
        (result.failed ? ` · ${result.failed.toLocaleString()}개는 받지 못해, 다시 누르면 이어서 받습니다` : "");
      if (result.saved && !result.failed) setTimeout(() => location.reload(), 1200);
    } catch (error) {
      note.textContent = error.message;
      button.disabled = false;
    }
  });
}

// Profiles: one user's game accounts, each with its own box (docs/profiles.md). The page address
// carries the profile (/p/<id>/box) and every link and request on the page is relative, so each
// browser tab stays on its own profile. There is no built-in profile: the user adds them one by one,
// and until the first one exists the page asks for it instead of showing a box.
function profileBase(id) {
  return id ? `/p/${id}/` : "/";
}

// No profile yet: the page's own content is hidden behind one question, the first profile's name.
function firstProfilePrompt(send, go) {
  const main = document.querySelector("main");
  if (!main) return;
  for (const child of main.children) child.hidden = true;
  const status = element("p", { class: "muted", role: "status" });
  const name = element("input", { type: "text", maxlength: "20", placeholder: "예: 본계", "aria-label": "프로필 이름" });
  const form = element("form", { class: "first-profile" },
    element("h1", {}, "프로필을 먼저 만드세요"),
    element("p", { class: "muted" }, `게임 계정마다 박스를 따로 둡니다. 이 기기에만 있는 이름표이며 로그인이 아닙니다. 계정이 여럿이면 나중에 ${
      IN_APP ? "앱 설정의" : "위쪽 프로필 메뉴의"} '새 프로필'로 하나씩 더합니다.`),
    element("label", { class: "field" }, element("span", {}, "프로필 이름"), name),
    element("div", { class: "actions" }, element("button", { type: "submit" }, "만들기")),
    status);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    try { go((await send("api/profiles", "POST", { name: name.value })).id); } catch (error) { status.textContent = error.message; }
  });
  main.prepend(form);
  name.focus();
}

function pageInProfile() {
  return location.pathname.replace(/^\/p\/[^/]+\//, "/").replace(/^\//, "");
}

document.addEventListener("DOMContentLoaded", async () => {
  const bar = document.querySelector(".appbar-inner");
  if (!bar) return;
  let info;
  try { info = await jsonResponse(await fetch("api/profiles")); } catch { return; }
  const send = (url, method, body) => fetch(url, {
    method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body),
  }).then(jsonResponse);
  const go = id => { location.href = profileBase(id) + pageInProfile(); };
  if (!info.profiles.length) {
    firstProfilePrompt(send, go);
    return;
  }
  const current = info.profiles.find(p => p.id === info.current) ?? info.profiles[0];
  const several = info.profiles.length > 1;
  document.title = `${current.name} · ${document.title}`;
  for (const note of document.querySelectorAll(".profile-target")) {
    note.replaceChildren(element("span", { class: "profile-dot", style: `background:${current.color}` }),
      `${current.name} 프로필의 박스에 저장합니다.`);
    note.hidden = !several;
  }
  const status = element("p", { class: "muted profile-status", role: "status" });
  const action = (label, handler, extra = {}) => {
    const button = element("button", { type: "button", class: "secondary", ...extra }, label);
    button.addEventListener("click", async () => {
      try { await handler(); } catch (error) { status.textContent = error.message; }
    });
    return button;
  };
  const list = element("ul", { class: "profile-list" }, ...info.profiles.map(p => element("li", {},
    element("a", { href: profileBase(p.id) + pageInProfile(), "aria-current": p.id === current.id ? "true" : null },
      element("span", { class: "profile-dot", style: `background:${p.color}` }), p.name))));
  const menu = element("details", { class: "profile-menu" },
    element("summary", { title: "프로필: 게임 계정마다 따로 쓰는 박스" },
      element("span", { class: "profile-dot", style: `background:${current.color}` }),
      element("span", { class: "profile-name" }, current.name)),
    element("div", { class: "profile-panel" },
      element("p", { class: "muted" }, "게임 계정마다 박스를 따로 둡니다. 이 기기에만 있는 이름표이며 로그인이 아닙니다."),
      list,
      element("div", { class: "actions" },
        action("새 프로필", async () => {
          const name = prompt("새 프로필 이름 (예: 부계)");
          if (name === null) return;
          go((await send("api/profiles", "POST", { name })).id);
        }),
        action("이름 바꾸기", async () => {
          const name = prompt("프로필 이름", current.name);
          if (name === null || name === current.name) return;
          await send(`api/profiles/${current.id}`, "PATCH", { name });
          location.reload();
        }),
        action("이 프로필 지우기", async () => {
          if (!confirm(`'${current.name}' 프로필을 목록에서 지울까요? 박스 파일은 data/profiles/.removed/로 옮겨 두며 지우지 않습니다.`)) return;
          await send(`api/profiles/${current.id}`, "DELETE");
          go(info.profiles.find(p => p.id !== current.id)?.id ?? null);
        }, { class: "danger" })),
      status));
  bar.append(menu);
});

// ---------------------------------------------------------------- main menu: five sections, the pages of a section as tabs
// 2026-12-15 사용자 요청: eight menu links did not fit (phones showed four), so related pages share a section and
// the section shows its pages as tabs under the app bar. Phones get the five sections as a bar at the bottom.
// Every page keeps its own address.
const NAV_ICONS = {
  scan: '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><circle cx="12" cy="12" r="3.2"/>',
  box: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/>'
    + '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
  battle: '<path d="M13.2 3 5.5 13.4h5.8L10.6 21l7.9-10.6h-5.9L13.2 3z"/>',
  schedule: '<rect x="3.8" y="5.2" width="16.4" height="15" rx="2.2"/><path d="M3.8 10h16.4M8.2 3.2v3.6M15.8 3.2v3.6"/>',
  growth: '<path d="M4 17.5 9.2 12l3.6 3.6L20 8.4"/><path d="M14.8 8.4H20v5.2"/>',
};
const NAV_SECTIONS = [
  { id: "scan", label: "스캔", pages: [["", "스캔"]] },
  { id: "box", label: "박스", pages: [["box", "내 박스"]] },
  { id: "battle", label: "배틀", pages: [["raid", "레이드"], ["max", "맥스배틀"]] },
  { id: "schedule", label: "일정", pages: [["events", "이벤트"], ["research", "리서치"]] },
  { id: "growth", label: "육성", pages: [["growth", "목표"], ["rankings", "순위"]] },
];

function navIcon(id) {
  return drawnIcon("nav-icon", NAV_ICONS[id], 1.9);
}

function drawnIcon(name, shapes, width) {
  const holder = element("span", { class: name, "aria-hidden": "true" });
  holder.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" `
    + `stroke-linejoin="round">${shapes}</svg>`;
  return holder;
}

// Drawn, because the sign ⌕ is missing in some phones' fonts and looked like a stray letter there.
function searchIcon() {
  return drawnIcon("search-icon", '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.3-4.3"/>', 2.3);
}

// On a phone the heading is one line and its explanation opens with this button, so the page's own things start high on
// the screen. The style sheet shows neither the button nor the fold on wider screens.
(function foldExplanation() {
  const head = document.querySelector(".page-head");
  if (!head?.querySelector("p")) return;
  const title = head.querySelector("h1");
  const button = element("button", { type: "button", class: "head-info", "aria-expanded": "false" }, element("span", {}, "설명"));
  button.addEventListener("click", () => button.setAttribute("aria-expanded", String(head.classList.toggle("open"))));
  const line = element("div", { class: "head-line" });
  title.replaceWith(line);
  line.append(title, button);
})();

// Table headings, side panels and switches stick under the app bar, whose height changes with the width.
new ResizeObserver(found => document.documentElement.style.setProperty("--appbar-height", `${found[0].target.offsetHeight}px`))
  .observe(document.querySelector(".appbar") ?? document.body);

(function buildMenu() {
  const nav = document.querySelector(".appbar nav");
  if (!nav) return;
  const here = pageInProfile().replace(/\/$/, "");
  const page = here === "raids" ? "raid" : here;
  const section = NAV_SECTIONS.find(s => s.pages.some(([href]) => href === page));
  nav.classList.add("main-nav");
  nav.replaceChildren(...NAV_SECTIONS.map(s => element("a", { href: s.pages[0][0] || "./",
    "aria-current": s === section ? "page" : null }, navIcon(s.id), element("span", {}, s.label))));
  if (!section || section.pages.length < 2) return;
  nav.closest(".appbar").append(element("div", { class: "subnav-wrap" },
    element("nav", { class: "subnav", "aria-label": `${section.label} 화면` }, ...section.pages.map(([href, label]) =>
      element("a", { href, "aria-current": href === page ? "page" : null }, label)))));
})();
