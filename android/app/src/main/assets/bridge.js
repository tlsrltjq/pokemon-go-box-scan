// Runs in each page of the program before the page's own scripts (WebTab.kt). An Android app sees a page's requests
// without what is sent along with them, so here fetch() is a message to the app and its answer another one: a line of
// JSON, a line feed and the body, both ways. The app hands it to its own Python and nothing goes to a network.
(() => {
  const app = window.boxscanApp;  // the app's end, which only pages of the program get
  if (!app || window.top !== window) return;
  const EMPTY = new Set([101, 204, 205, 304]);  // answers that may have no body
  const waiting = new Map();
  const writer = new TextEncoder(), reader = new TextDecoder();
  let last = 0;

  app.onmessage = event => {
    const all = new Uint8Array(event.data), cut = all.indexOf(10);
    const { id, status, headers } = JSON.parse(reader.decode(all.subarray(0, cut)));
    const answered = waiting.get(id);
    waiting.delete(id);
    answered?.(new Response(EMPTY.has(status) ? null : all.subarray(cut + 1), { status, headers }));
  };

  window.fetch = async (what, how) => {
    const asked = new Request(what, how);
    if (new URL(asked.url).origin !== location.origin) throw new TypeError("The app does not go to the internet.");
    const body = new Uint8Array(await asked.arrayBuffer());
    const id = ++last;
    const head = writer.encode(`${JSON.stringify({ id, method: asked.method, url: asked.url, headers: [...asked.headers] })}\n`);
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

  // The phone's way back closes the sheet that lies on top of the page, as Esc does on a computer. True when there was one.
  window.boxscanBack = () => {
    const sheet = [...document.querySelectorAll("dialog[open]")].at(-1);
    if (!sheet) return false;
    if (sheet.dispatchEvent(new Event("cancel", { cancelable: true }))) sheet.close();
    return true;
  };
})();
