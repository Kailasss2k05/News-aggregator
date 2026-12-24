import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // The frontend calls /api/...; in development Vite forwards that to FastAPI.
    // Change the target with BACKEND_URL=http://host:port npm run dev
    proxy: {
      '/api': process.env.BACKEND_URL || 'http://localhost:8000',
    },
  },
})
