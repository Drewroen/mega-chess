import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// GitHub Pages project site lives at https://<user>.github.io/mega-chess/
export default defineConfig(({ mode }) => ({
  base: mode === 'production' ? '/mega-chess/' : '/',
  plugins: [react()],
}))
