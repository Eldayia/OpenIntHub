/**
 * Theme store: `light`, `dark` or `system`, persisted in localStorage and
 * applied as a `dark` class on `<html>` (the Tailwind `dark` variant).
 *
 * `src/app.html` applies the same rule before the first paint; `init()` is
 * called once on the client to keep this store in sync with it.
 */
export type Theme = 'light' | 'dark' | 'system';

export const THEME_STORAGE_KEY = 'openint.theme';
export const THEME_MEDIA_QUERY = '(prefers-color-scheme: dark)';

const state = $state<{ value: Theme; systemDark: boolean }>({ value: 'system', systemDark: false });

let initialized = false;
let media: MediaQueryList | null = null;
let onStorage: ((event: StorageEvent) => void) | null = null;

function readSystemDark(): boolean {
	return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
		? window.matchMedia(THEME_MEDIA_QUERY).matches
		: false;
}

function readStored(): Theme {
	try {
		const stored = localStorage.getItem(THEME_STORAGE_KEY);
		return stored === 'light' || stored === 'dark' || stored === 'system' ? stored : 'system';
	} catch {
		return 'system';
	}
}

function persist(value: Theme): void {
	try {
		localStorage.setItem(THEME_STORAGE_KEY, value);
	} catch {
		// storage unavailable (private mode...): the choice lives for the session
	}
}

function apply(): void {
	if (typeof document === 'undefined') return;
	const dark = resolved();
	const root = document.documentElement;
	root.classList.toggle('dark', dark);
	root.style.colorScheme = dark ? 'dark' : 'light';
}

function resolved(): boolean {
	return state.value === 'system' ? state.systemDark : state.value === 'dark';
}

function set(value: Theme): void {
	state.value = value;
	persist(value);
	apply();
}

const theme = {
	get value(): Theme {
		return state.value;
	},
	/** `true` when the dark palette is in use, whatever the mode. */
	get resolved(): boolean {
		return resolved();
	},
	get systemDark(): boolean {
		return state.systemDark;
	},
	set(value: Theme) {
		set(value);
	},
	/** light -> dark -> system -> light */
	cycle(): void {
		set(state.value === 'light' ? 'dark' : state.value === 'dark' ? 'system' : 'light');
	},
	/** Wire the system preference listener and read the stored value. Idempotent, client only. */
	init(): void {
		if (initialized || typeof window === 'undefined') return;
		initialized = true;
		state.systemDark = readSystemDark();
		state.value = readStored();
		apply();

		if (typeof window.matchMedia === 'function') {
			media = window.matchMedia(THEME_MEDIA_QUERY);
			media.addEventListener('change', onSystemChange);
		}
		onStorage = (event: StorageEvent) => {
			if (event.key !== THEME_STORAGE_KEY && event.key !== null) return;
			state.value = readStored();
			apply();
		};
		window.addEventListener('storage', onStorage);
	},
	/** Test helper: detach listeners so a fresh `init()` can run. */
	teardown(): void {
		media?.removeEventListener('change', onSystemChange);
		media = null;
		if (onStorage && typeof window !== 'undefined') window.removeEventListener('storage', onStorage);
		onStorage = null;
		initialized = false;
	}
};

function onSystemChange(event: MediaQueryListEvent): void {
	state.systemDark = event.matches;
	apply();
}

export { theme };
