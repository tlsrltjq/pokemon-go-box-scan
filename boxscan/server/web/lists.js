// The lists from outside (the bosses, the event calendar, the field research, what is released). The server looks for new
// ones by itself (battle/refresher.py); a page that shows one asks how they stand, says so in a small line and changes by
// itself when there is something new (the user's wish of 2026-12-29).
const LISTS_EVERY_MS = 60_000;
const LISTS_SOON_MS = 2_000;  // while new ones are being fetched

function agoText(iso) {
  const minutes = Math.max(0, (Date.now() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return "방금";
  if (minutes < 60) return `${Math.floor(minutes)}분 전`;
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)}시간 전`;
  return `${Math.floor(minutes / 60 / 24)}일 전`;
}

// When what is shown came: a list can have been looked at just now and still be a week old.
const cameText = iso => `지금 내용은 ${new Date(iso).toLocaleString("ko-KR", { month: "long", day: "numeric", hour: "2-digit",
  minute: "2-digit" })}에 받음`;

// How the lists of a page stand: when the one that the page is about (the first) was last looked at, and why the last
// look at one of them failed. `auto`: the server looks by itself.
function listsLine(lists, auto, running) {
  const [{ title, version, checked_at: looked }] = lists;
  const time = (iso, options) => new Date(iso).toLocaleString("ko-KR", { hour: "2-digit", minute: "2-digit", ...options });
  const failed = running ? null : lists.find(list => list.error);
  const old = !auto && looked && Date.now() - new Date(looked).getTime() >= 24 * 3_600_000;
  return [
    element("span", { title: looked && `${time(looked, { month: "numeric", day: "numeric" })} 확인` },
      running ? (version ? "새 목록이 있는지 확인 중" : `${title}을 받는 중`)
        : version ? `${title} ${agoText(looked)} 확인` : `저장된 ${title}이 없습니다.`),
    failed && element("span", { class: "warn-text" }, ` · ${failed === lists[0] ? "" : `${failed.title}: `}${failed.error}` +
      (auto ? ` ${time(failed.next_at)}에 다시 확인합니다.` : "")),
    old && !failed && element("span", { class: "warn-text" }, " · 하루 넘게 지났습니다. 갱신하세요."),
  ].filter(Boolean);
}

// Keeps a page up to date. `showing` gives the versions on the page by the name of the list, the one that the page is
// about first; `until` when the page is over without a new list (an event begins); `reload` reads the lists again and
// shows them; `more` is what else the page has to say in the line. Returns the look, for a page that cannot wait.
function watchLists({ line, status, showing, reload, until = () => null, more = () => [] }) {
  const button = document.querySelector("#refresh");
  let timer = null;
  let last = Promise.resolve();
  const look = (back = false) => (last = last.then(() => once(back)));  // one after the other

  async function once(back) {
    clearTimeout(timer);
    let soon = false;
    const came = { changed: false, failed: false, looked: null, problem: null };
    try {
      const told = await jsonResponse(await fetch(`api/lists${back ? "?back=1" : ""}`));
      soon = told.running;
      const shown = showing();
      const lists = Object.keys(shown).map(name => told.lists.find(list => list.name === name));
      came.failed = lists.some(list => list.error);
      came.looked = lists[0].checked_at;
      came.changed = lists.some(list => list.version !== shown[list.name]);
      const over = until() && new Date() >= new Date(until());
      // A choice that is just being made would go with the part of the page that is drawn anew: at the next look, then.
      if ((came.changed || over) && !document.activeElement?.matches("[data-keep] select")) await reload();
      line.replaceChildren(...listsLine(lists, told.auto, told.running), ...more());
    } catch (error) {
      came.problem = error;  // the server does not answer for the moment: what is shown stays
    }
    if (!document.hidden) timer = setTimeout(look, soon ? LISTS_SOON_MS : LISTS_EVERY_MS);
    return came;
  }

  document.addEventListener("visibilitychange", () => (document.hidden ? clearTimeout(timer) : look(true)));
  button?.addEventListener("click", async () => {
    button.disabled = true;
    status.textContent = "새 목록이 있는지 확인하고 있습니다.";
    try {
      const pressed = await fetch("api/raids/current/refresh", { method: "POST" });
      if (!pressed.ok && pressed.status !== 502) await jsonResponse(pressed);  // 502: a source failed, the line says which
      const { changed, failed, looked, problem } = await look();
      if (problem) throw problem;
      const ago = agoText(looked);  // no source is asked twice within minutes, whoever wants it (gamedata/download.py)
      if (failed) tell(status, "새 목록을 받지 못해 있던 것을 그대로 보여 줍니다.");
      else if (changed) status.textContent = "새 목록으로 바꿨습니다.";
      else status.textContent = `${ago === "방금" ? "" : `${ago}에 `}확인했습니다. 바뀐 것이 없습니다.`;
    } catch (error) {
      tell(status, error.message);
    } finally {
      button.disabled = false;
    }
  });
  look();
  return look;
}

// Draws a part of the page anew and leaves the user where they were: what is unfolded stays so, what is on the screen
// stays at its place, and so does the focus. What is to be found again has a data-keep, one of its own within the nearest
// element with an id.
function keepingPlace(draw) {
  const parts = () => [...document.querySelectorAll("main [data-keep]")];
  const nameOf = part => `${part.closest("[id]")?.id} ${part.dataset.keep}`;
  const again = name => parts().find(part => nameOf(part) === name);
  const within = part => [part, ...part.querySelectorAll("a, button, select, summary")];
  const top = part => part.getBoundingClientRect().top;

  const before = parts();
  const open = before.filter(part => part.open).map(nameOf);
  const aside = before.filter(part => part.scrollLeft).map(part => [nameOf(part), part.scrollLeft]);
  const seen = window.scrollY > 0 ? before.filter(part => (part.checkVisibility?.() ?? true)
    && part.getBoundingClientRect().bottom > 0 && top(part) < innerHeight) : [];
  // The first one that begins on the screen; when none does, the innermost of those that reach into it.
  const places = [...seen.filter(part => top(part) >= 0), ...seen.filter(part => top(part) < 0).reverse()]
    .map(part => [nameOf(part), top(part)]);
  const focused = document.activeElement;
  const holder = focused?.closest("main [data-keep]");
  const place = holder && [nameOf(holder), within(holder).indexOf(focused), focused.matches(":focus-visible")];

  draw();
  for (const name of open) again(name)?.setAttribute("open", "");
  for (const [name, left] of aside) again(name)?.scrollTo({ left, behavior: "instant" });
  const [name, was] = places.find(([name]) => again(name)) ?? [];
  if (name) window.scrollBy({ top: top(again(name)) - was, behavior: "instant" });
  if (place && !focused.isConnected && again(place[0])) {
    within(again(place[0]))[place[1]]?.focus({ preventScroll: true, focusVisible: place[2] });
  }
}
