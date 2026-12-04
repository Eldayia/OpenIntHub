/**
 * Slugs as the API accepts them: `^[a-z0-9]+(?:-[a-z0-9]+)*$` (lowercase
 * ASCII, hyphen separated, no leading/trailing hyphen).
 */
import { normalizeText } from './format';

export const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

/** Same bound as the API `SlugStr` fields. */
export const SLUG_MAX_LENGTH = 120;

/** `Recherche d'images (OSINT) !` -> `recherche-d-images-osint`. */
export function slugify(value: string): string {
	return normalizeText(value)
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '')
		.slice(0, SLUG_MAX_LENGTH)
		.replace(/-+$/g, '');
}

export function isValidSlug(value: string): boolean {
	return SLUG_PATTERN.test(value);
}
