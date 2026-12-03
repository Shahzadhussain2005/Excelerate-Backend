import { Hono } from "hono";
import { z } from "zod";
import { and, desc, eq, like, or } from "drizzle-orm";
import { db } from "../db/index.js";
import {
  communityPosts,
  communityComments,
  communityLikes,
  questions
} from "../db/schema.js";
import { ok, fail, nowIso, id } from "../lib/response.js";
import { optionalAuth, requireAuth } from "../middleware/auth.js";

const community = new Hono();

async function shapePost(post, userId) {
  const comments = await db
    .select()
    .from(communityComments)
    .where(eq(communityComments.postId, post.id));
  const roots = comments.filter((c) => !c.parentId);
  const commentList = roots.map((root) => ({
    id: root.id,
    author: root.authorName,
    text: root.text,
    time: root.timeLabel,
    replies: comments
      .filter((c) => c.parentId === root.id)
      .map((r) => ({
        id: r.id,
        author: r.authorName,
        text: r.text,
        time: r.timeLabel
      }))
  }));

  let liked = false;
  if (userId) {
    const likes = await db
      .select()
      .from(communityLikes)
      .where(and(eq(communityLikes.userId, userId), eq(communityLikes.postId, post.id)))
      .limit(1);
    liked = Boolean(likes[0]);
  }

  return {
    id: post.id,
    author: post.authorName,
    subjectId: post.subjectId,
    topicId: post.topicId,
    questionId: post.questionId,
    snippet: post.snippet,
    solution: post.solution,
    code: post.code || undefined,
    likes: post.likes,
    liked,
    comments: commentList.reduce((sum, c) => sum + 1 + (c.replies?.length || 0), 0),
    commentList,
    time: post.timeLabel
  };
}

community.get("/", optionalAuth, async (c) => {
  const user = c.get("user");
  const subjectId = c.req.query("subjectId");
  const topicId = c.req.query("topicId");
  const q = c.req.query("q");

  let rows = await db.select().from(communityPosts).orderBy(desc(communityPosts.createdAt));
  if (subjectId) rows = rows.filter((p) => p.subjectId === subjectId);
  if (topicId) rows = rows.filter((p) => p.topicId === topicId);
  if (q) {
    const needle = q.toLowerCase();
    rows = rows.filter(
      (p) =>
        p.snippet.toLowerCase().includes(needle) ||
        p.solution.toLowerCase().includes(needle) ||
        p.authorName.toLowerCase().includes(needle)
    );
  }

  const shaped = [];
  for (const post of rows) shaped.push(await shapePost(post, user?.id));
  return ok(shaped);
});

community.post("/", requireAuth, async (c) => {
  const user = c.get("user");
  const body = z
    .object({
      questionId: z.string().min(1),
      solution: z.string().min(1),
      snippet: z.string().optional(),
      code: z.string().optional(),
      fileName: z.string().optional()
    })
    .parse(await c.req.json());

  const qRows = await db.select().from(questions).where(eq(questions.id, body.questionId)).limit(1);
  const question = qRows[0];
  if (!question) return fail("Question not found", 404);

  const snippet =
    body.snippet ||
    body.solution.slice(0, 140) + (body.solution.length > 140 ? "…" : "");

  const row = {
    id: id("post"),
    userId: user.id,
    authorName: user.name,
    subjectId: question.subjectId,
    topicId: question.topicId,
    questionId: question.id,
    snippet,
    solution: body.solution,
    code: body.code || null,
    likes: 0,
    timeLabel: "Just now",
    createdAt: nowIso()
  };
  await db.insert(communityPosts).values(row);
  return ok(await shapePost(row, user.id), 201);
});

community.post("/:id/like", requireAuth, async (c) => {
  const user = c.get("user");
  const postId = c.req.param("id");
  const posts = await db.select().from(communityPosts).where(eq(communityPosts.id, postId)).limit(1);
  if (!posts[0]) return fail("Post not found", 404);

  const existing = await db
    .select()
    .from(communityLikes)
    .where(and(eq(communityLikes.userId, user.id), eq(communityLikes.postId, postId)))
    .limit(1);

  if (existing[0]) {
    await db
      .delete(communityLikes)
      .where(and(eq(communityLikes.userId, user.id), eq(communityLikes.postId, postId)));
    await db
      .update(communityPosts)
      .set({ likes: Math.max(0, posts[0].likes - 1) })
      .where(eq(communityPosts.id, postId));
  } else {
    await db.insert(communityLikes).values({ userId: user.id, postId });
    await db
      .update(communityPosts)
      .set({ likes: posts[0].likes + 1 })
      .where(eq(communityPosts.id, postId));
  }

  const updated = await db.select().from(communityPosts).where(eq(communityPosts.id, postId)).limit(1);
  return ok(await shapePost(updated[0], user.id));
});

community.post("/:id/comments", requireAuth, async (c) => {
  const user = c.get("user");
  const postId = c.req.param("id");
  const body = z
    .object({
      text: z.string().min(1),
      parentId: z.string().optional()
    })
    .parse(await c.req.json());

  const posts = await db.select().from(communityPosts).where(eq(communityPosts.id, postId)).limit(1);
  if (!posts[0]) return fail("Post not found", 404);

  const row = {
    id: id("cmt"),
    postId,
    parentId: body.parentId || null,
    authorName: user.name,
    userId: user.id,
    text: body.text,
    timeLabel: "Just now",
    createdAt: nowIso()
  };
  await db.insert(communityComments).values(row);
  return ok(await shapePost(posts[0], user.id), 201);
});

export default community;
