// The only effect of this tool is to propose one gesture to the Python host.
import { readFileSync } from "node:fs";
import { Agent } from "@earendil-works/pi-agent-core";
import { createModels } from "@earendil-works/pi-ai";
import { openaiProvider } from "@earendil-works/pi-ai/providers/openai";

const { event, recent, allowed } = JSON.parse(readFileSync(0, "utf8"));
const models = createModels();
models.setProvider(openaiProvider());
const choices = [];
const pick = {
  name: "choose_gesture",
  label: "Choose a gesture",
  description: "Propose exactly one of the available, pre-rehearsed gestures.",
  parameters: {
    type: "object",
    properties: { name: { type: "string", enum: allowed } },
    required: ["name"], additionalProperties: false,
  },
  async execute(_id, { name }) {
    choices.push(name);
    return { content: [{ type: "text", text: "Proposed" }], details: {}, terminate: true };
  },
};
const agent = new Agent({
  initialState: {
    model: models.getModel("openai", "gpt-4.1-mini"),
    systemPrompt: `Direct a mischievous desk webcam in a silent comedy.
Choose one gesture for the upcoming event using choose_gesture exactly once.
Build a running joke across recent performances. Start curious, act innocent
when caught again, then become brazen. For an on-demand trick, surprise us.
classic: a shy peek. double-take: peek, flinch, peek again.
busy: pretend to study the desk. who-me: deny it with a head shake.
dare: look up, then stare right back. Give no dialogue.`,
    tools: [pick],
  },
  streamFn: models.streamSimple.bind(models),
  getApiKey: () => process.env.OPENAI_API_KEY_9061,
  finishTurn: () => ({ action: "end" }),
});
await agent.prompt(JSON.stringify({ event, recent }));
if (agent.state.error || choices.length !== 1 || !allowed.includes(choices[0])) {
  process.exitCode = 1;
} else {
  console.log(choices[0]);
}
