<script lang="ts">
	import { onMount } from 'svelte';
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { asset } from '$app/paths';
	import { fade } from 'svelte/transition';
	import {
		ClipboardCheck,
		Compass,
		FolderTree,
		Folders,
		Inbox,
		Layers,
		LayoutDashboard,
		LogOut,
		Menu,
		RotateCcwClock,
		Search,
		Settings,
		ShieldCheck,
		Sparkles,
		Star,
		Workflow
	} from '@lucide/svelte';
	import type { LayoutData } from './$types';
	import { auth } from '#lib/stores/auth.svelte';
	import { t } from '#lib/i18n/index.svelte';
	import { toast } from '#lib/stores/toast.svelte';
	import { displayName, initials } from '#lib/utils/format';
	import CommandPalette from '#lib/components/CommandPalette.svelte';
	import ThemeToggle from '#lib/components/ThemeToggle.svelte';
	import LocaleToggle from '#lib/components/LocaleToggle.svelte';
	import ApiDown from '#lib/components/ApiDown.svelte';

	let { data, children }: { data: LayoutData; children: Snippet } = $props();

	type Icon = typeof LayoutDashboard;
	interface NavItem {
		href: string;
		labelKey: string;
		icon: Icon;
		/** Extra path prefixes that also mark the item active. */
		match?: string[];
		adminOnly?: boolean;
	}

	const nav: { labelKey: string; items: NavItem[] }[] = [
		{
			labelKey: 'nav.group.discover',
			items: [
				{ href: '/', labelKey: 'nav.dashboard', icon: LayoutDashboard },
				{ href: '/explorer', labelKey: 'nav.explorer', icon: Compass, match: ['/sources'] },
				{ href: '/arborescence', labelKey: 'nav.tree', icon: FolderTree },
				{ href: '/recherche', labelKey: 'nav.search', icon: Search },
				{ href: '/nouveautes', labelKey: 'nav.news', icon: Sparkles }
			]
		},
		{
			labelKey: 'nav.group.organize',
			items: [
				{ href: '/favoris', labelKey: 'nav.favorites', icon: Star },
				{ href: '/collections', labelKey: 'nav.collections', icon: Layers },
				{ href: '/workflows', labelKey: 'nav.workflows', icon: Workflow }
			]
		},
		{
			labelKey: 'nav.group.contribute',
			items: [
				{ href: '/a-verifier', labelKey: 'nav.toVerify', icon: ClipboardCheck },
				{ href: '/suggestions', labelKey: 'nav.suggestions', icon: Inbox },
				{ href: '/historique', labelKey: 'nav.history', icon: RotateCcwClock }
			]
		},
		{
			labelKey: 'nav.group.manage',
			items: [
				{ href: '/categories', labelKey: 'nav.categories', icon: Folders },
				{ href: '/administration', labelKey: 'nav.admin', icon: ShieldCheck, adminOnly: true },
				{ href: '/parametres', labelKey: 'nav.settings', icon: Settings }
			]
		}
	];

	let sidebarOpen = $state(false);
	let paletteOpen = $state(false);
	let userMenuOpen = $state(false);
	let userMenuButton = $state<HTMLButtonElement | null>(null);
	let userMenuPanel = $state<HTMLElement | null>(null);
	let loggingOut = $state(false);

	// The server is the source of truth for the session.
	$effect(() => {
		auth.user = data.user;
	});

	// Close the mobile drawer and the user menu on navigation.
	$effect(() => {
		void page.url.pathname;
		sidebarOpen = false;
		userMenuOpen = false;
	});

	const userName = $derived(displayName(auth.user));
	const visibleNav = $derived(
		nav
			.map((group) => ({ ...group, items: group.items.filter((item) => !item.adminOnly || auth.isAdmin) }))
			.filter((group) => group.items.length > 0)
	);

	function isActive(item: NavItem): boolean {
		const path = page.url.pathname;
		if (item.href === '/') return path === '/';
		return (item.match ?? [item.href]).some((prefix) => path === prefix || path.startsWith(`${prefix}/`));
	}

	function isTyping(target: EventTarget | null): boolean {
		return (
			target instanceof HTMLElement &&
			(target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
		);
	}

	function onKeydown(event: KeyboardEvent) {
		if (event.key === 'Escape') {
			userMenuOpen = false;
			// A modal dialog (Modal, CommandPalette, tree panel) sits above the drawer
			// and closes itself on Escape: let it consume the key first.
			if (sidebarOpen && !document.querySelector('[role="dialog"][aria-modal="true"]')) sidebarOpen = false;
			return;
		}
		if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
			event.preventDefault();
			paletteOpen = !paletteOpen;
			return;
		}
		if (event.key === '/' && !paletteOpen && !isTyping(event.target)) {
			event.preventDefault();
			paletteOpen = true;
		}
	}

	function onWindowClick(event: MouseEvent) {
		if (!userMenuOpen) return;
		const target = event.target;
		if (target instanceof Node && userMenuPanel?.contains(target)) return;
		if (target instanceof Node && userMenuButton?.contains(target)) return;
		userMenuOpen = false;
	}

	async function logout() {
		if (loggingOut) return;
		loggingOut = true;
		await auth.logout();
		loggingOut = false;
		toast.success(t('login.loggedOut'));
		await goto('/login');
	}
</script>

<svelte:window onkeydown={onKeydown} onclick={onWindowClick} />

<a
	href="#main"
	class="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-md focus:bg-accent focus:px-3 focus:py-2 focus:text-sm focus:text-accent-fg"
>
	{t('layout.skipToContent')}
</a>

