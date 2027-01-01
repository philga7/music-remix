export const STEMS = ['drums', 'bass', 'other', 'vocals'] as const;
export type Stem = (typeof STEMS)[number];

export type Job = {
	id: string;
	name: string;
	state: 'uploading' | 'splitting' | 'done' | 'failed';
	error: string | null;
	elapsed: number;
};

export type Split = {
	id: string;
	name: string;
	seconds: number;
	created: string;
	stems: Record<Stem, string>;
};

export type State = {
	ready: boolean;
	problem: string | null;
	command: string | null;
	job: Job | null;
	splits: Split[];
};

async function request(path: string, init?: RequestInit): Promise<Response> {
	let response: Response;
	try {
		response = await fetch(path, init);
	} catch {
		throw new Error('Music Remix is not answering. Is it still running?');
	}
	if (!response.ok) {
		const body: unknown = await response.json().catch(() => null);
		const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : null;
		throw new Error(typeof detail === 'string' ? detail : `Something went wrong (${response.status}).`);
	}
	return response;
}

export async function getState(): Promise<State> {
	return (await request('/api/splits')).json();
}

export async function startSplit(song: File): Promise<void> {
	await request('/api/splits', {
		method: 'POST',
		headers: { 'x-song-name': encodeURIComponent(song.name) },
		body: song,
	});
}

export async function deleteSplit(id: string): Promise<void> {
	await request(`/api/splits/${id}`, { method: 'DELETE' });
}

export function clock(seconds: number): string {
	const whole = Math.floor(seconds);
	return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}
