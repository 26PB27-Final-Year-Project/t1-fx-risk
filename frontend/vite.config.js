import tailwindcss from '@tailwindcss/vite';
import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vite';
export default defineConfig({
  plugins: [tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: '../src/t1fx/dashboard', emptyOutDir: true,
    rollupOptions: { output: { manualChunks(id) {
      if (!id.includes('node_modules')) return;
      if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'react';
      if (/\/node_modules\/(recharts|recharts-scale|d3-[^/]+|victory-vendor)\//.test(id)) return 'charts';
      if (id.includes('/radix-ui/') || id.includes('/@radix-ui/')) return 'controls';
    } } },
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8000', '/health': 'http://127.0.0.1:8000' } },
});
