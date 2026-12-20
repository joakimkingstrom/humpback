// The API docs page (api-docs.html, at /api/docs): Swagger UI on the app's own openapi.json,
// which is for people signed in only. Signed out, the page says so.
import SwaggerUI from 'swagger-ui-dist/swagger-ui-es-bundle.js'
import 'swagger-ui-dist/swagger-ui.css'

async function show() {
  const root = document.getElementById('swagger-ui')!
  const got = await fetch('/api/openapi.json', { credentials: 'same-origin' })
  if (!got.ok) {
    const note = document.createElement('p')
    note.style.cssText = 'font: 16px/1.5 system-ui, sans-serif; margin: 4rem auto; max-width: 32rem; text-align: center'
    note.append('Sign in to Humpback to see its API. ')
    const link = document.createElement('a')
    link.href = '/login'
    link.textContent = 'Sign in'
    note.append(link)
    root.append(note)
    return
  }
  SwaggerUI({
    spec: await got.json(),
    dom_id: '#swagger-ui',
    deepLinking: true,
    // "Try it out" as the app does it: changes carry the header the API asks for (CSRF).
    requestInterceptor: (request) => ({ ...request, headers: { ...request.headers, 'X-Humpback': '1' } }),
  })
}

void show()
