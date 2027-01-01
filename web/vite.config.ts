import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [svelte()],
	// The pinned Ledger folder is outside web/.
	server: { host: '127.0.0.1', fs: { allow: ['..'] } },
	build: {
		outDir: '../src/music_remix/static',
		emptyOutDir: true,
		// The server serves /assets, and its content policy does not allow inlined files.
		assetsInlineLimit: 0,
	},
});
