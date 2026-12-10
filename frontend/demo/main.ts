// The demo (demo.plekstender.com): the app in the browser with the made-up library of the
// screenshots (scripts/screenshots/mocks.tsx), no server behind it. Built with
// `npm run build:demo` into dist-demo/; the website's deploy puts it on its own Worker.
;(globalThis as { HUMPBACK_DEMO?: boolean }).HUMPBACK_DEMO = true
await import('../scripts/screenshots/mocks')
