# Hand off a knowledge packet

## When to use

Use when a person or another skill will continue analysis from local knowledge, including after an owner decision.

## Inputs

Exact question, scope, purpose, recipient with current permissions and the `assemble` result.

## Steps

1. Check that selected IDs answer the question. Check each decision's scope and purpose. Leave choices open outside those limits. Use a fresh `assemble` call for a different purpose or recipient. Explain which conclusions lack accessible evidence.
2. Compare the structured packet with its Markdown. Resolve each `definition.text_ref` by ID in `fragments`. Older packets may store `definition.text` directly. Report unresolved references as gaps. Restate `coverage.cannot_verify` in your own explanation. Address verification of individual source records and data completeness separately. Flag missing coverage. Both formats must retain definitions, alternatives, applicability and reasons, accessible source versions, verification date, limitations, questions and decisions. Keep each verbatim quote with its available locator. For a multilingual handoff, write the explanation in the reader's language and keep source quotations and owner confirmations in their original wording. Keep material caveats even in brief answers.
3. Separate each decision's scope and status from current implementation. A later decision may settle a historical question on a card. Without an applicable decision, carry the visible alternatives and their impacts into the partial result. Include the checks whose premises apply to the requested use.
4. Through an authorized channel deliver the complete, untruncated JSON response and its unchanged Markdown. File creation and external sharing each require permission. Separately explain what the recipient can use, what changes under another choice and which check or human answer is still needed.
5. If the owner approved a local navigation index, point the recipient to the relevant authorized pages, vocabulary, checks and open questions by relative Markdown links. Open the links in a copy of the workspace at a different path with an ordinary Markdown reader. Keep manual text and existing links. Omit inaccessible premises and their paths. A moved folder does not change the recipient's permissions. If navigation edits were declined, leave the existing index and host instructions intact and finish the other approved handoff work.

## Result

The recipient can reconstruct the reasoning from authorized evidence and continue without the original conversation.

## Verification

Compare delivery with the core response, including status and `issues`. Disclose unobserved delivery. Describe a local snapshot as such and reserve live verification for direct checks.

## When to stop

Withhold completion if formats disagree, content is truncated, or permissions or a safe channel are missing. For material uncertainty provide the authorized partial packet with the open question and wait for a rule choice.

## Check the answer

Before delivery call `check-answer` with the same permissions. In `context` repeat the assemble body without the common envelope fields `v` and `access`. Populate `conclusions` as follows.

- For each labeled conclusion select one record `k` in `packet.knowledge`. Copy `k.text` exactly into `text`, including line breaks. Pass `level=k.level`, `knowledge_ids=[k.id]` and all `k.claim_ids` in `claim_ids`. This is mandatory for labeled claims, applicable owner rules and claims with labeled closures. Keep separate conclusions even at the same level. Retain every relevant consequence of the definition when implementation is unknown.
- For an unlabeled legacy claim give one ID in `claim_ids` and omit `level` and `knowledge_ids`. Copy the full definition into `text` from fragments via `definition.text_ref` or from legacy `definition.text`. Use literal `value` when present.
- Set `status` to `fact` for a current verified claim or applicable decision, `conditional` for an explicit condition and `unknown` for insufficient information. For labeled conclusions use `status=unknown` if and only if `level=unknown`. Never use fact with an open dispute, open condition or incomplete visibility of the plan or register. Narrowing a plan leaves earlier disputes unresolved. Explain limits imposed by available materials.
- Set `evidence` to the exact union of evidence IDs for these claims and related conditions, including closed conditions and update history. A single knowledge record may list only a subset. Include all related open condition IDs in `uncertainties`. Cover each open condition in at least one conclusion.
- In `limitations` include exactly the original strings for claim limitations, `coverage.cannot_verify`, the `impact` of related open questions and open conditions, and those conditions' `missing_proof`. Add or change nothing.

Keep explanations and paraphrases separate. For missing conclusions or incorrect labels identify the gap and suggest a correction at the next collection. Withhold verification for such statements. After changes reassemble and check again. For an empty packet explain that no verifiable answer is available.

## Independently check meaning

Run a second pass even with `valid=true` and `text_match=exact`. Software checked wording against records and formal links. Records can be wrong and paraphrases can lose conditions. You can check in the same conversation. If a separate reader is authorized, first provide only the question and recipient-visible packet with read-only access. Share the draft for comparison after the independent analysis.

1. Set aside the draft and labels. Reconstruct direct conditions and consequences from the question and accessible primary fragments in the packet. Test each consequence with a counterexample. State limits when only a link or paraphrase is available.
2. For each material boundary reconstruct equality outcomes separately under the definition and the implementation being checked. Identify a specific operator or distinguishing observation. Check version and coverage. Match decisions to scope and purpose. List only remaining gaps.
3. Split the free-form answer, including opening and recommendations, into individual claims. Give each a basis, condition and verdict.
   - **Supported.** Show the fragment and reasoning. Keep the condition in the wording.
   - **Contradicted.** Name the discrepancy and correct it. For example, “strictly earlier” excludes equality while “no later than” includes it.
   - **Insufficient evidence.** Remove the claim or mark it as a hypothesis. Name the missing evidence.
4. Compare reconstructed conclusions with labels. Restore omitted consequences and conditions. If wording and code disagree, show both outcomes with evidence. Answer the definition directly when only implementation is disputed.
5. Recheck the corrected text. Repeat `check-answer` if evidence or caveats changed. Distinguish verbatim matches from paraphrases. Never claim software verified a paraphrase. At handoff summarize checks, remaining disagreements and what evidence or decision would settle them. Identify any points where missing materials prevented independent review.
