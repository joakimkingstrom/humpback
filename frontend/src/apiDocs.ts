// The API docs page (api-docs.html, at /api/docs): Swagger UI on the app's own openapi.json.
import SwaggerUI from 'swagger-ui-dist/swagger-ui-es-bundle.js'
import 'swagger-ui-dist/swagger-ui.css'

SwaggerUI({
  url: '/api/openapi.json',
  dom_id: '#swagger-ui',
  deepLinking: true,
  // "Try it out" as the app does it: changes carry the header the API asks for (CSRF).
  requestInterceptor: (request) => ({ ...request, headers: { ...request.headers, 'X-Plekstender': '1' } }),
})
