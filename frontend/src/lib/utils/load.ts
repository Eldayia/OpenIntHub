/**
 * Helpers for `load` functions: fetch data without turning an API outage
 * into a SvelteKit error page, so each page can render its own empty state.
 */
import { ApiError } from '../api/client';

export interface LoadError {
	status: number;
	code: string;
	detail: string;
}

export type Safe<T> = { data: T; error: null } | { data: null; error: LoadError };

export async function safe<T>(run: () => Promise<T>): Promise<Safe<T>> {
	try {
		return { data: await run(), error: null };
	} catch (error) {
		return { data: null, error: toLoadError(error) };
	}
}

export function toLoadError(error: unknown): LoadError {
	if (error instanceof ApiError) {
		return { status: error.status, code: error.code, detail: error.detail };
	}
	return { status: 0, code: 'unknown', detail: error instanceof Error ? error.message : String(error) };
}

/** True when the API (or the proxy in front of it) could not be reached. */
export function isApiDown(error: LoadError | null | undefined): boolean {
	if (!error) return false;
	return error.status === 0 || error.status === 502 || error.status === 503 || error.status === 504;
}

/** True when the API answered "not found" (feature not deployed yet, or gone). */
export function isNotFound(error: LoadError | null | undefined): boolean {
	return error?.status === 404;
}
