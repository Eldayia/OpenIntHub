<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import type { Snippet } from 'svelte';
	import { fade, fly } from 'svelte/transition';
	import { Search, LoaderCircle } from '@lucide/svelte';
	import { api } from '#lib/api/endpoints';
	import { ApiError } from '#lib/api/client';
	import type { SearchResponse } from '#lib/api/types';
	import { hostname } from '#lib/utils/format';
	import { t } from '#lib/i18n/index.svelte';

	type EntryType = 'all' | 'source' | 'category' | 'tag';
	interface Entry {
		type: EntryType;
		label: string;
		href: string;
		sub?: string;
	}

	let { open, onclose }: { open: boolean; onclose: () => void } = $props();

	let query = $state('');
	let results = $state<SearchResponse | null>(null);
	let loading = $state(false);
	let active = $state(0);
	let input = $state<HTMLInputElement | null>(null);
	let list = $state<HTMLElement | null>(null);

	const q = $derived(query.trim());

	const entries = $derived.by(() => {
		const out: Entry[] = [];
		if (q.length < 2) return out;
		out.push({ type: 'all', label: t('palette.all'), href: `/recherche?q=${encodeURIComponent(q)}` });
		for (const source of results?.sources ?? []) {
			out.push({
				type: 'source',
				label: source.name,
				sub: source.categories?.[0]?.name ?? hostname(source.homepage_url),
				href: `/sources/${encodeURIComponent(source.id)}`
			});
		}
		for (const category of results?.categories ?? []) {
			out.push({
				type: 'category',
				label: category.name,
				href: `/explorer?category_slug=${encodeURIComponent(category.slug)}`
			});
		}
		for (const tag of results?.tags ?? []) {
			out.push({ type: 'tag', label: tag.name, href: `/explorer?tag=${encodeURIComponent(tag.slug)}` });
		}
		return out;
	});

	const groups = $derived.by(() => {
		const types: EntryType[] = ['all', 'source', 'category', 'tag'];
		return types
			.map((type) => ({ type, items: entries.filter((entry) => entry.type === type) }))
			.filter((group) => group.items.length > 0);
	});

	// Reset on open and focus the input.
	$effect(() => {
		if (open) {
			query = '';
			results = null;
			active = 0;
			void Promise.resolve().then(() => input?.focus());
		}
	});

	// Debounced search; aborts the in-flight request on every change.
	$effect(() => {
		if (!open || q.length < 2) {
			results = null;
			return;
		}
		const controller = new AbortController();
		const timer = setTimeout(async () => {
			loading = true;
			try {
				results = await api.search.query(q, 8, controller.signal);
				active = 0;
			} catch (error) {
				if (!(error instanceof ApiError && error.code === 'aborted')) results = null;
			} finally {
				loading = false;
			}
		}, 200);
		return () => {
			clearTimeout(timer);
			controller.abort();
		};
	});

	// Keep the active row visible.
	$effect(() => {
		if (active) list?.querySelector('[data-active="true"]')?.scrollIntoView({ block: 'nearest' });
	});

	function go(entry: Entry | undefined) {
		if (!entry) return;
		onclose();
		void goto(entry.href);
	}

	function onKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			event.preventDefault();
			onclose();
		} else if (event.key === 'ArrowDown') {
			event.preventDefault();
			active = Math.min(active + 1, entries.length - 1);
		} else if (event.key === 'ArrowUp') {
			event.preventDefault();
			active = Math.max(active - 1, 0);
		} else if (event.key === 'Enter') {
			event.preventDefault();
			go(entries[active]);
		}
	}

	const groupLabels: Record<EntryType, string> = {
		all: '',
		source: 'palette.sources',
		category: 'palette.categories',
		tag: 'palette.tags'
	};
</script>

<svelte:window
	onkeydown={(event) => {
		if (open) onKeydown(event);
	}}
/>

{#if open}
	<div class="fixed inset-0 z-50 flex items-start justify-center p-4 pt-[12dvh]">
		<button
			type="button"
			class="absolute inset-0 cursor-default bg-slate-950/60 backdrop-blur-sm"
			aria-label={t('common.close')}
			onclick={onclose}
			transition:fade={{ duration: 150 }}
		></button>
		<div
			class="card relative w-full max-w-xl overflow-hidden shadow-xl"
			role="dialog"
			aria-modal="true"
			aria-label={t('layout.palette')}
			transition:fly={{ y: -12, duration: 150 }}
		>
			<div class="flex items-center gap-3 border-b border-border px-4">
				<Search class="size-4 shrink-0 text-text-muted" aria-hidden="true" />
				<input
					bind:this={input}
					bind:value={query}
					type="search"
					class="w-full border-0 bg-transparent py-3 text-sm text-text placeholder:text-text-muted/70 focus:outline-none"
					placeholder={t('layout.palettePlaceholder')}
					aria-label={t('layout.palette')}
					role="combobox"
					aria-expanded="true"
					aria-controls="palette-list"
					aria-activedescendant={entries[active] ? `palette-${active}` : undefined}
				/>
				{#if loading}
					<LoaderCircle class="size-4 shrink-0 animate-spin text-text-muted" aria-hidden="true" />
				{/if}
			</div>

			<ul bind:this={list} id="palette-list" role="listbox" class="max-h-[60dvh] overflow-y-auto p-2" tabindex="-1">
				{#if q.length < 2}
					<li class="px-3 py-6 text-center text-sm text-text-muted">{t('palette.start')}</li>
				{:else if entries.length === 0}
					<li class="px-3 py-6 text-center text-sm text-text-muted" role="option" aria-selected="false">
						{loading ? t('palette.loading') : t('palette.empty', { q })}
					</li>
				{/if}
				{#each groups as group (group.type)}
					{#if group.type !== 'all'}
						<li class="px-3 pt-3 pb-1 text-[11px] font-semibold tracking-wider text-text-muted uppercase" role="presentation">
							{t(groupLabels[group.type])}
						</li>
					{/if}
					{#each group.items as entry (entry.href)}
						{@const index = entries.indexOf(entry)}
						<li id="palette-{index}" role="presentation" class="p-0.5">
							<button
								type="button"
								role="option"
								aria-selected={index === active}
								data-active={index === active}
								class="flex w-full cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-left text-sm {index === active
									? 'bg-accent-soft text-accent'
									: 'text-text'}"
								onmouseenter={() => (active = index)}
								onclick={() => go(entry)}
							>
								<span class="min-w-0 flex-1">
									<span class="block truncate font-medium">{entry.label}</span>
									{#if entry.sub}
										<span class="block truncate text-xs text-text-muted">{entry.sub}</span>
									{/if}
								</span>
							</button>
						</li>
					{/each}
				{/each}
			</ul>

			<p class="border-t border-border bg-surface-2 px-4 py-2 text-[11px] text-text-muted">
				{t('palette.hint')}
			</p>
		</div>
	</div>
{/if}
