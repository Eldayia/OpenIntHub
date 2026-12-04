/**
 * Session state. The server decides who the user is (`(app)/+layout.server.ts`
 * feeds `auth.user`); this store mirrors it client-side and performs the
 * login/logout round-trips with the browser `fetch` so cookies are set
 * directly on the response.
 */
import { ApiError, setUnauthorizedHandler } from '../api/client';
import { api } from '../api/endpoints';
import type { UserRead } from '../api/types';

export type LoginResult =
	| { ok: true; user: UserRead }
	| { ok: false; reason: 'totp_required' }
	| { ok: false; reason: 'error'; error: unknown };

const state = $state<{ user: UserRead | null }>({ user: null });

const auth = {
	get user(): UserRead | null {
		return state.user;
	},
	set user(user: UserRead | null) {
		state.user = user;
	},
	get isAdmin(): boolean {
		return state.user?.is_admin === true;
	},
	get isAuthenticated(): boolean {
		return state.user !== null;
	},

	/**
	 * `POST /auth/login`. A 401 with `code=totp_required` is reported as
	 * such so the login page can ask for the code; everything else is an
	 * error to display.
	 */
	async login(email: string, password: string, totpCode?: string): Promise<LoginResult> {
		try {
			const response = await api.auth.login({
				email: email.trim(),
				password,
				totp_code: totpCode || undefined
			});
			state.user = response.user;
			return { ok: true, user: response.user };
		} catch (error) {
			if (error instanceof ApiError && error.status === 401 && error.code === 'totp_required') {
				return { ok: false, reason: 'totp_required' };
			}
			return { ok: false, reason: 'error', error };
		}
	},

	async logout(): Promise<void> {
		try {
			await api.auth.logout();
		} catch {
			// The session is already gone server-side: clear it locally anyway.
		}
		state.user = null;
	},

	/** `GET /auth/me`; clears the session on any failure. */
	async refresh(): Promise<UserRead | null> {
		try {
			const user = await api.auth.me();
			state.user = user;
			return user;
		} catch {
			state.user = null;
			return null;
		}
	}
};

setUnauthorizedHandler(() => {
	state.user = null;
	if (typeof window === 'undefined') return;
	const returnTo = encodeURIComponent(window.location.pathname + window.location.search);
	window.location.assign(`/login?redirectTo=${returnTo}`);
});

export { auth };
