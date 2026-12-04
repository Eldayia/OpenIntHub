/**
 * Minimal i18n: two flat dictionaries and a reactive `t()`.
 *
 * `t()` reads the `$state` locale on every call, so any template or effect
 * that uses it re-renders when `i18n.locale` changes. Unknown keys fall back
 * to English, then to the key itself (visible in the UI, never a crash).
 */
import { en } from './en';
import { fr } from './fr';

export type Locale = 'fr' | 'en';

export const LOCALE_STORAGE_KEY = 'openint.locale';
export const DEFAULT_LOCALE: Locale = 'fr';

export const LOCALES: { value: Locale; label: string }[] = [
	{ value: 'fr', label: 'Français' },
	{ value: 'en', label: 'English' }
];

const dictionaries: Record<Locale, Record<string, string>> = { fr, en };

const state = $state<{ locale: Locale }>({ locale: DEFAULT_LOCALE });

let initialized = false;
let onStorage: ((event: StorageEvent) => void) | null = null;

function readStored(): Locale {
	try {
		const stored = localStorage.getItem(LOCALE_STORAGE_KEY);
		return stored === 'fr' || stored === 'en' ? stored : DEFAULT_LOCALE;
	} catch {
		return DEFAULT_LOCALE;
	}
}

function persist(locale: Locale): void {
	try {
		localStorage.setItem(LOCALE_STORAGE_KEY, locale);
	} catch {
		// storage unavailable: the choice lives for the session
	}
}

function apply(locale: Locale): void {
	if (typeof document !== 'undefined') document.documentElement.lang = locale;
}

function set(locale: Locale): void {
	state.locale = locale;
	persist(locale);
	apply(locale);
}

export const i18n = {
	get locale(): Locale {
		return state.locale;
	},
	set locale(locale: Locale) {
		set(locale);
	},
	set(locale: Locale) {
		set(locale);
	},
	toggle(): void {
		set(state.locale === 'fr' ? 'en' : 'fr');
	},
	/** Read the stored locale. Idempotent, client only. */
	init(): void {
		if (initialized || typeof window === 'undefined') return;
		initialized = true;
		state.locale = readStored();
		apply(state.locale);
		onStorage = (event: StorageEvent) => {
			if (event.key !== LOCALE_STORAGE_KEY && event.key !== null) return;
			state.locale = readStored();
			apply(state.locale);
		};
		window.addEventListener('storage', onStorage);
	},
	teardown(): void {
		if (onStorage && typeof window !== 'undefined') window.removeEventListener('storage', onStorage);
		onStorage = null;
		initialized = false;
	}
};

export function t(key: string, params?: Record<string, string | number>): string {
	const dictionary = dictionaries[state.locale];
	let text = dictionary[key] ?? en[key] ?? fr[key] ?? key;
	if (params) {
		text = text.replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? String(params[name]) : match));
	}
	return text;
}

/** Same as `t()` but returns an empty string for unknown keys. */
export function te(key: string): boolean {
	return key in dictionaries[state.locale] || key in en;
}

/** `Intl` locale matching the UI language. */
export function intlLocale(locale: Locale = state.locale): string {
	return locale === 'fr' ? 'fr-FR' : 'en-GB';
}
