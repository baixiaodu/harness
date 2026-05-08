/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'
  const component: DefineComponent<{}, {}, any>
  export default component
}

declare module '*/package.json' {
  const pkg: { version: string; name: string }
  export default pkg
}

declare const __APP_VERSION__: string
