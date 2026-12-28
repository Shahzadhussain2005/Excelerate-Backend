export function ok(data, status = 200) {
  return Response.json({ ok: true, data }, { status });
}

export function fail(error, status = 400, details) {
  const body = { ok: false, error };
  if (details !== undefined) body.details = details;
  return Response.json(body, { status });
}

export function nowIso() {
  return new Date().toISOString();
}

export function id(prefix = "id") {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
}
