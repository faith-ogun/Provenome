import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the API runs separately (python -m provenome serve --port 8010) and Vite forwards /api to it.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': process.env.PROVENOME_API ?? 'http://127.0.0.1:8010' } },
});
