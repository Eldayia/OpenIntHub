/**
 * Toast notifications. `toast.error('...')` pushes a message; `<Toaster />`
 * (root layout) renders and auto-dismisses them.
 */
export type ToastKind = 'success' | 'error' | 'info' | 'warning';

export interface ToastItem {
	id: number;
	kind: ToastKind;
	message: string;
	detail?: string;
	duration: number;
}

export interface ToastOptions {
	/** Secondary line (e.g. the API error detail). */
	detail?: string;
	/** Milliseconds before auto-dismiss; `0` keeps it until closed. Default 5000 (8000 for errors). */
	duration?: number;
}

const state = $state<{ items: ToastItem[] }>({ items: [] });
let sequence = 0;

function push(kind: ToastKind, message: string, options: ToastOptions = {}): number {
	const id = ++sequence;
	const duration = options.duration ?? (kind === 'error' ? 8000 : 5000);
	state.items.push({ id, kind, message, detail: options.detail, duration });
	if (duration > 0 && typeof window !== 'undefined') {
		window.setTimeout(() => dismissToast(id), duration);
	}
	return id;
}

export function dismissToast(id: number): void {
	const index = state.items.findIndex((item) => item.id === id);
	if (index >= 0) state.items.splice(index, 1);
}

export const toasts = {
	get items(): readonly ToastItem[] {
		return state.items;
	},
	get count(): number {
		return state.items.length;
	},
	clear(): void {
		state.items.length = 0;
	}
};

export const toast = {
	success: (message: string, options?: ToastOptions) => push('success', message, options),
	error: (message: string, options?: ToastOptions) => push('error', message, options),
	info: (message: string, options?: ToastOptions) => push('info', message, options),
	warning: (message: string, options?: ToastOptions) => push('warning', message, options),
	dismiss: dismissToast
};
