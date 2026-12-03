import { Hono } from "hono";
import { z } from "zod";
import { ok, fail } from "../lib/response.js";

const rag = new Hono();

const RAG_URL = (process.env.RAG_SERVICE_URL || "http://127.0.0.1:8790").replace(/\/$/, "");

async function ragFetch(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), Number(process.env.RAG_TIMEOUT_MS || 60000));
  try {
    const res = await fetch(`${RAG_URL}${path}`, {
      ...options,
      signal: controller.signal,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {})
      }
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      const message = payload?.detail || payload?.error || res.statusText || "RAG service error";
      const err = new Error(typeof message === "string" ? message : JSON.stringify(message));
      err.status = res.status;
      throw err;
    }
    return payload;
  } finally {
    clearTimeout(timer);
  }
}

rag.get("/health", async (c) => {
  try {
    const payload = await ragFetch("/health");
    return ok({
      ...(payload.data || payload),
      proxy: "excelerate-api",
      ragUrl: RAG_URL
    });
  } catch (err) {
    return fail(
      `RAG service unavailable at ${RAG_URL}. Start it with: npm run rag:dev`,
      503
    );
  }
});

rag.get("/subjects", async (c) => {
  try {
    const payload = await ragFetch("/subjects");
    return ok(payload.data || payload);
  } catch (err) {
    return fail(err.message || "RAG subjects failed", err.status || 503);
  }
});

rag.post("/search", async (c) => {
  try {
    const body = z
      .object({
        query: z.string().min(1),
        subject: z.enum(["cs", "physics"]).default("cs"),
        years: z.array(z.number().int()).optional(),
        papers: z.array(z.number().int()).optional(),
        sessions: z.array(z.string()).optional(),
        min_marks: z.number().int().optional(),
        topic: z.string().optional(),
        top_questions: z.number().int().min(1).max(30).optional(),
        use_dense: z.boolean().optional().default(true),
        use_reranker: z.boolean().optional().default(false),
        use_llm_expand: z.boolean().optional().default(false)
      })
      .parse(await c.req.json());

    const payload = await ragFetch("/search", {
      method: "POST",
      body: JSON.stringify(body)
    });
    return ok(payload.data || payload);
  } catch (err) {
    if (err?.name === "ZodError") return fail("Validation failed", 400, err.errors);
    return fail(err.message || "RAG search failed", err.status || 503);
  }
});

rag.get("/search", async (c) => {
  try {
    const q = c.req.query("q");
    if (!q) return fail("Query parameter q is required", 400);
    const subject = c.req.query("subject") || "cs";
    const top = c.req.query("top") || "8";
    const dense = c.req.query("dense") !== "0";
    const params = new URLSearchParams({ q, subject, top, dense: dense ? "true" : "false" });
    const payload = await ragFetch(`/search?${params.toString()}`);
    return ok(payload.data || payload);
  } catch (err) {
    return fail(err.message || "RAG search failed", err.status || 503);
  }
});

rag.get("/catalogue", async (c) => {
  try {
    const params = new URLSearchParams();
    const subject = c.req.query("subject") || "cs";
    params.set("subject", subject);
    for (const key of ["topic", "year", "paper", "limit", "offset"]) {
      const value = c.req.query(key);
      if (value != null && value !== "") params.set(key, value);
    }
    const payload = await ragFetch(`/catalogue?${params.toString()}`);
    return ok(payload.data || payload);
  } catch (err) {
    return fail(err.message || "RAG catalogue failed", err.status || 503);
  }
});

rag.get("/question", async (c) => {
  try {
    const paperKey = c.req.query("paper_key");
    const questionNo = c.req.query("question_no");
    if (!paperKey || !questionNo) return fail("paper_key and question_no are required", 400);
    const params = new URLSearchParams({
      paper_key: paperKey,
      question_no: String(questionNo),
      subject: c.req.query("subject") || "cs"
    });
    const payload = await ragFetch(`/question?${params.toString()}`);
    return ok(payload.data || payload);
  } catch (err) {
    return fail(err.message || "RAG question failed", err.status || 503);
  }
});

export default rag;
