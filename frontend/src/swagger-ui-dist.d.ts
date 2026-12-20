// swagger-ui-dist has no types of its own: only what api-docs uses.
declare module 'swagger-ui-dist/swagger-ui-es-bundle.js' {
  type Request = { url: string; method: string; headers: Record<string, string> }
  const SwaggerUI: (options: {
    /** The description itself, fetched already (for people signed in only). */
    spec: unknown
    dom_id: string
    deepLinking?: boolean
    requestInterceptor?: (request: Request) => Request
  }) => unknown
  export default SwaggerUI
}
