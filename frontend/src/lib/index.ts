/**
 * `#lib` barrel (see the `imports` map in package.json).
 *
 * Routes import what they need from the sub-paths (`#lib/api/endpoints`,
 * `#lib/stores/auth.svelte`, ...) for tree-shaking; this module exists so the
 * bare `#lib` specifier is valid and exposes the public surface of the lib.
 *
 * It must stay free of `$app/*` imports: it is loaded by the unit tests, which
 * run without the SvelteKit Vite plugin.
 */
export type * from './api/types';
export * from './api/client';
export * as api from './api/endpoints';
export { auth } from './stores/auth.svelte';
export { theme } from './stores/theme.svelte';
export { toast, toasts } from './stores/toast.svelte';
export { i18n, t } from './i18n/index.svelte';
export type { Locale } from './i18n/index.svelte';
export * from './utils/format';
export * from './utils/status';
export * from './utils/load';
export * from './utils/errors';
export * from './utils/filters';
export * from './utils/slugify';
