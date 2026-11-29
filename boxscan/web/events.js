// 이벤트 page: the saved event calendar, the boss list check, and the refresh button (which fetches
// the calendar together with the raid boss list, as the 레이드 추천 page does).
const eventStatus = document.querySelector("#status");
const eventRefresh = document.querySelector("#refresh");

// The boss list is only read for the check; without game data or a list the check is left out.
async function loadListCheck(url = "/api/raids/current", init) {
  const listing = await jsonResponse(await fetch(url, init));
  renderListCheck(document.querySelector("#list-check"), listing.calendar_check);
  return listing;
}

eventRefresh.addEventListener("click", async () => {
  eventRefresh.disabled = true;
  eventStatus.textContent = "이벤트 달력과 보스 목록을 내려받고 있습니다.";
  try {
    const listing = await loadListCheck("/api/raids/current/refresh", { method: "POST" });
    await loadCalendar();
    eventStatus.textContent = listing.events_error ?? "갱신했습니다.";
  } catch (error) {
    eventStatus.textContent = error.message;
  } finally {
    eventRefresh.disabled = false;
  }
});

spriteDownloader(document.querySelector("#sprite-tools"));

(async () => {
  await loadCalendar();
  try {
    await loadListCheck();
  } catch {
    // no game data or boss list yet: the calendar is still shown
  }
})();
