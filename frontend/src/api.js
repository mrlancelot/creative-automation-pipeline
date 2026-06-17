// Three calls to the backend. Vite proxies /api/* to the FastAPI dev server.

export async function uploadCampaign(briefFile, assetFiles, logoFile) {
	const form = new FormData();
	form.append("brief", briefFile);
	for (const f of assetFiles) form.append("assets", f);
	if (logoFile) form.append("logo", logoFile);
	return jsonOrThrow(await fetch("/api/campaigns", { method: "POST", body: form }));
}

export async function ideate(id) {
	return jsonOrThrow(await fetch(`/api/campaigns/${id}/ideate`, { method: "POST" }));
}

export async function generate(id, ideation) {
	return jsonOrThrow(
		await fetch(`/api/campaigns/${id}/generate`, {
			method: "POST",
			headers: { "Content-Type": "application/json" },
			body: JSON.stringify(ideation),
		})
	);
}

async function jsonOrThrow(res) {
	const data = await res.json().catch(() => ({}));
	if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
	return data;
}
