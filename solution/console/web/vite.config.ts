import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev server: http://127.0.0.1:5174, with the console server (python -m uvicorn console.server.app:app --port 3000)
// behind /chat, /feedback, /metrics and /personas. Build: web/dist, served by the console server.
const server = 'http://127.0.0.1:3000';
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5174,
    proxy: { '/chat': server, '/feedback': server, '/metrics': server, '/personas': server },
  },
  build: { outDir: 'dist', emptyOutDir: true, chunkSizeWarningLimit: 4000, sourcemap: false },
  css: { preprocessorOptions: { scss: { quietDeps: true, silenceDeprecations: ['mixed-decls', 'import', 'global-builtin'] } } },
});
