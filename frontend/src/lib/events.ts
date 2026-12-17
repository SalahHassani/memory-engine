/** App-wide UI events (window CustomEvents). */
export const OPEN_SEARCH = 'me:open-search'
/** Sent by the desktop tray ("Lock now"): the page holds the session, so it locks itself. */
export const LOCK_NOW = 'me:lock'
export const openSearch = () => window.dispatchEvent(new Event(OPEN_SEARCH))
