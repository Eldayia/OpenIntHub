/**
 * Shared mutation helper: one "busy" slot per page (holding the key of the
 * action in progress) and a toast on failure, so every page that writes to
 * the API reports errors the same way.
 */
import { toast } from '../stores/toast.svelte';
import { errorToast } from './errors';

export function useAction() {
	let busy = $state<string | null>(null);

	/**
	 * Runs `fn` unless another action is already in progress (then: no-op).
	 * A failure is shown as a toast unless `silent`; handle a specific error
	 * inside `fn` (and return) to keep it off the toast bar.
	 */
	async function run(key: string, fn: () => Promise<void>, options: { silent?: boolean } = {}): Promise<boolean> {
		if (busy !== null) return false;
		busy = key;
		try {
			await fn();
			return true;
		} catch (error) {
			if (!options.silent) {
				const message = errorToast(error);
				toast.error(message.message, { detail: message.detail });
			}
			return false;
		} finally {
			busy = null;
		}
	}

	return {
		/** Key of the action in progress, or `null`. */
		get busy(): string | null {
			return busy;
		},
		/** True while an action runs (disables the other buttons of the page). */
		get isBusy(): boolean {
			return busy !== null;
		},
		run
	};
}
