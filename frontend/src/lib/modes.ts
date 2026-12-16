import type { ChatMode } from './api'

export const MODES: ChatMode[] = ['companion', 'me_now', 'future_me', 'two_futures']
/** Modes that are built so far; the others show as "coming in a later step". */
export const AVAILABLE_MODES: ReadonlySet<ChatMode> = new Set(['companion', 'me_now', 'future_me', 'two_futures'])
