/** App-wide UI events (window CustomEvents). */
export const OPEN_SEARCH = 'me:open-search'
export const openSearch = () => window.dispatchEvent(new Event(OPEN_SEARCH))
