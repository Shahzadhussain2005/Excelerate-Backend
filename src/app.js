import { Hono } from "hono";
import { corsMiddleware } from "./middleware/cors.js";
import { errorHandler } from "./middleware/error.js";
import health from "./routes/health.js";
import auth from "./routes/auth.js";
import bootstrap from "./routes/bootstrap.js";
import catalogue from "./routes/catalogue.js";
import attempts, { progressRoutes } from "./routes/attempts.js";
import community from "./routes/community.js";
import discussion from "./routes/discussion.js";
import notes from "./routes/notes.js";
import notifications from "./routes/notifications.js";
import classes from "./routes/classes.js";
import reviews from "./routes/reviews.js";
import coach from "./routes/coach.js";
import rag from "./routes/rag.js";
import { fail } from "./lib/response.js";

const app = new Hono();

app.use("*", corsMiddleware());

app.route("/api/health", health);
app.route("/api/auth", auth);
app.route("/api/bootstrap", bootstrap);
app.route("/api", catalogue);
app.route("/api/attempts", attempts);
app.route("/api/progress", progressRoutes);
app.route("/api/community", community);
app.route("/api/questions", discussion);
app.route("/api/notes", notes);
app.route("/api/notifications", notifications);
app.route("/api/classes", classes);
app.route("/api/reviews", reviews);
app.route("/api/coach", coach);
app.route("/api/rag", rag);

app.get("/", (c) =>
  c.json({
    ok: true,
    data: {
      name: "Excelerate API",
      docs: "See README.md",
      health: "/api/health"
    }
  })
);

app.notFound((c) => fail("Not found", 404));
app.onError(errorHandler);

export default app;