<div class="flex min-h-dvh">
	{#if sidebarOpen}
		<button
			type="button"
			class="fixed inset-0 z-30 bg-slate-950/50 lg:hidden"
			aria-label={t('layout.closeSidebar')}
			onclick={() => (sidebarOpen = false)}
			transition:fade={{ duration: 150 }}
		></button>
	{/if}

	<aside
		class="fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-border bg-surface transition-transform duration-200 lg:translate-x-0 {sidebarOpen
			? 'translate-x-0'
			: '-translate-x-full'}"
	>
		<a href="/" class="flex h-16 shrink-0 items-center gap-3 border-b border-border px-4">
			<img src={asset('favicon.svg')} alt="" width="32" height="32" class="size-8" />
			<span class="font-semibold text-text">{t('app.name')}</span>
		</a>

		<nav class="scroll-thin min-h-0 flex-1 overflow-y-auto px-3 pb-2" aria-label={t('layout.mainNav')}>
			{#each visibleNav as group (group.labelKey)}
				<p class="px-3 pt-3 pb-0.5 text-[11px] font-semibold tracking-wider text-text-muted uppercase">
					{t(group.labelKey)}
				</p>
				<ul class="space-y-0.5">
					{#each group.items as item (item.href)}
						<li>
							<a
								href={item.href}
								class="nav-link py-1.5 {isActive(item) ? 'nav-link-active' : ''}"
								aria-current={isActive(item) ? 'page' : undefined}
							>
								<item.icon class="size-4 shrink-0" aria-hidden="true" />
								<span class="truncate">{t(item.labelKey)}</span>
							</a>
						</li>
					{/each}
				</ul>
			{/each}
		</nav>

		<div class="shrink-0 border-t border-border p-3">
			<p class="text-[11px] leading-snug text-text-muted">{t('app.tagline')}</p>
			<div class="mt-1.5 flex items-center gap-2">
				<span class="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent">
					{initials(userName)}
				</span>
				<div class="min-w-0 flex-1">
					<p class="truncate text-xs font-medium text-text">{userName}</p>
					{#if auth.user?.email && auth.user.email !== userName}
						<p class="truncate text-[11px] text-text-muted">{auth.user.email}</p>
					{/if}
				</div>
				<button
					type="button"
					class="btn btn-ghost btn-icon size-8 shrink-0 text-text-muted hover:text-danger"
					onclick={logout}
					disabled={loggingOut}
					title={t('common.logout')}
				>
					<LogOut class="size-4" aria-hidden="true" />
					<span class="sr-only">{t('common.logout')}</span>
				</button>
			</div>
		</div>
	</aside>

	<div class="flex min-w-0 flex-1 flex-col lg:pl-64">
		<header class="sticky top-0 z-20 flex h-16 items-center gap-2 border-b border-border bg-surface/90 px-4 backdrop-blur">
			<button
				type="button"
				class="btn btn-ghost btn-icon lg:hidden"
				onclick={() => (sidebarOpen = true)}
				aria-label={t('layout.toggleSidebar')}
			>
				<Menu class="size-5" aria-hidden="true" />
			</button>

			<button
				type="button"
				class="btn btn-ghost flex-1 min-w-0 justify-start gap-3 font-normal md:max-w-md"
				onclick={() => (paletteOpen = true)}
				aria-label={t('layout.quickSearch')}
			>
				<Search class="size-4 text-text-muted" aria-hidden="true" />
				<span class="truncate text-text-muted">{t('layout.palettePlaceholder')}</span>
				<kbd class="kbd ml-auto hidden md:inline" aria-hidden="true">Ctrl K</kbd>
			</button>

			<div class="ml-auto flex items-center gap-1">
				<LocaleToggle />
				<ThemeToggle />
				<div class="relative">
					<button
						bind:this={userMenuButton}
						type="button"
						class="btn btn-ghost btn-icon rounded-full"
						onclick={() => (userMenuOpen = !userMenuOpen)}
						aria-haspopup="menu"
						aria-expanded={userMenuOpen}
						aria-label={t('layout.userMenu')}
					>
						<span
							class="flex size-8 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent"
						>
							{initials(userName)}
						</span>
					</button>
					{#if userMenuOpen}
						<div
							bind:this={userMenuPanel}
							role="menu"
							class="card absolute right-0 mt-2 w-64 p-2 shadow-xl"
							transition:fade={{ duration: 100 }}
						>
							<div class="px-3 py-2">
								<p class="truncate text-sm font-medium text-text">{userName}</p>
								<p class="truncate text-xs text-text-muted">{auth.user?.email}</p>
							</div>
							<div class="my-1 border-t border-border"></div>
							<a href="/parametres" role="menuitem" class="nav-link">
								<Settings class="size-4" aria-hidden="true" />
								{t('nav.settings')}
							</a>
							{#if auth.isAdmin}
								<a href="/administration" role="menuitem" class="nav-link">
									<ShieldCheck class="size-4" aria-hidden="true" />
									{t('nav.admin')}
								</a>
							{/if}
							<div class="my-1 border-t border-border"></div>
							<button
								type="button"
								role="menuitem"
								class="nav-link w-full text-danger"
								onclick={logout}
								disabled={loggingOut}
							>
								<LogOut class="size-4" aria-hidden="true" />
								{t('common.logout')}
							</button>
						</div>
					{/if}
				</div>
			</div>
		</header>

		{#if data.apiDown}
			<div class="px-4 pt-4 lg:px-8">
				<ApiDown compact />
			</div>
		{/if}

		<main id="main" class="min-w-0 flex-1 px-4 py-6 lg:px-8">
			{@render children()}
		</main>
	</div>
</div>

<CommandPalette open={paletteOpen} onclose={() => (paletteOpen = false)} />
