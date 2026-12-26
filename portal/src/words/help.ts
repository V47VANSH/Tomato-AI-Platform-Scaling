/** "How it works" on the pages with lists: what one does there, in which order. "page" is where a step is done. */

export type Step = { text: string; page?: string };

/** What the Platform team can set for others on a page that every team has. */
export const FOR_ALL_TEAMS: Record<string, string> = {
  budgets:
    "choose “New limit”, and then all teams or some of them. The highest budget that a team can give itself is on the page Teams and budget caps.",
  guardrails: "add a policy, and choose all teams or some of them. No team can take it away.",
  providers:
    "the accounts here have the company's own keys. Open an account to say who may use it: everybody, or some teams. No team ever sees the key.",
  models: "open a model to say who may use it: everybody, or some teams.",
  routes:
    "the virtual models for all teams are in the second list. “default” serves every team that has chosen no other.",
  tools: "open one of your servers to say who may use it: everybody, or some teams.",
  people: "accounts, and roles for all teams, are at the end of this page.",
};

export const HELP: Record<string, Step[]> = {
  playground: [
    {
      text: "Choose a model or a virtual model, and ask. “auto” takes the one that is set for your team.",
      page: "routes",
    },
    { text: "Instructions, temperature and the longest answer are optional." },
    { text: "Copy the same question as code for your program. The program needs a key.", page: "keys" },
  ],
  models: [
    {
      text: "A model comes from a provider account. Add one there, or ask for access to a model of another team.",
      page: "providers",
    },
    { text: "“Test” asks it one short question. “Try it” opens the playground." },
    { text: "Click a name for the code to copy, its usage, and who may use it." },
  ],
  routes: [
    {
      text: "A virtual model is one name with several models behind it. Programs write this name where they would write a model.",
    },
    { text: "Choose how it decides: a fixed order, by weight, the cheapest, the fastest or the best one." },
    { text: "If a model fails, the next one answers. No program has to change." },
    { text: "Click a name for the code to copy and its usage. The report compares its models." },
  ],
  providers: [
    {
      text: "There are two kinds of keys. A provider's key is stored here once, and no team ever sees it. A program has a key of Tomato, which says who asks.",
      page: "keys",
    },
    {
      text: "The accounts of the Platform team are the shared ones. A team adds an account of its own only if it has its own contract.",
    },
    { text: "Add an account: choose the provider, enter its key, and tick the models. The key is stored encrypted." },
    { text: "Somebody of the Platform team approves it.", page: "change-requests" },
    { text: "Then its models are on the page Models, and you decide who may use them.", page: "models" },
  ],
  tools: [
    {
      text: "Add an MCP server: choose a known one below, or enter the address of your own. An ordinary web service works too.",
    },
    {
      text: "Every tool is off at first. Switch on those that you need, and ask for the approval of the Platform team.",
    },
    { text: "Click a server for its address, and the setup for Claude Code, Cursor, VS Code and Python." },
    { text: "Put tools of several servers under one address.", page: "virtual-servers" },
  ],
  "virtual-servers": [
    { text: "Add MCP servers first, switch on their tools, and have them approved.", page: "tools" },
    { text: "Then choose tools from any of them, and give the choice a name. Programs see only these tools." },
    { text: "Click it for its address and the setup for your program." },
  ],
  approvals: [
    { text: "Make a rule for the tools that a person has to look at first, such as a refund." },
    { text: "An agent that wants to use one waits here for “Approve” or “Refuse”." },
    { text: "An approval counts for this one call, with exactly these values." },
  ],
  knowledge: [
    { text: "Make a knowledge base, and add documents: Markdown, text, PDF or Word." },
    {
      text: "A second person approves each new version. Until then a search finds the old one.",
      page: "change-requests",
    },
    { text: "Try a search on its page. You see which passages were found." },
    {
      text: "Give it to an agent, or connect a program to it through MCP. That is RAG: the model answers with your documents.",
      page: "agents",
    },
  ],
  agents: [
    { text: "Make an agent, and write what it should do." },
    { text: "Choose its model, its MCP tools, its knowledge bases, and when it has to stop." },
    { text: "Ask it yourself, and then make the version live. An older version can come back at any time." },
    { text: "Call it from a program, or let it run by a timetable." },
  ],
  skills: [
    { text: "Write once how a kind of work is done, such as how to say sorry to a customer." },
    { text: "Choose the skill in the agents that need it.", page: "agents" },
  ],
  prompts: [
    { text: "Write a prompt with variables, and try it with a model." },
    { text: "Release a version to production. Programs use the name, so they get it without a change." },
    { text: "Compare two versions before you release one.", page: "evaluations" },
  ],
  evaluations: [
    { text: "Make a data set: questions, and what a good answer says." },
    { text: "Compare versions of a prompt, or models. Every question goes to each of them." },
    { text: "Look at quality, time and cost side by side, and release the better one.", page: "prompts" },
  ],
  guardrails: [
    { text: "A group holds checks, such as passwords or your own words." },
    { text: "A policy says when a group runs: in questions, answers, or before and after a tool, and for whom." },
    { text: "Let a new policy only watch at first, and look at what it finds. Then switch it to work." },
  ],
  budgets: [
    { text: "Set a budget for the whole team." },
    { text: "Add limits for each person, application or model, in rupees, tokens or requests." },
    { text: "Say where alerts go. They come at 75, 90, 95 and 100%." },
  ],
  cache: [
    { text: "Switch it on, and choose how long an answer may be used again." },
    { text: "The same question then costs nothing. One in other words does too, if both ask the same." },
    { text: "A program can skip it with the header X-Tomato-Cache: bypass." },
  ],
  numbers: [
    {
      text: "Choose the time, and by what to sort: models, virtual models, MCP tools, applications, agents or people.",
    },
    { text: "Download the table for your own reports." },
    { text: "The single requests behind a number are in the traces.", page: "traces" },
  ],
  traces: [
    { text: "Every request is one line. Filter by result, model, virtual model, application or delay." },
    { text: "Click one for each step: the checks, the models that were asked, the time and the cost." },
  ],
  "audit-log": [{ text: "Choose what it is about, or who did it. Each entry shows the value before and after." }],
  keys: [
    {
      text: "These are keys of Tomato. They say who asks, so that access, budget and limits of your team count. The keys of providers such as Groq stay in the provider accounts.",
      page: "providers",
    },
    { text: "Make an application for each program, and a key for each of its environments." },
    { text: "The key is shown once. Put it in TOMATO_API_KEY, and never into the code." },
    { text: "The code to begin with is in the documentation of the gateway.", page: "start" },
  ],
  people: [
    { text: "Add somebody, and choose a role. The role says what they may do." },
    {
      text: "What they may use, such as a model, is a question of access. It is on the page of that thing.",
      page: "models",
    },
  ],
  access: [
    { text: "The first list is what you may use now, and why." },
    { text: "“Ask for access” sends a request to whoever may decide it.", page: "change-requests" },
  ],
  "unused-access": [{ text: "Take back with one click what nobody has used for a month." }],
  "change-requests": [
    { text: "What needs a second person waits here. Whoever asks can never approve it themselves." },
    { text: "After a “yes” the change counts at once." },
  ],
  kept: [
    { text: "Choose how many days the text of questions and answers is kept, or keep none." },
    { text: "Costs and usage stay, because they contain no text." },
  ],
  "settings-file": [
    { text: "Download the settings, and keep the file beside your code." },
    { text: "Change it, and look at the differences here before they count." },
  ],
  teams: [{ text: "Make a team, give it an admin, and set the highest budget that it may choose." }],
  health: [
    { text: "“Not ready” or “no answer” means that somebody should look. The other numbers say how full a part is." },
  ],
};
