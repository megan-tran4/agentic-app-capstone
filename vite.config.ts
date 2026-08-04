import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Use the repo path only for production builds, and the root path for local dev.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  base: mode === 'production' ? '/agentic-app-capstone/' : '/'
}))
