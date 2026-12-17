import { createContext, useContext } from 'react'

export const PopoverCloseCtx = createContext<() => void>(() => {})

/** Inside a Popover: close it (focus returns to its button). */
export const usePopoverClose = () => useContext(PopoverCloseCtx)
