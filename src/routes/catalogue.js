import { Hono } from "hono";
import { and, eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { subjects, topics, questions, contentBlobs } from "../db/schema.js";
import { ok, fail } from "../lib/response.js";

const catalogue = new Hono();

function mapQuestion(row) {
  return {
    id: row.id,
    subjectId: row.subjectId,
    topicId: row.topicId,
    kind: row.kind,
    source: row.source,
    year: row.year,
    paper: row.paper,
    marks: row.marks,
    difficulty: row.difficulty,
    stem: row.stem,
    diagram: row.diagram,
    attempted: Boolean(row.attempted),
    awarded: row.awarded,
    markScheme: row.markScheme || [],
    answers: row.answers || undefined,
    feedback: row.feedback || undefined,
    workedSteps: row.workedSteps || undefined
  };
}

catalogue.get("/subjects", async (c) => {
  const allSubjects = await db.select().from(subjects);
  const allTopics = await db.select().from(topics);
  const data = allSubjects.map((s) => ({
    id: s.id,
    code: s.code,
    name: s.name,
    topics: allTopics
      .filter((t) => t.subjectId === s.id)
      .map((t) => ({
        id: t.id,
        name: t.name,
        description: t.description,
        questionCount: t.questionCount,
        done: t.done
      }))
  }));
  return ok(data);
});

catalogue.get("/topics", async (c) => {
  const subjectId = c.req.query("subjectId");
  const rows = subjectId
    ? await db.select().from(topics).where(eq(topics.subjectId, subjectId))
    : await db.select().from(topics);
  return ok(rows);
});

catalogue.get("/questions", async (c) => {
  const subjectId = c.req.query("subjectId");
  const topicId = c.req.query("topicId");
  const kind = c.req.query("kind");
  const filters = [eq(questions.published, true)];
  if (subjectId) filters.push(eq(questions.subjectId, subjectId));
  if (topicId) filters.push(eq(questions.topicId, topicId));
  if (kind) filters.push(eq(questions.kind, kind));
  const rows = await db.select().from(questions).where(and(...filters));
  return ok(rows.map(mapQuestion));
});

catalogue.get("/questions/:id", async (c) => {
  const rows = await db.select().from(questions).where(eq(questions.id, c.req.param("id"))).limit(1);
  if (!rows[0]) return fail("Question not found", 404);
  return ok(mapQuestion(rows[0]));
});

catalogue.get("/questions/:id/stats", async (c) => {
  const key = `history:${c.req.param("id")}`;
  const rows = await db.select().from(contentBlobs).where(eq(contentBlobs.key, key)).limit(1);
  return ok(rows[0]?.payload || { years: [], papers: [], frequency: 0 });
});

catalogue.get("/questions/:id/walkthrough", async (c) => {
  const key = `walkthrough:${c.req.param("id")}`;
  const rows = await db.select().from(contentBlobs).where(eq(contentBlobs.key, key)).limit(1);
  if (!rows[0]) return fail("Walkthrough not found", 404);
  return ok(rows[0].payload);
});

catalogue.get("/questions/:id/figure", async (c) => {
  const key = `figure:${c.req.param("id")}`;
  const rows = await db.select().from(contentBlobs).where(eq(contentBlobs.key, key)).limit(1);
  if (!rows[0]) return fail("Figure not found", 404);
  return ok(rows[0].payload);
});

catalogue.get("/questions/:id/code-workspace", async (c) => {
  const key = `code:${c.req.param("id")}`;
  const rows = await db.select().from(contentBlobs).where(eq(contentBlobs.key, key)).limit(1);
  if (!rows[0]) return fail("Code workspace not found", 404);
  return ok(rows[0].payload);
});

export default catalogue;
export { mapQuestion };
