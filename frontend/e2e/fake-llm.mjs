import { createServer } from "node:http";
import { setTimeout } from "node:timers/promises";

const SLOW_MS = 4000;
const MODELS = {
  object: "list",
  data: [{ id: "fake-model", object: "model" }],
};

function sql(text) {
  return { kind: "sql", sql: text };
}

function answer(prompt) {
  if (prompt.includes("Explain sales"))
    return { kind: "clarification", message: "Which year?" };
  if (prompt.includes("Delete"))
    return { kind: "refusal", message: "I can only read data." };
  if (prompt.includes("by type"))
    return sql(
      "SELECT store_type, count(*) AS store_count FROM retail.store GROUP BY store_type",
    );
  return sql("SELECT count(*) AS store_count FROM retail.store");
}

createServer(async (request, response) => {
  response.setHeader("Content-Type", "application/json");
  if (request.url === "/v1/models") {
    response.end(JSON.stringify(MODELS));
    return;
  }
  const { messages } = JSON.parse((await request.toArray()).join(""));
  const prompt = messages.at(-1).content;
  if (prompt.includes("slowly")) await setTimeout(SLOW_MS);
  if (prompt.includes("broken")) response.statusCode = 500;
  const message = {
    role: "assistant",
    content: JSON.stringify(answer(prompt)),
  };
  response.end(
    JSON.stringify({
      id: "fake",
      object: "chat.completion",
      created: 0,
      model: "fake-model",
      choices: [{ index: 0, finish_reason: "stop", message }],
    }),
  );
}).listen(8200);
