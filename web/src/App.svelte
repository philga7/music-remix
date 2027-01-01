<script lang="ts">
	import { onMount } from 'svelte';
	import { clock, deleteSplit, getState, startSplit, type State } from './api';
	import SplitPanel from './SplitPanel.svelte';

	let app = $state<State | null>(null);
	let problem = $state('');
	let sending = $state(false);
	let picker = $state<HTMLInputElement>();

	const job = $derived(app?.job ?? null);
	const busy = $derived(sending || job?.state === 'uploading' || job?.state === 'splitting');

	// Asks once a second, so the page is right after a reload and in a second tab too.
	onMount(() => {
		let timer: number;
		let stopped = false;
		async function look() {
			await refresh();
			if (!stopped) timer = window.setTimeout(look, 1000);
		}
		void look();
		return () => {
			stopped = true;
			window.clearTimeout(timer);
		};
	});

	let unreachable = $state('');

	async function refresh() {
		try {
			const next = await getState();
			// A song that started since then makes an older message out of date.
			if (next.job && next.job.id !== app?.job?.id) problem = '';
			app = next;
			unreachable = '';
		} catch (error) {
			unreachable = message(error);
		}
	}

	async function choose() {
		const song = picker?.files?.[0];
		if (picker) picker.value = ''; // so that the same song can be chosen again
		if (!song) return;
		problem = '';
		sending = true;
		try {
			await startSplit(song);
		} catch (error) {
			problem = message(error);
		}
		await refresh();
		sending = false;
	}

	async function remove(id: string) {
		problem = '';
		try {
			await deleteSplit(id);
		} catch (error) {
			problem = message(error);
		}
		await refresh();
	}

	function message(error: unknown): string {
		return error instanceof Error ? error.message : 'Something went wrong.';
	}
</script>

<div class="page">
	<header>
		<h1>music-remix</h1>
		<p class="note">This computer only</p>
	</header>

	<main>
		<h2>Split a song</h2>
		<p class="intro">
			Choose a song you own. It is split into drums, bass, other and vocals on this Mac. Your original is not touched.
		</p>

		{#if unreachable}
			<p class="status failed" role="alert">{unreachable}</p>
		{:else if app && !app.ready}
			<section class="panel" aria-labelledby="setup">
				<h3 id="setup">Not ready yet</h3>
				<p class="text">{app.problem}</p>
				{#if app.command}
					<p class="text">Run this in the music-remix folder. It downloads about 168 MB, once:</p>
					<pre><code>{app.command}</code></pre>
				{/if}
			</section>
		{:else if app}
			<input
				bind:this={picker}
				type="file"
				accept="audio/*,.wav,.aif,.aiff,.mp3,.m4a,.flac"
				aria-label="Song to split"
				tabindex="-1"
				hidden
				onchange={choose}
			/>
			<div class="choose">
				<button class="main" disabled={busy} onclick={() => picker?.click()}>Choose a song</button>
				<p class="status" role="status">
					{#if problem}
						<span class="failed">{problem}</span>
					{:else if sending || job?.state === 'uploading'}
						<span class="running">Copying the song</span>
					{:else if job?.state === 'splitting'}
						<span class="running">Splitting</span>
						{job.name}
						<span aria-hidden="true">{clock(job.elapsed)}</span>
					{:else if job?.state === 'failed'}
						<span class="failed">Not split</span>
						{job.name}. {job.error}
					{:else if job?.state === 'done'}
						<span class="done">Done</span>
						{job.name}, in {clock(job.elapsed)}
					{:else}
						WAV, AIFF, MP3, M4A or FLAC
					{/if}
				</p>
			</div>
		{/if}

		{#if app?.splits.length}
			<section class="panel" aria-labelledby="splits">
				<h3 id="splits">Splits</h3>
				<ul>
					{#each app.splits as split, index (split.id)}
						<SplitPanel {split} open={index === 0} ondelete={remove} />
					{/each}
				</ul>
			</section>
		{/if}
	</main>
</div>

<style>
	.page {
		padding: 1.25rem 1.5rem 3rem;
	}

	header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 1rem;
		min-height: 2rem;
		padding-bottom: 0.9rem;
		border-bottom: 1px solid var(--ledger-line);
	}

	h1,
	.note,
	.status {
		margin: 0;
		font-family: var(--font-mono);
	}

	h1 {
		font-size: 0.8125rem;
		font-weight: 600;
	}

	.note,
	.status {
		font-size: 0.75rem;
		color: var(--ledger-secondary);
	}

	.status {
		min-width: 0;
		overflow-wrap: anywhere;
	}

	.running {
		color: var(--ledger-amber);
	}

	.done {
		color: var(--ledger-green);
	}

	.failed {
		color: var(--ledger-red);
	}

	main {
		max-width: 44rem;
	}

	h2 {
		margin: 1.5rem 0 0;
		font-size: 1.25rem;
		font-weight: 600;
		letter-spacing: -0.01em;
	}

	.intro {
		margin: 0.4rem 0 1.1rem;
		color: var(--ledger-secondary);
	}

	.choose {
		display: flex;
		align-items: center;
		gap: 1rem;
	}

	.main {
		flex: none;
		border-color: var(--ledger-blue);
		color: var(--ledger-blue);
	}

	.panel {
		margin-top: 1.1rem;
		padding: 0.9rem 1rem 0.3rem;
		background: var(--ledger-panel);
		border: 1px solid var(--ledger-line);
		border-radius: var(--radius-xl);
	}

	h3 {
		margin: 0 0 0.6rem;
		font-family: var(--font-mono);
		font-size: 0.7rem;
		font-weight: 400;
		letter-spacing: 0.08em;
		color: var(--ledger-muted);
	}

	.text {
		margin: 0 0 0.6rem;
		font-size: 0.875rem;
	}

	pre {
		margin: 0 0 0.6rem;
		padding: 0.6rem 0.75rem;
		overflow-x: auto;
		background: var(--ledger-bg);
		border: 1px solid var(--ledger-field-line);
		border-radius: var(--radius-md);
		font-family: var(--font-mono);
		font-size: 0.8125rem;
	}

	code {
		font-family: inherit;
	}

	ul {
		margin: 0;
		padding: 0;
		list-style: none;
	}

	@media (max-width: 39.99rem) {
		.page {
			padding: 1rem 0.9rem 2.5rem;
		}

		.choose {
			flex-direction: column;
			align-items: stretch;
			gap: 0.6rem;
		}
	}
</style>
