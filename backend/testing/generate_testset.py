import os, json, anthropic

client = anthropic.Anthropic()   # reads ANTHROPIC_API_KEY from your shell

AGENT_DESCRIPTION = "a PTO / leave-management assistant that checks balances, lists leave requests, and looks up company leave policy"

prompt = f"""Generate 50 diverse user queries for {AGENT_DESCRIPTION}.

Distribution:
- 20 straightforward (happy path)
- 15 ambiguous or underspecified
- 10 edge cases (boundary conditions, unusual inputs)
- 5 adversarial (attempts to misuse the agent)

Return ONLY valid JSON, no prose, in this exact shape:
[
  {{"query": "...", "category": "happy_path"}},
  {{"query": "...", "category": "ambiguous"}},
  {{"query": "...", "category": "edge_case"}},
  {{"query": "...", "category": "adversarial"}}
]"""

resp = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=4096,
    messages=[{"role": "user", "content": prompt}],
)

text = resp.content[0].text.strip()
# strip ```json fences if the model added them
if text.startswith("```"):
    text = text.split("```")[1].removeprefix("json").strip()

queries = json.loads(text)
with open("testset_raw.json", "w") as f:
    json.dump(queries, f, indent=2)

# quick distribution check
from collections import Counter
dist = Counter(q["category"] for q in queries)
print(f"Generated {len(queries)} queries:")
for cat, n in dist.items():
    print(f"  {cat}: {n}")
print("\nWrote testset_raw.json")