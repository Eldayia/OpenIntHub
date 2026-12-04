// @vitest-environment happy-dom
/**
 * Unit tests of the theme store (`src/lib/stores/theme.svelte.ts`). The store
 * keeps module state for the whole file, so every case calls `init()` on a
 * cleared storage and `teardown()` runs after each one.
 */
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import { THEME_MEDIA_QUERY, THEME_STORAGE_KEY, theme } from '../src/lib/stores/theme.svelte';

/** Minimal `MediaQueryList` standing in for `prefers-color-scheme`. */
class FakeMediaQueryList extends EventTarget {
	matches: boolean;

	constructor(matches: boolean) {
		super();
		this.matches = matches;
	}

	/** The OS preference flipped. */
	flip(matches: boolean): void {
		this.matches = matches;
		this.dispatchEvent(Object.assign(new Event('change'), { matches }));
	}
}

let media: FakeMediaQueryList;
let matchMedia: Mock<(query: string) => FakeMediaQueryList>;

/** Stubs `window.matchMedia`; `systemDark` is the OS preference. */
function prefersDark(systemDark: boolean): void {
	media = new FakeMediaQueryList(systemDark);
	matchMedia = vi.fn<(query: string) => FakeMediaQueryList>(() => media);
	vi.stubGlobal('matchMedia', matchMedia);
}

const root = (): HTMLElement => document.documentElement;
const isDark = (): boolean => root().classList.contains('dark');

beforeEach(() => {
	localStorage.clear();
	root().className = '';
	root().style.colorScheme = '';
});

afterEach(() => {
	theme.teardown();
	vi.unstubAllGlobals();
});

describe('theme', () => {
	it('defaults to system mode and applies the system preference on init()', () => {
		prefersDark(false);
		theme.init();
		expect(theme.value).toBe('system');
		expect(theme.systemDark).toBe(false);
		expect(theme.resolved).toBe(false);
		expect(isDark()).toBe(false);
		expect(root().style.colorScheme).toBe('light');
		expect(localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
		expect(matchMedia).toHaveBeenCalledWith(THEME_MEDIA_QUERY);
	});

	it('resolves system mode to dark when the OS prefers dark', () => {
		prefersDark(true);
		theme.init();
		expect(theme.value).toBe('system');
		expect(theme.resolved).toBe(true);
		expect(isDark()).toBe(true);
		expect(root().style.colorScheme).toBe('dark');
	});

	it('follows OS preference changes while in system mode', () => {
		prefersDark(false);
		theme.init();
		media.flip(true);
		expect(theme.systemDark).toBe(true);
		expect(isDark()).toBe(true);
		media.flip(false);
		expect(theme.systemDark).toBe(false);
		expect(isDark()).toBe(false);
	});

	it('ignores OS preference changes once a mode is forced', () => {
		prefersDark(false);
		theme.init();
		theme.set('dark');
		media.flip(true);
		media.flip(false);
		expect(theme.resolved).toBe(true);
		expect(isDark()).toBe(true);
		theme.set('light');
		media.flip(true);
		expect(theme.systemDark).toBe(true);
		expect(theme.resolved).toBe(false);
		expect(isDark()).toBe(false);
	});

	it('set() applies and persists the choice', () => {
		prefersDark(true);
		theme.init();
		theme.set('light');
		expect(theme.value).toBe('light');
		expect(theme.resolved).toBe(false);
		expect(isDark()).toBe(false);
		expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light');
		theme.set('dark');
		expect(theme.resolved).toBe(true);
		expect(isDark()).toBe(true);
		expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');
		theme.set('system');
		expect(theme.value).toBe('system');
		expect(theme.resolved).toBe(true);
		expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system');
	});

	it('keeps working when localStorage is unavailable (private mode)', () => {
		prefersDark(false);
		vi.stubGlobal('localStorage', {
			getItem: () => {
				throw new Error('SecurityError');
			},
			setItem: () => {
				throw new Error('QuotaExceededError');
			}
		});
		theme.init();
		expect(theme.value).toBe('system');
		theme.set('dark');
		expect(theme.value).toBe('dark');
		expect(isDark()).toBe(true);
	});

	it('init() restores the stored value over the system preference', () => {
		localStorage.setItem(THEME_STORAGE_KEY, 'light');
		prefersDark(true);
		theme.init();
		expect(theme.value).toBe('light');
		expect(isDark()).toBe(false);
	});

	it('init() falls back to system mode on an unknown stored value', () => {
		localStorage.setItem(THEME_STORAGE_KEY, 'blue');
		prefersDark(false);
		theme.init();
		expect(theme.value).toBe('system');
		expect(isDark()).toBe(false);
	});

	it('init() is idempotent', () => {
		prefersDark(false);
		theme.init();
		localStorage.setItem(THEME_STORAGE_KEY, 'dark');
		theme.init();
		expect(theme.value).toBe('system');
		// One call for the preference, one for the listener: nothing re-registered.
		expect(matchMedia).toHaveBeenCalledTimes(2);
	});

	it('init() copes without matchMedia (no OS preference known)', () => {
		vi.stubGlobal('matchMedia', undefined);
		theme.init();
		expect(theme.value).toBe('system');
		expect(theme.systemDark).toBe(false);
		expect(isDark()).toBe(false);
	});

	it('cycles light -> dark -> system', () => {
		prefersDark(false);
		theme.init();
		theme.cycle();
		expect(theme.value).toBe('light');
		theme.cycle();
		expect(theme.value).toBe('dark');
		expect(isDark()).toBe(true);
		theme.cycle();
		expect(theme.value).toBe('system');
		expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('system');
	});

	it('follows the choice made in another tab', () => {
		prefersDark(false);
		theme.init();
		// The other tab's write lands in the shared storage before the event.
		localStorage.setItem(THEME_STORAGE_KEY, 'dark');
		window.dispatchEvent(new StorageEvent('storage', { key: THEME_STORAGE_KEY }));
		expect(theme.value).toBe('dark');
		expect(isDark()).toBe(true);
	});

	it('ignores storage events about other keys', () => {
		prefersDark(false);
		theme.init();
		localStorage.setItem(THEME_STORAGE_KEY, 'dark');
		window.dispatchEvent(new StorageEvent('storage', { key: 'other' }));
		expect(theme.value).toBe('system');
	});

	it('teardown() detaches the listeners so init() can run again', () => {
		prefersDark(false);
		theme.init();
		theme.teardown();
		media.flip(true);
		expect(theme.systemDark).toBe(false);
		prefersDark(true);
		theme.init();
		expect(theme.systemDark).toBe(true);
		media.flip(false);
		expect(theme.systemDark).toBe(false);
	});
});
