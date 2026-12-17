import '@testing-library/jest-dom/vitest'
import { configure } from '@testing-library/react'

// CI machines are slower than laptops: give async queries (findBy…, waitFor) more time.
configure({ asyncUtilTimeout: 5000 })

// jsdom has no native <dialog> methods yet: a minimal stand-in (open attribute + events).
if (typeof HTMLDialogElement !== 'undefined' && !HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) {
    this.setAttribute('open', '')
  }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
}
