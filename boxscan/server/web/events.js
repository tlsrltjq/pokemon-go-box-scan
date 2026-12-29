// 이벤트 page: the saved event calendar and the boss list check. Both change by themselves when there is something new or
// an event begins or ends (lists.js).
const eventStatus = document.querySelector("#status");
let checkedList;  // the version of the boss list in the check

// The boss list is only read for the check; without game data or a list the check is left out.
async function loadListCheck() {
  try {
    const listing = await jsonResponse(await fetch("api/raids/current"));
    listCheckBadge(listing.calendar_check);
    checkedList = listing.version;
  } catch {
    checkedList = undefined;
  }
}

async function loadEvents() {
  await loadCalendar();
  eventStatus.textContent = "";
  await loadListCheck();
}

spriteDownloader(document.querySelector("#sprite-tools"));

loadEvents().catch(error => { eventStatus.textContent = error.message; }).finally(() => watchLists({
  line: document.querySelector("#calendar-source"),
  status: eventStatus,
  showing: () => ({ events: calendar?.version ?? null, ...(checkedList === undefined ? {} : { bosses: checkedList }) }),
  until: () => calendar?.until,
  reload: loadEvents,
}));
