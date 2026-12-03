import { Hono } from "hono";
import { z } from "zod";
import { desc, eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { attempts, questions, topics } from "../db/schema.js";
import { ok, fail, nowIso, id } from "../lib/response.js";
import { requireAuth } from "../middleware/auth.js";

const routes = new Hono();

function scoreAttempt(question) {
  const scheme = question.markScheme || [];
  if (question.awarded != null) {
    return {
      awarded: question.awarded,
      markScheme: scheme.map((point) => ({ ...point })),
      feedback: question.feedback || null
    };
  }
  const awarded = scheme.filter((p) => p.earned).length;
  return {
    awarded,
    markScheme: scheme.map((point) => ({ ...point })),
    feedback: question.feedback || null
  };
}

async function buildProgress(userId) {
  const userAttempts = await db.select().from(attempts).where(eq(attempts.userId, userId));
  const allQuestions = await db.select().from(questions);
  const allTopics = await db.select().from(topics);

  const byTopic = {};
  for (const attempt of userAttempts) {
    const q = allQuestions.find((item) => item.id === attempt.questionId);
    if (!q) continue;
    if (!byTopic[q.topicId]) byTopic[q.topicId] = { awarded: 0, total: 0, count: 0 };
    byTopic[q.topicId].awarded += attempt.awarded;
    byTopic[q.topicId].total += attempt.total;
    byTopic[q.topicId].count += 1;
  }

  const topicProgress = allTopics.map((topic) => {
    const stats = byTopic[topic.id] || { awarded: 0, total: 0, count: 0 };
    const percent = stats.total ? Math.round((stats.awarded / stats.total) * 100) : 0;
    return {
      topicId: topic.id,
      subjectId: topic.subjectId,
      name: topic.name,
      percent,
      attempts: stats.count,
      awarded: stats.awarded,
      total: stats.total
    };
  });

  return {
    attempts: userAttempts.map((row) => ({
      id: row.id,
      questionId: row.questionId,
      date: row.createdAt.slice(0, 10),
      awarded: row.awarded,
      total: row.total
    })),
    topics: topicProgress,
    weakTopics: topicProgress
      .filter((t) => t.attempts > 0)
      .sort((a, b) => a.percent - b.percent)
      .slice(0, 5)
  };
}

routes.get("/", requireAuth, async (c) => {
  const user = c.get("user");
  const rows = await db
    .select()
    .from(attempts)
    .where(eq(attempts.userId, user.id))
    .orderBy(desc(attempts.createdAt));
  return ok(
    rows.map((row) => ({
      id: row.id,
      questionId: row.questionId,
      date: row.createdAt.slice(0, 10),
      awarded: row.awarded,
      total: row.total,
      answerText: row.answerText,
      fileName: row.fileName,
      markScheme: row.markSchemeResult,
      feedback: row.feedback
    }))
  );
});

routes.get("/summary", requireAuth, async (c) => ok(await buildProgress(c.get("user").id)));

export const progressRoutes = new Hono();
progressRoutes.get("/", requireAuth, async (c) => ok(await buildProgress(c.get("user").id)));

routes.post("/", requireAuth, async (c) => {
  const user = c.get("user");
  const body = z
    .object({
      questionId: z.string().min(1),
      answerText: z.string().optional(),
      fileName: z.string().optional()
    })
    .parse(await c.req.json());

  const qRows = await db.select().from(questions).where(eq(questions.id, body.questionId)).limit(1);
  const question = qRows[0];
  if (!question) return fail("Question not found", 404);

  const scored = scoreAttempt(question);
  const row = {
    id: id("attempt"),
    userId: user.id,
    questionId: question.id,
    answerText: body.answerText || null,
    fileName: body.fileName || null,
    awarded: scored.awarded,
    total: question.marks,
    markSchemeResult: scored.markScheme,
    feedback: scored.feedback,
    createdAt: nowIso()
  };
  await db.insert(attempts).values(row);
  await db
    .update(questions)
    .set({ attempted: true, awarded: scored.awarded })
    .where(eq(questions.id, question.id));

  return ok(
    {
      id: row.id,
      questionId: row.questionId,
      date: row.createdAt.slice(0, 10),
      awarded: row.awarded,
      total: row.total,
      markScheme: scored.markScheme,
      feedback: scored.feedback
    },
    201
  );
});

export default routes;
