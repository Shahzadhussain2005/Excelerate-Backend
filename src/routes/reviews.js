import { Hono } from "hono";
import { z } from "zod";
import { eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { reviewItems, questions } from "../db/schema.js";
import { ok, fail } from "../lib/response.js";
import { requireAuth, requireRole } from "../middleware/auth.js";
import { mapQuestion } from "./catalogue.js";

const reviews = new Hono();

function mapReview(row) {
  return {
    id: row.id,
    questionId: row.questionId,
    status: row.status,
    aiCheck: row.aiCheck,
    waiting: row.waiting,
    submittedBy: row.submittedBy,
    reasons: row.reasons || [],
    similarQuestionId: row.similarQuestionId,
    comment: row.comment || undefined
  };
}

reviews.get("/", requireAuth, requireRole("reviewer"), async (c) => {
  const rows = await db.select().from(reviewItems);
  return ok(rows.map(mapReview));
});

reviews.get("/:id", requireAuth, requireRole("reviewer"), async (c) => {
  const rows = await db.select().from(reviewItems).where(eq(reviewItems.id, c.req.param("id"))).limit(1);
  if (!rows[0]) return fail("Review item not found", 404);
  const q = await db.select().from(questions).where(eq(questions.id, rows[0].questionId)).limit(1);
  return ok({
    ...mapReview(rows[0]),
    question: q[0] ? mapQuestion(q[0]) : null
  });
});

reviews.patch("/:id", requireAuth, requireRole("reviewer"), async (c) => {
  const body = z
    .object({
      status: z.enum(["Approved", "Rejected", "Published", "Draft", "AI-checked", "Flagged"]).optional(),
      comment: z.string().optional(),
      stem: z.string().optional()
    })
    .parse(await c.req.json());

  const rows = await db.select().from(reviewItems).where(eq(reviewItems.id, c.req.param("id"))).limit(1);
  if (!rows[0]) return fail("Review item not found", 404);

  const patch = {};
  if (body.status) patch.status = body.status;
  if (body.comment !== undefined) patch.comment = body.comment;
  if (Object.keys(patch).length) {
    await db.update(reviewItems).set(patch).where(eq(reviewItems.id, rows[0].id));
  }

  if (body.stem) {
    await db.update(questions).set({ stem: body.stem }).where(eq(questions.id, rows[0].questionId));
  }

  if (body.status === "Published" || body.status === "Approved") {
    await db
      .update(questions)
      .set({ published: true })
      .where(eq(questions.id, rows[0].questionId));
  }
  if (body.status === "Rejected") {
    await db
      .update(questions)
      .set({ published: false })
      .where(eq(questions.id, rows[0].questionId));
  }

  const updated = await db.select().from(reviewItems).where(eq(reviewItems.id, rows[0].id)).limit(1);
  const q = await db.select().from(questions).where(eq(questions.id, rows[0].questionId)).limit(1);
  return ok({
    ...mapReview(updated[0]),
    question: q[0] ? mapQuestion(q[0]) : null
  });
});

export default reviews;
