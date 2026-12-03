import { sqliteTable, text, integer, real, primaryKey } from "drizzle-orm/sqlite-core";

export const users = sqliteTable("users", {
  id: text("id").primaryKey(),
  email: text("email").notNull().unique(),
  passwordHash: text("password_hash").notNull(),
  name: text("name").notNull(),
  role: text("role").notNull(),
  initials: text("initials").notNull(),
  createdAt: text("created_at").notNull()
});

export const subjects = sqliteTable("subjects", {
  id: text("id").primaryKey(),
  code: text("code").notNull(),
  name: text("name").notNull()
});

export const topics = sqliteTable("topics", {
  id: text("id").primaryKey(),
  subjectId: text("subject_id").notNull(),
  name: text("name").notNull(),
  description: text("description").notNull(),
  questionCount: integer("question_count").notNull().default(0),
  done: integer("done").notNull().default(0)
});

export const questions = sqliteTable("questions", {
  id: text("id").primaryKey(),
  subjectId: text("subject_id").notNull(),
  topicId: text("topic_id").notNull(),
  kind: text("kind").notNull(),
  source: text("source"),
  year: integer("year"),
  paper: integer("paper"),
  marks: integer("marks").notNull(),
  difficulty: text("difficulty").notNull(),
  stem: text("stem").notNull(),
  diagram: text("diagram"),
  attempted: integer("attempted", { mode: "boolean" }).notNull().default(false),
  awarded: integer("awarded"),
  markScheme: text("mark_scheme", { mode: "json" }).notNull(),
  answers: text("answers", { mode: "json" }),
  feedback: text("feedback"),
  workedSteps: text("worked_steps", { mode: "json" }),
  published: integer("published", { mode: "boolean" }).notNull().default(true)
});

export const contentBlobs = sqliteTable("content_blobs", {
  key: text("key").primaryKey(),
  kind: text("kind").notNull(),
  payload: text("payload", { mode: "json" }).notNull()
});

export const attempts = sqliteTable("attempts", {
  id: text("id").primaryKey(),
  userId: text("user_id").notNull(),
  questionId: text("question_id").notNull(),
  answerText: text("answer_text"),
  fileName: text("file_name"),
  awarded: integer("awarded").notNull(),
  total: integer("total").notNull(),
  markSchemeResult: text("mark_scheme_result", { mode: "json" }),
  feedback: text("feedback"),
  createdAt: text("created_at").notNull()
});

export const reviewItems = sqliteTable("review_items", {
  id: text("id").primaryKey(),
  questionId: text("question_id").notNull(),
  status: text("status").notNull(),
  aiCheck: text("ai_check"),
  waiting: text("waiting"),
  submittedBy: text("submitted_by"),
  reasons: text("reasons", { mode: "json" }),
  similarQuestionId: text("similar_question_id"),
  comment: text("comment")
});

export const communityPosts = sqliteTable("community_posts", {
  id: text("id").primaryKey(),
  userId: text("user_id"),
  authorName: text("author_name").notNull(),
  subjectId: text("subject_id").notNull(),
  topicId: text("topic_id").notNull(),
  questionId: text("question_id").notNull(),
  snippet: text("snippet").notNull(),
  solution: text("solution").notNull(),
  code: text("code"),
  likes: integer("likes").notNull().default(0),
  timeLabel: text("time_label").notNull(),
  createdAt: text("created_at").notNull()
});

export const communityComments = sqliteTable("community_comments", {
  id: text("id").primaryKey(),
  postId: text("post_id").notNull(),
  parentId: text("parent_id"),
  authorName: text("author_name").notNull(),
  userId: text("user_id"),
  text: text("text").notNull(),
  timeLabel: text("time_label").notNull(),
  createdAt: text("created_at").notNull()
});

export const communityLikes = sqliteTable(
  "community_likes",
  {
    userId: text("user_id").notNull(),
    postId: text("post_id").notNull()
  },
  (t) => ({ pk: primaryKey({ columns: [t.userId, t.postId] }) })
);

export const discussions = sqliteTable("discussions", {
  id: text("id").primaryKey(),
  questionId: text("question_id").notNull(),
  parentId: text("parent_id"),
  authorName: text("author_name").notNull(),
  userId: text("user_id"),
  text: text("text").notNull(),
  timeLabel: text("time_label").notNull(),
  createdAt: text("created_at").notNull()
});

export const teacherNotes = sqliteTable("teacher_notes", {
  id: text("id").primaryKey(),
  title: text("title").notNull(),
  subjectId: text("subject_id").notNull(),
  topicId: text("topic_id").notNull(),
  teacherName: text("teacher_name").notNull(),
  teacherId: text("teacher_id"),
  timeLabel: text("time_label").notNull(),
  isNew: integer("is_new", { mode: "boolean" }).notNull().default(true),
  excerpt: text("excerpt").notNull(),
  body: text("body", { mode: "json" }).notNull()
});

export const notifications = sqliteTable("notifications", {
  id: text("id").primaryKey(),
  userId: text("user_id"),
  audience: text("audience").notNull(),
  text: text("text").notNull(),
  timeLabel: text("time_label").notNull(),
  unread: integer("unread", { mode: "boolean" }).notNull().default(true),
  route: text("route").notNull()
});

export const classes = sqliteTable("classes", {
  id: text("id").primaryKey(),
  name: text("name").notNull(),
  code: text("code").notNull().unique(),
  subjectId: text("subject_id").notNull(),
  teacherId: text("teacher_id"),
  studentCount: integer("student_count").notNull().default(0)
});

export const classMembers = sqliteTable("class_members", {
  id: text("id").primaryKey(),
  classId: text("class_id").notNull(),
  name: text("name").notNull(),
  progress: integer("progress").notNull().default(0),
  lastActive: text("last_active").notNull(),
  userId: text("user_id"),
  sortIndex: integer("sort_index").notNull().default(0)
});

export const classShares = sqliteTable("class_shares", {
  id: text("id").primaryKey(),
  classId: text("class_id").notNull(),
  type: text("type").notNull(),
  title: text("title").notNull(),
  detail: text("detail").notNull(),
  noteId: text("note_id"),
  questionIds: text("question_ids", { mode: "json" })
});

export const classQuestionStats = sqliteTable(
  "class_question_stats",
  {
    classId: text("class_id").notNull(),
    questionId: text("question_id").notNull(),
    attempts: integer("attempts").notNull(),
    average: real("average").notNull(),
    distribution: text("distribution", { mode: "json" }).notNull(),
    missed: text("missed", { mode: "json" }).notNull()
  },
  (t) => ({ pk: primaryKey({ columns: [t.classId, t.questionId] }) })
);

export const studentDetails = sqliteTable(
  "student_details",
  {
    classId: text("class_id").notNull(),
    memberIndex: integer("member_index").notNull(),
    attempts: text("attempts", { mode: "json" }).notNull(),
    skills: text("skills", { mode: "json" }).notNull()
  },
  (t) => ({ pk: primaryKey({ columns: [t.classId, t.memberIndex] }) })
);

export const coachMessages = sqliteTable("coach_messages", {
  id: text("id").primaryKey(),
  userId: text("user_id").notNull(),
  role: text("role").notNull(),
  text: text("text").notNull(),
  questionId: text("question_id"),
  fileName: text("file_name"),
  createdAt: text("created_at").notNull()
});
