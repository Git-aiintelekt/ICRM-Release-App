// Where the open page's buttons go: the menu on the left or the header row, whichever is on the page now. Each gives
// its element with ref={setHeaderActionsPlace}; HeaderActions follows it when the window changes from one to the other.
let place = null;
const listeners = new Set();

export function setHeaderActionsPlace(element) {
  place = element;
  listeners.forEach((listener) => listener());
}

export const getHeaderActionsPlace = () => place;

export function onHeaderActionsPlace(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
