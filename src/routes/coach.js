import { Hono } from "hono";
import { z } from "zod";
import { asc, eq } from "drizzle-orm";
import { db } from "../db/index.js";
import { coachMessages, attempts, questions, topics, contentBlobs } from "../db/schema.js";
import { ok, nowIso, id } from "../lib/response.js";
import { requireAuth } from "../middleware/auth.js";

const coach = new Hono();

async function cannedReply(userId, text, questionId) {
  const lower = String(text || "").toLowerCase();
  const userAttempts = await db.select().from(attempts).where(eq(attempts.userId, userId));
  const allQuestions = await db.select().from(questions);
  const allTopics = await db.select().from(topics);

  const byTopic = {};
  for (const attempt of userAttempts) {
    const q = allQuestions.find((item) => item.id === attempt.questionId);
    if (!q) continue;
    if (!byTopic[q.topicId]) byTopic[q.topicId] = { awarded: 0, total: 0 };
    byTopic[q.topicId].awarded += attempt.awarded;
    byTopic[q.topicId].total += attempt.total;
  }

  const weak = allTopics
    .map((topic) => {
      const stats = byTopic[topic.id];
      if (!stats || !stats.total) return null;
      return {
        topic,
        percent: Math.round((stats.awarded / stats.total) * 100)
      };
    })
    .filter(Boolean)
    .sort((a, b) => a.percent - b.percent)
    .slice(0, 3);

  if (lower.includes("roadmap") || lower.includes("revise") || lower.includes("plan")) {
    if (!weak.length) {
      return "Start with one past-paper question from each subject this week. After you submit, note which mark-scheme points you missed and retry those topics. This is a sample plan for the prototype.";
    }
    const lines = ["Here is a two-week plan based on your lowest marks:"];
    weak.forEach((item, index) => {
      lines.push(
        `${index + 1}. ${item.topic.name} — ${
          index === 0
            ? "two short practice attempts."
            : "one past paper question, then check the mark scheme."
        }`
      );
    });
    lines.push("Finish the week with a mixed set from your weakest topic.");
    lines.push("This is a sample plan for the prototype.");
    return lines.join("\n");
  }

  if (questionId) {
    const q = allQuestions.find((item) => item.id === questionId);
    if (q?.feedback) {
      return `For this question: ${q.feedback}`;
    }
    if (q?.workedSteps?.length) {
      return `Try these steps:\n${q.workedSteps.map((step, i) => `${i + 1}. ${step}`).join("\n")}`;
    }
  }

  if (lower.includes("mark scheme") || lower.includes("lost a mark")) {
    return "Read each mark-scheme point as a checklist. Write the method line first, substitute carefully, then state the final value with its unit.";
  }

  return "Pick one weak topic, attempt two questions, then compare your working to the mark scheme point by point. Ask again if you want a week plan.";
}

coach.get("/messages", requireAuth, async (c) => {
  const user = c.get("user");
  const rows = await db
    .select()
    .from(coachMessages)
    .where(eq(coachMessages.userId, user.id))
    .orderBy(asc(coachMessages.createdAt));

  const promptsBlob = await db
    .select()
    .from(contentBlobs)
    .where(eq(contentBlobs.key, "assistant_prompts"))
    .limit(1);

  return ok({
    messages: rows.map((m) => ({
      id: m.id,
      role: m.role,
      text: m.text,
      questionId: m.questionId || undefined,
      fileName: m.fileName || undefined,
      createdAt: m.createdAt
    })),
    prompts: promptsBlob[0]?.payload || []
  });
});

coach.post("/messages", requireAuth, async (c) => {
  const user = c.get("user");
  const body = z
    .object({
      text: z.string().min(1),
      questionId: z.string().optional(),
      fileName: z.string().optional()
    })
    .parse(await c.req.json());

  const createdAt = nowIso();
  const userMsg = {
    id: id("coach"),
    userId: user.id,
    role: "user",
    text: body.text,
    questionId: body.questionId || null,
    fileName: body.fileName || null,
    createdAt
  };
  await db.insert(coachMessages).values(userMsg);

  const replyText = await cannedReply(user.id, body.text, body.questionId);
  const assistantMsg = {
    id: id("coach"),
    userId: user.id,
    role: "assistant",
    text: replyText,
    questionId: body.questionId || null,
    fileName: null,
    createdAt: nowIso()
  };
  await db.insert(coachMessages).values(assistantMsg);

  return ok(
    {
      userMessage: {
        id: userMsg.id,
        role: "user",
        text: userMsg.text,
        questionId: body.questionId,
        fileName: body.fileName,
        createdAt: userMsg.createdAt
      },
      assistantMessage: {
        id: assistantMsg.id,
        role: "assistant",
        text: assistantMsg.text,
        createdAt: assistantMsg.createdAt
      }
    },
    201
  );
});

export default coach;
