/**
 * Formatting helpers. Locale-aware, SSR-safe (Node has full `Intl`).
 */
import { intlLocale } from '../i18n/index.svelte';

export { intlLocale };

const dateCache = new Map<string, Intl.DateTimeFormat>();

function formatter(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
	const key = `${locale}|${JSON.stringify(options)}`;
	let fmt = dateCache.get(key);
	if (!fmt) {
		fmt = new Intl.DateTimeFormat(locale, options);
		dateCache.set(key, fmt);
	}
	return fmt;
}

export function isValidDate(value: string | null | undefined): value is string {
	if (!value) return false;
	return !Number.isNaN(new Date(value).getTime());
}

/** `4 déc. 2026` */
export function formatDate(value: string | null | undefined, locale: string = 'fr'): string {
	if (!isValidDate(value)) return '';
	return formatter(locale, { day: 'numeric', month: 'short', year: 'numeric' }).format(new Date(value));
}

/** `4 déc. 2026, 14:02` */
export function formatDateTime(value: string | null | undefined, locale: string = 'fr'): string {
	if (!isValidDate(value)) return '';
	return formatter(locale, {
		day: 'numeric',
		month: 'short',
		year: 'numeric',
		hour: '2-digit',
		minute: '2-digit'
	}).format(new Date(value));
}

/** `il y a 3 jours`, `dans 2 heures` */
export function relativeTime(value: string | null | undefined, locale: string = 'fr'): string {
	if (!isValidDate(value)) return '';
	const diff = new Date(value).getTime() - Date.now();
	const abs = Math.abs(diff);
	const units: [Intl.RelativeTimeFormatUnit, number][] = [
		['year', 365 * 24 * 60 * 60 * 1000],
		['month', 30 * 24 * 60 * 60 * 1000],
		['week', 7 * 24 * 60 * 60 * 1000],
		['day', 24 * 60 * 60 * 1000],
		['hour', 60 * 60 * 1000],
		['minute', 60 * 1000]
	];
	for (const [unit, size] of units) {
		if (abs >= size || unit === 'minute') {
			return new Intl.RelativeTimeFormat(locale, { numeric: 'auto' }).format(
				Math.round(diff / size),
				unit
			);
		}
	}
	return '';
}

export function formatNumber(value: number | null | undefined, locale: string = 'fr'): string {
	if (value === null || value === undefined || Number.isNaN(value)) return '0';
	return new Intl.NumberFormat(locale).format(value);
}

/** Lower-cased, accent-free string for tolerant client-side matching. */
export function normalizeText(value: string | null | undefined): string {
	return (value ?? '')
		.normalize('NFD')
		.replace(/[\u0300-\u036f]/g, '')
		.toLowerCase()
		.trim();
}

export function hostname(url: string | null | undefined): string {
	if (!url) return '';
	try {
		return new URL(url).hostname.replace(/^www\./, '');
	} catch {
		return url;
	}
}

export function initials(name: string | null | undefined): string {
	const parts = (name ?? '')
		.trim()
		.split(/[\s@._-]+/)
		.filter(Boolean);
	if (parts.length === 0) return '?';
	if (parts.length === 1) return parts[0]!.slice(0, 2).toUpperCase();
	return (parts[0]![0]! + parts[parts.length - 1]![0]!).toUpperCase();
}

export function displayName(user: { display_name?: string | null; email: string; username?: string } | null | undefined): string {
	if (!user) return '';
	return user.display_name?.trim() || user.username?.trim() || user.email;
}

export function truncate(value: string | null | undefined, max: number): string {
	const text = value ?? '';
	return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

export function plural(n: number, one: string, many: string): string {
	return n <= 1 ? one : many;
}

/** Lists like `a, b et c`. */
export function joinList(items: string[], locale: string = 'fr'): string {
	if (items.length === 0) return '';
	if (items.length === 1) return items[0]!;
	if (items.length === 2) return `${items[0]} ${locale === 'fr' ? 'et' : 'and'} ${items[1]}`;
	return `${items.slice(0, -1).join(', ')} ${locale === 'fr' ? 'et' : 'and'} ${items[items.length - 1]}`;
}

/** Human readable cron (French UI): keeps it simple on purpose. */
export function describeCron(cron: string | null | undefined, t: (key: string, params?: Record<string, string | number>) => string): string {
	if (!cron) return '';
	const [minute = '*', hour = '*', , , weekday = '*'] = cron.split(/\s+/);
	if (weekday !== '*') {
		const days = weekday.split(',');
		if (days.length === 7 || (days.length === 2 && days[0] === '1' && days[1] === '5')) {
			return hour === '*' ? t('cron.everyHour') : t('cron.dailyAt', { time: `${hour.padStart(2, '0')}:${minute.padStart(2, '0')}` });
		}
		return t('cron.weeklyAt', { time: `${hour.padStart(2, '0')}:${minute.padStart(2, '0')}` });
	}
	if (hour === '*') return minute === '*' ? t('cron.everyMinute') : t('cron.hourlyAt', { minute: minute.padStart(2, '0') });
	return t('cron.dailyAt', { time: `${hour.padStart(2, '0')}:${minute.padStart(2, '0')}` });
}
