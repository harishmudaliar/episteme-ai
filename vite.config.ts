import { defineConfig, loadEnv } from 'vite'; import react from '@vitejs/plugin-react';
export default defineConfig(({mode}) => {
const apiProxy = {'/api': loadEnv(mode, '.', 'EPISTEME_').EPISTEME_API_TARGET || 'http://127.0.0.1:8001'};
return {
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true },
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy: apiProxy },
  preview: { host: '0.0.0.0', port: 4173, proxy: apiProxy },
};
});
