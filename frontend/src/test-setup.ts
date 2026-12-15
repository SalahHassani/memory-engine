import '@testing-library/jest-dom/vitest'
import { configure } from '@testing-library/react'

// CI machines are slower than laptops: give async queries (findBy…, waitFor) more time.
configure({ asyncUtilTimeout: 5000 })
