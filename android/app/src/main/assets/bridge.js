// Runs in each page of the program before the page's own scripts (WebTab.kt). An Android app sees a page's requests
// without what is sent along with them, so here fetch() is a message to the app and its answer another one: a line of
// JSON, a line feed and the body, both ways. The app hands it to its own Python and nothing goes to a network.
(() => {
  const app = window.boxscanApp;  // the app's end, which only pages of the program get
  if (!app || window.top !== window) return;
  const EMPTY = new Set([101, 204, 205, 304]);  // answers that may have no body
  // The most that a page may send with a request: a backup of the boxes has room. A screen recording is far more, and
  // nothing in the app reads one this way: it would only fill the phone's memory.
  const LIMIT = 64 * 1024 * 1024;
  const waiting = new Map();
  const writer = new TextEncoder(), reader = new TextDecoder();

  app.onmessage = event => {
    const all = new Uint8Array(event.data), cut = all.indexOf(10);
    const { id, status, headers } = JSON.parse(reader.decode(all.subarray(0, cut)));
    const answered = waiting.get(id);
    waiting.delete(id);
    answered?.(new Response(EMPTY.has(status) ? null : all.subarray(cut + 1), { status, headers }));
  };

  window.fetch = async (what, how) => {
    const asked = new Request(what, how), { method } = asked, { origin, pathname, search } = new URL(asked.url);
    if (origin !== location.origin) throw new TypeError("The app's pages do not go to the internet.");
    const body = new Uint8Array(await asked.arrayBuffer());
    if (body.length > LIMIT) {
      return Response.json({ detail: "휴대폰 앱은 이렇게 큰 파일을 받지 않습니다." }, { status: 413 });
    }
    // The program reads it as it is (boxscan/server/phone.py, request). Every page has its requests in there: the name
    // of each is its own.
    const id = crypto.randomUUID(), headers = [...asked.headers, ["Origin", origin]];
    const head = writer.encode(`${JSON.stringify({ id, method, target: pathname + search, headers })}\n`);
    const all = new Uint8Array(head.length + body.length);
    all.set(head);
    all.set(body, head.length);
    return new Promise(answered => {
      waiting.set(id, answered);
      app.postMessage(all.buffer);
    });
  };

  // A file that a page offers is made by the app, which knows where to put it. Asked for as a page it would be made twice.
  addEventListener("click", event => {
    const link = event.target.closest?.("a[download]");
    if (!link) return;
    event.preventDefault();
    app.postMessage(JSON.stringify({ file: link.href }));
  });

  // A field with suggestions opens them over the whole screen as soon as it is focused: here only a tap does that.
  const focus = HTMLElement.prototype.focus;
  HTMLElement.prototype.focus = function (...how) {
    if (!(this instanceof HTMLInputElement && this.list)) focus.apply(this, how);
  };

  // The app reads a page again when something was saved elsewhere, and when Android took the memory of its pages. What
  // is on it then comes bit by bit, and there may be more above what the user looked at than before: the browser would
  // leave them at its top. So a page says what they had on the screen when it is left, and the app gives that to the
  // one that is read again. It stays at its height there until they touch the page, or something else moves it.
  history.scrollRestoration = "manual";
  const top = row => row.getBoundingClientRect().top;
  const nameOf = row => `${row.closest("[id]")?.id} ${row.dataset.keep}`;  // as in lists.js (keepingPlace)
  const rows = () => [...document.querySelectorAll("main :is([data-keep], li[id], tr[id])")]
    .filter(row => row.checkVisibility());
  const height = () => document.documentElement.offsetHeight;
  let kept = null, at = 0, high = 0;

  const here = () => {
    if (scrollY <= 0) return null;  // whoever is at the top sees there what is new
    const seen = rows().filter(row => row.getBoundingClientRect().bottom > 0 && top(row) < innerHeight);
    const row = seen.find(row => top(row) >= 0) ?? seen.at(-1);
    return { down: scrollY, ...(row ? { row: nameOf(row), top: top(row) } : {}) };
  };
  const settle = () => {
    if (!kept) return;
    const row = kept.row && rows().find(row => nameOf(row) === kept.row);
    scrollTo({ top: row ? scrollY + top(row) - kept.top : kept.down, behavior: "instant" });
    [at, high] = [scrollY, height()];
  };
  const letGo = () => { kept = null; };

  new ResizeObserver(settle).observe(document.documentElement);
  addEventListener("resize", settle);
  // The browser moves a page by itself when something above the user's place gets another height, and that is heard of
  // here before the new height at times. When the page is as high as it was, something else has moved it.
  addEventListener("scroll", () => {
    if (!kept || Math.abs(scrollY - at) <= 1) return;
    if (height() === high) letGo();
    else settle();
  });
  for (const touch of ["pointerdown", "wheel", "keydown"]) {
    addEventListener(touch, letGo, { capture: true, passive: true });
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) app.postMessage(JSON.stringify({ left: kept ?? here() }));
  });
  window.boxscanStay = place => {
    kept = place;
    settle();
  };
  app.postMessage(JSON.stringify({ begun: true }));

  // The phone's way back closes the sheet that lies on top of the page, as Esc does on a computer. True when there was one.
  window.boxscanBack = () => {
    const sheet = [...document.querySelectorAll("dialog[open]")].at(-1);
    if (!sheet) return false;
    if (sheet.dispatchEvent(new Event("cancel", { cancelable: true }))) sheet.close();
    return true;
  };
})();
