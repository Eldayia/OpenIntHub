import { svelte } from '@sveltejs/vite-plugin-svelte';
import { resolve } from 'node:path';
import { defineConfig } from 'vitest/config';

// Unit tests only (no browser): the SvelteKit plugin is deliberately left out
// so that `#lib` is aliased by hand and `.svelte.ts` modules are compiled by
// the plain Svelte plugin.
export default defineConfig({
	plugins: [svelte()],
	resolve: {
		alias: {
			'#lib': resolve('src/lib')
		}
	},
	test: {
		include: ['src/**/*.test.ts', 'tests/**/*.test.ts'],
		environment: 'node'
	}
});
