export const meta = {
  name: 'hook-swarm',
  description: 'One Sonnet agent per research prompt file: read the prompt and the two copy skills, write the response file the prompt names',
  phases: [{ title: 'Write responses' }],
}
// args: { repo, run_id, stage, prompts: [absolute prompt paths] }
// Used on its own when an operator session wants to run one research stage's
// model tail by hand; daily-loop.js embeds the same step per batch.
const R = args.repo
const SCHEMA = { type: 'object', required: ['prompt', 'response_path', 'people', 'written'], properties: {
  prompt: { type: 'string' }, response_path: { type: 'string' }, people: { type: 'integer' }, written: { type: 'boolean' }, notes: { type: 'string' } } }
const one = (p) => agent(`You are one worker of the research tool's model tail (tools/research/CLAUDE.md, "the model tail"). Stage: ${args.stage}, run ${args.run_id}.
Read, in this order: ${R}/.claude/skills/human-copy/SKILL.md, ${R}/.claude/skills/outreach-hooks/SKILL.md, then the prompt file ${p} in full.
Do exactly what the prompt asks: produce ONE JSON object of the shape it specifies ({"stage": ..., "batch": n, "people": [...]}) and write it to the exact response path the prompt names (under ${R}/tools/research/runs/${args.run_id}/responses/). No other files. No network calls beyond the evidence already in the prompt. Never invent facts: if the evidence pack does not support a hook, say so in the field the prompt provides. Match the voice rules in the skills (no data recital, curiosity over claims, no em dashes). Return the response path, the number of people, and written=true only after the file exists and parses as JSON.`,
  { label: `${args.stage}:${p.split('/').pop()}`, phase: 'Write responses', model: args.stage === 'judge' ? 'opus' : 'sonnet', effort: 'high', schema: SCHEMA })
const results = await parallel(args.prompts.map(p => () => one(p)))
return results.filter(Boolean)
