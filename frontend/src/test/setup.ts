import '@testing-library/jest-dom/vitest'
import { configure } from '@testing-library/react'

// How long findBy and waitFor wait for what they look for. (Many files run at once: on a busy
// machine, a page can take seconds to settle.)
configure({ asyncUtilTimeout: 5000 })
