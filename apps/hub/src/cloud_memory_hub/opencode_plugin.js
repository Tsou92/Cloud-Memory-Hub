import { execFile } from "node:child_process";
import { realpath } from "node:fs/promises";

const MAX_HOOK_BYTES = 64 * 1024;
const MAX_PENDING_PROMPTS = 64;

function callHook(event, sessionID, messageID, field, text, cwd) {
  const data = JSON.stringify({
    hook_event_name: event,
    cwd,
    session_id: sessionID,
    turn_id: messageID,
    [field]: text,
  });
  if (Buffer.byteLength(data) > MAX_HOOK_BYTES) return Promise.resolve(null);

  return new Promise((resolve) => {
    const [program, ...args] = binding.argv;
    const child = execFile(program, args, {
      cwd: cwd || undefined,
      maxBuffer: MAX_HOOK_BYTES,
      timeout: 10_000,
      windowsHide: true,
    }, (error, stdout) => {
      if (error) {
        resolve(null);
        return;
      }
      try {
        resolve(JSON.parse(stdout).hookSpecificOutput?.additionalContext ?? null);
      } catch {
        resolve(null);
      }
    });
    child.stdin?.on("error", () => {});
    child.stdin?.end(data);
  }).catch(() => null);
}

async function matchesWorkspace(location) {
  if (binding.workspace === null) return true;
  try {
    return await realpath(location?.directory) === binding.workspace;
  } catch {
    return false;
  }
}

export default {
  id: "cloud-memory-hub.automation",
  async setup(ctx) {
    const version = /^2\.([0-9]+)\.[0-9]+$/.exec(ctx.app.version);
    if (!version || Number(version[1]) < 2 || !await matchesWorkspace(ctx.location)) return;
    const pending = new Map();
    const openedSession = async (sessionID) => {
      try {
        const session = await ctx.session.get({ sessionID });
        return await matchesWorkspace(session?.location) ? session : null;
      } catch {
        return null;
      }
    };

    await ctx.session.hook("prompt", async ({ sessionID, messageID, prompt }) => {
      const text = prompt?.text;
      if (
        typeof messageID !== "string" ||
        typeof text !== "string" ||
        !text.trim() ||
        Buffer.byteLength(text) > MAX_HOOK_BYTES
      ) return;
      const session = await openedSession(sessionID);
      if (!session) return;
      if (pending.size >= MAX_PENDING_PROMPTS) pending.delete(pending.keys().next().value);
      const cwd = binding.workspace ?? session.location?.directory ?? ctx.location?.directory;
      pending.set(messageID, { sessionID, text, cwd });
    });

    await ctx.session.hook("context", async ({ sessionID, messages, system }) => {
      if (!Array.isArray(messages) || !Array.isArray(system)) return;
      const messageID = messages.findLast((message) => message.role === "user")?.id;
      const turn = pending.get(messageID);
      if (turn?.sessionID !== sessionID || !await openedSession(sessionID)) return;
      turn.recall ??= callHook("UserPromptSubmit", sessionID, messageID, "prompt", turn.text, turn.cwd);
      const recalled = await turn.recall;
      if (typeof recalled === "string" && recalled) system.push({ type: "text", text: recalled });
    });

    await ctx.session.hook("experimental.idle", async ({ sessionID, background }) => {
      if (!Array.isArray(background) || background.length !== 0) return;
      if (![...pending.values()].some((turn) => turn.sessionID === sessionID)) return;
      let completed;
      try {
        if (!await openedSession(sessionID)) return;
        const messages = await ctx.session.context({ sessionID });
        if (!Array.isArray(messages)) return;
        const prompt = messages.findLastIndex((message) => message.type === "user");
        if (prompt < 0) return;
        const { id } = messages[prompt];
        const turn = pending.get(id);
        if (turn?.sessionID !== sessionID || !turn.recall) return;
        completed = id;
        const answer = messages.slice(prompt + 1).findLast((message) => message.type === "assistant");
        if (answer?.finish !== "stop" || !Array.isArray(answer.content)) return;
        const text = answer.content
          .filter((part) => part.type === "text" && typeof part.text === "string")
          .map((part) => part.text)
          .join("\n");
        if (text.trim()) await callHook("Stop", sessionID, id, "last_assistant_message", text, turn.cwd);
      } catch {
        // Missing native data must not break the conversation.
      } finally {
        if (completed) pending.delete(completed);
      }
    });
  },
};
