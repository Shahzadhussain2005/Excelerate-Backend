import { Hono } from "hono";
import { asc, eq } from "drizzle-orm";
import { db } from "../db/index.js";
import {
  subjects,
  topics,
  questions,
  contentBlobs,
  attempts,
  reviewItems,
  communityPosts,
  communityComments,
  communityLikes,
  discussions,
  teacherNotes,
  notifications,
  classes,
  classMembers,
  classShares,
  classQuestionStats,
  studentDetails,
  coachMessages,
  users
} from "../db/schema.js";
import { ok } from "../lib/response.js";
import { optionalAuth } from "../middleware/auth.js";
import { mapQuestion } from "./catalogue.js";

const bootstrap = new Hono();

bootstrap.get("/", optionalAuth, async (c) => {
  const user = c.get("user");

  const allSubjects = await db.select().from(subjects);
  const allTopics = await db.select().from(topics);
  const SUBJECTS = allSubjects.map((s) => ({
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

  const QUESTIONS = (await db.select().from(questions)).map(mapQuestion);

  const blobs = await db.select().from(contentBlobs);
  const FIGURES = {};
  const WALKTHROUGHS = {};
  const QUESTION_HISTORY = {};
  const CODE_WORKSPACES = {};
  let ASSISTANT_PROMPTS = [];
  for (const blob of blobs) {
    if (blob.kind === "figure") FIGURES[blob.key.replace(/^figure:/, "")] = blob.payload;
    if (blob.kind === "walkthrough") WALKTHROUGHS[blob.key.replace(/^walkthrough:/, "")] = blob.payload;
    if (blob.kind === "history") QUESTION_HISTORY[blob.key.replace(/^history:/, "")] = blob.payload;
    if (blob.kind === "code") CODE_WORKSPACES[blob.key.replace(/^code:/, "")] = blob.payload;
    if (blob.key === "assistant_prompts") ASSISTANT_PROMPTS = blob.payload;
  }

  const discussionRows = await db.select().from(discussions);
  const QUESTION_DISCUSSION = {};
  for (const row of discussionRows) {
    if (!QUESTION_DISCUSSION[row.questionId]) QUESTION_DISCUSSION[row.questionId] = [];
  }
  for (const questionId of Object.keys(QUESTION_DISCUSSION)) {
    const rows = discussionRows.filter((r) => r.questionId === questionId);
    const roots = rows.filter((r) => !r.parentId);
    QUESTION_DISCUSSION[questionId] = roots.map((root) => ({
      id: root.id,
      author: root.authorName,
      text: root.text,
      time: root.timeLabel,
      replies: rows
        .filter((r) => r.parentId === root.id)
        .map((r) => ({ id: r.id, author: r.authorName, text: r.text, time: r.timeLabel }))
    }));
  }

  let ATTEMPTS = [];
  if (user) {
    const rows = await db.select().from(attempts).where(eq(attempts.userId, user.id));
    ATTEMPTS = rows.map((row) => ({
      id: row.id,
      questionId: row.questionId,
      date: row.createdAt.slice(0, 10),
      awarded: row.awarded,
      total: row.total
    }));
  } else {
    const rows = await db.select().from(attempts).where(eq(attempts.userId, "user_student"));
    ATTEMPTS = rows.map((row) => ({
      id: row.id,
      questionId: row.questionId,
      date: row.createdAt.slice(0, 10),
      awarded: row.awarded,
      total: row.total
    }));
  }

  const REVIEW_ITEMS = (await db.select().from(reviewItems)).map((row) => ({
    id: row.id,
    questionId: row.questionId,
    status: row.status,
    aiCheck: row.aiCheck,
    waiting: row.waiting,
    submittedBy: row.submittedBy,
    reasons: row.reasons || [],
    similarQuestionId: row.similarQuestionId,
    comment: row.comment || undefined
  }));

  const posts = await db.select().from(communityPosts);
  const comments = await db.select().from(communityComments);
  const likes = user
    ? await db.select().from(communityLikes).where(eq(communityLikes.userId, user.id))
    : [];
  const likedSet = new Set(likes.map((l) => l.postId));

  const COMMUNITY_POSTS = posts.map((post) => {
    const postComments = comments.filter((c) => c.postId === post.id);
    const roots = postComments.filter((c) => !c.parentId);
    const commentList = roots.map((root) => ({
      id: root.id,
      author: root.authorName,
      text: root.text,
      time: root.timeLabel,
      replies: postComments
        .filter((c) => c.parentId === root.id)
        .map((r) => ({ id: r.id, author: r.authorName, text: r.text, time: r.timeLabel }))
    }));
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
      liked: likedSet.has(post.id),
      comments: commentList.reduce((sum, c) => sum + 1 + (c.replies?.length || 0), 0),
      commentList,
      time: post.timeLabel
    };
  });

  const TEACHER_NOTES = (await db.select().from(teacherNotes)).map((row) => ({
    id: row.id,
    title: row.title,
    subjectId: row.subjectId,
    topicId: row.topicId,
    teacher: row.teacherName,
    time: row.timeLabel,
    isNew: Boolean(row.isNew),
    excerpt: row.excerpt,
    body: row.body || []
  }));

  const allNotifications = await db.select().from(notifications);
  const NOTIFICATIONS = allNotifications
    .filter((n) => !user || n.audience === user.role)
    .map((n) => ({
      id: n.id,
      audience: n.audience,
      text: n.text,
      time: n.timeLabel,
      unread: Boolean(n.unread),
      route: n.route
    }));

  const classRows = await db.select().from(classes);
  const CLASSES = classRows.map((row) => ({
    id: row.id,
    name: row.name,
    code: row.code,
    students: row.studentCount,
    subjectId: row.subjectId
  }));

  const memberRows = await db.select().from(classMembers);
  const CLASS_STUDENTS = {};
  for (const row of classRows) {
    CLASS_STUDENTS[row.id] = memberRows
      .filter((m) => m.classId === row.id)
      .sort((a, b) => a.sortIndex - b.sortIndex)
      .map((m) => ({ name: m.name, progress: m.progress, lastActive: m.lastActive }));
  }

  const shareRows = await db.select().from(classShares);
  const CLASS_SHARED = {};
  for (const row of classRows) {
    CLASS_SHARED[row.id] = shareRows
      .filter((s) => s.classId === row.id)
      .map((s) => ({
        type: s.type,
        title: s.title,
        detail: s.detail,
        noteId: s.noteId || undefined,
        questionIds: s.questionIds || undefined
      }));
  }

  const statsRows = await db.select().from(classQuestionStats);
  const CLASS_ATTEMPTS = {};
  for (const s of statsRows) {
    if (!CLASS_ATTEMPTS[s.classId]) CLASS_ATTEMPTS[s.classId] = {};
    CLASS_ATTEMPTS[s.classId][s.questionId] = {
      attempts: s.attempts,
      average: s.average,
      distribution: s.distribution,
      missed: s.missed
    };
  }

  const detailRows = await db.select().from(studentDetails);
  const STUDENT_DETAIL = {};
  for (const d of detailRows) {
    STUDENT_DETAIL[`${d.classId}:${d.memberIndex}`] = {
      attempts: d.attempts,
      skills: d.skills
    };
  }

  const PROFILES = {
    student: { name: "Aisha Khan", email: "student@excelerate.app", initials: "AK" },
    teacher: { name: "Mr Patel", email: "teacher@excelerate.app", initials: "MP" },
    reviewer: { name: "R. Chen", email: "reviewer@excelerate.app", initials: "RC" }
  };
  if (user) {
    PROFILES[user.role] = { name: user.name, email: user.email, initials: user.initials };
  }

  let ASSISTANT_MESSAGES = [];
  if (user) {
    const msgRows = await db
      .select()
      .from(coachMessages)
      .where(eq(coachMessages.userId, user.id))
      .orderBy(asc(coachMessages.createdAt));
    ASSISTANT_MESSAGES = msgRows.map((m) => ({
      id: m.id,
      from: m.role === "assistant" ? "assistant" : "user",
      text: m.text,
      questionId: m.questionId || undefined,
      file: m.fileName || undefined
    }));
  }

  return ok({
    user: user || null,
    SUBJECTS,
    QUESTIONS,
    FIGURES,
    QUESTION_HISTORY,
    QUESTION_DISCUSSION,
    WALKTHROUGHS,
    ATTEMPTS,
    REVIEW_ITEMS,
    ASSISTANT_MESSAGES,
    ASSISTANT_PROMPTS,
    CODE_WORKSPACES,
    COMMUNITY_POSTS,
    TEACHER_NOTES,
    NOTIFICATIONS,
    CLASSES,
    PROFILES,
    CLASS_STUDENTS,
    CLASS_SHARED,
    CLASS_ATTEMPTS,
    STUDENT_DETAIL
  });
});

export default bootstrap;
